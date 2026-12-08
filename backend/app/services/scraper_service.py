import asyncio
import ipaddress
import logging
import socket
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup


logger = logging.getLogger(__name__)
MAX_HTML_BYTES = 1_000_000
DEFAULT_NEWS_URLS = {
    "BTC": "https://news.google.com/rss/search?q=Bitcoin+market+news&hl=en-US&gl=US&ceid=US:en",
    "XAU": "https://news.google.com/rss/search?q=gold+price+market+news&hl=en-US&gl=US&ceid=US:en",
    "USDTRY": "https://news.google.com/rss/search?q=USD+TRY+exchange+rate+news&hl=en-US&gl=US&ceid=US:en",
    "EURTRY": "https://news.google.com/rss/search?q=EUR+TRY+exchange+rate+news&hl=en-US&gl=US&ceid=US:en",
}


def _fallback_summary(symbol: str) -> dict[str, str]:
    return {
        "symbol": symbol,
        "title": f"{symbol} haber özeti",
        "text": f"{symbol} için haber kaynağı şu anda erişilebilir değil.",
        "source": "fallback",
    }


async def _validate_public_url(url: str) -> str:
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise ValueError("Yalnızca kimlik bilgisi içermeyen HTTP(S) adresleri desteklenir")

    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Yerel adreslere erişilemez")

    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        loop = asyncio.get_running_loop()
        try:
            addresses = await asyncio.wait_for(
                loop.getaddrinfo(
                    host,
                    parsed.port or (443 if parsed.scheme == "https" else 80),
                    type=socket.SOCK_STREAM,
                ),
                timeout=3.0,
            )
        except (OSError, TimeoutError) as exc:
            raise ValueError("Kaynak adresi çözümlenemedi") from exc
        resolved_ips = {
            ipaddress.ip_address(address[4][0].split("%", 1)[0])
            for address in addresses
        }
    else:
        resolved_ips = {literal_ip}

    if not resolved_ips or any(not address.is_global for address in resolved_ips):
        raise ValueError("Yerel veya özel ağ adreslerine erişilemez")
    return url


async def scrape_market_news(
    symbol: str,
    custom_url: str | None = None,
) -> dict[str, str]:
    normalized_symbol = symbol.upper()
    url = custom_url or DEFAULT_NEWS_URLS.get(normalized_symbol)
    if url is None:
        return _fallback_summary(normalized_symbol)

    try:
        safe_url = await _validate_public_url(url)
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(8.0),
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": "Aurumpulse/1.0"},
        ) as client:
            async with client.stream("GET", safe_url) as response:
                response.raise_for_status()
                content = bytearray()
                async for part in response.aiter_bytes():
                    remaining = MAX_HTML_BYTES - len(content)
                    if remaining <= 0:
                        break
                    content.extend(part[:remaining])
                    if len(part) > remaining:
                        break

        soup = BeautifulSoup(bytes(content), "html.parser")
        for element in soup.select("script, style, nav, footer, aside"):
            element.decompose()

        title_element = soup.find("title")
        title = (
            title_element.get_text(" ", strip=True)
            if title_element is not None
            else urlsplit(safe_url).hostname or normalized_symbol
        )
        text = soup.get_text(" ", strip=True)[:2500]
        if not text:
            return _fallback_summary(normalized_symbol)

        return {
            "symbol": normalized_symbol,
            "title": title[:250],
            "text": text,
            "source": urlsplit(safe_url).hostname or "",
        }
    except (httpx.HTTPError, OSError, TimeoutError, ValueError) as exc:
        logger.warning("Market news scrape failed for %s: %s", normalized_symbol, exc)
        return _fallback_summary(normalized_symbol)
