from __future__ import annotations

from google import genai
from google.genai import types

from .base import LLMProvider


class GeminiProvider(LLMProvider):
    """Google GenAI (Gemini) API 프로바이더."""

    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite") -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY 환경 변수가 설정되어 있지 않습니다.")
        self.model = model
        self._client = genai.Client(api_key=api_key)

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
    ) -> str:
        response = self._client.models.generate_content(
            model=self.model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=temperature,
            ),
        )
        text = (response.text or "").strip()
        if not text:
            raise RuntimeError(f"Gemini API({self.model})로부터 빈 응답을 받았습니다.")
        return text

    def list_models(self) -> list[str]:
        models: list[str] = []
        for item in self._client.models.list():
            name = getattr(item, "name", "") or ""
            actions = getattr(item, "supported_actions", None)
            if actions and "generateContent" not in actions:
                continue
            if name:
                models.append(name.removeprefix("models/"))
        return sorted(set(models))
