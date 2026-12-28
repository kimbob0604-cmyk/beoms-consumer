"""무료 수집 행과 맥북 세션 행(올리브영, 카카오선물하기) 병합 테스트.

실행: python3 -m unittest tests.test_ranking_merge -v
행은 모두 이 파일에서 만든 시험용 값이다. 실제 수집 결과는 넣지 않았다.
선택 검증: free-collection/ 에 심어 둔 실제 입력과 참고본(환경변수 BEOMS_MERGED_REFERENCE)이 있으면 103행 구성을 대조한다.
"""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

import ranking_input as ri
import run_daily

BASE = Path(__file__).resolve().parents[1]
REFERENCE = ri.parse_datetime("2026-12-17T01:00+09:00")
STAMP = "2026-12-17T00:30:00+09:00"
OLD_STAMP = "2026-12-14T00:30:00+09:00"


def sales_row(channel, category, rank, name, stamp=STAMP):
    return {
        "channel": channel, "market": "KR", "category": category, "rank": rank,
        "product_name": name, "brand": "시험", "price": 10000, "currency": "KRW",
        "source_name": "시험 출처", "source_url": "https://example.com/rank",
        "collected_at": stamp, "last_success_at": stamp, "status": "ok", "note": "",
    }


def trend_row(channel, name, stamp=STAMP):
    return {
        "channel": channel, "market": "US", "category": "beauty_personal_care",
        "product_name": name, "source_name": "시험 출처", "source_url": "https://example.com/tag",
        "trend_metric": "views", "trend_value": 1000, "trend_period": "7d",
        "collected_at": stamp, "last_success_at": stamp, "status": "ok", "note": "",
    }


def free_rows(prefix="무료"):
    rows = [sales_row("hwahae", "beauty_trending", i, f"{prefix} 화해 {i}") for i in range(1, 21)]
    rows += [sales_row("musinsa", "beauty", i, f"{prefix} 무신사 {i}") for i in range(1, 31)]
    rows += [sales_row("amazon_us", "beauty_personal_care", i, f"{prefix} 아마존 {i}") for i in range(1, 31)]
    rows += [trend_row("tiktok_us", f"{prefix} 틱톡 {i}") for i in range(1, 4)]
    return rows


def session_rows(prefix="세션", channels=("oliveyoung", "kakao_gift"), stamp=STAMP):
    rows = []
    for channel in channels:
        rows += [sales_row(channel, "beauty", i, f"{prefix} {channel} {i}", stamp) for i in range(1, 11)]
    return rows


def envelope(rows, collector_id):
    return {"schema_version": 1, "contract": "collector_output_envelope",
            "run": {"collector_id": collector_id, "attempt_at": STAMP, "collector_status": "success",
                    "last_success_at": STAMP, "consecutive_failures": 0, "error_message": ""},
            "rows": rows}


class MergeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schedule = ri.load_schedule(BASE / "ranking_schedule.json")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.free = self.dir / "collector-output.json"
        self.session = self.dir / "mac-session-output.json"
        self.out = self.dir / "rankings.json"
        self.status = self.dir / "rankings-status.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path, payload):
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def convert(self, session=True):
        return ri.convert(self.free, self.out, self.status, self.schedule, REFERENCE,
                          data_origin="collector", session_path=self.session if session else None)

    def items(self, channel):
        data = json.loads(self.out.read_text(encoding="utf-8"))
        for section in data["sections"]:
            for ch in section["channels"]:
                if ch["channel"] == channel:
                    return ch["items"], ch
        return [], {}

    def test_session_rows_join_free_rows(self):
        self.write(self.free, envelope(free_rows(), "free_reverse_collectors"))
        self.write(self.session, envelope(session_rows(), "mac_session_collectors"))
        code, status = self.convert()
        self.assertEqual(code, 0, status.get("failure_reasons"))
        data = json.loads(self.out.read_text(encoding="utf-8"))
        counts = data["meta"]["channel_row_counts"]
        self.assertEqual(counts, {"hwahae": 20, "musinsa": 30, "amazon_us": 30, "tiktok_us": 3,
                                  "oliveyoung": 10, "kakao_gift": 10})
        self.assertEqual(len(self.items("oliveyoung")[0]), 10)
        self.assertEqual(len(self.items("kakao_gift")[0]), 10)
        self.assertEqual(data["meta"]["published_count"], 103)
        self.assertEqual(data["meta"]["merge"]["free_rows"], 83)
        self.assertEqual(data["meta"]["merge"]["session_rows"], 20)
        self.assertEqual(data["meta"]["merge"]["total_rows"], 103)
        self.assertEqual(status["channel_row_counts"], counts)
        self.assertEqual(status["merge"]["total_rows"], 103)
        self.assertEqual(data["status"]["state"], "ok")

    def test_older_session_rows_do_not_cover_a_channel_the_free_collector_got_later(self):
        # 카카오선물하기를 공개 주소로 오늘 받았다. 며칠 전 화면으로 읽어 둔 같은 채널 행이 새 행을 덮으면 안 된다
        rows = free_rows() + [sales_row("kakao_gift", "beauty", i, f"오늘 카카오 {i}") for i in range(1, 21)]
        self.write(self.free, envelope(rows, "free_reverse_collectors"))
        self.write(self.session, envelope(session_rows(prefix="옛", stamp=OLD_STAMP), "mac_session_collectors"))
        code, status = self.convert()
        self.assertEqual(code, 0, status.get("failure_reasons"))
        kakao, _ = self.items("kakao_gift")
        self.assertEqual(len(kakao), 20)
        self.assertTrue(all(r["product_name"].startswith("오늘") for r in kakao))
        self.assertTrue(all(r["product_name"].startswith("옛") for r in self.items("oliveyoung")[0]))   # 무료 수집에 없는 채널은 그대로
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(data["meta"]["merge"]["session_skipped_older"], {"kakao_gift": 10})

    def test_newer_session_rows_still_win(self):
        rows = free_rows() + [sales_row("kakao_gift", "beauty", i, f"어제 카카오 {i}", OLD_STAMP) for i in range(1, 21)]
        self.write(self.free, envelope(rows, "free_reverse_collectors"))
        self.write(self.session, envelope(session_rows(prefix="방금"), "mac_session_collectors"))
        self.assertEqual(self.convert()[0], 0)
        kakao = {r["rank"]: r["product_name"] for r in self.items("kakao_gift")[0]}
        self.assertEqual((kakao[1], kakao[11]), ("방금 kakao_gift 1", "어제 카카오 11"))

    def test_a_free_channel_that_failed_today_keeps_yesterdays_rows(self):
        rows = free_rows() + [sales_row("tiktok_shop_us", "beauty", i, f"틱톡샵 {i}", OLD_STAMP) for i in range(1, 11)]
        self.write(self.free, envelope(rows, "free_reverse_collectors"))
        self.write(self.session, envelope(session_rows(), "mac_session_collectors"))
        self.assertEqual(self.convert()[0], 0)
        self.write(self.free, envelope(free_rows(prefix="새로"), "free_reverse_collectors"))     # 오늘은 틱톡샵을 못 받았다
        code, status = self.convert()
        self.assertEqual(code, 0, status.get("failure_reasons"))
        shop, ch = self.items("tiktok_shop_us")
        self.assertEqual(len(shop), 10)
        self.assertTrue(ch["preserved_from_previous"])
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertIn("channel_preserved", {w["code"] for w in data["status"]["warnings"]})
        self.assertEqual({s["id"] for s in data["sections"]}, {"domestic_mall", "amazon", "tiktok_shop", "tiktok_content"})

    def test_session_row_wins_on_same_channel_category_rank(self):
        rows = free_rows() + [sales_row("oliveyoung", "beauty", 1, "무료쪽 올리브영 1위")]
        self.write(self.free, envelope(rows, "free_reverse_collectors"))
        self.write(self.session, envelope(session_rows(), "mac_session_collectors"))
        code, status = self.convert()
        self.assertEqual(code, 0, status.get("failure_reasons"))
        olive = {r["rank"]: r["product_name"] for r in self.items("oliveyoung")[0]}
        self.assertEqual(olive[1], "세션 oliveyoung 1")
        self.assertEqual(len(olive), 10)
        hwahae = {r["rank"]: r["product_name"] for r in self.items("hwahae")[0]}
        self.assertEqual(hwahae[1], "무료 화해 1")   # 다른 채널 행은 그대로
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(data["meta"]["merge"]["overridden_by_session"], 1)

    def test_same_rank_in_other_channel_or_category_is_not_overridden(self):
        rows = free_rows() + [sales_row("oliveyoung", "beauty_trending", 1, "다른 카테고리 1위")]
        self.write(self.free, envelope(rows, "free_reverse_collectors"))
        self.write(self.session, envelope(session_rows(), "mac_session_collectors"))
        code, _ = self.convert()
        self.assertEqual(code, 0)
        names = {r["product_name"] for r in self.items("oliveyoung")[0]}
        self.assertIn("다른 카테고리 1위", names)
        self.assertEqual(len(names), 11)

    def test_missing_session_file_keeps_previous_rows_marked_stale(self):
        self.write(self.free, envelope(free_rows(), "free_reverse_collectors"))
        self.write(self.session, envelope(session_rows(stamp=OLD_STAMP), "mac_session_collectors"))
        self.assertEqual(self.convert()[0], 0)
        # 다음 실행: 맥북 세션 파일이 없고 무료 수집은 새 값
        self.session.unlink()
        self.write(self.free, envelope(free_rows(prefix="새로"), "free_reverse_collectors"))
        code, status = self.convert()
        self.assertEqual(code, 0, status.get("failure_reasons"))
        data = json.loads(self.out.read_text(encoding="utf-8"))
        for channel in ("oliveyoung", "kakao_gift"):
            items, ch = self.items(channel)
            self.assertEqual(len(items), 10, channel)
            self.assertTrue(ch["preserved_from_previous"], channel)
            self.assertTrue(all(r["product_name"].startswith("세션") for r in items))
        self.assertEqual(self.items("hwahae")[0][0]["product_name"], "새로 화해 1")  # 무료 채널은 갱신
        self.assertIn(data["status"]["state"], ("aging", "stale"))
        self.assertNotEqual(data["status"]["state"], "ok")
        self.assertIn("올리브영", data["status"]["banner"]["message"])
        self.assertIn("카카오선물하기", data["status"]["banner"]["message"])
        self.assertEqual(sorted(data["meta"]["merge"]["preserved_channels"]), ["kakao_gift", "oliveyoung"])
        self.assertEqual(data["meta"]["channel_row_counts"]["oliveyoung"], 10)
        self.assertEqual(data["meta"]["channel_row_counts"]["kakao_gift"], 10)
        self.assertIn("mac_session_missing", {w["code"] for w in data["status"]["warnings"]})
        self.assertEqual(status["state"], data["status"]["state"])

    def test_empty_session_file_does_not_blank_the_channels(self):
        self.write(self.free, envelope(free_rows(), "free_reverse_collectors"))
        self.write(self.session, envelope(session_rows(), "mac_session_collectors"))
        self.assertEqual(self.convert()[0], 0)
        self.write(self.session, envelope([], "mac_session_collectors"))
        code, status = self.convert()
        self.assertEqual(code, 0, status.get("failure_reasons"))
        self.assertEqual(len(self.items("oliveyoung")[0]), 10)
        self.assertEqual(len(self.items("kakao_gift")[0]), 10)

    def test_one_missing_channel_is_preserved_while_the_other_is_fresh(self):
        self.write(self.free, envelope(free_rows(), "free_reverse_collectors"))
        self.write(self.session, envelope(session_rows(prefix="옛", stamp=OLD_STAMP), "mac_session_collectors"))
        self.assertEqual(self.convert()[0], 0)
        self.write(self.session, envelope(session_rows(prefix="새", channels=("oliveyoung",)), "mac_session_collectors"))
        code, _ = self.convert()
        self.assertEqual(code, 0)
        olive, olive_ch = self.items("oliveyoung")
        kakao, kakao_ch = self.items("kakao_gift")
        self.assertTrue(all(r["product_name"].startswith("새") for r in olive))
        self.assertFalse(olive_ch["preserved_from_previous"])
        self.assertTrue(all(r["product_name"].startswith("옛") for r in kakao))
        self.assertTrue(kakao_ch["preserved_from_previous"])

    def test_missing_session_without_previous_fails_and_writes_nothing(self):
        self.write(self.free, envelope(free_rows(), "free_reverse_collectors"))
        code, status = self.convert()          # 맥북 세션 파일 없음, 이전 출력 없음
        self.assertEqual(code, 2)
        self.assertFalse(self.out.exists())
        reasons = {r["code"] for r in status["failure_reasons"]}
        self.assertIn("mac_session_channel_missing", reasons)
        self.assertEqual(status["state"], "failed")

    def test_missing_session_with_previous_lacking_the_channels_keeps_old_file(self):
        self.write(self.free, envelope(free_rows(), "free_reverse_collectors"))
        self.out.write_text(json.dumps({"sections": [], "marker": "이전 파일"}), encoding="utf-8")
        before = self.out.read_bytes()
        code, status = self.convert()
        self.assertEqual(code, 2)
        self.assertEqual(self.out.read_bytes(), before)   # 조용히 비운 새 파일로 덮지 않는다
        self.assertTrue(status["preserved_previous"])

    def test_off_topic_trend_tags_are_dropped_and_counted(self):
        rows = free_rows() + [trend_row("tiktok_us", "#toothache"), trend_row("tiktok_us", "#yellowteethcheck")]
        self.write(self.free, envelope(rows, "free_reverse_collectors"))
        self.write(self.session, envelope(session_rows(), "mac_session_collectors"))
        code, _ = self.convert()
        self.assertEqual(code, 0)
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(data["meta"]["merge"]["total_rows"], 105)
        self.assertEqual(data["meta"]["published_count"], 103)
        self.assertEqual(len(self.items("tiktok_us")[0]), 3)

    def test_without_session_option_behavior_is_unchanged(self):
        self.write(self.free, envelope(free_rows(), "free_reverse_collectors"))
        code, _ = self.convert(session=False)
        self.assertEqual(code, 0)
        self.assertEqual(self.items("oliveyoung")[0], [])

    def test_cli_accepts_session_input(self):
        self.write(self.free, envelope(free_rows(), "free_reverse_collectors"))
        self.write(self.session, envelope(session_rows(), "mac_session_collectors"))
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = ri.main(["convert", str(self.free), "--session-input", str(self.session),
                            "--schedule", str(BASE / "ranking_schedule.json"),
                            "--out", str(self.out), "--status-out", str(self.status),
                            "--data-origin", "collector", "--reference-at", "2026-12-17T01:00+09:00"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(buffer.getvalue())["channel_row_counts"]["kakao_gift"], 10)


class RunDailyWiring(unittest.TestCase):
    def test_convert_step_goes_through_the_merge(self):
        names = [s[0] for s in run_daily.STEPS]
        step = next(s for s in run_daily.STEPS if s[0] == "무료 순위 변환")
        args = step[1]
        self.assertIn("--session-input", args)
        self.assertEqual(args[args.index("--session-input") + 1], "free-collection/mac-session-output.json")
        self.assertLess(names.index("무료 순위 수집"), names.index("무료 순위 변환"))


@unittest.skipUnless((BASE / "free-collection" / "collector-output.json").exists()
                     and (BASE / "free-collection" / "mac-session-output.json").exists(),
                     "free-collection 입력이 심어져 있지 않음")
class PlantedInputs(unittest.TestCase):
    """실제 수집 파일은 날마다 행 수가 달라진다(해시태그 수, 새 채널). 개수를 못 박지 않고 변환이 서고 채널이 빠지지 않는지만 본다."""

    def test_planted_inputs_convert_and_keep_every_collected_channel(self):
        schedule = ri.load_schedule(BASE / "ranking_schedule.json")
        free = json.loads((BASE / "free-collection" / "collector-output.json").read_text(encoding="utf-8"))
        mac = json.loads((BASE / "free-collection" / "mac-session-output.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "rankings.json"
            code, status = ri.convert(BASE / "free-collection" / "collector-output.json", out, None, schedule,
                                      ri.parse_datetime(free["run"]["attempt_at"]), data_origin="collector",
                                      session_path=BASE / "free-collection" / "mac-session-output.json")
            self.assertEqual(code, 0, status.get("failure_reasons"))
            data = json.loads(out.read_text(encoding="utf-8"))
        merge, counts = data["meta"]["merge"], data["meta"]["channel_row_counts"]
        skipped = sum(merge["session_skipped_older"].values())
        self.assertEqual(merge["total_rows"], len(free["rows"]) + len(mac["rows"]) - merge["overridden_by_session"] - skipped)
        self.assertEqual(data["meta"]["published_count"], merge["total_rows"] - len(merge["excluded_off_topic"]))
        for channel in {r["channel"] for r in free["rows"] + mac["rows"]}:
            self.assertGreater(counts.get(channel, 0), 0, channel)


if __name__ == "__main__":
    unittest.main()
