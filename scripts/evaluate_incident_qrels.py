"""Compute proper retrieval metrics against manually curated relevance judgments.

Input JSONL cases: {"case_id", "title", "description", "source_text", "status"?}
Input JSONL queries: {"query", "relevant_case_ids": ["CASE-..."]}

Run from repo root:
python -m scripts.evaluate_incident_qrels \
 --cases sample_data/retrieval_benchmark/labelled_cases.jsonl \
 --queries sample_data/retrieval_benchmark/labelled_queries.jsonl --k 3

No production writes. The included fixture is *illustrative*, not a real-world
relevance corpus. Manually label at least 100 queries on MaintNorm/your cases
before reporting real Precision@3 / Recall@3.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.models import Base, Case, Source
from backend.services.incident_search_service import search_incidents


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()
            if line.strip()]


def evaluate(cases_file: Path, queries_file: Path, k: int = 3) -> dict:
    cases = _read_jsonl(cases_file)
    queries = _read_jsonl(queries_file)
    if not cases or not queries or not 1 <= k <= 20:
        raise ValueError("Nonempty cases and queries and k=1..20 are required")
    case_ids = {case["case_id"] for case in cases}
    if len(case_ids) != len(cases):
        raise ValueError("Duplicate case_id in cases")
    for q in queries:
        refs = q.get("relevant_case_ids", [])
        if not refs:
            raise ValueError("Each query needs at least one relevant_case_id")
        if not set(refs).issubset(case_ids):
            raise ValueError("Query references nonexistent case_id")

    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def fk(conn, record):
        conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    precision, recall, hit, rr = [], [], [], []
    citation_checks, citation_coverage = [], []
    with Session() as db:
        for n, item in enumerate(cases):
            cid = item["case_id"]
            db.add(Case(id=cid, title=item["title"], description=item["description"],
                        category=item.get("category", "GENERAL"),
                        status=item.get("status", "OPEN")))
            if item.get("source_text"):
                db.add(Source(id=f"BENCH-SRC-{n}", case_id=cid,
                              source_type=item.get("source_type", "FIELD_NOTE"),
                              content=item["source_text"]))
        db.commit()
        for query in queries:
            found = search_incidents(db, query_text=query["query"], top_k=k)["results"]
            ids = [item["case_id"] for item in found]
            rel = set(query["relevant_case_ids"])
            matched = [i for i, cid in enumerate(ids) if cid in rel]
            precision.append(len(matched) / k)
            recall.append(len(matched) / len(rel))
            hit.append(float(bool(matched)))
            rr.append(1 / (matched[0] + 1) if matched else 0)
            for item in found:
                references = item["citations"]
                citation_coverage.append(float(bool(references)))
                for ref in references:
                    source = db.get(Source, ref["source_id"])
                    excerpt = ref["excerpt"].removeprefix("...").removesuffix("...")
                    citation_checks.append(float(bool(
                        source and source.case_id == item["case_id"]
                        and excerpt in source.content
                    )))
    engine.dispose()
    n = len(queries)
    return {
        "queries": n, "cases": len(cases), "k": k,
        "precision_at_k": round(sum(precision) / n, 4),
        "recall_at_k": round(sum(recall) / n, 4),
        "hit_at_k": round(sum(hit) / n, 4),
        "mrr_at_k": round(sum(rr) / n, 4),
        "citation_coverage_rate": round(
            sum(citation_coverage) / len(citation_coverage), 4
        ) if citation_coverage else 0.0,
        "citation_integrity_rate": round(
            sum(citation_checks) / len(citation_checks), 4
        ) if citation_checks else None,
        "evaluation_kind": "qrels-file",
        "warning": "Numbers are only as reliable as manual relevance annotations.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--queries", type=Path, required=True)
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    result = evaluate(args.cases, args.queries, args.k)
    text = json.dumps(result, indent=2, ensure_ascii=False)
    print(text)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
