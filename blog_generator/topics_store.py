from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

_MAX_STORED_TOPICS = 50


@dataclass(frozen=True)
class SavedTopic:
    title: str
    category: str
    provider: str
    created_at: str
    written: bool = False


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
            )
        )
    return topics


def remember_topics(
    titles: list[str],
    *,
    category: str,
    provider: str,
    path: Path,
) -> int:
    """추천 글감을 앞에 추가합니다. 같은 주제의 같은 제목은 한 번만 유지합니다."""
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
            updated.append(
                SavedTopic(
                    title=topic.title,
                    category=topic.category,
                    provider=topic.provider,
                    created_at=topic.created_at,
                    written=True,
                )
            )
        else:
            updated.append(topic)
    _write_topics(updated, path)


def _take_match(topics: list[SavedTopic], title: str, category: str) -> SavedTopic | None:
    for index, topic in enumerate(topics):
        if topic.title == title and topic.category == category:
            return topics.pop(index)
    return None


def _write_topics(topics: list[SavedTopic], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"topics": [asdict(topic) for topic in topics]}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
