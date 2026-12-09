"""Diagnostic for lexical retrieval using the real MaintNorm .norm file.

This is a *paired lexical-normalization* proxy test, NOT a true relevance
benchmark: MaintNorm does not supply incident-to-incident retrieval qrels.
It creates one synthetic Case per real maintenance work-order text and queries
with the original (noisy) text, using its normalized version as relevant.
No production database is touched. No LLM, no vector DB, no network.

Get MaintNorm: https://github.com/nlp-tlp/maintnorm
Example: python -m scripts.evaluate_maintnorm_retrieval \
  --input path/to/maintnorm/data/company_a/test.norm --limit 100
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


def load_maintnorm(path: Path, limit: int) -> list[tuple[str, str]]:
    """CoNLL two-column form: original_token TAB normalized_token, blank line separates records."""
    if not path.is_file():
        raise FileNotFoundError(path)
    pairs = []
    raw, normalized = [], []
    for line in path.read_text(encoding="utf-8-sig").splitlines() + [""]:
        if not line.strip():
            if raw:
                orig = " ".join(raw)
                norm = " ".join(normalized)
                if len(orig.strip()) >= 4 and len(norm.strip()) >= 4:
                    pairs.append((orig, norm))
                raw, normalized = [], []
                if len(pairs) >= limit:
                    break
            continue
        fields = line.split("\t")
        if len(fields) >= 2:
            raw.append(fields[0])
            # Normalize tags (PII masking tokens are not actual equipment IDs).
            normalized.append(fields[1].strip() or fields[0])
    return pairs


def run(input_path: Path, limit: int, k: int) -> dict:
    if not 1 <= limit <= 1000:
        raise ValueError("--limit must be 1..1000")
    pairs = load_maintnorm(input_path, limit)
    if not pairs:
        raise ValueError("No records parsed from MaintNorm .norm")

    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(conn, rec):
        conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    hit = 0
    reciprocal_ranks = []
    grounded = 0
    with Session() as db:
        for idx, (_, normalized) in enumerate(pairs):
            cid = f"MN-{idx:04d}"
            db.add(Case(id=cid, title=normalized[:250], description=normalized, status="OPEN"))
            db.add(Source(id=f"MNS-{idx:04d}", case_id=cid,
                          source_type="FIELD_NOTE", content=normalized))
        db.commit()

        for idx, (original, _) in enumerate(pairs):
            expected = f"MN-{idx:04d}"
            result = search_incidents(db, query_text=original, top_k=k)
            ids = [item["case_id"] for item in result["results"]]
            if expected in ids:
                hit += 1
                reciprocal_ranks.append(1 / (ids.index(expected) + 1))
                hit_item = result["results"][ids.index(expected)]
                if hit_item["source_id"] == f"MNS-{idx:04d}":
                    grounded += 1
            else:
                reciprocal_ranks.append(0)
    engine.dispose()
    n = len(pairs)
    return {
        "dataset": "MaintNorm (original -> normalized pairs)",
        "source_file": str(input_path),
        "n": n,
        "top_k": k,
        "hit_at_k": round(hit / n, 4),
        "mrr_at_k": round(sum(reciprocal_ranks) / n, 4),
        "grounded_hits": grounded,
        "retrieval_method": "lexical",
        "caveat": (
            "Diagnostic only. Exact normalized pair is a proxy target, "
            "not a human relevance judgment of similar incidents. "
            "MaintNorm labels lexical normalization, not retrieval qrels."
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    result = run(args.input, args.limit, args.k)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
