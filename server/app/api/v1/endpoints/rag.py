from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.rag.chain import (
    chat_with_agronomist,
    clear_chat_history,
    generate_treatment_plan,
    get_chat_history_messages,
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
def get_treatment_plan(request: TreatmentRequest):
    """Sinh phác đồ điều trị chuẩn JSON qua chuỗi LangChain Structured Output."""
    try:
        return generate_treatment_plan(request)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi sinh phác đồ LangChain RAG: {str(e)}")


@router.post(
    "/chat",
    response_model=ChatResponse,
    tags=["LangChain Conversational Chatbot"],
)
def chat_endpoint(request: ChatRequest):
    """Hội thoại đa lượt với Chuyên gia Nông học AI (có Query Rewriting + SQLite Memory)."""
    try:
        return chat_with_agronomist(request)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi xử lý Chatbot RAG: {str(e)}")


@router.post(
    "/chat/stream",
    tags=["LangChain Conversational Chatbot"],
)
def chat_stream_endpoint(request: ChatRequest):
    """Stream câu trả lời trực tiếp từng từ qua Server-Sent Events (SSE)."""
    try:
        return StreamingResponse(
            stream_chat_with_agronomist(request),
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
