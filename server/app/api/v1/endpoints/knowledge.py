"""
REST API CRUD quản lý Kho Tài liệu Người dùng tải lên (tách biệt hoàn toàn với Kho Tri thức Lõi & bảo vệ theo JWT owner_id):
- POST   /api/v1/knowledge/upload              : Tải lên .pdf/.docx/.md/.txt, kiểm định + Quota theo user -> nhúng vào Collection riêng
- GET    /api/v1/knowledge/documents           : Liệt kê tài liệu của chính người dùng đang đăng nhập
- PATCH  /api/v1/knowledge/documents/{doc_id}  : Bật / tắt tài liệu (chống IDOR: WHERE doc_id = ? AND owner_id = current_user.id)
- DELETE /api/v1/knowledge/documents/{doc_id}  : Xóa sạch 3 tầng (chống IDOR: trả 404 nếu đoán doc_id của người khác)
"""

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.core.auth import get_current_user
from app.rag.chroma_store import chroma_manager
from app.rag.user_knowledge import UploadValidationError, user_knowledge_manager
from app.schemas.auth import UserProfile
from app.schemas.knowledge import (
    UserDocumentDeleteResponse,
    UserDocumentItem,
    UserDocumentListResponse,
    UserDocumentToggleRequest,
    UserDocumentUploadResponse,
)

router = APIRouter(tags=["User Knowledge Base"])


@router.post("/upload", response_model=UserDocumentUploadResponse)
async def upload_user_document(
    file: UploadFile = File(...),
    crop_scope: str = Form("general"),
    current_user: UserProfile = Depends(get_current_user),
):
    """Tải lên và nhúng tài liệu cá nhân (.pdf, .docx, .md, .txt) vào kho riêng của `current_user.id` kèm kiểm tra Quota."""
    filename = file.filename or ""
    raw_bytes = await file.read()

    try:
        doc_dict = await run_in_threadpool(
            user_knowledge_manager.upload_document,
            filename,
            raw_bytes,
            crop_scope,
            current_user.id,
            current_user.max_files,
            current_user.max_storage_mb,
        )
    except UploadValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Không thể xử lý hoặc nhúng tài liệu vào Vector DB: {exc}",
        )

    doc_item = UserDocumentItem(**doc_dict)
    return UserDocumentUploadResponse(
        status="success",
        message=f"Đã nạp thành công '{doc_item.original_filename}' ({doc_item.chunk_count} đoạn tri thức).",
        document=doc_item,
    )


@router.get("/documents", response_model=UserDocumentListResponse)
async def list_user_documents(
    current_user: UserProfile = Depends(get_current_user),
):
    """Trả về danh sách tài liệu của chính người dùng đang đăng nhập kèm số lượng chunks của Kho Lõi."""
    raw_docs = await run_in_threadpool(
        user_knowledge_manager.list_documents, current_user.id
    )
    docs = [UserDocumentItem(**d) for d in raw_docs]
    core_chunks = await run_in_threadpool(chroma_manager.get_count)
    total_user_chunks = sum(d.chunk_count for d in docs)
    enabled_documents = sum(1 for d in docs if d.is_enabled)

    return UserDocumentListResponse(
        workspace_id=current_user.id,
        total_documents=len(docs),
        enabled_documents=enabled_documents,
        total_user_chunks=total_user_chunks,
        core_chunks=core_chunks,
        user_collection=user_knowledge_manager.collection_name,
        documents=docs,
    )


@router.patch("/documents/{doc_id}", response_model=UserDocumentItem)
async def toggle_user_document(
    doc_id: str,
    payload: UserDocumentToggleRequest,
    current_user: UserProfile = Depends(get_current_user),
):
    """Bật/tắt tài liệu (chống IDOR: chỉ cho phép sửa tài liệu thuộc `current_user.id`)."""
    updated = await run_in_threadpool(
        user_knowledge_manager.set_document_enabled,
        doc_id,
        payload.is_enabled,
        current_user.id,
    )
    if updated is None:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy tài liệu '{doc_id}' trong kho của bạn.",
        )
    return UserDocumentItem(**updated)


@router.delete("/documents/{doc_id}", response_model=UserDocumentDeleteResponse)
async def delete_user_document(
    doc_id: str,
    current_user: UserProfile = Depends(get_current_user),
):
    """Xóa hoàn toàn tài liệu 3 tầng (chống IDOR: trả 404 nếu tài liệu thuộc người dùng khác)."""
    deleted = await run_in_threadpool(
        user_knowledge_manager.delete_document,
        doc_id,
        current_user.id,
    )
    if deleted is None:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy tài liệu '{doc_id}' trong kho của bạn.",
        )
    return UserDocumentDeleteResponse(
        status="deleted",
        doc_id=deleted["doc_id"],
        original_filename=deleted.get("original_filename"),
        deleted_chunks=int(deleted.get("deleted_chunks", 0)),
    )
