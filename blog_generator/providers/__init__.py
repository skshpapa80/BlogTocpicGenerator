from __future__ import annotations

from ..config import Settings
from .base import LLMProvider
from .gemini_provider import GeminiProvider
from .nvidia_provider import NvidiaProvider

SUPPORTED_PROVIDERS = ("gemini", "nvidia")

_NON_TEXT_GEN_MODEL_KEYWORDS = (
    "guard",
    "safety",
    "reward",
    "embed",
    "rerank",
    "topic-control",
    "shield",
    "parse",
    "ocr",
    "deplot",
    "whisper",
    "parakeet",
    "canary",
    "riva",
    "flux",
    "sdxl",
    "stable-diffusion",
    "cosmos",
    "trellis",
    "bge-",
)


def is_text_generation_model(model_id: str) -> bool:
    """가드레일, 임베딩, 음성, 이미지 등 본문 생성에 쓰지 않는 모델을 걸러냅니다."""
    lowered = model_id.lower()
    return not any(keyword in lowered for keyword in _NON_TEXT_GEN_MODEL_KEYWORDS)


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
    "is_text_generation_model",
]
