"""Sequential LangGraph nodes for Bilibili market research."""

import asyncio
import json
import re
from collections import Counter
from datetime import datetime
from typing import Any, Dict, List

from langchain_qwq import ChatQwen
from loguru import logger
from pydantic import BaseModel, Field

from app.agent.mcp_client import get_mcp_client_with_retry
from app.config import config
from app.tools.ai_news_tools import get_current_news, get_eventregistry, get_ithome_news
from app.tools.bilibili_tool import get_bilibili_video_comments, get_bilibili_video_profile
from app.tools.knowledge_tool import retrieve_knowledge
from .state import MarketResearchState
from langchain_core.prompts import ChatPromptTemplate  # 记得导入这个

BV_PATTERN = re.compile(r"(BV[a-zA-Z0-9]{10})")
MCP_BILIBILI_SERVER_NAME = "bilibili_video_info"
MCP_BILIBILI_SERVER = {
    MCP_BILIBILI_SERVER_NAME: {
        "transport": "sse",
        "url": "https://mcp.api-inference.modelscope.net/6a658657d80a42/sse",
    }
}
# https://www.modelscope.cn/mcp/servers/JackGan/bilibili_video_info
NEWS_TOOL_TIMEOUT_SEC = 12

STOPWORDS = {
    "这个",
    "那个",
    "我们",
    "你们",
    "他们",
    "视频",
    "一个",
    "可以",
    "觉得",
    "真的",
    "就是",
    "还是",
    "不是",
    "什么",
    "怎么",
    "然后",
    "因为",
    "如果",
    "但是",
    "已经",
    "没有",
    "非常",
    "一下",
}




class KeywordOutput(BaseModel):
    keywords: List[str] = Field(default_factory=list)


class RelatedNewsDecision(BaseModel):
    index: int = 0
    reason: str = ""


class RelatedNewsOutput(BaseModel):
    items: List[RelatedNewsDecision] = Field(default_factory=list)


def _safe_json_loads(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return {"raw": value}
    return {"raw": str(value)}


async def _fetch_video_profile_by_mcp(bvid: str) -> Dict[str, Any]:
    logger.info(
        "MCP fetch start: bvid={}, server={}, url={}",
        bvid,
        MCP_BILIBILI_SERVER_NAME,
        MCP_BILIBILI_SERVER[MCP_BILIBILI_SERVER_NAME]["url"],
    )

    client = await get_mcp_client_with_retry(servers=MCP_BILIBILI_SERVER, force_new=True)
    # 初始化mcp client

    async def _local_fallback(reason: str) -> Dict[str, Any]:
        logger.warning("MCP unavailable, fallback to local tool: bvid={}, reason={}", bvid, reason)
        raw_local = await get_bilibili_video_profile.ainvoke({"bvid": bvid})
        local_profile = _safe_json_loads(raw_local)
        if isinstance(local_profile, dict) and not local_profile.get("error"):
            if str(local_profile.get("title", "")).strip():
                logger.info("Local fallback profile success: bvid={}", bvid)
                return local_profile
        return {"error": f"MCP unavailable and local fallback failed: {local_profile}"}

    try:
        logger.info("MCP get_tools start: server={}, attempt={}", MCP_BILIBILI_SERVER_NAME, 1)
        tools = await asyncio.wait_for(
            client.get_tools(server_name=MCP_BILIBILI_SERVER_NAME),
            timeout=20,
        )
        # 这是一个异步网络请求。client 建立连接后，向远程服务器发送指令：“请把你下面挂载的所有工具列表发给我”。
        logger.info("MCP get_tools success: count={}, attempt={}", len(tools), 1)
    except asyncio.TimeoutError:
        logger.warning("MCP get_tools timeout: attempt={}, timeout={}s", 1, 20)
        return await _local_fallback("get_tools timeout")
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "MCP get_tools failed: attempt={}, err_type={}, err_repr={}",
            1,
            type(e).__name__,
            repr(e),
        )
        return await _local_fallback(f"{type(e).__name__}: {e}")

    if not tools:
        return await _local_fallback("no tools returned")

    predict_tool = next((tool for tool in tools if getattr(tool, "name", "") == "predict"), tools[0])
    # getattr() 安全获取对象属性 
    # next(...，default) 取第一个元素，没有就用默认值
    try:
        logger.info("MCP predict start: tool={}, bvid={}", getattr(predict_tool, "name", "unknown"), bvid)
        raw = await asyncio.wait_for(
            predict_tool.ainvoke({"input_text": bvid}),
            timeout=30,
        )
        logger.info("MCP predict success: tool={}, bvid={}", getattr(predict_tool, "name", "unknown"), bvid)
    except asyncio.TimeoutError:
        logger.warning("MCP predict timeout: bvid={}, timeout={}s", bvid, 30)
        return {"error": "MCP predict timeout"}
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "MCP predict failed: bvid={}, err_type={}, err_repr={}",
            bvid,
            type(e).__name__,
            repr(e),
        )
        return {"error": f"{type(e).__name__}: {e}"}

    text = ""
    # 取出输出的答案
    if isinstance(raw, dict):
        text = str(raw.get("text", "")).strip()
    elif isinstance(raw, list) and raw and isinstance(raw[0], dict):
        text = str(raw[0].get("text", "")).strip()
    elif isinstance(raw, str):
        text = raw.strip()

    if not text:
        return {"error": "MCP 返回为空"}

    logger.info("Fetched profile via MCP: tool={}, bvid={}", getattr(predict_tool, "name", "predict"), bvid)
    return {
        "bvid": bvid,
        "title": text,
        "desc": text,
        "raw_text": text,
    }


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()



def _llm_text(value: Any) -> str:
    """Extract plain text from LLM responses."""
    if value is None:
        return ""

    content = getattr(value, "content", value)
    if isinstance(content, str):
        return content.strip()

    if isinstance(content, list):
        parts: List[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text")
                if isinstance(text, str) and text.strip():
                    parts.append(text.strip())
        return "\n".join(parts).strip()

    return str(content).strip()


def _extract_terms(texts: List[str], top_n: int = 15) -> List[str]:
    counter: Counter[str] = Counter()
    for text in texts:
        for token in re.findall(r"[A-Za-z]{3,}", text):
            t = token.lower()
            if t not in STOPWORDS:
                counter[t] += 1
        for token in re.findall(r"[\u4e00-\u9fff]{2,8}", text):
            if token not in STOPWORDS:
                counter[token] += 1
    return [k for k, _ in counter.most_common(top_n)]




def _flatten_news_candidates(news_bundle: Dict[str, Any]) -> List[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []
    for keyword, bundle in news_bundle.items():
        for source in ["ithome", "current_news", "eventregistry"]:
            for item in (bundle.get(source, []) or []):
                if not isinstance(item, dict):
                    continue
                title = _clean_text(str(item.get("title", "")))
                if not title:
                    continue
                candidates.append(
                    {
                        "keyword": keyword,
                        "source": source,
                        "title": title,
                        "description": _clean_text(str(item.get("description", ""))),
                        "url": str(item.get("url", "")),
                    }
                )
    return candidates


async def _llm_filter_related_news(
    candidates: List[Dict[str, Any]],
    title: str,
    keywords: List[str],
) -> List[Dict[str, Any]]:
    if not config.dashscope_api_key or not candidates:
        return []

    try:
        llm = ChatQwen(model=config.rag_model, api_key=config.dashscope_api_key, temperature=0)
        chain = llm.with_structured_output(RelatedNewsOutput)
        lines = []
        for i, item in enumerate(candidates):
            lines.append(
                f"[{i}] source={item['source']} keyword={item['keyword']} "
                f"title={item['title']} desc={item['description'][:160]} url={item['url']}"
            )
        prompt = (
            "请判断下面新闻候选中，哪些与目标视频话题有明显相关性。"
            "只保留真正相关的条目，最多12条。"
            "返回索引和一句相关性理由。\n"
            f"视频标题: {title}\n"
            f"视频关键词: {', '.join(keywords)}\n"
            f"候选列表:\n" + "\n".join(lines)
        )
        out = await chain.ainvoke(prompt)
        selected: List[Dict[str, Any]] = []
        used = set()
        for dec in out.items:
            idx = int(dec.index)
            if idx < 0 or idx >= len(candidates) or idx in used:
                continue
            used.add(idx)
            picked = dict(candidates[idx])
            picked["relation_reason"] = dec.reason or "与视频主题相关。"
            selected.append(picked)
            if len(selected) >= 12:
                break
        if selected:
            return selected
    except Exception as e:
        logger.warning("LLM related-news filtering failed: {}", e)

    return []





async def parse_input_node(state: MarketResearchState) -> Dict[str, Any]:
    # 提取BV号，作为后续节点的基础输入。如果提取失败，直接返回错误信息，阻断后续节点执行。
    user_input = state.get("input", "")
    match = BV_PATTERN.search(user_input or "")
    bvid = match.group(1) if match else ""
    if not bvid:
        msg = "未检测到 BV 号，请在问题中提供有效的视频 BV 号。"
        return {"error": msg, "response": msg}
    return {"bvid": bvid, "error": ""}


async def fetch_video_profile_node(state: MarketResearchState) -> Dict[str, Any]:
    # 根据 BV 号获取视频基础信息，作为后续关键词提取和分析的核心输入。如果获取失败，返回错误信息并阻断后续节点执行。
    if state.get("response"):
        return {}
    bvid = state.get("bvid", "")
    profile = await _fetch_video_profile_by_mcp(bvid)
    if isinstance(profile, dict) and profile.get("error"):
        msg = "无此视频，请检查 BV 号是否正确。"
        return {"error": msg, "response": msg}
    if not isinstance(profile, dict) or not str(profile.get("title", "")).strip():
        msg = "无此视频，请检查 BV 号是否正确。"
        return {"error": msg, "response": msg}
    logger.info("Fetched profile for bvid={}", bvid)
    return {"video_profile": profile}



async def extract_keywords_node(state: MarketResearchState) -> Dict[str, Any]:
    # 如果已经有最终结果，直接跳过
    if state.get("response"):
        return {}

    # 从状态中取出视频标题、简介
    profile = state.get("video_profile", {})
    title = str(profile.get("title", ""))
    desc = str(profile.get("desc", ""))

    # 规则提取兜底关键词
    keywords = _extract_terms([title, desc], top_n=30)[:8]
    use_ai = False

    # 如果配置了通义千问，用AI优化关键词
    if config.dashscope_api_key:
        try:
            llm = ChatQwen(
                model=config.rag_model,
                api_key=config.dashscope_api_key,
                temperature=0
            )

            # 系统提示词模板
            prompt = ChatPromptTemplate.from_messages([
                ("system", """
你是一位专业的市场调研分析师，擅长从文本中提取精准、有价值的关键词。
规则：
1. 只提取 5 个核心关键词
2. 关键词必须简洁、通用、有检索价值
3. 严格按照要求返回JSON格式，不添加任何多余解释
                """),
                ("user", "请从以下视频信息提取市场调研关键词：{title}{desc}")
            ])

            # 拼接成链：prompt → llm → 结构化输出
            chain = prompt | llm.with_structured_output(KeywordOutput)

            # 调用AI
            out = await chain.ainvoke({"title": title, "desc": desc})

            # 清洗关键词
            llm_keywords = [k.strip() for k in (out.keywords or []) if k and k.strip()]
            if llm_keywords:
                keywords = llm_keywords[:8]
                use_ai = True

        except Exception as e:
            logger.warning("Keyword extraction with LLM failed: {}", e)

    # ===================== 统一风格日志 =====================
    if use_ai:
        logger.info("Keyword extraction source: LLM, keywords: {}", keywords)
    else:
        logger.info("Keyword extraction source: rule-based, keywords: {}", keywords)

    return {"keywords": keywords}

async def collect_news_node(state: MarketResearchState) -> Dict[str, Any]:
    # 如果已经有最终结果，直接跳过
    if state.get("response"):
        return {}
    
    # 拿到关键词，如果没有关键词，就从标题兜底提取，再没有就用 ["AI"]
    keywords = state.get("keywords", []) or []
    if not keywords:
        profile = state.get("video_profile", {})
        fallback = _extract_terms([str(profile.get("title", ""))], top_n=3)
        keywords = fallback or ["AI"]

    # 存放最终新闻结果
    news_bundle: Dict[str, Any] = {}

   
    for kw in keywords:
        kw_text = _clean_text(str(kw))
        # "内 存价格" -> "内存价格"，避免中文词被异常空格切开后影响外部检索
        query_kw = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", kw_text)
        current_list: List[Dict[str, Any]] = []
        event_list: List[Dict[str, Any]] = []

        try:
            current_raw = await asyncio.wait_for(
                get_current_news.ainvoke({"keywords": query_kw, "limit": 10}),
                timeout=NEWS_TOOL_TIMEOUT_SEC,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "collect_news_node current_news timeout, keyword='{}', timeout={}s",
                query_kw,
                NEWS_TOOL_TIMEOUT_SEC,
            )
            current_raw = "[]"
        except Exception as e:
            logger.warning("collect_news_node current_news failed, keyword='{}': {}", query_kw, e)
            current_raw = "[]"

        try:
            event_raw = await asyncio.wait_for(
                get_eventregistry.ainvoke({"limit": 10, "concept": query_kw}),
                timeout=NEWS_TOOL_TIMEOUT_SEC,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "collect_news_node eventregistry timeout, keyword='{}', timeout={}s",
                query_kw,
                NEWS_TOOL_TIMEOUT_SEC,
            )
            event_raw = "[]"
        except Exception as e:
            logger.warning("collect_news_node eventregistry failed, keyword='{}': {}", query_kw, e)
            event_raw = "[]"

        # 安全解析 JSON
        current_parsed = _safe_json_loads(current_raw)
        event_parsed = _safe_json_loads(event_raw)

        current_list = current_parsed if isinstance(current_parsed, list) else []
        event_list = event_parsed if isinstance(event_parsed, list) else []

        # 组装结果
        news_bundle[kw_text or query_kw or "AI"] = {
            "current_news": current_list[:10],       # 实时新闻
            "eventregistry": event_list[:10],        # 事件库新闻
            "external_query": query_kw,              # 清洗后关键词
        }

    return {"news_bundle": news_bundle}




async def analyze_comments_node(state: MarketResearchState) -> Dict[str, Any]:
    if state.get("response"):
        return {}

    bvid = state.get("bvid", "")
    raw = await get_bilibili_video_comments.ainvoke({"bvid": bvid, "limit": 1000})
    parsed = _safe_json_loads(raw)

    # 解析评论列表
    comments: List[Dict[str, Any]] = []
    if isinstance(parsed, dict):
        comments = parsed.get("comments", []) or []
    elif isinstance(parsed, list):
        comments = parsed

    # 清洗评论内容
    texts = [_clean_text(str(c.get("content", ""))) for c in comments if c.get("content")]
    comment_count = len(comments)
    comments_text = "\n".join(texts[:300])
    logger.info(
        "analyze_comments_node start: bvid={}, comment_count={}, llm_input_samples={}",
        bvid,
        comment_count,
        min(len(texts), 300),
    )

    # 初始化空值
    top_concerns = []
    sentiment = {}
    summary = ""

    # LLM 评论深度分析（prompt 大幅扩充，更详实）
    if config.dashscope_api_key:
        try:
            logger.info(
                "analyze_comments_node LLM enabled: model={}, bvid={}, invoking structured output",
                config.rag_model,
                bvid,
            )
            llm = ChatQwen(
                model=config.rag_model,
                api_key=config.dashscope_api_key,
                temperature=0
            )

            prompt = ChatPromptTemplate.from_messages([
                ("system", """
你是一名专业的用户评论深度分析师，擅长从海量评论中精准挖掘用户的真实态度、核心需求、潜在痛点、情绪倾向及行为意图，具备极强的细节捕捉能力和逻辑分析能力，分析过程严谨、全面，不遗漏关键信息，不敷衍、不笼统。

请对提供的所有视频评论进行全面、深入的拆解分析，并严格按照以下固定结构返回JSON格式结果，每一个模块都务必详实、具体、有依据，所有内容均来源于评论本身，不编造任何信息、不添加主观臆断，确保分析深度和准确性：

1. top_concerns（核心关注点，10~12个关键词）
   需全面覆盖用户最关心的核心话题、高频讨论点、明确需求、核心痛点、主要疑问、潜在期望，关键词需精准、简洁，贴合评论实际，避免笼统；优先提取用户反复提及、重点讨论的内容，兼顾不同维度（如功能、体验、价格、风险、行业影响等），确保关键词具有代表性，能精准反映用户的核心关注方向。

2. sentiment（情感分析，务必极致详实，每个子模块都不能敷衍）
   包含以下5个子内容，每个子内容都需结合评论具体内容展开，不笼统、不空洞，有具体依据：
   - overall：整体情感倾向，需结合评论中正面、负面、中性内容的占比和强度综合判断，mixed需说明是“正面与负面并存”“正面与中性并存”或“负面与中性并存”。
   - positive_points：用户认可、支持、满意的具体内容（列表形式，每条内容都需具体，说明用户满意的具体点、认可的原因，可简要结合评论中的典型表述，避免笼统表述如“用户很满意”，需具体到“用户认可XX功能的便捷性，认为其能提升使用效率”）。
   - negative_points：用户不满、吐槽、担心、质疑的具体内容（列表形式，每条内容都需具体，说明用户不满的核心痛点、担心的具体风险、质疑的具体问题，可简要结合评论中的典型吐槽点，避免笼统表述如“用户有不满”，需具体到“用户吐槽XX功能操作复杂，上手难度高，使用过程中频繁出现卡顿”）。
   - neutral_points：用户理性讨论、提问、科普、客观评价的内容（列表形式，每条内容需具体，说明用户讨论的具体话题、提出的具体疑问、科普的具体知识点、客观评价的具体内容，如“用户理性讨论该技术的应用场景，提出其在XX领域的适配性疑问”“用户科普该功能的实现原理，客观分析其优势与不足”）。
   - attitude_summary：对用户整体态度、立场、情绪倾向的一段详细文字总结（不少于50字），需综合整体情感倾向、positive_points、negative_points、neutral_points的内容，说明用户整体情绪状态、核心立场、对相关事物的认知的，以及不同情绪用户的占比和核心诉求，逻辑清晰、内容详实，不笼统、不敷衍。

3. summary（评论分析总结，完整、流畅、详实，不少于500字）
   需全面涵盖以下4个核心维度，逻辑连贯、内容具体，不遗漏关键信息：
   - 用户主要讨论内容：明确用户围绕该视频相关主题，重点讨论的核心话题、核心方向，分维度简要说明（如功能体验、技术原理、行业影响、使用风险等）；
   - 整体情绪：结合overall和attitude_summary，说明用户整体情感倾向，以及不同情绪的分布情况；
   - 核心诉求：提炼用户的核心需求、核心痛点，说明用户希望解决的问题、期待的改进方向或相关诉求；
   - 潜在期望：挖掘用户的潜在期望，如对产品/技术的改进期待、对行业发展的期待、对相关服务的需求等，结合评论内容具体说明，不空洞。

重要要求：
1.  分析深度足够：每个模块都需结合评论具体内容，不笼统、不敷衍，拒绝“模板化”表述，确保每一条分析都有评论依据；
2.  内容真实：所有分析均来源于提供的评论，不编造信息、不添加主观判断，不夸大、不缩小用户的情绪和诉求；
3.  格式规范：严格返回JSON格式，JSON内容需完整、无语法错误，不输出任何多余文字、解释、备注，仅返回符合要求的JSON结果；
4.  细节到位：避免遗漏用户的小众诉求、潜在痛点和细微情绪变化，兼顾不同观点的用户，确保分析全面无死角。
                """),
                ("user", "以下是视频评论内容：\n{comments_text}")
            ])

            # 结构化输出结构（适配扩充后的prompt）
            class CommentAnalysisOutput(BaseModel):
                top_concerns: List[str]
                sentiment: Dict[str, Any]
                summary: str

            chain = prompt | llm.with_structured_output(CommentAnalysisOutput)
            out = await chain.ainvoke({"comments_text": comments_text})

            top_concerns = [k.strip() for k in out.top_concerns if k.strip()][:12]
            sentiment = out.sentiment
            summary = out.summary

            logger.info(
                "analyze_comments_node LLM finished: top_concerns_count={}, summary_chars={}",
                len(top_concerns),
                len(summary or ""),
            )

        except Exception as e:
            logger.warning("Comment analysis with LLM failed: {}", e)
    else:
        logger.info("analyze_comments_node LLM skipped: dashscope_api_key is empty")

    analysis = {
        "comment_count": comment_count,
        "top_concerns": top_concerns,
        "sentiment": sentiment,
        "summary": summary,
        "sample_texts": texts[:300],
    }

    return {"comments_analysis": analysis}

async def retrieve_knowledge_node(state: MarketResearchState) -> Dict[str, Any]:
    if state.get("response"):
        return {}
    profile = state.get("video_profile", {})
    keywords = state.get("keywords", [])
    title = str(profile.get("title", ""))
    query = f"{title} {' '.join(keywords)}".strip()

    result = await retrieve_knowledge.ainvoke({"query": query})
    docs_count = 0
    context = ""
    if isinstance(result, tuple):
        context = str(result[0] if len(result) > 0 else "")
        docs = result[1] if len(result) > 1 else []
        docs_count = len(docs) if isinstance(docs, list) else 0
    elif isinstance(result, dict):
        context = str(result.get("content", ""))
    else:
        context = str(result)

    knowledge_result = {
        "query": query,
        "has_data": bool(context) and "没有找到相关信息" not in context,
        "docs_count": docs_count,
        "context_preview": context[:1600],
    }
    return {"knowledge_result": knowledge_result}




async def _build_report(state: MarketResearchState) -> str:
    profile = state.get("video_profile", {})
    keywords = state.get("keywords", [])
    news_bundle = state.get("news_bundle", {})
    comment_analysis = state.get("comments_analysis", {})
    knowledge_result = state.get("knowledge_result", {})

    candidates = _flatten_news_candidates(news_bundle)
    related_news = await _llm_filter_related_news(
        candidates=candidates,
        title=str(profile.get("title", "")),
        keywords=keywords,
    )

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    desc = str(profile.get("desc", "") or "").strip()
    profile_desc_preview = desc[:700] if desc else "无视频简介"
    profile_json = json.dumps(profile, ensure_ascii=False)
    comment_analysis_json = json.dumps(comment_analysis, ensure_ascii=False)
    knowledge_json = json.dumps(knowledge_result, ensure_ascii=False)
    related_news_json = json.dumps(related_news[:12], ensure_ascii=False)
    keywords_json = json.dumps((keywords or [])[:8], ensure_ascii=False)
    stream_queue = state.get("stream_queue")

    if not config.dashscope_api_key:
        logger.error("build_report failed: dashscope_api_key is empty")
        return "报告生成失败：未配置 DashScope API Key，且已禁用兜底模板输出。"

    try:
        logger.info(
            "build_report via LLM: bvid={}, keywords_count={}, related_news_count={}",
            profile.get("bvid", ""),
            len(keywords or []),
            len(related_news or []),
        )
        llm = ChatQwen(model=config.rag_model, api_key=config.dashscope_api_key, temperature=0.2)
        prompt = f"""
# Role
你是一名具备敏锐洞察力的资深市场调研分析师，擅长从碎片化数据中提取深层趋势。

# Task
请基于提供的输入数据，撰写一份结构严谨、逻辑深入、具备实操建议的中文调研报告。

# Constraints & Rules
1. **禁止废话**：严禁使用“综上所述”、“总之”、“在这一背景下”等空洞套话。用数据说话，用具体案例说话。
2. **结构化呈现**：使用 Markdown 的多级标题、加粗、列表、表格来增强可读性。
3. **字数与质量并重**：
   - 第四部分“评论分析” (>800字)：必须包含“用户画像/关键词云”、“情感分布”、“典型意见摘录”和“潜在痛点分析”。
   - 第五部分“话题分析与影响” (>1000字)：必须包含“技术路径演进”、“行业竞品/对标分析”、“传播破圈层分析”及“商业/学术价值评估”。
4. **引用机制**：在分析中通过 [Comment-N] 或 [News-N] 的形式标注数据来源。

# Input Data
- 生成时间: {generated_at}
- 视频画像: {profile_json}
- 简介预览: {profile_desc_preview}
- 关键词: {keywords_json}
- 外部新闻: {related_news_json}
- 评论原始分析: {comment_analysis_json}
- 知识库参考: {knowledge_json}

# Final Report Structure (Strictly Follow)

## 0. 报告概览
[用一句话概括视频的核心价值与当前舆论热点]

## 一、 视频基础画像
- **BV号**: 
- **核心定位**: (一句话描述视频是科普、硬核教程还是观点分享)
- **内容摘要**: (300字内精炼总结视频讲述了什么)

## 二、 核心词云与热度关键词
- **一级核心**: 
- **关联延展**: (描述关键词之间的逻辑联系)

## 三、 行业外部关联线索
(仅保留高相关条目。若无相关条目，分析为什么该话题在新闻端冷清而在社区火爆)
1. **[来源] 标题**: 核心关联点分析。
...

## 四、 深度评论与用户行为洞察 (800字+)
### 4.1 用户画像与参与动机
(分析是什么样的人在看，是学生在补课？还是从业者在交流？)
### 4.2 核心观点碰撞
(采用对比形式：正面vs负面。例如：通俗易懂的赞赏 vs 细节缺失的质疑)
### 4.3 隐性诉求挖掘
(用户在评论区里“求什么”？代码？下一期话题？更深的模型对比？)
### 4.4 互动质量评估
(分析评论区的专业浓度，是否有高质量的补充解释)

## 五、 话题深度分析与行业影响 (1000字+)
### 5.1 知识传播的逻辑与门槛
(分析视频如何拆解 RNN/Transformer。这种拆解方式在同类视频中处于什么水平？)
### 5.2 行业趋势印证
(结合新闻和知识库，分析该技术（如Transformer）当前的行业地位与未来5年的变迁)
### 5.3 跨界影响与破圈潜力
(该视频是否具备向非技术人群传播的可能性？传播障碍在哪里？)
### 5.4 风险预警与机会洞察
(是否存在技术过时风险？是否有尚未被满足的选题机会？)

## 六、 调研总结与行动建议
### 6.1 核心结论
- **舆论定调**: (如：口碑极佳的硬核科普，具有长尾流量价值)
- **关键发现**: (1, 2, 3点)
### 6.2 针对性建议 (落地实操)
- **内容优化**: 
- **选题规划**: (基于用户诉求推荐下两个视频的主题)
- **运营策略**: (如何利用评论区的专业用户进行二次传播)
"""
        chunks: List[str] = []
        async for token in llm.astream(prompt):
            text_part = ""
            content_blocks = getattr(token, "content_blocks", None)
            if content_blocks and isinstance(content_blocks, list):
                parts: List[str] = []
                for block in content_blocks:
                    if isinstance(block, dict) and block.get("type") == "text":
                        t = str(block.get("text", "") or "")
                        if t:
                            parts.append(t)
                text_part = "".join(parts)
            elif isinstance(getattr(token, "content", None), str):
                text_part = str(getattr(token, "content", "") or "")
            elif isinstance(token, str):
                text_part = token

            if not text_part:
                continue

            chunks.append(text_part)
            if isinstance(stream_queue, asyncio.Queue):
                await stream_queue.put(
                    {
                        "type": "report_chunk",
                        "stage": "generate_report",
                        "data": text_part,
                    }
                )

        report_text = "".join(chunks).strip()
        if report_text:
            return report_text
        logger.error("build_report failed: LLM returned empty text")
        return "报告生成失败：LLM返回为空，且已禁用兜底模板输出。"
    except Exception as e:
        logger.warning("build_report with LLM failed: {}", e)
        return f"报告生成失败：{type(e).__name__}，且已禁用兜底模板输出。"


async def generate_report_node(state: MarketResearchState) -> Dict[str, Any]:
    if state.get("response"):
        return {}
    return {"response": await _build_report(state)}
