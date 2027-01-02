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
    save_env_values,
)
from blog_generator.generator import BlogGenerator
from blog_generator.interactive import GenerateOptions, run_interactive_menu
from blog_generator.providers import SUPPORTED_PROVIDERS, create_provider, is_text_generation_model
from blog_generator.rss import fetch_rss_items
from blog_generator.storage import convert_markdown_target
from blog_generator.topics_store import (
    find_references,
    load_topics,
    mark_topic_written,
    remember_topics,
    topics_path_for,
)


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


def build_convert_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py convert",
        description="기존 마크다운(.md) 파일 또는 폴더 내 모든 .md 파일을 HTML(.html) 파일로 변환합니다.",
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="변환할 .md 파일 또는 폴더 경로 (생략 시 기본 저장 폴더 사용)",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="변환된 .html 파일을 저장할 폴더 (생략 시 원본 파일과 같은 폴더에 저장)",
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
    parser.add_argument(
        "--length",
        choices=["short", "medium", "long"],
        default="medium",
        help="목표 글 분량 (short: 1,000~1,500자, medium: 2,500~3,500자, long: 3,500~5,000자 / 기본값: medium)",
    )
    parser.add_argument(
        "--convert",
        action="store_true",
        help="마크다운(.md) 대신 브라우저에서 열어 복사·붙여넣기할 수 있는 HTML(.html) 파일로 저장합니다.",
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
        print(f"  BLOG_PROVIDER  : {values.get('BLOG_PROVIDER', 'gemini')}")
        print(f"  BLOG_CATEGORY  : {values.get('BLOG_CATEGORY', 'IT/AI')}")
        print(f"  TOPIC_COUNT    : {values.get('TOPIC_COUNT', '3')}")
        print(f"  RSS_URL        : {values.get('RSS_URL') or '없음'}")
        print(f"  RSS_LIMIT      : {values.get('RSS_LIMIT', '5')}")
        print(f"  OUTPUT_DIR     : {values.get('OUTPUT_DIR', 'output')}")
        print(f"  OUTPUT_FORMAT  : {values.get('OUTPUT_FORMAT', 'md')}")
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


def run_convert_command(argv: Sequence[str]) -> int:
    parser = build_convert_parser()
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    target = args.target or settings.output_dir

    try:
        converted = convert_markdown_target(target, output_dir=args.output_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"[오류] {exc}", file=sys.stderr)
        return 1

    if not converted:
        print(f"변환할 마크다운(.md) 파일이 없습니다: {target}")
        return 0

    print(f"HTML 변환 완료 ({len(converted)}건):")
    for html_path in converted:
        print(f"  -> {html_path}")
    return 0


def execute_generation(options: GenerateOptions, settings: Settings) -> int:
    output_dir = options.output_dir or settings.output_dir
    provider_names = resolve_providers(options.provider)

    if options.provider == "both" and options.model:
        print("[안내] 두 API를 함께 쓸 때는 모델 지정이 무시되고 각 프로바이더의 기본 모델을 사용합니다.")

    rss_items: list[dict[str, str]] | None = None
    if options.rss_url:
        print(f"RSS 피드 수집 중: {options.rss_url}")
        rss_items = fetch_rss_items(options.rss_url, limit=options.rss_limit)
        print(f"수집된 RSS 항목: {len(rss_items)}건")

    saved_topics = load_topics(topics_path_for(settings.env_file)) if options.selected_topics else []

    exit_code = 0
    for provider_name in provider_names:
        model_override = options.model if options.provider != "both" else None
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

        if options.selected_topics:
            topic_jobs = list(options.selected_topics)
        elif options.topic:
            topic_jobs = [(options.topic, options.category)]
        else:
            print(f"주제 영역 '{options.category}'에 대한 글감 {options.count}개 추천 중...")
            try:
                recommended = generator.generate_topics(
                    category=options.category,
                    count=options.count,
                    reference_items=rss_items,
                )
            except Exception as exc:
                print(f"[오류] [{provider.name}] 글감 추천 실패: {exc}", file=sys.stderr)
                exit_code = 1
                continue
            if not recommended:
                print("추천된 글감이 없습니다.")
                continue

            added = remember_topics(
                recommended,
                category=options.category,
                provider=provider.name,
                path=topics_path_for(settings.env_file),
                references=rss_items,
            )
            print("추천 글감 목록:")
            for idx, topic in enumerate(recommended, start=1):
                print(f"  {idx}. {topic}")
            if added:
                print(f"추천 글감 {added}개를 기억했습니다. 다음 실행에서 이 제목으로 글을 쓸 수 있습니다.")
            else:
                print("추천 글감은 이미 저장되어 있습니다.")
            topic_jobs = [(topic, options.category) for topic in recommended]

        if options.topics_only:
            continue

        for idx, (topic, category) in enumerate(topic_jobs, start=1):
            print(f"[{idx}/{len(topic_jobs)}] 본문 작성 중: {topic}")
            references = rss_items or find_references(saved_topics, topic, category)
            if references and not rss_items:
                print(f"  저장된 RSS 자료 {len(references)}건 참고")
            try:
                result = generator.generate_and_save_post(
                    topic_title=topic,
                    category=category,
                    output_dir=output_dir,
                    length=options.length,
                    convert_html=options.convert_html,
                    reference_items=references,
                )
                mark_topic_written(topic, category, topics_path_for(settings.env_file))
                print(f"  -> 저장 완료: {result.output_path}")
            except Exception as exc:
                print(f"  -> 오류 발생: {exc}", file=sys.stderr)

    return exit_code


def run_generate_command(argv: Sequence[str]) -> int:
    parser = build_generate_parser()
    args = parser.parse_args(argv)

    if args.count < 1:
        parser.error("--count는 1 이상이어야 합니다.")

    env_path = ensure_env_initialized()
    settings = Settings.from_env(env_path=env_path)
    options = GenerateOptions(
        provider=args.provider,
        model=args.model,
        category=args.category,
        topic=args.topic,
        count=args.count,
        rss_url=args.rss_url,
        rss_limit=args.rss_limit,
        output_dir=args.output_dir or settings.output_dir,
        topics_only=args.topics_only,
        length=args.length,
        convert_html=args.convert or settings.output_format == "html",
    )
    return execute_generation(options, settings)


def run_interactive_command() -> int:
    env_path = ensure_env_initialized()
    settings = Settings.from_env(env_path=env_path)

    def reload_settings() -> Settings:
        return Settings.from_env(env_path=get_env_file_path())

    def run_config() -> None:
        run_config_wizard(env_path=get_env_file_path())

    def execute(options: GenerateOptions) -> int:
        return execute_generation(options, Settings.from_env(env_path=get_env_file_path()))

    def load_saved_topics():
        latest = Settings.from_env(env_path=get_env_file_path())
        return load_topics(topics_path_for(latest.env_file))

    def save_preferences(updates: dict[str, str]) -> None:
        path = get_env_file_path()
        values = read_env_values(path)
        values.update(updates)
        save_env_values(values, path)

    return run_interactive_menu(
        settings=settings,
        reload_settings=reload_settings,
        run_config=run_config,
        load_saved_topics=load_saved_topics,
        save_settings=save_preferences,
        execute=execute,
    )


def main(argv: Sequence[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)

    if raw_args and raw_args[0] == "config":
        return run_config_command(raw_args[1:])

    if raw_args and raw_args[0] == "models":
        return run_models_command(raw_args[1:])

    if raw_args and raw_args[0] == "convert":
        return run_convert_command(raw_args[1:])

    if not raw_args or raw_args[0] in {"menu", "interactive"}:
        return run_interactive_command()

    if raw_args[0] == "generate":
        return run_generate_command(raw_args[1:])

    return run_generate_command(raw_args)


if __name__ == "__main__":
    raise SystemExit(main())
