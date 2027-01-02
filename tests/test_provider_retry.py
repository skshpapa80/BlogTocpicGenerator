from __future__ import annotations

import io
import json
import os
import threading
import time
import unittest
from contextlib import redirect_stderr
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import openai
from google.genai import errors

from blog_generator.providers import gemini_provider, nvidia_provider
from blog_generator.providers.gemini_provider import GeminiProvider
from blog_generator.providers.nvidia_provider import NvidiaProvider

_GEMINI_OK = {"candidates": [{"content": {"role": "model", "parts": [{"text": "완성된 글"}]}, "finishReason": "STOP"}]}
_NVIDIA_OK = {
    "id": "test",
    "object": "chat.completion",
    "created": 0,
    "model": "test-model",
    "choices": [{"index": 0, "message": {"role": "assistant", "content": "완성된 글"}, "finish_reason": "stop"}],
}


class _RetryCases:
    """로컬 모의 서버로 실제 SDK의 시간 제한과 재시도 동작을 확인합니다."""

    label: str
    ok_body: dict
    max_attempts: int
    server_error: type[Exception]
    client_error: type[Exception]

    def _call(self, base_url: str, timeout_seconds: float) -> str:
        raise NotImplementedError

    def _generate(self, steps: list[int | str], timeout_seconds: float = 5.0) -> tuple[str | Exception, int]:
        """steps의 각 항목은 요청 순서별 HTTP 상태 코드이며, "hang"은 응답 지연입니다."""
        ok_body = self.ok_body
        requests: list[str] = []
        release = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                step = steps[min(len(requests), len(steps) - 1)]
                requests.append(self.path)
                if step == "hang":
                    release.wait(10)
                    return
                body = ok_body if step == 200 else {"error": {"code": step, "message": "test", "status": "TEST"}}
                payload = json.dumps(body).encode("utf-8")
                self.send_response(int(step))
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args: object) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.notices = io.StringIO()
        try:
            with redirect_stderr(self.notices):
                return self._call(f"http://127.0.0.1:{server.server_port}", timeout_seconds), len(requests)
        except Exception as exc:
            return exc, len(requests)
        finally:
            release.set()
            server.shutdown()
            server.server_close()
            thread.join()

    def test_retries_overload_then_succeeds(self) -> None:
        self.assertEqual(self._generate([503, 429, 200]), ("완성된 글", 3))
        first, second = self.notices.getvalue().splitlines()
        self.assertIn(f"[재시도] {self.label} 서버 오류(503)", first)
        self.assertIn("(2/3번째 시도)", first)
        self.assertIn(f"[재시도] {self.label} 사용량 한도 초과(429)", second)
        self.assertIn("(3/3번째 시도)", second)

    def test_gives_up_after_max_attempts(self) -> None:
        result, count = self._generate([503])
        self.assertIsInstance(result, self.server_error)
        self.assertEqual(count, self.max_attempts)

    def test_does_not_retry_invalid_request(self) -> None:
        result, count = self._generate([400])
        self.assertIsInstance(result, self.client_error)
        self.assertEqual(count, 1)
        self.assertEqual(self.notices.getvalue(), "")

    def test_times_out_and_retries(self) -> None:
        started = time.monotonic()
        self.assertEqual(self._generate(["hang", 200], timeout_seconds=0.5), ("완성된 글", 2))
        self.assertLess(time.monotonic() - started, 5)
        self.assertIn(f"{self.label} 응답 시간 초과", self.notices.getvalue())


class TestGeminiTimeoutAndRetry(_RetryCases, unittest.TestCase):
    label = "Gemini"
    ok_body = _GEMINI_OK
    max_attempts = gemini_provider.MAX_ATTEMPTS
    server_error = errors.ServerError
    client_error = errors.ClientError

    def _call(self, base_url: str, timeout_seconds: float) -> str:
        with (
            patch.dict(os.environ, {"GOOGLE_GEMINI_BASE_URL": base_url}),
            patch.object(gemini_provider, "REQUEST_TIMEOUT_MS", int(timeout_seconds * 1000)),
            patch.object(gemini_provider, "RETRY_INITIAL_DELAY", 0.01),
            patch.object(gemini_provider, "RETRY_MAX_DELAY", 0.02),
        ):
            return GeminiProvider(api_key="test-key", model="test-model").generate_text("sys", "user")


class TestNvidiaTimeoutAndRetry(_RetryCases, unittest.TestCase):
    label = "NVIDIA"
    ok_body = _NVIDIA_OK
    max_attempts = nvidia_provider.MAX_ATTEMPTS
    server_error = openai.InternalServerError
    client_error = openai.BadRequestError

    def _call(self, base_url: str, timeout_seconds: float) -> str:
        with patch.object(nvidia_provider, "REQUEST_TIMEOUT_SECONDS", timeout_seconds):
            provider = NvidiaProvider(api_key="test-key", model="test-model", base_url=f"{base_url}/v1")
            return provider.generate_text("sys", "user")


if __name__ == "__main__":
    unittest.main()
