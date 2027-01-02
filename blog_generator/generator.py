from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .prompts import (
    POST_SYSTEM_PROMPT,
    TOPIC_SYSTEM_PROMPT,
    build_post_user_prompt,
    build_topic_user_prompt,
)
from .providers.base import LLMProvider
from .storage import save_html_post, save_markdown_post

_LEADING_DECORATION_RE = re.compile(r"^\s*(?:[-*•]+|\d+[.)\]])\s*")
_CODE_FENCE_RE = re.compile(
    r"^\s*```(?:markdown|md)?\s*\n(.*?)\n```\s*$",
    flags=re.DOTALL | re.IGNORECASE,
)


def parse_topic_lines(raw_text: str, limit: int | None = None) -> list[str]:
    """LLM이 한 줄에 하나씩 출력한 글감 목록을 정제하여 리스트로 반환합니다."""
    topics: list[str] = []
    seen: set[str] = set()

    for line in raw_text.splitlines():
        cleaned = _LEADING_DECORATION_RE.sub("", line).strip()
        cleaned = cleaned.strip("\"'`“”‘’").strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        topics.append(cleaned)
        if limit is not None and len(topics) >= limit:
            break

    return topics


def clean_markdown_output(raw_text: str) -> str:
    """모델이 마크다운 본문을 코드 블록(```markdown ... ```)으로 감싼 경우 이를 제거합니다."""
    text = raw_text.strip()
    match = _CODE_FENCE_RE.match(text)
    if match:
        return match.group(1).strip()
    return text


@dataclass(frozen=True)
class GeneratedPost:
    provider: str
    model: str
    category: str
    topic_title: str
    markdown_content: str
    output_path: Path | None = None


class BlogGenerator:
    """글감 추천 및 블로그 마크다운 글 생성 파이프라인."""

    def __init__(self, provider: LLMProvider) -> None:
        self.provider = provider

    def generate_topics(
        self,
        category: str,
        count: int = 3,
        reference_items: Sequence[dict[str, str]] | None = None,
        temperature: float = 0.8,
    ) -> list[str]:
        """주제 영역을 바탕으로 블로그 글감 제목 리스트를 생성합니다."""
        user_prompt = build_topic_user_prompt(
            category=category,
            count=count,
            reference_items=reference_items,
        )
        raw = self.provider.generate_text(
            system_prompt=TOPIC_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=temperature,
        )
        return parse_topic_lines(raw, limit=count)

    def generate_post(
        self,
        topic_title: str,
        category: str,
        temperature: float = 0.7,
        length: str = "medium",
        reference_items: Sequence[dict[str, str]] | None = None,
    ) -> str:
        """단일 글감에 대한 완성된 마크다운 블로그 글을 생성합니다."""
        user_prompt = build_post_user_prompt(
            topic_title=topic_title,
            category=category,
            length=length,
            reference_items=reference_items,
        )
        raw = self.provider.generate_text(
            system_prompt=POST_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=temperature,
        )
        return clean_markdown_output(raw)

    def generate_and_save_post(
        self,
        topic_title: str,
        category: str,
        output_dir: str | Path = "output",
        temperature: float = 0.7,
        length: str = "medium",
        convert_html: bool = False,
        reference_items: Sequence[dict[str, str]] | None = None,
    ) -> GeneratedPost:
        """블로그 글을 생성하고 output 폴더에 .md(또는 convert_html=True 시 .html) 파일로 저장합니다."""
        markdown = self.generate_post(
            topic_title=topic_title,
            category=category,
            temperature=temperature,
            length=length,
            reference_items=reference_items,
        )
        saver = save_html_post if convert_html else save_markdown_post
        saved_path = saver(
            content=markdown,
            topic_title=topic_title,
            output_dir=output_dir,
            provider_name=self.provider.name,
        )
        return GeneratedPost(
            provider=self.provider.name,
            model=self.provider.model,
            category=category,
            topic_title=topic_title,
            markdown_content=markdown,
            output_path=saved_path,
        )
