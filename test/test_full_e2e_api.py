"""
Kiểm thử tự động toàn diện luồng End-to-End 10 bước + LangChain RAG + Conversational Chatbot:
- Kịch bản 1: Ảnh lá bệnh rõ nét -> SwinV2 ONNX + U-Net + LangChain Structured Output RAG (`gemini-embedding-001` + `BM25` + `FlashRank` + `gemini-3.8-flash`).
- Kịch bản 2: Ảnh lá bị mờ rung tay -> Bị chặn tại Bước 2 bởi Laplacian Variance < 100.
- Kịch bản 3: Chế độ Offline -> Định tuyến Hybrid Router về SQLite cục bộ.
- Kịch bản 4: Hội thoại đa lượt Chatbot Nông học (`RunnableWithMessageHistory` + `SQLChatMessageHistory` + Query Rewriting).
"""

import io
import os
import sys
import uuid
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from PIL import Image, ImageDraw
from starlette.datastructures import UploadFile

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

SERVER_DIR = ROOT_DIR / "server"
sys.path.insert(0, str(ROOT_DIR))
sys.path.insert(0, str(SERVER_DIR))

os.environ["CHROMA_PERSIST_DIR"] = str(ROOT_DIR / "chroma_db")
os.environ["SQLITE_DB_PATH"] = str(ROOT_DIR / "data" / "sqlite" / "disease_treatments.db")

from app.api.v1.endpoints.diagnose import diagnose_leaf_image
from app.rag.chain import (
    chat_with_agronomist,
    clear_chat_history,
    get_chat_history_messages,
)
from app.schemas.rag import ChatRequest, DiagnosisContext


def create_sharp_diseased_leaf_png() -> bytes:
    """Tạo ảnh lá cây sắc nét (256x256) có gân lá và các đốm bệnh nâu/vàng."""
    img = Image.new("RGB", (256, 256), (25, 35, 28))
    draw = ImageDraw.Draw(img)

    draw.ellipse([32, 48, 224, 208], fill=(54, 138, 60), outline=(140, 235, 150), width=3)
    draw.line([(40, 128), (216, 128)], fill=(195, 245, 195), width=3)
    for x in range(65, 200, 25):
        draw.line([(x, 128), (x + 15, 78)], fill=(180, 240, 185), width=2)
        draw.line([(x, 128), (x + 15, 178)], fill=(180, 240, 185), width=2)

    arr = np.array(img, dtype=np.uint8)
    checker = (np.indices((256, 256)).sum(axis=0) % 2) * 35
    arr[:, :, 1] = np.clip(arr[:, :, 1].astype(np.int32) + checker - 15, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    draw = ImageDraw.Draw(img)

    lesions = [(95, 108, 22), (150, 138, 25), (128, 96, 16)]
    for cx, cy, r in lesions:
        draw.ellipse([cx - r - 4, cy - r - 4, cx + r + 4, cy + r + 4], fill=(215, 165, 38))
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(108, 42, 18), outline=(45, 15, 5), width=2)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def create_blurry_leaf_png() -> bytes:
    """Tạo ảnh lá bị mờ (tần số cao bằng 0 -> Laplacian Variance ~ 0)."""
    arr = np.zeros((256, 256, 3), dtype=np.uint8)
    arr[:, :, 0] = 65
    arr[:, :, 1] = 125
    arr[:, :, 2] = 65
    img = Image.fromarray(arr)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def run_e2e_tests():
    print("=" * 74, flush=True)
    print("🚀 BẮT ĐẦU KIỂM THỬ E2E TOÀN DIỆN (EDGE AI + LANGCHAIN RAG + CHATBOT)", flush=True)
    print("=" * 74, flush=True)

    # 1. Kịch bản 1: Ảnh rõ nét + LangChain Structured Output RAG thực tế
    sharp_bytes = create_sharp_diseased_leaf_png()
    upload1 = UploadFile(file=io.BytesIO(sharp_bytes), filename="sharp_potato_leaf.png")
    resp1 = diagnose_leaf_image(
        file=upload1,
        crop_filter="Potato",
        network_mode="hybrid",
        blur_threshold=100.0,
        user_notes="Mưa ẩm kéo dài tại Đà Lạt",
    )
    d1 = resp1.model_dump()
    print("\n[KỊCH BẢN 1] Ảnh rõ nét -> ONNX + LangChain Structured Output RAG:", flush=True)
    print(f"  - Status               : {d1['status']} ({d1['workflow_steps_completed']}/10 bước)", flush=True)
    print(f"  - Phân loại SwinV2+TTA : {d1['classification']['disease_vi']}", flush=True)
    print(f"  - Phân đoạn U-Net      : Severity = {d1['segmentation']['severity_percentage']}%", flush=True)
    print(f"  - Nguồn phác đồ chính  : {d1['active_treatment_source']}", flush=True)
    print(f"  - Nguồn VectorDB       : {d1['online_rag_treatment']['source_documents']}", flush=True)

    assert d1["status"] == "success"
    assert d1["workflow_steps_completed"] == 10
    assert d1["online_rag_treatment"] is not None
    assert len(d1["online_rag_treatment"]["immediate_actions"]) > 0

    # 2. Kịch bản 2: Ảnh mờ rung tay -> Bị từ chối tại Bước 2
    blurry_bytes = create_blurry_leaf_png()
    upload2 = UploadFile(file=io.BytesIO(blurry_bytes), filename="blurry_leaf.png")
    resp2 = diagnose_leaf_image(
        file=upload2,
        crop_filter="Potato",
        network_mode="hybrid",
        blur_threshold=100.0,
    )
    d2 = resp2.model_dump()
    print("\n[KỊCH BẢN 2] Ảnh mờ rung tay (Laplacian Blur Filter):", flush=True)
    print(f"  - Status               : {d2['status']} (Dừng ở bước {d2['workflow_steps_completed']}/10)", flush=True)
    assert d2["status"] == "rejected_blurry"
    assert d2["workflow_steps_completed"] == 2

    # 3. Kịch bản 3: Chế độ Offline SQLite
    upload3 = UploadFile(file=io.BytesIO(sharp_bytes), filename="sharp_tomato_leaf.png")
    resp3 = diagnose_leaf_image(
        file=upload3,
        crop_filter="Tomato",
        network_mode="offline",
        blur_threshold=100.0,
    )
    d3 = resp3.model_dump()
    print("\n[KỊCH BẢN 3] Chế độ Offline SQLite:", flush=True)
    print(f"  - Nguồn phác đồ        : {d3['active_treatment_source']}", flush=True)
    assert d3["status"] == "success"
    assert d3["offline_treatment"]["found"] is True
    assert d3["online_rag_treatment"] is None

    # 4. Kịch bản 4: Hội thoại đa lượt với LangChain Chatbot (Query Rewriting + SQLChatMessageHistory)
    session_id = f"e2e-chat-{uuid.uuid4().hex[:8]}"
    ctx = DiagnosisContext(
        crop_name="Potato",
        disease_name="Late blight",
        disease_vi="Bệnh mốc sương khoai tây",
        severity_percentage=28.4,
        confidence=0.94,
    )

    print("\n[KỊCH BẢN 4] Hội thoại đa lượt LangChain Chatbot + SQLite Memory:", flush=True)
    turn1 = chat_with_agronomist(
        ChatRequest(
            session_id=session_id,
            question="Thuốc hóa học nào đặc trị bệnh này trên khoai tây?",
            diagnosis_context=ctx,
        )
    )
    print(f"  - Lượt 1 Rewritten Query : {turn1.rewritten_query}", flush=True)
    print(f"  - Lượt 1 Trả lời         : {turn1.answer[:140]}...", flush=True)
    print(f"  - Lượt 1 Nguồn           : {turn1.source_documents}", flush=True)
    assert len(turn1.answer) > 20
    assert len(turn1.source_documents) > 0

    turn2 = chat_with_agronomist(
        ChatRequest(
            session_id=session_id,
            question="Thuốc đó có thời gian cách ly mấy ngày và kết hợp vi sinh nào?",
            diagnosis_context=ctx,
        )
    )
    print(f"  - Lượt 2 Rewritten Query : {turn2.rewritten_query}", flush=True)
    print(f"  - Lượt 2 Trả lời         : {turn2.answer[:140]}...", flush=True)
    assert len(turn2.answer) > 20

    saved_history = get_chat_history_messages(session_id)
    print(f"  - Số tin nhắn lưu SQLite : {len(saved_history.messages)} messages", flush=True)
    assert len(saved_history.messages) == 4

    clear_chat_history(session_id)
    assert len(get_chat_history_messages(session_id).messages) == 0

    print("\n" + "=" * 74, flush=True)
    print("✅ TẤT CẢ 4 KỊCH BẢN (EDGE AI + LANGCHAIN RAG + CHATBOT) ĐỀU PASS 100%!", flush=True)
    print("=" * 74, flush=True)


if __name__ == "__main__":
    run_e2e_tests()
