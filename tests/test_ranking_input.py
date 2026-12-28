"""순위 자동 투입 계약 테스트.

실행: python3 -m unittest test_ranking_input -v
샘플 데이터는 테스트 fixture이며 실제 수집 결과가 아니다.
"""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import ranking_input as ri
from collector_contract import BaseCollector

BASE = Path(__file__).resolve().parents[1]
REFERENCE = ri.parse_datetime("2026-12-17T00:30+09:00")


class RankingInputTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schedule = ri.load_schedule(BASE / "ranking_schedule.json")

    def validate_file(self, path, **kwargs):
        loaded = ri.load_input(path)
        issues = ri.validate_run(loaded.run) + ri.validate_rows(
            loaded.rows, REFERENCE, self.schedule, **kwargs)
        return loaded, issues

    def test_schedule_covers_all_channels(self):
        for channel in ri.CHANNELS:
            cfg = ri.channel_schedule(self.schedule, channel)
            self.assertTrue(cfg.get("run_times_kst"), channel)
            self.assertTrue(cfg.get("interval_hours"), channel)
            self.assertIsNotNone(
                ri.next_scheduled_at(self.schedule, channel, REFERENCE), channel)

    def test_next_scheduled_at_domestic(self):
        # 기준 2026-12-17 00:30 KST, 국내 몰 실행 시각 08:00과 20:00
        next_at = ri.next_scheduled_at(self.schedule, "oliveyoung", REFERENCE)
        self.assertEqual(ri.iso(next_at), "2026-12-17T08:00:00+09:00")
        next_amazon = ri.next_scheduled_at(self.schedule, "amazon_us", REFERENCE)
        self.assertEqual(ri.iso(next_amazon), "2026-12-17T03:00:00+09:00")
        next_tiktok = ri.next_scheduled_at(self.schedule, "tiktok_kr", REFERENCE)
        self.assertEqual(ri.iso(next_tiktok), "2026-12-17T09:00:00+09:00")

    def test_sample_fixture_conversion(self):
        loaded, issues = self.validate_file(BASE / "tests" / "fixtures" / "sample-input.csv")
        errors = [i for i in issues if i.severity == "error"]
        self.assertEqual(errors, [], [i.to_dict() for i in errors])
        # 국내 몰 마지막 성공 2026-12-13이라 오래됨 경고가 있어야 한다
        self.assertIn("stale_data", {i.code for i in issues})

        output = ri.build_output(loaded, issues, self.schedule, REFERENCE, "fixture")
        self.assertTrue(output["is_fixture"])
        self.assertFalse(output["publishable"])
        self.assertEqual(output["meta"]["published_count"], 12)
        self.assertEqual(output["meta"]["sample_count"], 4)
        self.assertEqual(output["samples_excluded"]["count"], 4)
        self.assertEqual(output["status"]["state"], "stale")
        self.assertEqual(output["status"]["banner"]["level"], "strong")
        self.assertTrue(output["status"]["alert"]["should_alert"])

        sections = {s["id"]: s for s in output["sections"]}
        self.assertEqual(set(sections),
                         {"domestic_mall", "amazon", "tiktok_shop", "tiktok_content"})
        self.assertIn("판매 순위 아님", sections["tiktok_content"]["badge"])

        domestic_ranks = []
        for channel in sections["domestic_mall"]["channels"]:
            if channel["items"]:
                domestic_ranks.append(
                    (channel["channel"], [i["rank"] for i in channel["items"]]))
                self.assertEqual(channel["last_success_at"][:10], "2026-12-13")
                self.assertEqual(channel["last_attempt_at"],
                                 "2026-12-16T08:35:00+09:00")
                self.assertEqual(channel["next_scheduled_at"],
                                 "2026-12-17T08:00:00+09:00")
                self.assertEqual(channel["freshness"], "stale")
        self.assertEqual(domestic_ranks, [
            ("oliveyoung", [1, 2, 3]),
            ("hwahae", [1, 2, 3]),
            ("musinsa", [1, 8, 10]),
            ("kakao_gift", [1, 3, 4]),
        ])
        # 견본 행은 게시 섹션에 들어가지 않는다
        for group_id in ("amazon", "tiktok_content"):
            for channel in sections[group_id]["channels"]:
                self.assertEqual(channel["items"], [], channel["channel"])

    def test_templates_are_valid_fixtures(self):
        for name in ("template.csv", "template.json"):
            loaded, issues = self.validate_file(BASE / "tests" / "fixtures" / name)
            errors = [i.to_dict() for i in issues if i.severity == "error"]
            self.assertEqual(errors, [], f"{name}: {errors}")
            self.assertTrue(all(r["status"] == "sample" for r in loaded.rows), name)

    def test_error_fixture_detection(self):
        _, issues = self.validate_file(BASE / "tests" / "fixtures" / "error-input.csv")
        codes = {i.code for i in issues if i.severity == "error"}
        expected = {
            "duplicate_rank", "missing_source_url", "invalid_source_url",
            "empty_product_name", "negative_price", "rating_out_of_range",
            "negative_review_count", "invalid_date", "missing_rank",
            "missing_trend_metric", "missing_trend_value",
            "missing_trend_period", "disallowed_metric_for_channel",
        }
        self.assertTrue(expected.issubset(codes),
                        f"빠진 코드: {expected - codes}, 전체: {codes}")
        # 아마존 오류 행 마지막 성공 2026-12-01이라 오래됨도 잡힌다
        self.assertIn("stale_data", {i.code for i in issues})

    def test_fail_on_stale_blocks_sample(self):
        _, issues = self.validate_file(BASE / "tests" / "fixtures" / "sample-input.csv", fail_on_stale=True)
        stale_errors = [i for i in issues
                        if i.code == "stale_data" and i.severity == "error"]
        self.assertTrue(stale_errors)

    def test_previous_file_preserved_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "rankings.json"
            status_out = Path(tmp) / "status.json"
            sentinel = '{"previous": "success", "keep": true}\n'
            out.write_text(sentinel, encoding="utf-8")
            code, status = ri.convert(
                BASE / "tests" / "fixtures" / "error-input.csv", out, status_out,
                self.schedule, REFERENCE, data_origin="fixture")
            self.assertEqual(code, 2)
            self.assertEqual(out.read_text(encoding="utf-8"), sentinel)
            saved = json.loads(status_out.read_text(encoding="utf-8"))
            self.assertEqual(saved["state"], "failed")
            self.assertTrue(saved["preserved_previous"])
            self.assertEqual(saved["banner"]["level"], "strong")
            self.assertTrue(saved["failure_reasons"])
            self.assertTrue(saved["alert"]["should_alert"])
            self.assertEqual(saved["alert"]["level"], "high")
            self.assertTrue(saved["channels"])
            for channel in saved["channels"]:
                self.assertIn("next_scheduled_at", channel)
                self.assertIn("last_success_at", channel)

    def test_collector_failure_envelope_preserves_previous(self):
        with tempfile.TemporaryDirectory() as tmp:
            envelope = {
                "schema_version": 1,
                "run": {
                    "collector_id": "domestic_mall_collector",
                    "run_id": "test-failed-run",
                    "attempt_at": "2026-12-17T08:00+09:00",
                    "collector_status": "failed",
                    "consecutive_failures": 2,
                    "last_success_at": "2026-12-13",
                    "next_scheduled_at": "2026-12-17T20:00+09:00",
                    "error_message": "테스트 fixture 실패 사유",
                },
                "rows": [{
                    "channel": "oliveyoung", "market": "KR", "category": "beauty",
                    "rank": 1, "product_name": "이전 값 fixture",
                    "source_name": "fixture", "source_url": "https://example.invalid/x",
                    "collected_at": "2026-12-13", "last_success_at": "2026-12-13",
                    "status": "stale", "note": "테스트 fixture다.",
                }],
            }
            input_path = Path(tmp) / "failed-envelope.json"
            input_path.write_text(json.dumps(envelope, ensure_ascii=False),
                                  encoding="utf-8")
            out = Path(tmp) / "rankings.json"
            out.write_text('{"previous": true}\n', encoding="utf-8")
            code, status = ri.convert(input_path, out, Path(tmp) / "status.json",
                                      self.schedule, REFERENCE, data_origin="fixture")
            self.assertEqual(code, 2)
            self.assertEqual(out.read_text(encoding="utf-8"), '{"previous": true}\n')
            self.assertIn("collector_failed",
                          {r["code"] for r in status["failure_reasons"]})
            self.assertTrue(status["alert"]["should_alert"])
            self.assertEqual(status["alert"]["consecutive_failures"], 2)

    def test_success_conversion_writes_output_and_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "rankings.json"
            status_out = Path(tmp) / "status.json"
            code, status = ri.convert(
                BASE / "tests" / "fixtures" / "sample-input.csv", out, status_out,
                self.schedule, REFERENCE, data_origin="fixture")
            self.assertEqual(code, 0)
            output = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(output["meta"]["published_count"], 12)
            self.assertTrue(output["is_fixture"])
            saved_status = json.loads(status_out.read_text(encoding="utf-8"))
            self.assertEqual(saved_status["state"], "stale")
            self.assertFalse(saved_status["preserved_previous"])
            oliveyoung = next(c for c in saved_status["channels"]
                              if c["channel"] == "oliveyoung")
            self.assertEqual(oliveyoung["schedule"]["run_times_kst"],
                             ["08:00"])
            self.assertEqual(oliveyoung["next_scheduled_at"],
                             "2026-12-17T08:00:00+09:00")

    def test_collector_permission_gate(self):
        class DummyCollector(BaseCollector):
            def fetch_rows(self, attempt_at):
                return []

        collector = DummyCollector(
            collector_id="domestic_mall_collector",
            channels=["oliveyoung"], schedule=self.schedule)
        with self.assertRaises(PermissionError):
            collector.run(datetime(2026, 12, 17, 8, 0, tzinfo=ri.KST))


if __name__ == "__main__":
    unittest.main()
