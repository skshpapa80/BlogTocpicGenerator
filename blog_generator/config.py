from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from dotenv import dotenv_values, load_dotenv

APP_DIR_NAME = "BlogTopicGenerator"
# 오타가 있던 옛 이름. 이 폴더에 설정을 저장해 둔 사용자를 위해 계속 읽습니다.
LEGACY_APP_DIR_NAME = "BlogTocpicGenerator"
ENV_PATH_OVERRIDE_VAR = "BLOG_GENERATOR_ENV_FILE"

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_NVIDIA_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"
DEFAULT_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_OUTPUT_DIR = "output"
DEFAULT_OUTPUT_FORMAT = "md"
DEFAULT_PROVIDER = "gemini"
DEFAULT_CATEGORY = "IT/AI"
DEFAULT_TOPIC_COUNT = 3
DEFAULT_RSS_LIMIT = 5


def get_env_file_path() -> Path:
    """프로젝트 폴더 외부의 사용자 설정 경로에 있는 .env 파일 경로를 반환합니다.

    새 이름의 폴더에 .env가 없고 옛 이름의 폴더에만 있으면 옛 경로를 반환합니다.
    """
    override = os.getenv(ENV_PATH_OVERRIDE_VAR)
    if override:
        return Path(override).expanduser()

    appdata = os.getenv("APPDATA") if os.name == "nt" else None
    base_dir = Path(appdata) if appdata else Path.home() / ".config"

    env_path = base_dir / APP_DIR_NAME / ".env"
    legacy_path = base_dir / LEGACY_APP_DIR_NAME / ".env"
    if not env_path.exists() and legacy_path.exists():
        return legacy_path
    return env_path


def mask_secret(value: str | None) -> str:
    """API 키 출력 시 앞/뒤 일부만 남기고 마스킹합니다."""
    if not value:
        return "미설정"
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


def read_env_values(env_path: Path | None = None) -> dict[str, str]:
    """외부 .env 파일에서 키-값 딕셔너리를 읽어옵니다."""
    path = env_path or get_env_file_path()
    if not path.exists():
        return {}
    raw = dotenv_values(path)
    return {k: v for k, v in raw.items() if k and v is not None}


def save_env_values(values: dict[str, str], env_path: Path | None = None) -> Path:
    """키-값 딕셔너리를 외부 .env 파일에 저장합니다."""
    path = env_path or get_env_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    ordered_keys = [
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
        "NVIDIA_API_KEY",
        "NVIDIA_MODEL",
        "NVIDIA_BASE_URL",
        "OUTPUT_DIR",
        "OUTPUT_FORMAT",
        "BLOG_PROVIDER",
        "BLOG_CATEGORY",
        "TOPIC_COUNT",
        "RSS_URL",
        "RSS_LIMIT",
    ]
    lines: list[str] = []
    written: set[str] = set()

    for key in ordered_keys:
        if key in values:
            lines.append(f"{key}={values[key]}")
            written.add(key)

    for key, val in values.items():
        if key not in written:
            lines.append(f"{key}={val}")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run_config_wizard(
    env_path: Path | None = None,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
) -> Path:
    """대화형으로 API 키 및 모델 설정을 입력받아 외부 .env 파일을 생성/업데이트합니다."""
    path = env_path or get_env_file_path()
    existing = read_env_values(path)

    print_fn(f"\n[설정] API 키 설정 파일 경로: {path}")
    print_fn("값을 입력하지 않고 Enter를 누르면 기존 값(또는 기본값)이 유지됩니다.\n")

    gemini_existing = existing.get("GEMINI_API_KEY", "")
    nvidia_existing = existing.get("NVIDIA_API_KEY", "")
    gemini_model_existing = existing.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    nvidia_model_existing = existing.get("NVIDIA_MODEL", DEFAULT_NVIDIA_MODEL)

    gemini_input = input_fn(
        f"GEMINI_API_KEY [{mask_secret(gemini_existing)}]: "
    ).strip()
    nvidia_input = input_fn(
        f"NVIDIA_API_KEY [{mask_secret(nvidia_existing)}]: "
    ).strip()
    gemini_model_input = input_fn(
        f"GEMINI_MODEL [{gemini_model_existing}]: "
    ).strip()
    nvidia_model_input = input_fn(
        f"NVIDIA_MODEL [{nvidia_model_existing}]: "
    ).strip()

    category_existing = existing.get("BLOG_CATEGORY", DEFAULT_CATEGORY)
    count_existing = existing.get("TOPIC_COUNT", str(DEFAULT_TOPIC_COUNT))
    rss_existing = existing.get("RSS_URL", "")
    rss_limit_existing = existing.get("RSS_LIMIT", str(DEFAULT_RSS_LIMIT))
    output_existing = existing.get("OUTPUT_DIR", DEFAULT_OUTPUT_DIR)
    provider_existing = existing.get("BLOG_PROVIDER", DEFAULT_PROVIDER)

    category_input = input_fn(f"주제 영역 [{category_existing}]: ").strip()
    count_input = input_fn(f"추천 글감 개수 [{count_existing}]: ").strip()
    rss_input = input_fn(f"RSS URL [{rss_existing or '없음'}] (- 입력 시 해제): ").strip()
    rss_limit_input = input_fn(f"RSS 항목 수 [{rss_limit_existing}]: ").strip()
    output_input = input_fn(f"저장 경로 [{output_existing}]: ").strip()

    updated = dict(existing)
    updated["GEMINI_API_KEY"] = gemini_input or gemini_existing
    updated["NVIDIA_API_KEY"] = nvidia_input or nvidia_existing
    updated["GEMINI_MODEL"] = gemini_model_input or gemini_model_existing
    updated["NVIDIA_MODEL"] = nvidia_model_input or nvidia_model_existing
    updated["BLOG_PROVIDER"] = provider_existing if provider_existing in {"gemini", "nvidia", "both"} else DEFAULT_PROVIDER
    updated["BLOG_CATEGORY"] = category_input or category_existing or DEFAULT_CATEGORY
    updated["TOPIC_COUNT"] = _stored_positive_int(count_input, count_existing, DEFAULT_TOPIC_COUNT)
    if rss_input == "-":
        updated["RSS_URL"] = ""
    else:
        updated["RSS_URL"] = rss_existing if not rss_input else rss_input
    updated["RSS_LIMIT"] = _stored_positive_int(rss_limit_input, rss_limit_existing, DEFAULT_RSS_LIMIT)
    updated["OUTPUT_DIR"] = output_input or output_existing or DEFAULT_OUTPUT_DIR
    updated.setdefault("NVIDIA_BASE_URL", DEFAULT_NVIDIA_BASE_URL)

    saved_path = save_env_values(updated, env_path=path)
    # 현재 프로세스 환경 변수에도 즉시 반영
    load_dotenv(dotenv_path=saved_path, override=True)
    print_fn(f"\n설정이 저장되었습니다: {saved_path}")
    return saved_path


def ensure_env_initialized(
    env_path: Path | None = None,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
) -> Path:
    """외부 .env 파일이 없으면 초기 키 입력 마법사를 실행합니다."""
    path = env_path or get_env_file_path()
    if not path.exists():
        print_fn(f"설정 파일({path})이 없어 초기 API 키 설정을 시작합니다.")
        return run_config_wizard(env_path=path, input_fn=input_fn, print_fn=print_fn)
    return path


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str | None
    gemini_model: str
    nvidia_api_key: str | None
    nvidia_model: str
    nvidia_base_url: str
    output_dir: str
    env_file: Path
    provider: str = DEFAULT_PROVIDER
    category: str = DEFAULT_CATEGORY
    topic_count: int = DEFAULT_TOPIC_COUNT
    rss_url: str | None = None
    rss_limit: int = DEFAULT_RSS_LIMIT
    output_format: str = DEFAULT_OUTPUT_FORMAT

    @classmethod
    def from_env(cls, env_path: Path | None = None) -> "Settings":
        path = env_path or get_env_file_path()
        if path.exists():
            load_dotenv(dotenv_path=path, override=True)
        return cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
            gemini_model=os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
            nvidia_api_key=os.getenv("NVIDIA_API_KEY") or None,
            nvidia_model=os.getenv("NVIDIA_MODEL", DEFAULT_NVIDIA_MODEL),
            nvidia_base_url=os.getenv("NVIDIA_BASE_URL", DEFAULT_NVIDIA_BASE_URL),
            output_dir=os.getenv("OUTPUT_DIR", DEFAULT_OUTPUT_DIR),
            env_file=path,
            provider=_provider_or_default(os.getenv("BLOG_PROVIDER")),
            category=os.getenv("BLOG_CATEGORY", DEFAULT_CATEGORY) or DEFAULT_CATEGORY,
            topic_count=_positive_int(os.getenv("TOPIC_COUNT"), DEFAULT_TOPIC_COUNT),
            rss_url=os.getenv("RSS_URL") or None,
            rss_limit=_positive_int(os.getenv("RSS_LIMIT"), DEFAULT_RSS_LIMIT),
            output_format=_output_format_or_default(os.getenv("OUTPUT_FORMAT")),
        )


def _provider_or_default(value: str | None) -> str:
    if value in {"gemini", "nvidia", "both"}:
        return value
    return DEFAULT_PROVIDER


def _output_format_or_default(value: str | None) -> str:
    normalized = (value or "").strip().lower()
    if normalized in {"md", "html"}:
        return normalized
    return DEFAULT_OUTPUT_FORMAT


def _positive_int(value: str | None, default: int) -> int:
    if value and value.isdigit() and int(value) >= 1:
        return int(value)
    return default


def _stored_positive_int(raw: str, existing: str, default: int) -> str:
    if not raw:
        return existing if existing.isdigit() and int(existing) >= 1 else str(default)
    if raw.isdigit() and int(raw) >= 1:
        return raw
    return existing if existing.isdigit() and int(existing) >= 1 else str(default)
