from __future__ import annotations

import argparse
import sys
from typing import Sequence

from blog_generator.config import (
    Settings,
    ensure_env_initialized,
    get_env_file_path,
    mask_secret,
    read_env_values,
    run_config_wizard,
)
from blog_generator.generator import BlogGenerator
from blog_generator.providers import SUPPORTED_PROVIDERS, create_provider
from blog_generator.rss import fetch_rss_items


def build_config_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py config",
        description="외부 설정 경로의 .env 파일에 API 키 및 모델 설정을 저장/조회합니다.",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="현재 설정 파일 경로와 저장된 설정 상태(키 마스킹)를 출력합니다.",
    )
    return parser


_NON_TEXT_GEN_MODEL_KEYWORDS = (
    "guard",
    "safety",
    "reward",
    "embed",
    "rerank",
    "topic-control",
    "shield",
    "parse",
    "ocr",
    "deplot",
    "whisper",
    "parakeet",
    "canary",
    "riva",
    "flux",
    "sdxl",
    "stable-diffusion",
    "cosmos",
    "trellis",
    "bge-",
)


def is_text_generation_model(model_id: str) -> bool:
    lowered = model_id.lower()
    return not any(keyword in lowered for keyword in _NON_TEXT_GEN_MODEL_KEYWORDS)


def build_models_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py models",
        description="Gemini / Build NVIDIA API에서 현재 사용 가능한 모델 ID 목록을 조회합니다.",
    )
    parser.add_argument(
        "--provider",
        choices=[*SUPPORTED_PROVIDERS, "both"],
        default="nvidia",
        help="모델 목록을 조회할 프로바이더 (gemini, nvidia, both / 기본값: nvidia)",
    )
    parser.add_argument(
        "--filter",
        default="",
        help="모델명 필터 키워드 (예: qwen, llama, gemini, nemotron)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="가드레일/임베딩 등 특수 목적 모델까지 모두 포함해서 출력합니다.",
    )
    return parser


def build_generate_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description=(
            "Google Gemini / Build NVIDIA API 기반 블로그 글감 추천 및 마크다운 포스팅 생성기.\n"
            "API 키 설정은 'python main.py config' 명령어로 실행할 수 있습니다."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--provider",
        choices=[*SUPPORTED_PROVIDERS, "both"],
        default="gemini",
        help="사용할 LLM 프로바이더 (gemini, nvidia, both / 기본값: gemini)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="사용할 모델명 오버라이드 (단일 프로바이더 선택 시 적용)",
    )
    parser.add_argument(
        "--category",
        required=True,
        help="블로그 주제 영역 (예: 'IT/AI', '파이썬 개발', '생산성')",
    )
    parser.add_argument(
        "--topic",
        default=None,
        help="직접 작성할 블로그 글감 제목 (지정하지 않으면 AI가 글감을 먼저 추천)",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=3,
        help="추천받을 글감 개수 (기본값: 3)",
    )
    parser.add_argument(
        "--rss-url",
        default=None,
        help="선택 사항: 글감 추천 시 참고할 RSS 피드 URL",
    )
    parser.add_argument(
        "--rss-limit",
        type=int,
        default=5,
        help="RSS 피드에서 가져올 최대 항목 수 (기본값: 5)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="마크다운 파일 저장 경로 (기본값: output)",
    )
    parser.add_argument(
        "--topics-only",
        action="store_true",
        help="글감만 추천받고 본문 작성은 건너뜁니다.",
    )
    return parser


def resolve_providers(provider_arg: str) -> list[str]:
    if provider_arg == "both":
        return list(SUPPORTED_PROVIDERS)
    return [provider_arg]


def run_config_command(argv: Sequence[str]) -> int:
    parser = build_config_parser()
    args = parser.parse_args(argv)
    env_path = get_env_file_path()

    if args.show:
        print(f"설정 파일 경로: {env_path}")
        if not env_path.exists():
            print("상태: 설정 파일이 아직 생성되지 않았습니다. 'python main.py config'로 생성하세요.")
            return 0
        values = read_env_values(env_path)
        print(f"  GEMINI_API_KEY : {mask_secret(values.get('GEMINI_API_KEY'))}")
        print(f"  GEMINI_MODEL   : {values.get('GEMINI_MODEL', '(기본값)')}")
        print(f"  NVIDIA_API_KEY : {mask_secret(values.get('NVIDIA_API_KEY'))}")
        print(f"  NVIDIA_MODEL   : {values.get('NVIDIA_MODEL', '(기본값)')}")
        print(f"  OUTPUT_DIR     : {values.get('OUTPUT_DIR', 'output')}")
        return 0

    run_config_wizard(env_path=env_path)
    return 0


def run_models_command(argv: Sequence[str]) -> int:
    parser = build_models_parser()
    args = parser.parse_args(argv)

    env_path = ensure_env_initialized()
    settings = Settings.from_env(env_path=env_path)
    keyword = args.filter.strip().lower()

    for provider_name in resolve_providers(args.provider):
        try:
            provider = create_provider(provider_name=provider_name, settings=settings)
        except ValueError as exc:
            print(f"[오류] {exc}", file=sys.stderr)
            return 1

        print(f"\n=== [{provider.name}] 사용 가능한 모델 목록 ===")
        try:
            models = provider.list_models()
        except Exception as exc:
            print(f"[오류] 모델 목록 조회 실패: {exc}", file=sys.stderr)
            return 1

        if not args.all:
            models = [m for m in models if is_text_generation_model(m)]

        if keyword:
            models = [m for m in models if keyword in m.lower()]

        if not models:
            print("조건에 맞는 모델이 없습니다.")
            continue

        for model_id in models:
            print(f"  - {model_id}")

    return 0


def run_generate_command(argv: Sequence[str]) -> int:
    parser = build_generate_parser()
    args = parser.parse_args(argv)

    if args.count < 1:
        parser.error("--count는 1 이상이어야 합니다.")

    # .env 파일이 없으면 초기 실행 시 API 키 입력 마법사 자동 실행
    env_path = ensure_env_initialized()
    settings = Settings.from_env(env_path=env_path)

    output_dir = args.output_dir or settings.output_dir
    provider_names = resolve_providers(args.provider)

    if args.provider == "both" and args.model:
        print("[안내] --provider both 사용 시 --model 옵션은 무시되고 각 프로바이더의 기본 모델을 사용합니다.")

    rss_items: list[dict[str, str]] | None = None
    if args.rss_url:
        print(f"RSS 피드 수집 중: {args.rss_url}")
        rss_items = fetch_rss_items(args.rss_url, limit=args.rss_limit)
        print(f"수집된 RSS 항목: {len(rss_items)}건")

    for provider_name in provider_names:
        model_override = args.model if args.provider != "both" else None
        try:
            provider = create_provider(
                provider_name=provider_name,
                settings=settings,
                model_override=model_override,
            )
        except ValueError as exc:
            print(f"[오류] {exc}", file=sys.stderr)
            print("팁: 'python main.py config' 명령어로 API 키를 설정할 수 있습니다.", file=sys.stderr)
            return 1

        generator = BlogGenerator(provider)
        print(f"\n=== [{provider.name}] 모델: {provider.model} ===")

        if args.topic:
            topics = [args.topic]
        else:
            print(f"주제 영역 '{args.category}'에 대한 글감 {args.count}개 추천 중...")
            topics = generator.generate_topics(
                category=args.category,
                count=args.count,
                reference_items=rss_items,
            )
            if not topics:
                print("추천된 글감이 없습니다.")
                continue

            print("추천 글감 목록:")
            for idx, topic in enumerate(topics, start=1):
                print(f"  {idx}. {topic}")

        if args.topics_only:
            continue

        for idx, topic in enumerate(topics, start=1):
            print(f"[{idx}/{len(topics)}] 본문 작성 중: {topic}")
            try:
                result = generator.generate_and_save_post(
                    topic_title=topic,
                    category=args.category,
                    output_dir=output_dir,
                )
                print(f"  -> 저장 완료: {result.output_path}")
            except Exception as exc:
                print(f"  -> 오류 발생: {exc}", file=sys.stderr)

    return 0


def main(argv: Sequence[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)

    if raw_args and raw_args[0] == "config":
        return run_config_command(raw_args[1:])

    if raw_args and raw_args[0] == "models":
        return run_models_command(raw_args[1:])

    # 인자 없이 초기 실행 시 .env가 없으면 키 입력 마법사부터 실행
    if not raw_args and not get_env_file_path().exists():
        ensure_env_initialized()
        return 0

    if raw_args and raw_args[0] == "generate":
        return run_generate_command(raw_args[1:])

    return run_generate_command(raw_args)


if __name__ == "__main__":
    raise SystemExit(main())
