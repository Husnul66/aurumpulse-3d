from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.models.schemas import MarketAnalysisJSON
from app.services.llm_service import analyze_market_event
from app.services.notify_service import capture_3d_snapshot, send_alert_email
from app.services.rag_service import semantic_search
from app.services.scraper_service import scrape_market_news


class AgentState(TypedDict):
    alert_id: int
    symbol: str
    current_price: float
    min_price: float
    max_price: float
    email: str
    is_triggered: bool
    direction: str
    scraped_news: str
    rag_context: str
    analysis_json: MarketAnalysisJSON | None
    screenshot_path: str | None
    email_sent: bool
    visited_nodes: list[str]


def check_price(state: AgentState) -> dict[str, object]:
    price = state["current_price"]
    direction = ""
    is_triggered = False
    if price > state["max_price"]:
        direction = "ABOVE"
        is_triggered = True
    elif price < state["min_price"]:
        direction = "BELOW"
        is_triggered = True

    return {
        "is_triggered": is_triggered,
        "direction": direction,
        "visited_nodes": [*state["visited_nodes"], "check_price"],
    }


def route_threshold(state: AgentState) -> Literal["gather_context", "end"]:
    return "gather_context" if state["is_triggered"] else "end"


async def gather_context(state: AgentState) -> dict[str, object]:
    news = await scrape_market_news(state["symbol"])
    matches = await semantic_search(f"{state['symbol']} risk stratejisi")
    rag_context = "\n\n".join(
        f"{match['title']}: {match['text']}" for match in matches
    )
    return {
        "scraped_news": news["text"],
        "rag_context": rag_context,
        "visited_nodes": [*state["visited_nodes"], "gather_context"],
    }


async def synthesize_ai(state: AgentState) -> dict[str, object]:
    threshold_info = (
        f"{state['direction']} threshold: "
        f"{state['max_price'] if state['direction'] == 'ABOVE' else state['min_price']}"
    )
    analysis = await analyze_market_event(
        symbol=state["symbol"],
        current_price=state["current_price"],
        threshold_info=threshold_info,
        scraped_news=state["scraped_news"],
        rag_context=state["rag_context"],
    )
    return {
        "analysis_json": analysis,
        "visited_nodes": [*state["visited_nodes"], "synthesize_ai"],
    }


async def notify_user(state: AgentState) -> dict[str, object]:
    analysis = state["analysis_json"]
    if analysis is None:
        raise RuntimeError("Market analysis is missing for a triggered alert")

    screenshot_path = await capture_3d_snapshot(
        alert_id=state["alert_id"],
        symbol=state["symbol"],
        price=state["current_price"],
        direction=state["direction"],
    )
    email_sent = await send_alert_email(
        to_email=state["email"],
        symbol=state["symbol"],
        current_price=state["current_price"],
        min_price=state["min_price"],
        max_price=state["max_price"],
        direction=state["direction"],
        analysis=analysis,
        screenshot_path=screenshot_path,
    )
    return {
        "screenshot_path": screenshot_path,
        "email_sent": email_sent,
        "visited_nodes": [*state["visited_nodes"], "notify_user"],
    }


workflow = StateGraph(AgentState)
workflow.add_node("check_price", check_price)
workflow.add_node("gather_context", gather_context)
workflow.add_node("synthesize_ai", synthesize_ai)
workflow.add_node("notify_user", notify_user)
workflow.add_edge(START, "check_price")
workflow.add_conditional_edges(
    "check_price",
    route_threshold,
    {"gather_context": "gather_context", "end": END},
)
workflow.add_edge("gather_context", "synthesize_ai")
workflow.add_edge("synthesize_ai", "notify_user")
workflow.add_edge("notify_user", END)

sentinel_app = workflow.compile()
