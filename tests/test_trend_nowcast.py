import math
import random
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import trend_nowcast as T

QS = [T.shift('2019Q1', i) for i in range(28)]


def world(seed=1, link=1.0, noise=.01, n=6):
    """회사 n 곳: 지표 x 는 무작위 걸음, 매출 전년비 y 는 link × x + 잡음"""
    rng, feats, y = random.Random(seed), {}, {}
    for c in 'abcdefghij'[:n]:
        v, x, yy = 0.0, {}, {}
        for q in QS:
            v = .6 * v + rng.gauss(0, .15)
            x[q], yy[q] = v, link * v + rng.gauss(0, noise)
        feats[c], y[c] = x, yy
    return {'shop': feats}, y


class Basics(unittest.TestCase):
    def test_quarters(self):
        self.assertEqual((T.shift('2026Q1', -1), T.shift('2025Q4', 5)), ('2025Q4', '2027Q1'))
        self.assertEqual((T.qdays('2024Q1'), T.qdays('2025Q1'), T.qdays('2026Q4')), (91, 90, 92))

    def test_mean_first_uses_only_first_days(self):
        s = {(date(2026, 10, 1) + timedelta(days=i)).isoformat(): (1.0 if i < 30 else 99.0) for i in range(60)}
        self.assertEqual(T.mean_first(s, '2026Q4', 30), 1.0)
        self.assertIsNone(T.mean_first(s, '2026Q4', 90))                       # 아직 안 온 날이 있으면 세지 않는다
        self.assertIsNone(T.mean_first({k: 0.0 for k in s}, '2026Q4', 30))

    def test_diff_lag(self):
        m = {'2025Q1': 1.0, '2025Q2': 3.0}
        self.assertEqual(T.diff(m), {'2025Q2': 2.0})
        self.assertEqual(T.diff(m, 1), {'2025Q3': 2.0})

    def test_market_move_is_removed(self):
        days = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(731)]
        half = {d: (1.0 if d < '2025' else .5) for d in days}
        f = T.features({'shop': {'': half, 'a': half}}, ['2025Q1'], 90)
        self.assertAlmostEqual(f['shop']['a']['2025Q1'], 0)


class Gate(unittest.TestCase):
    def test_real_signal_adopted(self):
        f, y = world()
        same = [r for r in T.judge(f, y, {}, 1000) if r['lag'] == 0]
        self.assertGreaterEqual(sum(r['ok'] for r in same), 5)

    def test_noise_rejected(self):
        n = 0
        for seed in range(10):
            f, _ = world(seed, 0)
            _, y = world(seed + 100, 0, .1)
            n += sum(r['ok'] for r in T.judge(f, y, {}, 400))
        self.assertLessEqual(n, 3)                                             # 후보 120개 중

    def test_future_does_not_leak(self):
        f, y = world()
        dx, dy = {c: T.diff(m) for c, m in f['shop'].items()}, {c: T.diff(m) for c, m in y.items()}
        before = T.coef('a', '2024Q1', dx, dy)
        for c in dy:
            for q in dy[c]:
                if q >= '2024Q1':
                    dy[c][q] = 50.0
        self.assertEqual(before, T.coef('a', '2024Q1', dx, dy))

    def test_must_beat_export_estimate(self):
        f, y = world()
        site = {'a': {q: .0001 for q in QS}}
        r = next(r for r in T.judge(f, y, site, 400) if r['c'] == 'a' and r['lag'] == 0)
        self.assertEqual((r['ok'], r['why']), (False, '수출 추정을 못 이김'))

    def test_bh(self):
        self.assertEqual(T.bh([.01, .5, .04, .9], .2), [True, False, True, False])


class Combine(unittest.TestCase):
    def test_better_past_gets_more_weight(self):
        qs = QS[:12]
        g, w, past = T.combine([('a', .1, {q: .01 for q in qs}), ('b', .3, {q: .1 for q in qs})])
        self.assertGreater(w[0], .98)
        self.assertAlmostEqual(g, w[0] * .1 + w[1] * .3)
        self.assertAlmostEqual(past[qs[0]], math.exp((math.log(1.01) + math.log(1.1)) / 2) - 1)   # 첫 분기는 과거가 없어 반반

    def test_single(self):
        g, w, past = T.combine([('a', .1, {'2025Q1': .05})])
        self.assertEqual((g, w), (.1, [1.0]))
        self.assertAlmostEqual(past['2025Q1'], .05)


class Run(unittest.TestCase):
    def test_no_adoption_keeps_naive_and_flags(self):
        rq = {T.shift('2019Q1', i): 100.0 * 1.1 ** (i // 4) for i in range(31)}                  # 2019Q1~2026Q3
        st = [{'c': 'a', 'n': '가', 'sector': '화장품', 'rq': rq, 'cnsq': {'2026Q4': [1.0, 0]}},
              {'c': 'b', 'n': '나', 'sector': '화장품', 'rq': {q: v / 1000 for q, v in rq.items()}},
              {'c': 'd', 'n': '라', 'sector': '화장품', 'rq': {q: v for q, v in rq.items() if q < '2026Q1'}}]
        d = T.run({'stocks': st, 'months': [], 'fx': []}, {}, date(2026, 12, 11), 100)
        a, b, c = d['rows']
        self.assertAlmostEqual(a['yoy'], .1, 3)
        self.assertEqual((a['info'], a['outside'], d['check']), ('none', True, 60))
        self.assertTrue(b['unit'] and b['est'] is None and c['stale'] and c['est'] is None)
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'n.db'
            T.save(d, p), T.save(d, p)
            con = sqlite3.connect(p)
            self.assertEqual(con.execute('SELECT COUNT(*) FROM trend_est').fetchone()[0], 1)
            con.close()


if __name__ == '__main__':
    unittest.main()
