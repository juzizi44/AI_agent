"""Vector store manager wrapping langchain_milvus.Milvus."""

from __future__ import annotations

import time
import uuid
from typing import List

from langchain_core.documents import Document
from langchain_milvus import Milvus
from loguru import logger

from app.config import config
from app.services.vector_embedding_service import vector_embedding_service


COLLECTION_NAME = "biz"


class VectorStoreManager:
    """Manage a shared Milvus vector store instance."""

    def __init__(self) -> None:
        self.vector_store: Milvus | None = None
        self.collection_name = COLLECTION_NAME

        # Allow app startup even if Milvus is not ready yet.
        try:
            self._initialize_vector_store()
        except Exception as e:
            logger.warning("Milvus not ready, vector store init deferred: {}", e)

    def _initialize_vector_store(self) -> None:
        connection_args = {
            "host": config.milvus_host,
            "port": config.milvus_port,
        }

        self.vector_store = Milvus(
            embedding_function=vector_embedding_service,
            collection_name=self.collection_name,
            connection_args=connection_args,
            auto_id=False,
            drop_old=False,
            text_field="content",
            vector_field="vector",
            primary_field="id",
            metadata_field="metadata",
        )

        logger.info(
            "VectorStore initialized: {}:{}, collection={}",
            config.milvus_host,
            config.milvus_port,
            self.collection_name,
        )

    def _ensure_vector_store(self) -> None:
        if self.vector_store is None:
            self._initialize_vector_store()

    def add_documents(self, documents: List[Document]) -> List[str]:
        """Batch add documents (with embedding) into Milvus."""
        self._ensure_vector_store()
        assert self.vector_store is not None

        start_time = time.time()
        ids = [str(uuid.uuid4()) for _ in documents]
        result_ids = self.vector_store.add_documents(documents, ids=ids)

        elapsed = time.time() - start_time
        avg = elapsed / len(documents) if documents else 0.0
        logger.info(
            "Added {} docs to VectorStore in {:.2f}s (avg {:.2f}s/doc)",
            len(documents),
            elapsed,
            avg,
        )
        return result_ids

    def delete_by_source(self, file_path: str) -> int:
        """Delete all chunks for one source file."""
        self._ensure_vector_store()
        assert self.vector_store is not None

        expr = f'metadata["_source"] == "{file_path}"'
        try:
            # Preferred path: use LangChain Milvus wrapper directly.
            result = self.vector_store.delete(expr=expr)
            deleted_count = result.delete_count if hasattr(result, "delete_count") else 0
            logger.info("Deleted old chunks by source: {}, count={}", file_path, deleted_count)
            return deleted_count
        except Exception as e:
            # Compatibility fallback: retain old behavior via pymilvus collection.
            logger.warning("Delete via vector_store failed, fallback to pymilvus: {}", e)
            try:
                from app.core.milvus_client import milvus_manager

                collection = milvus_manager.get_collection()
                fallback_result = collection.delete(expr)
                deleted_count = (
                    fallback_result.delete_count if hasattr(fallback_result, "delete_count") else 0
                )
                logger.info(
                    "Deleted old chunks by source (fallback): {}, count={}",
                    file_path,
                    deleted_count,
                )
                return deleted_count
            except Exception as fallback_error:
                logger.warning("Delete old chunks failed (possibly first index): {}", fallback_error)
                return 0

    def get_vector_store(self) -> Milvus:
        self._ensure_vector_store()
        assert self.vector_store is not None
        return self.vector_store

vector_store_manager = VectorStoreManager()
