from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

import tempfile

from blog_generator.config import Settings
from blog_generator.interactive import GenerateOptions, run_interactive_menu
from blog_generator.providers.base import LLMProvider
from blog_generator.topics_store import SavedTopic, load_topics, mark_topic_written, remember_topics, topics_path_for


def _settings() -> Settings:
    return Settings(
        gemini_api_key="gemini-key",
        gemini_model="gemini-test",
        nvidia_api_key="nvidia-key",
        nvidia_model="nvidia/test",
        nvidia_base_url="https://integrate.api.nvidia.com/v1",
        output_dir="output",
        env_file=Path("dummy.env"),
    )


def _run(
    answers: list[str],
    list_models=None,
    saved_topics: list[SavedTopic] | None = None,
    save_settings=None,
    run_config=None,
    settings: Settings | None = None,
):
    executed: list[GenerateOptions] = []
    prompts: list[str] = []

    def execute(options: GenerateOptions) -> int:
        executed.append(options)
        return 0

    code = run_interactive_menu(
        settings=settings or _settings(),
        input_fn=lambda prompt: prompts.append(prompt) or answers.pop(0),
        print_fn=lambda _: None,
        list_models=list_models or (lambda provider, keyword: [f"{provider}/model"]),
        load_saved_topics=lambda: list(saved_topics or []),
        save_settings=save_settings,
        run_config=run_config,
        execute=execute,
    )
    return code, executed, prompts


class TestInteractiveMenu(unittest.TestCase):
    def test_quit_from_main_menu(self) -> None:
        code, executed, _ = _run(["0"])
        self.assertEqual(code, 0)
        self.assertEqual(executed, [])

    def test_titles_only_uses_environment_settings(self) -> None:
        settings = _settings()
        settings = Settings(
            gemini_api_key=settings.gemini_api_key,
            gemini_model=settings.gemini_model,
            nvidia_api_key=settings.nvidia_api_key,
            nvidia_model=settings.nvidia_model,
            nvidia_base_url=settings.nvidia_base_url,
            output_dir="posts",
            env_file=settings.env_file,
            category="테크",
            topic_count=2,
            rss_url="https://news.hada.io/rss/news",
            rss_limit=4,
        )
        code, executed, _ = _run(["3", "1", "0"], settings=settings)
        self.assertEqual(code, 0)
        options = executed[0]
        self.assertTrue(options.topics_only)
        self.assertIsNone(options.topic)
        self.assertEqual(options.category, "테크")
        self.assertEqual(options.count, 2)
        self.assertEqual(options.rss_url, "https://news.hada.io/rss/news")
        self.assertEqual(options.rss_limit, 4)
        self.assertEqual(options.output_dir, "posts")

    def test_nvidia_model_and_entered_topic_write_post(self) -> None:
        saved: list[dict[str, str]] = []
        _, executed, prompts = _run(
            [
                "1",
                "2",
                "3",
                "meta/llama-3.3-70b-instruct",
                "2",
                "1",
                "데코레이터 한눈에 보기",
                "4",
                "1",
                "0",
            ],
            save_settings=lambda updates: saved.append(updates),
        )
        options = executed[0]
        self.assertEqual(options.provider, "nvidia")
        self.assertEqual(options.model, "meta/llama-3.3-70b-instruct")
        self.assertEqual(options.topic, "데코레이터 한눈에 보기")
        self.assertFalse(options.topics_only)
        self.assertIsNone(options.rss_url)
        self.assertEqual(saved, [{"BLOG_PROVIDER": "nvidia", "NVIDIA_MODEL": "meta/llama-3.3-70b-instruct"}])
        self.assertNotIn("주제 영역 (예: IT/AI, 파이썬 개발): ", prompts)

    def test_both_providers_skip_model_id(self) -> None:
        _, executed, prompts = _run(["1", "3", "4", "1", "0"])
        options = executed[0]
        self.assertEqual(options.provider, "both")
        self.assertIsNone(options.model)
        self.assertIsNone(options.topic)
        self.assertFalse(options.topics_only)
        self.assertNotIn("모델 ID: ", prompts)

    def test_pick_model_from_filtered_list(self) -> None:
        calls: list[tuple[str, str]] = []

        def list_models(provider: str, keyword: str) -> list[str]:
            calls.append((provider, keyword))
            if not keyword:
                return [f"model-{index}" for index in range(41)]
            return ["qwen/qwen3-next"]

        _, executed, _ = _run(
            ["1", "2", "2", "", "qwen", "1", "0"],
            list_models=list_models,
        )
        self.assertEqual(calls, [("nvidia", ""), ("nvidia", "qwen")])
        self.assertEqual(executed, [])

    def test_saved_topics_can_be_selected_for_writing(self) -> None:
        saved = [
            SavedTopic("첫 글감", "IT/AI", "gemini", "2026-12-09T21:00", False),
            SavedTopic("둘째 글감", "파이썬", "nvidia", "2026-12-09T20:00", True),
            SavedTopic("셋째 글감", "클라우드", "gemini", "2026-12-09T19:00", False),
        ]
        _, executed, prompts = _run(
            ["2", "2", "1,3", "4", "1", "0"],
            saved_topics=saved,
        )
        options = executed[0]
        self.assertEqual(
            options.selected_topics,
            (("첫 글감", "IT/AI"), ("셋째 글감", "클라우드")),
        )
        self.assertIsNone(options.topic)
        self.assertFalse(options.topics_only)
        self.assertEqual(options.category, "IT/AI, 클라우드")
        self.assertNotIn("추천받을 글감 개수 [3]: ", prompts)

    def test_settings_menu_opens_config(self) -> None:
        called = {"count": 0}

        def run_config() -> None:
            called["count"] += 1

        code, executed, _ = _run(["5", "0"], run_config=run_config)
        self.assertEqual(code, 0)
        self.assertEqual(executed, [])
        self.assertEqual(called["count"], 1)

    def test_select_output_format_html_and_save(self) -> None:
        saved: list[dict[str, str]] = []
        code, executed, _ = _run(
            ["6", "2", "4", "1", "0"],
            save_settings=lambda updates: saved.append(updates),
        )
        self.assertEqual(code, 0)
        self.assertEqual(saved, [{"OUTPUT_FORMAT": "html"}])
        self.assertTrue(executed[0].convert_html)

    def test_convert_existing_md_files_from_menu(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "output"
            out_dir.mkdir()
            (out_dir / "sample1.md").write_text("# 샘플 1\n\n내용", encoding="utf-8")
            (out_dir / "sample2.md").write_text("# 샘플 2\n\n내용", encoding="utf-8")
            settings = Settings(
                gemini_api_key="gemini-key",
                gemini_model="gemini-test",
                nvidia_api_key="nvidia-key",
                nvidia_model="nvidia/test",
                nvidia_base_url="https://integrate.api.nvidia.com/v1",
                output_dir=str(out_dir),
                env_file=Path(tmp) / ".env",
            )
            code, executed, _ = _run(["7", "a", "0"], settings=settings)
            self.assertEqual(code, 0)
            self.assertEqual(executed, [])
            self.assertTrue((out_dir / "sample1.html").exists())
            self.assertTrue((out_dir / "sample2.html").exists())

    def test_main_without_args_opens_interactive_menu(self) -> None:
        with patch("main.run_interactive_command", return_value=0) as interactive:
            from main import main

            self.assertEqual(main([]), 0)
            interactive.assert_called_once()


class _FakeProvider(LLMProvider):
    name = "gemini"
    model = "fake-model"

    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.prompts: list[str] = []

    def generate_text(self, system_prompt: str, user_prompt: str, temperature: float = 0.7) -> str:
        self.prompts.append(user_prompt)
        return self._responses.pop(0)

    def list_models(self) -> list[str]:
        return [self.model]


class TestSavedTopicStore(unittest.TestCase):
    def test_remember_preserves_order_and_written_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = topics_path_for(Path(tmp) / ".env")
            self.assertEqual(
                remember_topics(["두번째", "첫번째"], category="IT/AI", provider="gemini", path=path),
                2,
            )
            self.assertEqual(
                remember_topics(["첫번째"], category="IT/AI", provider="nvidia", path=path),
                0,
            )
            mark_topic_written("첫번째", "IT/AI", path)
            self.assertEqual(
                remember_topics(["첫번째", "새 글감"], category="IT/AI", provider="gemini", path=path),
                1,
            )
            topics = load_topics(path)
            self.assertEqual([topic.title for topic in topics], ["첫번째", "새 글감", "두번째"])
            self.assertTrue(topics[0].written)
            self.assertFalse(topics[1].written)
            self.assertEqual(topics[0].provider, "gemini")

    def test_references_survive_rewrites_and_old_files_still_load(self) -> None:
        item = {"title": "소식", "link": "https://example.com/1", "published": "", "summary": "가" * 2000}
        with tempfile.TemporaryDirectory() as tmp:
            path = topics_path_for(Path(tmp) / ".env")
            remember_topics(["글감"], category="IT/AI", provider="gemini", path=path, references=[item])
            mark_topic_written("글감", "IT/AI", path)
            remember_topics(["글감"], category="IT/AI", provider="nvidia", path=path)
            topic = load_topics(path)[0]
            self.assertTrue(topic.written)
            self.assertEqual(topic.references, ({**item, "summary": "가" * 1500},))

            old = {"title": "옛 글감", "category": "IT/AI", "provider": "gemini", "created_at": "", "written": False}
            path.write_text(json.dumps({"topics": [old]}), encoding="utf-8")
            self.assertEqual(load_topics(path)[0].references, ())

    def test_saved_topic_post_uses_references_from_recommendation(self) -> None:
        from main import execute_generation

        item = {"title": "소식", "link": "https://example.com/1", "published": "", "summary": "RSS 핵심 내용"}
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                gemini_api_key="gemini-key",
                gemini_model="gemini-test",
                nvidia_api_key=None,
                nvidia_model="nvidia/test",
                nvidia_base_url="https://integrate.api.nvidia.com/v1",
                output_dir=tmp,
                env_file=Path(tmp) / ".env",
            )

            def options(**overrides) -> GenerateOptions:
                values = dict(
                    provider="gemini", model=None, category="IT/AI", topic=None, count=1,
                    rss_url=None, rss_limit=5, output_dir=tmp, topics_only=False,
                )
                return GenerateOptions(**{**values, **overrides})

            provider = _FakeProvider(["알파 글감", "# 알파\n\n본문", "# 기타\n\n본문"])
            with (
                patch("main.create_provider", return_value=provider),
                patch("main.fetch_rss_items", return_value=[item]) as fetch,
            ):
                execute_generation(options(rss_url="https://example.com/rss", topics_only=True), settings)
                execute_generation(
                    options(selected_topics=(("알파 글감", "IT/AI"), ("자료 없는 글감", "IT/AI"))), settings
                )

            fetch.assert_called_once()
            self.assertIn("RSS 핵심 내용", provider.prompts[1])
            self.assertIn("https://example.com/1", provider.prompts[1])
            self.assertNotIn("[참고 RSS 자료]", provider.prompts[2])

    def test_generation_remembers_titles_and_marks_written_posts(self) -> None:
        from main import execute_generation

        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            output_dir = Path(tmp) / "output"
            settings = Settings(
                gemini_api_key="gemini-key",
                gemini_model="gemini-test",
                nvidia_api_key=None,
                nvidia_model="nvidia/test",
                nvidia_base_url="https://integrate.api.nvidia.com/v1",
                output_dir=str(output_dir),
                env_file=env_file,
            )
            provider = _FakeProvider(
                [
                    "알파 글감\n베타 글감",
                    "# 알파\n\n본문",
                    "# 베타\n\n본문",
                ]
            )
            options = GenerateOptions(
                provider="gemini",
                model=None,
                category="IT/AI",
                topic=None,
                count=2,
                rss_url=None,
                rss_limit=5,
                output_dir=str(output_dir),
                topics_only=False,
            )
            with patch("main.create_provider", return_value=provider):
                self.assertEqual(execute_generation(options, settings), 0)

            topics = load_topics(topics_path_for(env_file))
            self.assertEqual([topic.title for topic in topics], ["알파 글감", "베타 글감"])
            self.assertTrue(all(topic.written for topic in topics))
            self.assertEqual(len(list(output_dir.glob("*.md"))), 2)


if __name__ == "__main__":
    unittest.main()
