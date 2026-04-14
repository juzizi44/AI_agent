"""State definitions for sequential market research workflow."""

from typing import Any, Dict, List, TypedDict
from langgraph.graph import MessagesState

class MarketResearchState(MessagesState):
    """Sequential workflow state."""

    input: str
    bvid: str
    video_profile: Dict[str, Any]
    keywords: List[str]
    news_bundle: Dict[str, Any]
    comments_analysis: Dict[str, Any]
    knowledge_result: Dict[str, Any]
    stream_queue: Any
    response: str
    error: str
