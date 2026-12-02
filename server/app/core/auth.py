"""
Tầng Quản lý Người dùng & Xác thực JWT (FastAPI + SQLite Users + bcrypt + RBAC):
- Bảng `Users` lưu chung DB ASCII-safe với `UserDocuments` (0 phụ thuộc dịch vụ bên thứ 3, chạy được cả Offline lẫn Docker).
- Mã hóa mật khẩu bằng `bcrypt`, cấp phát & xác thực JWT Access Token (`HS256`).
- Cung cấp FastAPI Dependencies:
  * `get_current_user`          : Bắt buộc đăng nhập (401 nếu thiếu/hết hạn token, 403 nếu tài khoản bị khóa).
  * `get_optional_current_user` : Cho phép khách (guest -> None) hoặc user đã đăng nhập (trả về UserProfile).
  * `require_admin`             : Chỉ cho phép vai trò `admin` (403 nếu là `user`).
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional
import uuid

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt

from app.core.config import settings
from app.rag.chroma_store import chroma_manager
from app.schemas.auth import UserProfile

_bearer_scheme = HTTPBearer(auto_error=False)
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,40}$")


def hash_password(plain_password: str) -> str:
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except Exception:
        return False


def create_access_token(user_id: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    payload = {
        "sub": user_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Dict[str, Any]:
    try:
        return jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token xác thực không hợp lệ.",
        )


class UserAuthManager:
    """Quản lý bảng `Users` trong SQLite cục bộ, khởi tạo tài khoản Admin mặc định và thống kê Quota."""

    def __init__(self) -> None:
        self.db_path = Path(chroma_manager.persist_directory) / "user_documents.db"
        self._init_users_table()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_users_table(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS Users (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    full_name TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL DEFAULT 'user',
                    max_storage_mb INTEGER NOT NULL DEFAULT 50,
                    max_files INTEGER NOT NULL DEFAULT 10,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """
            )
            # Tự động tạo 1 tài khoản Admin mặc định nếu hệ thống chưa có Admin nào
            existing_admin = conn.execute(
                "SELECT id FROM Users WHERE role = 'admin' LIMIT 1"
            ).fetchone()
            if not existing_admin:
                admin_email = settings.DEFAULT_ADMIN_EMAIL.strip().lower()
                admin_password = settings.DEFAULT_ADMIN_PASSWORD
                conn.execute(
                    """
                    INSERT OR IGNORE INTO Users (
                        id, email, username, password_hash, full_name,
                        role, max_storage_mb, max_files, is_active, created_at
                    ) VALUES (?, ?, ?, ?, ?, 'admin', 500, 100, 1, ?)
                    """,
                    (
                        "u_admin_root",
                        admin_email,
                        "admin",
                        hash_password(admin_password),
                        "Quản trị viên AgroScan AI",
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
            conn.commit()

    def _get_usage_map(self, conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
        """Tính tổng số tệp, dung lượng (MB) và số chunks đang dùng của từng user từ bảng UserDocuments."""
        usage: Dict[str, Dict[str, Any]] = {}
        table_exists = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='UserDocuments'"
        ).fetchone()
        if not table_exists:
            return usage

        rows = conn.execute(
            """
            SELECT workspace_id AS owner_id,
                   COUNT(*) AS used_files,
                   COALESCE(SUM(file_size_bytes), 0) AS used_bytes,
                   COALESCE(SUM(chunk_count), 0) AS used_chunks
            FROM UserDocuments
            GROUP BY workspace_id
            """
        ).fetchall()
        for r in rows:
            usage[r["owner_id"]] = {
                "used_files": int(r["used_files"]),
                "used_storage_mb": round(int(r["used_bytes"]) / (1024 * 1024), 2),
                "used_chunks": int(r["used_chunks"]),
            }
        return usage

    def _row_to_profile(
        self, row: sqlite3.Row, usage_map: Optional[Dict[str, Dict[str, Any]]] = None
    ) -> UserProfile:
        stats = (usage_map or {}).get(row["id"], {})
        return UserProfile(
            id=row["id"],
            email=row["email"],
            username=row["username"],
            full_name=row["full_name"] or row["username"],
            role=row["role"],
            max_storage_mb=int(row["max_storage_mb"]),
            max_files=int(row["max_files"]),
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
            used_files=int(stats.get("used_files", 0)),
            used_storage_mb=float(stats.get("used_storage_mb", 0.0)),
            used_chunks=int(stats.get("used_chunks", 0)),
        )

    def register_user(
        self, email: str, username: str, password: str, full_name: str = ""
    ) -> UserProfile:
        norm_email = email.strip().lower()
        norm_username = username.strip().lower()
        if not _EMAIL_RE.match(norm_email):
            raise HTTPException(status_code=400, detail="Địa chỉ email không hợp lệ.")
        if not _USERNAME_RE.match(norm_username):
            raise HTTPException(
                status_code=400,
                detail="Tên đăng nhập chỉ gồm 3–40 ký tự chữ, số, dấu chấm, gạch ngang hoặc gạch dưới.",
            )

        user_id = f"u_{uuid.uuid4().hex[:12]}"
        created_at = datetime.now(timezone.utc).isoformat()
        pw_hash = hash_password(password)

        with self._connect() as conn:
            dup = conn.execute(
                "SELECT email, username FROM Users WHERE email = ? OR username = ?",
                (norm_email, norm_username),
            ).fetchone()
            if dup:
                if dup["email"] == norm_email:
                    raise HTTPException(status_code=409, detail="Email này đã được đăng ký.")
                raise HTTPException(status_code=409, detail="Tên đăng nhập này đã tồn tại.")

            conn.execute(
                """
                INSERT INTO Users (
                    id, email, username, password_hash, full_name,
                    role, max_storage_mb, max_files, is_active, created_at
                ) VALUES (?, ?, ?, ?, ?, 'user', ?, ?, 1, ?)
                """,
                (
                    user_id,
                    norm_email,
                    norm_username,
                    pw_hash,
                    full_name.strip() or norm_username,
                    settings.DEFAULT_USER_MAX_STORAGE_MB,
                    settings.DEFAULT_USER_MAX_FILES,
                    created_at,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM Users WHERE id = ?", (user_id,)).fetchone()
            return self._row_to_profile(row)

    def authenticate(self, identifier: str, password: str) -> UserProfile:
        norm_id = identifier.strip().lower()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM Users WHERE email = ? OR username = ?",
                (norm_id, norm_id),
            ).fetchone()
            if not row or not verify_password(password, row["password_hash"]):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Sai email/tên đăng nhập hoặc mật khẩu.",
                )
            if not bool(row["is_active"]):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Tài khoản của bạn đã bị quản trị viên khóa.",
                )
            usage_map = self._get_usage_map(conn)
            return self._row_to_profile(row, usage_map)

    def get_user_by_id(self, user_id: str) -> Optional[UserProfile]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM Users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                return None
            usage_map = self._get_usage_map(conn)
            return self._row_to_profile(row, usage_map)

    def list_users(self) -> List[UserProfile]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM Users ORDER BY CASE WHEN role='admin' THEN 0 ELSE 1 END, created_at DESC"
            ).fetchall()
            usage_map = self._get_usage_map(conn)
            return [self._row_to_profile(r, usage_map) for r in rows]

    def update_user_admin(
        self,
        user_id: str,
        *,
        is_active: Optional[bool] = None,
        role: Optional[str] = None,
        max_storage_mb: Optional[int] = None,
        max_files: Optional[int] = None,
    ) -> Optional[UserProfile]:
        updates: List[str] = []
        params: List[Any] = []
        if is_active is not None:
            updates.append("is_active = ?")
            params.append(1 if is_active else 0)
        if role is not None:
            updates.append("role = ?")
            params.append(role)
        if max_storage_mb is not None:
            updates.append("max_storage_mb = ?")
            params.append(int(max_storage_mb))
        if max_files is not None:
            updates.append("max_files = ?")
            params.append(int(max_files))

        with self._connect() as conn:
            if updates:
                params.append(user_id)
                cur = conn.execute(
                    f"UPDATE Users SET {', '.join(updates)} WHERE id = ?",
                    params,
                )
                conn.commit()
                if cur.rowcount == 0:
                    return None
            row = conn.execute("SELECT * FROM Users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                return None
            usage_map = self._get_usage_map(conn)
            return self._row_to_profile(row, usage_map)


user_auth_manager = UserAuthManager()


def get_optional_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> Optional[UserProfile]:
    """Trả về `UserProfile` nếu có JWT hợp lệ; trả về `None` nếu là khách chưa đăng nhập."""
    if credentials is None or not credentials.credentials:
        return None
    payload = decode_access_token(credentials.credentials)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Token thiếu định danh người dùng.")
    user = user_auth_manager.get_user_by_id(str(user_id))
    if not user:
        raise HTTPException(status_code=401, detail="Tài khoản không còn tồn tại.")
    if not user.is_active:
        raise HTTPException(
            status_code=403,
            detail="Tài khoản của bạn đã bị quản trị viên khóa.",
        )
    return user


def get_current_user(
    user: Optional[UserProfile] = Depends(get_optional_current_user),
) -> UserProfile:
    """Bắt buộc đăng nhập JWT hợp lệ (401 nếu chưa đăng nhập, 403 nếu bị khóa)."""
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để sử dụng tính năng này.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_admin(
    current_user: UserProfile = Depends(get_current_user),
) -> UserProfile:
    """Chỉ cho phép vai trò `admin` truy cập các API quản trị hệ thống."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ tài khoản Quản trị viên (admin) mới có quyền thực hiện thao tác này.",
        )
    return current_user
