from __future__ import annotations

from google import genai
from google.genai import types

from .base import LLMProvider
from .retry_notice import show_retry_notice

REQUEST_TIMEOUT_MS = 120_000  # 시도 1회당 제한 시간
MAX_ATTEMPTS = 3  # 첫 요청 포함
RETRY_INITIAL_DELAY = 5.0  # 초 단위, 재시도마다 2배로 증가
RETRY_MAX_DELAY = 30.0
_SDK_LOGGER = "google_genai._api_client"


class GeminiProvider(LLMProvider):
    """Google GenAI (Gemini) API 프로바이더."""

    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite") -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY 환경 변수가 설정되어 있지 않습니다.")
        self.model = model
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=REQUEST_TIMEOUT_MS,
                # 시간 초과, 연결 실패, 408/429/5xx 응답일 때만 SDK가 재시도합니다.
                retry_options=types.HttpRetryOptions(
                    attempts=MAX_ATTEMPTS,
                    initial_delay=RETRY_INITIAL_DELAY,
                    max_delay=RETRY_MAX_DELAY,
                ),
            ),
        )

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
    ) -> str:
        with show_retry_notice(_SDK_LOGGER, "Gemini", MAX_ATTEMPTS):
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
        with show_retry_notice(_SDK_LOGGER, "Gemini", MAX_ATTEMPTS):
            items = list(self._client.models.list())
        for item in items:
            name = getattr(item, "name", "") or ""
            actions = getattr(item, "supported_actions", None)
            if actions and "generateContent" not in actions:
                continue
            if name:
                models.append(name.removeprefix("models/"))
        return sorted(set(models))
