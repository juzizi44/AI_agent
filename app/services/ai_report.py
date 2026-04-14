"""Sequential LangGraph service for Bilibili market research."""

import asyncio
from typing import Any, AsyncGenerator, Dict

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from loguru import logger

from app.agent.aiops import (
    MarketResearchState,
    analyze_comments_node,
    collect_news_node,
    extract_keywords_node,
    fetch_video_profile_node,
    generate_report_node,
    parse_input_node,
    retrieve_knowledge_node,
)

NODE_PARSE_INPUT = "parse_input"
NODE_FETCH_VIDEO = "fetch_video_profile"
NODE_EXTRACT_KEYWORDS = "extract_keywords"
NODE_COLLECT_NEWS = "collect_news"
NODE_ANALYZE_COMMENTS = "analyze_comments"
NODE_RETRIEVE_KNOWLEDGE = "retrieve_knowledge"
NODE_GENERATE_REPORT = "generate_report"


class AIReportService:
    """Simple sequential workflow service."""

    def __init__(self, enable_checkpointer: bool = True) -> None:
        self.checkpointer = MemorySaver() if enable_checkpointer else None
        self.graph = self._build_graph()
        logger.info("AIReportService (sequential) initialized.")

    def _build_graph(self):
        workflow = StateGraph(MarketResearchState)
        workflow.add_node(NODE_PARSE_INPUT, parse_input_node)
        workflow.add_node(NODE_FETCH_VIDEO, fetch_video_profile_node)
        workflow.add_node(NODE_EXTRACT_KEYWORDS, extract_keywords_node)
        workflow.add_node(NODE_COLLECT_NEWS, collect_news_node)
        workflow.add_node(NODE_ANALYZE_COMMENTS, analyze_comments_node)
        workflow.add_node(NODE_RETRIEVE_KNOWLEDGE, retrieve_knowledge_node)
        workflow.add_node(NODE_GENERATE_REPORT, generate_report_node)

        workflow.set_entry_point(NODE_PARSE_INPUT)
        workflow.add_edge(NODE_PARSE_INPUT, NODE_FETCH_VIDEO)

        def route_after_fetch(state: MarketResearchState) -> str:
            if state.get("response"):
                return END
            return NODE_EXTRACT_KEYWORDS

        workflow.add_conditional_edges(
            NODE_FETCH_VIDEO,
            route_after_fetch,
            {NODE_EXTRACT_KEYWORDS: NODE_EXTRACT_KEYWORDS, END: END},
        )

        workflow.add_edge(NODE_EXTRACT_KEYWORDS, NODE_COLLECT_NEWS)
        workflow.add_edge(NODE_COLLECT_NEWS, NODE_ANALYZE_COMMENTS)
        workflow.add_edge(NODE_ANALYZE_COMMENTS, NODE_RETRIEVE_KNOWLEDGE)
        workflow.add_edge(NODE_RETRIEVE_KNOWLEDGE, NODE_GENERATE_REPORT)
        workflow.add_edge(NODE_GENERATE_REPORT, END)
        if self.checkpointer is not None:
            return workflow.compile(checkpointer=self.checkpointer)
        return workflow.compile()

    async def execute(self, user_input: str, session_id: str = "default") -> AsyncGenerator[Dict[str, Any], None]:
        stream_queue: asyncio.Queue = asyncio.Queue()
        event_queue: asyncio.Queue = asyncio.Queue()

        initial_state: MarketResearchState = {
            "messages": [HumanMessage(content=user_input)],
            "input": user_input,
            "bvid": "",
            "video_profile": {},
            "keywords": [],
            "news_bundle": {},
            "comments_analysis": {},
            "knowledge_result": {},
            "stream_queue": stream_queue,
            "response": "",
            "error": "",
        }
        config_dict = {"configurable": {"thread_id": session_id}}

        node_message = {
            NODE_PARSE_INPUT: "解析用户输入",
            NODE_FETCH_VIDEO: "获取视频基础信息",
            NODE_EXTRACT_KEYWORDS: "提取视频关键词",
            NODE_COLLECT_NEWS: "采集外部新闻线索",
            NODE_ANALYZE_COMMENTS: "分析视频评论",
            NODE_RETRIEVE_KNOWLEDGE: "检索知识库相关资料",
            NODE_GENERATE_REPORT: "生成最终调研报告",
        }

        async def _run_graph() -> None:
            final_response = ""
            try:
                async for event in self.graph.astream(
                    input=initial_state,
                    config=config_dict,
                    stream_mode="updates",
                ):
                    for node_name, node_payload in event.items():
                        if isinstance(node_payload, dict) and node_payload.get("response"):
                            final_response = str(node_payload.get("response", "") or "")
                        await event_queue.put(
                            {
                                "type": "step_complete",
                                "stage": node_name,
                                "message": node_message.get(node_name, f"节点已完成: {node_name}"),
                            }
                        )

                if self.checkpointer is not None:
                    final_state = self.graph.get_state(config_dict)
                    if final_state and final_state.values and final_state.values.get("response"):
                        final_response = str(final_state.values.get("response", "") or "")

                await event_queue.put(
                    {
                        "type": "complete",
                        "stage": "complete",
                        "message": "调研流程已完成。",
                        "response": final_response,
                    }
                )
            except Exception as e:
                logger.error("AIReportService execute failed: {}", e, exc_info=True)
                await event_queue.put(
                    {"type": "error", "stage": "error", "message": f"调研流程执行失败: {e}"}
                )
            finally:
                await event_queue.put({"type": "_done"})

        graph_task = asyncio.create_task(_run_graph())

        try:
            while True:
                if graph_task.done() and event_queue.empty() and stream_queue.empty():
                    break

                try:
                    chunk = stream_queue.get_nowait()
                    yield chunk
                    continue
                except asyncio.QueueEmpty:
                    pass

                try:
                    event = await asyncio.wait_for(event_queue.get(), timeout=0.1)
                except asyncio.TimeoutError:
                    continue

                if event.get("type") == "_done":
                    while not stream_queue.empty():
                        yield await stream_queue.get()
                    break
                yield event
        finally:
            await graph_task

    async def run_report(self, user_input: str, session_id: str = "default") -> str:
        """Run sequential workflow and return final report."""
        final_response = ""
        async for event in self.execute(user_input=user_input, session_id=session_id):
            if event.get("type") == "complete":
                final_response = str(event.get("response", "") or "")
                break
            if event.get("type") == "error":
                final_response = str(event.get("message", "调研流程执行失败"))
                break
        return final_response or "任务已执行，但未生成有效报告。"


aireport_service = AIReportService(enable_checkpointer=False)
