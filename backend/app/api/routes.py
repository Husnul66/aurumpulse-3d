from html import escape
from fastapi.responses import HTMLResponse, JSONResponse
import logging
import re
import warnings
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from datetime import UTC, datetime
from json import JSONDecodeError
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from bs4.exceptions import FeatureNotFound
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.agents.sentinel_graph import sentinel_app
from app.core.database import SessionLocal, get_db
from app.models.db_models import Alert, MarketHistory, TriggerLog
from app.models.schemas import (
    AlertCreate,
    AlertResponse,
    AlertUpdate,
    AssetSymbol,
    MarketAnalysisTestRequest,
    MarketAnalysisTestResponse,
    MarketHistoryResponse,
    MarketPriceResponse,
    RAGSearchResult,
    RAGUploadRequest,
    RAGUploadResponse,
    TriggerLogResponse,
)
from app.services.llm_service import analyze_market_event
from app.services.market_service import get_live_prices, telemetry_cache
from app.services.rag_service import ingest_strategy, semantic_search
from app.services.scraper_service import DEFAULT_NEWS_URLS, scrape_market_news
from app.workers.monitor_worker import get_monitoring_state, run_monitoring_cycle


router = APIRouter()
MAX_DOCUMENT_BYTES = 1_000_000
logger = logging.getLogger(__name__)
NewsScraper = Callable[[str], Awaitable[dict[str, str]]]
_default_news_scraper = scrape_market_news
_mail_failure_context: ContextVar[list[str] | None] = ContextVar(
    "mail_failure_context",
    default=None,
)


def _get_news_scraper_override() -> NewsScraper | None:
    if scrape_market_news is _default_news_scraper:
        return None
    return scrape_market_news


async def _fallback_market_news(symbol: AssetSymbol) -> dict[str, str]:
    result = await scrape_market_news(symbol)

    def clean(value: str) -> str:
        cleaned = BeautifulSoup(value, "html.parser").get_text(" ", strip=True)
        cleaned = re.sub(r"https?://\S+|www\.\S+", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bNFE/5\.0\b", "", cleaned, flags=re.IGNORECASE)
        return " ".join(cleaned.split())

    source = result.get("source", "fallback")
    return {
        "symbol": symbol,
        "title": clean(result.get("title", "")) or f"{symbol} haber özeti",
        "text": clean(result.get("text", "")),
        "source": "fallback" if "://" in source else source,
        "published_at": "",
        "pubDate": "",
    }


class AlertTestNowRequest(BaseModel):
    symbol: AssetSymbol
    target_price: float = Field(gt=0)
    email: str = Field(min_length=3, max_length=320)


class _MailFailureCapture(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        failures = _mail_failure_context.get()
        message = record.getMessage()
        if failures is not None and record.name == "app.services.notify_service":
            if "failed for " in message:
                _, separator, detail = message.partition(": ")
                if separator and detail:
                    failures.append(detail)


async def _get_alert_or_404(db: AsyncSession, alert_id: int) -> Alert:
    try:
        result = await db.execute(select(Alert).where(Alert.id == alert_id))
        return result.scalar_one()
    except NoResultFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alarm bulunamadı",
        ) from None


@router.get("/api/market/live", response_model=list[MarketPriceResponse])
async def read_live_prices() -> list[MarketPriceResponse]:
    return await get_live_prices()


@router.get("/api/market/news")
async def read_market_news(
    symbol: AssetSymbol = Query(default="BTC"),
    scraper_override: NewsScraper | None = Depends(_get_news_scraper_override),
) -> dict[str, str]:
    if scraper_override is not None:
        return await _fallback_market_news(symbol)

    try:
        async with httpx.AsyncClient(
            timeout=10.0,
            headers={"User-Agent": "Mozilla/5.0"},
        ) as client:
            response = await client.get(DEFAULT_NEWS_URLS[symbol])
            response.raise_for_status()
            xml_text = response.text
        try:
            soup = BeautifulSoup(xml_text, "xml")
        except FeatureNotFound:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
                soup = BeautifulSoup(xml_text, "html.parser")
        item = soup.find("item")
        if item is None:
            return await _fallback_market_news(symbol)

        title_element = item.find("title")
        date_element = item.find(["pubDate", "pubdate"])
        title = BeautifulSoup(
            title_element.get_text(" ", strip=True) if title_element else "",
            "html.parser",
        ).get_text(" ", strip=True)
        published_at = BeautifulSoup(
            date_element.get_text(" ", strip=True) if date_element else "",
            "html.parser",
        ).get_text(" ", strip=True)
        if not title or not published_at:
            return await _fallback_market_news(symbol)
        return {
            "symbol": symbol,
            "title": title,
            "text": f"Yayınlanma: {published_at}" if published_at else "",
            "source": "Google News RSS",
            "published_at": published_at,
            "pubDate": published_at,
        }
    except httpx.HTTPError as exc:
        logger.warning("Market RSS unavailable for %s: %s", symbol, exc)
        return await _fallback_market_news(symbol)


@router.post("/api/alerts/test-now")
async def test_alert_now(request: AlertTestNowRequest) -> dict[str, Any]:
    prices = await get_live_prices()
    market = next(
        (item for item in prices if item.symbol == request.symbol),
        None,
    )
    if market is None or market.price <= 0:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"{request.symbol} için canlı fiyat alınamadı",
        )

    if market.price >= request.target_price:
        max_price = min(request.target_price, market.price * 0.999)
        min_price = max_price * 0.999
    else:
        min_price = max(request.target_price, market.price * 1.001)
        max_price = min_price * 1.001

    alert_id = uuid4().int % 2_147_483_647 or 1
    mail_failures: list[str] = []
    token = _mail_failure_context.set(mail_failures)
    capture = _MailFailureCapture(logging.ERROR)
    notify_logger = logging.getLogger("app.services.notify_service")
    notify_logger.addHandler(capture)
    try:
        state = await sentinel_app.ainvoke(
            {
                "alert_id": alert_id,
                "symbol": request.symbol,
                "current_price": market.price,
                "min_price": min_price,
                "max_price": max_price,
                "email": request.email,
                "is_triggered": False,
                "direction": "",
                "scraped_news": "",
                "rag_context": "",
                "analysis_json": None,
                "screenshot_path": None,
                "email_sent": False,
                "visited_nodes": [],
                "force_trigger": True,
            }
        )
    except Exception as exc:
        logger.exception("Immediate alert test failed for %s", request.symbol)
        detail = mail_failures[-1] if mail_failures else str(exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Mail hatası: {detail}",
        ) from exc
    finally:
        notify_logger.removeHandler(capture)
        _mail_failure_context.reset(token)

    if not state["email_sent"]:
        detail = (
            mail_failures[-1]
            if mail_failures
            else "Mail gönderimi başarısız; e-posta ayarlarını kontrol edin."
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Mail hatası: {detail}",
        )

    analysis = state["analysis_json"]
    return {
        "alert_id": alert_id,
        "symbol": request.symbol,
        "current_price": market.price,
        "target_price": request.target_price,
        "direction": state["direction"],
        "email_sent": True,
        "screenshot_path": state["screenshot_path"],
        "analysis": analysis.model_dump() if analysis is not None else None,
        "visited_nodes": state["visited_nodes"],
    }


@router.post(
    "/api/alerts",
    response_model=AlertResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_alert(
    alert_data: AlertCreate,
    db: AsyncSession = Depends(get_db),
) -> Alert:
    alert = Alert(**alert_data.model_dump())
    db.add(alert)
    await db.commit()
    await db.refresh(alert)
    return alert


@router.get("/api/alerts", response_model=list[AlertResponse])
async def list_alerts(db: AsyncSession = Depends(get_db)) -> list[Alert]:
    result = await db.execute(select(Alert).order_by(Alert.created_at.desc()))
    return list(result.scalars().all())


@router.get("/api/alerts/{alert_id}", response_model=AlertResponse)
async def read_alert(
    alert_id: int,
    db: AsyncSession = Depends(get_db),
) -> Alert:
    return await _get_alert_or_404(db, alert_id)


@router.put("/api/alerts/{alert_id}", response_model=AlertResponse)
async def update_alert(
    alert_id: int,
    alert_data: AlertUpdate,
    db: AsyncSession = Depends(get_db),
) -> Alert:
    alert = await _get_alert_or_404(db, alert_id)
    update_data = alert_data.model_dump(exclude_unset=True)

    min_price = update_data.get("min_price", alert.min_price)
    max_price = update_data.get("max_price", alert.max_price)
    if min_price >= max_price:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="min_price max_price değerinden küçük olmalı",
        )

    for field_name, value in update_data.items():
        setattr(alert, field_name, value)

    await db.commit()
    await db.refresh(alert)
    return alert


@router.delete("/api/alerts/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_alert(
    alert_id: int,
    db: AsyncSession = Depends(get_db),
) -> Response:
    alert = await _get_alert_or_404(db, alert_id)
    await db.delete(alert)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/api/logs", response_model=list[TriggerLogResponse])
async def list_trigger_logs(
    db: AsyncSession = Depends(get_db),
) -> list[TriggerLog]:
    result = await db.execute(
        select(TriggerLog).order_by(TriggerLog.created_at.desc())
    )
    return list(result.scalars().all())


def _validate_rag_upload(payload: object) -> RAGUploadRequest:
    try:
        return RAGUploadRequest.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.errors(include_context=False),
        ) from exc


@router.post("/api/rag/upload", response_model=RAGUploadResponse)
async def upload_rag_document(request: Request) -> RAGUploadResponse:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    if media_type == "application/json":
        try:
            payload = await request.json()
        except (JSONDecodeError, UnicodeDecodeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Geçersiz JSON",
            ) from exc
        document = _validate_rag_upload(payload)
    elif media_type == "multipart/form-data":
        form = await request.form()
        uploaded_file = form.get("file")
        if not isinstance(uploaded_file, StarletteUploadFile):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Bir .txt veya .md dosyası gerekli",
            )
        suffix = Path(uploaded_file.filename or "").suffix.lower()
        if suffix not in {".txt", ".md"}:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Yalnızca .txt ve .md dosyaları desteklenir",
            )

        content = await uploaded_file.read(MAX_DOCUMENT_BYTES + 1)
        if len(content) > MAX_DOCUMENT_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Dosya boyutu 1 MB sınırını aşıyor",
            )
        try:
            decoded_text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Dosya UTF-8 biçiminde olmalı",
            ) from exc

        supplied_title = form.get("title")
        title = (
            supplied_title
            if isinstance(supplied_title, str) and supplied_title.strip()
            else Path(uploaded_file.filename or "strategy").stem
        )
        document = _validate_rag_upload({"title": title, "content": decoded_text})
    else:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="JSON veya multipart/form-data gerekli",
        )

    result = await ingest_strategy(document.title, document.content)
    return RAGUploadResponse.model_validate(result)


@router.get("/api/rag/search", response_model=list[RAGSearchResult])
async def search_rag_documents(
    q: str = Query(min_length=1, max_length=2_000),
) -> list[dict[str, float | str]]:
    return await semantic_search(q)


@router.post(
    "/api/analyze/test",
    response_model=MarketAnalysisTestResponse,
)
async def test_market_analysis(
    request: MarketAnalysisTestRequest,
) -> MarketAnalysisTestResponse:
    scraped_news = await scrape_market_news(request.symbol, request.url)
    search_query = (
        f"{request.symbol} {request.threshold_info} {scraped_news['text']}"
    )
    matches = await semantic_search(search_query)
    rag_context = "\n\n".join(
        f"{match['title']}: {match['text']}" for match in matches
    )

    try:
        analysis = await analyze_market_event(
            symbol=request.symbol,
            current_price=request.current_price,
            threshold_info=request.threshold_info,
            scraped_news=scraped_news["text"],
            rag_context=rag_context,
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    return MarketAnalysisTestResponse(
        scraped_news=scraped_news,
        rag_matches=matches,
        rag_score=matches[0]["score"] if matches else 0.0,
        analysis=analysis,
    )


@router.get(
    "/api/market/history",
    response_model=list[MarketHistoryResponse],
)
async def read_market_history(
    symbol: str = Query(default="BTC", min_length=1, max_length=32),
    limit: int = Query(default=50, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
) -> list[MarketHistory]:
    result = await db.execute(
        select(MarketHistory)
        .where(MarketHistory.symbol == symbol.upper())
        .order_by(MarketHistory.recorded_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


@router.post("/api/agent/run-now")
async def run_agent_now(
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await run_monitoring_cycle(db)


@router.get("/api/telemetry")
async def read_telemetry(
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    start_of_day = datetime.now(UTC).replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )
    daily_records = await db.scalar(
        select(func.count(MarketHistory.id)).where(
            MarketHistory.recorded_at >= start_of_day
        )
    )
    return {
        **get_monitoring_state(),
        "daily_records": daily_records or 0,
        "cache": telemetry_cache.stats(),
    }


@router.get("/api/db/inspect", tags=["Database"], response_model=None)
async def inspect_cloud_database(
    format: str = Query(default="html"),
) -> HTMLResponse | JSONResponse:
    tables_data: dict[str, dict[str, Any]] = {}

    async with SessionLocal() as session:
        for table_name in ("market_history", "alerts", "trigger_logs"):
            cols_res = await session.execute(text(f"SHOW COLUMNS FROM {table_name}"))
            columns = [
                {
                    "name": col["Field"],
                    "type": str(col["Type"]).upper(),
                    "key": col["Key"],
                }
                for col in cols_res.mappings().all()
            ]
            total_count = (
                await session.execute(text(f"SELECT COUNT(*) FROM {table_name}"))
            ).scalar() or 0
            rows_res = await session.execute(
                text(f"SELECT * FROM {table_name} ORDER BY id DESC LIMIT 25")
            )
            rows = [dict(r) for r in rows_res.mappings().all()]
            tables_data[table_name] = {
                "columns": columns,
                "total_count": total_count,
                "rows": rows,
            }

    if format.lower() == "json":
        return JSONResponse(
            {
                "database": "Aiven Cloud MySQL 8.4 (defaultdb)",
                "tables": tables_data,
            }
        )

    tabs_html: list[str] = []
    panels_html: list[str] = []

    for idx, (table_name, info) in enumerate(tables_data.items()):
        active_cls = "active" if idx == 0 else ""
        display_style = "block" if idx == 0 else "none"
        tabs_html.append(
            f'<button class="tab-btn {active_cls}" '
            f"onclick=\"showTable('{table_name}', this)\">"
            f"<span>{table_name}</span>"
            f'<span class="badge">{info["total_count"]} kayıt</span>'
            f"</button>"
        )

        th_parts: list[str] = []
        for c in info["columns"]:
            pk_badge = ' <span class="pk-tag">PK</span>' if c["key"] == "PRI" else ""
            th_parts.append(
                f'<th><div class="col-name">{escape(c["name"])}{pk_badge}'
                f'</div><div class="col-type">{escape(c["type"])}</div></th>'
            )
        th_cells = "".join(th_parts)

        if info["rows"]:
            body_rows = []
            for row in info["rows"]:
                tds = []
                for c in info["columns"]:
                    val = row.get(c["name"])
                    cell_text = "NULL" if val is None else str(val)
                    null_cls = ' class="null-val"' if val is None else ""
                    tds.append(f"<td{null_cls}>{escape(cell_text)}</td>")
                body_rows.append(f"<tr>{''.join(tds)}</tr>")
            tbody_html = "".join(body_rows)
        else:
            col_span = max(len(info["columns"]), 1)
            tbody_html = (
                f'<tr><td colspan="{col_span}" class="empty-row">'
                "Bu tabloda henüz kayıt bulunmuyor. Arayüzden alarm ekleyerek veya test çalıştırarak kayıt oluşturabilirsiniz."
                "</td></tr>"
            )

        panels_html.append(
            f"""
            <div id="panel-{table_name}" class="table-panel" style="display:{display_style}">
              <div class="sql-bar">
                <span class="sql-label">SQL SORGUSU</span>
                <code>SELECT * FROM {table_name} ORDER BY id DESC LIMIT 25;</code>
                <span class="row-summary">Toplam: <strong>{info["total_count"]}</strong> satır</span>
              </div>
              <div class="table-wrap">
                <table>
                  <thead><tr>{th_cells}</tr></thead>
                  <tbody>{tbody_html}</tbody>
                </table>
              </div>
            </div>
            """
        )

    html_page = f"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AurumPulse 3D · Aiven Cloud MySQL Veritabanı Gezgini</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #f8fafc;
      color: #0f172a;
    }}
    .topbar {{
      background: #0f172a;
      color: #f8fafc;
      padding: 18px 28px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      border-bottom: 3px solid #d97706;
    }}
    .title-group h1 {{
      margin: 0;
      font-size: 19px;
      font-weight: 700;
      letter-spacing: 0.3px;
    }}
    .title-group p {{
      margin: 4px 0 0;
      font-size: 12px;
      color: #94a3b8;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    }}
    .status-group {{
      display: flex;
      align-items: center;
      gap: 10px;
    }}
    .status-pill {{
      background: #064e3b;
      color: #6ee7b7;
      border: 1px solid #059669;
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
    }}
    .refresh-btn {{
      background: #d97706;
      color: #ffffff;
      border: none;
      padding: 8px 14px;
      border-radius: 8px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
    }}
    .refresh-btn:hover {{ background: #b45309; }}
    .container {{
      max-width: 1280px;
      margin: 24px auto;
      padding: 0 20px;
    }}
    .tabs {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-bottom: 16px;
    }}
    .tab-btn {{
      background: #ffffff;
      border: 1px solid #cbd5e1;
      color: #334155;
      padding: 10px 16px;
      border-radius: 10px;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      display: flex;
      align-items: center;
      gap: 8px;
    }}
    .tab-btn.active {{
      background: #0f172a;
      color: #ffffff;
      border-color: #0f172a;
    }}
    .badge {{
      background: #e2e8f0;
      color: #0f172a;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 12px;
    }}
    .tab-btn.active .badge {{
      background: #d97706;
      color: #ffffff;
    }}
    .table-panel {{
      background: #ffffff;
      border: 1px solid #e2e8f0;
      border-radius: 12px;
      overflow: hidden;
      box-shadow: 0 4px 16px rgba(15, 23, 42, 0.05);
    }}
    .sql-bar {{
      background: #f1f5f9;
      padding: 12px 18px;
      border-bottom: 1px solid #e2e8f0;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 12px;
      font-size: 13px;
    }}
    .sql-label {{
      background: #0f172a;
      color: #f8fafc;
      padding: 3px 8px;
      border-radius: 5px;
      font-size: 11px;
      font-weight: 700;
    }}
    .sql-bar code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      color: #0f172a;
      font-weight: 600;
    }}
    .row-summary {{
      margin-left: auto;
      color: #475569;
    }}
    .table-wrap {{
      overflow-x: auto;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
    }}
    th {{
      background: #f8fafc;
      text-align: left;
      padding: 12px 14px;
      border-bottom: 2px solid #cbd5e1;
      white-space: nowrap;
    }}
    .col-name {{
      font-weight: 700;
      color: #0f172a;
    }}
    .col-type {{
      font-size: 11px;
      font-weight: 500;
      color: #64748b;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      margin-top: 2px;
    }}
    .pk-tag {{
      background: #fef3c7;
      color: #92400e;
      border: 1px solid #f59e0b;
      font-size: 10px;
      padding: 1px 5px;
      border-radius: 4px;
      margin-left: 4px;
    }}
    td {{
      padding: 10px 14px;
      border-bottom: 1px solid #e2e8f0;
      color: #1e293b;
      max-width: 340px;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }}
    tr:hover td {{ background: #f8fafc; }}
    .null-val {{ color: #94a3b8; font-style: italic; }}
    .empty-row {{
      text-align: center;
      padding: 32px;
      color: #64748b;
    }}
  </style>
</head>
<body>
  <div class="topbar">
    <div class="title-group">
      <h1>AURUMPULSE 3D · Bulut İlişkisel Veritabanı Yönetimi</h1>
      <p>Host: mysql-6149f72-aurumpulse-db.h.aivencloud.com:16943 · DB: defaultdb · SSL/TLS Aktif</p>
    </div>
    <div class="status-group">
      <span class="status-pill">● Aiven MySQL 8.4 Bağlı</span>
      <button class="refresh-btn" onclick="location.reload()">Tabloları Yenile</button>
    </div>
  </div>
  <div class="container">
    <div class="tabs">{''.join(tabs_html)}</div>
    {''.join(panels_html)}
  </div>
  <script>
    function showTable(name, btn) {{
      document.querySelectorAll('.table-panel').forEach(p => p.style.display = 'none');
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      document.getElementById('panel-' + name).style.display = 'block';
      btn.classList.add('active');
    }}
  </script>
</body>
</html>"""
    return HTMLResponse(content=html_page)