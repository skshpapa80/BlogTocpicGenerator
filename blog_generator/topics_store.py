from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Sequence

from .prompts import POST_REFERENCE_SUMMARY_LIMIT

_MAX_STORED_TOPICS = 50
_REFERENCE_KEYS = ("title", "link", "published", "summary")


@dataclass(frozen=True)
class SavedTopic:
    title: str
    category: str
    provider: str
    created_at: str
    written: bool = False
    references: tuple[dict[str, str], ...] = ()


def topics_path_for(env_file: Path) -> Path:
    """API 키 설정 파일과 같은 폴더에 추천 글감을 저장합니다."""
    return env_file.parent / "topics.json"


def load_topics(path: Path) -> list[SavedTopic]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = raw.get("topics", []) if isinstance(raw, dict) else []
    topics: list[SavedTopic] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        category = str(item.get("category", "")).strip()
        if not title or not category:
            continue
        topics.append(
            SavedTopic(
                title=title,
                category=category,
                provider=str(item.get("provider", "")).strip(),
                created_at=str(item.get("created_at", "")).strip(),
                written=bool(item.get("written", False)),
                references=_clean_references(item.get("references")),
            )
        )
    return topics


def remember_topics(
    titles: list[str],
    *,
    category: str,
    provider: str,
    path: Path,
    references: Sequence[dict[str, str]] | None = None,
) -> int:
    """추천 글감을 앞에 추가합니다. 같은 주제의 같은 제목은 한 번만 유지합니다.

    references에는 추천에 참고한 RSS 항목을 넘기며, 비어 있으면 기존에 저장된 자료를 유지합니다.
    """
    cleaned_references = _clean_references(references)
    existing = load_topics(path)
    now = datetime.now().isoformat(timespec="minutes")
    added = 0
    for title in reversed(titles):
        cleaned = title.strip()
        if not cleaned:
            continue
        previous = _take_match(existing, cleaned, category)
        existing.insert(
            0,
            SavedTopic(
                title=cleaned,
                category=category,
                provider=provider,
                created_at=now,
                written=previous.written if previous else False,
                references=cleaned_references or (previous.references if previous else ()),
            ),
        )
        if previous is None:
            added += 1
    _write_topics(existing[:_MAX_STORED_TOPICS], path)
    return added


def mark_topic_written(title: str, category: str, path: Path) -> None:
    if not path.exists():
        return
    topics = load_topics(path)
    updated: list[SavedTopic] = []
    for topic in topics:
        if topic.title == title.strip() and topic.category == category.strip():
            updated.append(replace(topic, written=True))
        else:
            updated.append(topic)
    _write_topics(updated, path)


def find_references(topics: Sequence[SavedTopic], title: str, category: str) -> list[dict[str, str]]:
    """저장된 글감에서 추천 당시의 RSS 자료를 찾습니다."""
    for topic in topics:
        if topic.title == title.strip() and topic.category == category.strip():
            return list(topic.references)
    return []


def _clean_references(items: object) -> tuple[dict[str, str], ...]:
    if not isinstance(items, (list, tuple)):
        return ()
    cleaned: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        reference = {key: str(item.get(key) or "").strip() for key in _REFERENCE_KEYS}
        reference["summary"] = reference["summary"][:POST_REFERENCE_SUMMARY_LIMIT]
        if reference["title"] or reference["summary"]:
            cleaned.append(reference)
    return tuple(cleaned)


def _take_match(topics: list[SavedTopic], title: str, category: str) -> SavedTopic | None:
    for index, topic in enumerate(topics):
        if topic.title == title and topic.category == category:
            return topics.pop(index)
    return None


def _write_topics(topics: list[SavedTopic], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"topics": [asdict(topic) for topic in topics]}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
