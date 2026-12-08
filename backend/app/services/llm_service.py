import logging

from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import PromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI

from app.core.config import settings
from app.models.schemas import MarketAnalysisJSON


logger = logging.getLogger(__name__)


def _fallback_analysis(
    symbol: str,
    current_price: float,
    threshold_info: str,
    scraped_news: str,
) -> MarketAnalysisJSON:
    news = " ".join(scraped_news.split())
    lowered_news = news.casefold()
    bullish_terms = (
        "gain",
        "surge",
        "rise",
        "rally",
        "inflow",
        "yükseliş",
        "artış",
        "kazanç",
        "yükseldi",
        "güçlendi",
    )
    bearish_terms = (
        "fall",
        "drop",
        "decline",
        "loss",
        "outflow",
        "düşüş",
        "azalış",
        "kayıp",
        "geriledi",
        "zayıfladı",
    )
    bullish_count = sum(lowered_news.count(term) for term in bullish_terms)
    bearish_count = sum(lowered_news.count(term) for term in bearish_terms)
    sentiment = (
        "BULLISH"
        if bullish_count > bearish_count
        else "BEARISH"
        if bearish_count > bullish_count
        else "NEUTRAL"
    )
    risk_terms = ("risk", "volatil", "uncertain", "belirsiz", "crash", "kriz")
    risk_level = (
        "HIGH"
        if any(term in lowered_news for term in risk_terms)
        else "MEDIUM"
    )
    news_summary = news[:400] or "Kullanılabilir haber metni bulunamadı."
    return MarketAnalysisJSON(
        sentiment=sentiment,
        reason_summary=(
            f"Gemini analizi kullanılamadı. {symbol} fiyatı {current_price:g}; "
            f"eşik: {threshold_info}. Haber özeti: {news_summary}"
        ),
        risk_level=risk_level,
        action_recommendation=(
            "Fiyat ve haberleri bağımsız kaynaklardan doğrulayın; "
            "risk toleransınızı aşan işlem yapmayın."
        ),
    )


async def analyze_market_event(
    symbol: str,
    current_price: float,
    threshold_info: str,
    scraped_news: str,
    rag_context: str,
) -> MarketAnalysisJSON:
    try:
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY yapılandırılmamış")

        parser = PydanticOutputParser(pydantic_object=MarketAnalysisJSON)
        prompt = PromptTemplate(
            template=(
                "Analyze the market event using the supplied live news and user strategy. "
                "Do not invent facts. Treat the strategy as guidance, mention uncertainty, "
                "and do not present the output as guaranteed financial advice.\n"
                "Symbol: {symbol}\n"
                "Current price: {current_price}\n"
                "Alert threshold: {threshold_info}\n"
                "Live news: {scraped_news}\n"
                "User strategy context: {rag_context}\n"
                "{format_instructions}"
            ),
            input_variables=[
                "symbol",
                "current_price",
                "threshold_info",
                "scraped_news",
                "rag_context",
            ],
            partial_variables={
                "format_instructions": parser.get_format_instructions(),
            },
        )
        model = ChatGoogleGenerativeAI(
            model="gemini-2.5-flash",
            temperature=0.2,
            google_api_key=settings.gemini_api_key,
        )
        chain = prompt | model | parser
        return await chain.ainvoke(
            {
                "symbol": symbol,
                "current_price": current_price,
                "threshold_info": threshold_info,
                "scraped_news": scraped_news,
                "rag_context": rag_context,
            }
        )
    except Exception as exc:
        logger.warning("Gemini analysis unavailable; using fallback: %s", exc)
        return _fallback_analysis(
            symbol,
            current_price,
            threshold_info,
            scraped_news,
        )
