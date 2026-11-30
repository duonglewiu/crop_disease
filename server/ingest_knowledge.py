"""
Pipeline quét và nạp tự động toàn bộ thư mục tài liệu chuyên ngành (`data/knowledge_base/`)
theo kiến trúc Phân vùng Tri thức (Scoped + General Knowledge Partitioning):
- Tự động suy luận `crop_scope` từ thư mục con (`general`, `potato`, `tomato`, `corn`, `grape`, `apple`, `pepper`,...).
- Hỗ trợ đa định dạng: `.pdf` (`PyPDFLoader`), `.md` (`MarkdownHeaderTextSplitter`), `.docx` (`Docx2txtLoader`), `.txt` (`TextLoader`).
"""

import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from langchain_community.document_loaders import (
    DirectoryLoader,
    Docx2txtLoader,
    PyPDFLoader,
    TextLoader,
)
from langchain_core.documents import Document
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)

from app.core.config import settings
from app.rag.chroma_store import chroma_manager, normalize_crop_scope


def resolve_knowledge_dir() -> str:
    docker_dir = "/app/knowledge_base"
    if os.path.isdir(docker_dir):
        return docker_dir
    return os.path.abspath(
        os.path.join(os.path.dirname(__file__), "../data/knowledge_base")
    )


def infer_crop_scope_from_path(src_path: str, kb_dir: str) -> str:
    """
    Xác định vùng tri thức (`crop_scope`) dựa trên tên thư mục con trực tiếp trong `knowledge_base/`.
    Nếu file đặt trực tiếp ở gốc `knowledge_base/` hoặc trong `general/`, trả về `'general'`.
    """
    try:
        rel_parts = Path(src_path).resolve().relative_to(Path(kb_dir).resolve()).parts
        if len(rel_parts) >= 2:
            folder_name = rel_parts[0]
            return normalize_crop_scope(folder_name) or "general"
    except Exception:
        pass
    return "general"


_FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", re.DOTALL)
_ALLOWED_FRONTMATTER_KEYS = {
    "title",
    "crop_scope",
    "pest_type",
    "disease_name",
    "region",
    "language",
    "source_provider",
    "source_url",
    "original_pdf",
    "citation",
    "regulatory_note",
}


def _parse_yaml_frontmatter(raw_text: str) -> Tuple[Dict[str, str], str]:
    """
    Tách phần YAML Frontmatter (`--- ... ---`) ở đầu file Markdown (sinh ra từ bộ crawler UC IPM / CPN / Docling)
    để nạp trực tiếp vào metadata của ChromaDB và trả về phần thân Markdown sạch.
    """
    match = _FRONTMATTER_RE.match(raw_text)
    if not match:
        return {}, raw_text

    fm_block = match.group(1)
    body = raw_text[match.end() :]
    parsed: Dict[str, str] = {}

    for line in fm_block.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, raw_val = stripped.split(":", 1)
        key = key.strip()
        if key not in _ALLOWED_FRONTMATTER_KEYS:
            continue
        val = raw_val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        if val:
            parsed[key] = val

    return parsed, body


def _load_and_split_markdown(
    kb_dir: str, text_splitter: RecursiveCharacterTextSplitter
) -> List[Document]:
    loader = DirectoryLoader(
        kb_dir,
        glob="**/*.md",
        loader_cls=TextLoader,
        loader_kwargs={"encoding": "utf-8"},
        silent_errors=False,
    )
    raw_md_docs = loader.load()
    if not raw_md_docs:
        return []

    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=[
            ("#", "document_title"),
            ("##", "crop_group"),
            ("###", "disease_topic"),
        ],
        strip_headers=False,
    )

    md_chunks: List[Document] = []
    for raw_doc in raw_md_docs:
        src_path = raw_doc.metadata.get("source", "knowledge.md")
        file_name = Path(src_path).name
        frontmatter_meta, clean_body = _parse_yaml_frontmatter(raw_doc.page_content)

        inferred_scope = infer_crop_scope_from_path(src_path, kb_dir)
        fm_scope = normalize_crop_scope(frontmatter_meta.get("crop_scope"))
        scope = (
            fm_scope
            if (fm_scope and inferred_scope == "general" and fm_scope != "general")
            else inferred_scope
        )

        header_docs = header_splitter.split_text(clean_body)
        split_docs = text_splitter.split_documents(header_docs)
        for d in split_docs:
            if d.page_content.strip():
                for fm_k, fm_v in frontmatter_meta.items():
                    if fm_k != "crop_scope":
                        d.metadata[fm_k] = fm_v
                d.metadata["source"] = file_name
                d.metadata["crop_scope"] = scope
                d.metadata.setdefault("pest_type", "disease")
                d.metadata["file_type"] = "markdown"
                md_chunks.append(d)
    return md_chunks


def _load_and_split_pdfs(
    kb_dir: str, text_splitter: RecursiveCharacterTextSplitter
) -> List[Document]:
    loader = DirectoryLoader(
        kb_dir,
        glob="**/*.pdf",
        loader_cls=PyPDFLoader,
        silent_errors=False,
    )
    raw_pdf_pages = loader.load()
    if not raw_pdf_pages:
        return []

    non_empty_pages: List[Document] = []
    for page_doc in raw_pdf_pages:
        if not page_doc.page_content or not page_doc.page_content.strip():
            continue
        src_path = page_doc.metadata.get("source", "document.pdf")
        file_name = Path(src_path).name
        scope = infer_crop_scope_from_path(src_path, kb_dir)
        page_num = int(page_doc.metadata.get("page", 0)) + 1
        page_doc.metadata["source"] = file_name
        page_doc.metadata["crop_scope"] = scope
        page_doc.metadata["page_number"] = page_num
        page_doc.metadata["disease_topic"] = f"Trang {page_num}"
        page_doc.metadata["file_type"] = "pdf"
        non_empty_pages.append(page_doc)

    return text_splitter.split_documents(non_empty_pages)


def _load_and_split_docx_and_txt(
    kb_dir: str, text_splitter: RecursiveCharacterTextSplitter
) -> List[Document]:
    extra_docs: List[Document] = []

    docx_loader = DirectoryLoader(
        kb_dir,
        glob="**/*.docx",
        loader_cls=Docx2txtLoader,
        silent_errors=False,
    )
    for d in docx_loader.load():
        if d.page_content and d.page_content.strip():
            src_path = d.metadata.get("source", "document.docx")
            d.metadata["source"] = Path(src_path).name
            d.metadata["crop_scope"] = infer_crop_scope_from_path(src_path, kb_dir)
            d.metadata["file_type"] = "docx"
            extra_docs.append(d)

    txt_loader = DirectoryLoader(
        kb_dir,
        glob="**/*.txt",
        loader_cls=TextLoader,
        loader_kwargs={"encoding": "utf-8"},
        silent_errors=False,
    )
    for d in txt_loader.load():
        if d.page_content and d.page_content.strip():
            src_path = d.metadata.get("source", "document.txt")
            d.metadata["source"] = Path(src_path).name
            d.metadata["crop_scope"] = infer_crop_scope_from_path(src_path, kb_dir)
            d.metadata["file_type"] = "txt"
            extra_docs.append(d)

    if not extra_docs:
        return []
    return text_splitter.split_documents(extra_docs)


def load_all_knowledge_documents(kb_dir: str) -> List[Document]:
    """Quét đệ quy toàn bộ thư mục `knowledge_base` và cắt thành LangChain Documents có `crop_scope`."""
    recursive_splitter = RecursiveCharacterTextSplitter(
        chunk_size=850,
        chunk_overlap=140,
        separators=["\n\n", "\n", ". ", " ", ""],
    )

    all_chunks: List[Document] = []
    all_chunks.extend(_load_and_split_markdown(kb_dir, recursive_splitter))
    all_chunks.extend(_load_and_split_pdfs(kb_dir, recursive_splitter))
    all_chunks.extend(_load_and_split_docx_and_txt(kb_dir, recursive_splitter))

    for idx, doc in enumerate(all_chunks):
        doc.metadata["chunk_id"] = idx
        if "crop_scope" not in doc.metadata:
            doc.metadata["crop_scope"] = "general"
    return all_chunks


def ingest_data() -> Dict[str, Any]:
    print("=" * 74)
    print(" QUÉT & INDEX PHÂN VÙNG TRI THỨC (CROP SCOPES + GENERAL) BẰNG LANGCHAIN")
    print("=" * 74)

    kb_dir = resolve_knowledge_dir()
    if not os.path.isdir(kb_dir):
        raise FileNotFoundError(f"Không tìm thấy thư mục Knowledge Base: {kb_dir}")

    docs = load_all_knowledge_documents(kb_dir)
    if not docs:
        print(f" [!] Thư mục {kb_dir} hiện chưa có tài liệu hợp lệ (.pdf, .md, .docx, .txt).")
        return {"directory": kb_dir, "scopes_indexed": {}, "files_indexed": {}, "total_chunks": 0}

    per_scope_counts = Counter(d.metadata.get("crop_scope", "general") for d in docs)
    per_file_counts = Counter(
        f"[{d.metadata.get('crop_scope', 'general')}] {d.metadata.get('source', 'unknown')}"
        for d in docs
    )

    print(f" Thư mục nguồn: {kb_dir}")
    print(f" Thống kê theo phân vùng (`crop_scope`): {dict(per_scope_counts)}")
    for fname, c_count in sorted(per_file_counts.items()):
        print(f"   • {fname:<52} -> {c_count} chunks")

    total = chroma_manager.reset_and_add_documents(docs)
    print(
        f" Đã nhúng vector ({settings.LLM_PROVIDER} | {settings.EMBEDDING_MODEL_NAME}) & lưu tổng cộng {total} chunks "
        f"vào collection '{chroma_manager.collection_name}'."
    )
    return {
        "directory": kb_dir,
        "collection": chroma_manager.collection_name,
        "scopes_indexed": dict(per_scope_counts),
        "files_indexed": dict(per_file_counts),
        "total_chunks": total,
    }


if __name__ == "__main__":
    ingest_data()
