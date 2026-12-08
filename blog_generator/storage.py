from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

_INVALID_FILENAME_CHARS_RE = re.compile(r'[\\/*?:"<>|\r\n\t]+')
_WHITESPACE_RE = re.compile(r"\s+")


def sanitize_filename(title: str, max_length: int = 60) -> str:
    """Windows/Linux 환경 모두에서 안전한 파일명 문자열로 정제합니다."""
    cleaned = _INVALID_FILENAME_CHARS_RE.sub("", title)
    cleaned = _WHITESPACE_RE.sub("_", cleaned).strip("._ ")
    if not cleaned:
        return "untitled"
    return cleaned[:max_length].rstrip("._ ")


def save_markdown_post(
    content: str,
    topic_title: str,
    output_dir: str | Path = "output",
    provider_name: str | None = None,
    timestamp: str | None = None,
) -> Path:
    """생성된 블로그 마크다운 본문을 output 폴더에 .md 파일로 저장합니다."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    ts = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_title = sanitize_filename(topic_title)
    parts = [ts]
    if provider_name:
        parts.append(sanitize_filename(provider_name, max_length=20))
    parts.append(safe_title)
    base_name = "_".join(parts)

    file_path = out_path / f"{base_name}.md"
    counter = 2
    while file_path.exists():
        file_path = out_path / f"{base_name}_{counter}.md"
        counter += 1

    normalized_content = content.strip() + "\n"
    file_path.write_text(normalized_content, encoding="utf-8")
    return file_path
