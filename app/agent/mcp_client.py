"""MCP client manager.
Provides a global singleton MCP client to avoid repeated initialization.
"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, Optional

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.interceptors import MCPToolCallRequest
from loguru import logger
from mcp.types import CallToolResult, TextContent


# Global MCP client (lazy init)
_mcp_client: Optional[MultiServerMCPClient] = None


async def retry_interceptor(
    request: MCPToolCallRequest,
    handler: Callable[[MCPToolCallRequest], Awaitable[CallToolResult]],
    max_retries: int = 3,
    delay: float = 1.0,
) -> CallToolResult:
    """Retry MCP tool calls with exponential backoff."""
    last_error: Exception | None = None

    for attempt in range(max_retries):
        try:
            logger.info(
                "调用 MCP 工具: {} (服务器: {}, 第 {}/{} 次尝试)",
                request.name,
                request.server_name,
                attempt + 1,
                max_retries,
            )
            result = await handler(request)
            logger.info("MCP 工具 {} 调用成功", request.name)
            return result

        except Exception as e:  # noqa: BLE001
            last_error = e
            logger.warning(
                "MCP 工具 {} 调用失败 (第 {}/{} 次): {}",
                request.name,
                attempt + 1,
                max_retries,
                str(e),
            )

            if attempt < max_retries - 1:
                wait_time = delay * (2**attempt)
                logger.info("等待 {:.1f} 秒后重试...", wait_time)
                await asyncio.sleep(wait_time)

    error_msg = f"工具 {request.name} 在 {max_retries} 次重试后仍然失败: {last_error}"
    logger.error(error_msg)
    return CallToolResult(content=[TextContent(type="text", text=error_msg)], isError=True)


def _create_mcp_client(
    servers: dict[str, dict[str, str]],
    tool_interceptors: list | None = None,
) -> MultiServerMCPClient:
    """Create MCP client instance."""
    kwargs: dict[str, Any] = {}
    if tool_interceptors:
        kwargs["tool_interceptors"] = tool_interceptors
    return MultiServerMCPClient(servers, **kwargs)  # type: ignore[arg-type]


async def get_mcp_client(
    servers: Optional[dict[str, dict[str, str]]] = None,
    tool_interceptors: list | None = None,
    force_new: bool = False,
) -> MultiServerMCPClient:
    """Get or initialize MCP client (without retry interceptor).

    Singleton mode is used by default unless `force_new=True`.
    """
    global _mcp_client
    if not servers:
        raise ValueError("MCP servers are required. Please pass `servers` explicitly.")

    if force_new:
        logger.info("创建新的 MCP 客户端实例（非单例）")
        return _create_mcp_client(servers, tool_interceptors)

    if _mcp_client is None:
        logger.info("初始化全局 MCP 客户端...")
        _mcp_client = _create_mcp_client(servers, tool_interceptors)
        logger.info("全局 MCP 客户端初始化完成")

    return _mcp_client


async def get_mcp_client_with_retry(
    servers: Optional[dict[str, dict[str, str]]] = None,
    tool_interceptors: list | None = None,
    force_new: bool = False,
) -> MultiServerMCPClient:
    """Get or initialize MCP client with retry interceptor."""
    interceptors = [retry_interceptor]
    if tool_interceptors:
        interceptors.extend(tool_interceptors)

    return await get_mcp_client(
        servers=servers,
        tool_interceptors=interceptors,
        force_new=force_new,
    )
