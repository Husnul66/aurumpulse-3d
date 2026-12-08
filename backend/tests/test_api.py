import sys
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.agents import sentinel_graph
from app.api import routes
from app.core.database import Base, get_db
from app.main import app
from app.models.db_models import Alert, MarketHistory, TriggerLog
from app.models.schemas import MarketAnalysisJSON, MarketPriceResponse
from app.services import market_service
from app.core.cache import CacheTelemetry
from app.services.market_service import MarketQuote
from app.workers import monitor_worker


@pytest_asyncio.fixture
async def test_sessions() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield session_factory
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def client(
    test_sessions: async_sessionmaker[AsyncSession],
) -> AsyncIterator[httpx.AsyncClient]:
    async def override_get_db() -> AsyncIterator[AsyncSession]:
        async with test_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as test_client:
        try:
            yield test_client
        finally:
            app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_alert_create_and_not_found(client: httpx.AsyncClient) -> None:
    created = await client.post(
        "/api/alerts",
        json={
            "symbol": "BTC",
            "min_price": 60_000,
            "max_price": 70_000,
            "email": "test@example.com",
        },
    )
    assert created.status_code == 201
    assert created.json()["symbol"] == "BTC"

    missing = await client.get("/api/alerts/999")
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_custom_symbol_alert_creation(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/alerts",
        json={
            "symbol": "eth-usd",
            "min_price": 1_500,
            "max_price": 2_000,
            "email": "custom@example.com",
        },
    )

    assert response.status_code == 201
    assert response.json()["symbol"] == "ETH-USD"


@pytest.mark.asyncio
async def test_market_live_includes_quote_metrics(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_live_prices() -> list[MarketPriceResponse]:
        return [
            MarketPriceResponse(
                symbol="BTC",
                price=65_000,
                change_24h=1.5,
                high_24h=66_000,
                low_24h=64_000,
                volume_24h=123_456,
                cache_status="MISS",
                latency_ms=12.5,
            )
        ]

    monkeypatch.setattr(routes, "get_live_prices", fake_live_prices)
    response = await client.get("/api/market/live")

    assert response.status_code == 200
    assert response.json()[0]["high_24h"] == 66_000
    assert response.json()[0]["low_24h"] == 64_000
    assert response.json()[0]["volume_24h"] == 123_456


@pytest.mark.asyncio
async def test_market_news_endpoint(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_news(symbol: str) -> dict[str, str]:
        return {
            "symbol": symbol,
            "title": "Market news",
            "text": "A verified market update.",
            "source": "test",
        }

    monkeypatch.setattr(routes, "scrape_market_news", fake_news)
    response = await client.get("/api/market/news?symbol=BTC")

    assert response.status_code == 200
    assert response.json()["text"] == "A verified market update."


@pytest.mark.asyncio
async def test_market_history_endpoint(
    client: httpx.AsyncClient,
    test_sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with test_sessions() as session:
        session.add(
            MarketHistory(
                symbol="BTC",
                price=65_000,
                change_24h=1.5,
            )
        )
        await session.commit()

    response = await client.get(
        "/api/market/history",
        params={"symbol": "BTC", "limit": 50},
    )
    assert response.status_code == 200
    assert response.json()[0]["price"] == 65_000
    assert response.json()[0]["change_24h"] == 1.5
    telemetry = await client.get("/api/telemetry")
    assert telemetry.status_code == 200
    assert telemetry.json()["daily_records"] == 1
    assert {"hits", "misses", "size"} <= telemetry.json()["cache"].keys()


@pytest.mark.asyncio
async def test_fetch_symbol_price_uses_yahoo_chart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_get_json(
        _client: httpx.AsyncClient,
        url: str,
        _params: dict[str, str] | None = None,
    ) -> dict[str, object]:
        assert "TESTSYM" in url
        return {
            "chart": {
                "result": [
                    {
                        "meta": {
                            "regularMarketPrice": 102.0,
                            "chartPreviousClose": 100.0,
                        },
                        "indicators": {"quote": [{"close": [100.0, 102.0]}]},
                    }
                ]
            }
        }

    monkeypatch.setattr(market_service, "_get_json", fake_get_json)
    monkeypatch.setattr(
        market_service.telemetry_cache,
        "get",
        lambda _key: CacheTelemetry(None, "MISS", 0.0),
    )
    monkeypatch.setattr(
        market_service.telemetry_cache,
        "set",
        lambda _key, value: CacheTelemetry(value, "MISS", 0.0),
    )

    quote = await market_service.fetch_symbol_price("TESTSYM")
    assert quote.price == 102.0
    assert quote.change_24h == pytest.approx(2.0)


@pytest.mark.asyncio
async def test_sentinel_graph_notifies_for_triggered_alert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_scrape(symbol: str) -> dict[str, str]:
        return {
            "symbol": symbol,
            "title": "Test news",
            "text": "Market volatility increased.",
            "source": "test",
        }

    async def fake_search(query: str) -> list[dict[str, float | str]]:
        return [{"title": "Risk rules", "text": "Limit exposure.", "score": 0.8}]

    async def fake_analysis(**_: object) -> MarketAnalysisJSON:
        return MarketAnalysisJSON(
            sentiment="NEUTRAL",
            reason_summary="No directional signal.",
            risk_level="MEDIUM",
            action_recommendation="Review the position.",
        )

    async def fake_snapshot(**_: object) -> str | None:
        return None

    async def fake_email(**_: object) -> bool:
        return True

    monkeypatch.setattr(sentinel_graph, "scrape_market_news", fake_scrape)
    monkeypatch.setattr(sentinel_graph, "semantic_search", fake_search)
    monkeypatch.setattr(sentinel_graph, "analyze_market_event", fake_analysis)
    monkeypatch.setattr(sentinel_graph, "capture_3d_snapshot", fake_snapshot)
    monkeypatch.setattr(sentinel_graph, "send_alert_email", fake_email)

    result = await sentinel_graph.sentinel_app.ainvoke(
        {
            "alert_id": 1,
            "symbol": "BTC",
            "current_price": 71_000,
            "min_price": 60_000,
            "max_price": 70_000,
            "email": "test@example.com",
            "is_triggered": False,
            "direction": "",
            "scraped_news": "",
            "rag_context": "",
            "analysis_json": None,
            "screenshot_path": None,
            "email_sent": False,
            "visited_nodes": [],
        }
    )

    assert result["is_triggered"] is True
    assert result["direction"] == "ABOVE"
    assert result["email_sent"] is True
    assert result["visited_nodes"] == [
        "check_price",
        "gather_context",
        "synthesize_ai",
        "notify_user",
    ]


@pytest.mark.asyncio
async def test_monitoring_cycle_records_prices_and_trigger(
    test_sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with test_sessions() as session:
        alert = Alert(
            symbol="BTC",
            min_price=60_000,
            max_price=70_000,
            email="test@example.com",
            is_active=True,
        )
        session.add(alert)
        await session.commit()
        alert_id = alert.id

        async def fake_live_prices() -> list[MarketPriceResponse]:
            return [
                MarketPriceResponse(
                    symbol=symbol,
                    price=71_000 if symbol == "BTC" else 1.0,
                    change_24h=0.0,
                    cache_status="MISS",
                    latency_ms=1.0,
                )
                for symbol in ("BTC", "XAU", "USDTRY", "EURTRY")
            ]

        class FakeAgent:
            async def ainvoke(self, state: dict[str, object]) -> dict[str, object]:
                return {
                    **state,
                    "is_triggered": True,
                    "direction": "ABOVE",
                    "analysis_json": MarketAnalysisJSON(
                        sentiment="NEUTRAL",
                        reason_summary="A test threshold was crossed.",
                        risk_level="MEDIUM",
                        action_recommendation="Review the alert.",
                    ),
                    "screenshot_path": None,
                    "email_sent": True,
                    "visited_nodes": ["check_price", "notify_user"],
                }

        monkeypatch.setattr(monitor_worker, "get_live_prices", fake_live_prices)
        monkeypatch.setattr(monitor_worker, "sentinel_app", FakeAgent())

        result = await monitor_worker.run_monitoring_cycle(session)
        history = await session.execute(select(MarketHistory))
        logs = await session.execute(select(TriggerLog))

    assert result["recorded_count"] == 4
    assert result["triggered_alerts"][0]["alert_id"] == alert_id
    assert result["agent_flows"][str(alert_id)] == ["check_price", "notify_user"]
    assert len(history.scalars().all()) == 4
    assert len(logs.scalars().all()) == 1
