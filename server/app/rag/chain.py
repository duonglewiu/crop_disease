"""
Tầng điều phối RAG & Chatbot 100% chuẩn LangChain v1 LCEL:
- `build_treatment_chain()`:
    RunnablePassthrough.assign(retrieval + format) -> RunnableParallel(TREATMENT_PROMPT | llm.with_structured_output)
- `build_contextual_retrieval_chain()`:
    RunnableBranch(Turn-1 0ms | Turn-2+ QUERY_REWRITE_PROMPT | StrOutputParser) -> HybridRetriever -> Format
- `build_chatbot_answer_chain()`:
    CHATBOT_QA_PROMPT | llm | StrOutputParser() (hỗ trợ cả .invoke() lẫn .stream() SSE)
- Quản lý bộ nhớ hội thoại bền vững bằng `SQLChatMessageHistory` + `trim_messages` (không dùng lớp deprecated).
"""

import json
from pathlib import Path
from typing import Any, Dict, Generator, List

from langchain_community.chat_message_histories import SQLChatMessageHistory
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, trim_messages
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import (
    Runnable,
    RunnableBranch,
    RunnableLambda,
    RunnableParallel,
    RunnablePassthrough,
)

from app.core.config import settings
from app.rag.chroma_store import chroma_manager
from app.rag.formatters import (
    build_turn1_query,
    classify_severity_level,
    format_diagnosis_context,
    format_docs_with_sources,
)
from app.rag.llm import get_chat_model, resolve_llm_model_name
from app.rag.prompts import (
    CHATBOT_QA_PROMPT,
    QUERY_REWRITE_PROMPT,
    TREATMENT_PROMPT,
)
from app.schemas.rag import (
    ChatHistoryResponse,
    ChatMessageItem,
    ChatRequest,
    ChatResponse,
    TreatmentRequest,
    TreatmentResponse,
)

__all__ = [
    "chat_with_agronomist",
    "clear_chat_history",
    "generate_treatment_plan",
    "get_chat_history_messages",
    "get_chat_model",
    "resolve_llm_model_name",
    "stream_chat_with_agronomist",
]


def _ensure_knowledge_indexed() -> None:
    if chroma_manager.get_count() == 0:
        from ingest_knowledge import ingest_data

        ingest_data()


def get_sqlite_chat_history(session_id: str) -> SQLChatMessageHistory:
    """Khởi tạo bộ lưu trữ lịch sử hội thoại SQLite chuẩn LangChain."""
    db_file = Path(settings.CHAT_HISTORY_DB_PATH)
    db_file.parent.mkdir(parents=True, exist_ok=True)
    return SQLChatMessageHistory(
        session_id=session_id,
        connection=f"sqlite:///{db_file.as_posix()}",
    )


def _trim_recent_history(messages: List[BaseMessage], max_messages: int = 4) -> List[BaseMessage]:
    """Cắt lịch sử hội thoại theo đúng ranh giới Human/AI bằng `trim_messages` của LangChain."""
    if not messages:
        return []
    return list(
        trim_messages(
            messages,
            max_tokens=max_messages,
            token_counter=len,
            strategy="last",
            include_system=False,
            start_on="human",
            allow_partial=False,
        )
    )


# ==============================================================================
# 1. CHUỖI LCEL SINH PHÁC ĐỒ ĐIỀU TRỊ CÓ CẤU TRÚC (STRUCTURED OUTPUT RAG)
# ==============================================================================


def build_treatment_chain(crop_filter: str) -> Runnable:
    """Đồ thị LCEL hoàn chỉnh: Scoped Hybrid Retrieval -> Prompt -> Structured Output."""
    retriever = chroma_manager.get_retriever(top_k=3, crop_filter=crop_filter)
    structured_llm = get_chat_model(temperature=0.1).with_structured_output(
        TreatmentResponse
    )

    return (
        RunnablePassthrough.assign(
            retrieved_docs=RunnableLambda(lambda x: x["retrieval_query"]) | retriever
        )
        .assign(
            _formatted=RunnableLambda(
                lambda x: format_docs_with_sources(x["retrieved_docs"])
            )
        )
        .assign(
            context=RunnableLambda(lambda x: x["_formatted"][0]),
            doc_sources=RunnableLambda(lambda x: x["_formatted"][1]),
        )
        | RunnableParallel(
            plan=TREATMENT_PROMPT | structured_llm,
            doc_sources=RunnableLambda(lambda x: x["doc_sources"]),
        )
    )


def generate_treatment_plan(request: TreatmentRequest) -> TreatmentResponse:
    """Thực thi chuỗi LCEL sinh phác đồ JSON chuẩn `TreatmentResponse`."""
    _ensure_knowledge_indexed()

    retrieval_query = (
        f"Phác đồ điều trị bệnh {request.disease_name} trên cây {request.crop_name} "
        f"mức độ tổn thương {request.severity_percentage}% {request.user_notes or ''}"
    ).strip()

    output = build_treatment_chain(crop_filter=request.crop_name).invoke(
        {
            "crop_name": request.crop_name,
            "disease_name": request.disease_name,
            "severity_percentage": request.severity_percentage,
            "severity_level": classify_severity_level(request.severity_percentage),
            "user_notes": request.user_notes or "Không có ghi chú thêm",
            "retrieval_query": retrieval_query,
        }
    )

    result: TreatmentResponse = output["plan"]
    doc_sources: List[str] = output["doc_sources"]
    if doc_sources:
        result.source_documents = list(
            dict.fromkeys(doc_sources + (result.source_documents or []))
        )[:4]
    return result


# ==============================================================================
# 2. CHUỖI LCEL CONVERSATIONAL RAG CHATBOT ĐA LƯỢT (INVOKE & SSE STREAM)
# ==============================================================================


def build_contextual_retrieval_chain(crop_filter: str | None) -> Runnable:
    """
    Chuỗi LCEL rẽ nhánh viết lại truy vấn + truy xuất phân vùng:
    - Nếu có lịch sử hội thoại -> chạy `QUERY_REWRITE_PROMPT | fast_llm | StrOutputParser()`
    - Nếu lượt đầu -> ghép ngữ cảnh 0ms qua `build_turn1_query`
    Sau đó chuyển tiếp truy vấn vào `HybridFlashrankRetriever` và trích xuất `(context, sources)`.
    """
    retriever = chroma_manager.get_retriever(top_k=3, crop_filter=crop_filter)
    rewrite_llm = get_chat_model(temperature=0.0, disable_thinking=True, max_tokens=96)

    query_branch = RunnableBranch(
        (
            lambda x: bool(x["chat_history"]),
            QUERY_REWRITE_PROMPT | rewrite_llm | StrOutputParser(),
        ),
        RunnableLambda(
            lambda x: build_turn1_query(x["question"], x["diagnosis_context"])
        ),
    )

    return (
        RunnablePassthrough.assign(
            rewritten_query=query_branch | RunnableLambda(str.strip)
        )
        .assign(
            retrieved_docs=RunnableLambda(lambda x: x["rewritten_query"]) | retriever
        )
        .assign(
            _formatted=RunnableLambda(
                lambda x: format_docs_with_sources(x["retrieved_docs"])
            )
        )
        .assign(
            context=RunnableLambda(lambda x: x["_formatted"][0]),
            sources=RunnableLambda(lambda x: x["_formatted"][1]),
        )
    )


def build_chatbot_answer_chain() -> Runnable:
    """Chuỗi LCEL sinh câu trả lời Chatbot chuẩn hóa đầu ra text qua `StrOutputParser()`."""
    llm = get_chat_model(temperature=0.2, disable_thinking=True, max_tokens=500)
    return CHATBOT_QA_PROMPT | llm | StrOutputParser()


def _prepare_chat_state(request: ChatRequest) -> Dict[str, Any]:
    _ensure_knowledge_indexed()
    history_store = get_sqlite_chat_history(request.session_id)
    trimmed_history = _trim_recent_history(history_store.messages, max_messages=4)
    active_crop = (
        request.diagnosis_context.crop_name if request.diagnosis_context else None
    )

    retrieval_state = build_contextual_retrieval_chain(crop_filter=active_crop).invoke(
        {
            "question": request.question.strip(),
            "chat_history": trimmed_history,
            "diagnosis_context": request.diagnosis_context,
            "diagnosis_summary": format_diagnosis_context(request.diagnosis_context),
        }
    )
    retrieval_state["history_store"] = history_store
    retrieval_state["model_used"] = resolve_llm_model_name()
    return retrieval_state


def chat_with_agronomist(request: ChatRequest) -> ChatResponse:
    """Thực thi lượt hỏi đáp Chatbot đa lượt (trả về JSON đầy đủ) và lưu lịch sử SQLite."""
    state = _prepare_chat_state(request)
    answer_text = build_chatbot_answer_chain().invoke(state).strip()

    history_store: SQLChatMessageHistory = state["history_store"]
    history_store.add_user_message(request.question.strip())
    history_store.add_ai_message(answer_text)

    return ChatResponse(
        session_id=request.session_id,
        answer=answer_text,
        rewritten_query=state["rewritten_query"],
        source_documents=state["sources"],
        model_used=state["model_used"],
    )


def stream_chat_with_agronomist(request: ChatRequest) -> Generator[str, None, None]:
    """Stream từng token trả lời qua SSE bằng `StrOutputParser()` và lưu lịch sử SQLite."""
    state = _prepare_chat_state(request)

    meta_payload = json.dumps(
        {
            "type": "meta",
            "session_id": request.session_id,
            "rewritten_query": state["rewritten_query"],
            "source_documents": state["sources"],
            "model_used": state["model_used"],
        },
        ensure_ascii=False,
    )
    yield f"data: {meta_payload}\n\n"

    collected_tokens: List[str] = []
    for token in build_chatbot_answer_chain().stream(state):
        if token:
            collected_tokens.append(token)
            delta_payload = json.dumps(
                {"type": "token", "content": token}, ensure_ascii=False
            )
            yield f"data: {delta_payload}\n\n"

    full_answer = "".join(collected_tokens).strip()
    if full_answer:
        history_store: SQLChatMessageHistory = state["history_store"]
        history_store.add_user_message(request.question.strip())
        history_store.add_ai_message(full_answer)

    yield f"data: {json.dumps({'type': 'done'}, ensure_ascii=False)}\n\n"


def get_chat_history_messages(session_id: str) -> ChatHistoryResponse:
    history = get_sqlite_chat_history(session_id)
    items: List[ChatMessageItem] = []
    for msg in history.messages:
        text = str(getattr(msg, "text", None) or msg.content or "")
        if isinstance(msg, HumanMessage):
            items.append(ChatMessageItem(role="user", content=text))
        elif isinstance(msg, AIMessage):
            items.append(ChatMessageItem(role="assistant", content=text))
    return ChatHistoryResponse(session_id=session_id, messages=items)


def clear_chat_history(session_id: str) -> None:
    get_sqlite_chat_history(session_id).clear()
