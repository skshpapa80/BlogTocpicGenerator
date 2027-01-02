from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from blog_generator.config import (
    ENV_PATH_OVERRIDE_VAR,
    Settings,
    ensure_env_initialized,
    get_env_file_path,
    mask_secret,
    read_env_values,
    run_config_wizard,
)
from blog_generator.generator import (
    BlogGenerator,
    clean_markdown_output,
    parse_topic_lines,
)
from blog_generator.interactive import GenerateOptions
from blog_generator.prompts import (
    POST_SYSTEM_PROMPT,
    TOPIC_SYSTEM_PROMPT,
    build_post_user_prompt,
)
from blog_generator.providers import create_provider
from blog_generator.providers.base import LLMProvider
from blog_generator.providers.nvidia_provider import NvidiaProvider
from blog_generator.storage import (
    convert_markdown_file,
    convert_markdown_target,
    markdown_to_html_document,
    sanitize_filename,
    save_html_post,
    save_markdown_post,
)
from main import build_generate_parser, execute_generation, run_convert_command


class FakeProvider(LLMProvider):
    name = "fake"
    model = "fake-model"

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, str, float]] = []

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
    ) -> str:
        self.calls.append((system_prompt, user_prompt, temperature))
        return self._responses.pop(0)

    def list_models(self) -> list[str]:
        return [self.model]


class TestPromptsAndParsing(unittest.TestCase):
    def test_post_user_prompt_format(self) -> None:
        prompt = build_post_user_prompt(
            topic_title="파이썬 비동기 프로그래밍 입문",
            category="파이썬 개발",
        )
        self.assertIn("제목(글감): 파이썬 비동기 프로그래밍 입문", prompt)
        self.assertIn("주제 영역: 파이썬 개발", prompt)
        self.assertIn("2,500~3,500자 내외", prompt)
        self.assertIn("도입-본문(소제목 4~6개)-마무리", prompt)

        short_prompt = build_post_user_prompt(
            topic_title="파이썬 비동기 프로그래밍 입문",
            category="파이썬 개발",
            length="short",
        )
        self.assertIn("1,000~1,500자 내외", short_prompt)

        long_prompt = build_post_user_prompt(
            topic_title="파이썬 비동기 프로그래밍 입문",
            category="파이썬 개발",
            length="long",
        )
        self.assertIn("3,500~5,000자 내외", long_prompt)

    def test_post_user_prompt_includes_rss_references(self) -> None:
        prompt = build_post_user_prompt(
            topic_title="새 릴리스 정리",
            category="IT/AI",
            reference_items=[
                {
                    "title": "릴리스 {1.0}",
                    "link": "https://example.com/1",
                    "published": "2027-01-01",
                    "summary": "가" * 2000,
                },
                {"title": "", "link": "https://example.com/empty", "summary": ""},
            ],
        )
        self.assertIn("[참고 RSS 자료]", prompt)
        self.assertIn("제목: 릴리스 {1.0}", prompt)
        self.assertIn("링크: https://example.com/1", prompt)
        self.assertIn("발행일: 2027-01-01", prompt)
        self.assertEqual(prompt.count("가" * 1500), 1)
        self.assertNotIn("가" * 1501, prompt)
        self.assertNotIn("https://example.com/empty", prompt)

        for items in (None, [], [{"title": "", "summary": ""}]):
            self.assertNotIn(
                "[참고 RSS 자료]",
                build_post_user_prompt("글감", "IT/AI", reference_items=items),
            )

    def test_parse_topic_lines_cleans_bullets_numbers_and_quotes(self) -> None:
        raw = """
        1. "파이썬 가상환경 완벽 정리"
        - Docker로 로컬 개발 환경 통일하기
        • 'AI 에이전트 워크플로우 설계 팁'

        파이썬 가상환경 완벽 정리
        """
        topics = parse_topic_lines(raw, limit=3)
        self.assertEqual(
            topics,
            [
                "파이썬 가상환경 완벽 정리",
                "Docker로 로컬 개발 환경 통일하기",
                "AI 에이전트 워크플로우 설계 팁",
            ],
        )

    def test_clean_markdown_output_strips_code_fence(self) -> None:
        wrapped = "```markdown\n# 제목\n\n## 소제목\n본문 내용\n```"
        self.assertEqual(clean_markdown_output(wrapped), "# 제목\n\n## 소제목\n본문 내용")


class TestStorage(unittest.TestCase):
    def test_sanitize_filename(self) -> None:
        self.assertEqual(
            sanitize_filename('파이썬: 초보자를 위한 "완벽" 가이드?'),
            "파이썬_초보자를_위한_완벽_가이드",
        )

    def test_save_markdown_post_creates_output_dir_and_handles_collisions(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "output"
            first = save_markdown_post(
                content="# 첫 글\n\n본문",
                topic_title="테스트 글감",
                output_dir=out_dir,
                provider_name="gemini",
                timestamp="20261202_210000",
            )
            second = save_markdown_post(
                content="# 두 번째 글\n\n본문",
                topic_title="테스트 글감",
                output_dir=out_dir,
                provider_name="gemini",
                timestamp="20261202_210000",
            )

            self.assertTrue(first.exists())
            self.assertTrue(second.exists())
            self.assertEqual(first.name, "20261202_210000_gemini_테스트_글감.md")
            self.assertEqual(second.name, "20261202_210000_gemini_테스트_글감_2.md")
            self.assertEqual(first.read_text(encoding="utf-8"), "# 첫 글\n\n본문\n")

    def test_markdown_to_html_document_renders_blog_elements(self) -> None:
        md = (
            "# 테스트 <제목>\n\n"
            "## 핵심 정리\n\n"
            "> 중요한 인용구입니다.\n\n"
            "| 항목 | 설명 |\n"
            "| --- | --- |\n"
            "| Python | **강력함** |\n\n"
            "- 항목 1\n"
            "- 항목 2\n"
        )
        doc = markdown_to_html_document(md, title="테스트 <제목>")
        self.assertIn("<!DOCTYPE html>", doc)
        self.assertIn("<title>테스트 &lt;제목&gt;</title>", doc)
        self.assertIn("<h1>테스트", doc)
        self.assertIn("<h2>핵심 정리</h2>", doc)
        self.assertIn("<blockquote>", doc)
        self.assertIn("<table>", doc)
        self.assertIn("<strong>강력함</strong>", doc)
        self.assertIn("<li>항목 1</li>", doc)

    def test_save_html_post_creates_html_file_and_handles_collisions(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "output"
            first = save_html_post(
                content="# 첫 글\n\n본문",
                topic_title="HTML 테스트",
                output_dir=out_dir,
                provider_name="gemini",
                timestamp="20261230_230000",
            )
            second = save_html_post(
                content="# 두 번째 글\n\n본문",
                topic_title="HTML 테스트",
                output_dir=out_dir,
                provider_name="gemini",
                timestamp="20261230_230000",
            )
            self.assertTrue(first.exists())
            self.assertTrue(second.exists())
            self.assertEqual(first.name, "20261230_230000_gemini_HTML_테스트.html")
            self.assertEqual(second.name, "20261230_230000_gemini_HTML_테스트_2.html")
            html_text = first.read_text(encoding="utf-8")
            self.assertIn("<!DOCTYPE html>", html_text)
            self.assertIn("<h1>첫 글</h1>", html_text)

    def test_convert_markdown_file_and_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            src_dir = Path(tmpdir) / "posts"
            src_dir.mkdir()
            md1 = src_dir / "post1.md"
            md2 = src_dir / "post2.md"
            md1.write_text("# 첫 번째 포스트\n\n내용 **1**", encoding="utf-8")
            md2.write_text("제목 없는 본문\n\n- 항목", encoding="utf-8")

            single_html = convert_markdown_file(md1)
            self.assertEqual(single_html, src_dir / "post1.html")
            self.assertIn("<title>첫 번째 포스트</title>", single_html.read_text(encoding="utf-8"))

            out_dir = Path(tmpdir) / "html_out"
            converted = convert_markdown_target(src_dir, output_dir=out_dir)
            self.assertEqual(len(converted), 2)
            self.assertTrue((out_dir / "post1.html").exists())
            self.assertTrue((out_dir / "post2.html").exists())
            self.assertIn("<title>post2</title>", (out_dir / "post2.html").read_text(encoding="utf-8"))

            # CLI convert 서브커맨드 검증
            exit_code = run_convert_command([str(md1), "--output-dir", str(out_dir)])
            self.assertEqual(exit_code, 0)


class TestBlogGeneratorAndProviders(unittest.TestCase):
    def test_two_stage_generation_and_save(self) -> None:
        provider = FakeProvider(
            responses=[
                "초보자를 위한 LLM API 선택 가이드\n로컬 개발자를 위한 프롬프트 튜닝",
                "# 초보자를 위한 LLM API 선택 가이드\n\n## 들어가며\n내용입니다.",
            ]
        )
        generator = BlogGenerator(provider)

        topics = generator.generate_topics(category="IT/AI", count=2)
        self.assertEqual(len(topics), 2)
        self.assertEqual(provider.calls[0][0], TOPIC_SYSTEM_PROMPT)

        with tempfile.TemporaryDirectory() as tmpdir:
            result = generator.generate_and_save_post(
                topic_title=topics[0],
                category="IT/AI",
                output_dir=tmpdir,
            )
            self.assertEqual(provider.calls[1][0], POST_SYSTEM_PROMPT)
            self.assertIsNotNone(result.output_path)
            assert result.output_path is not None
            self.assertTrue(result.output_path.exists())
            self.assertIn("# 초보자를 위한 LLM API 선택 가이드", result.output_path.read_text(encoding="utf-8"))

    def test_generate_and_save_post_with_convert_html(self) -> None:
        provider = FakeProvider(
            responses=["# 블로그 HTML 변환 테스트\n\n## 소제목\n본문 **강조** 내용입니다."]
        )
        generator = BlogGenerator(provider)

        with tempfile.TemporaryDirectory() as tmpdir:
            result = generator.generate_and_save_post(
                topic_title="블로그 HTML 변환 테스트",
                category="IT/AI",
                output_dir=tmpdir,
                convert_html=True,
            )
            self.assertIsNotNone(result.output_path)
            assert result.output_path is not None
            self.assertEqual(result.output_path.suffix, ".html")
            self.assertTrue(result.output_path.exists())
            html_text = result.output_path.read_text(encoding="utf-8")
            self.assertIn("<h1>블로그 HTML 변환 테스트</h1>", html_text)
            self.assertIn("<strong>강조</strong>", html_text)

    def test_cli_convert_flag_parsing(self) -> None:
        parser = build_generate_parser()
        default_args = parser.parse_args(["--category", "IT/AI"])
        self.assertFalse(default_args.convert)

        convert_args = parser.parse_args(["--category", "IT/AI", "--convert"])
        self.assertTrue(convert_args.convert)

    def test_create_provider_validates_keys_and_names(self) -> None:
        empty_settings = Settings(
            gemini_api_key=None,
            gemini_model="gemini-3.5-flash-lite",
            nvidia_api_key=None,
            nvidia_model="nvidia/nemotron-3.5-lightning-30b-a3b",
            nvidia_base_url="https://integrate.api.nvidia.com/v1",
            output_dir="output",
            env_file=Path("dummy.env"),
        )
        with self.assertRaises(ValueError):
            create_provider("gemini", empty_settings)
        with self.assertRaises(ValueError):
            create_provider("nvidia", empty_settings)
        with self.assertRaises(ValueError):
            create_provider("unknown", empty_settings)

    @patch("blog_generator.providers.nvidia_provider.OpenAI")
    def test_nvidia_provider_strips_think_tags(self, mock_openai_cls: MagicMock) -> None:
        mock_client = mock_openai_cls.return_value
        mock_choice = MagicMock()
        mock_choice.message.content = "<think>내부 추론 과정</think>\n# 제목\n\n본문입니다."
        mock_client.chat.completions.create.return_value = MagicMock(choices=[mock_choice])

        provider = NvidiaProvider(api_key="test-key", model="deepseek-ai/deepseek-r1")
        result = provider.generate_text("sys", "user")
        self.assertEqual(result, "# 제목\n\n본문입니다.")

    @patch("blog_generator.providers.nvidia_provider.OpenAI")
    def test_nvidia_provider_raises_when_truncated(self, mock_openai_cls: MagicMock) -> None:
        mock_client = mock_openai_cls.return_value
        provider = NvidiaProvider(api_key="test-key")
        for content in ("# 제목\n\n쓰다 만 본문", "<think>끝나지 않은 추론", None):
            with self.subTest(content=content):
                mock_choice = MagicMock(finish_reason="length")
                mock_choice.message.content = content
                mock_client.chat.completions.create.return_value = MagicMock(choices=[mock_choice])
                with self.assertRaisesRegex(RuntimeError, "잘렸습니다"):
                    provider.generate_text("sys", "user")

    def test_rss_items_reach_topic_and_post_prompts(self) -> None:
        provider = FakeProvider(responses=["알파 글감", "# 알파 글감\n\n본문"])
        items = [{"title": "RSS 소식", "link": "https://example.com/1", "summary": "RSS 핵심 내용"}]

        with tempfile.TemporaryDirectory() as tmpdir:
            settings = Settings(
                gemini_api_key="test",
                gemini_model="fake-model",
                nvidia_api_key=None,
                nvidia_model="unused",
                nvidia_base_url="https://example.invalid/v1",
                output_dir=tmpdir,
                env_file=Path(tmpdir) / ".env",
            )
            options = GenerateOptions(
                provider="gemini",
                model=None,
                category="IT/AI",
                topic=None,
                count=1,
                rss_url="https://example.com/rss",
                rss_limit=5,
                output_dir=tmpdir,
                topics_only=False,
            )
            with (
                patch("main.create_provider", return_value=provider),
                patch("main.fetch_rss_items", return_value=items),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(execute_generation(options, settings), 0)

        self.assertEqual(len(provider.calls), 2)
        for _, user_prompt, _ in provider.calls:
            self.assertIn("RSS 핵심 내용", user_prompt)
            self.assertIn("단정하", user_prompt)
        self.assertIn("https://example.com/1", provider.calls[1][1])

    def test_topic_failure_continues_with_next_provider(self) -> None:
        failing = MagicMock(model="gemini-model")
        failing.name = "gemini"
        failing.generate_text.side_effect = RuntimeError("quota exceeded")
        working = FakeProvider(responses=["알파 글감", "# 알파 글감\n\n본문"])

        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "output"
            settings = Settings(
                gemini_api_key="test",
                gemini_model="gemini-model",
                nvidia_api_key="test",
                nvidia_model="fake-model",
                nvidia_base_url="https://example.invalid/v1",
                output_dir=str(out_dir),
                env_file=Path(tmpdir) / ".env",
            )
            options = GenerateOptions(
                provider="both",
                model=None,
                category="IT/AI",
                topic=None,
                count=1,
                rss_url=None,
                rss_limit=5,
                output_dir=str(out_dir),
                topics_only=False,
            )
            stderr = io.StringIO()
            with (
                patch("main.create_provider", side_effect=[failing, working]),
                redirect_stdout(io.StringIO()),
                redirect_stderr(stderr),
            ):
                exit_code = execute_generation(options, settings)

            self.assertEqual(exit_code, 1)
            self.assertIn("글감 추천 실패: quota exceeded", stderr.getvalue())
            self.assertEqual(len(list(out_dir.glob("*.md"))), 1)

    @patch("blog_generator.providers.nvidia_provider.OpenAI")
    def test_nvidia_provider_list_models(self, mock_openai_cls: MagicMock) -> None:
        mock_client = mock_openai_cls.return_value
        mock_client.models.list.return_value = MagicMock(
            data=[
                MagicMock(id="meta/llama-3.3-70b-instruct"),
                MagicMock(id="qwen/qwen3-next-80b-a3b-instruct"),
            ]
        )
        provider = NvidiaProvider(api_key="test-key")
        self.assertEqual(
            provider.list_models(),
            ["meta/llama-3.3-70b-instruct", "qwen/qwen3-next-80b-a3b-instruct"],
        )


class TestExternalEnvConfig(unittest.TestCase):
    def test_default_env_path_is_outside_project_dir(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(ENV_PATH_OVERRIDE_VAR, None)
            env_path = get_env_file_path()
            project_root = Path(__file__).resolve().parent.parent
            self.assertNotIn(project_root, env_path.parents)
            self.assertEqual(env_path.name, ".env")

    def test_legacy_config_dir_is_used_only_when_new_one_has_no_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            home = Path(tmpdir)
            base_dir = home if os.name == "nt" else home / ".config"
            new_env = base_dir / "BlogTopicGenerator" / ".env"
            legacy_env = base_dir / "BlogTocpicGenerator" / ".env"
            with patch.dict(os.environ, {"APPDATA": tmpdir}), patch.object(
                Path, "home", return_value=home
            ):
                os.environ.pop(ENV_PATH_OVERRIDE_VAR, None)
                self.assertEqual(get_env_file_path(), new_env)

                legacy_env.parent.mkdir(parents=True)
                legacy_env.write_text("GEMINI_API_KEY=old\n", encoding="utf-8")
                new_env.parent.mkdir(parents=True)
                self.assertEqual(get_env_file_path(), legacy_env)

                new_env.write_text("GEMINI_API_KEY=new\n", encoding="utf-8")
                self.assertEqual(get_env_file_path(), new_env)

    def test_mask_secret(self) -> None:
        self.assertEqual(mask_secret(None), "미설정")
        self.assertEqual(mask_secret("short"), "*****")
        self.assertEqual(mask_secret("AIzaSy1234567890"), "AIza...7890")

    def test_config_wizard_creates_and_preserves_existing_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / "external_cfg" / ".env"

            # 1차 실행: 신규 생성
            inputs_first = iter(["gemini-key-1234", "nvapi-key-5678", "", "", "", "", "", "", ""])
            saved = run_config_wizard(
                env_path=env_path,
                input_fn=lambda _: next(inputs_first),
                print_fn=lambda _: None,
            )
            self.assertEqual(saved, env_path)
            self.assertTrue(env_path.exists())

            values = read_env_values(env_path)
            self.assertEqual(values["GEMINI_API_KEY"], "gemini-key-1234")
            self.assertEqual(values["NVIDIA_API_KEY"], "nvapi-key-5678")
            self.assertEqual(values["GEMINI_MODEL"], "gemini-3.5-flash-lite")
            self.assertEqual(values["BLOG_CATEGORY"], "IT/AI")
            self.assertEqual(values["TOPIC_COUNT"], "3")
            self.assertEqual(values["RSS_URL"], "")
            self.assertEqual(values["OUTPUT_DIR"], "output")

            # 2차 실행: Enter 입력 시 기존 값 유지, 모델과 글 설정을 바꿉니다.
            inputs_second = iter(["", "", "", "qwen/qwen2.5-72b-instruct", "파이썬", "4", "-", "8", "posts"])
            run_config_wizard(
                env_path=env_path,
                input_fn=lambda _: next(inputs_second),
                print_fn=lambda _: None,
            )
            updated = read_env_values(env_path)
            self.assertEqual(updated["GEMINI_API_KEY"], "gemini-key-1234")
            self.assertEqual(updated["NVIDIA_API_KEY"], "nvapi-key-5678")
            self.assertEqual(updated["NVIDIA_MODEL"], "qwen/qwen2.5-72b-instruct")
            self.assertEqual(updated["BLOG_CATEGORY"], "파이썬")
            self.assertEqual(updated["TOPIC_COUNT"], "4")
            self.assertEqual(updated["RSS_URL"], "")
            self.assertEqual(updated["RSS_LIMIT"], "8")
            self.assertEqual(updated["OUTPUT_DIR"], "posts")

    def test_ensure_env_initialized_runs_only_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / "cfg" / ".env"
            called = {"count": 0}

            def fake_input(_: str) -> str:
                called["count"] += 1
                return "test-value"

            # 파일이 없으므로 마법사 실행됨
            ensure_env_initialized(
                env_path=env_path,
                input_fn=fake_input,
                print_fn=lambda _: None,
            )
            self.assertTrue(env_path.exists())
            self.assertEqual(called["count"], 9)

            # 이미 존재하므로 마법사 건너뜀
            ensure_env_initialized(
                env_path=env_path,
                input_fn=fake_input,
                print_fn=lambda _: None,
            )
            self.assertEqual(called["count"], 9)


if __name__ == "__main__":
    unittest.main()
