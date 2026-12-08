import asyncio
import base64
import logging
import os
import smtplib
import sys
from email.header import Header
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape
from pathlib import Path
from urllib.parse import urlencode

import httpx
from playwright.sync_api import sync_playwright

from app.core.config import settings
from app.models.schemas import MarketAnalysisJSON


logger = logging.getLogger(__name__)
SCREENSHOT_DIR = Path(__file__).resolve().parents[2] / "screenshots"


def _capture_3d_snapshot_sync(
    alert_id: int,
    symbol: str,
    price: float,
    direction: str,
) -> str | None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    query = urlencode(
        {
            "symbol": symbol,
            "price": str(price),
            "direction": direction,
        }
    )
    url = f"{settings.frontend_url.rstrip('/')}/snapshot/{alert_id}?{query}"
    screenshot_path = SCREENSHOT_DIR / f"alert_{alert_id}.png"

    try:
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                args=["--use-gl=angle", "--use-angle=swiftshader"],
            )
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 720})
                page.goto(url, wait_until="domcontentloaded", timeout=15_000)
                page.wait_for_timeout(2_500)
                page.screenshot(path=str(screenshot_path))
            finally:
                browser.close()
        return str(screenshot_path)
    except Exception as exc:
        logger.warning("3D snapshot unavailable for alert %s: %s", alert_id, exc)
        return None


async def capture_3d_snapshot(
    alert_id: int,
    symbol: str,
    price: float,
    direction: str,
) -> str | None:
    return await asyncio.to_thread(
        _capture_3d_snapshot_sync,
        alert_id,
        symbol,
        price,
        direction,
    )


def _send_via_webhook(
    webhook_url: str,
    to_email: str,
    symbol: str,
    html_body: str,
    screenshot_path: str | None,
    has_valid_screenshot: bool,
) -> bool:
    screenshot_b64: str | None = None
    if has_valid_screenshot and screenshot_path:
        try:
            screenshot_b64 = base64.b64encode(
                Path(screenshot_path).read_bytes()
            ).decode("ascii")
        except OSError as exc:
            logger.warning("Could not encode screenshot for webhook: %s", exc)

    try:
        resp = httpx.post(
            webhook_url,
            json={
                "to": to_email,
                "subject": f"AurumPulse 3D: {symbol} Fiyat Uyarısı",
                "html": html_body,
                "screenshot_base64": screenshot_b64,
            },
            follow_redirects=True,
            timeout=25.0,
        )
        resp.raise_for_status()
        body_text = resp.text.strip()
        if body_text.startswith("<!DOCTYPE") or "<html" in body_text.lower():
            raise RuntimeError(
                "Google Apps Script yetkilendirme hatası döndürdü; dağıtım izinlerini 'Herkes (Anyone)' olarak kontrol edin."
            )
        logger.info("Alert email delivered via HTTPS webhook to %s", to_email)
        return True
    except Exception as exc:
        logger.error("Alert email delivery failed for %s: %s", symbol, exc)
        return False


def _send_email_sync(
    to_email: str,
    symbol: str,
    current_price: float,
    min_price: float,
    max_price: float,
    direction: str,
    analysis: MarketAnalysisJSON,
    screenshot_path: str | None,
) -> bool:
    has_valid_screenshot = bool(
        screenshot_path and Path(screenshot_path).is_file()
    )
    crossed_threshold = "Üst eşik" if direction.upper() == "ABOVE" else "Alt eşik"
    sentiment_colors = {
        "BULLISH": "#16a34a",
        "BEARISH": "#dc2626",
        "NEUTRAL": "#64748b",
    }
    sentiment_color = sentiment_colors.get(
        analysis.sentiment.upper(), "#64748b"
    )
    image_html = (
        '<img src="cid:snapshot_img" alt="3D piyasa görünümü" '
        'style="display:block;width:100%;max-width:560px;border-radius:12px;'
        'margin-top:20px;border:1px solid #e2e8f0">'
        if has_valid_screenshot
        else ""
    )
    html_body = f"""\
<!doctype html>
<html lang="tr">
  <body style="margin:0;background:#f1f5f9;font-family:Arial,sans-serif;color:#0f172a">
    <div style="max-width:600px;margin:32px auto;padding:28px;background:#fff;border-radius:18px;box-shadow:0 10px 25px rgba(15,23,42,0.06)">
      <p style="margin:0;color:#d97706;font-size:12px;font-weight:bold;letter-spacing:1.5px">AURUMPULSE 3D · FİYAT UYARISI</p>
      <h1 style="margin:12px 0 20px;font-size:26px">{escape(symbol)} eşiği aştı</h1>
      <div style="padding:18px;background:#f8fafc;border-radius:12px;border:1px solid #e2e8f0">
        <p style="margin:0 0 8px"><strong>Kırılan eşik:</strong> {escape(crossed_threshold)} · {min_price:,.4f} – {max_price:,.4f}</p>
        <p style="margin:0 0 8px"><strong>Anlık fiyat:</strong> {current_price:,.4f}</p>
        <p style="margin:0"><strong>Gemini duygu:</strong>
          <span style="display:inline-block;padding:4px 12px;border-radius:999px;
          background:{sentiment_color};color:#fff;font-size:12px;font-weight:bold">{escape(analysis.sentiment)}</span>
        </p>
      </div>
      <h2 style="font-size:16px;margin:22px 0 8px">Neden özeti</h2>
      <p style="line-height:1.6;color:#334155">{escape(analysis.reason_summary)}</p>
      <h2 style="font-size:16px;margin:22px 0 8px">Öneri</h2>
      <p style="line-height:1.6;color:#334155">{escape(analysis.action_recommendation)}</p>
      <p style="color:#64748b;font-size:12px">Risk seviyesi: {escape(analysis.risk_level)}</p>
      {image_html}
    </div>
  </body>
</html>"""

    webhook_url = (
        getattr(settings, "email_webhook_url", None)
        or os.getenv("EMAIL_WEBHOOK_URL", "")
    ).strip()
    if webhook_url:
        return _send_via_webhook(
            webhook_url=webhook_url,
            to_email=to_email,
            symbol=symbol,
            html_body=html_body,
            screenshot_path=screenshot_path,
            has_valid_screenshot=has_valid_screenshot,
        )

    smtp_user = (settings.smtp_user or "").strip()
    smtp_pass = (settings.smtp_pass or "").replace(" ", "").strip()

    if not smtp_user or not smtp_pass:
        logger.info(
            "Alert email simulation for %s at %.8g (SMTP credentials missing)",
            symbol,
            current_price,
        )
        return True

    message = MIMEMultipart("related")
    message["Subject"] = Header(f"AurumPulse 3D: {symbol} Fiyat Uyarısı", "utf-8")
    message["From"] = smtp_user
    message["To"] = to_email

    alternative = MIMEMultipart("alternative")
    alternative.attach(
        MIMEText(
            f"{symbol} fiyatı {current_price:.4f}. Kırılan eşik: {crossed_threshold}.",
            "plain",
            "utf-8",
        )
    )
    alternative.attach(MIMEText(html_body, "html", "utf-8"))
    message.attach(alternative)

    if has_valid_screenshot and screenshot_path:
        try:
            image = MIMEImage(Path(screenshot_path).read_bytes(), _subtype="png")
            image.add_header("Content-ID", "<snapshot_img>")
            image.add_header(
                "Content-Disposition",
                "inline",
                filename=Path(screenshot_path).name,
            )
            message.attach(image)
        except OSError as exc:
            logger.warning("Could not attach alert screenshot: %s", exc)

    try:
        with smtplib.SMTP(
            settings.smtp_host,
            settings.smtp_port,
            timeout=15,
        ) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(smtp_user, smtp_pass)
            server.sendmail(
                smtp_user,
                [to_email],
                message.as_string(),
            )
        logger.info("Alert email delivered via STARTTLS to %s", to_email)
        return True
    except (OSError, smtplib.SMTPException) as first_exc:
        logger.warning(
            "STARTTLS delivery failed (%s), retrying with SMTP_SSL on port 465...",
            first_exc,
        )
        try:
            with smtplib.SMTP_SSL(
                settings.smtp_host,
                465,
                timeout=15,
            ) as server:
                server.login(smtp_user, smtp_pass)
                server.sendmail(
                    smtp_user,
                    [to_email],
                    message.as_string(),
                )
            logger.info("Alert email delivered via SMTP_SSL to %s", to_email)
            return True
        except (OSError, smtplib.SMTPException) as ssl_exc:
            logger.exception(
                "Alert email delivery failed for %s: %s",
                symbol,
                ssl_exc,
            )
            return False


async def send_alert_email(
    to_email: str,
    symbol: str,
    current_price: float,
    min_price: float,
    max_price: float,
    direction: str,
    analysis: MarketAnalysisJSON,
    screenshot_path: str | None,
) -> bool:
    return await asyncio.to_thread(
        _send_email_sync,
        to_email,
        symbol,
        current_price,
        min_price,
        max_price,
        direction,
        analysis,
        screenshot_path,
    )
