"""向量嵌入服务模块 - 使用官方 DashScopeEmbeddings"""

from langchain_community.embeddings import DashScopeEmbeddings

from app.config import config


# 全局单例（LangChain 官方封装）
vector_embedding_service = DashScopeEmbeddings(
    model=config.dashscope_embedding_model,
    dashscope_api_key=config.dashscope_api_key,
)

