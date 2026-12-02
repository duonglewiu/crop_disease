"""
REST API CRUD quản lý Kho Tài liệu Người dùng tải lên (tách biệt hoàn toàn với Kho Tri thức Lõi & theo từng Workspace ID):
- POST   /api/v1/knowledge/upload              : Tải lên .pdf/.docx/.md/.txt, kiểm định & nhúng vào Collection riêng theo X-Workspace-Id
- GET    /api/v1/knowledge/documents           : Liệt kê tài liệu của Workspace hiện tại + thống kê chunks lõi & người dùng
- GET    /api/v1/knowledge/workspaces          : Liệt kê các Workspace đã có tài liệu
- PATCH  /api/v1/knowledge/documents/{doc_id}  : Bật / tắt tài liệu trong truy xuất RAG (kiểm tra đúng X-Workspace-Id)
- DELETE /api/v1/knowledge/documents/{doc_id}  : Xóa sạch 3 tầng (ChromaDB user collection + SQLite + file trên đĩa)
"""

from typing import Optional

from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.rag.chroma_store import chroma_manager
from app.rag.user_knowledge import (
    UploadValidationError,
    normalize_workspace_id,
    user_knowledge_manager,
)
from app.schemas.knowledge import (
    UserDocumentDeleteResponse,
    UserDocumentItem,
    UserDocumentListResponse,
    UserDocumentToggleRequest,
    UserDocumentUploadResponse,
    WorkspaceListResponse,
    WorkspaceSummaryItem,
)

router = APIRouter(tags=["User Knowledge Base"])


@router.post("/upload", response_model=UserDocumentUploadResponse)
async def upload_user_document(
    file: UploadFile = File(...),
    crop_scope: str = Form("general"),
    x_workspace_id: Optional[str] = Header(default="default", alias="X-Workspace-Id"),
):
    """Tải lên và nhúng tài liệu nông học cá nhân (.pdf, .docx, .md, .txt) vào kho riêng của Workspace."""
    filename = file.filename or ""
    raw_bytes = await file.read()
    ws_id = normalize_workspace_id(x_workspace_id)

    try:
        doc_dict = await run_in_threadpool(
            user_knowledge_manager.upload_document,
            filename,
            raw_bytes,
            crop_scope,
            ws_id,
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
        message=f"Đã nạp thành công '{doc_item.original_filename}' vào không gian '{ws_id}' ({doc_item.chunk_count} đoạn tri thức).",
        document=doc_item,
    )


@router.get("/documents", response_model=UserDocumentListResponse)
async def list_user_documents(
    x_workspace_id: Optional[str] = Header(default="default", alias="X-Workspace-Id"),
):
    """Trả về danh sách tài liệu của Workspace hiện tại kèm số lượng chunks của Kho Lõi."""
    ws_id = normalize_workspace_id(x_workspace_id)
    raw_docs = await run_in_threadpool(user_knowledge_manager.list_documents, ws_id)
    docs = [UserDocumentItem(**d) for d in raw_docs]
    core_chunks = await run_in_threadpool(chroma_manager.get_count)
    total_user_chunks = sum(d.chunk_count for d in docs)
    enabled_documents = sum(1 for d in docs if d.is_enabled)

    return UserDocumentListResponse(
        workspace_id=ws_id,
        total_documents=len(docs),
        enabled_documents=enabled_documents,
        total_user_chunks=total_user_chunks,
        core_chunks=core_chunks,
        user_collection=user_knowledge_manager.collection_name,
        documents=docs,
    )


@router.get("/workspaces", response_model=WorkspaceListResponse)
async def list_workspaces():
    """Trả về danh sách các không gian làm việc (Workspace) đã có tài liệu."""
    raw_ws = await run_in_threadpool(user_knowledge_manager.list_workspaces)
    return WorkspaceListResponse(
        workspaces=[WorkspaceSummaryItem(**item) for item in raw_ws]
    )


@router.patch("/documents/{doc_id}", response_model=UserDocumentItem)
async def toggle_user_document(
    doc_id: str,
    payload: UserDocumentToggleRequest,
    x_workspace_id: Optional[str] = Header(default="default", alias="X-Workspace-Id"),
):
    """Bật hoặc tạm tắt một tài liệu của Workspace hiện tại khỏi luồng tìm kiếm RAG."""
    ws_id = normalize_workspace_id(x_workspace_id)
    updated = await run_in_threadpool(
        user_knowledge_manager.set_document_enabled,
        doc_id,
        payload.is_enabled,
        ws_id,
    )
    if updated is None:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy tài liệu '{doc_id}' trong không gian '{ws_id}'.",
        )
    return UserDocumentItem(**updated)


@router.delete("/documents/{doc_id}", response_model=UserDocumentDeleteResponse)
async def delete_user_document(
    doc_id: str,
    x_workspace_id: Optional[str] = Header(default="default", alias="X-Workspace-Id"),
):
    """Xóa hoàn toàn tài liệu của Workspace hiện tại khỏi ChromaDB, SQLite và ổ đĩa."""
    ws_id = normalize_workspace_id(x_workspace_id)
    deleted = await run_in_threadpool(
        user_knowledge_manager.delete_document,
        doc_id,
        ws_id,
    )
    if deleted is None:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy tài liệu '{doc_id}' trong không gian '{ws_id}'.",
        )
    return UserDocumentDeleteResponse(
        status="deleted",
        doc_id=deleted["doc_id"],
        original_filename=deleted.get("original_filename"),
        deleted_chunks=int(deleted.get("deleted_chunks", 0)),
    )
