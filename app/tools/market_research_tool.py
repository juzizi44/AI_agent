"""Tool for triggering market research workflow from user questions."""

from langchain_core.tools import tool
from loguru import logger

from app.services.ai_report import aireport_service


@tool
async def run_video_market_research(question: str, session_id: str = "default") -> str:
    """Run Bilibili video market research workflow from a user question.

    Use this tool when user asks to research a Bilibili video (usually containing BV id)
    and expects a structured report.
    """
    logger.info("run_video_market_research triggered: session_id={}", session_id)
    return await aireport_service.run_report(user_input=question, session_id=session_id)
