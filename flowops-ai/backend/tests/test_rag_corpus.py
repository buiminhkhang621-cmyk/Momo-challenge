import unittest
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.models import Base, Case, Task, Source, Resolution
from backend.services.rag_corpus_service import build_rag_corpus
from backend.services.incident_search_service import search_incidents


class TestRAGCorpusAndSearch(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        Session = sessionmaker(bind=self.engine)
        self.db = Session()

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(bind=self.engine)

    def test_corpus_and_incident_search(self):
        # Case 1: OPEN case from MEETING
        c1 = Case(id="CASE-101", title="Máy đóng gói A bị kẹt màng", description="Màng bao bì nhăn", status="OPEN", category="EQUIPMENT_ISSUE")
        s1 = Source(id="SRC-101", case_id="CASE-101", source_type="MEETING", content="Lan báo máy đóng gói A bị kẹt màng từ ca sáng")
        t1 = Task(id="TASK-101", case_id="CASE-101", title="Kiểm tra máy đóng gói A", assignee="Lan", due_date=date(2026, 11, 26))

        # Case 2: RESOLVED case
        c2 = Case(id="CASE-102", title="Bảo trì máy in date B", description="Mực in bị mờ", status="RESOLVED", category="EQUIPMENT_ISSUE")
        s2 = Source(id="SRC-102", case_id="CASE-102", source_type="FIELD_NOTE", content="Đã thay đầu phun máy in date B")
        from datetime import datetime
        r2 = Resolution(
            id="RES-102",
            case_id="CASE-102",
            summary="Thay đầu phun thành công",
            verified_by="LeadTech",
            verified_at=datetime.now(),
        )

        self.db.add_all([c1, s1, t1, c2, s2, r2])
        self.db.commit()

        # Build corpus check
        corpus = build_rag_corpus(self.db)
        self.assertTrue(len(corpus) >= 2)
        doc_ids = [d["doc_id"] for d in corpus]
        self.assertIn("CASE:CASE-101:OVERVIEW", doc_ids)
        self.assertIn("SOURCE:SRC-101:0", doc_ids)

        # Search for "máy đóng gói A"
        res = search_incidents(self.db, query_text="Cuộc họp nào nói về máy đóng gói A?", top_k=3)
        self.assertEqual(res["retrieval_method"], "lexical")
        self.assertEqual(len(res["results"]), 1)
        item = res["results"][0]
        self.assertEqual(item["case_id"], "CASE-101")
        self.assertEqual(item["source_id"], "SRC-101")
        self.assertIn("máy đóng gói A", item["excerpt"])
        self.assertIn("TASK-101", item["task_ids"])
        self.assertIsNone(item["relevance_score"])

    def test_search_no_match_returns_empty(self):
        c = Case(id="CASE-1", title="Lỗi bao bì", description="Bao bì rách", status="OPEN")
        self.db.add(c)
        self.db.commit()

        res = search_incidents(self.db, query_text="Robot hàn cánh tay số 9", top_k=3)
        self.assertEqual(len(res["results"]), 0)
        self.assertEqual(res["total"], 0)


if __name__ == "__main__":
    unittest.main()
