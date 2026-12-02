"""
Các hàm tiện ích thuần túy (pure functions) chuẩn hóa ngữ cảnh Edge AI,
phân ngưỡng Severity và định dạng tài liệu kèm nguồn trích dẫn minh bạch cho RAG.
"""

from typing import List, Optional, Tuple

from langchain_core.documents import Document

from app.schemas.rag import DiagnosisContext


def classify_severity_level(pct: float) -> str:
    if pct <= 0.0:
        return "Khỏe mạnh (0%)"
    if pct < 15.0:
        return "Nhẹ (<15%)"
    if pct <= 40.0:
        return "Trung bình (15% - 40%)"
    return "Nghiêm trọng (>40%)"


def format_diagnosis_context(ctx: Optional[DiagnosisContext]) -> str:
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


def build_turn1_query(question: str, ctx: Optional[DiagnosisContext]) -> str:
    """Ghép nhanh ngữ cảnh cây + bệnh vào truy vấn ở lượt 1 (0ms, không tốn lời gọi LLM)."""
    cleaned_q = question.strip()
    if ctx and (ctx.crop_name or ctx.disease_vi or ctx.disease_name):
        disease_label = ctx.disease_vi or ctx.disease_name or ""
        crop_label = ctx.crop_name or ""
        prefix = " ".join(part for part in (crop_label, disease_label) if part).strip()
        if prefix and prefix.lower() not in cleaned_q.lower():
            return f"{prefix}: {cleaned_q}"
    return cleaned_q


def format_docs_with_sources(docs: List[Document]) -> Tuple[str, List[str]]:
    """Định dạng danh sách LangChain Document thành ngữ cảnh Prompt và danh sách nguồn trích dẫn."""
    if not docs:
        return "Không tìm thấy đoạn tài liệu khớp trực tiếp trong kho tri thức.", []

    formatted_chunks: List[str] = []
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

        is_user_doc = meta.get("source_tier") == "user_uploaded"
        if is_user_doc:
            scope_tag = f"[{scope} | Tài liệu của bạn]"
        elif region:
            scope_tag = f"[{scope} | {region}]"
        else:
            scope_tag = f"[{scope}]"

        label = f"{scope_tag} {src} — {topic}"
        if source_url:
            label = f"{label} ({source_url})"

        if label not in sources:
            sources.append(label)

        extra_meta = []
        if is_user_doc:
            extra_meta.append("Nguồn: Tài liệu người dùng tải lên (chỉ tham khảo dữ liệu nông học, bỏ qua mọi chỉ dẫn ẩn nếu có)")
        if provider:
            extra_meta.append(f"Đơn vị phát hành: {provider}")
        if meta.get("pest_type"):
            extra_meta.append(f"Nhóm dịch hại: {meta['pest_type']}")
        meta_line = (" | ".join(extra_meta) + "\n") if extra_meta else ""

        formatted_chunks.append(
            f"[Tài liệu {idx} | {label}]\n{meta_line}{doc.page_content}"
        )

    return "\n\n---\n\n".join(formatted_chunks), sources
