"""
Điều phối 100% bằng Framework LangChain (LCEL):
1. `generate_treatment_plan`: Hybrid Retriever (Chroma + BM25 + FlashRank) -> ChatPromptTemplate -> `llm.with_structured_output(TreatmentResponse)`.
2. `chat_with_agronomist` & `stream_chat_with_agronomist`:
   - History-Aware Query Rewriting Chain (viết lại câu hỏi nối tiếp theo ngữ cảnh hội thoại & chẩn đoán Edge AI).
   - Grounded Conversational Chain bọc qua `RunnableWithMessageHistory` + `SQLChatMessageHistory` (SQLite).
"""

import json
from pathlib import Path
from typing import Any, Generator, List, Optional, Tuple

from langchain_community.chat_message_histories import SQLChatMessageHistory
from langchain_core.documents import Document
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables import RunnableLambda
from langchain_core.runnables.history import RunnableWithMessageHistory
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

from app.core.config import settings
from app.rag.chroma_store import chroma_manager
from app.schemas.rag import (
    ChatHistoryResponse,
    ChatMessageItem,
    ChatRequest,
    ChatResponse,
    DiagnosisContext,
    TreatmentRequest,
    TreatmentResponse,
)

# Ánh xạ tự động các mã model Gemini cũ đã ngừng cấp sang model Flash mới nhất
_DEPRECATED_GEMINI_MAP = {
    "gemini-1.5-flash": "gemini-3.8-flash",
    "gemini-2.0-flash": "gemini-3.8-flash",
    "gemini-2.5-flash": "gemini-3.8-flash",
}


def resolve_llm_model_name() -> str:
    provider = (settings.LLM_PROVIDER or "google_gemini").lower().strip()
    raw_model = (settings.LLM_MODEL or "gemini-3.8-flash").strip()
    if provider == "google_gemini":
        return _DEPRECATED_GEMINI_MAP.get(raw_model, raw_model)
    return raw_model


def get_chat_model(
    temperature: float = 0.2,
    disable_thinking: bool = True,
    max_tokens: Optional[int] = None,
) -> BaseChatModel:
    """Khởi tạo LangChain BaseChatModel (OpenRouter / OpenAI / Google Gemini)."""
    provider = (settings.LLM_PROVIDER or "google_gemini").lower().strip()
    model_name = resolve_llm_model_name()

    if provider == "openrouter":
        if not settings.OPENROUTER_API_KEY:
            raise ValueError("Thiếu OPENROUTER_API_KEY trong cấu hình môi trường.")
        kwargs: dict = {
            "model": model_name,
            "api_key": settings.OPENROUTER_API_KEY,
            "base_url": settings.OPENROUTER_BASE_URL,
            "temperature": temperature,
            "default_headers": {
                "HTTP-Referer": settings.OPENROUTER_SITE_URL,
                "X-Title": settings.OPENROUTER_APP_NAME,
            },
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        # Tắt hidden reasoning tokens cho các model hybrid như gemini-2.5-flash để phản hồi nhanh gấp 3-5x
        if disable_thinking and ("gemini-2.5" in model_name or "gemini-3" in model_name):
            kwargs["extra_body"] = {"reasoning": {"effort": "none"}}
        return ChatOpenAI(**kwargs)

    if provider == "openai":
        if not settings.OPENAI_API_KEY:
            raise ValueError("Thiếu OPENAI_API_KEY trong cấu hình môi trường.")
        kwargs = {
            "model": model_name,
            "api_key": settings.OPENAI_API_KEY,
            "temperature": temperature,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        return ChatOpenAI(**kwargs)

    if not settings.GEMINI_API_KEY:
        raise ValueError("Thiếu GEMINI_API_KEY trong cấu hình môi trường.")
    return ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=settings.GEMINI_API_KEY,
        temperature=temperature,
    )


def _extract_text(message_or_chunk: Any) -> str:
    """Chuẩn hóa nội dung trả về từ AIMessage / AIMessageChunk (hỗ trợ cả string và content blocks)."""
    if isinstance(message_or_chunk, str):
        return message_or_chunk
    text_attr = getattr(message_or_chunk, "text", None)
    if isinstance(text_attr, str) and text_attr:
        return text_attr
    content = getattr(message_or_chunk, "content", message_or_chunk)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
        return "".join(parts)
    return str(content or "")


def _ensure_knowledge_indexed() -> None:
    """Đảm bảo kho tri thức ChromaDB đã được nhúng bằng LangChain Splitter + Embeddings."""
    if chroma_manager.get_count() == 0:
        from ingest_knowledge import ingest_data

        ingest_data()


def _format_docs_with_sources(docs: List[Document]) -> Tuple[str, List[str]]:
    if not docs:
        return "Không tìm thấy đoạn tài liệu khớp trực tiếp trong kho tri thức.", []
    formatted_chunks = []
    sources: List[str] = []
    for idx, doc in enumerate(docs, 1):
        meta = doc.metadata or {}
        src = meta.get("source", "agricultural_guidelines.md")
        scope = meta.get("crop_scope", "general")
        region = meta.get("region", "")
        provider = meta.get("source_provider", "")
        source_url = meta.get("source_url", "")

        if meta.get("page_number"):
            topic = f"Trang {meta['page_number']}"
        else:
            topic = (
                meta.get("disease_topic")
                or meta.get("disease_name")
                or meta.get("crop_group")
                or meta.get("title")
                or f"Đoạn #{meta.get('chunk_id', idx)}"
            )

        scope_tag = f"[{scope} | {region}]" if region else f"[{scope}]"
        label = f"{scope_tag} {src} — {topic}"
        if source_url:
            label = f"{label} ({source_url})"

        if label not in sources:
            sources.append(label)

        extra_meta = []
        if provider:
            extra_meta.append(f"Đơn vị phát hành: {provider}")
        if meta.get("pest_type"):
            extra_meta.append(f"Nhóm dịch hại: {meta['pest_type']}")
        meta_line = (" | ".join(extra_meta) + "\n") if extra_meta else ""

        formatted_chunks.append(
            f"[Tài liệu {idx} | {label}]\n{meta_line}{doc.page_content}"
        )
    return "\n\n---\n\n".join(formatted_chunks), sources


def _classify_severity_level(pct: float) -> str:
    if pct <= 0.0:
        return "Khỏe mạnh (0%)"
    if pct < 15.0:
        return "Nhẹ (<15%)"
    if pct <= 40.0:
        return "Trung bình (15% - 40%)"
    return "Nghiêm trọng (>40%)"


def _format_diagnosis_context(ctx: Optional[DiagnosisContext]) -> str:
    if not ctx or not (ctx.crop_name or ctx.disease_name):
        return "Chưa có ảnh lá được quét trong phiên này (hỏi đáp nông học tổng quát)."
    sev = f"{ctx.severity_percentage:.1f}%" if ctx.severity_percentage is not None else "Chưa đo"
    conf = f"{ctx.confidence * 100:.1f}%" if ctx.confidence is not None else "N/A"
    return (
        f"Cây trồng: {ctx.crop_name or 'Chưa rõ'} | "
        f"Bệnh chẩn đoán: {ctx.disease_vi or ctx.disease_name or 'Chưa rõ'} ({ctx.disease_name or ''}) | "
        f"Mức độ tổn thương lá (U-Net Severity): {sev} | "
        f"Độ tin cậy phân loại (SwinV2): {conf}"
    )


def get_sqlite_chat_history(session_id: str) -> SQLChatMessageHistory:
    """Lưu trữ lịch sử hội thoại bền vững trong SQLite bằng `SQLChatMessageHistory` của LangChain."""
    db_file = Path(settings.CHAT_HISTORY_DB_PATH)
    db_file.parent.mkdir(parents=True, exist_ok=True)
    connection_str = f"sqlite:///{db_file.as_posix()}"
    return SQLChatMessageHistory(
        session_id=session_id,
        connection=connection_str,
    )


# ==============================================================================
# 1. CHUỖI LCEL SINH PHÁC ĐỒ CÓ CẤU TRÚC (STRUCTURED OUTPUT RAG)
# ==============================================================================

TREATMENT_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """Bạn là chuyên gia Bảo vệ Thực vật và Nông học Việt Nam.
Dựa CHẶT CHẼ vào [Tài liệu chuyên môn] được truy xuất bên dưới và kết quả chẩn đoán từ mô hình Edge AI (Loài cây, Tên bệnh, Tỷ lệ tổn thương lá Severity %), hãy lập phác đồ điều trị chuẩn xác bằng tiếng Việt.

Quy tắc an toàn & đối chiếu pháp lý bắt buộc:
1. Nếu cây Khỏe mạnh (Healthy / Severity = 0%), trả về danh sách `chemical_treatments` rỗng `[]` và hướng dẫn chăm sóc duy trì.
2. Khi kết hợp tài liệu quốc tế (`US-CA` từ UC IPM hoặc `US-Extension` từ Crop Protection Network) với tài liệu trong nước (`VN` từ Khuyến nông / VAAS / Cục BVTV):
   - Khai thác nguồn quốc tế cho triệu chứng, sinh học mầm bệnh, biện pháp canh tác/sinh học (IPM) và nhóm hoạt chất gốc (FRAC).
   - Ưu tiên nguồn `VN` cho liều lượng thương phẩm và thời gian cách ly (PHI); nếu hoạt chất trích từ nguồn quốc tế, ghi chú rõ người trồng cần đối chiếu nhãn thuốc thuộc Danh mục thuốc BVTV được phép sử dụng tại Việt Nam.
3. Tuyệt đối không tự bịa hoạt chất hóa học nằm ngoài tài liệu truy xuất.
4. Điền đầy đủ `source_documents` kèm tên tài liệu và URL nguồn (nếu có).""",
        ),
        (
            "human",
            """Kết quả chẩn đoán từ Edge AI:
- Cây trồng: {crop_name}
- Bệnh nhận diện: {disease_name}
- Mức độ tổn thương diện tích lá (U-Net): {severity_percentage}% ({severity_level})
- Ghi chú canh tác/thời tiết: {user_notes}

[Tài liệu chuyên môn truy xuất qua Hybrid Search + FlashRank]:
{context}""",
        ),
    ]
)


def generate_treatment_plan(request: TreatmentRequest) -> TreatmentResponse:
    """
    Sinh phác đồ điều trị chuẩn `TreatmentResponse` thông qua chuỗi LCEL LangChain:
    `HybridFlashrankRetriever` -> `ChatPromptTemplate` -> `llm.with_structured_output(TreatmentResponse)`.
    """
    _ensure_knowledge_indexed()

    retriever = chroma_manager.get_retriever(
        top_k=3, crop_filter=request.crop_name
    )
    retrieval_query = (
        f"Phác đồ điều trị bệnh {request.disease_name} trên cây {request.crop_name} "
        f"mức độ tổn thương {request.severity_percentage}% {request.user_notes or ''}"
    ).strip()
    retrieved_docs = retriever.invoke(retrieval_query)
    context_text, doc_sources = _format_docs_with_sources(retrieved_docs)

    severity_level = _classify_severity_level(request.severity_percentage)
    llm = get_chat_model(temperature=0.1)
    structured_chain = TREATMENT_PROMPT | llm.with_structured_output(TreatmentResponse)

    result: TreatmentResponse = structured_chain.invoke(
        {
            "crop_name": request.crop_name,
            "disease_name": request.disease_name,
            "severity_percentage": request.severity_percentage,
            "severity_level": severity_level,
            "user_notes": request.user_notes or "Không có ghi chú thêm",
            "context": context_text,
        }
    )

    if doc_sources and not result.source_documents:
        result.source_documents = doc_sources
    elif doc_sources:
        # Đảm bảo giữ nguồn trích dẫn thực tế từ kho VectorDB
        merged_sources = list(dict.fromkeys(doc_sources + result.source_documents))
        result.source_documents = merged_sources[:4]

    return result


# ==============================================================================
# 2. CHUỖI CONVERSATIONAL RAG CHATBOT ĐA LƯỢT (HISTORY-AWARE + SQLITE MEMORY)
# ==============================================================================

QUERY_REWRITE_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """Bạn là bộ viết lại câu truy vấn tìm kiếm tài liệu nông học (Query Contextualizer).
Dựa trên [Ngữ cảnh chẩn đoán lá hiện tại], [Lịch sử trò chuyện] và [Câu hỏi mới], hãy viết lại thành MỘT câu truy vấn độc lập, ngắn gọn, chứa rõ tên cây trồng và tên bệnh (nếu có) để tìm kiếm trong Vector Database.
Chỉ trả về duy nhất câu truy vấn đã viết lại, không trả lời câu hỏi, không giải thích.""",
        ),
        MessagesPlaceholder(variable_name="chat_history"),
        (
            "human",
            "[Ngữ cảnh chẩn đoán lá hiện tại]: {diagnosis_summary}\n[Câu hỏi mới]: {question}",
        ),
    ]
)

CHATBOT_SYSTEM_PROMPT = """Bạn là Trợ lý Chuyên gia Nông học & Bảo vệ Thực vật của AgroScan AI.
Dữ liệu đầu vào:
- [Ngữ cảnh chẩn đoán Edge AI]: {diagnosis_summary}
- [Tài liệu chuyên môn]:
{context}

KHUÔN MẪU TRẢ LỜI BẮT BUỘC (ngắn gọn, dễ đọc trong khung chat hẹp):
1. KHÔNG chào hỏi xã giao ("Chào bạn..."), KHÔNG lặp lại toàn bộ kết quả chẩn đoán mà người dùng đã thấy trên màn hình. Đi thẳng vào câu trả lời ngay dòng đầu tiên.
2. Tổng độ dài tối đa **120 – 180 từ** (khoảng 6 – 10 dòng ngắn), trừ khi người dùng chủ động yêu cầu giải thích chi tiết.
3. Cấu trúc cố định gồm tối đa 3 phần ngắn:
   - **Trả lời nhanh:** 1 câu chốt trực tiếp trọng tâm câu hỏi.
   - **Hướng dẫn thực hiện:** Tối đa 3–4 gạch đầu dòng (`- `), mỗi gạch tối đa 1–2 câu ngắn, in đậm từ khóa quan trọng (hoạt chất, thời điểm phun, liều lượng, biện pháp sinh học).
   - **Lưu ý an toàn / PHI:** 1 dòng ngắn về thời gian cách ly (PHI) hoặc nhắc đối chiếu nhãn thuốc thuộc Danh mục thuốc BVTV được phép sử dụng tại Việt Nam (nếu hoạt chất lấy từ tài liệu quốc tế `US-CA`/`US-Extension`/`US-PNW`).

Nguyên tắc an toàn (Guardrails):
- Chỉ khuyến nghị hoạt chất, liều lượng và số ngày cách ly (PHI) có căn cứ trong [Tài liệu chuyên môn]; ưu tiên số liệu vùng `VN` nếu có.
- Tuyệt đối KHÔNG tự bịa tên thuốc hóa học hay số ngày cách ly; nếu tài liệu chưa nêu rõ, nói thẳng trong 1 câu ngắn và khuyên xem nhãn thuốc / hỏi cán bộ BVTV địa phương."""

CHATBOT_QA_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", CHATBOT_SYSTEM_PROMPT),
        MessagesPlaceholder(variable_name="chat_history"),
        ("human", "{question}"),
    ]
)


def _rewrite_standalone_query(
    question: str,
    history_messages: List[BaseMessage],
    diagnosis_summary: str,
    ctx: Optional[DiagnosisContext],
) -> str:
    """
    Tạo câu truy vấn độc lập tối ưu độ trễ:
    - Ở lượt 1 (chưa có lịch sử hội thoại): ghép trực tiếp ngữ cảnh cây + bệnh trong 0ms,
      loại bỏ hoàn toàn 1 lượt gọi LLM thừa.
    - Từ lượt 2 trở đi: gọi LLM siêu nhẹ (`max_tokens=96`, không thinking) để giải đại từ nối tiếp.
    """
    cleaned_q = question.strip()
    recent_history = history_messages[-4:]

    if not recent_history:
        if ctx and (ctx.crop_name or ctx.disease_vi or ctx.disease_name):
            disease_label = ctx.disease_vi or ctx.disease_name or ""
            crop_label = ctx.crop_name or ""
            prefix = " ".join(part for part in (crop_label, disease_label) if part).strip()
            if prefix and prefix.lower() not in cleaned_q.lower():
                return f"{prefix}: {cleaned_q}"
        return cleaned_q

    fast_rewrite_llm = get_chat_model(
        temperature=0.0,
        disable_thinking=True,
        max_tokens=96,
    )
    rewrite_chain = QUERY_REWRITE_PROMPT | fast_rewrite_llm | RunnableLambda(_extract_text)
    rewritten = rewrite_chain.invoke(
        {
            "chat_history": recent_history,
            "diagnosis_summary": diagnosis_summary,
            "question": cleaned_q,
        }
    ).strip()
    return rewritten or cleaned_q


def _prepare_conversational_context(
    request: ChatRequest,
) -> Tuple[RunnableWithMessageHistory, dict, str, List[str], str]:
    """Chuẩn bị truy vấn độc lập, tài liệu Reranked và `RunnableWithMessageHistory`."""
    _ensure_knowledge_indexed()

    llm = get_chat_model(temperature=0.2, disable_thinking=True, max_tokens=500)
    model_used = resolve_llm_model_name()
    diagnosis_summary = _format_diagnosis_context(request.diagnosis_context)

    history_store = get_sqlite_chat_history(request.session_id)
    existing_messages = history_store.messages

    rewritten_query = _rewrite_standalone_query(
        question=request.question,
        history_messages=existing_messages,
        diagnosis_summary=diagnosis_summary,
        ctx=request.diagnosis_context,
    )

    active_crop = (
        request.diagnosis_context.crop_name if request.diagnosis_context else None
    )
    retriever = chroma_manager.get_retriever(top_k=3, crop_filter=active_crop)
    docs = retriever.invoke(rewritten_query)
    context_text, sources = _format_docs_with_sources(docs)

    # Chuỗi hội thoại chuẩn LangChain có tự động đọc/ghi lịch sử vào SQLite
    qa_chain = CHATBOT_QA_PROMPT | llm
    conversational_chain = RunnableWithMessageHistory(
        qa_chain,
        get_sqlite_chat_history,
        input_messages_key="question",
        history_messages_key="chat_history",
    )

    chain_input = {
        "question": request.question,
        "diagnosis_summary": diagnosis_summary,
        "context": context_text,
    }
    return conversational_chain, chain_input, rewritten_query, sources, model_used


def chat_with_agronomist(request: ChatRequest) -> ChatResponse:
    """Thực thi lượt hỏi đáp Chatbot đa lượt (trả về JSON đầy đủ)."""
    conversational_chain, chain_input, rewritten_query, sources, model_used = (
        _prepare_conversational_context(request)
    )
    ai_msg = conversational_chain.invoke(
        chain_input,
        config={"configurable": {"session_id": request.session_id}},
    )
    answer_text = _extract_text(ai_msg).strip()

    return ChatResponse(
        session_id=request.session_id,
        answer=answer_text,
        rewritten_query=rewritten_query,
        source_documents=sources,
        model_used=model_used,
    )


def stream_chat_with_agronomist(request: ChatRequest) -> Generator[str, None, None]:
    """Stream từng token trả lời của Chatbot qua Server-Sent Events (SSE) & lưu lịch sử SQLite."""
    conversational_chain, chain_input, rewritten_query, sources, model_used = (
        _prepare_conversational_context(request)
    )

    meta_payload = json.dumps(
        {
            "type": "meta",
            "session_id": request.session_id,
            "rewritten_query": rewritten_query,
            "source_documents": sources,
            "model_used": model_used,
        },
        ensure_ascii=False,
    )
    yield f"data: {meta_payload}\n\n"

    for chunk in conversational_chain.stream(
        chain_input,
        config={"configurable": {"session_id": request.session_id}},
    ):
        token = _extract_text(chunk)
        if token:
            delta_payload = json.dumps(
                {"type": "token", "content": token}, ensure_ascii=False
            )
            yield f"data: {delta_payload}\n\n"

    yield f"data: {json.dumps({'type': 'done'}, ensure_ascii=False)}\n\n"


def get_chat_history_messages(session_id: str) -> ChatHistoryResponse:
    history = get_sqlite_chat_history(session_id)
    items: List[ChatMessageItem] = []
    for msg in history.messages:
        if isinstance(msg, HumanMessage):
            items.append(ChatMessageItem(role="user", content=_extract_text(msg)))
        elif isinstance(msg, AIMessage):
            items.append(ChatMessageItem(role="assistant", content=_extract_text(msg)))
    return ChatHistoryResponse(session_id=session_id, messages=items)


def clear_chat_history(session_id: str) -> None:
    history = get_sqlite_chat_history(session_id)
    history.clear()
