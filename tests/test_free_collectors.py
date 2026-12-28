"""무료 순위 수집기(free_collectors.py)의 읽기 함수 테스트. 네트워크를 쓰지 않는다.

실행: python3 -m unittest tests.test_free_collectors -v
응답과 표는 모두 이 파일에서 만든 시험용 값이다.
"""
import json
import unittest
from pathlib import Path

import free_collectors as fc
import ranking_input as ri

BASE = Path(__file__).resolve().parents[1]
TS = "2026-12-29T08:00:00+09:00"


class Kakao(unittest.TestCase):
    def test_rows_follow_response_order(self):
        payload = {"updatedAt": "12.29 00:00", "products": [
            {"name": "시험 틴트", "brand": {"name": "시험브랜드"}, "price": {"basicPrice": 40000, "sellingPrice": 36000},
             "displayCategoryViews": [{"mdisplayCategoryName": "메이크업"}]},
            {"name": "시험 핸드크림", "brand": {"name": "보기브랜드"}, "price": {}}]}
        rows = fc.kakao_rows(payload, TS)
        self.assertEqual([(r["rank"], r["brand"], r["product_name"], r["price"], r["currency"]) for r in rows],
                         [(1, "시험브랜드", "시험 틴트", 36000, "KRW"), (2, "보기브랜드", "시험 핸드크림", None, "")])
        self.assertEqual({r["channel"] for r in rows}, {"kakao_gift"})
        self.assertEqual({r["category"] for r in rows}, {"beauty"})          # 그전에 화면으로 읽어 둔 행과 같은 분류 이름
        self.assertEqual(rows[0]["note"], "원천 기준 12.29 00:00, 메이크업")
        self.assertEqual(rows[0]["source_url"], "https://gift.kakao.com/ranking/category/2")

    def test_empty_response_gives_no_rows(self):
        self.assertEqual(fc.kakao_rows({}, TS), [])


class OliveYoungGlobal(unittest.TestCase):
    def test_top_orders_rows(self):
        payload = [{"prdtName": "TEST Mask 10ea", "brandName": "TESTBRAND", "saleAmt": "13.50", "nrmlAmt": "27.00",
                    "avgScore": "4.90", "reviewCnt": "10463", "korPrdtName": "시험 마스크 10매"},
                   {"prdtName": "TEST Cream", "brandName": "OTHER", "saleAmt": None, "nrmlAmt": "44.00"},
                   {"prdtName": "No price", "brandName": "X"}] + [{"prdtName": f"p{i}", "brandName": "b"} for i in range(40)]
        rows = fc.oliveyoung_rows(payload, TS)
        self.assertEqual(len(rows), 30)                                     # 30위까지만
        first = rows[0]
        self.assertEqual((first["channel"], first["category"], first["rank"], first["price"], first["currency"]),
                         ("oliveyoung_global", "top_orders", 1, 13.5, "USD"))
        self.assertEqual((first["rating"], first["review_count"]), (4.9, 10463))
        self.assertIn("시험 마스크 10매", first["note"])
        self.assertEqual((rows[1]["price"], rows[2]["price"], rows[2]["currency"]), (44.0, None, ""))


class TikTokShop(unittest.TestCase):
    PAGE = ('<table><tr><th>#</th><th>Product</th><th>Units sold</th><th>Est. revenue</th><th>Avg. price</th><th>Rating</th></tr>'
            '<tr><td><span>1</span></td><td><span class="pmeta"><a class="pn pnl" href="/x">Test Serum</a><span class="cap muted sub">testbrand US Store · Beauty</span></span></td>'
            '<td><b>187,352</b></td><td><b>—<span>†</span></b></td><td>—<span>†</span></td><td>4.6 (49.1K)</td></tr>'
            '<tr><td><span>2</span></td><td><span class="pmeta"><button type="button" class="pnb" data-trial="Test Toner">Test Toner</button><span class="cap muted sub">Sample Editor · Beauty</span></span></td>'
            '<td><b>78,323</b></td><td><b>$3.13M</b></td><td>$1,040.00</td><td>4.2 (25.2K)</td></tr>'
            '<tr><td><span>21</span></td><td></td><td></td><td></td><td></td><td></td></tr></table>')

    def test_items_split_product_and_shop_and_skip_hidden_rows(self):
        items = fc.tiktok_shop_items(self.PAGE)
        self.assertEqual([(i["rank"], i["name"], i["shop"]) for i in items], [(1, "Test Serum", "testbrand US Store"), (2, "Test Toner", "Sample Editor")])

    def test_rows_clean_shop_name_and_blank_withheld_price(self):
        rows = fc.tiktok_shop_rows(fc.tiktok_shop_items(self.PAGE), TS)
        self.assertEqual([(r["rank"], r["brand"], r["product_name"], r["price"], r["currency"]) for r in rows],
                         [(1, "testbrand", "Test Serum", None, ""), (2, "Sample Editor", "Test Toner", 1040.0, "USD")])
        self.assertEqual(rows[0]["rating"], 4.6)
        self.assertIn("187,352", rows[0]["note"])
        self.assertIn("추정", rows[0]["source_name"])
        self.assertEqual({r["channel"] for r in rows}, {"tiktok_shop_us"})


class Contract(unittest.TestCase):
    """새 채널 행이 변환 검사를 그대로 지나가는지: 수집기와 변환기가 따로 놀지 않게 한다."""

    def test_new_channel_rows_pass_validation(self):
        schedule = ri.load_schedule(BASE / "ranking_schedule.json")
        rows = (fc.kakao_rows({"updatedAt": "12.29 00:00", "products": [{"name": f"시험 {i}", "brand": {"name": "b"}, "price": {"sellingPrice": 1000 * i}} for i in range(1, 11)]}, TS)
                + fc.oliveyoung_rows([{"prdtName": f"p{i}", "brandName": "b", "saleAmt": "10.00"} for i in range(10)], TS)
                + fc.tiktok_shop_rows(fc.tiktok_shop_items(TikTokShop.PAGE), TS))
        issues = ri.validate_rows(rows, ri.parse_datetime("2026-12-29T09:00+09:00"), schedule)
        self.assertEqual([i.to_dict() for i in issues if i.severity == "error"], [])

    def test_every_collected_channel_is_registered_and_scheduled(self):
        schedule = json.loads((BASE / "ranking_schedule.json").read_text(encoding="utf-8"))["channels"]
        for channel in ("kakao_gift", "oliveyoung_global", "tiktok_shop_us"):
            self.assertIn(channel, ri.CHANNELS)
            self.assertTrue(schedule[channel]["enabled"], channel)
            self.assertEqual(schedule[channel]["dependency"], "none", channel)       # 공개 주소로 받는다: 맥북 화면 읽기가 필요 없다
        self.assertEqual(ri.mac_session_channels(ri.load_schedule(BASE / "ranking_schedule.json")), ["oliveyoung"])
        self.assertEqual(ri.CHANNELS["tiktok_shop_us"]["group"], "tiktok_shop")       # 콘텐츠 트렌드와 다른 묶음
        self.assertIn("tiktok_shop", [g["id"] for g in ri.GROUPS])

    def test_blocked_address_is_not_worked_around(self):
        src = (BASE / "free_collectors.py").read_text(encoding="utf-8")
        self.assertIn("돌아가지 않고", src)
        self.assertNotIn("Cookie", src)


if __name__ == "__main__":
    unittest.main()
