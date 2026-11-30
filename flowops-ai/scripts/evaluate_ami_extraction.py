"""Small, auditable benchmark of FlowOps task extraction on AMI meeting text.

Window-level action-item *detection* only. Does not score individual task spans,
assignee, deadline, Case category or production-domain performance.

Usage (from repository root):
  pip install datasets
  python -m scripts.evaluate_ami_extraction --mode offline
  python -m scripts.evaluate_ami_extraction --mode gemini
  python -m scripts.evaluate_ami_extraction --mode offline --jsonl sample_data/real_corpus/ami_meetings.jsonl
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

from ai.config import get_ai_config
from ai.engine import FlowOpsAIEngine

DATASET_ID = "Jvachier/meeting-notes-extractive-v1"
DATASET_REVISION = "v1.1"


def _load_meetings(local_jsonl: str | None) -> dict[str, list[dict]]:
    meetings: dict[str, list[dict]] = defaultdict(list)
    if local_jsonl:
        with Path(local_jsonl).open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                rec = json.loads(line)
                gold = set(rec.get("reference_action_sentences") or [])
                for idx, raw in enumerate(rec["transcript"].splitlines()):
                    speaker, sep, sentence = raw.partition(": ")
                    sentence = sentence if sep else raw
                    meetings[rec["meeting_id"]].append({
                        "sentence_id": idx,
                        "speaker": speaker if sep else "?",
                        "sentence_text": sentence,
                        "gold_action": sentence in gold,
                    })
        return meetings

    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise SystemExit("Install the dataset reader first: pip install datasets") from exc

    rows = load_dataset(DATASET_ID, "ami", revision=DATASET_REVISION, split="test")
    for row in rows:
        meetings[row["note_id"]].append({
            "sentence_id": int(row["sentence_id"]),
            "speaker": row["speaker"],
            "sentence_text": row["sentence_text"],
            "gold_action": row["zone"] == "action_item" and int(row["importance"]) == 1,
        })
    for items in meetings.values():
        items.sort(key=lambda x: x["sentence_id"])
    return meetings


def _sample_windows(meetings: dict[str, list[dict]], width: int, each_label: int, seed: int):
    rng = random.Random(seed)
    positive, negative = [], []
    meeting_ids = sorted(meetings)
    rng.shuffle(meeting_ids)
    for meeting_id in meeting_ids:
        lines = meetings[meeting_id]
        windows = []
        for start in range(0, len(lines), width):
            chunk = lines[start : start + width]
            text = "\n".join(f"{r['speaker']}: {r['sentence_text']}" for r in chunk)
            gold = any(r["gold_action"] for r in chunk)
            windows.append((meeting_id, start, text, gold, [r["sentence_text"] for r in chunk if r["gold_action"]]))
        yes = [w for w in windows if w[3]]
        no = [w for w in windows if not w[3]]
        if yes:
            positive.append(rng.choice(yes))
        if no:
            negative.append(rng.choice(no))
    rng.shuffle(positive)
    rng.shuffle(negative)
    sample = positive[:each_label] + negative[:each_label]
    rng.shuffle(sample)
    return sample


def _metrics(rows: list[dict]):
    tp = sum(r["gold_action"] and r["pred_action"] for r in rows)
    fp = sum(not r["gold_action"] and r["pred_action"] for r in rows)
    fn = sum(r["gold_action"] and not r["pred_action"] for r in rows)
    tn = sum(not r["gold_action"] and not r["pred_action"] for r in rows)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("offline", "gemini"), default="offline")
    parser.add_argument("--jsonl", help="Optional local ami_meetings.jsonl from corpus-preparation step")
    parser.add_argument("--window-lines", type=int, default=12)
    parser.add_argument("--each-label", type=int, default=10, help="Sample at most N positive and N negative windows")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out-dir", default="sample_data/real_corpus/evaluation")
    args = parser.parse_args()
    if args.window_lines < 1 or args.each_label < 1:
        parser.error("--window-lines and --each-label must be positive")

    cfg = get_ai_config()
    cfg.mode = args.mode
    if args.mode == "gemini" and not cfg.api_key.strip():
        parser.error("Gemini requested but GEMINI_API_KEY is missing from .env")

    meetings = _load_meetings(args.jsonl)
    samples = _sample_windows(meetings, args.window_lines, args.each_label, args.seed)
    if not samples:
        parser.error("No usable windows. Check the input dataset and labels.")

    engine = FlowOpsAIEngine(config=cfg)
    outputs = []
    for meeting_id, start, text, gold, gold_sentences in samples:
        begun = time.perf_counter()
        try:
            result = engine.extract_tasks(text, reference_date=date(2026, 11, 29))
            tasks = result.get("proposed_tasks", [])
            engine_name = result.get("engine", "unknown")
            issue = ""
        except Exception as exc:
            tasks, engine_name, issue = [], "error", f"{type(exc).__name__}: {exc}"
        outputs.append({
            "meeting_id": meeting_id,
            "start_sentence": start,
            "gold_action": int(gold),
            "pred_action": int(bool(tasks)),
            "gold_examples": " | ".join(gold_sentences)[:1000],
            "predicted_tasks": json.dumps(tasks, ensure_ascii=False),
            "engine": engine_name,
            "latency_ms": round((time.perf_counter() - begun) * 1000, 1),
            "error": issue,
            "transcript": text,
        })
    actual_mode_used = {x["engine"] for x in outputs}
    metrics = _metrics(outputs)
    metrics.update({
        "requested_mode": args.mode,
        "actual_engines": sorted(actual_mode_used),
        "calls_using_gemini": sum(x["engine"].startswith("gemini:") for x in outputs),
        "calls_using_offline": sum(x["engine"] == "offline" for x in outputs),
        "n_windows": len(outputs),
        "n_meetings_in_dataset": len(meetings),
        "sampling": f"one positive/negative {args.window_lines}-line window per meeting where available; balanced sample",
        "note": "Window-level diagnostic, not task-level recall; AMI annotation is imperfect; fallback-to-offline must not be reported as Gemini quality",
    })
    if args.mode == "gemini" and not any(x.startswith("gemini:") for x in actual_mode_used):
        metrics["warning"] = "Gemini was requested but no model outputs used Gemini. Check API key/model, quotas and fallback."

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    csv_path = out / f"ami_extraction_{args.mode}.csv"
    json_path = out / f"ami_extraction_{args.mode}_summary.json"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(outputs[0]))
        writer.writeheader()
        writer.writerows(outputs)
    json_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"Details: {csv_path}\nSummary: {json_path}")


if __name__ == "__main__":
    main()
