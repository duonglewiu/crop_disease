"""
API Quản trị Hệ thống (chỉ dành cho vai trò `admin`):
- GET   /api/v1/admin/users                  : Xem danh sách người dùng & mức sử dụng Quota
- PATCH /api/v1/admin/users/{user_id}        : Khóa/mở tài khoản, đổi vai trò hoặc điều chỉnh hạn mức Quota
- POST  /api/v1/admin/knowledge/reindex-core : Nạp lại Kho Tri thức Lõi (Core Collection)
"""

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.core.auth import require_admin, user_auth_manager
from app.rag.chroma_store import chroma_manager
from app.rag.user_knowledge import UploadValidationError, user_knowledge_manager
from app.schemas.auth import (
    AdminUserListResponse,
    AdminUserUpdateRequest,
    UserProfile,
)

router = APIRouter(tags=["Admin Management"])


@router.get("/users", response_model=AdminUserListResponse)
async def admin_list_users(_admin: UserProfile = Depends(require_admin)):
    """Liệt kê toàn bộ tài khoản người dùng cùng dung lượng/số tệp đã sử dụng."""
    users = await run_in_threadpool(user_auth_manager.list_users)
    core_chunks = await run_in_threadpool(chroma_manager.get_count)
    active_count = sum(1 for u in users if u.is_active)
    return AdminUserListResponse(
        total_users=len(users),
        active_users=active_count,
        core_chunks=core_chunks,
        users=users,
    )


@router.patch("/users/{user_id}", response_model=UserProfile)
async def admin_update_user(
    user_id: str,
    payload: AdminUserUpdateRequest,
    admin: UserProfile = Depends(require_admin),
):
    """Khóa/mở tài khoản, điều chỉnh quota (max_storage_mb, max_files) hoặc phân vai trò."""
    if user_id == admin.id:
        if payload.is_active is False:
            raise HTTPException(
                status_code=400,
                detail="Không thể tự khóa tài khoản Quản trị viên đang đăng nhập.",
            )
        if payload.role is not None and payload.role != "admin":
            raise HTTPException(
                status_code=400,
                detail="Không thể tự hạ quyền tài khoản Quản trị viên đang đăng nhập.",
            )

    updated = await run_in_threadpool(
        lambda: user_auth_manager.update_user_admin(
            user_id,
            is_active=payload.is_active,
            role=payload.role,
            max_storage_mb=payload.max_storage_mb,
            max_files=payload.max_files,
        )
    )
    if updated is None:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy người dùng với mã '{user_id}'.",
        )
    return updated


@router.post("/knowledge/upload-core")
async def admin_upload_to_core(
    file: UploadFile = File(...),
    crop_scope: str = Form("general"),
    region: str = Form("VN"),
    admin: UserProfile = Depends(require_admin),
):
    """Chỉ Admin: Tải tài liệu chuẩn (.pdf, .docx, .md, .txt) và nhúng trực tiếp vào Kho Tri thức Lõi."""
    filename = file.filename or ""
    raw_bytes = await file.read()
    try:
        result = await run_in_threadpool(
            user_knowledge_manager.ingest_to_core,
            filename,
            raw_bytes,
            crop_scope,
            region,
            f"Kho Lõi (Admin: {admin.username})",
        )
    except UploadValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Không thể nạp tài liệu vào Kho Lõi: {exc}",
        )

    return {
        "status": "success",
        "message": (
            f"Đã bổ sung '{result['original_filename']}' ({result['added_chunks']} đoạn) "
            f"vào Kho Tri thức Lõi (tổng: {result['total_core_chunks']} đoạn)."
        ),
        **result,
    }


@router.post("/knowledge/reindex-core")
async def admin_reindex_core(_admin: UserProfile = Depends(require_admin)):
    """Chỉ Admin mới được quyền cập nhật / nạp lại Kho Tri thức Lõi."""
    from ingest_knowledge import ingest_data

    await run_in_threadpool(ingest_data)
    count = await run_in_threadpool(chroma_manager.get_count)
    return {
        "status": "success",
        "message": f"Đã cập nhật Kho Tri thức Lõi thành công ({count} đoạn tri thức).",
        "core_chunks": count,
    }
