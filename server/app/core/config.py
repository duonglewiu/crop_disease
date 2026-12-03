import os
import tempfile
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# Tự động nạp file .env ở thư mục gốc dự án hoặc thư mục hiện tại
_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
_ENV_FILE = str(_ROOT_ENV) if _ROOT_ENV.exists() else ".env"


class Settings(BaseSettings):
    PROJECT_NAME: str = "Crop Disease LangChain RAG & Chatbot Service"
    API_V1_STR: str = "/api/v1"
    SERVER_HOST: str = "0.0.0.0"
    SERVER_PORT: int = 8000
    DEBUG: bool = True

    # Vector DB & LangChain Retrieval
    CHROMA_PERSIST_DIR: str = os.getenv("CHROMA_PERSIST_DIR", "./chroma_db")
    CHROMA_COLLECTION_NAME: str = os.getenv(
        "CHROMA_COLLECTION_NAME", "crop_disease_langchain_v2"
    )
    EMBEDDING_MODEL_NAME: str = os.getenv(
        "EMBEDDING_MODEL_NAME", "models/gemini-embedding-001"
    )
    RERANKER_MODEL_NAME: str = os.getenv(
        "RERANKER_MODEL_NAME", "ms-marco-MultiBERT-L-12"
    )

    # LLM & Conversational Chatbot
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "google_gemini")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    OPENROUTER_API_KEY: str = os.getenv("OPENROUTER_API_KEY", "")
    OPENROUTER_BASE_URL: str = os.getenv(
        "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
    )
    OPENROUTER_SITE_URL: str = os.getenv(
        "OPENROUTER_SITE_URL", "https://github.com/duonglewiu/crop_disease"
    )
    OPENROUTER_APP_NAME: str = os.getenv(
        "OPENROUTER_APP_NAME", "AgroScan AI - Crop Disease Edge AI"
    )
    LLM_MODEL: str = os.getenv("LLM_MODEL", "gemini-3.8-flash")

    # Local Edge SLM (Ollama Offline - không cần Internet)
    OFFLINE_LLM_ENABLED: bool = (
        os.getenv("OFFLINE_LLM_ENABLED", "true").strip().lower() in ("1", "true", "yes")
    )
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b")
    OLLAMA_TIMEOUT_SECONDS: float = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "90.0"))

    # Kho tài liệu người dùng tải lên tách biệt (Dual-Collection RAG)
    USER_CHROMA_COLLECTION_NAME: str = os.getenv(
        "USER_CHROMA_COLLECTION_NAME", "crop_disease_user_uploads_v1"
    )
    USER_UPLOADS_DIR: str = os.getenv("USER_UPLOADS_DIR", "./data/user_uploads")
    USER_MAX_UPLOAD_MB: int = int(os.getenv("USER_MAX_UPLOAD_MB", "20"))
    USER_MAX_PDF_PAGES: int = int(os.getenv("USER_MAX_PDF_PAGES", "100"))

    # Quản lý người dùng & Xác thực JWT (SQLite Users + bcrypt + RBAC)
    JWT_SECRET_KEY: str = os.getenv(
        "JWT_SECRET_KEY", "agroscan-edge-ai-dev-secret-change-in-prod-2026"
    )
    JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256")
    JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))
    DEFAULT_USER_MAX_STORAGE_MB: int = int(os.getenv("DEFAULT_USER_MAX_STORAGE_MB", "50"))
    DEFAULT_USER_MAX_FILES: int = int(os.getenv("DEFAULT_USER_MAX_FILES", "10"))
    DEFAULT_ADMIN_EMAIL: str = os.getenv("DEFAULT_ADMIN_EMAIL", "admin@agroscan.ai")
    DEFAULT_ADMIN_PASSWORD: str = os.getenv("DEFAULT_ADMIN_PASSWORD", "admin123")

    # Edge AI Vision Models (SwinV2 38 lớp + U-Net EfficientNet-B0)
    # auto    = Tự động nhận diện (logits ngoài [0,1] -> mask vết bệnh thật; [0,1] -> pseudo-mask cũ)
    # disease = U-Net train trên Ground-Truth mask (pixel 1 = vết bệnh)
    # healthy = U-Net train trên Pseudo-mask (pixel 1 = mô lá khỏe)
    UNET_MASK_MODE: str = os.getenv("UNET_MASK_MODE", "auto")
    UNET_THRESHOLD: float = float(os.getenv("UNET_THRESHOLD", "0.5"))

    # SQLite lưu lịch sử hội thoại Chatbot (SQLChatMessageHistory)
    CHAT_HISTORY_DB_PATH: str = os.getenv(
        "CHAT_HISTORY_DB_PATH",
        str(Path(tempfile.gettempdir()) / "crop_disease_chat_history.db"),
    )

    model_config = SettingsConfigDict(
        case_sensitive=True,
        env_file=_ENV_FILE,
        extra="ignore",
    )


settings = Settings()
