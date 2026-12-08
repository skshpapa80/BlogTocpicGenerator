from __future__ import annotations

from ..config import Settings
from .base import LLMProvider
from .gemini_provider import GeminiProvider
from .nvidia_provider import NvidiaProvider

SUPPORTED_PROVIDERS = ("gemini", "nvidia")


def create_provider(
    provider_name: str,
    settings: Settings,
    model_override: str | None = None,
) -> LLMProvider:
    """프로바이더 이름에 따라 LLMProvider 인스턴스를 생성합니다."""
    normalized = provider_name.strip().lower()
    if normalized == "gemini":
        return GeminiProvider(
            api_key=settings.gemini_api_key or "",
            model=model_override or settings.gemini_model,
        )
    if normalized == "nvidia":
        return NvidiaProvider(
            api_key=settings.nvidia_api_key or "",
            model=model_override or settings.nvidia_model,
            base_url=settings.nvidia_base_url,
        )
    raise ValueError(
        f"지원하지 않는 프로바이더입니다: {provider_name}. "
        f"지원 목록: {', '.join(SUPPORTED_PROVIDERS)}"
    )


__all__ = [
    "LLMProvider",
    "GeminiProvider",
    "NvidiaProvider",
    "SUPPORTED_PROVIDERS",
    "create_provider",
]
