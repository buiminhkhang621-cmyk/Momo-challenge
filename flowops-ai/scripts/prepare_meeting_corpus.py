import json
from pathlib import Path
from collections import defaultdict
from datasets import load_dataset

dataset = load_dataset(
    "Jvachier/meeting-notes-extractive-v1",
    "ami",
    revision="v1.1",
    split="test",
)

meetings = defaultdict(list)

for row in dataset:
    meetings[row["note_id"]].append(row)

out = Path("sample_data/real_corpus")
out.mkdir(parents=True, exist_ok=True)

with (out / "ami_meetings.jsonl").open(
    "w", encoding="utf-8"
) as f:
    for meeting_id, rows in list(meetings.items())[:20]:
        rows.sort(key=lambda x: x["sentence_id"])

        record = {
            "meeting_id": meeting_id,
            "source": "AMI",
            "transcript": "\n".join(
                f'{r["speaker"]}: {r["sentence_text"]}'
                for r in rows
            ),
            "reference_action_sentences": [
                r["sentence_text"]
                for r in rows
                if r["zone"] == "action_item"
                and r["importance"] == 1
            ],
        }

        f.write(
            json.dumps(record, ensure_ascii=False) + "\n"
        )

print("Saved:", out / "ami_meetings.jsonl")


