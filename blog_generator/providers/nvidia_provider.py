from __future__ import annotations

import re

from openai import OpenAI, Timeout

from .base import LLMProvider
from .retry_notice import show_retry_notice

MAX_OUTPUT_TOKENS = 16_384  # 추론 모델은 추론 과정도 이 한도에 포함됩니다.
REQUEST_TIMEOUT_SECONDS = 300.0  # 시도 1회당 제한 시간
CONNECT_TIMEOUT_SECONDS = 10.0
MAX_ATTEMPTS = 3  # 첫 요청 포함
_SDK_LOGGER = "openai._base_client"

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL)


class NvidiaProvider(LLMProvider):
    """Build NVIDIA (NVIDIA NIM) OpenAI 호환 API 프로바이더."""

    name = "nvidia"

    def __init__(
        self,
        api_key: str,
        model: str = "nvidia/nemotron-3.5-lightning-30b-a3b",
        base_url: str = "https://integrate.api.nvidia.com/v1",
    ) -> None:
        if not api_key:
            raise ValueError("NVIDIA_API_KEY 환경 변수가 설정되어 있지 않습니다.")
        self.model = model
        self._client = OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=Timeout(REQUEST_TIMEOUT_SECONDS, connect=CONNECT_TIMEOUT_SECONDS),
            # 시간 초과, 연결 실패, 408/409/429/5xx 응답일 때만 SDK가 재시도합니다.
            max_retries=MAX_ATTEMPTS - 1,
        )

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
    ) -> str:
        with show_retry_notice(_SDK_LOGGER, "NVIDIA", MAX_ATTEMPTS):
            completion = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                max_tokens=MAX_OUTPUT_TOKENS,
                stream=False,
            )
        choice = completion.choices[0]
        if choice.finish_reason == "length":
            raise RuntimeError(
                f"NVIDIA API({self.model}) 응답이 토큰 한도에 걸려 중간에 잘렸습니다. "
                "글 분량을 줄이거나 다른 모델을 사용해 주세요."
            )
        content = (choice.message.content or "").strip()
        # 추론 모델(예: DeepSeek R1 등)이 <think> 태그를 포함하는 경우 본문만 정제
        content = _THINK_BLOCK_RE.sub("", content).strip()
        if not content:
            raise RuntimeError(f"NVIDIA API({self.model})로부터 빈 응답을 받았습니다.")
        return content

    def list_models(self) -> list[str]:
        with show_retry_notice(_SDK_LOGGER, "NVIDIA", MAX_ATTEMPTS):
            response = self._client.models.list()
        models = [item.id for item in response.data if getattr(item, "id", None)]
        return sorted(set(models))
