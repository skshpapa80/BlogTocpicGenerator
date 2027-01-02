from __future__ import annotations

import logging
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager

_STATUS_RE = re.compile(r"(?:HTTP status error|\w+Error): (\d{3})\b")
_DELAY_RE = re.compile(r"^Retrying .*?in ([\d.]+) seconds")


class _RetryNoticeHandler(logging.Handler):
    """SDK의 재시도 로그를 사용자용 안내 문구로 바꿔 출력합니다."""

    def __init__(self, label: str, max_attempts: int) -> None:
        super().__init__()
        self._label = label
        self._max_attempts = max_attempts
        self._attempt = 1
        self._reason = "일시적인 오류"

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
            self._reason = _describe_reason(message) or self._reason
            delay = _DELAY_RE.match(message)
            if delay is None:
                return
            self._attempt += 1
            seconds = max(1, round(float(delay.group(1))))
            print(
                f"  [재시도] {self._label} {self._reason}: 약 {seconds}초 후 다시 요청합니다. "
                f"({self._attempt}/{self._max_attempts}번째 시도)",
                file=sys.stderr,
                flush=True,
            )
        except Exception:
            self.handleError(record)


def _describe_reason(message: str) -> str | None:
    status = _STATUS_RE.search(message)
    if status:
        code = status.group(1)
        return "사용량 한도 초과(429)" if code == "429" else f"서버 오류({code})"
    lowered = message.lower()
    if "timeout" in lowered and ("raised" in lowered or "encountered" in lowered):
        return "응답 시간 초과"
    if "raised" in lowered or "encountered exception" in lowered:
        return "연결 오류"
    return None


@contextmanager
def show_retry_notice(logger_name: str, label: str, max_attempts: int) -> Iterator[None]:
    """블록 안에서 SDK가 재시도할 때마다 화면에 안내합니다."""
    logger = logging.getLogger(logger_name)
    handler = _RetryNoticeHandler(label, max_attempts)
    previous_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)
