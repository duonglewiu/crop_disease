"""
Script kiểm tra toàn diện trạng thái hoạt động của cả 2 Hệ Quản Trị Cơ Sở Dữ Liệu:
1. SQLite Database (Offline CSDL - Checkpoint 3 / Tuần 4)
2. LangChain ChromaDB + Gemini Embeddings + Hybrid BM25 + FlashRank Reranker
"""

import os
import sqlite3
import sys
from dotenv import load_dotenv

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT_DIR, ".env"))
sys.path.insert(0, ROOT_DIR)
sys.path.insert(0, os.path.join(ROOT_DIR, "server"))

SQLITE_DB_PATH = os.path.join(ROOT_DIR, "data", "sqlite", "disease_treatments.db")


def verify_sqlite_db():
    print("=" * 68)
    print(" 1. KIỂM TRA CSDL SQLITE CỤC BỘ (OFFLINE DATABASE)")
    print("=" * 68)

    if not os.path.exists(SQLITE_DB_PATH):
        print(f"[!] Chưa tìm thấy file {SQLITE_DB_PATH}. Đang tự động khởi tạo...")
        from data.sqlite.init_sqlite import init_database

        init_database()

    conn = sqlite3.connect(SQLITE_DB_PATH)
    cursor = conn.cursor()

    cursor.execute("PRAGMA table_info(DiseaseTreatments);")
    columns = [col[1] for col in cursor.fetchall()]
    print(f"[+] Bảng 'DiseaseTreatments' tồn tại ({len(columns)} cột).")

    cursor.execute("SELECT COUNT(*) FROM DiseaseTreatments;")
    total = cursor.fetchone()[0]
    print(f"[+] Tổng số phác đồ điều trị tĩnh đang lưu: {total} bản ghi")

    cursor.execute(
        """
        SELECT vietnamese_name, chemical_treatment
        FROM DiseaseTreatments
        WHERE crop_name = ? AND disease_name = ?
        """,
        ("Tomato", "Tomato___Late_blight"),
    )
    sample = cursor.fetchone()
    assert sample is not None, "Không truy vấn được bản ghi mẫu SQLite!"
    print(f"[+] Bản ghi kiểm chứng: {sample[0]}")
    print("    => KẾT LUẬN SQLITE: HOẠT ĐỘNG CHUẨN 100%!\n")
    conn.close()


def verify_chromadb_langchain():
    print("=" * 68)
    print(" 2. KIỂM TRA LANGCHAIN CHROMADB + GEMINI EMBEDDINGS + FLASHRANK")
    print("=" * 68)

    from app.core.config import settings
    from app.rag.chroma_store import chroma_manager
    from ingest_knowledge import ingest_data

    count = chroma_manager.get_count()
    if count == 0:
        print("[!] Kho LangChain ChromaDB đang trống. Đang nạp dữ liệu bằng LangChain Splitter + Gemini Embedding...")
        ingest_data()
        count = chroma_manager.get_count()

    print(f"[+] Đường dẫn lưu trữ  : {chroma_manager.persist_directory}")
    print(f"[+] Bộ sưu tập         : {chroma_manager.collection_name}")
    print(f"[+] Embedding Model    : {settings.EMBEDDING_MODEL_NAME}")
    print(f"[+] Reranker Model     : {settings.RERANKER_MODEL_NAME} (ONNX Cross-Encoder)")
    print(f"[+] Tổng số Documents  : {count} chunks\n")

    test_queries = [
        "Cách trị bệnh sương mai mốc sương trên cây cà chua khi bệnh nặng",
        "Hoạt chất phòng trừ bệnh đốm vòng khoai tây Alternaria",
    ]
    for q in test_queries:
        results = chroma_manager.search_similar(q, n_results=2)
        print(f"    Query: \"{q}\"")
        assert len(results) > 0, f"Truy vấn '{q}' không trả về kết quả!"
        top_line = results[0]["content"].splitlines()[0]
        topic = results[0]["metadata"].get("disease_topic") or results[0]["metadata"].get("crop_group")
        print(f"    -> Top-1 Reranked: {top_line} [Metadata: {topic}]")

    print("\n    => KẾT LUẬN LANGCHAIN CHROMADB + HYBRID RERANKER: HOẠT ĐỘNG CHUẨN 100%!\n")


if __name__ == "__main__":
    verify_sqlite_db()
    verify_chromadb_langchain()
