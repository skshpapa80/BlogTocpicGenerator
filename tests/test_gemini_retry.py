from __future__ import annotations

import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from google.genai import errors

from blog_generator.providers import gemini_provider
from blog_generator.providers.gemini_provider import GeminiProvider

_OK_BODY = {"candidates": [{"content": {"role": "model", "parts": [{"text": "완성된 글"}]}, "finishReason": "STOP"}]}


class TestGeminiTimeoutAndRetry(unittest.TestCase):
    """로컬 모의 서버로 실제 SDK의 시간 제한과 재시도 동작을 확인합니다."""

    def _generate(self, steps: list[int | str], timeout_ms: int = 5_000) -> tuple[str | Exception, int]:
        """steps의 각 항목은 요청 순서별 HTTP 상태 코드이며, "hang"은 응답 지연입니다."""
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
                body = _OK_BODY if step == 200 else {"error": {"code": step, "message": "test", "status": "TEST"}}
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
        try:
            with (
                patch.dict(os.environ, {"GOOGLE_GEMINI_BASE_URL": f"http://127.0.0.1:{server.server_port}"}),
                patch.object(gemini_provider, "REQUEST_TIMEOUT_MS", timeout_ms),
                patch.object(gemini_provider, "RETRY_INITIAL_DELAY", 0.01),
                patch.object(gemini_provider, "RETRY_MAX_DELAY", 0.02),
            ):
                provider = GeminiProvider(api_key="test-key", model="test-model")
                try:
                    return provider.generate_text("sys", "user"), len(requests)
                except Exception as exc:
                    return exc, len(requests)
        finally:
            release.set()
            server.shutdown()
            server.server_close()
            thread.join()

    def test_retries_overload_then_succeeds(self) -> None:
        self.assertEqual(self._generate([503, 429, 200]), ("완성된 글", 3))

    def test_gives_up_after_max_attempts(self) -> None:
        result, count = self._generate([503])
        self.assertIsInstance(result, errors.ServerError)
        self.assertEqual(count, gemini_provider.MAX_ATTEMPTS)

    def test_does_not_retry_invalid_request(self) -> None:
        result, count = self._generate([400])
        self.assertIsInstance(result, errors.ClientError)
        self.assertEqual(count, 1)

    def test_times_out_and_retries(self) -> None:
        started = time.monotonic()
        self.assertEqual(self._generate(["hang", 200], timeout_ms=500), ("완성된 글", 2))
        self.assertLess(time.monotonic() - started, 5)


if __name__ == "__main__":
    unittest.main()
