import asyncio
import logging
import math
import re
from dataclasses import dataclass
from time import perf_counter
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.cache import TelemetryCache
from app.core.database import SessionLocal
from app.models.schemas import AssetSymbol, MarketPriceResponse


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class MarketQuote:
    price: float
    change_24h: float
    high_24h: float = 0.0
    low_24h: float = 0.0
    volume_24h: float = 0.0


telemetry_cache: TelemetryCache[MarketQuote] = TelemetryCache()
LAST_KNOWN_QUOTES: dict[str, MarketQuote] = {}

SYMBOLS: tuple[AssetSymbol, ...] = ("BTC", "XAU", "USDTRY", "EURTRY")
REQUEST_TIMEOUT = 10.0
REQUEST_HEADERS = {"User-Agent": "Mozilla/5.0"}
YAHOO_SYMBOLS = {
    "BTC": "BTC-USD",
    "XAU": "XAUUSD=X",
    "USDTRY": "USDTRY=X",
    "EURTRY": "EURTRY=X",
}


class MarketDataUnavailable(RuntimeError):
    pass


def _positive_number(value: Any) -> float:
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise ValueError("Fiyat geçerli bir pozitif sayı olmalı")
    return number


def _percentage(value: Any) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Değişim geçerli bir sayı olmalı")
    return number


def _nonnegative_number(value: Any) -> float:
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError("Değer geçerli, negatif olmayan bir sayı olmalı")
    return number


async def _load_latest_quote_from_db(symbol: str) -> MarketQuote | None:
    """Tüm canlı API'ler başarısız olursa MySQL market_history tablosundaki en son kaydı döndürür."""
    try:
        async with SessionLocal() as session:
            result = await session.execute(
                text(
                    "SELECT * FROM market_history "
                    "WHERE symbol = :symbol "
                    "ORDER BY id DESC LIMIT 1"
                ),
                {"symbol": symbol.upper()},
            )
            row = result.mappings().first()
            if not row or row.get("price") is None:
                return None

            price = _positive_number(row["price"])
            change_raw = row.get("change_24h")
            high_raw = row.get("high_24h")
            low_raw = row.get("low_24h")
            vol_raw = row.get("volume_24h")

            return MarketQuote(
                price=price,
                change_24h=_percentage(change_raw) if change_raw is not None else 0.0,
                high_24h=_positive_number(high_raw) if high_raw else price,
                low_24h=_positive_number(low_raw) if low_raw else price,
                volume_24h=_nonnegative_number(vol_raw) if vol_raw is not None else 0.0,
            )
    except (SQLAlchemyError, ValueError, TypeError) as exc:
        logger.warning("Database fallback lookup failed for %s: %s", symbol, exc)
        return None


async def _get_fallback_quote(symbol: str) -> MarketQuote | None:
    normalized = symbol.strip().upper()
    if normalized in LAST_KNOWN_QUOTES:
        logger.info("Using last known in-memory quote for %s", normalized)
        return LAST_KNOWN_QUOTES[normalized]

    db_quote = await _load_latest_quote_from_db(normalized)
    if db_quote is not None:
        logger.info("Using latest database quote for %s (price=%.4f)", normalized, db_quote.price)
        LAST_KNOWN_QUOTES[normalized] = db_quote
        return db_quote

    return None


async def _get_json(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, str] | None = None,
) -> dict[str, Any]:
    response = await client.get(url, params=params)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Beklenmeyen API yanıtı")
    return payload


async def _fetch_binance_quote(
    client: httpx.AsyncClient,
    market_symbol: str,
) -> MarketQuote:
    payload = await _get_json(
        client,
        "https://data-api.binance.vision/api/v3/ticker/24hr",
        {"symbol": market_symbol},
    )
    return MarketQuote(
        price=_positive_number(payload["lastPrice"]),
        change_24h=_percentage(payload["priceChangePercent"]),
        high_24h=_positive_number(payload["highPrice"]),
        low_24h=_positive_number(payload["lowPrice"]),
        volume_24h=_nonnegative_number(payload["quoteVolume"]),
    )


async def _try_binance_quote(
    client: httpx.AsyncClient,
    market_symbol: str,
) -> MarketQuote | None:
    try:
        return await _fetch_binance_quote(client, market_symbol)
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        logger.warning("Binance %s quote unavailable: %s", market_symbol, exc)
        return None


async def _fetch_bitcoin_quote(client: httpx.AsyncClient) -> MarketQuote:
    try:
        return await _fetch_binance_quote(client, "BTCUSDT")
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        logger.warning("Binance BTC quote unavailable: %s", exc)

    try:
        return await _fetch_yahoo_quote(client, "BTC-USD")
    except MarketDataUnavailable as exc:
        logger.warning("Yahoo BTC fallback unavailable: %s", exc)

    try:
        payload = await _get_json(
            client,
            "https://api.coingecko.com/api/v3/coins/bitcoin/market_chart",
            {"vs_currency": "usd", "days": "1"},
        )
        prices = payload["prices"]
        volumes = payload["total_volumes"]
        if not isinstance(prices, list) or not prices:
            raise ValueError("CoinGecko fiyat geçmişi boş")
        price_values = [_positive_number(item[1]) for item in prices]
        price = price_values[-1]
        first_price = price_values[0]
        volume = (
            _nonnegative_number(volumes[-1][1])
            if isinstance(volumes, list) and volumes
            else 0.0
        )
        return MarketQuote(
            price=price,
            change_24h=_percentage((price / first_price - 1) * 100),
            high_24h=max(price_values),
            low_24h=min(price_values),
            volume_24h=volume,
        )
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        logger.warning("CoinGecko BTC fallback unavailable: %s", exc)

    fallback = await _get_fallback_quote("BTC")
    if fallback is not None:
        return fallback

    raise MarketDataUnavailable("BTC fiyatı alınamadı")


async def _fetch_exchange_rate_quote(
    client: httpx.AsyncClient,
    base: str,
    target: str,
) -> MarketQuote:
    payload = await _get_json(
        client,
        f"https://open.er-api.com/v6/latest/{base}",
    )
    rates = payload["rates"]
    if not isinstance(rates, dict):
        raise ValueError("Beklenmeyen döviz kuru yanıtı")
    price = _positive_number(rates[target])
    return MarketQuote(
        price=price,
        change_24h=0.0,
        high_24h=price,
        low_24h=price,
    )


async def _fetch_gold_exchange_rate_quote(
    client: httpx.AsyncClient,
) -> MarketQuote:
    payload = await _get_json(
        client,
        "https://open.er-api.com/v6/latest/USD",
    )
    rates = payload["rates"]
    if not isinstance(rates, dict):
        raise ValueError("Beklenmeyen döviz kuru yanıtı")
    price = _positive_number(1 / _positive_number(rates["XAU"]))
    return MarketQuote(
        price=price,
        change_24h=0.0,
        high_24h=price,
        low_24h=price,
    )


async def _fetch_coingecko_gold_quote(
    client: httpx.AsyncClient,
) -> MarketQuote:
    payload = await _get_json(
        client,
        "https://api.coingecko.com/api/v3/simple/price",
        {
            "ids": "pax-gold",
            "vs_currencies": "usd",
            "include_24hr_change": "true",
        },
    )
    gold = payload["pax-gold"]
    price = _positive_number(gold["usd"])
    return MarketQuote(
        price=price,
        change_24h=_percentage(gold.get("usd_24h_change") or 0.0),
        high_24h=price,
        low_24h=price,
    )


async def _fetch_yahoo_quote(
    client: httpx.AsyncClient,
    yahoo_symbol: str,
) -> MarketQuote:
    try:
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            f"{quote(yahoo_symbol, safe='')}"
        )
        payload = await _get_json(
            client,
            url,
            {"range": "1d", "interval": "5m"},
        )
        chart = payload["chart"]
        results = chart["result"]
        if not isinstance(results, list) or not results:
            raise ValueError("Yahoo Finance fiyat yanıtı boş")

        result = results[0]
        meta = result["meta"]
        quote_data = result.get("indicators", {}).get("quote", [{}])[0]
        closes = quote_data.get("close", [])
        valid_closes = (
            [value for value in closes if value is not None]
            if isinstance(closes, list)
            else []
        )
        current_value = meta.get("regularMarketPrice")
        if current_value is None and valid_closes:
            current_value = valid_closes[-1]
        price = _positive_number(current_value)

        previous_value = meta.get("chartPreviousClose") or meta.get("previousClose")
        if previous_value is None and len(valid_closes) > 1:
            previous_value = valid_closes[-2]
        change = 0.0
        if previous_value is not None:
            previous_price = _positive_number(previous_value)
            change = _percentage((price / previous_price - 1) * 100)

        highs = quote_data.get("high", [])
        lows = quote_data.get("low", [])
        volumes = quote_data.get("volume", [])
        valid_highs = [value for value in highs if value is not None]
        valid_lows = [value for value in lows if value is not None]
        valid_volumes = [value for value in volumes if value is not None]
        high_24h = _positive_number(
            meta.get("regularMarketDayHigh")
            or (max(valid_highs) if valid_highs else price)
        )
        low_24h = _positive_number(
            meta.get("regularMarketDayLow")
            or (min(valid_lows) if valid_lows else price)
        )
        volume_24h = _nonnegative_number(
            meta.get("regularMarketVolume")
            if meta.get("regularMarketVolume") is not None
            else sum(valid_volumes)
        )
        return MarketQuote(
            price=price,
            change_24h=change,
            high_24h=high_24h,
            low_24h=low_24h,
            volume_24h=volume_24h,
        )
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        logger.warning("Yahoo Finance quote unavailable for %s: %s", yahoo_symbol, exc)
        raise MarketDataUnavailable(
            f"{yahoo_symbol} fiyatı alınamadı"
        ) from exc


async def _fetch_currency_quotes(
    client: httpx.AsyncClient,
) -> dict[AssetSymbol, MarketQuote]:
    paxg_usdt, usdt_try, eur_usdt = await asyncio.gather(
        _try_binance_quote(client, "PAXGUSDT"),
        _try_binance_quote(client, "USDTTRY"),
        _try_binance_quote(client, "EURUSDT"),
    )

    # 1. USDTRY
    if usdt_try is None:
        try:
            usdt_try = await _fetch_exchange_rate_quote(client, "USD", "TRY")
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            try:
                usdt_try = await _fetch_yahoo_quote(client, "USDTRY=X")
            except MarketDataUnavailable:
                usdt_try = await _get_fallback_quote("USDTRY")

    if usdt_try is None:
        raise MarketDataUnavailable("USDTRY fiyatı alınamadı")

    # 2. EURTRY
    eur_try_quote: MarketQuote | None = None
    if eur_usdt is not None:
        eur_try_quote = MarketQuote(
            price=_positive_number(eur_usdt.price * usdt_try.price),
            change_24h=_percentage(
                (
                    (1 + eur_usdt.change_24h / 100)
                    * (1 + usdt_try.change_24h / 100)
                    - 1
                )
                * 100
            ),
            high_24h=_positive_number(eur_usdt.high_24h * usdt_try.high_24h),
            low_24h=_positive_number(eur_usdt.low_24h * usdt_try.low_24h),
            volume_24h=_nonnegative_number(
                eur_usdt.volume_24h * usdt_try.price
            ),
        )
    else:
        try:
            eur_try_quote = await _fetch_exchange_rate_quote(client, "EUR", "TRY")
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            try:
                eur_try_quote = await _fetch_yahoo_quote(client, "EURTRY=X")
            except MarketDataUnavailable:
                eur_try_quote = await _get_fallback_quote("EURTRY")

    if eur_try_quote is None:
        raise MarketDataUnavailable("EURTRY fiyatı alınamadı")

    # 3. XAU (Altın)
    xau_quote: MarketQuote | None = paxg_usdt
    if xau_quote is None:
        try:
            xau_quote = await _fetch_gold_exchange_rate_quote(client)
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            try:
                xau_quote = await _fetch_yahoo_quote(client, "XAUUSD=X")
            except MarketDataUnavailable:
                try:
                    xau_quote = await _fetch_coingecko_gold_quote(client)
                except (httpx.HTTPError, KeyError, TypeError, ValueError):
                    xau_quote = await _get_fallback_quote("XAU")

    if xau_quote is None:
        raise MarketDataUnavailable("XAU fiyatı alınamadı")

    return {
        "XAU": xau_quote,
        "USDTRY": usdt_try,
        "EURTRY": eur_try_quote,
    }


async def get_live_prices() -> list[MarketPriceResponse]:
    cached: dict[AssetSymbol, MarketQuote] = {}
    misses: list[AssetSymbol] = []
    cache_latencies: dict[AssetSymbol, float] = {}

    for symbol in SYMBOLS:
        result = telemetry_cache.get(symbol)
        cache_latencies[symbol] = result.latency_ms
        if (
            result.cache_status == "HIT"
            and result.value is not None
            and result.value.price > 0
        ):
            cached[symbol] = result.value
        else:
            misses.append(symbol)

    network_latency_ms = 0.0
    if misses:
        started_at = perf_counter()
        async with httpx.AsyncClient(
            timeout=REQUEST_TIMEOUT,
            headers=REQUEST_HEADERS,
        ) as client:
            bitcoin_quote, currency_quotes = await asyncio.gather(
                _fetch_bitcoin_quote(client),
                _fetch_currency_quotes(client),
            )
        network_latency_ms = (perf_counter() - started_at) * 1000
        quotes = {"BTC": bitcoin_quote, **currency_quotes}
        for symbol in misses:
            quote_item = quotes[symbol]
            if quote_item.price <= 0:
                raise MarketDataUnavailable(f"{symbol} fiyatı alınamadı")
            telemetry_cache.set(symbol, quote_item)
            LAST_KNOWN_QUOTES[symbol] = quote_item
            cached[symbol] = quote_item

    return [
        MarketPriceResponse(
            symbol=symbol,
            price=cached[symbol].price,
            change_24h=cached[symbol].change_24h,
            high_24h=cached[symbol].high_24h,
            low_24h=cached[symbol].low_24h,
            volume_24h=cached[symbol].volume_24h,
            cache_status="HIT" if symbol not in misses else "MISS",
            latency_ms=(
                cache_latencies[symbol]
                if symbol not in misses
                else network_latency_ms
            ),
        )
        for symbol in SYMBOLS
    ]


async def fetch_symbol_price(symbol: str) -> MarketQuote:
    normalized_symbol = symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9.^=_-]{1,32}", normalized_symbol):
        raise ValueError("Geçersiz piyasa sembolü")

    cached = telemetry_cache.get(normalized_symbol)
    if (
        cached.cache_status == "HIT"
        and cached.value is not None
        and cached.value.price > 0
    ):
        return cached.value

    yahoo_symbol = YAHOO_SYMBOLS.get(normalized_symbol, normalized_symbol)
    quote_data: MarketQuote | None = None
    try:
        async with httpx.AsyncClient(
            timeout=REQUEST_TIMEOUT,
            headers=REQUEST_HEADERS,
        ) as client:
            quote_data = await _fetch_yahoo_quote(client, yahoo_symbol)
    except (httpx.HTTPError, MarketDataUnavailable) as exc:
        logger.warning("Live quote unavailable for %s, checking fallback: %s", normalized_symbol, exc)
        quote_data = await _get_fallback_quote(normalized_symbol)

    if quote_data is None or quote_data.price <= 0:
        raise MarketDataUnavailable(f"{normalized_symbol} fiyatı alınamadı")

    telemetry_cache.set(normalized_symbol, quote_data)
    LAST_KNOWN_QUOTES[normalized_symbol] = quote_data
    return quote_data