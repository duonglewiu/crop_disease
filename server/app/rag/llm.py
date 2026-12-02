"""
Khởi tạo LLM & Embedding cho toàn bộ hệ thống RAG.

Cách dùng:
    llm = get_llm()                                  # dùng tham số mặc định trong .env
    llm = get_llm(temperature=0.0, max_tokens=96)    # ghi đè cho từng chain
"""

from typing import Optional

from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.core.config import settings

# Các model Gemini cũ đã ngừng cấp trên Google AI Studio -> đổi sang gemini-3.8-flash
DEPRECATED_GEMINI_MODELS = {
    "gemini-1.5-flash": "gemini-3.8-flash",
    "gemini-2.0-flash": "gemini-3.8-flash",
}

DEFAULT_OPENROUTER_EMBEDDING = "openai/text-embedding-3-small"
DEFAULT_OPENAI_EMBEDDING = "text-embedding-3-small"
DEFAULT_GEMINI_EMBEDDING = "models/gemini-embedding-001"


def get_provider() -> str:
    return (settings.LLM_PROVIDER or "google_gemini").lower().strip()


def get_model_name(provider_override: Optional[str] = None) -> str:
    provider = (provider_override or get_provider()).lower().strip()
    model = (settings.LLM_MODEL or "google/gemini-3.8-flash").strip()
    if provider == "google_gemini":
        if "/" in model:
            model = model.split("/", 1)[1]
        return DEPRECATED_GEMINI_MODELS.get(model, model)
    return model


def _require(key_value: str, key_name: str) -> str:
    if not key_value:
        raise ValueError(f"Thiếu {key_name} trong file .env")
    return key_value


# ==============================================================================
# LLM
# ==============================================================================

def get_llm(
    temperature: Optional[float] = None,
    max_tokens: Optional[int] = None,
    top_p: Optional[float] = None,
    provider_override: Optional[str] = None,
    disable_thinking: Optional[bool] = None,
) -> BaseChatModel:
    """
    Trả về Chat Model theo LLM_PROVIDER trong .env (hoặc provider_override khi fallback).
    """
    provider = (provider_override or get_provider()).lower().strip()
    model = get_model_name(provider)
    temperature = settings.CHAT_TEMPERATURE if temperature is None else temperature
    no_thinking = settings.LLM_DISABLE_THINKING if disable_thinking is None else disable_thinking

    if provider == "openrouter":
        kwargs: dict = {
            "model": model,
            "api_key": _require(settings.OPENROUTER_API_KEY, "OPENROUTER_API_KEY"),
            "base_url": settings.OPENROUTER_BASE_URL,
            "temperature": temperature,
            "timeout": 25,
            "max_retries": 1,
            "default_headers": {
                "HTTP-Referer": settings.OPENROUTER_SITE_URL,
                "X-Title": settings.OPENROUTER_APP_NAME,
            },
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if top_p is not None:
            kwargs["top_p"] = top_p
        # Chuẩn OpenRouter: reasoning.effort nhận "low" | "medium" | "high" ("none" gây lỗi 400 trên Gemini 3.x).
        # Đặt "low" giúp cắt giảm ~70-80% thời gian sinh reasoning tokens ngầm mà vẫn giữ chất lượng JSON.
        if no_thinking:
            if "gemini-2.5" in model:
                kwargs["extra_body"] = {"reasoning": {"effort": "none"}}
            elif "gemini-3" in model:
                kwargs["extra_body"] = {"reasoning": {"effort": "low"}}
        return ChatOpenAI(**kwargs)

    if provider == "openai":
        kwargs = {
            "model": model,
            "api_key": _require(settings.OPENAI_API_KEY, "OPENAI_API_KEY"),
            "temperature": temperature,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if top_p is not None:
            kwargs["top_p"] = top_p
        return ChatOpenAI(**kwargs)

    gemini_kwargs: dict = {
        "model": model,
        "google_api_key": _require(settings.GEMINI_API_KEY, "GEMINI_API_KEY"),
        "temperature": temperature,
        "timeout": 5,
        "max_retries": 1,
    }
    if max_tokens is not None:
        gemini_kwargs["max_output_tokens"] = max_tokens
    if top_p is not None:
        gemini_kwargs["top_p"] = top_p
    return ChatGoogleGenerativeAI(**gemini_kwargs)


# ==============================================================================
# EMBEDDING
# ==============================================================================

def get_embedding() -> Embeddings:
    """Trả về Embedding Model theo LLM_PROVIDER trong .env."""
    provider = get_provider()
    model = (settings.EMBEDDING_MODEL_NAME or "").strip()

    if provider == "openrouter":
        if not model or model.startswith("models/"):
            model = DEFAULT_OPENROUTER_EMBEDDING
        return OpenAIEmbeddings(
            model=model,
            api_key=_require(settings.OPENROUTER_API_KEY, "OPENROUTER_API_KEY"),
            base_url=settings.OPENROUTER_BASE_URL,
            check_embedding_ctx_length=False,
            default_headers={
                "HTTP-Referer": settings.OPENROUTER_SITE_URL,
                "X-Title": settings.OPENROUTER_APP_NAME,
            },
        )

    if provider == "openai":
        if "text-embedding" not in model:
            model = DEFAULT_OPENAI_EMBEDDING
        return OpenAIEmbeddings(
            model=model,
            api_key=_require(settings.OPENAI_API_KEY, "OPENAI_API_KEY"),
        )

    if not model.startswith("models/"):
        model = DEFAULT_GEMINI_EMBEDDING
    return GoogleGenerativeAIEmbeddings(
        model=model,
        google_api_key=_require(settings.GEMINI_API_KEY, "GEMINI_API_KEY"),
    )
