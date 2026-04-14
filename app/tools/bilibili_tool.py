"""Bilibili tools."""

import json
import os
from typing import Any

from bilibili_api import Credential, comment, video
from langchain_core.tools import tool
from loguru import logger


@tool
async def get_bilibili_video_profile(bvid: str = "BV11zXCBFEMo") -> str:
    """Get Bilibili video title and description by BV id.

    Args:
        bvid: Video BV id.

    Returns:
        JSON string with title and description.
    """
    try:
        if not bvid:
            return json.dumps({"error": "bvid is required"}, ensure_ascii=False)

        v = video.Video(bvid=bvid)
        info = await v.get_info()
        result = {
            "bvid": bvid,
            "title": info.get("title", ""),
            "desc": info.get("desc", ""),
        }
        logger.info("get_bilibili_video_profile success: bvid={}", bvid)
        return json.dumps(result, ensure_ascii=False)
    except Exception as e:
        logger.error("get_bilibili_video_profile failed: {}", e)
        return json.dumps({"error": str(e)}, ensure_ascii=False)


@tool
async def get_bilibili_video_comments(
    bvid: str,
    limit: int = 50,
    page_index: int = 1,
    sessdata: str = "",
    bili_jct: str = "",
    buvid3: str = "",
) -> str:
    """Get comments for a Bilibili video and return simplified JSON.

    Args:
        bvid: Video BV id, e.g. BV11zXCBFEMo.
        limit: Max comments to return.
        page_index: Legacy page index fallback, starts from 1.
        sessdata: Optional login cookie; if empty, reads env BILIBILI_SESSDATA.
        bili_jct: Optional csrf cookie; if empty, reads env BILIBILI_BILI_JCT.
        buvid3: Optional buvid3 cookie; if empty, reads env BILIBILI_BUVID3.

    Returns:
        JSON string containing metadata and comments.
    """
    try:
        if not bvid:
            return json.dumps({"error": "bvid is required"}, ensure_ascii=False)
        if limit <= 0:
            return json.dumps({"error": "limit must be greater than 0"}, ensure_ascii=False)
        if page_index <= 0:
            return json.dumps({"error": "page_index must be greater than 0"}, ensure_ascii=False)

        sessdata_val = sessdata or os.getenv("BILIBILI_SESSDATA", "")
        bili_jct_val = bili_jct or os.getenv("BILIBILI_BILI_JCT", "")
        buvid3_val = buvid3 or os.getenv("BILIBILI_BUVID3", "")

        credential = None
        if sessdata_val:
            credential = Credential(
                sessdata=sessdata_val,
                bili_jct=bili_jct_val,
                buvid3=buvid3_val,
            )

        v = video.Video(bvid=bvid, credential=credential)
        info = await v.get_info()
        aid = info.get("aid")
        if aid is None:
            return json.dumps({"error": "failed to resolve aid from bvid"}, ensure_ascii=False)

        result: list[dict[str, Any]] = []
        all_count = 0
        offset = ""

        # New endpoint with offset pagination (works best after login cookie is provided).
        for _ in range(20):
            comments_data: dict[str, Any] = await comment.get_comments_lazy(
                oid=int(aid),
                type_=comment.CommentResourceType.VIDEO,
                offset=offset,
                order=comment.OrderType.TIME,
                credential=credential,
            )
            cursor = comments_data.get("cursor") or {}
            all_count = int(cursor.get("all_count") or all_count or 0)
            replies = comments_data.get("replies") or []

            for c in replies:
                result.append(
                    {
                        "user": ((c.get("member") or {}).get("uname") or ""),
                        "content": ((c.get("content") or {}).get("message") or ""),
                        "like": c.get("like", 0),
                        "time": c.get("ctime", 0),
                    }
                )
                if len(result) >= limit:
                    break

            if len(result) >= limit:
                break

            next_offset = ((cursor.get("pagination_reply") or {}).get("next_offset") or "")
            is_end = bool(cursor.get("is_end", True))
            if is_end or not next_offset or next_offset == offset:
                break
            offset = str(next_offset)

        # Legacy API fallback.
        if not result:
            comments_data = await comment.get_comments(
                oid=int(aid),
                type_=comment.CommentResourceType.VIDEO,
                page_index=page_index,
                credential=credential,
            )
            replies = comments_data.get("replies") or []
            for c in replies[:limit]:
                result.append(
                    {
                        "user": ((c.get("member") or {}).get("uname") or ""),
                        "content": ((c.get("content") or {}).get("message") or ""),
                        "like": c.get("like", 0),
                        "time": c.get("ctime", 0),
                    }
                )

        logger.info(
            "get_bilibili_video_comments success: bvid={}, count={}, all_count={}, credential={}",
            bvid,
            len(result),
            all_count,
            bool(credential),
        )
        return json.dumps(
            {
                "bvid": bvid,
                "requested_limit": limit,
                "fetched_count": len(result),
                "all_count": all_count,
                "used_credential": bool(credential),
                "comments": result[:limit],
            },
            ensure_ascii=False,
        )
    except Exception as e:
        logger.error("get_bilibili_video_comments failed: {}", e)
        return json.dumps({"error": str(e)}, ensure_ascii=False)
