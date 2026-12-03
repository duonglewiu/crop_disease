"""
Quản lý Kho Tài liệu Người dùng tải lên (User-Uploaded Knowledge Base) tách biệt hoàn toàn với Kho Lõi:
1. Tầng File: Lưu riêng tại `data/user_uploads/<doc_id>_<safe_name>` (chống Path Traversal).
2. Tầng Metadata (SQLite): Bảng `UserDocuments` lưu SHA-256 (chống trùng lặp), phân vùng `crop_scope`, trạng thái bật/tắt.
3. Tầng Vector DB (ChromaDB): Collection độc lập `crop_disease_user_uploads_v1` — thêm/xóa từng file theo `doc_id`
   trong vài mili-giây mà không bao giờ đụng chạm hay phải nhúng lại 3.672 chunks lõi.
"""

from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional
import uuid

from langchain_chroma import Chroma
from langchain_community.document_loaders import Docx2txtLoader, PyPDFLoader, TextLoader
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)

from app.core.config import settings
from app.rag.chroma_store import chroma_manager
from app.rag.scopes import normalize_crop_scope

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".md", ".txt"}
MIN_EXTRACTED_CHARS = 100
MIN_CHUNK_CHARS = 40


class UploadValidationError(ValueError):
    """Lỗi kiểm duyệt file đầu vào kèm mã HTTP tương ứng (400 / 409 / 413 / 422)."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _sanitize_filename(raw_name: str) -> str:
    base = Path(raw_name or "document").name
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(base).stem).strip("._-") or "document"
    ext = Path(base).suffix.lower()
    return f"{stem[:64]}{ext}"


def normalize_workspace_id(raw: Optional[str]) -> str:
    """Chuẩn hóa mã Không gian làm việc / Nông hộ (chống Path Traversal, mặc định 'default')."""
    text = (raw or "").strip().lower()
    cleaned = re.sub(r"[^a-z0-9_-]+", "-", text).strip("-_")
    return cleaned[:40] or "default"


def _resolve_uploads_dir() -> Path:
    configured = Path(settings.USER_UPLOADS_DIR)
    if configured.is_absolute():
        configured.mkdir(parents=True, exist_ok=True)
        return configured
    # Neo về thư mục gốc repo (tránh lệ thuộc CWD khi chạy từ server/)
    repo_root = Path(__file__).resolve().parents[3]
    target = (repo_root / configured).resolve()
    target.mkdir(parents=True, exist_ok=True)
    return target


class UserKnowledgeManager:
    """Quản lý vòng đời CRUD cho kho tài liệu người dùng tách biệt khỏi kho tri thức lõi."""

    def __init__(self) -> None:
        self.collection_name = settings.USER_CHROMA_COLLECTION_NAME
        self.uploads_dir = _resolve_uploads_dir()
        self.registry_db_path = Path(chroma_manager.persist_directory) / "user_documents.db"
        self._vectorstore: Optional[Chroma] = None
        self._init_registry_db()

    def _connect_db(self) -> sqlite3.Connection:
        self.registry_db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.registry_db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_registry_db(self) -> None:
        with self._connect_db() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS UserDocuments (
                    doc_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT 'default',
                    original_filename TEXT NOT NULL,
                    stored_filename TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    file_size_bytes INTEGER NOT NULL,
                    crop_scope TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    is_enabled INTEGER NOT NULL DEFAULT 1,
                    sha256_hash TEXT NOT NULL,
                    uploaded_at TEXT NOT NULL,
                    UNIQUE(workspace_id, sha256_hash)
                )
                """
            )
            # Tự động nâng cấp bảng cũ chưa có cột workspace_id hoặc còn UNIQUE(sha256_hash) toàn cục
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(UserDocuments)").fetchall()
            }
            if "workspace_id" not in cols:
                conn.execute(
                    """
                    CREATE TABLE UserDocuments_v2 (
                        doc_id TEXT PRIMARY KEY,
                        workspace_id TEXT NOT NULL DEFAULT 'default',
                        original_filename TEXT NOT NULL,
                        stored_filename TEXT NOT NULL,
                        file_type TEXT NOT NULL,
                        file_size_bytes INTEGER NOT NULL,
                        crop_scope TEXT NOT NULL,
                        chunk_count INTEGER NOT NULL DEFAULT 0,
                        is_enabled INTEGER NOT NULL DEFAULT 1,
                        sha256_hash TEXT NOT NULL,
                        uploaded_at TEXT NOT NULL,
                        UNIQUE(workspace_id, sha256_hash)
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO UserDocuments_v2 (
                        doc_id, workspace_id, original_filename, stored_filename,
                        file_type, file_size_bytes, crop_scope, chunk_count,
                        is_enabled, sha256_hash, uploaded_at
                    )
                    SELECT
                        doc_id, 'default', original_filename, stored_filename,
                        file_type, file_size_bytes, crop_scope, chunk_count,
                        is_enabled, sha256_hash, uploaded_at
                    FROM UserDocuments
                    """
                )
                conn.execute("DROP TABLE UserDocuments")
                conn.execute("ALTER TABLE UserDocuments_v2 RENAME TO UserDocuments")
            conn.commit()

    @property
    def vectorstore(self) -> Chroma:
        if self._vectorstore is None:
            self._vectorstore = Chroma(
                collection_name=self.collection_name,
                embedding_function=chroma_manager.embedding_fn,
                persist_directory=chroma_manager.persist_directory,
                collection_metadata={
                    "description": "Kho tri thức bổ sung do người dùng tải lên (tách biệt với kho lõi)"
                },
            )
        return self._vectorstore

    @staticmethod
    def _validate_file_bytes(filename: str, content: bytes) -> str:
        ext = Path(filename or "").suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise UploadValidationError(
                f"Định dạng '{ext or 'không rõ'}' chưa được hỗ trợ. Chỉ chấp nhận: .pdf, .docx, .md, .txt.",
                status_code=400,
            )

        if not content:
            raise UploadValidationError("Tệp tải lên rỗng (0 byte).", status_code=400)

        max_bytes = settings.USER_MAX_UPLOAD_MB * 1024 * 1024
        if len(content) > max_bytes:
            raise UploadValidationError(
                f"Dung lượng tệp vượt quá giới hạn cho phép ({settings.USER_MAX_UPLOAD_MB} MB).",
                status_code=413,
            )

        # Kiểm tra Magic Bytes chống giả mạo đuôi tệp
        if ext == ".pdf" and not content.startswith(b"%PDF-"):
            raise UploadValidationError(
                "Tệp không có chữ ký định dạng PDF hợp lệ (%PDF-).",
                status_code=400,
            )
        if ext == ".docx" and not content.startswith(b"PK\x03\x04"):
            raise UploadValidationError(
                "Tệp không có chữ ký định dạng DOCX hợp lệ (ZIP/OOXML).",
                status_code=400,
            )
        if ext in (".md", ".txt"):
            if b"\x00" in content[:4096]:
                raise UploadValidationError(
                    "Tệp văn bản chứa dữ liệu nhị phân không hợp lệ.",
                    status_code=400,
                )
            try:
                content.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise UploadValidationError(
                    "Tệp .md / .txt phải được mã hóa chuẩn UTF-8.",
                    status_code=400,
                )
        return ext

    @staticmethod
    def _extract_and_split_chunks(
        file_path: Path,
        ext: str,
        doc_id: str,
        original_filename: str,
        crop_scope: str,
        uploaded_at: str,
        workspace_id: str = "default",
    ) -> List[Document]:
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=850,
            chunk_overlap=140,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

        raw_docs: List[Document] = []
        if ext == ".pdf":
            pages = PyPDFLoader(str(file_path)).load()
            if len(pages) > settings.USER_MAX_PDF_PAGES:
                raise UploadValidationError(
                    f"Tệp PDF có {len(pages)} trang, vượt giới hạn tối đa {settings.USER_MAX_PDF_PAGES} trang/file.",
                    status_code=422,
                )
            total_text_len = sum(len((p.page_content or "").strip()) for p in pages)
            if total_text_len < MIN_EXTRACTED_CHARS:
                raise UploadValidationError(
                    "Không trích xuất được chữ từ tệp PDF (có thể là bản ảnh scan). "
                    "Vui lòng tải PDF có lớp văn bản hoặc chuyển sang Markdown bằng Docling trước.",
                    status_code=422,
                )
            for p in pages:
                if (p.page_content or "").strip():
                    p.metadata["page_number"] = int(p.metadata.get("page", 0)) + 1
                    raw_docs.append(p)
            chunks = splitter.split_documents(raw_docs)
        elif ext == ".docx":
            loaded = Docx2txtLoader(str(file_path)).load()
            chunks = splitter.split_documents(loaded)
        elif ext == ".md":
            text = file_path.read_text(encoding="utf-8-sig")
            header_splitter = MarkdownHeaderTextSplitter(
                headers_to_split_on=[
                    ("#", "document_title"),
                    ("##", "crop_group"),
                    ("###", "disease_topic"),
                ],
                strip_headers=False,
            )
            header_docs = header_splitter.split_text(text)
            chunks = splitter.split_documents(header_docs)
        else:
            loaded = TextLoader(str(file_path), encoding="utf-8-sig").load()
            chunks = splitter.split_documents(loaded)

        valid_chunks: List[Document] = []
        for idx, chunk in enumerate(chunks):
            cleaned = (chunk.page_content or "").strip()
            if len(cleaned) < MIN_CHUNK_CHARS:
                continue
            chunk.page_content = cleaned
            chunk.metadata["doc_id"] = doc_id
            chunk.metadata["workspace_id"] = workspace_id
            chunk.metadata["source_tier"] = "user_uploaded"
            chunk.metadata["crop_scope"] = crop_scope
            chunk.metadata["region"] = "User"
            chunk.metadata["source"] = original_filename
            chunk.metadata["source_provider"] = "Tài liệu người dùng tải lên"
            chunk.metadata["file_type"] = ext.lstrip(".")
            chunk.metadata["uploaded_at"] = uploaded_at
            chunk.metadata["chunk_id"] = idx
            valid_chunks.append(chunk)

        if not valid_chunks:
            raise UploadValidationError(
                "Tài liệu không chứa đủ nội dung văn bản có nghĩa để nhúng vào hệ thống.",
                status_code=422,
            )
        return valid_chunks

    def upload_document(
        self,
        filename: str,
        content: bytes,
        crop_scope: str = "general",
        workspace_id: str = "default",
        max_files: Optional[int] = None,
        max_storage_mb: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Kiểm duyệt 6 quy chuẩn + Quota theo chủ sở hữu (owner_id), nhúng vào collection riêng và lưu SQLite."""
        norm_ws = normalize_workspace_id(workspace_id)
        ext = self._validate_file_bytes(filename, content)
        sha256_hash = hashlib.sha256(content).hexdigest()

        with self._connect_db() as conn:
            # Kiểm tra hạn mức Quota (số tệp & tổng dung lượng MB) trước khi gọi Embedding API
            usage = conn.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(file_size_bytes), 0) AS total_bytes FROM UserDocuments WHERE workspace_id = ?",
                (norm_ws,),
            ).fetchone()
            used_files = int(usage["cnt"]) if usage else 0
            used_bytes = int(usage["total_bytes"]) if usage else 0

            if max_files is not None and used_files >= max_files:
                raise UploadValidationError(
                    f"Bạn đã đạt hạn mức tối đa {max_files} tệp tài liệu. Hãy xóa bớt tệp cũ hoặc liên hệ Quản trị viên để nâng hạn mức.",
                    status_code=413,
                )
            if max_storage_mb is not None and (used_bytes + len(content)) > max_storage_mb * 1024 * 1024:
                used_mb = used_bytes / (1024 * 1024)
                raise UploadValidationError(
                    f"Vượt hạn mức dung lượng lưu trữ ({used_mb:.1f} MB / {max_storage_mb} MB). Hãy xóa bớt tài liệu cũ hoặc nâng hạn mức.",
                    status_code=413,
                )

            dup = conn.execute(
                "SELECT original_filename FROM UserDocuments WHERE workspace_id = ? AND sha256_hash = ?",
                (norm_ws, sha256_hash),
            ).fetchone()
            if dup:
                raise UploadValidationError(
                    f"Tài liệu này đã tồn tại trong kho của bạn (trùng nội dung với '{dup['original_filename']}').",
                    status_code=409,
                )

        norm_scope = normalize_crop_scope(crop_scope) or "general"
        doc_id = f"usr_{uuid.uuid4().hex[:12]}"
        safe_name = _sanitize_filename(filename)
        stored_filename = f"{doc_id}_{safe_name}"
        ws_dir = self.uploads_dir / norm_ws
        ws_dir.mkdir(parents=True, exist_ok=True)
        file_path = ws_dir / stored_filename
        uploaded_at = datetime.now(timezone.utc).isoformat()

        file_path.write_bytes(content)
        try:
            chunks = self._extract_and_split_chunks(
                file_path=file_path,
                ext=ext,
                doc_id=doc_id,
                original_filename=Path(filename).name,
                crop_scope=norm_scope,
                uploaded_at=uploaded_at,
                workspace_id=norm_ws,
            )

            # Nhúng theo lô vào collection riêng crop_disease_user_uploads_v1
            batch_size = 100
            for start in range(0, len(chunks), batch_size):
                batch_docs = chunks[start : start + batch_size]
                batch_ids = [f"{doc_id}_c{i}" for i in range(start, start + len(batch_docs))]
                self.vectorstore.add_documents(documents=batch_docs, ids=batch_ids)
        except Exception:
            if file_path.exists():
                file_path.unlink(missing_ok=True)
            raise

        with self._connect_db() as conn:
            conn.execute(
                """
                INSERT INTO UserDocuments (
                    doc_id, workspace_id, original_filename, stored_filename, file_type,
                    file_size_bytes, crop_scope, chunk_count, is_enabled,
                    sha256_hash, uploaded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    doc_id,
                    norm_ws,
                    Path(filename).name,
                    stored_filename,
                    ext.lstrip("."),
                    len(content),
                    norm_scope,
                    len(chunks),
                    sha256_hash,
                    uploaded_at,
                ),
            )
            conn.commit()

        return {
            "doc_id": doc_id,
            "workspace_id": norm_ws,
            "original_filename": Path(filename).name,
            "file_type": ext.lstrip("."),
            "file_size_bytes": len(content),
            "crop_scope": norm_scope,
            "chunk_count": len(chunks),
            "is_enabled": True,
            "sha256_hash": sha256_hash,
            "uploaded_at": uploaded_at,
        }

    def list_documents(self, workspace_id: str = "default") -> List[Dict[str, Any]]:
        norm_ws = normalize_workspace_id(workspace_id)
        with self._connect_db() as conn:
            rows = conn.execute(
                "SELECT * FROM UserDocuments WHERE workspace_id = ? ORDER BY uploaded_at DESC",
                (norm_ws,),
            ).fetchall()
        return [
            {
                "doc_id": r["doc_id"],
                "workspace_id": r["workspace_id"],
                "original_filename": r["original_filename"],
                "file_type": r["file_type"],
                "file_size_bytes": int(r["file_size_bytes"]),
                "crop_scope": r["crop_scope"],
                "chunk_count": int(r["chunk_count"]),
                "is_enabled": bool(r["is_enabled"]),
                "sha256_hash": r["sha256_hash"],
                "uploaded_at": r["uploaded_at"],
            }
            for r in rows
        ]

    def list_workspaces(self) -> List[Dict[str, Any]]:
        with self._connect_db() as conn:
            rows = conn.execute(
                """
                SELECT workspace_id, COUNT(*) AS document_count, COALESCE(SUM(chunk_count), 0) AS total_chunks
                FROM UserDocuments
                GROUP BY workspace_id
                ORDER BY workspace_id ASC
                """
            ).fetchall()
        return [
            {
                "workspace_id": r["workspace_id"],
                "document_count": int(r["document_count"]),
                "total_chunks": int(r["total_chunks"]),
            }
            for r in rows
        ]

    def set_document_enabled(
        self, doc_id: str, is_enabled: bool, workspace_id: str = "default"
    ) -> Optional[Dict[str, Any]]:
        norm_ws = normalize_workspace_id(workspace_id)
        with self._connect_db() as conn:
            cur = conn.execute(
                "UPDATE UserDocuments SET is_enabled = ? WHERE doc_id = ? AND workspace_id = ?",
                (1 if is_enabled else 0, doc_id, norm_ws),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM UserDocuments WHERE doc_id = ? AND workspace_id = ?",
                (doc_id, norm_ws),
            ).fetchone()
        return {
            "doc_id": row["doc_id"],
            "workspace_id": row["workspace_id"],
            "original_filename": row["original_filename"],
            "file_type": row["file_type"],
            "file_size_bytes": int(row["file_size_bytes"]),
            "crop_scope": row["crop_scope"],
            "chunk_count": int(row["chunk_count"]),
            "is_enabled": bool(row["is_enabled"]),
            "sha256_hash": row["sha256_hash"],
            "uploaded_at": row["uploaded_at"],
        }

    def delete_document(
        self, doc_id: str, workspace_id: str = "default"
    ) -> Optional[Dict[str, Any]]:
        """Xóa đồng bộ cả 3 tầng theo đúng workspace_id: ChromaDB + SQLite + File trên đĩa."""
        norm_ws = normalize_workspace_id(workspace_id)
        with self._connect_db() as conn:
            row = conn.execute(
                "SELECT * FROM UserDocuments WHERE doc_id = ? AND workspace_id = ?",
                (doc_id, norm_ws),
            ).fetchone()
            if not row:
                return None

            # 1. Xóa vector đúng theo doc_id trong collection riêng (không đụng collection lõi)
            try:
                self.vectorstore._collection.delete(where={"doc_id": doc_id})
            except Exception as exc:
                print(f"[UserKnowledge Warning] Không xóa được vector {doc_id}: {exc}", flush=True)

            # 2. Xóa bản ghi SQLite
            conn.execute(
                "DELETE FROM UserDocuments WHERE doc_id = ? AND workspace_id = ?",
                (doc_id, norm_ws),
            )
            conn.commit()

        # 3. Xóa file vật lý trên ổ đĩa (hỗ trợ cả thư mục theo workspace lẫn thư mục gốc cũ)
        for candidate_path in (
            self.uploads_dir / norm_ws / row["stored_filename"],
            self.uploads_dir / row["stored_filename"],
        ):
            if candidate_path.exists():
                candidate_path.unlink(missing_ok=True)

        return {
            "doc_id": doc_id,
            "original_filename": row["original_filename"],
            "deleted_chunks": int(row["chunk_count"]),
        }

    def get_enabled_doc_ids(
        self,
        allowed_scopes: Optional[List[str]] = None,
        workspace_id: str = "default",
    ) -> List[str]:
        norm_ws = normalize_workspace_id(workspace_id)
        with self._connect_db() as conn:
            if allowed_scopes:
                placeholders = ",".join("?" for _ in allowed_scopes)
                rows = conn.execute(
                    f"SELECT doc_id FROM UserDocuments WHERE workspace_id = ? AND is_enabled = 1 AND crop_scope IN ({placeholders})",
                    [norm_ws, *allowed_scopes],
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT doc_id FROM UserDocuments WHERE workspace_id = ? AND is_enabled = 1",
                    (norm_ws,),
                ).fetchall()
        return [r["doc_id"] for r in rows]

    def get_total_chunks(self, workspace_id: Optional[str] = None) -> int:
        with self._connect_db() as conn:
            if workspace_id is not None:
                norm_ws = normalize_workspace_id(workspace_id)
                row = conn.execute(
                    "SELECT COALESCE(SUM(chunk_count), 0) AS total FROM UserDocuments WHERE workspace_id = ?",
                    (norm_ws,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT COALESCE(SUM(chunk_count), 0) AS total FROM UserDocuments"
                ).fetchone()
        return int(row["total"]) if row else 0

    def as_scoped_retriever(
        self,
        top_k: int = 3,
        allowed_scopes: Optional[List[str]] = None,
        workspace_id: Optional[str] = None,
    ) -> Optional[BaseRetriever]:
        """Trả về Vector Retriever cho kho riêng của chủ sở hữu (trả về None ngay nếu là khách chưa đăng nhập hoặc chưa có tài liệu bật)."""
        if not workspace_id:
            return None
        norm_ws = normalize_workspace_id(workspace_id)
        enabled_ids = self.get_enabled_doc_ids(
            allowed_scopes=allowed_scopes, workspace_id=norm_ws
        )
        if not enabled_ids:
            return None

        conditions: List[Dict[str, Any]] = [
            {"workspace_id": norm_ws},
            {"doc_id": {"$in": enabled_ids}},
        ]
        if allowed_scopes:
            conditions.append({"crop_scope": {"$in": allowed_scopes}})

        return self.vectorstore.as_retriever(
            search_kwargs={"k": max(top_k, 3), "filter": {"$and": conditions}}
        )

    def ingest_to_core(
        self,
        filename: str,
        content: bytes,
        crop_scope: str = "general",
        region: str = "VN",
        source_provider: str = "Quản trị viên AgroScan AI",
    ) -> Dict[str, Any]:
        """
        Chỉ dành cho Admin: Kiểm định file (.pdf/.docx/.md/.txt), tách đoạn và nhúng trực tiếp
        vào Kho Tri thức Lõi (`crop_disease_openrouter_v3`) cho toàn bộ người dùng cùng tra cứu.
        """
        ext = self._validate_file_bytes(filename, content)
        norm_scope = normalize_crop_scope(crop_scope) or "general"
        norm_region = (region or "VN").strip()[:20] or "VN"
        core_doc_id = f"core_{uuid.uuid4().hex[:12]}"
        safe_name = _sanitize_filename(filename)
        stored_filename = f"{core_doc_id}_{safe_name}"
        uploaded_at = datetime.now(timezone.utc).isoformat()

        repo_root = Path(__file__).resolve().parents[3]
        core_upload_dir = (repo_root / "data" / "knowledge_base" / "admin_uploads").resolve()
        core_upload_dir.mkdir(parents=True, exist_ok=True)
        file_path = core_upload_dir / stored_filename

        file_path.write_bytes(content)
        try:
            chunks = self._extract_and_split_chunks(
                file_path=file_path,
                ext=ext,
                doc_id=core_doc_id,
                original_filename=Path(filename).name,
                crop_scope=norm_scope,
                uploaded_at=uploaded_at,
                workspace_id="core",
            )
            # Đổi metadata sang chuẩn Kho Lõi (hiển thị badge VN/US chuẩn, không gắn nhãn user_uploaded)
            for chunk in chunks:
                chunk.metadata["source_tier"] = "core_verified"
                chunk.metadata["region"] = norm_region
                chunk.metadata["source_provider"] = source_provider
                chunk.metadata.pop("workspace_id", None)

            added = chroma_manager.add_core_documents(chunks, id_prefix=core_doc_id)
        except Exception:
            if file_path.exists():
                file_path.unlink(missing_ok=True)
            raise

        return {
            "doc_id": core_doc_id,
            "original_filename": Path(filename).name,
            "crop_scope": norm_scope,
            "region": norm_region,
            "added_chunks": added,
            "total_core_chunks": chroma_manager.get_count(),
        }


user_knowledge_manager = UserKnowledgeManager()
