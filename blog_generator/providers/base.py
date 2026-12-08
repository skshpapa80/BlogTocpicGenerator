from __future__ import annotations

from abc import ABC, abstractmethod


class LLMProvider(ABC):
    """블로그 글감 및 본문 생성을 위한 LLM 프로바이더 추상 기반 클래스."""

    name: str
    model: str

    @abstractmethod
    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
    ) -> str:
        """시스템 프롬프트와 유저 프롬프트를 전달하고 생성된 텍스트를 반환합니다."""

    @abstractmethod
    def list_models(self) -> list[str]:
        """현재 API에서 사용 가능한 모델 ID 목록을 반환합니다."""
