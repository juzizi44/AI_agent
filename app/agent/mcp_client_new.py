"""MCP client manager.
Provides a global singleton MCP client to avoid repeated initialization.
"""

from typing import Any, Optional

from langchain_mcp_adapters.client import MultiServerMCPClient
from loguru import logger


# 全局单例 MCP 客户端（懒加载）
_mcp_client: Optional[MultiServerMCPClient] = None
# Optional[...] = 允许是 None ，= None = 一开始就是空的


def _create_mcp_client(
    servers: dict[str, dict[str, str]],
) -> MultiServerMCPClient:
    """创建原生 MCP 客户端实例"""
    return MultiServerMCPClient(servers)


async def get_mcp_client(
    servers: Optional[dict[str, dict[str, str]]] = None,
    force_new: bool = False,
) -> MultiServerMCPClient:
    """
    获取全局单例 MCP 客户端
    - 默认单例模式
    - force_new=True 强制创建新客户端
    """
    global _mcp_client

    if not servers:
        raise ValueError("MCP servers are required. Please pass `servers` explicitly.")

    # 强制新建：不使用单例
    if force_new:
        logger.info("创建新的 MCP 客户端实例")
        return _create_mcp_client(servers)

    # 单例逻辑：没有就创建，有就直接返回
    if _mcp_client is None:
        logger.info("初始化全局 MCP 客户端...")
        _mcp_client = _create_mcp_client(servers)
        logger.info("全局 MCP 客户端初始化完成")

    return _mcp_client