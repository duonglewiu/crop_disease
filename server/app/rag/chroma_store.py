"""
Quản lý vòng đời ChromaDB VectorStore, bộ nhớ đệm BM25 theo `crop_scope`
và Singleton Cross-Encoder Reranker (`FlashrankRerank` ONNX).
"""

import os
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from langchain_chroma import Chroma
from langchain_community.document_compressors.flashrank_rerank import FlashrankRerank
from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.retrievers import BaseRetriever
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from app.core.config import settings
from app.rag.llm import build_langchain_embeddings
from app.rag.retriever import HybridFlashrankRetriever
from app.rag.scopes import normalize_crop_scope, resolve_allowed_scopes

__all__ = [
    "ChromaStoreManager",
    "HybridFlashrankRetriever",
    "build_langchain_embeddings",
    "chroma_manager",
    "normalize_crop_scope",
]


def _resolve_safe_chroma_dir(raw_dir: str) -> str:
    """
    HNSW backend của ChromaDB trên Windows gặp lỗi `Error loading hnsw index` khi đường dẫn
    chứa ký tự Unicode tiếng Việt (vd: `Đồ án tốt nghiệp`).
    Tự động chuyển sang thư mục ASCII bền vững trên Windows; Docker Linux (`/app/chroma_db`) giữ nguyên.
    """
    abs_dir = os.path.abspath(raw_dir)
    if os.name == "nt" and not abs_dir.isascii():
        ascii_home = os.path.abspath(str(Path.home()))
        if ascii_home.isascii():
            return os.path.join(ascii_home, ".agroscan_chroma_db")
        return os.path.join(tempfile.gettempdir(), "agroscan_chroma_db")
    return abs_dir


def _is_rate_limit_error(exc: BaseException) -> bool:
    msg = str(exc)
    return "429" in msg or "RESOURCE_EXHAUSTED" in msg


class ChromaStoreManager:
    """Quản lý lưu trữ ChromaDB, nạp dữ liệu theo lô (batch + tenacity retry) và cache Retriever."""

    def __init__(self) -> None:
        self.persist_directory = _resolve_safe_chroma_dir(settings.CHROMA_PERSIST_DIR)
        self.collection_name = settings.CHROMA_COLLECTION_NAME
        os.makedirs(self.persist_directory, exist_ok=True)

        self._vectorstore: Optional[Chroma] = None
        self._embedding_fn: Optional[Embeddings] = None
        self._reranker_cache: Dict[int, FlashrankRerank] = {}
        self._bm25_cache: Dict[Tuple[str, ...], Tuple[Optional[BM25Retriever], int]] = {}

    def invalidate_caches(self) -> None:
        """Xóa cache BM25 sau khi kho tri thức được nạp lại."""
        self._bm25_cache.clear()

    def warmup(self) -> None:
        """Nạp sẵn mô hình Cross-Encoder FlashRank ONNX vào RAM ngay khi server khởi động."""
        _ = self._get_reranker(top_k=3)

    @property
    def embedding_fn(self) -> Embeddings:
        if self._embedding_fn is None:
            self._embedding_fn = build_langchain_embeddings()
        return self._embedding_fn

    def _create_vectorstore(self, embedding_fn: Embeddings) -> Chroma:
        return Chroma(
            collection_name=self.collection_name,
            embedding_function=embedding_fn,
            persist_directory=self.persist_directory,
            collection_metadata={
                "description": "Kho tri thức nông học phân vùng chuẩn LangChain"
            },
        )

    @property
    def vectorstore(self) -> Chroma:
        if self._vectorstore is None:
            self._vectorstore = self._create_vectorstore(self.embedding_fn)
        return self._vectorstore

    def _get_reranker(self, top_k: int = 3) -> FlashrankRerank:
        """Tái sử dụng duy nhất 1 ONNX Ranker trong RAM (tránh nạp lại ~150MB mỗi lượt hỏi)."""
        if top_k not in self._reranker_cache:
            if self._reranker_cache:
                existing = next(iter(self._reranker_cache.values()))
                self._reranker_cache[top_k] = FlashrankRerank(
                    client=existing.client,
                    model=settings.RERANKER_MODEL_NAME,
                    top_n=top_k,
                )
            else:
                self._reranker_cache[top_k] = FlashrankRerank(
                    model=settings.RERANKER_MODEL_NAME,
                    top_n=top_k,
                )
        return self._reranker_cache[top_k]

    @retry(
        retry=retry_if_exception(_is_rate_limit_error),
        stop=stop_after_attempt(5),
        wait=wait_exponential(multiplier=10, min=15, max=90),
        reraise=True,
    )
    def _add_batch_with_retry(self, batch_docs: List[Document], batch_ids: List[str]) -> None:
        self.vectorstore.add_documents(documents=batch_docs, ids=batch_ids)

    def reset_and_add_documents(
        self, documents: List[Document], batch_size: Optional[int] = None
    ) -> int:
        """
        Kiểm tra kết nối Embedding API, sau đó xóa collection cũ và nạp lại theo lô an toàn.
        """
        if not documents:
            return 0

        provider = (settings.LLM_PROVIDER or "google_gemini").lower().strip()
        effective_batch = batch_size or (150 if provider in ("openrouter", "openai") else 80)
        pace_sec = 0.2 if provider in ("openrouter", "openai") else 1.0

        # Xác thực Embedding API trước khi xóa collection hiện có
        emb = self.embedding_fn
        emb.embed_query("ping")

        try:
            self.vectorstore.delete_collection()
        except Exception:
            pass
        self._vectorstore = self._create_vectorstore(emb)

        total_docs = len(documents)
        for start_idx in range(0, total_docs, effective_batch):
            batch_docs = documents[start_idx : start_idx + effective_batch]
            end_idx = start_idx + len(batch_docs)
            batch_ids = [f"langchain_chunk_{i}" for i in range(start_idx, end_idx)]
            self._add_batch_with_retry(batch_docs, batch_ids)
            print(f"  [Embed] Đã nhúng thành công {end_idx}/{total_docs} chunks...", flush=True)
            if end_idx < total_docs:
                time.sleep(pace_sec)

        self.invalidate_caches()
        return total_docs

    def add_core_documents(self, documents: List[Document], id_prefix: str) -> int:
        """Bổ sung trực tiếp các chunks đã kiểm định vào Kho Tri thức Lõi (không xóa 3.672 chunks cũ) và làm mới BM25."""
        if not documents:
            return 0
        batch_size = 100
        for start_idx in range(0, len(documents), batch_size):
            batch_docs = documents[start_idx : start_idx + batch_size]
            batch_ids = [
                f"{id_prefix}_c{i}" for i in range(start_idx, start_idx + len(batch_docs))
            ]
            self._add_batch_with_retry(batch_docs, batch_ids)
        self.invalidate_caches()
        return len(documents)

    def get_all_documents(self, allowed_scopes: Optional[List[str]] = None) -> List[Document]:
        """Truy xuất danh sách Document trong Chroma (có lọc `crop_scope`) để dựng chỉ mục BM25."""
        where_filter = {"crop_scope": {"$in": allowed_scopes}} if allowed_scopes else None
        raw = self.vectorstore.get(where=where_filter, include=["documents", "metadatas"])
        docs_list = raw.get("documents") or []
        metas_list = raw.get("metadatas") or [{} for _ in docs_list]
        return [
            Document(page_content=text, metadata=meta or {})
            for text, meta in zip(docs_list, metas_list)
            if text
        ]

    def _get_cached_bm25(
        self, allowed_scopes: Optional[List[str]], candidate_k: int
    ) -> Tuple[Optional[BM25Retriever], int, Optional[List[str]]]:
        """Cache `BM25Retriever` trong RAM theo từng `crop_scope`."""
        cache_key = tuple(allowed_scopes) if allowed_scopes else ("__all__",)
        if cache_key in self._bm25_cache:
            cached_bm25, doc_count = self._bm25_cache[cache_key]
            if cached_bm25 is not None:
                cached_bm25.k = min(candidate_k, max(doc_count, 1))
            return cached_bm25, doc_count, allowed_scopes

        scoped_docs = self.get_all_documents(allowed_scopes=allowed_scopes)
        effective_scopes = allowed_scopes
        if not scoped_docs and allowed_scopes is not None:
            return self._get_cached_bm25(allowed_scopes=None, candidate_k=candidate_k)

        doc_count = len(scoped_docs)
        bm25 = (
            BM25Retriever.from_documents(scoped_docs, k=min(candidate_k, doc_count))
            if doc_count > 0
            else None
        )
        self._bm25_cache[cache_key] = (bm25, doc_count)
        return bm25, doc_count, effective_scopes

    def get_retriever(
        self,
        top_k: int = 3,
        crop_filter: Optional[str] = None,
        workspace_id: Optional[str] = None,
    ) -> BaseRetriever:
        """Trả về `HybridFlashrankRetriever` phân vùng theo loài cây & Workspace (Core Dense + Cached BM25 + User Collection + Rerank)."""
        allowed_scopes = resolve_allowed_scopes(crop_filter)
        candidate_k = max(top_k + 1, 4)
        bm25_retriever, doc_count, effective_scopes = self._get_cached_bm25(
            allowed_scopes=allowed_scopes,
            candidate_k=candidate_k,
        )

        search_kwargs: Dict[str, Any] = {"k": min(candidate_k, max(doc_count, 1))}
        if effective_scopes:
            search_kwargs["filter"] = {"crop_scope": {"$in": effective_scopes}}

        # Dual-Collection Retrieval: chỉ kích hoạt User Collection khi Workspace hiện tại có tài liệu đang bật khớp phạm vi
        from app.rag.user_knowledge import user_knowledge_manager

        user_vector_retriever = user_knowledge_manager.as_scoped_retriever(
            top_k=max(top_k, 3),
            allowed_scopes=effective_scopes,
            workspace_id=workspace_id,
        )
        max_candidates = max(top_k * 2 + 2, 8) if user_vector_retriever is not None else max(top_k * 2, 6)

        return HybridFlashrankRetriever(
            vector_retriever=self.vectorstore.as_retriever(search_kwargs=search_kwargs),
            bm25_retriever=bm25_retriever,
            user_vector_retriever=user_vector_retriever,
            reranker=self._get_reranker(top_k=top_k),
            top_k=top_k,
            max_rerank_candidates=max_candidates,
        )

    def search_similar(
        self,
        query: str,
        n_results: int = 3,
        crop_filter: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Tiện ích tra cứu nhanh trả về danh sách dict đã Rerank theo phân vùng loài cây."""
        if self.get_count() == 0:
            return []
        docs = self.get_retriever(top_k=n_results, crop_filter=crop_filter).invoke(query)
        return [{"content": d.page_content, "metadata": dict(d.metadata or {})} for d in docs]

    def get_count(self) -> int:
        try:
            return int(self.vectorstore._collection.count())
        except Exception as exc:
            print(f"[ChromaStore Warning] get_count() failed: {exc}", flush=True)
            return 0


chroma_manager = ChromaStoreManager()
