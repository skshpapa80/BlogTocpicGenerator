from __future__ import annotations

import html
import re
from datetime import datetime
from pathlib import Path

import markdown as md_lib

_INVALID_FILENAME_CHARS_RE = re.compile(r'[\\/*?:"<>|\r\n\t]+')
_WHITESPACE_RE = re.compile(r"\s+")

_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title}</title>
  <style>
    body {{
      max-width: 780px;
      margin: 40px auto;
      padding: 0 20px;
      font-family: "Pretendard", "Apple SD Gothic Neo", "Malgun Gothic", sans-serif;
      font-size: 16px;
      line-height: 1.8;
      color: #222;
      background-color: #fff;
      word-break: keep-all;
    }}
    h1 {{
      font-size: 1.9em;
      line-height: 1.35;
      margin: 0 0 1em;
      padding-bottom: 0.4em;
      border-bottom: 2px solid #222;
    }}
    h2 {{
      font-size: 1.4em;
      line-height: 1.4;
      margin: 2em 0 0.7em;
      padding-left: 10px;
      border-left: 4px solid #333;
    }}
    h3 {{
      font-size: 1.15em;
      margin: 1.5em 0 0.5em;
    }}
    p {{
      margin: 0 0 1.1em;
    }}
    ul, ol {{
      margin: 0 0 1.2em;
      padding-left: 1.5em;
    }}
    li {{
      margin-bottom: 0.4em;
    }}
    blockquote {{
      margin: 1.4em 0;
      padding: 12px 18px;
      background-color: #f8f9fa;
      border-left: 4px solid #6c757d;
      color: #444;
    }}
    blockquote p:last-child {{
      margin-bottom: 0;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin: 1.4em 0;
      font-size: 0.95em;
    }}
    th, td {{
      border: 1px solid #d0d7de;
      padding: 10px 12px;
      text-align: left;
    }}
    th {{
      background-color: #f3f4f6;
      font-weight: 600;
    }}
    code {{
      font-family: Consolas, "Courier New", monospace;
      background-color: #f3f4f6;
      padding: 2px 5px;
      border-radius: 4px;
      font-size: 0.92em;
    }}
    pre {{
      background-color: #f6f8fa;
      padding: 14px 16px;
      border-radius: 6px;
      overflow-x: auto;
      line-height: 1.55;
    }}
    pre code {{
      background: none;
      padding: 0;
    }}
    hr {{
      border: none;
      border-top: 1px solid #e5e7eb;
      margin: 2em 0;
    }}
    a {{
      color: #0969da;
      text-decoration: underline;
    }}
  </style>
</head>
<body>
  <article>
{body}
  </article>
</body>
</html>
"""


def sanitize_filename(title: str, max_length: int = 60) -> str:
    """Windows/Linux 환경 모두에서 안전한 파일명 문자열로 정제합니다."""
    cleaned = _INVALID_FILENAME_CHARS_RE.sub("", title)
    cleaned = _WHITESPACE_RE.sub("_", cleaned).strip("._ ")
    if not cleaned:
        return "untitled"
    return cleaned[:max_length].rstrip("._ ")


def _build_unique_output_path(
    topic_title: str,
    output_dir: str | Path,
    extension: str,
    provider_name: str | None = None,
    timestamp: str | None = None,
) -> Path:
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    ts = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_title = sanitize_filename(topic_title)
    parts = [ts]
    if provider_name:
        parts.append(sanitize_filename(provider_name, max_length=20))
    parts.append(safe_title)
    base_name = "_".join(parts)

    ext = extension.lstrip(".")
    file_path = out_path / f"{base_name}.{ext}"
    counter = 2
    while file_path.exists():
        file_path = out_path / f"{base_name}_{counter}.{ext}"
        counter += 1
    return file_path


def markdown_to_html_document(markdown_content: str, title: str) -> str:
    """마크다운 본문을 브라우저에서 열어 복사·붙여넣기하기 좋은 HTML 문서로 변환합니다."""
    body_html = md_lib.markdown(
        markdown_content.strip(),
        extensions=["tables", "fenced_code", "sane_lists", "nl2br"],
    )
    return _HTML_TEMPLATE.format(
        title=html.escape(title.strip() or "블로그 글"),
        body=body_html,
    )


def save_markdown_post(
    content: str,
    topic_title: str,
    output_dir: str | Path = "output",
    provider_name: str | None = None,
    timestamp: str | None = None,
) -> Path:
    """생성된 블로그 마크다운 본문을 output 폴더에 .md 파일로 저장합니다."""
    file_path = _build_unique_output_path(
        topic_title=topic_title,
        output_dir=output_dir,
        extension="md",
        provider_name=provider_name,
        timestamp=timestamp,
    )
    normalized_content = content.strip() + "\n"
    file_path.write_text(normalized_content, encoding="utf-8")
    return file_path


def _extract_markdown_title(markdown_content: str, fallback: str) -> str:
    for line in markdown_content.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            heading = stripped[2:].strip()
            if heading:
                return heading
    return fallback


def save_html_post(
    content: str,
    topic_title: str,
    output_dir: str | Path = "output",
    provider_name: str | None = None,
    timestamp: str | None = None,
) -> Path:
    """생성된 블로그 마크다운 본문을 HTML로 변환해 output 폴더에 .html 파일로 저장합니다."""
    file_path = _build_unique_output_path(
        topic_title=topic_title,
        output_dir=output_dir,
        extension="html",
        provider_name=provider_name,
        timestamp=timestamp,
    )
    html_document = markdown_to_html_document(content, title=topic_title)
    file_path.write_text(html_document, encoding="utf-8")
    return file_path


def convert_markdown_file(
    md_path: str | Path,
    output_dir: str | Path | None = None,
) -> Path:
    """기존 .md 파일 하나를 브라우저 복사·붙여넣기용 .html 파일로 변환합니다."""
    source = Path(md_path)
    if not source.exists():
        raise FileNotFoundError(f"파일을 찾을 수 없습니다: {source}")
    if not source.is_file() or source.suffix.lower() != ".md":
        raise ValueError(f"마크다운(.md) 파일만 변환할 수 있습니다: {source}")

    content = source.read_text(encoding="utf-8")
    title = _extract_markdown_title(content, fallback=source.stem)
    html_document = markdown_to_html_document(content, title=title)

    dest_dir = Path(output_dir) if output_dir is not None else source.parent
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / f"{source.stem}.html"
    dest_path.write_text(html_document, encoding="utf-8")
    return dest_path


def convert_markdown_target(
    target: str | Path,
    output_dir: str | Path | None = None,
) -> list[Path]:
    """파일 또는 폴더 경로를 받아 포함된 .md 파일들을 모두 .html로 변환합니다."""
    path = Path(target)
    if not path.exists():
        raise FileNotFoundError(f"경로를 찾을 수 없습니다: {path}")

    if path.is_file():
        return [convert_markdown_file(path, output_dir=output_dir)]

    md_files = sorted(path.glob("*.md"))
    return [convert_markdown_file(md_file, output_dir=output_dir) for md_file in md_files]
