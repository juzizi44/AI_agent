# 智能AI助手 — AI 评论信息调研与 RAG 智能问答系统

> 基于 **FastAPI + LangChain + LangGraph + Milvus** 构建的企业级智能代理系统，集成 RAG 知识库问答与多源 AI 调研工作流。

---

## 📌 项目背景

在信息爆炸的当下，如何从海量视频评论、新闻报道与知识文档中快速提取有价值的洞察，是内容创作者、市场研究人员与企业决策者的核心痛点。本项目旨在打造一套 **全链路智能调研与问答系统**：

- **对内**：作为 RAG 知识库助手，支持上传文档（Markdown/Text/PDF），自动分片、向量化入库，实现语义检索增强问答。
- **对外**：作为 **视频市场调研 Agent**，基于 LangGraph 编排多节点顺序工作流，自动完成 B 站视频信息抓取 → 关键词提取 → 多源新闻采集 → 评论深度分析 → 知识库交叉检索 → 结构化报告生成的全流程。
- **技术选型上**：依托阿里云 DashScope（通义千问）作为 LLM 底座，LangChain 统一工具调用与 Agent 框架，LangGraph 编排有状态工作流，Milvus 作为高性能向量数据库。

---

## 🎯 核心职责与能力

### 1️⃣ RAG 文档智能问答

| 功能 | 说明 |
|------|------|
| **文档上传** | 支持 `.txt`、`.md`、`.pdf` 格式，单文件 ≤10MB，上传后自动处理 |
| **智能分片** | 两阶段分割：Markdown 标题分割 → 递归字符分割 → 合并过小分片（自适应，≥300字符） |
| **向量入库** | 通过 DashScope text-embedding-v4 生成 1024 维向量，存储至 Milvus `biz` collection |
| **语义检索** | LangChain Milvus 向量检索（Top-K = 3），召回相关文档片段作为 LLM 上下文 |
| **多轮对话** | 基于 LangGraph MemorySaver + 手动历史队列，支持会话持久化与上下文裁剪（保留最近 6 轮） |
| **流式输出** | SSE (Server-Sent Events) 实时推送 LLM 输出 token，前端逐字渲染 |
| **会话管理** | 创建/查询/清空会话历史，session_id 隔离 |

### 2️⃣ 视频市场调研工作流（LangGraph 顺序化 Agent）

一条完整的 **B 站视频市场调研流水线**，LangGraph 将以下节点顺序编排、状态驱动流转：

```
用户输入（含BV号）
    │
    ▼
① parse_input_node —— 从自然语言中正则提取 BV 号，校验合法性
    │
    ▼
② fetch_video_profile_node —— 通过 MCP (ModelScope SSE) 获取视频标题/简介，失败时降级为 bilibili-api 本地工具
    │
    ▼
③ extract_keywords_node —— LLM 提取 5 个核心关键词，无 LLM 时规则兜底（词频统计 + 停用词过滤）
    │
    ▼
④ collect_news_node —— 根据关键词并行检索 3 路新闻源：Currents API / EventRegistry / iThome(FireCrawl)
    │
    ▼
⑤ analyze_comments_node —— 抓取 B 站视频评论（支持登录态，≥1000条），LLM 深度分析：情感极性 + 核心关注点 + 用户画像 + 隐藏诉求
    │
    ▼
⑥ retrieve_knowledge_node —— 以「标题 + 关键词」为查询向量检索本地知识库，获取已有文档佐证
    │
    ▼
⑦ generate_report_node —— 综合以上数据，LLM 生成 6 章结构调研报告（Markdown，含数据源引用标记）
```

**工作流特色：**
- 每节点完成后通过 `asyncio.Queue` 推送进度事件，前端实时显示当前阶段
- 节点间状态通过 `MarketResearchState` TypedDict 严格定义，类型安全
- 报告生成支持流式 token 逐段推送，符合长文本生成体验
- MCP 调用失败时自动降级到本地工具，保证鲁棒性





## 🧠 使用场景举例

### 📄 RAG 追问：调研报告生成后，继续深入问答

调研报告生成后，将其上传至知识库，即可基于报告内容进行定向追问，避免重复调研：

1. 视频调研工作流输出一份完整报告（含评论分析、行业趋势、竞品对标等）
2. 将报告 Markdown 文件上传（`POST /api/upload`）→ 自动分片嵌入到 Milvus
3. 追问 "这份报告里用户最不满意的三个点是什么？" → Agent 调用 `retrieve_knowledge` 从报告原文中检索相关段落 → LLM 归纳回答
4. 继续追问 "报告中提到的竞品公司，他们的核心优势分别是什么？" → 同样基于报告内容做语义检索 + 精准回答

> 这样就将一次性调研产出的报告沉淀为可复用知识，支持后续任何角度的深入分析与横向对比。

### 📊 B 站视频调研
1. 提问 "帮我调研一下 BV1xx... 这个视频的评论情况和市场反响"
2. 系统自动路由到 `run_video_market_research` → 启动 LangGraph 工作流
3. 前端实时展示：`解析输入 ✅ → 获取视频信息 ✅ → 提取关键词 ✅ → 采集新闻 ✅ → 分析评论 ✅ → 检索知识库 ✅ → 生成报告 ✅`
4. 最终输出结构化 Markdown 调研报告，含评论情感分析、行业关联分析、行动建议


![alt text](image.png)
![alt text](image-1.png)
![alt text](image-2.png)
![alt text](image-3.png)