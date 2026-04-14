# langchain_project_v1

基于 FastAPI + LangChain + Milvus 构建的智能问答与调研系统。

## 核心功能

### RAG 文档问答
- 文档上传后自动分片、向量化入库（Milvus）
- 语义检索增强问答，支持多轮对话与流式输出
- 知识库自动更新

### AIOps 调研工作流（LangGraph）
基于 LangGraph 搭建顺序化调研 Agent：

```
解析输入 → 拉取视频信息 → 关键词提取 → 新闻收集 → 评论分析 → 知识检索 → 报告生成
```

- 每步节点独立执行，支持流式进度反馈（SSE）
- 最终输出结构化调研报告

## 技术栈

| 层次 | 技术 |
|------|------|
| Web 框架 | FastAPI |
| LLM 编排 | LangChain + LangGraph |
| 向量数据库 | Milvus |
| LLM | 阿里云 DashScope（通义千问） |
| 前端 | 纯静态 HTML/JS/CSS |

## 快速开始

### 环境要求
- Python 3.10+
- Docker（用于运行 Milvus）
- 阿里云 DashScope API Key

### 安装

```bash
pip install uv
uv venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate
uv pip install -e .
```

### 配置

复制并编辑 `.env`：

```bash
DASHSCOPE_API_KEY=your-api-key
DASHSCOPE_MODEL=qwen-max
MILVUS_HOST=localhost
MILVUS_PORT=19530
```

### 启动

```bash
# 启动 Milvus
docker compose -f vector-database.yml up -d

# 启动服务
python -m uvicorn app.main:app --host 0.0.0.0 --port 9900
```

Windows 一键启动：
```powershell
.\start-windows.ps1
```

访问：http://localhost:9900

## API 接口

| 功能 | 方法 | 路径 |
|------|------|------|
| 普通对话 | POST | `/api/chat` |
| 流式对话 | POST | `/api/chat_stream` |
| 文件上传 | POST | `/api/upload` |
| AIOps 调研（流式） | POST | `/api/aiops/stream` |
| 健康检查 | GET | `/api/health` |

## 项目结构

```
├── app/
│   ├── agent/aiops/        # LangGraph 调研工作流
│   ├── services/           # RAG、向量存储、文档分割
│   ├── api/                # FastAPI 路由
│   ├── core/               # LLM 工厂、Milvus 客户端
│   └── tools/              # LangChain 工具（知识库查询等）
├── static/                 # 前端页面
├── aiops-docs/             # 知识库文档（Markdown）
└── vector-database.yml     # Milvus Docker Compose
```

## 许可证

MIT
