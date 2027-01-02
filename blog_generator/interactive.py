from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import Settings
from .providers import create_provider, is_text_generation_model
from .storage import convert_markdown_file
from .topics_store import SavedTopic, load_topics, topics_path_for

InputFn = Callable[[str], str]
PrintFn = Callable[[str], None]
ListModelsFn = Callable[[str, str], list[str]]
ExecuteFn = Callable[["GenerateOptions"], int]
LoadTopicsFn = Callable[[], list[SavedTopic]]
SaveSettingsFn = Callable[[dict[str, str]], None]


@dataclass
class _Session:
    provider: str
    model: str | None = None
    topic: str | None = None
    selected_topics: tuple[tuple[str, str], ...] = ()
    convert_html: bool = False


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
    length: str = "medium"
    convert_html: bool = False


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
    save_settings: SaveSettingsFn | None = None,
    execute: ExecuteFn,
) -> int:
    """모델과 글감을 고른 뒤 제목만 쓰거나 본문까지 작성합니다."""
    current = settings
    model_lister = list_models or (
        lambda provider_name, keyword: list_provider_models(current, provider_name, keyword)
    )
    topic_loader = load_saved_topics or (lambda: load_topics(topics_path_for(current.env_file)))
    session = _Session(
        provider=current.provider if current.provider in _PROVIDER_LABELS else "gemini",
        convert_html=current.output_format == "html",
    )

    print_fn("")
    print_fn("블로그 글 생성기")
    print_fn("주제, 추천 개수, RSS, 저장 경로, API 키는 환경설정에서 바꿉니다.")

    try:
        while True:
            _print_status(print_fn, current, session)
            choice = _choose(
                print_fn,
                input_fn,
                "메인 메뉴",
                [
                    ("1", "모델 선택"),
                    ("2", "글감 입력"),
                    ("3", "글 제목만 작성"),
                    ("4", "글까지 작성"),
                    ("5", "환경설정"),
                    ("6", "출력 형식 선택 (MD / HTML)"),
                    ("7", "기존 MD 파일 HTML 변환"),
                    ("0", "종료"),
                ],
            )
            if choice == "0":
                print_fn("종료합니다.")
                return 0
            if choice == "1":
                _select_model(
                    print_fn,
                    input_fn,
                    current,
                    session,
                    model_lister,
                    save_settings,
                )
                if reload_settings is not None and save_settings is not None:
                    current = reload_settings()
                continue
            if choice == "2":
                _edit_topic(print_fn, input_fn, session, topic_loader)
                continue
            if choice == "5":
                if run_config is None:
                    print_fn("이 화면에서는 환경설정을 지원하지 않습니다.")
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
            if choice == "6":
                _select_output_format(print_fn, input_fn, session, save_settings)
                if reload_settings is not None and save_settings is not None:
                    current = reload_settings()
                continue
            if choice == "7":
                _convert_existing_markdown(print_fn, input_fn, current.output_dir)
                continue

            options = _options_for_action(current, session, topics_only=choice == "3")
            if _confirm(print_fn, input_fn, current, options, "실행") != "run":
                continue
            execute(options)
            print_fn("")
            print_fn("생성이 끝났습니다. 메인 메뉴로 돌아갑니다.")
    except (KeyboardInterrupt, EOFError):
        print_fn("")
        print_fn("종료합니다.")
        return 0


def _print_status(print_fn: PrintFn, settings: Settings, session: _Session) -> None:
    print_fn("")
    print_fn(f"모델: {_session_model_label(settings, session)}")
    print_fn(f"글감: {_session_topic_label(session)}")
    fmt_label = "HTML (.html)" if session.convert_html else "Markdown (.md)"
    rss = settings.rss_url or "없음"
    print_fn(
        f"환경설정: 주제 {settings.category} / 추천 {settings.topic_count}개 / "
        f"RSS {rss} / 저장 {settings.output_dir} / 형식 {fmt_label}"
    )


def _select_output_format(
    print_fn: PrintFn,
    input_fn: InputFn,
    session: _Session,
    save_settings: SaveSettingsFn | None,
) -> None:
    choice = _choose(
        print_fn,
        input_fn,
        "출력 형식 선택",
        [
            ("1", "Markdown (.md)"),
            ("2", "HTML (.html) - 브라우저에서 열어 블로그 에디터에 복사·붙여넣기용"),
            ("0", "메인 메뉴"),
        ],
    )
    if choice == "0":
        return
    session.convert_html = choice == "2"
    fmt_value = "html" if session.convert_html else "md"
    if save_settings is not None:
        save_settings({"OUTPUT_FORMAT": fmt_value})
    label = "HTML (.html)" if session.convert_html else "Markdown (.md)"
    print_fn(f"출력 형식을 {label}로 변경했습니다.")


def _convert_existing_markdown(
    print_fn: PrintFn,
    input_fn: InputFn,
    output_dir: str,
) -> None:
    out_path = Path(output_dir)
    md_files = (
        sorted(out_path.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
        if out_path.exists()
        else []
    )
    if not md_files:
        print_fn(f"변환할 마크다운(.md) 파일이 없습니다: {out_path}")
        return

    print_fn("")
    print_fn(f"[변환할 MD 파일 선택 ({out_path})]")
    for index, md_file in enumerate(md_files, start=1):
        print_fn(f"  {index}. {md_file.name}")
    print_fn("  0. 메인 메뉴")

    while True:
        raw = input_fn("번호 (여러 개는 1,3 / 전체는 a): ").strip()
        if raw == "0":
            return
        indexes = _parse_topic_selection(raw, len(md_files))
        if indexes is None:
            print_fn("목록에 있는 번호를 입력하세요. 여러 개는 쉼표로 구분합니다.")
            continue
        for idx in indexes:
            html_path = convert_markdown_file(md_files[idx])
            print_fn(f"  -> 변환 완료: {html_path}")
        return


def _select_model(
    print_fn: PrintFn,
    input_fn: InputFn,
    settings: Settings,
    session: _Session,
    list_models: ListModelsFn,
    save_settings: SaveSettingsFn | None,
) -> None:
    provider = _choose_provider(print_fn, input_fn, "모델 선택")
    if provider is None:
        return
    model: str | None = None
    if provider != "both":
        picked = _choose_model(print_fn, input_fn, settings, provider, list_models, "모델")
        if picked is _CANCELLED:
            return
        if isinstance(picked, str):
            model = picked
    session.provider = provider
    session.model = model
    if save_settings is None:
        return
    updates = {"BLOG_PROVIDER": provider}
    if provider == "gemini" and model:
        updates["GEMINI_MODEL"] = model
    elif provider == "nvidia" and model:
        updates["NVIDIA_MODEL"] = model
    save_settings(updates)


def _edit_topic(
    print_fn: PrintFn,
    input_fn: InputFn,
    session: _Session,
    load_saved_topics: LoadTopicsFn,
) -> None:
    saved = load_saved_topics()
    choices = [("1", "제목 직접 입력")]
    if saved:
        choices.append(("2", f"저장해 둔 글감에서 선택 ({len(saved)}개)"))
    choices.extend(
        [
            ("3", "입력한 글감 지우기"),
            ("0", "메인 메뉴"),
        ]
    )
    choice = _choose(print_fn, input_fn, "글감 입력", choices)
    if choice == "0":
        return
    if choice == "3":
        session.topic = None
        session.selected_topics = ()
        print_fn("입력한 글감을 지웠습니다.")
        return
    if choice == "2":
        picked = _pick_saved_topics(print_fn, input_fn, saved)
        if picked:
            session.topic = None
            session.selected_topics = picked
        return
    title = _read_required(print_fn, input_fn, "글감 제목: ")
    if title:
        session.topic = title
        session.selected_topics = ()


def _options_for_action(settings: Settings, session: _Session, *, topics_only: bool) -> GenerateOptions:
    model = None if session.provider == "both" else session.model
    if topics_only or (session.topic is None and not session.selected_topics):
        return GenerateOptions(
            provider=session.provider,
            model=model,
            category=settings.category,
            topic=None,
            count=settings.topic_count,
            rss_url=settings.rss_url,
            rss_limit=settings.rss_limit,
            output_dir=settings.output_dir,
            topics_only=topics_only,
            convert_html=session.convert_html,
        )
    if session.selected_topics and session.topic is None:
        categories = list(dict.fromkeys(category for _, category in session.selected_topics))
        return GenerateOptions(
            provider=session.provider,
            model=model,
            category=", ".join(categories),
            topic=None,
            count=settings.topic_count,
            rss_url=None,
            rss_limit=settings.rss_limit,
            output_dir=settings.output_dir,
            topics_only=False,
            selected_topics=session.selected_topics,
            convert_html=session.convert_html,
        )
    return GenerateOptions(
        provider=session.provider,
        model=model,
        category=settings.category,
        topic=session.topic,
        count=settings.topic_count,
        rss_url=None,
        rss_limit=settings.rss_limit,
        output_dir=settings.output_dir,
        topics_only=False,
        convert_html=session.convert_html,
    )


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


def _session_model_label(settings: Settings, session: _Session) -> str:
    if session.provider == "both":
        return f"Gemini {settings.gemini_model} / NVIDIA {settings.nvidia_model}"
    model = session.model or (settings.gemini_model if session.provider == "gemini" else settings.nvidia_model)
    return f"{_PROVIDER_LABELS[session.provider]} / {model}"


def _session_topic_label(session: _Session) -> str:
    if session.selected_topics:
        return " / ".join(title for title, _ in session.selected_topics)
    return session.topic or "없음 (글 제목만 작성 시 AI가 추천)"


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
    if options.selected_topics:
        rss_label = "글감과 함께 저장된 자료 (있는 경우)"
    else:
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
    print_fn(f"출력 형식  : {'HTML (.html)' if options.convert_html else 'Markdown (.md)'}")
    print_fn(f"저장 경로  : {options.output_dir}")
    print_fn("---------------------")

    choice = _choose(
        print_fn,
        input_fn,
        title,
        [
            ("1", "실행"),
            ("0", "취소"),
        ],
    )
    if choice == "1":
        return "run"
    return "cancel"


def _model_label(settings: Settings, options: GenerateOptions) -> str:
    if options.provider == "both":
        return f"Gemini {settings.gemini_model} / NVIDIA {settings.nvidia_model}"
    if options.model:
        return options.model
    if options.provider == "gemini":
        return settings.gemini_model
    return settings.nvidia_model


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
