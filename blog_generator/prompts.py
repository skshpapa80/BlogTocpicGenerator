from __future__ import annotations

from typing import Sequence

TOPIC_SYSTEM_PROMPT = (
    "너는 블로그 콘텐츠 기획 전문가다. 사람들이 검색하고 클릭하고 싶어할 만큼 흥미롭고 "
    "구체적인 블로그 글감 제목을 추천한다. 각 항목은 번호 없이 한 줄에 하나씩만 출력하고, "
    "번호, 불릿, 따옴표, 부가 설명은 절대 포함하지 않는다."
)

POST_SYSTEM_PROMPT = (
    "너는 다년간 경력을 가진 한국어 네이버 블로그 전문 작가다. 독자가 끝까지 몰입해 읽을 수 있도록 "
    "자연스럽고 구체적인 문장, 명확한 소제목, 풍부한 사례와 맥락을 담아 글을 쓴다. "
    "모바일 가독성을 고려해 문단을 적절히 나누고, 필요 시 마크다운 표(프로필·비교 정리), 인용구(>), "
    "불릿 목록을 활용해 정보 밀도를 높인다. 뻔한 추상적 표현으로 분량을 채우지 말고 구체적인 정보와 "
    "매력 포인트를 상세히 서술한다. 결과는 마크다운 형식(# 제목, ## 소제목, 목록 등)으로만 출력하고, "
    "다른 설명이나 인사말은 절대 덧붙이지 않는다."
)

POST_LENGTH_PRESETS: dict[str, dict[str, str]] = {
    "short": {
        "range": "1,000~1,500자 내외",
        "structure": "도입-본문(소제목 3~4개)-마무리",
        "detail": "핵심 위주로 간결하되 빠짐없이 정리해줘.",
    },
    "medium": {
        "range": "2,500~3,500자 내외",
        "structure": "도입-본문(소제목 4~6개)-마무리",
        "detail": (
            "공백 포함 2,500~3,500자 분량을 충분히 채워서 작성해줘. "
            "각 소제목마다 최소 2~3문단 이상으로 구체적인 배경, 대표 사례/작품, 감상 포인트 등을 깊이 있게 서술하고, "
            "핵심 정보를 한눈에 볼 수 있는 마크다운 표나 인용구를 1개 이상 포함해줘."
        ),
    },
    "long": {
        "range": "3,500~5,000자 내외",
        "structure": "도입-본문(소제목 5~7개)-마무리",
        "detail": (
            "공백 포함 3,500~5,000자 분량의 심층 가이드로 작성해줘. "
            "각 소제목마다 3문단 이상으로 상세한 분석, 비교, 추천 포인트를 담고 "
            "요약 표와 핵심 정리 섹션을 꼭 포함해줘."
        ),
    },
}

DEFAULT_POST_LENGTH = "medium"

POST_USER_PROMPT_TEMPLATE = (
    "아래 글감으로 완성된 블로그 글 한 편을 작성해줘.\n"
    "제목(글감): {topic_title}\n"
    "주제 영역: {category}\n"
    "목표 분량: {length_range}\n"
    "구성: {structure} 구조로 작성해줘.\n"
    "작성 지침: {detail}"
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


def build_post_user_prompt(
    topic_title: str,
    category: str,
    length: str = DEFAULT_POST_LENGTH,
) -> str:
    """블로그 본문 작성용 유저 프롬프트를 생성합니다."""
    preset = POST_LENGTH_PRESETS.get(length, POST_LENGTH_PRESETS[DEFAULT_POST_LENGTH])
    return POST_USER_PROMPT_TEMPLATE.format(
        topic_title=topic_title.strip(),
        category=category.strip(),
        length_range=preset["range"],
        structure=preset["structure"],
        detail=preset["detail"],
    )
