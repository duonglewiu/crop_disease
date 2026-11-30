# Base image Python 3.11 slim để image tối ưu dung lượng và tốc độ
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

# Tải sẵn mô hình Cross-Encoder Reranker ONNX (ms-marco-MultiBERT-L-12) vào image để chạy tức thì
RUN python -c "from flashrank import Ranker; Ranker(model_name='ms-marco-MultiBERT-L-12')"

COPY app /app/app
COPY ingest_knowledge.py test_rag_api.py /app/

# Kiểm tra import toàn bộ ứng dụng ngay lúc build để ngăn lỗi thiếu thư viện runtime
RUN python -c "import app.main; print('FastAPI + LangChain imports OK')"

RUN mkdir -p /app/chroma_db /app/knowledge_base

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
