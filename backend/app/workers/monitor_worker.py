import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from google.genai.errors import APIError
from langchain_core.exceptions import OutputParserException
from pydantic import ValidationError
from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.db_models import Alert, MarketHistory, TriggerLog
from app.services.market_service import (
    SYMBOLS,
    MarketQuote,
    fetch_symbol_price,
    get_live_prices,
    telemetry_cache,
)
from app.agents.sentinel_graph import sentinel_app


logger = logging.getLogger(__name__)
_cycle_lock = asyncio.Lock()
_last_visited_nodes: list[str] = []
_last_agent_flows: dict[str, list[str]] = {}


async def _ensure_market_history_columns(db: AsyncSession) -> None:
    connection = await db.connection()

    def migrate(sync_connection: Connection) -> None:
        MarketHistory.__table__.create(sync_connection, checkfirst=True)
        existing_columns = {
            column["name"]
            for column in inspect(sync_connection).get_columns("market_history")
        }
        for column_name in ("high_24h", "low_24h", "volume_24h"):
            if column_name not in existing_columns:
                sync_connection.execute(
                    text(
                        "ALTER TABLE market_history "
                        f"ADD COLUMN {column_name} FLOAT NOT NULL DEFAULT 0.0"
                    )
                )

    await connection.run_sync(migrate)


def get_monitoring_state() -> dict[str, Any]:
    return {
        "visited_nodes": list(_last_visited_nodes),
        "agent_flows": {
            alert_id: list(nodes)
            for alert_id, nodes in _last_agent_flows.items()
        },
    }


async def run_monitoring_cycle(db: AsyncSession) -> dict[str, Any]:
    global _last_agent_flows, _last_visited_nodes

    async with _cycle_lock:
        await _ensure_market_history_columns(db)
        result = await db.execute(
            select(Alert).where(Alert.is_active.is_(True)).order_by(Alert.id)
        )
        alerts = list(result.scalars().all())
        prices = await get_live_prices()
        quotes: dict[str, MarketQuote] = {}
        for item in prices:
            cached = telemetry_cache.get(item.symbol)
            quotes[item.symbol] = (
                cached.value
                if cached.value is not None
                else MarketQuote(
                    price=item.price,
                    change_24h=item.change_24h,
                    high_24h=item.price,
                    low_24h=item.price,
                )
            )

        symbols = sorted(
            set(SYMBOLS).union(alert.symbol for alert in alerts)
        )
        custom_symbols = [symbol for symbol in symbols if symbol not in quotes]
        if custom_symbols:
            custom_quotes = await asyncio.gather(
                *(fetch_symbol_price(symbol) for symbol in custom_symbols)
            )
            quotes.update(zip(custom_symbols, custom_quotes))

        history_rows = [
            MarketHistory(
                symbol=symbol,
                price=quotes[symbol].price,
                change_24h=quotes[symbol].change_24h,
                high_24h=quotes[symbol].high_24h or quotes[symbol].price,
                low_24h=quotes[symbol].low_24h or quotes[symbol].price,
                volume_24h=quotes[symbol].volume_24h,
            )
            for symbol in symbols
        ]
        db.add_all(history_rows)
        await db.commit()

        triggered_alerts: list[dict[str, Any]] = []
        failed_alerts: list[dict[str, Any]] = []
        agent_flows: dict[str, list[str]] = {}
        last_visited_nodes: list[str] = []

        for alert in alerts:
            quote = quotes[alert.symbol]
            if quote.price <= 0:
                failed_alerts.append(
                    {"alert_id": alert.id, "reason": "Fiyat alınamadı"}
                )
                continue

            initial_state = {
                "alert_id": alert.id,
                "symbol": alert.symbol,
                "current_price": quote.price,
                "min_price": alert.min_price,
                "max_price": alert.max_price,
                "email": alert.email,
                "is_triggered": False,
                "direction": "",
                "scraped_news": "",
                "rag_context": "",
                "analysis_json": None,
                "screenshot_path": None,
                "email_sent": False,
                "visited_nodes": [],
            }
            try:
                state = await sentinel_app.ainvoke(initial_state)
            except (
                APIError,
                OutputParserException,
                OSError,
                RuntimeError,
                TimeoutError,
                ValidationError,
                ValueError,
            ) as exc:
                logger.exception("Sentinel agent failed for alert %s", alert.id)
                failed_alerts.append(
                    {"alert_id": alert.id, "reason": str(exc)}
                )
                continue

            visited_nodes = state["visited_nodes"]
            agent_flows[str(alert.id)] = list(visited_nodes)
            last_visited_nodes = list(visited_nodes)
            if not state["is_triggered"]:
                continue

            analysis = state["analysis_json"]
            if analysis is None:
                failed_alerts.append(
                    {
                        "alert_id": alert.id,
                        "reason": "Tetiklenen alarm için analiz üretilemedi",
                    }
                )
                continue

            db.add(
                TriggerLog(
                    alert_id=alert.id,
                    triggered_price=quote.price,
                    direction=state["direction"],
                    ai_summary_json=analysis.model_dump_json(),
                    screenshot_path=state["screenshot_path"],
                )
            )
            alert.last_triggered_at = datetime.now(UTC)
            triggered_alerts.append(
                {
                    "alert_id": alert.id,
                    "symbol": alert.symbol,
                    "direction": state["direction"],
                    "email_sent": state["email_sent"],
                }
            )

        if triggered_alerts:
            await db.commit()

        _last_agent_flows = agent_flows
        _last_visited_nodes = last_visited_nodes
        return {
            "recorded_count": len(history_rows),
            "recorded_symbols": symbols,
            "triggered_alerts": triggered_alerts,
            "failed_alerts": failed_alerts,
            "agent_flows": agent_flows,
        }
