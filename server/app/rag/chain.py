"""
Chuỗi RAG (LangChain LCEL) của hệ thống AgroScan AI.

    1. generate_treatment_plan  : Retriever -> TREATMENT_PROMPT -> LLM (structured output JSON)
    2. chat_with_agronomist     : Rewrite query -> Retriever -> CHAT_PROMPT -> LLM (+ lịch sử SQLite)
    3. stream_chat_with_agronomist : giống (2) nhưng stream từng token qua SSE

Tham số điều khiển (temperature, max_tokens, top_k, ...) nằm trong file .env -> app/core/config.py
"""

import json
from operator import itemgetter
from pathlib import Path
from typing import Generator, List, Optional, Tuple

from langchain_community.chat_message_histories import SQLChatMessageHistory
from langchain_core.documents import Document
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.output_parsers import PydanticOutputParser, StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda, RunnablePassthrough
from langchain_core.runnables.history import RunnableWithMessageHistory

from app.core.config import settings
from app.rag.chroma_store import chroma_manager
from app.rag.llm import get_llm, get_model_name
from app.rag.prompts import (
    CHAT_PROMPT,
    REWRITE_PROMPT,
    TREATMENT_HUMAN,
    TREATMENT_PROMPT,
    TREATMENT_SYSTEM,
)
from app.schemas.rag import (
    ChatHistoryResponse,
    ChatMessageItem,
    ChatRequest,
    ChatResponse,
    DiagnosisContext,
    TreatmentRequest,
    TreatmentResponse,
)


# ==============================================================================
# HELPERS
# ==============================================================================

def ensure_knowledge_indexed() -> None:
    """Nạp kho tri thức vào ChromaDB nếu đang trống."""
    if chroma_manager.get_count() == 0:
        from ingest_knowledge import ingest_data

        ingest_data()


def get_retriever(crop_name: Optional[str] = None, k: Optional[int] = None):
    """Hybrid Retriever (Chroma + BM25 + FlashRank) giới hạn theo loài cây."""
    return chroma_manager.get_retriever(
        top_k=k or settings.RETRIEVER_TOP_K,
        crop_filter=crop_name,
    )


def _doc_label(doc: Document, idx: int) -> str:
    meta = doc.metadata or {}
    source = meta.get("source", "agricultural_guidelines.md")
    scope = meta.get("crop_scope", "general")
    region = meta.get("region", "")
    topic = (
        f"Trang {meta['page_number']}" if meta.get("page_number")
        else meta.get("disease_topic") or meta.get("disease_name") or meta.get("title") or f"Đoạn #{idx}"
    )
    scope_tag = f"[{scope} | {region}]" if region else f"[{scope}]"
    label = f"{scope_tag} {source} — {topic}"
    if meta.get("source_url"):
        label += f" ({meta['source_url']})"
    return label


def format_docs(docs: List[Document], max_chars_per_doc: int = 1500) -> str:
    """Ghép các Document thành 1 khối văn bản context gọn nhẹ cho prompt."""
    if not docs:
        return "Không tìm thấy đoạn tài liệu khớp trực tiếp trong kho tri thức."

    blocks = []
    for idx, doc in enumerate(docs, 1):
        meta = doc.metadata or {}
        extra = []
        if meta.get("source_provider"):
            extra.append(f"Đơn vị phát hành: {meta['source_provider']}")
        if meta.get("pest_type"):
            extra.append(f"Nhóm dịch hại: {meta['pest_type']}")
        extra_line = (" | ".join(extra) + "\n") if extra else ""
        snippet = doc.page_content[:max_chars_per_doc]
        blocks.append(f"[Tài liệu {idx} | {_doc_label(doc, idx)}]\n{extra_line}{snippet}")
    return "\n\n---\n\n".join(blocks)


def get_sources(docs: List[Document]) -> List[str]:
    """Danh sách nguồn trích dẫn (không trùng lặp)."""
    return list(dict.fromkeys(_doc_label(doc, i) for i, doc in enumerate(docs, 1)))


def classify_severity(pct: float) -> str:
    if pct <= 0.0:
        return "Khỏe mạnh (0%)"
    if pct < 15.0:
        return "Nhẹ (<15%)"
    if pct <= 40.0:
        return "Trung bình (15% - 40%)"
    return "Nghiêm trọng (>40%)"


def format_diagnosis(ctx: Optional[DiagnosisContext]) -> str:
    if not ctx or not (ctx.crop_name or ctx.disease_name):
        return "Chưa có ảnh lá được quét trong phiên này (hỏi đáp nông học tổng quát)."
    sev = f"{ctx.severity_percentage:.1f}%" if ctx.severity_percentage is not None else "Chưa đo"
    conf = f"{ctx.confidence * 100:.1f}%" if ctx.confidence is not None else "N/A"
    return (
        f"Cây trồng: {ctx.crop_name or 'Chưa rõ'} | "
        f"Bệnh: {ctx.disease_vi or ctx.disease_name or 'Chưa rõ'} ({ctx.disease_name or ''}) | "
        f"Mức độ tổn thương (U-Net): {sev} | Độ tin cậy (SwinV2): {conf}"
    )


def get_chat_history(session_id: str) -> SQLChatMessageHistory:
    """Lịch sử hội thoại lưu bền vững trong SQLite."""
    db_file = Path(settings.CHAT_HISTORY_DB_PATH)
    db_file.parent.mkdir(parents=True, exist_ok=True)
    return SQLChatMessageHistory(
        session_id=session_id,
        connection=f"sqlite:///{db_file.as_posix()}",
    )


# ==============================================================================
# 1. SINH PHÁC ĐỒ ĐIỀU TRỊ (STRUCTURED OUTPUT)
# ==============================================================================

# Bộ nhớ đệm RAM cho phác đồ RAG theo (loài cây, tên bệnh, mức độ cảnh báo, ghi chú) -> phản hồi tức thì <10ms khi trùng
_TREATMENT_CACHE: dict = {}


def _invoke_structured_treatment(prompt_vars: dict, temperature: Optional[float] = None) -> TreatmentResponse:
    """
    Gọi LLM trên OpenRouter sinh phác đồ TreatmentResponse có cấu trúc:
    1. Thử function_calling với reasoning.effort="low" (nhanh nhất).
    2. Nếu bị lỗi 400 tham số reasoning -> thử lại không đính kèm extra_body.
    3. Dự phòng cuối bằng PydanticOutputParser.
    """
    temp = settings.TREATMENT_TEMPERATURE if temperature is None else temperature
    llm_fast = get_llm(temperature=temp, disable_thinking=True)

    try:
        return (
            TREATMENT_PROMPT
            | llm_fast.with_structured_output(TreatmentResponse, method="function_calling")
        ).invoke(prompt_vars)
    except Exception as err_fast:
        llm_plain = get_llm(temperature=temp, disable_thinking=False)
        try:
            return (
                TREATMENT_PROMPT
                | llm_plain.with_structured_output(TreatmentResponse, method="function_calling")
            ).invoke(prompt_vars)
        except Exception as err_fc:
            print(f"[RAG Structured Fallback] ({err_fast} / {err_fc}), dùng PydanticOutputParser...", flush=True)
            parser = PydanticOutputParser(pydantic_object=TreatmentResponse)
            json_prompt = ChatPromptTemplate.from_messages(
                [
                    ("system", TREATMENT_SYSTEM + "\n\n{format_instructions}"),
                    ("human", TREATMENT_HUMAN),
                ]
            )
            return (json_prompt | llm_plain | parser).invoke(
                {**prompt_vars, "format_instructions": parser.get_format_instructions()}
            )


def generate_treatment_plan(request: TreatmentRequest) -> TreatmentResponse:
    ensure_knowledge_indexed()

    sev_level = classify_severity(request.severity_percentage)
    notes_clean = (request.user_notes or "").strip()
    cache_key = (
        request.crop_name.lower().strip(),
        request.disease_name.lower().strip(),
        sev_level,
        notes_clean,
        request.temperature,
    )
    if cache_key in _TREATMENT_CACHE:
        cached: TreatmentResponse = _TREATMENT_CACHE[cache_key]
        return cached.model_copy(deep=True)

    retriever = get_retriever(request.crop_name)
    query = (
        f"Phác đồ điều trị bệnh {request.disease_name} trên cây {request.crop_name} "
        f"mức độ tổn thương {request.severity_percentage}% {notes_clean}"
    ).strip()

    docs = retriever.invoke(query)
    prompt_vars = {
        "crop_name": request.crop_name,
        "disease_name": request.disease_name,
        "severity_percentage": request.severity_percentage,
        "severity_level": sev_level,
        "user_notes": notes_clean or "Không có ghi chú thêm",
        "context": format_docs(docs),
    }

    plan = _invoke_structured_treatment(prompt_vars, temperature=request.temperature)
    real_sources = get_sources(docs)
    plan.source_documents = list(dict.fromkeys(real_sources + plan.source_documents))[:4]

    if len(_TREATMENT_CACHE) >= 128:
        _TREATMENT_CACHE.pop(next(iter(_TREATMENT_CACHE)))
    _TREATMENT_CACHE[cache_key] = plan.model_copy(deep=True)
    return plan


# ==============================================================================
# 2. CHATBOT NÔNG HỌC ĐA LƯỢT (QUERY REWRITE + SQLITE MEMORY)
# ==============================================================================

def build_rewrite_chain():
    llm = get_llm(
        temperature=settings.REWRITE_TEMPERATURE,
        max_tokens=settings.REWRITE_MAX_TOKENS,
    )
    return REWRITE_PROMPT | llm | StrOutputParser()


def build_chat_chain(temperature: Optional[float] = None):
    llm = get_llm(
        temperature=settings.CHAT_TEMPERATURE if temperature is None else temperature,
        max_tokens=settings.CHAT_MAX_TOKENS,
    )
    qa_chain = CHAT_PROMPT | llm | StrOutputParser()

    # Tự động đọc / ghi lịch sử hội thoại vào SQLite theo session_id
    return RunnableWithMessageHistory(
        qa_chain,
        get_chat_history,
        input_messages_key="question",
        history_messages_key="chat_history",
    )


def rewrite_question(request: ChatRequest, diagnosis_summary: str) -> str:
    """
    - Lượt đầu tiên (chưa có lịch sử): ghép tên cây + bệnh vào câu hỏi, không cần gọi LLM.
    - Các lượt sau: gọi LLM viết lại câu hỏi nối tiếp thành câu độc lập.
    """
    question = request.question.strip()
    history = get_chat_history(request.session_id).messages[-settings.CHAT_HISTORY_WINDOW:]

    if not history:
        ctx = request.diagnosis_context
        if ctx:
            prefix = " ".join(p for p in (ctx.crop_name, ctx.disease_vi or ctx.disease_name) if p)
            if prefix and prefix.lower() not in question.lower():
                return f"{prefix}: {question}"
        return question

    rewritten = build_rewrite_chain().invoke(
        {
            "chat_history": history,
            "diagnosis_summary": diagnosis_summary,
            "question": question,
        }
    ).strip()
    return rewritten or question


def prepare_chat(request: ChatRequest) -> Tuple[RunnableWithMessageHistory, dict, str, List[str]]:
    """Chuẩn bị (chain, input, câu hỏi đã viết lại, nguồn tài liệu) cho 1 lượt chat."""
    ensure_knowledge_indexed()

    diagnosis_summary = format_diagnosis(request.diagnosis_context)
    rewritten_query = rewrite_question(request, diagnosis_summary)

    crop_name = request.diagnosis_context.crop_name if request.diagnosis_context else None
    docs = get_retriever(crop_name).invoke(rewritten_query)

    chain_input = {
        "question": request.question,
        "diagnosis_summary": diagnosis_summary,
        "context": format_docs(docs),
    }
    return build_chat_chain(request.temperature), chain_input, rewritten_query, get_sources(docs)


def chat_with_agronomist(request: ChatRequest) -> ChatResponse:
    chat_chain, chain_input, rewritten_query, sources = prepare_chat(request)

    answer = chat_chain.invoke(
        chain_input,
        config={"configurable": {"session_id": request.session_id}},
    )

    return ChatResponse(
        session_id=request.session_id,
        answer=answer.strip(),
        rewritten_query=rewritten_query,
        source_documents=sources,
        model_used=get_model_name(),
    )


def stream_chat_with_agronomist(request: ChatRequest) -> Generator[str, None, None]:
    """Stream câu trả lời từng token qua Server-Sent Events (SSE)."""
    chat_chain, chain_input, rewritten_query, sources = prepare_chat(request)

    def sse(payload: dict) -> str:
        return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    yield sse(
        {
            "type": "meta",
            "session_id": request.session_id,
            "rewritten_query": rewritten_query,
            "source_documents": sources,
            "model_used": get_model_name(),
        }
    )

    for token in chat_chain.stream(
        chain_input,
        config={"configurable": {"session_id": request.session_id}},
    ):
        if token:
            yield sse({"type": "token", "content": token})

    yield sse({"type": "done"})


# ==============================================================================
# 3. QUẢN LÝ LỊCH SỬ HỘI THOẠI
# ==============================================================================

def _message_text(msg) -> str:
    return msg.content if isinstance(msg.content, str) else msg.text


def get_chat_history_messages(session_id: str) -> ChatHistoryResponse:
    items: List[ChatMessageItem] = []
    for msg in get_chat_history(session_id).messages:
        if isinstance(msg, HumanMessage):
            items.append(ChatMessageItem(role="user", content=_message_text(msg)))
        elif isinstance(msg, AIMessage):
            items.append(ChatMessageItem(role="assistant", content=_message_text(msg)))
    return ChatHistoryResponse(session_id=session_id, messages=items)


def clear_chat_history(session_id: str) -> None:
    get_chat_history(session_id).clear()
