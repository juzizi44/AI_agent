"""兰大就业网招聘信息工具 - 仅抓取并返回网页 HTML"""

from typing import List, Tuple

from langchain_core.documents import Document
from langchain_core.tools import tool
from langchain_community.document_loaders import FireCrawlLoader
from loguru import logger

from app.config import config


@tool(response_format="content_and_artifact")
def search_lzu_jobs() -> Tuple[str, List[Document]]:
    """抓取兰州大学就业网招聘列表页完整 HTML，并返回给 LLM 自行总结。

    当用户询问兰大就业网招聘信息时，调用此工具。

    Returns:
        Tuple[str, List[Document]]: (完整 HTML 字符串, 原始文档列表)
    """
    target_url = "https://job.lzu.edu.cn/html/69/article/list/list_1.html"
    api_key = config.firecrawl_api_key

    if not api_key:
        logger.error("未配置 FIRECRAWL_API_KEY，无法抓取兰大就业网")
        return "", []

    try:
        logger.info(f"兰大就业网抓取工具被调用: url={target_url}")

        loader = FireCrawlLoader(
            api_key=api_key,
            url=target_url,
            mode="scrape",
        )
        docs = loader.load()

        if not docs:
            logger.warning("Firecrawl 未返回任何文档")
            return "", []

        first_doc = docs[0]
        html_content = ""
        if isinstance(first_doc.metadata, dict):
            html_content = first_doc.metadata.get("rawHtml", "")
        if not html_content:
            html_content = first_doc.page_content or ""

        if not html_content:
            logger.warning("抓取成功但内容为空")
            return "", docs

        logger.info(f"兰大就业网抓取成功，HTML长度: {len(html_content)}")

        output_doc = Document(
            page_content=html_content,
            metadata={
                "source": target_url,
                "tool": "search_lzu_jobs",
                "content_type": "text/html",
            },
        )
        return html_content, [output_doc]

    except Exception as e:
        logger.error(f"兰大就业网抓取失败: {e}", exc_info=True)
        return "", []
