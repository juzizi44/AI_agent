"""AI news tools used by market-research workflow."""

import json
import re
import time
from typing import Any
import requests
from eventregistry import EventRegistry, QueryArticlesIter
from langchain_community.document_loaders import FireCrawlLoader
from langchain_core.tools import tool
from loguru import logger
from app.config import config


@tool
def get_ithome_news(url: str = "https://www.ithome.com/") -> str:
    """Fetch iThome homepage HTML."""
    try:
        if not config.firecrawl_api_key:
            return "未配置 FIRECRAWL_API_KEY"

        loader = FireCrawlLoader(api_key=config.firecrawl_api_key, url=url, mode="scrape")
        docs = loader.load()
        if not docs:
            return ""

        doc = docs[0]
        html_content = ""
        if isinstance(doc.metadata, dict):
            html_content = doc.metadata.get("rawHtml", "")
        if not html_content:
            html_content = doc.page_content or ""

        logger.info("get_ithome_news success, html length={}", len(html_content))
        return html_content
    except Exception as e:
        logger.error("get_ithome_news failed: {}", e)
        return ""


@tool
def get_current_news(keywords: str = "AI", limit: int = 10) -> str:
    """Fetch current news from Currents API with retry/backoff."""
    try:
        if not config.currents_api_key:
            return json.dumps([], ensure_ascii=False)

        keyword_text = (keywords or "").strip() or "AI"
        headers = {"Authorization": config.currents_api_key}
        params = {"keywords": keyword_text}

        data: dict[str, Any] = {}
        max_retries = 2
        for attempt in range(max_retries):
            response = requests.get(
                "https://api.currentsapi.services/v1/search",
                headers=headers,
                params=params,
                timeout=(5, 8),
            )

            if response.status_code == 429:
                sleep_seconds = 2 * (attempt + 1)
                logger.warning(
                    "get_current_news 429 rate limited, keywords='{}', retry in {}s",
                    keyword_text,
                    sleep_seconds,
                )
                time.sleep(sleep_seconds)
                continue

            response.raise_for_status()
            data = response.json()
            break

        news = data.get("news", [])[: max(limit, 1)]
        slim_news = [
            {
                "title": item.get("title", ""),
                "description": item.get("description", ""),
                "url": item.get("url", ""),
                "source": item.get("author", "") or item.get("id", ""),
                "published": item.get("published", ""),
            }
            for item in news
        ]
        return json.dumps(slim_news, ensure_ascii=False)
    except Exception as e:
        logger.error("get_current_news failed: {}", e)
        return json.dumps([], ensure_ascii=False)


@tool
def get_eventregistry(limit: int = 10, concept: str = "Artificial intelligence") -> str:
    """Fetch news from EventRegistry by concept."""
    try:
        if not config.eventregistry_api_key:
            return json.dumps([], ensure_ascii=False)

        concept_text = re.sub(r"\s+", " ", (concept or "")).strip() or "Artificial intelligence"
        er = EventRegistry(
            apiKey=config.eventregistry_api_key,
            repeatFailedRequestCount=0,
        )
        concept_uri = er.getConceptUri(concept_text)

        if not concept_uri:
            logger.warning("get_eventregistry no concept_uri for concept='{}'", concept_text)
            return json.dumps([], ensure_ascii=False)

        q = QueryArticlesIter(conceptUri=concept_uri)

        articles = []
        for art in q.execQuery(er, sortBy="rel", maxItems=max(limit, 1)):
            articles.append(
                {
                    "title": art.get("title", ""),
                    "source": (art.get("source") or {}).get("title", ""),
                    "url": art.get("url", ""),
                }
            )

        return json.dumps(articles, ensure_ascii=False)
    except Exception as e:
        logger.error("get_eventregistry failed: {}", e)
        return json.dumps([], ensure_ascii=False)
