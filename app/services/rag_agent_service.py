"""RAG Agent service built on LangGraph + ChatQwen."""

import re
from datetime import datetime
from typing import Any, AsyncGenerator, Dict, Sequence

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, RemoveMessage, SystemMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langchain_qwq import ChatQwen
from loguru import logger

from app.config import config
from app.services.ai_report import aireport_service
from app.tools import (
    get_bilibili_video_comments,
    get_bilibili_video_profile,
    get_current_time,
    retrieve_ai_interview_knowledge,
    retrieve_knowledge,
    search_lzu_jobs,
)
from app.tools.market_research_tool import run_video_market_research


def trim_messages_middleware(state: Dict[str, Sequence[BaseMessage]]) -> dict[str, Any] | None:
    """裁剪历史消息，避免上下文窗口过大。"""
    messages = state["messages"]
    if len(messages) <= 7:
        return None

    # 保留第一条消息（通常是系统消息）+ 最近若干轮对话。
    first_msg = messages[0]
    recent_messages = messages[-6:] if len(messages) % 2 == 0 else messages[-7:]
    new_messages = [first_msg] + list(recent_messages)

    return {
        "messages": [
            RemoveMessage(id=REMOVE_ALL_MESSAGES),
            *new_messages,
        ]
    }


class RagAgentService:
    """RAG Agent 服务：负责工具编排、会话管理和流式输出。"""

    def __init__(self, streaming: bool = True):
        # 基础模型与系统提示词配置
        self.model_name = config.rag_model
        self.streaming = streaming
        self.system_prompt = self._build_system_prompt()

        # LLM 实例（千问）
        self.model = ChatQwen(
            model=self.model_name,
            api_key=config.dashscope_api_key,
            temperature=0.7,
            streaming=streaming,
        )

        # 本地工具集：知识检索、时间、岗位检索、B站信息
        self.tools = [
            retrieve_knowledge,
            retrieve_ai_interview_knowledge,
            get_current_time,
            search_lzu_jobs,
            get_bilibili_video_comments,
            get_bilibili_video_profile,
        ]

        self.mcp_tools: list = []
        # 【记忆芯片】：MemorySaver 负责持久化
        # 即使服务器重启，只要 session_id 一致，AI 依然记得你是谁
        self.checkpointer = MemorySaver()
        self.agent = None
        self._agent_initialized = False

        # 手动历史：用于存储特殊任务）
        self.manual_histories: dict[str, list[dict[str, str]]] = {}

        logger.info(
            "RAG Agent initialized. model={}, streaming={}, mcp_disabled=true",
            self.model_name,
            streaming,
        )

    async def _initialize_agent(self):
        # 仅初始化一次，避免重复构造 Agent。
        if self._agent_initialized:
            return

        
        all_tools = list(self.tools)
        self.mcp_tools = []
        logger.info("MCP initialization disabled; using base tools only.")

        self.agent = create_agent(
            self.model,
            tools=all_tools,
            checkpointer=self.checkpointer,
        )

        self._agent_initialized = True
        tool_names = [tool.name if hasattr(tool, "name") else str(tool) for tool in all_tools]
        logger.info("Available tools: {}", ", ".join(tool_names))

    def _build_system_prompt(self) -> str:
        # 系统提示词：约束回答风格与工具使用策略。
        return (
            "你是专业 AI 助手。回答要准确、简洁、结构化。\n"
            "当用户提问 AI 面试内容时，优先用 retrieve_ai_interview_knowledge。\n"
            "当用户查询兰大就业网信息时，使用 search_lzu_jobs。\n"
            "当用户明确要调研 B 站视频（尤其含 BV 号）时，系统会自动进入调研流程。\n"
            "如信息不足，明确说明不确定性，不编造。"
        )

    @staticmethod
    def _should_trigger_market_research(question: str) -> bool:
        # 命中 B 站视频调研意图时，切换到调研流程。
        q = question or ""
        has_bv = re.search(r"BV[a-zA-Z0-9]{10}", q) is not None
        has_intent = any(k in q for k in ["调研", "研究", "分析", "报告"])
        has_bilibili = any(k in q.lower() for k in ["b站", "bilibili", "视频"])
        return has_bv and (has_intent or has_bilibili)

    def _append_manual_exchange(self, session_id: str, user_content: str, assistant_content: str) -> None:
        # 将一轮问答写入手动历史，用于后续补充上下文。
        if not session_id:
            return
        history = self.manual_histories.setdefault(session_id, [])
        now = datetime.now().isoformat()
        history.append({"role": "user", "content": user_content, "timestamp": now})
        history.append({"role": "assistant", "content": assistant_content, "timestamp": now})
        if len(history) > 40:
            self.manual_histories[session_id] = history[-40:]

    def _get_manual_messages(self, session_id: str) -> list[BaseMessage]:
        # 将手动历史转换为 LangChain 消息对象。
        items = self.manual_histories.get(session_id, [])
        msgs: list[BaseMessage] = []
        for item in items:
            role = item.get("role", "")
            content = item.get("content", "")
            if not content:
                continue
            if role == "user":
                msgs.append(HumanMessage(content=content))
            elif role == "assistant":
                msgs.append(AIMessage(content=content))
        return msgs

    async def query(self, question: str, session_id: str) -> str:
        # 非流式问答主流程。
        try:
            await self._initialize_agent()
            logger.info("[session {}] query: {}", session_id, question)

            # 对“B站视频调研”意图进行路由分流。
            if self._should_trigger_market_research(question):
                logger.info("[session {}] route -> market research", session_id)
                report = await run_video_market_research.ainvoke(
                    {"question": question, "session_id": session_id}
                )
                self._append_manual_exchange(session_id, question, report)
                return report

            # 普通问答路径：系统消息 + 手动历史 + 用户输入。
            messages = [
                SystemMessage(content=self.system_prompt),
                *self._get_manual_messages(session_id),
                HumanMessage(content=question),
            ]
            config_dict = {"configurable": {"thread_id": session_id}}

            result = await self.agent.ainvoke(input={"messages": messages}, config=config_dict)
            messages_result = result.get("messages", [])
            if not messages_result:
                return ""

            # 默认取最后一条模型回复作为答案。
            last_message = messages_result[-1]
            answer = last_message.content if hasattr(last_message, "content") else str(last_message)
            return answer
        except Exception as e:
            logger.error("[session {}] query failed: {}", session_id, e, exc_info=True)
            raise

    async def query_stream(self, question: str, session_id: str) -> AsyncGenerator[Dict[str, Any], None]:
        # 流式问答主流程（上层 SSE 会消费这些 chunk）。
        try:
            await self._initialize_agent()
            logger.info("[session {}] query_stream: {}", session_id, question)

            # 调研路径：透传阶段进度与最终报告。
            if self._should_trigger_market_research(question):
                logger.info("[session {}] route -> market research (stream)", session_id)
                final_report = ""
                async for event in aireport_service.execute(user_input=question, session_id=session_id):
                    event_type = event.get("type")
                    if event_type == "report_chunk":
                        yield {
                            "type": "content",
                            "data": str(event.get("data", "") or ""),
                            "node": str(event.get("stage", "generate_report")),
                        }
                        continue
                    # 节点阶段完成事件，向前端发送“进度”消息。
                    if event_type == "step_complete":
                        yield {
                            "type": "content",
                            "data": f"[进度] {event.get('message', '')}",
                            "node": str(event.get("stage", "market_research")),
                        }
                        continue

                    # 调研完成事件，输出最终报告并结束流。
                    if event_type == "complete":
                        report = str(event.get("response", "") or "")
                        final_report = report or final_report
                        if report:
                            yield {"type": "content", "data": report, "node": "market_research"}
                        if final_report:
                            self._append_manual_exchange(session_id, question, final_report)
                        yield {"type": "complete"}
                        return

                    # 调研错误事件。
                    if event_type == "error":
                        yield {"type": "error", "data": str(event.get("message", "任务执行失败"))}
                        return

                yield {"type": "complete"}
                return

            # 普通流式路径：逐 token 返回模型文本块。
            messages = [
                SystemMessage(content=self.system_prompt),
                *self._get_manual_messages(session_id),
                HumanMessage(content=question),
            ]
            config_dict = {"configurable": {"thread_id": session_id}}

            async for token, metadata in self.agent.astream(
                input={"messages": messages},
                config=config_dict,
                stream_mode="messages",
            ):
                node_name = metadata.get("langgraph_node", "unknown") if isinstance(metadata, dict) else "unknown"
                msg_type = type(token).__name__

                if msg_type in ("AIMessage", "AIMessageChunk"):
                    # 仅转发文本内容块，其他结构块忽略。
                    content_blocks = getattr(token, "content_blocks", None)
                    if content_blocks and isinstance(content_blocks, list):
                        for block in content_blocks:
                            if isinstance(block, dict) and block.get("type") == "text":
                                text_content = block.get("text", "")
                                if text_content:
                                    yield {"type": "content", "data": text_content, "node": node_name}

            yield {"type": "complete"}
        except Exception as e:
            logger.error("[session {}] query_stream failed: {}", session_id, e, exc_info=True)
            yield {"type": "error", "data": str(e)}
            raise

    def get_session_history(self, session_id: str) -> list:
        # 合并 checkpoint 历史与手动历史，返回统一会话记录。
        try:
            config_dict = {"configurable": {"thread_id": session_id}}
            checkpoint_tuple = self.checkpointer.get(config_dict)
            history = []

            if checkpoint_tuple:
                checkpoint_data = checkpoint_tuple.checkpoint if hasattr(checkpoint_tuple, "checkpoint") else checkpoint_tuple[0]
                messages = checkpoint_data.get("channel_values", {}).get("messages", [])

                for msg in messages:
                    if isinstance(msg, SystemMessage):
                        # 系统提示词不对外展示。
                        continue
                    role = "user" if isinstance(msg, HumanMessage) else "assistant"
                    content = msg.content if hasattr(msg, "content") else str(msg)
                    ts = getattr(msg, "timestamp", None) or datetime.now().isoformat()
                    history.append({"role": role, "content": content, "timestamp": ts})

            manual = self.manual_histories.get(session_id, [])
            if manual:
                history.extend(manual)

            logger.info("get_session_history: session={}, count={}", session_id, len(history))
            return history
        except Exception as e:
            logger.error("get_session_history failed: session={}, err={}", session_id, e)
            return []

    def clear_session(self, session_id: str) -> bool:
        # 清理会话：删除 LangGraph 线程与手动历史。
        try:
            self.checkpointer.delete_thread(session_id)
            self.manual_histories.pop(session_id, None)
            logger.info("session cleared: {}", session_id)
            return True
        except Exception as e:
            logger.error("clear_session failed: session={}, err={}", session_id, e)
            return False

    async def cleanup(self):
        # 预留清理钩子（当前无外部资源需要主动释放）。
        logger.info("RAG Agent cleanup complete")


rag_agent_service = RagAgentService(streaming=True)
