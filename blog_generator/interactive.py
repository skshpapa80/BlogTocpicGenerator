from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .config import Settings
from .providers import SUPPORTED_PROVIDERS, create_provider, is_text_generation_model
from .topics_store import SavedTopic, load_topics, topics_path_for

InputFn = Callable[[str], str]
PrintFn = Callable[[str], None]
ListModelsFn = Callable[[str, str], list[str]]
ExecuteFn = Callable[["GenerateOptions"], int]
LoadTopicsFn = Callable[[], list[SavedTopic]]

_PROVIDER_BY_KEY = {
    "1": "gemini",
    "2": "nvidia",
    "3": "both",
}
_PROVIDER_LABELS = {
    "gemini": "Gemini",
    "nvidia": "Build NVIDIA",
    "both": "Gemini + Build NVIDIA",
}
_MAX_UNFILTERED_MODELS = 40


@dataclass(frozen=True)
class GenerateOptions:
    provider: str
    model: str | None
    category: str
    topic: str | None
    count: int
    rss_url: str | None
    rss_limit: int
    output_dir: str
    topics_only: bool
    selected_topics: tuple[tuple[str, str], ...] = ()


def list_provider_models(settings: Settings, provider_name: str, keyword: str = "") -> list[str]:
    """텍스트 생성에 쓸 수 있는 모델 ID를 조회하고 키워드로 거릅니다."""
    provider = create_provider(provider_name=provider_name, settings=settings)
    models = [model_id for model_id in provider.list_models() if is_text_generation_model(model_id)]
    needle = keyword.strip().lower()
    if needle:
        models = [model_id for model_id in models if needle in model_id.lower()]
    return models


def run_interactive_menu(
    *,
    settings: Settings,
    input_fn: InputFn = input,
    print_fn: PrintFn = print,
    reload_settings: Callable[[], Settings] | None = None,
    run_config: Callable[[], None] | None = None,
    list_models: ListModelsFn | None = None,
    load_saved_topics: LoadTopicsFn | None = None,
    execute: ExecuteFn,
) -> int:
    """번호 메뉴로 설정을 고른 뒤 블로그 글 생성을 실행합니다."""
    current = settings
    model_lister = list_models or (
        lambda provider_name, keyword: list_provider_models(current, provider_name, keyword)
    )
    topic_loader = load_saved_topics or (lambda: load_topics(topics_path_for(current.env_file)))

    print_fn("")
    print_fn("블로그 글 생성기")
    print_fn("번호로 단계를 고르면 마지막 확인 후 실행합니다. 0을 입력하면 메인 메뉴로 돌아갑니다.")

    try:
        while True:
            saved_topics = topic_loader()
            menu_choices = [
                ("1", "글 생성 시작"),
                ("2", "API 키 / 모델 설정"),
                ("3", "사용 가능한 모델 조회"),
            ]
            if saved_topics:
                menu_choices.append(("4", f"저장해 둔 글감으로 글 작성 ({len(saved_topics)}개)"))
            menu_choices.append(("0", "종료"))
            choice = _choose(print_fn, input_fn, "메인 메뉴", menu_choices)
            if choice == "0":
                print_fn("종료합니다.")
                return 0
            if choice == "2":
                if run_config is None:
                    print_fn("이 화면에서는 설정 변경을 지원하지 않습니다.")
                    continue
                run_config()
                if reload_settings is not None:
                    current = reload_settings()
                    model_lister = list_models or (
                        lambda provider_name, keyword, latest=current: list_provider_models(
                            latest, provider_name, keyword
                        )
                    )
                continue
            if choice == "3":
                _browse_models(print_fn, input_fn, model_lister)
                continue

            options = _collect_generate_options(
                print_fn,
                input_fn,
                current,
                model_lister,
                topic_loader,
                preset_topic_mode="saved" if choice == "4" else None,
            )
            if options is None:
                continue
            execute(options)
            print_fn("")
            print_fn("생성이 끝났습니다. 메인 메뉴로 돌아갑니다.")
    except (KeyboardInterrupt, EOFError):
        print_fn("")
        print_fn("종료합니다.")
        return 0


def _collect_generate_options(
    print_fn: PrintFn,
    input_fn: InputFn,
    settings: Settings,
    list_models: ListModelsFn,
    load_saved_topics: LoadTopicsFn,
    preset_topic_mode: str | None = None,
) -> GenerateOptions | None:
    while True:
        step = 1

        def next_step(text: str) -> str:
            nonlocal step
            title = f"단계 {step}. {text}"
            step += 1
            return title

        provider = _choose_provider(print_fn, input_fn, next_step("사용할 AI"))
        if provider is None:
            return None

        model: str | None = None
        if provider != "both":
            model = _choose_model(
                print_fn,
                input_fn,
                settings,
                provider,
                list_models,
                next_step("모델"),
            )
            if model is _CANCELLED:
                return None

        saved_topics = load_saved_topics()
        topic_choices = [
            ("1", "AI가 글감을 추천"),
            ("2", "글감 제목을 직접 입력"),
        ]
        if saved_topics:
            topic_choices.append(("3", f"저장해 둔 글감 ({len(saved_topics)}개)"))
        topic_choices.append(("0", "메인 메뉴"))

        if preset_topic_mode == "saved":
            if not saved_topics:
                print_fn("저장해 둔 글감이 없습니다.")
                return None
            topic_mode = "3"
        else:
            topic_mode = _choose(print_fn, input_fn, next_step("글감"), topic_choices)
            if topic_mode == "0":
                return None

        topic: str | None = None
        selected_topics: tuple[tuple[str, str], ...] = ()
        count = 3
        rss_url: str | None = None
        rss_limit = 5
        topics_only = False
        category = ""

        if topic_mode == "3":
            selected_topics = _pick_saved_topics(print_fn, input_fn, saved_topics)
            if selected_topics is None:
                return None
            category = ", ".join(dict.fromkeys(item_category for _, item_category in selected_topics))
        elif topic_mode == "1":
            print_fn("")
            print_fn(f"[{next_step('주제 영역')}]")
            category = _read_required(print_fn, input_fn, "주제 영역 (예: IT/AI, 파이썬 개발): ") or ""
            if not category:
                return None
            print_fn("")
            print_fn(f"[{next_step('추천 개수')}]")
            count_text = _read_int(
                print_fn,
                input_fn,
                "추천받을 글감 개수 [3]: ",
                default=3,
                label="글감 개수",
            )
            if count_text is None:
                return None
            count = count_text

            rss_choice = _choose(
                print_fn,
                input_fn,
                next_step("RSS 참고"),
                [
                    ("1", "사용하지 않음"),
                    ("2", "RSS URL 입력"),
                    ("0", "메인 메뉴"),
                ],
            )
            if rss_choice == "0":
                return None
            if rss_choice == "2":
                rss_url = _read_required(print_fn, input_fn, "RSS URL: ")
                if rss_url is None:
                    return None
                limit_text = _read_int(
                    print_fn,
                    input_fn,
                    "가져올 RSS 항목 수 [5]: ",
                    default=5,
                    label="RSS 항목 수",
                )
                if limit_text is None:
                    return None
                rss_limit = limit_text

            action = _choose(
                print_fn,
                input_fn,
                next_step("실행 내용"),
                [
                    ("1", "글감만 추천"),
                    ("2", "추천 글감으로 본문까지 작성"),
                    ("0", "메인 메뉴"),
                ],
            )
            if action == "0":
                return None
            topics_only = action == "1"
        elif topic_mode == "2":
            print_fn("")
            print_fn(f"[{next_step('주제 영역')}]")
            category = _read_required(print_fn, input_fn, "주제 영역 (예: IT/AI, 파이썬 개발): ") or ""
            if not category:
                return None
            print_fn("")
            print_fn(f"[{next_step('글감 제목')}]")
            topic = _read_required(print_fn, input_fn, "글감 제목: ")
            if topic is None:
                return None

        print_fn("")
        print_fn(f"[{next_step('저장 경로')}]")
        output_dir = _read_required(
            print_fn,
            input_fn,
            f"저장 경로 [{settings.output_dir}]: ",
            allow_blank=True,
            blank_value=settings.output_dir,
        )
        if output_dir is None:
            return None

        options = GenerateOptions(
            provider=provider,
            model=model,
            category=category,
            topic=topic,
            count=count,
            rss_url=rss_url,
            rss_limit=rss_limit,
            output_dir=output_dir,
            topics_only=topics_only,
            selected_topics=selected_topics,
        )
        confirmed = _confirm(print_fn, input_fn, settings, options, next_step("확인"))
        if confirmed == "run":
            return options
        if confirmed == "cancel":
            return None


_CANCELLED = object()


def _pick_saved_topics(
    print_fn: PrintFn,
    input_fn: InputFn,
    saved_topics: list[SavedTopic],
) -> tuple[tuple[str, str], ...] | None:
    print_fn("")
    print_fn("[저장해 둔 글감]")
    for index, topic in enumerate(saved_topics, start=1):
        status = "작성함" if topic.written else "미작성"
        provider = topic.provider or "추천"
        when = f", {topic.created_at}" if topic.created_at else ""
        print_fn(f"  {index}. [{topic.category}] {topic.title} ({provider}, {status}{when})")
    print_fn("  0. 메인 메뉴")

    while True:
        raw = input_fn("번호 (여러 개는 1,3 / 전체는 a): ").strip()
        if raw == "0":
            return None
        indexes = _parse_topic_selection(raw, len(saved_topics))
        if indexes is None:
            print_fn("목록에 있는 번호를 입력하세요. 여러 개는 쉼표로 구분합니다.")
            continue
        return tuple((saved_topics[index].title, saved_topics[index].category) for index in indexes)


def _parse_topic_selection(raw: str, count: int) -> list[int] | None:
    if raw.lower() == "a":
        return list(range(count))
    indexes: list[int] = []
    for part in raw.split(","):
        piece = part.strip()
        if not piece.isdigit():
            return None
        number = int(piece)
        if number < 1 or number > count:
            return None
        if number - 1 not in indexes:
            indexes.append(number - 1)
    return indexes or None


def _choose_provider(print_fn: PrintFn, input_fn: InputFn, title: str) -> str | None:
    choice = _choose(
        print_fn,
        input_fn,
        title,
        [
            ("1", "Gemini"),
            ("2", "Build NVIDIA"),
            ("3", "Gemini와 Build NVIDIA 모두 (기본 모델로 비교)"),
            ("0", "메인 메뉴"),
        ],
    )
    if choice == "0":
        return None
    return _PROVIDER_BY_KEY[choice]


def _choose_model(
    print_fn: PrintFn,
    input_fn: InputFn,
    settings: Settings,
    provider: str,
    list_models: ListModelsFn,
    title: str,
) -> str | None | object:
    default_model = settings.gemini_model if provider == "gemini" else settings.nvidia_model
    while True:
        choice = _choose(
            print_fn,
            input_fn,
            title,
            [
                ("1", f"기본 모델 사용 ({default_model})"),
                ("2", "목록에서 고르기"),
                ("3", "모델 ID 직접 입력"),
                ("0", "메인 메뉴"),
            ],
        )
        if choice == "0":
            return _CANCELLED
        if choice == "1":
            return None
        if choice == "3":
            model_id = _read_required(print_fn, input_fn, "모델 ID: ")
            if model_id is None:
                return _CANCELLED
            return model_id

        picked = _pick_model_from_list(print_fn, input_fn, provider, list_models)
        if picked is _CANCELLED:
            return _CANCELLED
        if picked:
            return picked


def _pick_model_from_list(
    print_fn: PrintFn,
    input_fn: InputFn,
    provider: str,
    list_models: ListModelsFn,
) -> str | None | object:
    while True:
        keyword = input_fn("필터 키워드 (Enter는 전체, 예: qwen / 0은 메인 메뉴): ").strip()
        if keyword == "0":
            return _CANCELLED
        try:
            models = list_models(provider, keyword)
        except Exception as exc:
            print_fn(f"모델 목록 조회 실패: {exc}")
            return None

        if not models:
            print_fn("조건에 맞는 모델이 없습니다. 다른 키워드를 입력하세요.")
            continue
        if len(models) > _MAX_UNFILTERED_MODELS and not keyword:
            print_fn(
                f"모델이 {len(models)}개입니다. 키워드를 입력해 목록을 좁혀 주세요. "
                "예: qwen, llama, gemini, nemotron"
            )
            continue

        print_fn("")
        print_fn(f"{_PROVIDER_LABELS[provider]} 모델")
        for index, model_id in enumerate(models, start=1):
            print_fn(f"  {index}. {model_id}")
        print_fn("  0. 모델 선택으로 돌아가기")
        selected = input_fn("모델 번호: ").strip()
        if selected == "0":
            return None
        if selected.isdigit() and 1 <= int(selected) <= len(models):
            return models[int(selected) - 1]
        print_fn("올바른 번호를 입력하세요.")


def _confirm(
    print_fn: PrintFn,
    input_fn: InputFn,
    settings: Settings,
    options: GenerateOptions,
    title: str,
) -> str:
    model_label = _model_label(settings, options)
    if options.selected_topics:
        topic_label = " / ".join(title for title, _ in options.selected_topics)
    elif options.topic:
        topic_label = options.topic
    elif options.topics_only:
        topic_label = f"AI 추천 {options.count}개 (본문 작성 안 함)"
    else:
        topic_label = f"AI 추천 {options.count}개 후 본문 작성"
    rss_label = options.rss_url or "사용 안 함"
    action_label = "글감만 추천" if options.topics_only else "본문까지 작성"

    print_fn("")
    print_fn("----- 실행 내용 -----")
    print_fn(f"프로바이더 : {_PROVIDER_LABELS[options.provider]}")
    print_fn(f"모델       : {model_label}")
    print_fn(f"주제 영역  : {options.category}")
    print_fn(f"글감       : {topic_label}")
    print_fn(f"RSS        : {rss_label}")
    if options.rss_url:
        print_fn(f"RSS 항목   : {options.rss_limit}")
    print_fn(f"작업       : {action_label}")
    print_fn(f"저장 경로  : {options.output_dir}")
    print_fn("---------------------")

    choice = _choose(
        print_fn,
        input_fn,
        title,
        [
            ("1", "이 설정으로 실행"),
            ("2", "처음부터 다시 입력"),
            ("0", "메인 메뉴"),
        ],
    )
    if choice == "1":
        return "run"
    if choice == "2":
        return "retry"
    return "cancel"


def _model_label(settings: Settings, options: GenerateOptions) -> str:
    if options.provider == "both":
        return f"Gemini {settings.gemini_model} / NVIDIA {settings.nvidia_model}"
    if options.model:
        return options.model
    if options.provider == "gemini":
        return settings.gemini_model
    return settings.nvidia_model


def _browse_models(print_fn: PrintFn, input_fn: InputFn, list_models: ListModelsFn) -> None:
    choice = _choose(
        print_fn,
        input_fn,
        "모델 조회",
        [
            ("1", "Gemini"),
            ("2", "Build NVIDIA"),
            ("3", "둘 다"),
            ("0", "메인 메뉴"),
        ],
    )
    if choice == "0":
        return
    providers = list(SUPPORTED_PROVIDERS) if choice == "3" else [_PROVIDER_BY_KEY[choice]]
    keyword = input_fn("필터 키워드 (Enter는 전체): ").strip()
    for provider_name in providers:
        print_fn("")
        print_fn(f"=== [{_PROVIDER_LABELS[provider_name]}] 사용 가능한 모델 ===")
        try:
            models = list_models(provider_name, keyword)
        except Exception as exc:
            print_fn(f"모델 목록 조회 실패: {exc}")
            continue
        if not models:
            print_fn("조건에 맞는 모델이 없습니다.")
            continue
        for model_id in models:
            print_fn(f"  - {model_id}")


def _choose(
    print_fn: PrintFn,
    input_fn: InputFn,
    title: str,
    choices: list[tuple[str, str]],
) -> str:
    valid = {key for key, _ in choices}
    while True:
        print_fn("")
        print_fn(f"[{title}]")
        for key, label in choices:
            print_fn(f"  {key}. {label}")
        selected = input_fn("선택: ").strip()
        if selected in valid:
            return selected
        print_fn("올바른 번호를 입력하세요.")


def _read_required(
    print_fn: PrintFn,
    input_fn: InputFn,
    prompt: str,
    *,
    allow_blank: bool = False,
    blank_value: str = "",
) -> str | None:
    while True:
        value = input_fn(prompt).strip()
        if value == "0":
            return None
        if value:
            return value
        if allow_blank:
            return blank_value
        print_fn("값을 입력하세요. 0을 입력하면 메인 메뉴로 돌아갑니다.")


def _read_int(
    print_fn: PrintFn,
    input_fn: InputFn,
    prompt: str,
    *,
    default: int,
    label: str,
) -> int | None:
    while True:
        value = input_fn(prompt).strip()
        if value == "0":
            return None
        if not value:
            return default
        if value.isdigit() and int(value) >= 1:
            return int(value)
        print_fn(f"{label}는 1 이상의 숫자여야 합니다.")
