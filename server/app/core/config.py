import tempfile
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Tự động nạp file .env ở thư mục gốc dự án hoặc thư mục hiện tại
_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
_ENV_FILE = str(_ROOT_ENV) if _ROOT_ENV.exists() else ".env"


class Settings(BaseSettings):
    # ------------------------------------------------------------------
    # 1. FastAPI Server
    # ------------------------------------------------------------------
    PROJECT_NAME: str = "Crop Disease LangChain RAG & Chatbot Service"
    API_V1_STR: str = "/api/v1"
    SERVER_HOST: str = "0.0.0.0"
    SERVER_PORT: int = 8000
    DEBUG: bool = True

    # ------------------------------------------------------------------
    # 2. Vector DB & Retrieval
    # ------------------------------------------------------------------
    CHROMA_PERSIST_DIR: str = "./chroma_db"
    CHROMA_COLLECTION_NAME: str = "crop_disease_langchain_v2"
    EMBEDDING_MODEL_NAME: str = "models/gemini-embedding-001"
    RERANKER_MODEL_NAME: str = "ms-marco-MultiBERT-L-12"

    RETRIEVER_TOP_K: int = 3  # Số đoạn tài liệu đưa vào prompt sau khi Rerank

    # ------------------------------------------------------------------
    # 3. LLM Provider
    # ------------------------------------------------------------------
    LLM_PROVIDER: str = "openrouter"  # openrouter | google_gemini | openai
    LLM_MODEL: str = "google/gemini-3.8-flash"
    GEMINI_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_SITE_URL: str = "https://github.com/duonglewiu/crop_disease"
    OPENROUTER_APP_NAME: str = "AgroScan AI - Crop Disease Edge AI"

    # ------------------------------------------------------------------
    # 4. Tham số điều khiển LLM (chỉnh trong .env, không cần sửa code)
    #    temperature: 0.0 = chắc chắn/lặp lại được, 1.0 = sáng tạo hơn
    # ------------------------------------------------------------------
    TREATMENT_TEMPERATURE: float = 0.1  # Sinh phác đồ JSON -> cần chính xác
    TREATMENT_MAX_TOKENS: int = 2048

    CHAT_TEMPERATURE: float = 0.3       # Trả lời chatbot -> tự nhiên hơn một chút
    CHAT_MAX_TOKENS: int = 500

    REWRITE_TEMPERATURE: float = 0.0    # Viết lại câu hỏi -> luôn ổn định
    REWRITE_MAX_TOKENS: int = 96

    LLM_TOP_P: float = 0.95
    LLM_DISABLE_THINKING: bool = True   # Tắt reasoning tokens của Gemini 2.5/3 cho nhanh

    # ------------------------------------------------------------------
    # 5. Lịch sử hội thoại Chatbot (SQLChatMessageHistory)
    # ------------------------------------------------------------------
    CHAT_HISTORY_DB_PATH: str = str(Path(tempfile.gettempdir()) / "crop_disease_chat_history.db")
    CHAT_HISTORY_WINDOW: int = 4  # Số tin nhắn gần nhất dùng để viết lại câu hỏi

    # ------------------------------------------------------------------
    # 6. Edge AI Models (ONNX)
    # ------------------------------------------------------------------
    # auto    = Tự động nhận diện (logits ngoài [0,1] -> mask vết bệnh thật; [0,1] -> pseudo-mask cũ)
    # disease = U-Net train trên Ground-Truth mask (pixel 1 = vết bệnh)
    # healthy = U-Net train trên Pseudo-mask      (pixel 1 = mô lá khỏe)
    UNET_MASK_MODE: str = "disease"
    UNET_THRESHOLD: float = 0.5

    model_config = SettingsConfigDict(
        case_sensitive=True,
        env_file=_ENV_FILE,
        extra="ignore",
    )


settings = Settings()
