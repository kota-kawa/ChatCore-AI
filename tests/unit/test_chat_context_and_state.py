# 会話文脈の選択と状態管理が、入力予算や保持すべき情報の契約を守ることを検証する。
# Tests conversation context selection and state against input budgets and retained-information contracts.

import unittest

from services.chat_context import (
    CONTEXT_TOKEN_BUDGET,
    USER_MEMORY_TOKEN_BUDGET,
    build_context_messages,
    build_room_summary,
    estimate_token_count,
    normalize_message_text,
    select_recent_messages,
    trim_text_to_token_budget,
)
from services.chat_prompt import ANSWER_SHAPE_PROMPT
from services.chat_prompt import build_base_system_prompt as _build_base_system_prompt
from services.user_skills import GENERATIVE_UI_EXECUTION_CONTRACT
from tests.helpers.answer_trace_fixtures import load_legacy_answer_trace_html


# 日本語: チャットのコンテキスト構築と状態管理ロジックをテストするクラス。
# English: Test class for chat context construction and state management logic.
class ChatContextAndStateTestCase(unittest.TestCase):
    # 日本語: build_room_summary が古いメッセージを要約し、アーカイブ数を返すことを検証します。
    # English: Verify that build_room_summary summarizes older messages and returns the archived count.
    def test_build_room_summary_summarizes_archived_messages(self):
        # 日本語: user/assistant が交互に並ぶ16件のダミーメッセージを作成
        # English: Create 16 dummy messages alternating between user and assistant
        messages = []
        for index in range(16):
            role = "user" if index % 2 == 0 else "assistant"
            messages.append({"role": role, "content": f"message-{index}"})

        summary, archived_count = build_room_summary(messages)

        # 日本語: 最初の4件がアーカイブされ、要約テキストに含まれることを確認
        # English: Confirm that the first 4 messages are archived and appear in the summary text
        self.assertEqual(archived_count, 4)
        self.assertIn("<conversation_summary>", summary)
        self.assertIn("message-0", summary)

    # 日本語: build_context_messages が、すべてのシステム文脈と最新メッセージを正しい順序で組み立てることを検証します。
    # English: Verify that build_context_messages assembles every system context and recent message in order.
    def test_build_context_messages_includes_summary_and_recent_messages(self):
        context_messages = build_context_messages(
            base_system_prompt="base",
            user_profile_prompt="profile",
            task_prompt="task",
            room_summary="summary text",
            recent_messages=[
                {"role": "user", "content": "first"},
                {"role": "assistant", "content": "second"},
                {"role": "user", "content": "third"},
            ],
            project_instructions="project",
        )

        # 固定指示と履歴の後ろに、ターンごとのUI契約を配置する。
        # The per-turn UI contract follows fixed instructions and prior conversation.
        self.assertEqual(context_messages[0]["content"], "base")
        self.assertEqual(context_messages[1]["content"], "profile")
        self.assertIn("project", context_messages[2]["content"])
        self.assertEqual(context_messages[3]["content"], "task")
        self.assertIn("summary text", context_messages[4]["content"])
        contract_index = next(
            index for index, message in enumerate(context_messages)
            if message["content"] == GENERATIVE_UI_EXECUTION_CONTRACT
        )
        self.assertEqual(context_messages[contract_index]["role"], "system")
        self.assertIn(
            "An answer that ends with explanation alone is incomplete",
            context_messages[contract_index]["content"],
        )
        self.assertEqual(context_messages[-1]["content"], "third")

    # 日本語: 記憶のまとめは、プロフィールの直後・プロジェクト指示やタスク・要約より前・履歴より前の固定側に入ります（ADR 0025）。
    # English: The memory summary sits on the fixed side right after the profile and before project, task, summary and history.
    def test_user_memory_follows_the_profile_and_precedes_the_rest_of_the_fixed_context(self):
        context_messages = build_context_messages(
            base_system_prompt="base",
            user_profile_prompt="profile",
            task_prompt="task",
            room_summary="summary text",
            recent_messages=[
                {"role": "user", "content": "first"},
                {"role": "assistant", "content": "second"},
                {"role": "user", "content": "third"},
            ],
            project_instructions="project",
            user_memory_prompt="<user_memory>\nmemory\n</user_memory>",
            generative_ui_enabled=False,
        )

        contents = [message["content"] for message in context_messages]
        self.assertEqual(contents[:3], ["base", "profile", "<user_memory>\nmemory\n</user_memory>"])
        self.assertIn("project", contents[3])
        self.assertEqual(contents[4], "task")
        self.assertIn("summary text", contents[5])
        self.assertEqual(contents[6:8], ["first", "second"])
        self.assertEqual(context_messages[2]["role"], "system")

    def test_without_a_user_memory_prompt_no_memory_message_is_added(self):
        for memory in (None, ""):
            with self.subTest(memory=memory):
                context_messages = build_context_messages(
                    base_system_prompt="base",
                    user_profile_prompt="profile",
                    task_prompt=None,
                    room_summary="",
                    recent_messages=[{"role": "user", "content": "question"}],
                    user_memory_prompt=memory,
                    generative_ui_enabled=False,
                )
                self.assertFalse(any("user_memory" in message["content"] for message in context_messages))

    # 日本語: 長すぎるまとめでも、予算を超えて他の文脈や直近の履歴を押し出しません。
    # English: An oversized summary is cut to its budget and cannot push out other context or the recent history.
    def test_user_memory_is_cut_to_its_budget_and_keeps_the_recent_history(self):
        context_messages = build_context_messages(
            base_system_prompt=_build_base_system_prompt(),
            user_profile_prompt="profile",
            task_prompt=None,
            room_summary="",
            recent_messages=[{"role": "user", "content": "最新の質問"}],
            user_memory_prompt="memory " * 5000,
            generative_ui_enabled=False,
        )

        memory = next(message for message in context_messages if message["content"].startswith("memory"))
        self.assertLessEqual(estimate_token_count(memory["content"]), USER_MEMORY_TOKEN_BUDGET)
        self.assertEqual(context_messages[-1]["content"], "最新の質問")

    def test_build_context_messages_omits_ui_contract_when_skill_is_disabled(self):
        context_messages = build_context_messages(
            base_system_prompt="base",
            user_profile_prompt=None,
            task_prompt=None,
            room_summary="",
            recent_messages=[{"role": "user", "content": "question"}],
            generative_ui_enabled=False,
        )

        # 生成UIの契約は入らず、回答の形の指示と実行時文脈（現在時刻）だけが最新の発話の直前に入る。
        # No UI contract; only the answer-shape instructions and the runtime context (current time)
        # sit before the latest message.
        self.assertEqual(len(context_messages), 4)
        self.assertEqual(context_messages[0]["content"], "base")
        self.assertEqual(context_messages[1]["content"], ANSWER_SHAPE_PROMPT)
        self.assertTrue(context_messages[2]["content"].startswith("<runtime_context>"))
        self.assertEqual(context_messages[3]["content"], "question")

    def test_selected_skills_and_ui_contract_follow_cached_history(self):
        kwargs = {
            "base_system_prompt": "base", "user_profile_prompt": "profile", "task_prompt": "task",
            "room_summary": "",
            "recent_messages": [
                {"role": "user", "content": "first"},
                {"role": "assistant", "content": "previous answer"},
                {"role": "user", "content": "latest"},
            ],
        }
        selected = build_context_messages(**kwargs, user_skills_prompt="selected skill", generative_ui_enabled=True)
        omitted = build_context_messages(**kwargs, user_skills_prompt=None, generative_ui_enabled=False)
        contents = [message["content"] for message in selected]
        history_end = contents.index("previous answer") + 1
        self.assertEqual(selected[:history_end], omitted[:history_end])
        self.assertEqual(
            contents[history_end:history_end + 4],
            [
                ANSWER_SHAPE_PROMPT,
                "selected skill",
                next(content for content in contents if "preserve the chosen option" in content),
                GENERATIVE_UI_EXECUTION_CONTRACT,
            ],
        )
        self.assertEqual(contents[-1], "latest")

    # 日本語: 毎回変わる現在時刻が会話履歴の後ろ（最新の発話の直前）に置かれ、
    # 固定の指示と履歴がプロンプトの先頭側にまとまることを検証します。
    # English: Verify the per-request current time follows the history, right before the latest
    # message, so the fixed instructions and the history stay together at the prompt's start.
    def test_runtime_context_follows_the_history_for_prompt_caching(self):
        context_messages = build_context_messages(
            base_system_prompt="base",
            user_profile_prompt="profile",
            task_prompt=None,
            room_summary="",
            recent_messages=[
                {"role": "user", "content": "earlier question"},
                {"role": "assistant", "content": "earlier answer"},
                {"role": "user", "content": "latest question"},
            ],
            generative_ui_enabled=False,
        )

        contents = [message["content"] for message in context_messages]
        self.assertEqual(contents[:4], ["base", "profile", "earlier question", "earlier answer"])
        self.assertEqual(contents[4], ANSWER_SHAPE_PROMPT)
        self.assertIn("preserve the chosen option", contents[5])
        self.assertTrue(contents[6].startswith("<runtime_context>"))
        self.assertEqual(contents[7], "latest question")

    def test_follow_up_constraints_are_added_only_when_prior_user_turns_exist(self):
        follow_up = build_context_messages(
            base_system_prompt="base",
            user_profile_prompt=None,
            task_prompt=None,
            room_summary="",
            recent_messages=[
                {"role": "user", "content": "案を二つください"},
                {"role": "assistant", "content": "案1、案2"},
                {"role": "user", "content": "二つ目を具体化して"},
            ],
            generative_ui_enabled=False,
        )
        first_turn = build_context_messages(
            base_system_prompt="base",
            user_profile_prompt=None,
            task_prompt=None,
            room_summary="",
            recent_messages=[{"role": "user", "content": "案を二つください"}],
            generative_ui_enabled=False,
        )

        follow_up_contents = [message["content"] for message in follow_up]
        first_turn_contents = [message["content"] for message in first_turn]
        self.assertTrue(any("preserve the chosen option" in content for content in follow_up_contents))
        self.assertTrue(any("timed substeps" in content for content in follow_up_contents))
        self.assertFalse(any("preserve the chosen option" in content for content in first_turn_contents))
        self.assertEqual(follow_up_contents[-1], "二つ目を具体化して")

    def test_latest_user_request_survives_long_fetched_url_context(self):
        question = "この資料を読んで、最も重要な結論を3点で教えてください。"
        content = (
            "<fetched_urls>\n"
            '<url href="https://example.com/long">\n'
            f"{'A' * 2000}\n"
            "</url>\n"
            "</fetched_urls>\n\n"
            f"{question}"
        )

        selected = select_recent_messages(
            [{"role": "user", "content": content}],
            token_budget=40,
        )

        self.assertEqual(len(selected), 1)
        self.assertIn(question, selected[0]["content"])
        self.assertLessEqual(estimate_token_count(selected[0]["content"]), 40)

    def test_latest_user_request_survives_failed_url_fetch_notice(self):
        # 取得失敗ブロックも生成された参照文脈として扱い、依頼文を先に確保する。
        # The fetch-failure block counts as generated reference context, so the request wins.
        question = "リンク先が読めないなら、その旨だけ伝えてください。"
        content = (
            "<fetched_urls_status>\n"
            f"{'取得に失敗しました。' * 200}\n"
            "</fetched_urls_status>\n\n"
            f"{question}"
        )

        selected = select_recent_messages(
            [{"role": "user", "content": content}],
            token_budget=40,
        )

        self.assertEqual(len(selected), 1)
        self.assertIn(question, selected[0]["content"])
        self.assertLessEqual(estimate_token_count(selected[0]["content"]), 40)

    def test_latest_user_request_survives_combined_url_and_attachment_context(self):
        question = "添付資料とURLの内容を比較して、日本語で差分を説明して。"
        content = (
            "<fetched_urls>\n"
            '<url href="https://example.com/a">\n'
            f"{'URL' * 500}\n"
            "</url>\n"
            "</fetched_urls>\n\n"
            "<attached_files>\n"
            "<attachment_safety_note>参照データ</attachment_safety_note>\n"
            '<file name="notes.txt">\n'
            f"{'資料' * 500}\n"
            "</file>\n"
            "</attached_files>\n\n"
            f"{question}"
        )

        selected = select_recent_messages(
            [{"role": "user", "content": content}],
            token_budget=48,
        )

        self.assertEqual(len(selected), 1)
        self.assertIn(question, selected[0]["content"])
        self.assertLessEqual(estimate_token_count(selected[0]["content"]), 48)

    def test_latest_normal_message_preserves_trailing_constraints_when_trimmed(self):
        trailing_request = "最後に、結論は日本語の箇条書き3点だけで回答してください。"
        content = "資料の本文です。" * 100 + trailing_request
        # 予算は実トークン基準。末尾要求だけで約19トークンあるため、主題と
        # 末尾要求の両方を残すにはそれを上回る予算が要る。
        # Budgets are in real tokens. The trailing request alone costs about 19,
        # so keeping both the subject and the request needs more than that.
        token_budget = 56

        selected = select_recent_messages(
            [{"role": "user", "content": content}],
            token_budget=token_budget,
        )

        self.assertEqual(len(selected), 1)
        self.assertIn("資料の本文", selected[0]["content"])
        self.assertIn(trailing_request, selected[0]["content"])
        self.assertLessEqual(estimate_token_count(selected[0]["content"]), token_budget)

    def test_long_reference_request_preserves_trailing_constraints_when_request_is_oversized(self):
        trailing_request = "出力はJSONではなく日本語の文章だけにしてください。"
        content = (
            "<attached_files>\n<file name=\"notes.txt\">資料</file>\n</attached_files>\n\n"
            + "詳細な依頼です。" * 100
            + trailing_request
        )

        token_budget = 66

        selected = select_recent_messages(
            [{"role": "user", "content": content}],
            token_budget=token_budget,
        )

        self.assertEqual(len(selected), 1)
        self.assertIn(trailing_request, selected[0]["content"])
        self.assertLessEqual(estimate_token_count(selected[0]["content"]), token_budget)

    def test_short_reference_augmented_message_remains_unchanged(self):
        content = (
            "<attached_files>\n"
            '<file name="notes.txt">short reference</file>\n'
            "</attached_files>\n\n"
            "What is the conclusion?"
        )

        selected = select_recent_messages(
            [{"role": "user", "content": content}],
            token_budget=100,
        )

        self.assertEqual(selected, [{"role": "user", "content": content}])

    def test_recent_message_guarantee_respects_max_messages(self):
        selected = select_recent_messages(
            [
                {"role": "user", "content": "first"},
                {"role": "assistant", "content": "second"},
                {"role": "user", "content": "third"},
            ],
            token_budget=100,
            max_messages=1,
        )

        self.assertEqual(selected, [{"role": "user", "content": "third"}])

    def test_long_previous_answer_keeps_the_complete_recent_turn(self):
        previous_user = "私の名前はKotaで、日本語で回答してください。"
        previous_assistant = "確認しました。" + "詳細な説明です。" * 2500
        latest_user = "私の名前と希望する回答言語を教えてください。"

        context_messages = build_context_messages(
            base_system_prompt=_build_base_system_prompt(),
            user_profile_prompt=None,
            task_prompt=None,
            room_summary="",
            recent_messages=[
                {"role": "user", "content": previous_user},
                {"role": "assistant", "content": previous_assistant},
                {"role": "user", "content": latest_user},
            ],
        )

        history = [message for message in context_messages if message["role"] != "system"]
        self.assertEqual([message["role"] for message in history], ["user", "assistant", "user"])
        self.assertEqual(history[0]["content"], previous_user)
        self.assertEqual(history[-1]["content"], latest_user)
        self.assertLess(len(history[1]["content"]), len(previous_assistant))

    def test_optional_system_context_cannot_consume_recent_history_reservation(self):
        messages = [
            {"role": "user", "content": "最初の要件: 日本語で回答する"},
            {"role": "assistant", "content": "承知しました。" + "説明" * 1600},
            {"role": "user", "content": "前の要件を踏まえて続けてください。"},
        ]
        context_messages = build_context_messages(
            base_system_prompt=_build_base_system_prompt(),
            user_profile_prompt="profile " * 3000,
            task_prompt="task " * 3000,
            room_summary="summary " * 3000,
            project_instructions="project " * 3000,
            recent_messages=messages,
        )

        total_tokens = sum(estimate_token_count(message["content"]) for message in context_messages)
        history = [message for message in context_messages if message["role"] != "system"]
        self.assertLessEqual(total_tokens, CONTEXT_TOKEN_BUDGET)
        self.assertEqual([message["role"] for message in history], ["user", "assistant", "user"])
        self.assertEqual(history[0]["content"], messages[0]["content"])

    def test_long_history_is_summarized_before_twelve_messages(self):
        messages = [
            {"role": "user", "content": "最初の要件: 日本語で回答"},
            {"role": "assistant", "content": "長い回答" * 4000},
            {"role": "user", "content": "続きの質問"},
        ]

        summary, archived_count = build_room_summary(messages)

        self.assertEqual(archived_count, 1)
        self.assertIn("最初の要件", summary)

    # 日本語: 日本語テキストが英語より多くのトークンとして見積もられることを検証します。
    # English: Verify that Japanese text is estimated to cost more tokens than Latin text.
    def test_estimate_token_count_is_script_aware(self):
        japanese = "あ" * 120
        latin = "a" * 120

        self.assertGreater(estimate_token_count(japanese), estimate_token_count(latin))
        # 4文字=1トークンの旧見積もり(30)より大幅に多く見積もられること
        # Must be far above the old 4-characters-per-token estimate of 30
        self.assertGreaterEqual(estimate_token_count(japanese), 70)
        self.assertEqual(estimate_token_count(latin), 30)

    # 日本語: 切り詰め結果が、日本語でも英語でも必ず予算内に収まることを検証します。
    # English: Verify that trimmed text always fits the budget for both Japanese and Latin input.
    def test_trim_text_to_token_budget_never_exceeds_budget(self):
        samples = [
            "これは日本語の長い文章です。" * 200,
            "This is a long English sentence. " * 200,
            ("混在テキスト mixed content " * 200),
        ]

        for sample in samples:
            for budget in (1, 5, 40, 300):
                with self.subTest(budget=budget, sample=sample[:12]):
                    trimmed = trim_text_to_token_budget(sample, budget)
                    self.assertLessEqual(estimate_token_count(trimmed), budget)

    # 日本語: 長文ユーザー発話の末尾要求を残す切り詰めも、予算を超えないことを検証します。
    # English: Verify the trailing-request-preserving trim also stays within budget.
    def test_recent_message_selection_stays_within_budget_for_japanese(self):
        messages = [
            {"role": "user", "content": "最初の依頼です。" * 300},
            {"role": "assistant", "content": "詳しい回答です。" * 300},
            {"role": "user", "content": "続きをお願いします。" * 300},
        ]

        selected = select_recent_messages(messages, token_budget=200)

        total = sum(estimate_token_count(message["content"]) for message in selected)
        self.assertLessEqual(total, 200)

    # 日本語: 貼り付けられたコードの字下げが、モデルへ渡る直前まで保持されることを検証します。
    # English: Verify that indentation in pasted code survives all the way to the model payload.
    def test_recent_messages_preserve_code_indentation(self):
        code_message = (
            "このコードを直して\n"
            "```python\n"
            "def outer():\n"
            "    if flag:\n"
            "        return inner(\n"
            "            value,\n"
            "        )\n"
            "    return None\n"
            "```"
        )

        selected = select_recent_messages(
            [{"role": "user", "content": code_message}],
            token_budget=400,
        )

        content = selected[0]["content"]
        self.assertIn("    if flag:", content)
        self.assertIn("        return inner(", content)
        self.assertIn("            value,", content)

    # 日本語: ネストした Markdown 箇条書きの階層が保持されることを検証します。
    # English: Verify that nested Markdown list levels are preserved.
    def test_recent_messages_preserve_nested_markdown_list_levels(self):
        list_message = "手順\n- 親項目\n  - 子項目\n    - 孫項目"

        selected = select_recent_messages(
            [{"role": "user", "content": list_message}],
            token_budget=400,
        )

        content = selected[0]["content"]
        self.assertIn("\n  - 子項目", content)
        self.assertIn("\n    - 孫項目", content)

    # 日本語: 行中の余分な空白と行末の空白は従来どおり圧縮されることを検証します。
    # English: Verify that redundant mid-line and trailing whitespace is still compacted.
    def test_normalize_message_text_strips_rendered_citation_chips(self):
        replayed_answer = (
            "高山のおすすめは古い町並です"
            '<a class="web-search-citation" href="https://example.com/a" '
            'target="_blank" title="観光8選">'
            '<span class="web-search-citation__label">観光8選</span></a>。'
        )
        truncated_answer = (
            "平湯大滝が魅力です"
            '<a class="web-search-citation" href="https://example.com/a" title="観光8選'
        )

        self.assertEqual(
            normalize_message_text(replayed_answer),
            "高山のおすすめは古い町並です。",
        )
        self.assertEqual(
            normalize_message_text(truncated_answer),
            "平湯大滝が魅力です",
        )

    # 日本語: 過去の回答の「回答までのステップ」は、モデルへ戻す履歴から取り除かれることを検証します。
    # English: Verify that the answer-steps block of an earlier answer is stripped from replayed history.
    def test_normalize_message_text_strips_answer_trace_block(self):
        # 出典のタイトルに、エスケープされた閉じタグの文字列を含む見本。
        # A sample whose source title contains an escaped closing-tag string.
        trace_block = load_legacy_answer_trace_html("escaped_markup")
        self.assertIn("回答までのステップ", trace_block)
        self.assertIn("&lt;/details&gt;", trace_block)

        self.assertEqual(
            normalize_message_text(f"{trace_block}\n\n京都の紅葉は11月が見頃です。"),
            "京都の紅葉は11月が見頃です。",
        )

    def test_normalize_message_text_still_compacts_redundant_whitespace(self):
        self.assertEqual(
            normalize_message_text("語句    の   あいだ   \n次の行   "),
            "語句 の あいだ\n次の行",
        )


if __name__ == "__main__":
    unittest.main()
