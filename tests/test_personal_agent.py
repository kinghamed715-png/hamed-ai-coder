import tempfile
import unittest
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Thread
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import requests
from unittest.mock import patch
from pathlib import Path

from personal_agent.core import PersonalAgent


class PersonalAgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.agent = PersonalAgent(Path(self.temp.name) / "agent.sqlite3", api_key="")

    def tearDown(self):
        self.temp.cleanup()

    def test_chat_handles_request_claim_database_failure_safely(self):
        with patch.object(
            self.agent, "_claim_chat_request",
            side_effect=sqlite3.OperationalError("database is locked"),
        ), patch.object(self.agent, "_call_model") as model_call:
            answer = self.agent.chat("درخواست هنگام قفل بودن پایگاه داده")
        self.assertIn("حافظه محلی", answer)
        self.assertIn("هیچ اقدامی اجرا نشد", answer)
        model_call.assert_not_called()

    def test_add_and_list_task(self):
        added = self.agent.execute_tool("task_add", {"title": "پیگیری سفارش"})
        self.assertTrue(added["ok"])
        listed = self.agent.execute_tool("task_list")
        self.assertEqual(listed["tasks"][0]["title"], "پیگیری سفارش")

    def test_complete_task(self):
        added = self.agent.execute_tool("task_add", {"title": "تماس"})
        done = self.agent.execute_tool("task_complete", {"task_id": added["task_id"]})
        self.assertTrue(done["ok"])
        self.assertEqual(self.agent.execute_tool("status")["open_tasks"], 0)

    def test_task_complete_rejects_boolean_id_at_execution_boundary(self):
        added = self.agent.execute_tool("task_add", {"title": "نباید تکمیل شود"})
        result = self.agent.execute_tool("task_complete", {"task_id": True})
        self.assertFalse(result["ok"])
        tasks = self.agent.execute_tool("task_list")["tasks"]
        task = next(item for item in tasks if item["id"] == added["task_id"])
        self.assertEqual(task["status"], "open")

    def test_execute_tool_rejects_non_mapping_arguments_without_crashing(self):
        result = self.agent.execute_tool("task_add", ["عنوان نامعتبر"])
        self.assertFalse(result["ok"])
        self.assertEqual(self.agent.execute_tool("task_list")["tasks"], [])

    def test_execute_tool_rejects_non_string_task_fields(self):
        result = self.agent.execute_tool("task_add", {"title": 123})
        self.assertFalse(result["ok"])
        self.assertEqual(self.agent.execute_tool("task_list")["tasks"], [])

    def test_notes_and_audit(self):
        self.assertTrue(self.agent.execute_tool("note_add", {"title": "ایده", "content": "فروش آنلاین"})["ok"])
        self.assertEqual(len(self.agent.execute_tool("note_list")["notes"]), 1)
        with self.agent._connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit").fetchone()[0], 2)

    def test_tool_change_rolls_back_when_audit_insert_fails(self):
        with self.agent._connect() as db:
            db.execute("""
                CREATE TRIGGER reject_audit BEFORE INSERT ON audit
                BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END
            """)
        result = self.agent.execute_tool("task_add", {"title": "نباید ثبت شود"})
        self.assertFalse(result["ok"])
        with self.agent._connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit").fetchone()[0], 0)

    def test_sqlite_uses_durable_wal_configuration(self):
        with self.agent._connect() as db:
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA busy_timeout").fetchone()[0], 10000)
            self.assertEqual(db.execute("PRAGMA synchronous").fetchone()[0], 2)
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")

    def test_concurrent_identical_chat_turn_is_serialized(self):
        with patch.object(self.agent, "_call_model", return_value={
            "action": "task_add", "args": {"title": "هم‌زمان فقط یک بار"}
        }) as model_call:
            with ThreadPoolExecutor(max_workers=2) as pool:
                answers = list(pool.map(self.agent.chat, [
                    "این وظیفه را ثبت کن", "این وظیفه را ثبت کن"
                ]))
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(model_call.call_count, 1)
        with self.agent._connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 1)

    def test_separate_agent_instances_share_pending_request_claim(self):
        other = PersonalAgent(self.agent.db_path, api_key="")
        entered_model = Event()
        release_model = Event()
        model_calls = []

        def delayed_plan(_text):
            model_calls.append(1)
            entered_model.set()
            self.assertTrue(release_model.wait(timeout=5))
            return {"action": "task_add", "args": {"title": "در چند پردازش فقط یک بار"}}

        with patch.object(self.agent, "_call_model", side_effect=delayed_plan):
            with ThreadPoolExecutor(max_workers=1) as pool:
                first = pool.submit(self.agent.chat, "ثبت درخواست چند پردازشی")
                self.assertTrue(entered_model.wait(timeout=5))
                second = other.chat("ثبت درخواست چند پردازشی")
                release_model.set()
                first_answer = first.result(timeout=5)

        self.assertIn("در حال پردازش", second)
        self.assertIn("با موفقیت ایجاد شد", first_answer)
        self.assertEqual(len(model_calls), 1)
        with self.agent._connect() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM tasks WHERE title=?",
                ("در چند پردازش فقط یک بار",)
            ).fetchone()[0], 1)

    def test_completed_request_replay_works_across_agent_instances(self):
        other = PersonalAgent(self.agent.db_path, api_key="")
        with patch.object(self.agent, "_call_model", return_value={
            "action": "respond", "args": {"message": "پاسخ ثبت‌شده"}
        }) as model_call:
            first = self.agent.chat("یک پاسخ ثابت بده")
            second = other.chat("یک پاسخ ثابت بده")
        self.assertEqual(first, "پاسخ ثبت‌شده")
        self.assertEqual(second, first)
        model_call.assert_called_once()

    def test_expired_pending_request_is_recovered_after_worker_crash(self):
        state, request_hash, owner = self.agent._claim_chat_request(
            "درخواست باقی‌مانده از پردازش قبلی")
        self.assertEqual(state, "claimed")
        with self.agent._connect() as db:
            db.execute(
                "UPDATE chat_requests SET lease_until=0 WHERE request_hash=?",
                (request_hash,),
            )
        with patch.object(self.agent, "_call_model", return_value={
            "action": "respond", "args": {"message": "درخواست بازیابی شد"}
        }) as model_call:
            answer = self.agent.chat("درخواست باقی‌مانده از پردازش قبلی")
        self.assertEqual(answer, "درخواست بازیابی شد")
        model_call.assert_called_once()
        with self.agent._connect() as db:
            row = db.execute(
                "SELECT status,owner_token FROM chat_requests WHERE request_hash=?",
                (request_hash,),
            ).fetchone()
            self.assertEqual(row["status"], "completed")
            self.assertNotEqual(row["owner_token"], owner)

    def test_chat_tool_audit_history_and_completion_commit_atomically(self):
        with patch.object(self.agent, "_call_model", return_value={
            "action": "task_add", "args": {"title": "تراکنش یکپارچه"}
        }):
            answer = self.agent.chat("این کار را ثبت کن")
        self.assertIn("با موفقیت ایجاد شد", answer)
        with self.agent._connect() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM tasks WHERE title='تراکنش یکپارچه'"
            ).fetchone()[0], 1)
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM audit WHERE action='task_add'"
            ).fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM chat").fetchone()[0], 2)
            request = db.execute(
                "SELECT status,answer FROM chat_requests WHERE request_text=?",
                ("این کار را ثبت کن",),
            ).fetchone()
            self.assertEqual(request["status"], "completed")
            self.assertEqual(request["answer"], answer)

    def test_chat_history_failure_rolls_back_tool_and_audit(self):
        with self.agent._connect() as db:
            db.execute("""
                CREATE TRIGGER reject_chat BEFORE INSERT ON chat
                BEGIN SELECT RAISE(ABORT, 'chat storage unavailable'); END
            """)
        with patch.object(self.agent, "_call_model", return_value={
            "action": "task_add", "args": {"title": "نباید نیمه‌کاره ثبت شود"}
        }):
            answer = self.agent.chat("ثبت اتمیک را آزمایش کن")
        self.assertIn("ذخیره‌سازی امن", answer)
        with self.agent._connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM chat").fetchone()[0], 0)
            request = db.execute(
                "SELECT status FROM chat_requests WHERE request_text=?",
                ("ثبت اتمیک را آزمایش کن",),
            ).fetchone()
            self.assertEqual(request["status"], "pending")

    def test_chat_audit_failure_rolls_back_tool_and_completion(self):
        with self.agent._connect() as db:
            db.execute("""
                CREATE TRIGGER reject_chat_audit BEFORE INSERT ON audit
                BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END
            """)
        with patch.object(self.agent, "_call_model", return_value={
            "action": "task_add", "args": {"title": "بدون گزارش ثبت نشود"}
        }):
            answer = self.agent.chat("ثبت همراه گزارش را آزمایش کن")
        self.assertIn("ذخیره‌سازی امن", answer)
        with self.agent._connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit").fetchone()[0], 0)
            request = db.execute(
                "SELECT status FROM chat_requests WHERE request_text=?",
                ("ثبت همراه گزارش را آزمایش کن",),
            ).fetchone()
            self.assertEqual(request["status"], "pending")

    def test_sqlite_writer_stress_across_independent_agent_instances(self):
        agents = [
            PersonalAgent(self.agent.db_path, api_key="")
            for _ in range(8)
        ]
        jobs = [
            (agents[index % len(agents)], index)
            for index in range(64)
        ]

        def write_task(job):
            agent, index = job
            return agent.execute_tool("task_add", {
                "title": f"بارگذاری هم‌زمان {index}",
                "details": "آزمون فشار SQLite",
            })

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(write_task, jobs))

        self.assertTrue(all(result["ok"] for result in results))
        with self.agent._connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 64)
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM audit WHERE action='task_add'").fetchone()[0],
                64,
            )
            self.assertEqual(
                db.execute("SELECT COUNT(DISTINCT title) FROM tasks").fetchone()[0],
                64,
            )

    def test_disallowed_tool_is_rejected(self):
        result = self.agent.execute_tool("shell", {"command": "echo unsafe"})
        self.assertFalse(result["ok"])

    def test_empty_title_rejected(self):
        self.assertFalse(self.agent.execute_tool("task_add", {"title": " "})["ok"])

    def test_tool_result_does_not_require_second_model_call(self):
        with patch.object(self.agent, "_call_model", return_value={
            "action": "task_add", "args": {"title": "کار آزمایشی"}
        }) as model_call:
            answer = self.agent.chat("یک وظیفه ثبت کن")
        self.assertIn("با موفقیت ایجاد شد", answer)
        self.assertEqual(model_call.call_count, 1)

    def test_status_result_is_formatted_in_persian(self):
        result = self.agent.execute_tool("status")
        answer = self.agent._format_tool_result("status", result)
        self.assertIn("وظیفه باز", answer)
        self.assertIn("یادداشت", answer)


    def test_model_plan_rejects_unknown_action(self):
        with self.assertRaises(ValueError):
            self.agent._validate_plan({"action": "shell", "args": {"command": "id"}})

    def test_model_plan_rejects_extra_arguments(self):
        with self.assertRaises(ValueError):
            self.agent._validate_plan({"action": "task_list", "args": {"limit": 100}})

    def test_model_plan_rejects_boolean_task_id(self):
        with self.assertRaises(ValueError):
            self.agent._validate_plan({"action": "task_complete", "args": {"task_id": True}})

    def test_model_plan_rejects_oversized_response(self):
        with self.assertRaises(ValueError):
            self.agent._validate_plan({"action": "respond", "args": {"message": "x" * 4001}})


    def test_repeated_chat_request_does_not_duplicate_task(self):
        with patch.object(self.agent, "_call_model", return_value={
            "action": "task_add", "args": {"title": "فقط یک بار"}
        }) as model_call:
            first = self.agent.chat("این وظیفه را ثبت کن")
            second = self.agent.chat("این وظیفه را ثبت کن")
        self.assertEqual(first, second)
        self.assertEqual(model_call.call_count, 1)
        self.assertEqual(len(self.agent.execute_tool("task_list")["tasks"]), 1)

    def test_rate_limit_starts_api_cooldown(self):
        # Bypass the missing-key guard so this test reaches the mocked HTTP 429.
        self.agent.api_key = "test-key"
        response = type("Response", (), {
            "status_code": 429, "headers": {"Retry-After": "60"},
            "json": lambda self: {"error": {"message": "rate limited"}},
            "raise_for_status": lambda self: None,
        })()
        with patch("personal_agent.core.requests.post", return_value=response) as post:
            first = self.agent._call_model("سلام")
            second = self.agent._call_model("سلام دوباره")
        self.assertIn("429", first["args"]["message"])
        self.assertIn("موقتاً متوقف", second["args"]["message"])
        self.assertEqual(post.call_count, 1)

    def test_rate_limit_accepts_http_date_retry_after(self):
        self.agent.api_key = "test-key"
        retry_at = datetime.now(timezone.utc) + timedelta(seconds=90)
        response = type("Response", (), {
            "status_code": 429,
            "headers": {"Retry-After": format_datetime(retry_at, usegmt=True)},
            "json": lambda self: {"error": {"message": "rate limited"}},
        })()
        with patch("personal_agent.core.requests.post", return_value=response):
            result = self.agent._call_model("سلام")
        self.assertIn("429", result["args"]["message"])
        self.assertNotIn("GMT", result["args"]["message"])
        self.assertGreater(self.agent._api_cooldown_until, 0)

    def test_oversized_http_response_is_rejected_before_json_parse(self):
        self.agent.api_key = "test-key"
        response = type("Response", (), {
            "status_code": 200,
            "headers": {},
            "text": "x" * 65537,
            "json": lambda self: (_ for _ in ()).throw(AssertionError("must not parse")),
            "raise_for_status": lambda self: None,
        })()
        with patch("personal_agent.core.requests.post", return_value=response):
            result = self.agent._call_model("سلام")
        self.assertIn("بیش از حد مجاز", result["args"]["message"])

    def test_http_exception_details_are_not_exposed(self):
        self.agent.api_key = "test-key"
        with patch("personal_agent.core.requests.post",
                   side_effect=requests.RequestException("Bearer secret-value")):
            result = self.agent._call_model("سلام")
        self.assertNotIn("secret-value", result["args"]["message"])
        self.assertIn("ناموفق", result["args"]["message"])

    def test_oversized_user_message_is_rejected_without_model_call(self):
        with patch.object(self.agent, "_call_model") as model_call:
            result = self.agent.chat("x" * 4001)
        self.assertIn("۴۰۰۰", result)
        model_call.assert_not_called()

    def test_auth_error_does_not_echo_provider_details(self):
        self.agent.api_key = "test-key"
        response = type("Response", (), {
            "status_code": 401,
            "headers": {},
            "json": lambda self: {"error": {"message": "sensitive provider detail"}},
        })()
        with patch("personal_agent.core.requests.post", return_value=response):
            result = self.agent._call_model("سلام")
        self.assertNotIn("sensitive provider detail", result["args"]["message"])
        self.assertIn("401", result["args"]["message"])

if __name__ == "__main__":
    unittest.main()
