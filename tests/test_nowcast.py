"""nowcast.py 시험: 수출 가중치, 계절 쪽, 섞기·범위 밖, 진행 중인 분기 고르기, 진행률, 기록(상향·하향·적중)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import consumer as K  # noqa: E402
import nowcast as NC  # noqa: E402


def quarters(start_year: int, n: int):
    return [f'{start_year + i // 4}Q{i % 4 + 1}' for i in range(n)]


class WeightTest(unittest.TestCase):
    def test_confirmed_flow_is_export_only(self):
        self.assertEqual(NC.weight(0.8, 12, 0.4), 1.0)

    def test_weak_flow_is_blended(self):
        self.assertAlmostEqual(NC.weight(0.45, 12, 0.4), 0.5)

    def test_excluded(self):
        self.assertIsNone(NC.weight(0.3, 12, 0.4))          # 상관 0.3 이하
        self.assertIsNone(NC.weight(0.8, 5, 0.4))           # 분기 부족
        self.assertIsNone(NC.weight(0.8, 12, 0.05))         # 수출이 매출의 5%
        self.assertIsNone(NC.weight(0.8, 12, 2.0))          # 수출이 매출보다 훨씬 큼
        self.assertIsNone(NC.weight(None, 12, 0.4))


class CalcTest(unittest.TestCase):
    def setUp(self):
        # 매출은 해마다 10% 성장, 수출은 매출의 절반 — 수출 전년비 = 매출 전년비
        qs = quarters(2022, 16)
        self.rev = {q: 100 * 1.1 ** (i // 4) * (1 + 0.1 * (i % 4)) for i, q in enumerate(qs)}
        self.exp = {q: v / 2 for q, v in self.rev.items()}

    def test_season_uses_trailing_growth(self):
        s = NC.season(self.rev, '2026Q1')
        self.assertAlmostEqual(s['g'], 0.1, places=6)
        self.assertAlmostEqual(s['est'], self.rev['2025Q1'] * 1.1, places=6)

    def test_blend_export_only_matches_consumer_estimate(self):
        q = '2026Q1'
        exp = {**self.exp, q: self.exp['2025Q1'] * 1.3}       # 수출 +30%
        b = NC.blend(exp, self.rev, q, 1.0)
        e = K.estimate(exp, self.rev, q)
        self.assertAlmostEqual(b['est'], e['est'], places=6)
        self.assertAlmostEqual(b['yoy'], 0.3, places=6)
        self.assertIsNone(b['est_season'])

    def test_blend_half(self):
        q = '2026Q1'
        exp = {**self.exp, q: self.exp['2025Q1'] * 1.3}
        b = NC.blend(exp, self.rev, q, 0.5)
        self.assertAlmostEqual(b['est'], 0.5 * b['est_exp'] + 0.5 * b['est_season'], places=6)
        self.assertAlmostEqual(b['yoy'], 0.2, places=6)        # (30% + 10%) ÷ 2

    def test_with_prev_weights_by_past_error(self):
        q = '2026Q1'
        exp = {**self.exp, q: self.exp['2025Q1'] * 1.3}
        b = NC.with_prev(NC.blend(exp, self.rev, q, 1.0), exp, self.rev)
        self.assertAlmostEqual(b['yoy_flow'], 0.3, places=6)          # 섞기 전 값은 남긴다
        self.assertAlmostEqual(b['g_prev'], 0.1, places=6)
        self.assertTrue(0.1 <= b['yoy'] <= 0.3)
        self.assertAlmostEqual(1 + b['yoy'], 1.3 ** b['mix_w'] * 1.1 ** (1 - b['mix_w']), places=3)
        self.assertAlmostEqual(b['est'], b['base'] * (1 + b['yoy']), places=6)

    def test_with_prev_ignores_later_quarters(self):
        q = '2025Q1'
        a = NC.with_prev(NC.blend(self.exp, self.rev, q, 1.0), self.exp, self.rev)
        later = {**self.rev, '2025Q3': 9999.0, '2025Q4': 9999.0}
        b = NC.with_prev(NC.blend(self.exp, later, q, 1.0), self.exp, later)
        self.assertEqual((a['est'], a['mix_w']), (b['est'], b['mix_w']))

    def test_with_prev_falls_back(self):
        q = '2026Q1'
        exp = {**self.exp, q: self.exp['2025Q1'] * 1.3}
        rev = {k: v for k, v in self.rev.items() if k != '2025Q4'}    # 직전 분기 실적이 없으면 수출 추정 그대로
        b = NC.blend(exp, rev, q, 1.0)
        m = NC.with_prev(b, exp, rev)
        self.assertEqual((m['est'], m['mix']), (b['est'], None))
        out = NC.blend({**self.exp, q: self.exp['2025Q1'] * 2.5}, self.rev, q, 1.0)
        self.assertIsNone(NC.with_prev(out, self.exp, self.rev)['est'])   # 범위 밖은 섞어서 살리지 않는다

    def test_out_of_range_hides_number(self):
        q = '2026Q1'
        exp = {**self.exp, q: self.exp['2025Q1'] * 2.5}       # 수출 +150% → 매출 +150%
        b = NC.blend(exp, self.rev, q, 1.0)
        self.assertTrue(b['range'])
        self.assertIsNone(b['est'])
        self.assertIsNone(b['yoy'])

    def test_target_prefers_partial_quarter(self):
        ms = K.months('2024-01', '2025-10')
        krw = [10.0] * len(ms)
        exp_q = {q: s for q, (s, k) in K.quarter_sums(ms, krw).items() if k == 3}
        rev = {q: 60.0 for q in exp_q}
        q, eq, n = NC.target(ms, krw, exp_q, rev)
        self.assertEqual((q, n), ('2025Q4', 1))
        self.assertAlmostEqual(eq[q], 30.0)                    # 1개월 × (작년 분기 30 ÷ 작년 10월 10)

    def test_target_full_quarter_without_revenue(self):
        ms = K.months('2024-01', '2025-09')
        krw = [10.0] * len(ms)
        exp_q = {q: s for q, (s, k) in K.quarter_sums(ms, krw).items() if k == 3}
        rev = {q: 60.0 for q in exp_q if q != '2025Q3'}
        q, _, n = NC.target(ms, krw, exp_q, rev)
        self.assertEqual((q, n), ('2025Q3', 3))
        self.assertIsNone(NC.target(ms, krw, exp_q, {q: 1 for q in exp_q}))   # 실적이 다 나왔으면 없음

    def test_progress_and_eta(self):
        p = NC.progress('2026Q4', '2026-10')
        self.assertEqual([x['done'] for x in p], [True, False, False])
        self.assertEqual([x['eta'] for x in p], [None, '12월 중순', '1월 중순'])


class LogTest(unittest.TestCase):
    def setUp(self):
        self.c = NC.connect(Path(':memory:'))

    def row(self, c, est, q='2026Q4'):
        return {'c': c, 'q': q, 'est': est, 'yoy': None if est is None else est / 100 - 1, 'w': 1.0, 'months': 1}

    def test_revisions(self):
        NC.save(self.c, '2026-10', [self.row('A', 110), self.row('B', 90), self.row('C', None)])
        NC.save(self.c, '2026-11', [self.row('A', 121), self.row('B', 90), self.row('C', 100)])
        r = NC.revisions(self.c, '2026-11')
        self.assertAlmostEqual(r['A']['chg'], 0.1)
        self.assertAlmostEqual(r['B']['chg'], 0.0)
        self.assertNotIn('C', r)                                # 지난 기록이 범위 밖(빈 값)

    def test_same_month_rebuild_overwrites(self):
        NC.save(self.c, '2026-10', [self.row('A', 110)])
        NC.save(self.c, '2026-10', [self.row('A', 115)])
        self.assertEqual(self.c.execute('SELECT COUNT(*), MAX(est) FROM est').fetchone(), (1, 115.0))

    def test_accuracy_uses_last_record_before_actual(self):
        NC.save(self.c, '2026-10', [self.row('A', 130), self.row('B', 95)])
        NC.save(self.c, '2026-11', [self.row('A', 115), self.row('B', 95)])
        actual = {'A': {'2025Q4': 100, '2026Q4': 110}, 'B': {'2025Q4': 100, '2026Q4': 104}}
        a = NC.accuracy(self.c, actual)['2026Q4']
        self.assertEqual(a['n'], 2)
        self.assertEqual(a['hit'], 1)                           # A 늘 것 → 늘었음(맞음), B 줄 것 → 늘었음(틀림)
        self.assertAlmostEqual(a['mae'], (115 / 110 - 1 + 1 - 95 / 104) / 2, places=6)


if __name__ == '__main__':
    unittest.main()
