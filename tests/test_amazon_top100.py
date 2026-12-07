"""amazon_top100.py 시험: 실제 PDF 파싱(파일이 없으면 건너뜀) · 가짜 보고서 둘로 build 의 prev 비교 · 멱등 저장."""
import unittest
from pathlib import Path

import amazon_top100 as az

PDF = Path("/Users/beomjun/Downloads/NH정지윤_국가별_아마존_Top_100_261130.pdf")
CODES = {"에이피알": "278470", "아모레퍼시픽": "090430"}


def _add(conn, asof, items, cat="Skin Care"):
    cur = conn.execute("INSERT INTO report(asof,source,category,file,sha1,ingested_at) VALUES(?,?,?,?,?,?)",
                       (asof, "NH투자증권 리서치(정지윤)", cat, "x.pdf", "sha" + asof, "now"))
    for cc, rk, co, br, pr in items:
        conn.execute("INSERT INTO item VALUES(?,?,?,?,?,?,?,?)", (cur.lastrowid, cc, rk, co, br, pr, 10.0, 0))
    conn.commit()


@unittest.skipUnless(PDF.exists(), "실제 PDF 없음")
class TestParse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rep = az.parse_pdf(PDF)
        cls.b = cls.rep["blocks"]

    def row(self, cc, rank):
        return next(i for i in self.b[cc]["items"] if i["rank"] == rank)

    def test_meta_and_blocks(self):
        self.assertEqual(self.rep["asof"], "2026-11-30T07:15")
        self.assertEqual(self.rep["category"], "Skin Care")
        self.assertEqual(self.rep["source"], "NH투자증권 리서치(정지윤)")
        self.assertEqual(sorted(self.b), sorted(az.CC_ORDER))

    def test_rows(self):
        r = self.row("US", 1)
        self.assertEqual((r["company"], r["brand"], r["product"], r["price"], r["offer"]),
                         ("에이피알", "메디큐브", "제로 모공 패드", 13.23, True))
        r = self.row("DE", 1)
        self.assertEqual((r["company"], r["brand"], r["product"], r["price"]),
                         ("뷰티셀렉션", "바이오던스", "콜라겐 리얼 딥 마스크팩(4매입)", 8.76))
        r = self.row("ES", 96)
        self.assertEqual((r["brand"], r["product"], r["price"]), ("바이오던스", "씨켈프 토너 패드", 18.24))
        r = self.row("IT", 100)
        self.assertEqual((r["company"], r["product"], r["price"], r["offer"]),
                         ("디에프에스컴퍼니", "블랙 라이스 프로바이오틱스 에센스", 45.04, True))

    def test_header_counts(self):
        it = self.b["IT"]
        self.assertEqual(it["header"]["메디큐브"], 26)
        self.assertEqual(sum(1 for i in it["items"] if i["brand"] == "메디큐브"), 26)
        self.assertEqual(self.rep["warnings"], [])

    def test_ingest_twice(self):
        conn = az.connect(":memory:")
        self.assertEqual(az.ingest(conn, PDF), "new")
        self.assertEqual(az.ingest(conn, PDF), "dup")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM report").fetchone()[0], 1)
        d = az.build(conn, CODES)
        self.assertEqual(len(d["countries"]), 6)
        self.assertEqual(d["asof"], "2026-11-30 07:15")
        self.assertIsNone(d["prev_asof"])
        us = d["countries"][0]
        self.assertEqual(us["items"][0]["code"], "278470")
        self.assertEqual(us["header"]["메디큐브"], 16)


class TestBuild(unittest.TestCase):
    def test_prev_compare(self):
        conn = az.connect(":memory:")
        _add(conn, "2026-11-29T07:15", [
            ("US", 1, "에이피알", "메디큐브", "제로 모공 패드"),
            ("US", 5, "뷰티셀렉션", "바이오던스", "딥 마스크"),
            ("US", 9, "에이피알", "메디큐브", "젤리 폼"),
        ])
        _add(conn, "2026-11-30T07:15", [
            ("US", 1, "뷰티셀렉션", "바이오던스", "딥  마스크"),   # 공백 차이는 같은 제품
            ("US", 2, "에이피알", "메디큐브", "제로 모공 패드"),
            ("US", 3, "에이피알", "메디큐브", "신제품 세럼"),
            ("IT", 1, "에이피알", "메디큐브", "제로 모공 패드"),
        ])
        d = az.build(conn, CODES)
        self.assertEqual(d["prev_asof"], "2026-11-29 07:15")
        us = d["countries"][0]
        by = {i["product"]: i for i in us["items"]}
        self.assertEqual(by["딥  마스크"]["prev_rank"], 5)
        self.assertFalse(by["딥  마스크"]["new"])
        self.assertEqual(by["제로 모공 패드"]["prev_rank"], 1)
        self.assertIsNone(by["신제품 세럼"]["prev_rank"])
        self.assertTrue(by["신제품 세럼"]["new"])
        apr = next(c for c in us["by_company"] if c["company"] == "에이피알")
        self.assertEqual((apr["n"], apr["prev_n"], apr["best"], apr["code"]), (2, 2, 2, "278470"))
        c = next(c for c in d["companies"] if c["company"] == "에이피알")
        self.assertEqual((c["total"], c["prev_total"], c["top10"]), (3, 2, 3))
        self.assertEqual(c["by_cc"], {"US": 2, "IT": 1})
        self.assertEqual(len([h for h in d["history"] if h["company"] == "에이피알"]), 2)

    def test_replace_same_asof(self):
        conn = az.connect(":memory:")
        _add(conn, "2026-11-30T07:15", [("US", 1, "에이피알", "메디큐브", "a")])
        self.assertEqual(az.build(conn, CODES)["countries"][0]["n"], 1)


if __name__ == "__main__":
    unittest.main()
