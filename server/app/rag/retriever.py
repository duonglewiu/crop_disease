"""
Scoped Hybrid Retriever chuẩn LangChain v1:
- Chạy song song Dense Semantic Search (Chroma) + Sparse Lexical Search (BM25) bằng `RunnableParallel`.
- Trộn xen kẽ ứng viên & giới hạn độ dài trích đoạn khi chấm điểm bằng Cross-Encoder ONNX (`FlashrankRerank`).
"""

from typing import List, Optional

from flashrank import Ranker  # noqa: F401 - Cần thiết cho model_rebuild của Pydantic v2
from langchain_community.document_compressors.flashrank_rerank import FlashrankRerank
from langchain_community.retrievers import BM25Retriever
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_core.runnables import RunnableParallel
from pydantic import ConfigDict

FlashrankRerank.model_rebuild()


class HybridFlashrankRetriever(BaseRetriever):
    """LangChain BaseRetriever kết hợp Dual-Collection (Core Dense + Sparse BM25 + User Dense via `RunnableParallel`) và Cross-Encoder FlashRank."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    vector_retriever: BaseRetriever
    bm25_retriever: Optional[BM25Retriever] = None
    user_vector_retriever: Optional[BaseRetriever] = None
    reranker: FlashrankRerank
    top_k: int = 3
    max_rerank_candidates: int = 6
    rerank_preview_chars: int = 450

    def _merge_candidates(self, buckets: List[List[Document]]) -> List[Document]:
        """Trộn xen kẽ ứng viên từ các nguồn (Core Dense / Core Sparse / User Dense), khử trùng lặp và giới hạn tối đa `max_rerank_candidates`."""
        non_empty = [b for b in buckets if b]
        if not non_empty:
            return []
        merged: List[Document] = []
        seen = set()
        max_len = max(len(b) for b in non_empty)
        for i in range(max_len):
            for bucket in non_empty:
                if i < len(bucket):
                    doc = bucket[i]
                    key = doc.page_content.strip()
                    if key and key not in seen:
                        seen.add(key)
                        merged.append(doc)
                        if len(merged) >= self.max_rerank_candidates:
                            return merged
        return merged

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun,
    ) -> List[Document]:
        child_cfg = {"callbacks": run_manager.get_child()}

        branches = {"dense": self.vector_retriever}
        if self.bm25_retriever is not None:
            branches["sparse"] = self.bm25_retriever
        if self.user_vector_retriever is not None:
            branches["user_dense"] = self.user_vector_retriever

        if len(branches) > 1:
            results = RunnableParallel(**branches).invoke(query, config=child_cfg)
            buckets = [
                results.get("dense", []),
                results.get("user_dense", []),
                results.get("sparse", []),
            ]
        else:
            buckets = [self.vector_retriever.invoke(query, config=child_cfg)]

        candidates = self._merge_candidates(buckets)
        if len(candidates) <= self.top_k:
            return candidates

        # Cắt trích đoạn ngắn khi chấm điểm Cross-Encoder để tăng tốc O(N^2) trên CPU,
        # sau đó ánh xạ trả về nguyên vẹn Document đầy đủ cho LLM
        preview_docs = [
            Document(
                page_content=doc.page_content[: self.rerank_preview_chars],
                metadata={**dict(doc.metadata or {}), "_orig_idx": idx},
            )
            for idx, doc in enumerate(candidates)
        ]

        reranked = list(
            self.reranker.compress_documents(
                documents=preview_docs,
                query=query,
                callbacks=run_manager.get_child(),
            )
        )

        final_docs: List[Document] = []
        for rdoc in reranked[: self.top_k]:
            orig_idx = (rdoc.metadata or {}).get("_orig_idx")
            if isinstance(orig_idx, int) and 0 <= orig_idx < len(candidates):
                full_doc = candidates[orig_idx]
                score = (rdoc.metadata or {}).get("relevance_score")
                if score is not None:
                    full_doc = Document(
                        page_content=full_doc.page_content,
                        metadata={**dict(full_doc.metadata or {}), "relevance_score": score},
                    )
                final_docs.append(full_doc)
            else:
                final_docs.append(rdoc)
        return final_docs
