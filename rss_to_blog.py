import os
import json
import re
from datetime import datetime
from typing import List

import feedparser
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field
from google import genai
from google.genai import types


# 1. 출력 데이터 구조 정의 (Pydantic 스키마)
class BlogPostDraft(BaseModel):
    title: str = Field(description="클릭을 유도하는 SEO 최적화 블로그 제목")
    meta_description: str = Field(description="검색 엔진 노출용 150자 이내 핵심 요약")
    content_markdown: str = Field(
        description="서론, 본론(소제목 포함), 결론으로 구성된 완성도 높은 마크다운 본문"
    )
    tags: List[str] = Field(description="블로그 플랫폼에 등록할 핵심 키워드 태그 5개")


def clean_html(raw_html: str) -> str:
    """RSS 피드 본문에 포함된 HTML 태그와 불필요한 공백을 제거합니다."""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    text = soup.get_text(separator=" ", strip=True)
    return re.sub(r"\s+", " ", text)


def fetch_rss_items(feed_url: str, limit: int = 3) -> List[dict]:
    """RSS 피드에서 최신 글감을 지정된 개수만큼 수집합니다."""
    feed = feedparser.parse(feed_url)
    items = []

    for entry in feed.entries[:limit]:
        raw_summary = entry.get("summary", entry.get("description", ""))
        items.append({
            "title": entry.get("title", "제목 없음"),
            "link": entry.get("link", ""),
            "published": entry.get("published", ""),
            "summary": clean_html(raw_summary),
        })

    return items


def generate_blog_draft(client: genai.Client, article: dict) -> BlogPostDraft:
    """수집된 글감을 바탕으로 Gemini API를 호출해 구조화된 블로그 초안을 생성합니다."""
    prompt = f"""
    다음 뉴스/아티클 정보를 바탕으로 독자가 읽기 편하고 유익한 블로그 포스팅 초안을 작성해 주세요.

    [원본 글감 정보]
    - 제목: {article['title']}
    - 출처 링크: {article['link']}
    - 핵심 내용: {article['summary']}

    [작성 지침]
    1. 단순 번역이나 요약이 아니라, IT/테크 블로그 독자에게 인사이트를 주는 친절하고 전문적인 어조로 작성하세요.
    2. 가독성을 위해 적절한 소제목(##, ###), 불릿 포인트, 강조 표시(**)를 활용하세요.
    3. 본문 하단에 참고 원문 출처 링크를 자연스럽게 포함하세요.
    """

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction="당신은 전문 테크 블로거이자 콘텐츠 에디터입니다. 검색 엔진 최적화(SEO)와 독자 체류 시간을 고려해 글을 작성합니다.",
            response_mime_type="application/json",
            response_schema=BlogPostDraft,
            temperature=0.7,
        ),
    )

    # Pydantic 모델 객체로 자동 파싱된 결과 반환
    return response.parsed


def save_drafts(drafts: List[BlogPostDraft], output_dir: str = "output_posts"):
    """생성된 초안을 JSON 및 개별 Markdown 파일로 저장합니다."""
    os.makedirs(output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # 1. 전체 데이터 JSON 저장 (자동 업로드 스크립트 연동용)
    json_path = os.path.join(output_dir, f"drafts_{timestamp}.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(
            [draft.model_dump() for draft in drafts],
            f,
            ensure_ascii=False,
            indent=2,
        )

    # 2. 사람이 바로 검수할 수 있는 개별 Markdown 파일 저장
    for idx, draft in enumerate(drafts, start=1):
        safe_title = re.sub(r'[\\/*?:"<>|]', "", draft.title)[:30].strip()
        md_path = os.path.join(output_dir, f"{timestamp}_{idx}_{safe_title}.md")
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(f"# {draft.title}\n\n")
            f.write(f"> **요약:** {draft.meta_description}\n\n")
            f.write(f"**태그:** {', '.join(draft.tags)}\n\n---\n\n")
            f.write(draft.content_markdown)

    print(f"\n저장 완료: {output_dir}/ 폴더를 확인하세요.")


def main():
    # 환경 변수(GEMINI_API_KEY)를 자동으로 인식하여 클라이언트 초기화
    client = genai.Client()

    # 테스트용 RSS 피드 (예: GeekNews 또는 관심 분야 RSS URL로 변경 가능)
    rss_url = "https://news.hada.io/rss/news"
    print(f"RSS 피드 수집 중: {rss_url}")

    articles = fetch_rss_items(rss_url, limit=2)
    if not articles:
        print("수집된 글감이 없습니다.")
        return

    generated_drafts = []
    for idx, article in enumerate(articles, start=1):
        print(f"[{idx}/{len(articles)}] 원고 생성 중: {article['title']}")
        try:
            draft = generate_blog_draft(client, article)
            generated_drafts.append(draft)
            print(f"   -> 생성 완료: {draft.title}")
        except Exception as e:
            print(f"   -> 오류 발생: {e}")

    if generated_drafts:
        save_drafts(generated_drafts)


if __name__ == "__main__":
    main()