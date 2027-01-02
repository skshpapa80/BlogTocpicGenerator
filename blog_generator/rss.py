from __future__ import annotations

import re

import feedparser
from bs4 import BeautifulSoup


def clean_html(raw_html: str) -> str:
    """RSS 피드 본문에 포함된 HTML 태그와 불필요한 공백을 제거합니다."""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    text = soup.get_text(separator=" ", strip=True)
    return re.sub(r"\s+", " ", text)


def fetch_rss_items(feed_url: str, limit: int = 5) -> list[dict[str, str]]:
    """RSS 피드에서 최신 글감을 지정된 개수만큼 수집합니다."""
    feed = feedparser.parse(feed_url)
    items: list[dict[str, str]] = []

    for entry in feed.entries[:limit]:
        raw_summary = entry.get("summary", entry.get("description", ""))
        items.append(
            {
                "title": entry.get("title", "제목 없음"),
                "link": entry.get("link", ""),
                "published": entry.get("published", ""),
                "summary": clean_html(raw_summary),
            }
        )

    return items
