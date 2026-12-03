from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.core.auth import get_optional_current_user
from app.schemas.auth import UserProfile

from app.rag.chain import (
    chat_with_agronomist,
    clear_chat_history,
    generate_offline_treatment_plan,
    generate_treatment_plan,
    get_chat_history_messages,
    is_ollama_available,
    stream_chat_with_agronomist,
)
from app.schemas.rag import (
    ChatHistoryResponse,
    ChatRequest,
    ChatResponse,
    TreatmentRequest,
    TreatmentResponse,
)

router = APIRouter()


@router.post(
    "/treatment",
    response_model=TreatmentResponse,
    tags=["LangChain RAG Treatment"],
)
def get_treatment_plan(
    request: TreatmentRequest,
    current_user: Optional[UserProfile] = Depends(get_optional_current_user),
):
    """Sinh phác đồ điều trị chuẩn JSON qua chuỗi LangChain Structured Output (tự lọc theo owner_id nếu đã đăng nhập)."""
    try:
        owner_id = current_user.id if current_user else None
        return generate_treatment_plan(request, workspace_id=owner_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi sinh phác đồ LangChain RAG: {str(e)}")


@router.post(
    "/treatment/offline",
    response_model=TreatmentResponse,
    tags=["Offline Edge SLM (Ollama + SQLite)"],
)
def get_offline_slm_treatment_plan(request: TreatmentRequest):
    """Sinh phác đồ động 100% ngoại tuyến qua Local SLM (Ollama) neo trên CSDL SQLite 42 bản ghi."""
    from app.api.v1.endpoints.diagnose import query_offline_sqlite

    if not is_ollama_available():
        raise HTTPException(
            status_code=503,
            detail="Dịch vụ Ollama cục bộ chưa khởi chạy (http://127.0.0.1:11434).",
        )
    sqlite_data = query_offline_sqlite(request.crop_name, request.disease_name)
    if not sqlite_data.found:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy bản ghi SQLite chuẩn cho {request.crop_name} / {request.disease_name}.",
        )
    try:
        sqlite_dict = {
            "crop_name": sqlite_data.crop_name,
            "disease_name": sqlite_data.disease_name,
            "vietnamese_name": sqlite_data.disease_vi,
            "pathogen_type": "Healthy" if "healthy" in request.disease_name.lower() else "Pathogen",
            "pre_harvest_interval_days": sqlite_data.pre_harvest_interval_days or 0,
            "immediate_actions": f"Xử lý bệnh {sqlite_data.disease_vi} theo mức độ tổn thương thực tế.",
            "chemical_treatment": sqlite_data.chemical_treatment or "",
            "biological_treatment": sqlite_data.biological_treatment or "",
            "preventive_measures": sqlite_data.preventive_measures or "",
        }
        return generate_offline_treatment_plan(request, sqlite_dict)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi sinh phác đồ Offline SLM: {str(e)}")


@router.post(
    "/chat",
    response_model=ChatResponse,
    tags=["LangChain Conversational Chatbot"],
)
def chat_endpoint(
    request: ChatRequest,
    current_user: Optional[UserProfile] = Depends(get_optional_current_user),
):
    """Hội thoại đa lượt với Chuyên gia Nông học AI (có Query Rewriting + SQLite Memory + lọc theo owner_id)."""
    try:
        owner_id = current_user.id if current_user else None
        return chat_with_agronomist(request, workspace_id=owner_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi xử lý Chatbot RAG: {str(e)}")


@router.post(
    "/chat/stream",
    tags=["LangChain Conversational Chatbot"],
)
def chat_stream_endpoint(
    request: ChatRequest,
    current_user: Optional[UserProfile] = Depends(get_optional_current_user),
):
    """Stream câu trả lời trực tiếp từng từ qua Server-Sent Events (SSE)."""
    try:
        owner_id = current_user.id if current_user else None
        return StreamingResponse(
            stream_chat_with_agronomist(request, workspace_id=owner_id),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi stream Chatbot RAG: {str(e)}")


@router.get(
    "/chat/history/{session_id}",
    response_model=ChatHistoryResponse,
    tags=["LangChain Conversational Chatbot"],
)
def get_history_endpoint(session_id: str):
    """Tải lại lịch sử hội thoại của phiên từ SQLite."""
    return get_chat_history_messages(session_id)


@router.delete(
    "/chat/history/{session_id}",
    tags=["LangChain Conversational Chatbot"],
)
def delete_history_endpoint(session_id: str):
    """Xóa lịch sử hội thoại của phiên trong SQLite."""
    clear_chat_history(session_id)
    return {"status": "cleared", "session_id": session_id}


@router.post(
    "/ingest",
    tags=["LangChain RAG Knowledge Base"],
)
def reindex_knowledge_base_endpoint():
    """
    Quét lại toàn bộ thư mục `data/knowledge_base/` (.pdf, .md, .docx, .txt)
    bằng LangChain DirectoryLoader + PyPDFLoader và nhúng lại vào ChromaDB.
    """
    try:
        from ingest_knowledge import ingest_data

        summary = ingest_data()
        return {"status": "success", **summary}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi nạp lại Knowledge Base: {str(e)}")
