"""
REST API Lịch sử Chẩn đoán & Phác đồ Điều trị của người dùng (bảo vệ JWT + chống IDOR):
- POST   /api/v1/history             : Lưu phác đồ điều trị sau mỗi lần quét lá
- GET    /api/v1/history             : Danh sách phác đồ đã lưu của người dùng hiện tại
- GET    /api/v1/history/{record_id} : Xem chi tiết 1 bản ghi (chống IDOR -> 404 nếu thuộc user khác)
- DELETE /api/v1/history/{record_id} : Xóa 1 bản ghi đã lưu (chống IDOR -> 404)
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool

from app.core.auth import get_current_user
from app.core.history import diagnosis_history_manager
from app.schemas.auth import UserProfile
from app.schemas.history import (
    DiagnosisHistoryCreateRequest,
    DiagnosisHistoryItem,
    DiagnosisHistoryListResponse,
)

router = APIRouter(tags=["Diagnosis History"])


@router.post("", response_model=DiagnosisHistoryItem)
async def save_diagnosis_history(
    payload: DiagnosisHistoryCreateRequest,
    current_user: UserProfile = Depends(get_current_user),
):
    """Lưu kết quả chẩn đoán và phác đồ điều trị vào lịch sử cá nhân của người dùng."""
    return await run_in_threadpool(
        diagnosis_history_manager.save_record,
        current_user.id,
        payload,
    )


@router.get("", response_model=DiagnosisHistoryListResponse)
async def list_diagnosis_history(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: UserProfile = Depends(get_current_user),
):
    """Lấy danh sách các lần quét lá & phác đồ đã lưu của người dùng hiện tại."""
    records = await run_in_threadpool(
        diagnosis_history_manager.list_records,
        current_user.id,
        limit,
    )
    return DiagnosisHistoryListResponse(total=len(records), records=records)


@router.get("/{record_id}", response_model=DiagnosisHistoryItem)
async def get_diagnosis_history_detail(
    record_id: str,
    current_user: UserProfile = Depends(get_current_user),
):
    """Xem chi tiết 1 phác đồ đã lưu (chống IDOR: chỉ chủ sở hữu xem được)."""
    rec = await run_in_threadpool(
        diagnosis_history_manager.get_record,
        record_id,
        current_user.id,
    )
    if rec is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi lịch sử.")
    return rec


@router.delete("/{record_id}")
async def delete_diagnosis_history(
    record_id: str,
    current_user: UserProfile = Depends(get_current_user),
):
    """Xóa 1 bản ghi lịch sử chẩn đoán (chống IDOR: trả 404 nếu không thuộc user hiện tại)."""
    deleted = await run_in_threadpool(
        diagnosis_history_manager.delete_record,
        record_id,
        current_user.id,
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi lịch sử.")
    return {"status": "deleted", "id": record_id}
