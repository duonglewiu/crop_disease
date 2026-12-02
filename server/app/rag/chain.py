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
import re
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

from langchain_community.chat_message_histories import SQLChatMessageHistory
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, trim_messages
from langchain_core.output_parsers import JsonOutputParser, StrOutputParser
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
from app.rag.llm import (
    get_chat_model,
    get_offline_chat_model,
    is_ollama_available,
    resolve_llm_model_name,
)
from app.rag.prompts import (
    CHATBOT_QA_PROMPT,
    OFFLINE_TREATMENT_PROMPT,
    QUERY_REWRITE_PROMPT,
    TREATMENT_PROMPT,
)
from app.schemas.rag import (
    BiologicalTreatment,
    ChatHistoryResponse,
    ChatMessageItem,
    ChatRequest,
    ChatResponse,
    ChemicalTreatment,
    TreatmentRequest,
    TreatmentResponse,
)

__all__ = [
    "chat_with_agronomist",
    "clear_chat_history",
    "generate_offline_treatment_plan",
    "generate_treatment_plan",
    "get_chat_history_messages",
    "get_chat_model",
    "is_ollama_available",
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


def build_treatment_chain(crop_filter: str, workspace_id: Optional[str] = None) -> Runnable:
    """Đồ thị LCEL hoàn chỉnh: Scoped Hybrid Retrieval -> Prompt -> Structured Output (json_schema tối ưu tốc độ)."""
    retriever = chroma_manager.get_retriever(
        top_k=3, crop_filter=crop_filter, workspace_id=workspace_id
    )
    provider = (settings.LLM_PROVIDER or "google_gemini").lower().strip()
    structured_kwargs = {"method": "json_schema"} if provider in ("openrouter", "openai") else {}
    structured_llm = get_chat_model(
        temperature=0.1,
        max_tokens=1600,
    ).with_structured_output(
        TreatmentResponse,
        **structured_kwargs,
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


def generate_treatment_plan(
    request: TreatmentRequest, workspace_id: Optional[str] = None
) -> TreatmentResponse:
    """Thực thi chuỗi LCEL sinh phác đồ JSON chuẩn `TreatmentResponse`."""
    _ensure_knowledge_indexed()

    retrieval_query = (
        f"Phác đồ điều trị bệnh {request.disease_name} trên cây {request.crop_name} "
        f"mức độ tổn thương {request.severity_percentage}% {request.user_notes or ''}"
    ).strip()

    output = build_treatment_chain(
        crop_filter=request.crop_name, workspace_id=workspace_id
    ).invoke(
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


def generate_offline_treatment_plan(
    request: TreatmentRequest,
    sqlite_record: Dict[str, Any],
) -> TreatmentResponse:
    """
    Giai đoạn 1 Offline Edge AI: Sinh phác đồ động cá nhân hóa theo Severity % & thời tiết
    bằng Local SLM (Ollama `qwen2.5:1.5b`) neo chặt trên bản ghi SQLite cục bộ (0% Internet).
    """
    severity_level = classify_severity_level(request.severity_percentage)
    phi_days = int(sqlite_record.get("pre_harvest_interval_days") or 0)
    pathogen_type = str(sqlite_record.get("pathogen_type") or "Unknown")
    is_healthy = (
        request.severity_percentage <= 0.0
        or pathogen_type.lower() == "healthy"
        or "healthy" in request.disease_name.lower()
    )

    offline_llm = get_offline_chat_model(
        temperature=0.15,
        max_tokens=420,
        json_mode=True,
    )
    offline_chain = OFFLINE_TREATMENT_PROMPT | offline_llm | JsonOutputParser()

    raw = offline_chain.invoke(
        {
            "crop_name": sqlite_record.get("crop_name") or request.crop_name,
            "disease_name": sqlite_record.get("disease_name") or request.disease_name,
            "disease_vi": sqlite_record.get("vietnamese_name")
            or sqlite_record.get("disease_vi")
            or request.disease_name,
            "severity_percentage": request.severity_percentage,
            "severity_level": severity_level,
            "user_notes": request.user_notes or "Không có ghi chú thời tiết bổ sung",
            "pathogen_type": pathogen_type,
            "phi_days": phi_days,
            "sqlite_immediate": sqlite_record.get("immediate_actions")
            or "Kiểm tra và cách ly lá bệnh.",
            "sqlite_chemical": sqlite_record.get("chemical_treatment")
            or "Không sử dụng thuốc hóa học.",
            "sqlite_biological": sqlite_record.get("biological_treatment")
            or "Áp dụng biện pháp sinh học tăng đề kháng.",
            "sqlite_preventive": sqlite_record.get("preventive_measures")
            or "Giữ vườn thông thoáng và thăm đồng định kỳ.",
        }
    )

    if not isinstance(raw, dict):
        raise ValueError("Ollama SLM không trả về JSON object hợp lệ.")

    # Chuẩn hóa an toàn & khóa PHI theo bản ghi SQLite chuẩn (chống ảo giác ở SLM 1.5B)
    raw_actions = raw.get("immediate_actions") or []
    immediate_actions = [str(a).strip() for a in raw_actions if str(a).strip()]
    if not immediate_actions:
        immediate_actions = [
            str(sqlite_record.get("immediate_actions") or "Theo dõi và vệ sinh tán lá.")
        ]

    chemical_treatments: List[ChemicalTreatment] = []
    if not is_healthy and phi_days > 0:
        for item in raw.get("chemical_treatments") or []:
            if isinstance(item, dict):
                active = str(item.get("active_ingredient") or "").strip()
                prod = str(item.get("product_name") or active).strip()
                dosage = str(item.get("dosage") or sqlite_record.get("chemical_treatment") or "").strip()
                raw_phi = item.get("pre_harvest_interval_days")
                phi_match = re.search(r"\d+", str(raw_phi)) if raw_phi is not None else None
                parsed_phi = int(phi_match.group()) if phi_match else phi_days
                if active or prod:
                    chemical_treatments.append(
                        ChemicalTreatment(
                            active_ingredient=active or prod,
                            product_name=prod or active,
                            dosage=dosage or "Theo hướng dẫn trên nhãn sản phẩm.",
                            pre_harvest_interval_days=max(parsed_phi, phi_days),
                        )
                    )
        if not chemical_treatments and sqlite_record.get("chemical_treatment"):
            chemical_treatments.append(
                ChemicalTreatment(
                    active_ingredient="Theo phác đồ chuẩn SQLite",
                    product_name="Thuốc BVTV khuyến nghị (SQLite Offline)",
                    dosage=str(sqlite_record["chemical_treatment"]),
                    pre_harvest_interval_days=phi_days,
                )
            )

    bio_treatments: List[BiologicalTreatment] = []
    for item in raw.get("biological_treatments") or []:
        if isinstance(item, dict):
            method = str(item.get("method") or "Biện pháp sinh học").strip()
            desc = str(item.get("description") or "").strip()
            if desc:
                bio_treatments.append(BiologicalTreatment(method=method, description=desc))
        elif isinstance(item, str) and item.strip():
            bio_treatments.append(
                BiologicalTreatment(method="Biện pháp sinh học", description=item.strip())
            )
    if not bio_treatments:
        bio_treatments.append(
            BiologicalTreatment(
                method="Biện pháp sinh học (SQLite)",
                description=str(
                    sqlite_record.get("biological_treatment")
                    or "Phun chế phẩm Trichoderma / Bacillus subtilis."
                ),
            )
        )

    raw_prev = raw.get("prevention_guidelines") or []
    prevention_guidelines = [str(p).strip() for p in raw_prev if str(p).strip()]
    if not prevention_guidelines:
        prevention_guidelines = [
            str(
                sqlite_record.get("preventive_measures")
                or "Giữ thông thoáng vườn và luân canh cây trồng."
            )
        ]

    disease_key = sqlite_record.get("disease_name") or request.disease_name
    return TreatmentResponse(
        crop_name=str(raw.get("crop_name") or request.crop_name),
        disease_name=str(
            raw.get("disease_name")
            or sqlite_record.get("vietnamese_name")
            or request.disease_name
        ),
        severity_level=severity_level,
        immediate_actions=immediate_actions[:4],
        chemical_treatments=chemical_treatments[:3],
        biological_treatments=bio_treatments[:3],
        prevention_guidelines=prevention_guidelines[:4],
        source_documents=[
            f"[Offline SLM | {settings.OLLAMA_MODEL}] SQLite ({disease_key}) — Cá nhân hóa theo Severity {request.severity_percentage:.1f}%"
        ],
    )


# ==============================================================================
# 2. CHUỖI LCEL CONVERSATIONAL RAG CHATBOT ĐA LƯỢT (INVOKE & SSE STREAM)
# ==============================================================================


def build_contextual_retrieval_chain(
    crop_filter: str | None, workspace_id: Optional[str] = None
) -> Runnable:
    """
    Chuỗi LCEL rẽ nhánh viết lại truy vấn + truy xuất phân vùng:
    - Nếu có lịch sử hội thoại -> chạy `QUERY_REWRITE_PROMPT | fast_llm | StrOutputParser()`
    - Nếu lượt đầu -> ghép ngữ cảnh 0ms qua `build_turn1_query`
    Sau đó chuyển tiếp truy vấn vào `HybridFlashrankRetriever` và trích xuất `(context, sources)`.
    """
    retriever = chroma_manager.get_retriever(
        top_k=3, crop_filter=crop_filter, workspace_id=workspace_id
    )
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


def _prepare_chat_state(
    request: ChatRequest, workspace_id: Optional[str] = None
) -> Dict[str, Any]:
    _ensure_knowledge_indexed()
    history_store = get_sqlite_chat_history(request.session_id)
    trimmed_history = _trim_recent_history(history_store.messages, max_messages=4)
    active_crop = (
        request.diagnosis_context.crop_name if request.diagnosis_context else None
    )

    retrieval_state = build_contextual_retrieval_chain(
        crop_filter=active_crop, workspace_id=workspace_id
    ).invoke(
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


def chat_with_agronomist(
    request: ChatRequest, workspace_id: Optional[str] = None
) -> ChatResponse:
    """Thực thi lượt hỏi đáp Chatbot đa lượt (trả về JSON đầy đủ) và lưu lịch sử SQLite."""
    state = _prepare_chat_state(request, workspace_id=workspace_id)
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


def stream_chat_with_agronomist(
    request: ChatRequest, workspace_id: Optional[str] = None
) -> Generator[str, None, None]:
    """Stream từng token trả lời qua SSE bằng `StrOutputParser()` và lưu lịch sử SQLite."""
    state = _prepare_chat_state(request, workspace_id=workspace_id)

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
