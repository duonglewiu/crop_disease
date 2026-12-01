"""
Factory khởi tạo LangChain BaseChatModel thống nhất cho đa nhà cung cấp
(OpenRouter, OpenAI, Google Gemini).
"""

from typing import Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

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
