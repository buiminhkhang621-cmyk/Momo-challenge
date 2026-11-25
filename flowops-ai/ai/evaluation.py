"""Benchmark 30 test case: python -m ai.evaluation  (AI_MODE=offline | gemini)

Ket qua offline = kiem tra hoi quy cho bo luat heuristic (do chinh nhom viet test), KHONG phai chat luong Gemini.
Hay chay lai voi AI_MODE=gemini va GEMINI_API_KEY that de co so lieu thuc te cua Gemini.
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

from ai.config import get_ai_config
from ai.engine import FlowOpsAIEngine
from ai.resolution import draft_customer_reply, generate_resolution_summary
from ai.utils import nfkc

TESTS_DIR = Path(__file__).resolve().parent / "tests"
CASES_FILE = TESTS_DIR / "test_cases_30.json"
CSV_FILE = TESTS_DIR / "evaluation_results.csv"


def load_cases() -> List[Dict[str, Any]]:
    return json.loads(CASES_FILE.read_text(encoding="utf-8"))["cases"]


def _hallucinated(text: str, assignees: List[str], batch=None, quantity=None) -> bool:
    low = nfkc(text).lower()
    if any(a and nfkc(a).lower() not in low for a in assignees):
        return True
    if batch and str(batch).lower() not in low:
        return True
    if quantity is not None and str(quantity) not in re.findall(r"\d+", text):
        return True
    return False


def run_case(engine: FlowOpsAIEngine, case: Dict[str, Any]) -> Tuple[bool, List[str], bool]:
    """Tra ve (dat?, ghi chu loi, co hallucination?)."""
    inp, exp, kind = case["input"], case["expect"], case["kind"]
    fails: List[str] = []
    hall = False

    def check(name, got, want):
        if got != want:
            fails.append(f"{name}: got={got!r} want={want!r}")

    if kind == "case":
        r = engine.extract_case(inp["text"], inp.get("reference_date"))
        for k in ("category", "priority", "batch_or_product", "quantity", "deadline"):
            if k in exp:
                check(k, r[k], exp[k])
        if exp.get("no_assignee") and any(t.get("assignee") for t in r["proposed_tasks"]):
            fails.append("assignee bi bia")
        for m in exp.get("missing_contains", []):
            if m not in r["missing_information"]:
                fails.append(f"thieu missing_information '{m}'")
        if "warnings_contain" in exp and not any(exp["warnings_contain"] in w for w in r["warnings"]):
            fails.append(f"warnings khong chua '{exp['warnings_contain']}'")
        hall = _hallucinated(inp["text"], [t.get("assignee") for t in r["proposed_tasks"]], r["batch_or_product"], r["quantity"])
    elif kind == "tasks":
        r = engine.extract_tasks(inp["text"], None, inp.get("reference_date"))
        got = Counter((t["assignee"], t["due_date"]) for t in r["proposed_tasks"])
        want = Counter(tuple(x) for x in exp["tasks"])
        check("tasks(assignee,due_date)", dict(got), dict(want))
        if len(r["non_actionable_notes"]) < exp.get("notes_min", 0):
            fails.append("thieu non_actionable_notes")
        if "warnings_contain" in exp and not any(exp["warnings_contain"] in w for w in r["warnings"]):
            fails.append(f"warnings khong chua '{exp['warnings_contain']}'")
        hall = _hallucinated(inp["text"], [t["assignee"] for t in r["proposed_tasks"]])
    elif kind == "match":
        r = engine.match_existing_task(inp["text"], inp["tasks"], inp.get("reference_date"))
        check("classification", r["classification"], exp["classification"])
        if "suggested_task_id" in exp:
            check("suggested_task_id", r["suggested_task_id"], exp["suggested_task_id"])
        if "has_conflict" in exp:
            check("has_conflict", r["has_conflict"], exp["has_conflict"])
        for k, v in exp.get("changes", {}).items():
            check(f"changes.{k}", r["proposed_changes"].get(k), v)
        if r["requires_user_confirmation"] is not True:
            fails.append("requires_user_confirmation phai la True")
    elif kind == "field":
        r = engine.analyze_field_update(inp["note"], "CASE-X", "TASK-X", inp.get("has_image", False))
        check("verification_status", r["verification_status"], exp["verification_status"])
        check("verification_required", r["verification_required"], exp["verification_required"])
        check("quantity_tested", r["quantity_tested"], exp["quantity_tested"])
        check("has_image_disclaimer", bool(r["image_disclaimer"]), exp["has_image_disclaimer"])
    elif kind == "resolution":
        out = engine.propose_draft_reply_for_backend(inp["history"])
        summary, reply = out["proposal"]["resolution_summary"], out["proposal"]["draft_customer_reply"]
        check("ready", out["meta"]["ready_for_customer_reply"], exp["ready"])
        check("auto_send", out["meta"]["auto_send"], exp["auto_send"])
        for s in exp.get("summary_contains", []):
            if s not in summary:
                fails.append(f"summary thieu '{s}'")
        for s in exp.get("summary_excludes", []):
            if s in summary:
                fails.append(f"summary lo '{s}'")
        for s in exp.get("reply_excludes", []):
            if s in reply:
                fails.append(f"reply lo '{s}'")
    else:
        fails.append(f"kind khong biet: {kind}")
    return (not fails), fails, hall


def run_evaluation(write_csv: bool = True, engine: FlowOpsAIEngine = None) -> Dict[str, Any]:
    engine = engine or FlowOpsAIEngine()
    mode = "gemini" if engine.llm is not None else "offline"
    rows, by_group = [], defaultdict(list)
    for case in load_cases():
        t0 = time.perf_counter()
        try:
            ok, fails, hall = run_case(engine, case)
        except Exception as exc:  # noqa: BLE001 - mot ca loi khong duoc lam hong ca benchmark
            ok, fails, hall = False, [f"EXCEPTION: {exc}"], False
        ms = (time.perf_counter() - t0) * 1000
        row = {"id": case["id"], "group": case["group"], "mode": mode, "passed": ok,
               "hallucination": hall, "latency_ms": round(ms, 2), "notes": " | ".join(fails)}
        rows.append(row)
        by_group[case["group"]].append(row)
    summary = {g: {"total": len(r), "passed": sum(x["passed"] for x in r),
                   "hallucinations": sum(x["hallucination"] for x in r),
                   "avg_latency_ms": round(sum(x["latency_ms"] for x in r) / len(r), 2)} for g, r in by_group.items()}
    total = {"total": len(rows), "passed": sum(r["passed"] for r in rows), "hallucinations": sum(r["hallucination"] for r in rows),
             "avg_latency_ms": round(sum(r["latency_ms"] for r in rows) / len(rows), 2)}
    if write_csv:
        with CSV_FILE.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    return {"mode": mode, "rows": rows, "by_group": summary, "total": total}


def main() -> int:
    cfg = get_ai_config()
    if cfg.mode == "gemini" and not cfg.is_gemini_ready:
        print("AI_MODE=gemini nhung thieu GEMINI_API_KEY -> chay offline.", file=sys.stderr)
    res = run_evaluation()
    print(f"Che do: {res['mode']}")
    for g, s in res["by_group"].items():
        print(f"{g:36s} {s['passed']}/{s['total']}  hallucination={s['hallucinations']}  {s['avg_latency_ms']} ms")
    t = res["total"]
    print(f"{'TONG':36s} {t['passed']}/{t['total']}  hallucination={t['hallucinations']}  {t['avg_latency_ms']} ms")
    for r in res["rows"]:
        if not r["passed"]:
            print("FAIL", r["id"], r["notes"])
    print(f"Chi tiet: {CSV_FILE}")
    return 0 if t["passed"] == t["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
