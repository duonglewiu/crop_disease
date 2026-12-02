"""
Quản lý Lịch sử Chẩn đoán & Phác đồ Điều trị theo từng tài khoản người dùng (SQLite + Anti-IDOR):
- Lưu trong `user_documents.db` tại thư mục ASCII-safe của ChromaDB (tự động bền vững qua Docker volume `/app/chroma_db`).
- Mọi thao tác đọc/xóa đều lọc cứng `WHERE id = ? AND owner_id = ?` theo JWT `current_user.id`.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional
import uuid

from app.rag.chroma_store import chroma_manager
from app.schemas.history import DiagnosisHistoryCreateRequest, DiagnosisHistoryItem


class DiagnosisHistoryManager:
    def __init__(self) -> None:
        self.db_path = Path(chroma_manager.persist_directory) / "user_documents.db"
        self._init_table()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_table(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS DiagnosisHistory (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    crop_name TEXT NOT NULL,
                    disease_name TEXT NOT NULL,
                    disease_vi TEXT NOT NULL,
                    raw_label TEXT NOT NULL DEFAULT '',
                    confidence REAL NOT NULL DEFAULT 0.0,
                    severity_percentage REAL NOT NULL DEFAULT 0.0,
                    severity_level TEXT NOT NULL DEFAULT '',
                    active_treatment_source TEXT NOT NULL DEFAULT '',
                    user_notes TEXT NOT NULL DEFAULT '',
                    mask_overlay_base64 TEXT,
                    offline_treatment_json TEXT,
                    online_rag_treatment_json TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_diag_history_owner ON DiagnosisHistory (owner_id, created_at DESC)"
            )
            conn.commit()

    @staticmethod
    def _parse_json(raw: Optional[str]) -> Optional[Dict[str, Any]]:
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def _row_to_item(self, row: sqlite3.Row) -> DiagnosisHistoryItem:
        return DiagnosisHistoryItem(
            id=row["id"],
            owner_id=row["owner_id"],
            crop_name=row["crop_name"],
            disease_name=row["disease_name"],
            disease_vi=row["disease_vi"],
            raw_label=row["raw_label"] or "",
            confidence=float(row["confidence"]),
            severity_percentage=float(row["severity_percentage"]),
            severity_level=row["severity_level"] or "",
            active_treatment_source=row["active_treatment_source"] or "",
            user_notes=row["user_notes"] or "",
            mask_overlay_base64=row["mask_overlay_base64"],
            offline_treatment=self._parse_json(row["offline_treatment_json"]),
            online_rag_treatment=self._parse_json(row["online_rag_treatment_json"]),
            created_at=row["created_at"],
        )

    def save_record(
        self, owner_id: str, payload: DiagnosisHistoryCreateRequest
    ) -> DiagnosisHistoryItem:
        rec_id = f"his_{uuid.uuid4().hex[:12]}"
        created_at = datetime.now(timezone.utc).isoformat()
        offline_json = (
            json.dumps(payload.offline_treatment, ensure_ascii=False)
            if payload.offline_treatment is not None
            else None
        )
        online_json = (
            json.dumps(payload.online_rag_treatment, ensure_ascii=False)
            if payload.online_rag_treatment is not None
            else None
        )

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO DiagnosisHistory (
                    id, owner_id, crop_name, disease_name, disease_vi, raw_label,
                    confidence, severity_percentage, severity_level,
                    active_treatment_source, user_notes, mask_overlay_base64,
                    offline_treatment_json, online_rag_treatment_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec_id,
                    owner_id,
                    payload.crop_name,
                    payload.disease_name,
                    payload.disease_vi,
                    payload.raw_label,
                    payload.confidence,
                    payload.severity_percentage,
                    payload.severity_level,
                    payload.active_treatment_source,
                    payload.user_notes,
                    payload.mask_overlay_base64,
                    offline_json,
                    online_json,
                    created_at,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM DiagnosisHistory WHERE id = ?", (rec_id,)
            ).fetchone()
            return self._row_to_item(row)

    def list_records(self, owner_id: str, limit: int = 50) -> List[DiagnosisHistoryItem]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM DiagnosisHistory WHERE owner_id = ? ORDER BY created_at DESC LIMIT ?",
                (owner_id, max(1, min(limit, 200))),
            ).fetchall()
            return [self._row_to_item(r) for r in rows]

    def get_record(self, record_id: str, owner_id: str) -> Optional[DiagnosisHistoryItem]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM DiagnosisHistory WHERE id = ? AND owner_id = ?",
                (record_id, owner_id),
            ).fetchone()
            return self._row_to_item(row) if row else None

    def delete_record(self, record_id: str, owner_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM DiagnosisHistory WHERE id = ? AND owner_id = ?",
                (record_id, owner_id),
            )
            conn.commit()
            return cur.rowcount > 0


diagnosis_history_manager = DiagnosisHistoryManager()
