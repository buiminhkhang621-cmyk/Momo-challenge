"""Unit test cho module ai/. Khong goi mang, khong ton quota (dung client gia)."""
import json
import os
import unittest
from datetime import date
from unittest import mock

from ai import config as ai_config
from ai.config import AIConfig, get_ai_config
from ai.engine import FlowOpsAIEngine
from ai.evaluation import load_cases, run_evaluation
from ai.extraction import extract_case, extract_tasks, validate_case
from ai.llm_client import GeminiFlashClient, LLMUnavailableError, parse_json_text
from ai.matching import match_existing_task
from ai.memory import find_similar_cases
from ai.prompt_loader import build_system_prompt, list_prompts, load_prompt, render_user_prompt
from ai.utils import parse_date_phrase

REF = date(2026, 11, 26)


class APIError(Exception):
    def __init__(self, code):
        super().__init__(f"{code} error")
        self.code = code


class FakeResp:
    def __init__(self, text):
        self.text = text


class FakeModels:
    def __init__(self, script):
        self.script, self.calls = list(script), []

    def generate_content(self, model, contents, config):
        self.calls.append(model)
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return FakeResp(step if isinstance(step, str) else json.dumps(step, ensure_ascii=False))


class FakeClient:
    def __init__(self, script):
        self.models = FakeModels(script)


def make_llm(script, models=("m1", "m2"), retries=1):
    cfg = AIConfig(mode="gemini", api_key="k", model=models[0], fallback_models=list(models[1:]),
                   max_retries=retries, retry_base_delay=0)
    client = FakeClient(script)
    return GeminiFlashClient(cfg, client=client, sleep=lambda s: None), client


class TestConfig(unittest.TestCase):
    def test_defaults_are_offline_and_not_ready(self):
        with mock.patch.object(ai_config, "_load_dotenv"), mock.patch.dict(os.environ, {}, clear=True):
            cfg = get_ai_config()
        self.assertEqual(cfg.mode, "offline")
        self.assertFalse(cfg.is_gemini_ready)

    def test_gemini_ready_needs_key_and_mode(self):
        env = {"AI_MODE": "gemini", "GEMINI_API_KEY": "abc", "GEMINI_FALLBACK_MODELS": "x, y"}
        with mock.patch.object(ai_config, "_load_dotenv"), mock.patch.dict(os.environ, env, clear=True):
            cfg = get_ai_config()
        self.assertTrue(cfg.is_gemini_ready)
        self.assertEqual(cfg.model_chain, [cfg.model, "x", "y"])
        self.assertFalse(AIConfig(mode="gemini", api_key="").is_gemini_ready)
        self.assertFalse(AIConfig(mode="mock", api_key="abc").is_gemini_ready)


class TestPrompts(unittest.TestCase):
    def test_all_seven_prompts_valid(self):
        names = list_prompts()
        self.assertEqual(len(names), 7)
        for n in names:
            p = load_prompt(n)
            self.assertTrue(build_system_prompt(p))
            render_user_prompt(p, text="x", reference_date="2026-11-26")


class TestDates(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_date_phrase("trước thứ sáu", REF), ("2026-11-27", "ok"))
        self.assertEqual(parse_date_phrase("ngày kia", REF), ("2026-11-28", "ok"))
        self.assertEqual(parse_date_phrase("hạn 28/11", REF), ("2026-11-28", "ok"))
        self.assertEqual(parse_date_phrase("xử lý sớm nhé", REF), (None, "vague"))
        self.assertEqual(parse_date_phrase("hôm qua", REF), (None, "none"))


class TestGuards(unittest.TestCase):
    def test_validate_case_removes_invented_values(self):
        raw = {"title": "t", "description": "d", "category": "weird", "priority": "urgent", "batch_or_product": "ZZ-999",
               "quantity": 77, "deadline": "2026-12-01", "evidence_quotes": ["khong co trong nguon"],
               "proposed_tasks": [{"title": "x", "assignee": "Bịa", "due_date": None}]}
        out = validate_case(raw, "Khách báo lỗi lô PKG-1 có 5 sản phẩm.", REF)
        self.assertEqual(out["category"], "GENERAL")
        self.assertEqual(out["priority"], "MEDIUM")
        self.assertIsNone(out["batch_or_product"])
        self.assertIsNone(out["quantity"])
        self.assertEqual(out["evidence_quotes"], [])
        self.assertIsNone(out["proposed_tasks"][0]["assignee"])
        self.assertTrue(any("hallucination_guard" in w for w in out["warnings"]))

    def test_tasks_never_invent_assignee_or_deadline(self):
        r = extract_tasks("Cần thay thanh nhiệt máy B.", reference_date=REF)
        t = r["proposed_tasks"][0]
        self.assertIsNone(t["assignee"])
        self.assertIsNone(t["due_date"])
        self.assertEqual(set(t["unresolved_fields"]), {"assignee", "due_date"})


class TestLLMClient(unittest.TestCase):
    def test_parse_json_with_fence(self):
        self.assertEqual(parse_json_text('```json\n{"a": 1}\n```'), {"a": 1})

    def test_retry_on_429_then_success(self):
        llm, client = make_llm([APIError(429), {"ok": True}])
        data, model = llm.generate_json("s", "u")
        self.assertEqual(data, {"ok": True})
        self.assertEqual(client.models.calls, ["m1", "m1"])

    def test_fallback_model_on_404(self):
        llm, client = make_llm([APIError(404), {"ok": 1}])
        _, model = llm.generate_json("s", "u")
        self.assertEqual(model, "m2")

    def test_invalid_key_raises_unavailable(self):
        llm, _ = make_llm([APIError(403)])
        with self.assertRaises(LLMUnavailableError):
            llm.generate_json("s", "u")

    def test_all_models_fail(self):
        llm, _ = make_llm([APIError(500)] * 8, retries=0)
        with self.assertRaises(LLMUnavailableError):
            llm.generate_json("s", "u")

    def test_extract_case_falls_back_offline_when_llm_dies(self):
        llm, _ = make_llm([APIError(403)])
        r = extract_case("Khách phản ánh lô PKG-104 có 10 sản phẩm bị lỗi đóng gói.", REF, llm=llm)
        self.assertEqual(r["engine"], "offline")
        self.assertEqual(r["batch_or_product"], "PKG-104")
        self.assertTrue(any("Gemini" in w for w in r["warnings"]))

    def test_extract_case_uses_llm_but_still_guards(self):
        payload = {"title": "Lỗi", "description": "Lỗi", "category": "PACKAGING_DEFECT", "priority": "HIGH",
                   "batch_or_product": "PKG-104", "quantity": 99, "deadline": None,
                   "proposed_tasks": [], "evidence_quotes": [], "missing_information": [], "warnings": []}
        llm, _ = make_llm([payload])
        r = extract_case("Lô PKG-104 có 10 sản phẩm lỗi.", REF, llm=llm)
        self.assertTrue(r["engine"].startswith("gemini:"))
        self.assertIsNone(r["quantity"])  # 99 khong co trong van ban -> bi loai

    def test_matching_rejects_unknown_task_id_from_llm(self):
        llm, _ = make_llm([{"classification": "UPDATE_EXISTING_TASK", "suggested_task_id": "TASK-999", "reason": "x"}])
        tasks = [{"task_id": "TASK-001", "title": "Kiểm tra máy A", "status": "TODO"}]
        r = match_existing_task("kiểm tra máy A xong", tasks, REF, llm=llm)
        self.assertEqual(r["classification"], "UNCLEAR")
        self.assertTrue(r["requires_user_confirmation"])


class TestEngineAdapters(unittest.TestCase):
    def setUp(self):
        self.engine = FlowOpsAIEngine(AIConfig())  # offline, khong LLM

    def test_case_proposal_matches_backend_schema(self):
        out = self.engine.propose_case_for_backend("complaint", "Khách phản ánh lô PKG-104 có 10 sản phẩm bị lỗi đóng gói.", REF)
        p = out["proposal"]
        self.assertEqual(set(p), {"proposed_case", "proposed_tasks", "missing_fields", "warnings"})
        self.assertEqual(set(p["proposed_case"]), {"title", "description", "category", "priority"})
        self.assertIn("due_date", p["missing_fields"])
        self.assertNotIn("deadline", p["missing_fields"])
        for t in p["proposed_tasks"]:
            self.assertEqual(t["action"], "CREATE")
            self.assertTrue(t["title"])
        json.dumps(out)  # phai serialize duoc

    def test_tasks_proposal(self):
        out = self.engine.propose_tasks_for_backend("CASE-104", "meeting", "Lan kiểm tra máy A trước thứ sáu.", REF)
        self.assertEqual(out["proposal"]["case_id"], "CASE-104")
        self.assertEqual(out["proposal"]["proposed_tasks"][0]["due_date"], "2026-11-27")

    def test_draft_reply_is_always_draft_and_not_auto_sent(self):
        out = self.engine.propose_draft_reply_for_backend({"case": {"case_id": "C1", "title": "T", "status": "OPEN"}, "tasks": [], "evidences": []})
        self.assertFalse(out["meta"]["auto_send"])
        self.assertFalse(out["meta"]["ready_for_customer_reply"])
        self.assertEqual(set(out["proposal"]), {"case_id", "resolution_summary", "draft_customer_reply"})

    def test_similar_cases(self):
        hist = [{"case_id": "C9", "title": "Lỗi đóng gói lô PKG-90", "description": "sản phẩm lỗi đóng gói thanh nhiệt", "category": "PACKAGING_DEFECT", "resolution_summary": "Thay thanh nhiệt"},
                {"case_id": "C8", "title": "Giao hàng trễ", "description": "đơn giao trễ 3 ngày", "category": "DELIVERY_ISSUE"}]
        out = self.engine.propose_similar_cases_for_backend("Sản phẩm lỗi đóng gói do thanh nhiệt", hist)
        self.assertEqual(out["data"]["similar_cases"][0]["case_id"], "C9")
        self.assertEqual(find_similar_cases("xyz abc", hist), [])


class TestBenchmark(unittest.TestCase):
    def test_30_cases_present(self):
        self.assertEqual(len(load_cases()), 30)

    def test_offline_baseline_all_pass(self):
        res = run_evaluation(write_csv=False, engine=FlowOpsAIEngine(AIConfig()))
        failed = [(r["id"], r["notes"]) for r in res["rows"] if not r["passed"]]
        self.assertEqual(failed, [])
        self.assertEqual(res["total"]["hallucinations"], 0)


if __name__ == "__main__":
    unittest.main()
