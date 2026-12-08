from __future__ import annotations

from typing import Sequence

TOPIC_SYSTEM_PROMPT = (
    "너는 블로그 콘텐츠 기획 전문가다. 사람들이 검색하고 클릭하고 싶어할 만큼 흥미롭고 "
    "구체적인 블로그 글감 제목을 추천한다. 각 항목은 번호 없이 한 줄에 하나씩만 출력하고, "
    "번호, 불릿, 따옴표, 부가 설명은 절대 포함하지 않는다."
)

POST_SYSTEM_PROMPT = (
    "너는 다년간 경력을 가진 한국어 블로그 전문 작가다. 독자가 끝까지 읽고 싶어지는 자연스러운 "
    "문장, 명확한 소제목, 적절한 예시를 사용해서 글을 쓴다. 결과는 마크다운 형식(# 제목, ## 소제목, "
    "목록 등)으로만 출력하고, 다른 설명이나 인사말은 절대 덧붙이지 않는다."
)

POST_USER_PROMPT_TEMPLATE = (
    "아래 글감으로 완성된 블로그 글 한 편을 작성해줘.\n"
    "제목(글감): {topic_title}\n"
    "주제 영역: {category}\n"
    "분량은 800~1400자 내외, 도입-본문(소제목 3~6개)-마무리 구조로 작성해줘."
)


def build_topic_user_prompt(
    category: str,
    count: int = 3,
    reference_items: Sequence[dict[str, str]] | None = None,
) -> str:
    """글감 추천용 유저 프롬프트를 생성합니다."""
    lines = [
        f"주제 영역: {category}",
        f"추천 글감 개수: {count}개",
        "위 주제 영역에서 한국어 블로그 독자가 검색하고 클릭하고 싶어할 구체적인 글감 제목을 추천해줘.",
    ]

    if reference_items:
        lines.append("\n[참고할 최신 트렌드/RSS 글감]")
        for item in reference_items:
            title = item.get("title", "").strip()
            summary = item.get("summary", "").strip()
            if summary:
                lines.append(f"- {title}: {summary[:200]}")
            elif title:
                lines.append(f"- {title}")

    return "\n".join(lines)


def build_post_user_prompt(topic_title: str, category: str) -> str:
    """블로그 본문 작성용 유저 프롬프트를 생성합니다."""
    return POST_USER_PROMPT_TEMPLATE.format(
        topic_title=topic_title.strip(),
        category=category.strip(),
    )
