"""
Factory khởi tạo LangChain BaseChatModel và Embeddings thống nhất cho đa nhà cung cấp
(OpenRouter, OpenAI, Google Gemini).
"""

from typing import Optional
import urllib.request

import httpx

from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.core.config import settings

# Ánh xạ tự động các mã model Gemini cũ đã ngừng cấp trên Google AI Studio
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
    """Khởi tạo LangChain BaseChatModel tối ưu độ trễ theo nhà cung cấp đang cấu hình."""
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
        if disable_thinking:
            if "gemini-2.5" in model_name:
                kwargs["extra_body"] = {"reasoning": {"effort": "none"}}
            elif "gemini-3" in model_name:
                kwargs["extra_body"] = {"reasoning": {"effort": "minimal", "exclude": True}}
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


def is_ollama_available(timeout: float = 1.2) -> bool:
    """Kiểm tra nhanh dịch vụ Ollama cục bộ đang chạy (bỏ qua system proxy cho 127.0.0.1)."""
    if not settings.OFFLINE_LLM_ENABLED:
        return False
    models_url = f"{settings.OLLAMA_BASE_URL.rstrip('/')}/models"
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(models_url, method="GET")
        with opener.open(req, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def get_offline_chat_model(
    temperature: float = 0.15,
    max_tokens: Optional[int] = 420,
    json_mode: bool = False,
) -> BaseChatModel:
    """Khởi tạo LangChain ChatOpenAI kết nối trực tiếp Ollama Local SLM (100% Offline, bỏ qua HTTP_PROXY cho 127.0.0.1)."""
    kwargs: dict = {
        "model": settings.OLLAMA_MODEL,
        "api_key": "ollama",
        "base_url": settings.OLLAMA_BASE_URL,
        "temperature": temperature,
        "timeout": settings.OLLAMA_TIMEOUT_SECONDS,
        "max_retries": 0,
        "http_client": httpx.Client(trust_env=False, timeout=settings.OLLAMA_TIMEOUT_SECONDS),
        "extra_body": {"options": {"num_ctx": 2048}},
    }
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    if json_mode:
        kwargs["model_kwargs"] = {"response_format": {"type": "json_object"}}
    return ChatOpenAI(**kwargs)


def build_langchain_embeddings() -> Embeddings:
    """Khởi tạo Embedding Model chính thức qua LangChain (OpenRouter / OpenAI / Google Gemini)."""
    provider = (settings.LLM_PROVIDER or "google_gemini").lower().strip()

    if provider == "openrouter":
        if not settings.OPENROUTER_API_KEY:
            raise ValueError(
                "Thiếu OPENROUTER_API_KEY trong cấu hình môi trường cho OpenRouter Embeddings."
            )
        emb_model = (settings.EMBEDDING_MODEL_NAME or "openai/text-embedding-3-small").strip()
        if emb_model.startswith("models/"):
            emb_model = "openai/text-embedding-3-small"
        return OpenAIEmbeddings(
            model=emb_model,
            api_key=settings.OPENROUTER_API_KEY,
            base_url=settings.OPENROUTER_BASE_URL,
            check_embedding_ctx_length=False,
            default_headers={
                "HTTP-Referer": settings.OPENROUTER_SITE_URL,
                "X-Title": settings.OPENROUTER_APP_NAME,
            },
        )

    if provider == "openai":
        if not settings.OPENAI_API_KEY:
            raise ValueError(
                "Thiếu OPENAI_API_KEY trong cấu hình môi trường cho OpenAIEmbeddings."
            )
        emb_model = (
            settings.EMBEDDING_MODEL_NAME
            if "text-embedding" in settings.EMBEDDING_MODEL_NAME
            else "text-embedding-3-small"
        )
        return OpenAIEmbeddings(
            model=emb_model,
            api_key=settings.OPENAI_API_KEY,
        )

    if not settings.GEMINI_API_KEY:
        raise ValueError(
            "Thiếu GEMINI_API_KEY trong cấu hình môi trường cho GoogleGenerativeAIEmbeddings."
        )
    emb_model = settings.EMBEDDING_MODEL_NAME
    if not emb_model.startswith("models/"):
        emb_model = "models/gemini-embedding-001"
    return GoogleGenerativeAIEmbeddings(
        model=emb_model,
        google_api_key=settings.GEMINI_API_KEY,
    )
