from __future__ import annotations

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


def _run(answers: list[str], list_models=None, saved_topics: list[SavedTopic] | None = None):
    executed: list[GenerateOptions] = []
    prompts: list[str] = []

    def execute(options: GenerateOptions) -> int:
        executed.append(options)
        return 0

    code = run_interactive_menu(
        settings=_settings(),
        input_fn=lambda prompt: prompts.append(prompt) or answers.pop(0),
        print_fn=lambda _: None,
        list_models=list_models or (lambda provider, keyword: [f"{provider}/model"]),
        load_saved_topics=lambda: list(saved_topics or []),
        execute=execute,
    )
    return code, executed, prompts


class TestInteractiveMenu(unittest.TestCase):
    def test_quit_from_main_menu(self) -> None:
        code, executed, _ = _run(["0"])
        self.assertEqual(code, 0)
        self.assertEqual(executed, [])

    def test_gemini_recommend_then_execute(self) -> None:
        code, executed, prompts = _run(
            [
                "9",
                "1",
                "1",
                "1",
                "1",
                "IT/AI",
                "2",
                "2",
                "https://news.hada.io/rss/news",
                "4",
                "1",
                "posts",
                "1",
                "0",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(executed), 1)
        options = executed[0]
        self.assertEqual(options.provider, "gemini")
        self.assertIsNone(options.model)
        self.assertEqual(options.category, "IT/AI")
        self.assertIsNone(options.topic)
        self.assertEqual(options.count, 2)
        self.assertEqual(options.rss_url, "https://news.hada.io/rss/news")
        self.assertEqual(options.rss_limit, 4)
        self.assertTrue(options.topics_only)
        self.assertEqual(options.output_dir, "posts")
        self.assertTrue(any("단계" in prompt or prompt == "선택: " for prompt in prompts))

    def test_nvidia_manual_model_and_direct_topic(self) -> None:
        code, executed, _ = _run(
            [
                "1",
                "2",
                "3",
                "meta/llama-3.3-70b-instruct",
                "2",
                "파이썬 개발",
                "데코레이터 한눈에 보기",
                "",
                "1",
                "0",
            ]
        )
        self.assertEqual(code, 0)
        options = executed[0]
        self.assertEqual(options.provider, "nvidia")
        self.assertEqual(options.model, "meta/llama-3.3-70b-instruct")
        self.assertEqual(options.topic, "데코레이터 한눈에 보기")
        self.assertFalse(options.topics_only)
        self.assertEqual(options.output_dir, "output")
        self.assertIsNone(options.rss_url)

    def test_both_providers_skip_model_step(self) -> None:
        _, executed, prompts = _run(
            [
                "1",
                "3",
                "2",
                "클라우드",
                "Docker와 Kubernetes",
                "",
                "1",
                "0",
            ]
        )
        options = executed[0]
        self.assertEqual(options.provider, "both")
        self.assertIsNone(options.model)
        self.assertEqual(options.topic, "Docker와 Kubernetes")
        self.assertNotIn("모델 ID: ", prompts)

    def test_pick_model_from_filtered_list_and_retry(self) -> None:
        calls: list[tuple[str, str]] = []

        def list_models(provider: str, keyword: str) -> list[str]:
            calls.append((provider, keyword))
            if not keyword:
                return [f"model-{index}" for index in range(41)]
            return ["qwen/qwen3-next"]

        _, executed, _ = _run(
            [
                "1",
                "2",
                "2",
                "",
                "qwen",
                "1",
                "2",
                "AI",
                "첫 제목",
                "",
                "2",
                "1",
                "1",
                "2",
                "두번째",
                "최종 제목",
                "",
                "1",
                "0",
            ],
            list_models=list_models,
        )
        self.assertEqual(calls[0], ("nvidia", ""))
        self.assertEqual(calls[1], ("nvidia", "qwen"))
        self.assertEqual(len(executed), 1)
        self.assertEqual(executed[0].provider, "gemini")
        self.assertIsNone(executed[0].model)
        self.assertEqual(executed[0].topic, "최종 제목")

    def test_model_browser_uses_keyword(self) -> None:
        seen: list[tuple[str, str]] = []

        def list_models(provider: str, keyword: str) -> list[str]:
            seen.append((provider, keyword))
            return [f"{provider}-a", f"{provider}-b"]

        code, executed, _ = _run(["3", "3", "llama", "0"], list_models=list_models)
        self.assertEqual(code, 0)
        self.assertEqual(executed, [])
        self.assertEqual(seen, [("gemini", "llama"), ("nvidia", "llama")])

    def test_saved_topics_can_be_selected_for_writing(self) -> None:
        saved = [
            SavedTopic("첫 글감", "IT/AI", "gemini", "2026-12-09T21:00", False),
            SavedTopic("둘째 글감", "파이썬", "nvidia", "2026-12-09T20:00", True),
            SavedTopic("셋째 글감", "IT/AI", "gemini", "2026-12-09T19:00", False),
        ]
        _, executed, prompts = _run(
            [
                "4",
                "1",
                "1",
                "1,3",
                "",
                "1",
                "0",
            ],
            saved_topics=saved,
        )
        options = executed[0]
        self.assertEqual(
            options.selected_topics,
            (("첫 글감", "IT/AI"), ("셋째 글감", "IT/AI")),
        )
        self.assertIsNone(options.topic)
        self.assertFalse(options.topics_only)
        self.assertEqual(options.category, "IT/AI")
        self.assertNotIn("추천받을 글감 개수 [3]: ", prompts)

    def test_topic_step_can_pick_one_saved_title(self) -> None:
        saved = [SavedTopic("저장 제목", "개발", "gemini", "2026-12-09T21:10", False)]
        _, executed, _ = _run(
            ["1", "2", "1", "3", "1", "drafts", "1", "0"],
            saved_topics=saved,
        )
        self.assertEqual(executed[0].provider, "nvidia")
        self.assertEqual(executed[0].selected_topics, (("저장 제목", "개발"),))
        self.assertEqual(executed[0].output_dir, "drafts")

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

    def generate_text(self, system_prompt: str, user_prompt: str, temperature: float = 0.7) -> str:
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
