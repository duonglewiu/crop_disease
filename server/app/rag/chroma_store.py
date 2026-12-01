"""
Quản lý VectorStore ChromaDB, Scoped Hybrid Search (Chroma Dense + BM25 Sparse theo `crop_scope`)
và Cross-Encoder Reranking (FlashRank ONNX) 100% trên nền tảng LangChain.
"""

from concurrent.futures import ThreadPoolExecutor
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from flashrank import Ranker  # noqa: F401 - Cần thiết cho model_rebuild của Pydantic v2
from langchain_chroma import Chroma
from langchain_community.document_compressors.flashrank_rerank import FlashrankRerank
from langchain_community.retrievers import BM25Retriever
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.retrievers import BaseRetriever
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_openai import OpenAIEmbeddings
from pydantic import ConfigDict

from app.core.config import settings

FlashrankRerank.model_rebuild()

# Ánh xạ tên thư mục hoặc tên loài cây tiếng Việt/Anh về khóa `crop_scope` chuẩn hóa
_CROP_SCOPE_ALIASES = {
    "general": "general",
    "chung": "general",
    "shared": "general",
    "common": "general",
    "healthy": "general",
    "potato": "potato",
    "khoai_tay": "potato",
    "khoai tay": "potato",
    "tomato": "tomato",
    "ca_chua": "tomato",
    "ca chua": "tomato",
    "corn": "corn",
    "maize": "corn",
    "ngo": "corn",
    "bap": "corn",
    "grape": "grape",
    "nho": "grape",
    "apple": "apple",
    "tao": "apple",
    "pepper": "pepper",
    "peppers": "pepper",
    "ot": "pepper",
    "ot_chuong": "pepper",
    "blueberry": "blueberry",
    "viet_quat": "blueberry",
    "cherry": "cherry",
    "anh_dao": "cherry",
    "orange": "orange",
    "citrus": "orange",
    "cam": "orange",
    "co_mui": "orange",
    "peach": "peach",
    "dao": "peach",
    "raspberry": "raspberry",
    "caneberries": "raspberry",
    "mam_xoi": "raspberry",
    "soybean": "soybean",
    "dau_tuong": "soybean",
    "dau_nanh": "soybean",
    "squash": "squash",
    "cucurbits": "squash",
    "bau_bi": "squash",
    "strawberry": "strawberry",
    "dau_tay": "strawberry",
}


def normalize_crop_scope(raw_crop: Optional[str]) -> Optional[str]:
    if not raw_crop:
        return None
    cleaned = raw_crop.strip().lower().replace("-", "_")
    if "___" in cleaned:
        cleaned = cleaned.split("___")[0]
    return _CROP_SCOPE_ALIASES.get(cleaned, cleaned if cleaned else None)


def build_langchain_embeddings() -> Embeddings:
    """Khởi tạo Embedding Model chính thức thông qua LangChain (OpenRouter / OpenAI / Google Gemini)."""
    provider = (settings.LLM_PROVIDER or "google_gemini").lower().strip()

    if provider == "openrouter":
        if not settings.OPENROUTER_API_KEY:
            raise ValueError(
                "Thiếu OPENROUTER_API_KEY trong cấu hình môi trường cho OpenRouter Embeddings."
            )
        emb_model = (settings.EMBEDDING_MODEL_NAME or "openai/text-embedding-3-small").strip()
        if emb_model.startswith("models/"):
            emb_model = "openai/text-embedding-3-small"
        return OpenAIEmbeddings(
            model=emb_model,
            api_key=settings.OPENROUTER_API_KEY,
            base_url=settings.OPENROUTER_BASE_URL,
            check_embedding_ctx_length=False,
            default_headers={
                "HTTP-Referer": settings.OPENROUTER_SITE_URL,
                "X-Title": settings.OPENROUTER_APP_NAME,
            },
        )

    if provider == "openai":
        if not settings.OPENAI_API_KEY:
            raise ValueError(
                "Thiếu OPENAI_API_KEY trong cấu hình môi trường cho OpenAIEmbeddings."
            )
        emb_model = (
            settings.EMBEDDING_MODEL_NAME
            if "text-embedding" in settings.EMBEDDING_MODEL_NAME
            else "text-embedding-3-small"
        )
        return OpenAIEmbeddings(
            model=emb_model,
            api_key=settings.OPENAI_API_KEY,
        )

    if not settings.GEMINI_API_KEY:
        raise ValueError(
            "Thiếu GEMINI_API_KEY trong cấu hình môi trường cho GoogleGenerativeAIEmbeddings."
        )
    emb_model = settings.EMBEDDING_MODEL_NAME
    if not emb_model.startswith("models/"):
        emb_model = "models/gemini-embedding-001"
    return GoogleGenerativeAIEmbeddings(
        model=emb_model,
        google_api_key=settings.GEMINI_API_KEY,
    )


class HybridFlashrankRetriever(BaseRetriever):
    """
    LangChain BaseRetriever chuẩn kết hợp:
    1. Scoped Dense Semantic Search từ `langchain_chroma.Chroma` (`crop_scope IN [crop, 'general']`)
    2. Scoped Sparse Lexical Search từ `langchain_community.retrievers.BM25Retriever` (đã cache theo scope)
    3. Cross-Encoder Reranking từ `FlashrankRerank` Singleton (`ms-marco-MultiBERT-L-12` ONNX)
    Thực thi Dense + Sparse song song và tối ưu số lượng/độ dài ứng viên đưa vào Cross-Encoder.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    vector_retriever: BaseRetriever
    bm25_retriever: Optional[BM25Retriever] = None
    reranker: FlashrankRerank
    top_k: int = 3
    max_rerank_candidates: int = 6

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun,
    ) -> List[Document]:
        child_cb = {"callbacks": run_manager.get_child()}

        if self.bm25_retriever is not None:
            with ThreadPoolExecutor(max_workers=2) as pool:
                fut_dense = pool.submit(self.vector_retriever.invoke, query, child_cb)
                fut_sparse = pool.submit(self.bm25_retriever.invoke, query, child_cb)
                dense_docs = fut_dense.result()
                sparse_docs = fut_sparse.result()
        else:
            dense_docs = self.vector_retriever.invoke(query, config=child_cb)
            sparse_docs = []

        # Trộn ứng viên xen kẽ (Dense ưu tiên xen Sparse) & giới hạn top ứng viên trước khi Rerank
        merged: List[Document] = []
        seen_contents = set()
        max_len = max(len(dense_docs), len(sparse_docs))
        for i in range(max_len):
            for bucket in (dense_docs, sparse_docs):
                if i < len(bucket):
                    doc = bucket[i]
                    key = doc.page_content.strip()
                    if key and key not in seen_contents:
                        seen_contents.add(key)
                        merged.append(doc)
                        if len(merged) >= self.max_rerank_candidates:
                            break
            if len(merged) >= self.max_rerank_candidates:
                break

        if not merged:
            return []

        if len(merged) <= self.top_k:
            return merged

        # Cắt trích đoạn ngắn (450 ký tự) khi chấm điểm Cross-Encoder để tăng tốc O(N^2) ~4-6x,
        # sau đó trả về nguyên vẹn nội dung đầy đủ của Document gốc cho LLM
        short_docs: List[Document] = []
        for idx, doc in enumerate(merged):
            meta_copy = dict(doc.metadata or {})
            meta_copy["_orig_idx"] = idx
            short_docs.append(
                Document(
                    page_content=doc.page_content[:450],
                    metadata=meta_copy,
                )
            )

        reranked_short = list(
            self.reranker.compress_documents(
                documents=short_docs,
                query=query,
                callbacks=run_manager.get_child(),
            )
        )

        final_docs: List[Document] = []
        for rdoc in reranked_short[: self.top_k]:
            orig_idx = (rdoc.metadata or {}).get("_orig_idx")
            if isinstance(orig_idx, int) and 0 <= orig_idx < len(merged):
                full_doc = merged[orig_idx]
                if "relevance_score" in (rdoc.metadata or {}):
                    full_doc = Document(
                        page_content=full_doc.page_content,
                        metadata={
                            **dict(full_doc.metadata or {}),
                            "relevance_score": rdoc.metadata["relevance_score"],
                        },
                    )
                final_docs.append(full_doc)
            else:
                final_docs.append(rdoc)
        return final_docs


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


class ChromaStoreManager:
    """
    Quản lý LangChain Chroma VectorStore & Scoped Hybrid Reranking Retriever.
    """

    def __init__(self) -> None:
        self.persist_directory = _resolve_safe_chroma_dir(settings.CHROMA_PERSIST_DIR)
        self.collection_name = settings.CHROMA_COLLECTION_NAME
        os.makedirs(self.persist_directory, exist_ok=True)

        self._vectorstore: Optional[Chroma] = None
        self._embedding_fn: Optional[Embeddings] = None
        self._reranker_cache: Dict[int, FlashrankRerank] = {}
        self._bm25_cache: Dict[Tuple[str, ...], Tuple[Optional[BM25Retriever], int]] = {}

    def invalidate_caches(self) -> None:
        """Xóa bộ nhớ đệm BM25 khi kho tri thức vừa được nạp lại (ingest)."""
        self._bm25_cache.clear()

    def warmup(self) -> None:
        """Nạp trước mô hình Cross-Encoder FlashRank ONNX vào RAM ngay khi server khởi động."""
        _ = self._get_reranker(top_k=3)

    @property
    def embedding_fn(self) -> Embeddings:
        if self._embedding_fn is None:
            self._embedding_fn = build_langchain_embeddings()
        return self._embedding_fn

    def _get_reranker(self, top_k: int = 3) -> FlashrankRerank:
        """Giữ nguyên 1 instance ONNX Ranker trong RAM (tránh nạp lại ~150MB mỗi lượt hỏi)."""
        if top_k not in self._reranker_cache:
            # Tái sử dụng trực tiếp Ranker đã nạp trong RAM nếu đã có top_k khác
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

    @property
    def vectorstore(self) -> Chroma:
        if self._vectorstore is None:
            self._vectorstore = Chroma(
                collection_name=self.collection_name,
                embedding_function=self.embedding_fn,
                persist_directory=self.persist_directory,
                collection_metadata={
                    "description": "Kho tri thức nông học phân vùng chuẩn LangChain + Gemini Embedding"
                },
            )
        return self._vectorstore

    def reset_and_add_documents(
        self, documents: List[Document], batch_size: Optional[int] = None
    ) -> int:
        """
        Xóa dữ liệu cũ và nạp danh sách LangChain Document chuẩn kèm `crop_scope`, `pest_type`, `source_url`.
        Kiểm tra kết nối Embedding API trước khi xóa collection cũ để không bao giờ làm mất dữ liệu khi mất mạng.
        """
        if not documents:
            return 0

        provider = (settings.LLM_PROVIDER or "google_gemini").lower().strip()
        effective_batch = batch_size or (150 if provider in ("openrouter", "openai") else 80)
        pace_sec = 0.2 if provider in ("openrouter", "openai") else 1.0

        # Xác thực Embedding API hoạt động trước khi xóa collection hiện có
        emb = self.embedding_fn
        emb.embed_query("ping")

        try:
            self.vectorstore.delete_collection()
        except Exception:
            pass
        self._vectorstore = Chroma(
            collection_name=self.collection_name,
            embedding_function=emb,
            persist_directory=self.persist_directory,
            collection_metadata={
                "description": "Kho tri thức nông học phân vùng chuẩn LangChain"
            },
        )
        total_docs = len(documents)
        for start_idx in range(0, total_docs, effective_batch):
            batch_docs = documents[start_idx : start_idx + effective_batch]
            end_idx = start_idx + len(batch_docs)
            batch_ids = [
                f"langchain_chunk_{i}" for i in range(start_idx, end_idx)
            ]
            for attempt in range(5):
                try:
                    self._vectorstore.add_documents(
                        documents=batch_docs, ids=batch_ids
                    )
                    print(
                        f"  [Embed] Đã nhúng thành công {end_idx}/{total_docs} chunks...",
                        flush=True,
                    )
                    break
                except Exception as exc:
                    err_str = str(exc)
                    if (
                        "429" in err_str or "RESOURCE_EXHAUSTED" in err_str
                    ) and attempt < 4:
                        wait_sec = 25 * (attempt + 1)
                        print(
                            f"  [Rate Limit] Tạm nghỉ {wait_sec}s trước khi nhúng tiếp lô {start_idx}..{end_idx}...",
                            flush=True,
                        )
                        time.sleep(wait_sec)
                    else:
                        raise
            if end_idx < total_docs:
                time.sleep(pace_sec)
        self.invalidate_caches()
        return total_docs

    def get_all_documents(self, allowed_scopes: Optional[List[str]] = None) -> List[Document]:
        """Lấy Document trong Chroma (có lọc theo `allowed_scopes` nếu chỉ định) cho BM25."""
        where_filter = (
            {"crop_scope": {"$in": allowed_scopes}} if allowed_scopes else None
        )
        raw = self.vectorstore.get(
            where=where_filter,
            include=["documents", "metadatas"],
        )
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
        """Cache BM25Retriever trong RAM theo từng `crop_scope` để không đọc lại SQLite mỗi lượt chat."""
        cache_key = tuple(allowed_scopes) if allowed_scopes else ("__all__",)
        if cache_key in self._bm25_cache:
            cached_bm25, doc_count = self._bm25_cache[cache_key]
            if cached_bm25 is not None:
                cached_bm25.k = min(candidate_k, max(doc_count, 1))
            return cached_bm25, doc_count, allowed_scopes

        scoped_docs = self.get_all_documents(allowed_scopes=allowed_scopes)
        effective_scopes = allowed_scopes
        if not scoped_docs and allowed_scopes is not None:
            effective_scopes = None
            cache_key = ("__all__",)
            if cache_key in self._bm25_cache:
                cached_bm25, doc_count = self._bm25_cache[cache_key]
                if cached_bm25 is not None:
                    cached_bm25.k = min(candidate_k, max(doc_count, 1))
                return cached_bm25, doc_count, None
            scoped_docs = self.get_all_documents(allowed_scopes=None)

        doc_count = len(scoped_docs)
        bm25_retriever = (
            BM25Retriever.from_documents(
                scoped_docs,
                k=min(candidate_k, doc_count),
            )
            if doc_count > 0
            else None
        )
        self._bm25_cache[cache_key] = (bm25_retriever, doc_count)
        return bm25_retriever, doc_count, effective_scopes

    def get_retriever(
        self, top_k: int = 3, crop_filter: Optional[str] = None
    ) -> BaseRetriever:
        """
        Trả về Scoped Hybrid Retriever tốc độ cao (đã cache BM25 & FlashRank ONNX trong RAM):
        - Nếu biết `crop_filter` (VD: `'Potato'`), giới hạn không gian tìm kiếm trong
          `crop_scope IN ['potato', 'general']`.
        - Truy xuất song song Dense Semantic (Chroma) + Sparse Lexical (BM25), sau đó Rerank bằng FlashRank.
        """
        scope = normalize_crop_scope(crop_filter)
        allowed_scopes = (
            list(dict.fromkeys([scope, "general"]))
            if scope and scope != "general"
            else None
        )

        candidate_k = max(top_k + 1, 4)
        bm25_retriever, doc_count, effective_scopes = self._get_cached_bm25(
            allowed_scopes=allowed_scopes,
            candidate_k=candidate_k,
        )

        search_kwargs: Dict[str, Any] = {
            "k": min(candidate_k, max(doc_count, 1))
        }
        if effective_scopes:
            search_kwargs["filter"] = {"crop_scope": {"$in": effective_scopes}}

        vector_retriever = self.vectorstore.as_retriever(search_kwargs=search_kwargs)
        reranker = self._get_reranker(top_k=top_k)

        return HybridFlashrankRetriever(
            vector_retriever=vector_retriever,
            bm25_retriever=bm25_retriever,
            reranker=reranker,
            top_k=top_k,
            max_rerank_candidates=max(top_k * 2, 6),
        )

    def search_similar(
        self,
        query: str,
        n_results: int = 3,
        crop_filter: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Hàm tiện ích trả về danh sách dict đã lọc theo phân vùng loài cây."""
        if self.get_count() == 0:
            return []
        retriever = self.get_retriever(top_k=n_results, crop_filter=crop_filter)
        docs = retriever.invoke(query)
        return [
            {"content": d.page_content, "metadata": dict(d.metadata or {})}
            for d in docs
        ]

    def get_count(self) -> int:
        try:
            return int(self.vectorstore._collection.count())
        except Exception as exc:
            print(f"[ChromaStore Warning] get_count() failed: {exc}", flush=True)
            return 0


chroma_manager = ChromaStoreManager()
