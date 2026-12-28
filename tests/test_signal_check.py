"""signal_check.py: 꼬리표가 새로 붙은 날 뒤의 주가를 같은 표의 다른 회사 평균과 견준다. 오늘 꼬리표를 날마다 남긴다."""

import sqlite3
import unittest
from datetime import date, timedelta
from pathlib import Path

import fundamentals
import signal_check as sc
import signals

ROOT = Path(__file__).resolve().parents[1]


def days(n, start=date(2015, 1, 5)):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def rows(closes, ds=None):
    ds = ds or days(len(closes))
    out, prev = [], None
    for d, c in zip(ds, closes):
        out.append((d, c, None if prev is None else (c / prev - 1) * 100, c))
        prev = c
    return out


class Starts(unittest.TestCase):
    def test_counts_only_new_episodes(self):
        on = [False, True, True, False, True] + [False] * 30 + [True]
        self.assertEqual(sc.starts(on, 20), [1, 35])          # 4번째 날은 20일 안이라 같은 덩어리
        self.assertEqual(sc.starts(on, 1), [1, 4, 35])

    def test_rolling_position_matches_screen_rule(self):
        closes = [100 + (k % 50) for k in range(400)] + [60] * 3
        s = sc.series(rows(closes))
        pos = sc.positions(s)
        self.assertIsNone(pos[signals.MIN_DAYS - 2])            # 기록이 모자란 날
        self.assertIsNotNone(pos[signals.MIN_DAYS - 1])
        self.assertEqual(pos[-1], 0.0)                         # 창 안의 최저
        screen = signals.price_position(rows(closes))
        self.assertAlmostEqual(pos[-1], screen['pos'], places=3)
        mid = 300
        want = signals.price_position(rows(closes[:mid + 1]))['pos']
        self.assertAlmostEqual(pos[mid], want, places=3)

    def test_spike_events(self):
        closes = [100] * 10 + [106, 112.5, 112.5, 112.5, 112.5, 112.5, 112.5, 112.5, 100]
        ev = sc.events(sc.series(rows(closes)))
        self.assertEqual(ev['spike_up'], [10])                 # 이튿날의 급등은 5일 안이라 한 번
        self.assertEqual(ev['spike_down'], [18])


class Forward(unittest.TestCase):
    def setUp(self):
        n = 200
        self.all = {f'P{k}': sc.series(rows([100] * n)) for k in range(6)}        # 견줄 회사 여섯 곳은 제자리
        self.all['A'] = sc.series(rows([100] * 100 + [100 + k for k in range(1, 101)]))

    def test_relative_to_peer_average(self):
        own, rel = sc.forward(self.all, 'A', 99, 20)
        self.assertAlmostEqual(own, 0.2, places=6)
        self.assertAlmostEqual(rel, 0.2, places=6)

    def test_needs_full_horizon_and_enough_peers(self):
        self.assertIsNone(sc.forward(self.all, 'A', 190, 20))
        few = {k: v for k, v in self.all.items() if k in ('A', 'P0', 'P1')}
        self.assertIsNone(sc.forward(few, 'A', 99, 20))

    def test_tally_holds_back_small_samples(self):
        self.assertEqual(sc.tally([(0.1, 0.1)] * 5), {'n': 5})
        t = sc.tally([(0.1, 0.1)] * 15 + [(-0.1, -0.1)] * 5)
        self.assertEqual((t['n'], t['hit'], t['med']), (20, 0.75, 0.1))

    def test_backtest_and_baseline_shapes(self):
        back = sc.backtest(self.all, start='2015-01-01')
        self.assertEqual([b['k'] for b in back], ['pos_lo', 'pos_hi', 'por_lo', 'por_hi', 'spike_up', 'spike_down'])
        self.assertEqual(back[2]['n'], 0)                       # 실적 기록을 주지 않으면 POR 꼬리표는 없다
        hi = back[1]
        self.assertEqual((hi['n'], hi['firms']), (1, 1))        # A 가 오르기 시작한 날 한 번
        self.assertEqual(set(hi['by']), {'20', '60', '120'})
        base = sc.baseline(self.all, start='2015-01-01')
        self.assertGreater(base['20']['n'], 20)
        self.assertIn('hit', base['20'])


class Log(unittest.TestCase):
    BEAUTY = {'firms': [
        {'c': 'A', 'px': {'d': '2026-12-24', 'pos': 0.05}, 'cq': {'op_m1': -0.2}, 'nc': {'gap': 0.2, 'mae': 0.1}, 'flags': [{'k': 'inv', 'label': '재고 쌓임'}]},
        {'c': 'B', 'px': {'d': '2026-12-23', 'pos': 0.95}, 'cq': {'op_m1': 0.01}, 'nc': {'gap': 0.05, 'mae': 0.1}, 'flags': []},
        {'c': 'C', 'px': None, 'cq': None, 'nc': None}]}

    def test_todays_tags_follow_the_screen_rules(self):
        day, got = sc.todays(self.BEAUTY, [{'c': 'B', 'k': 'lead', 'em1': 0.04}, {'c': 'A', 'k': None}])
        self.assertEqual(day, '2026-12-24')
        self.assertEqual(sorted((c, k) for c, k, _, _ in got),
                         [('A', 'cq_down'), ('A', 'flag_inv'), ('A', 'gap_hi'), ('A', 'pos_lo'), ('B', 'mom_lead'), ('B', 'pos_hi')])

    def test_record_replaces_the_day_and_log_counts_new_runs(self):
        con = sqlite3.connect(':memory:')
        self.addCleanup(con.close)
        ds = days(120, date(2026, 6, 1))
        allp = {'A': sc.series(rows([100] * 120, ds)), **{f'P{k}': sc.series(rows([100] * 120, ds)) for k in range(6)}}
        sc.record(con, ds[0], [('A', 'cq_up', '분기 컨센서스 상향', 0.1), ('A', 'pos_lo', '5년 저점 근처', 0.05)])
        sc.record(con, ds[0], [('A', 'cq_up', '분기 컨센서스 상향', 0.1)])            # 같은 날 다시: 갈아 끼운다
        sc.record(con, ds[1], [('A', 'cq_up', '분기 컨센서스 상향', 0.1)])
        sc.record(con, ds[60], [('A', 'cq_up', '분기 컨센서스 상향', 0.1)])           # 오래 떨어졌다가 다시 붙음
        self.assertEqual(con.execute('SELECT COUNT(*) FROM signal_day').fetchone()[0], 3)
        log = sc.logged(con, allp)
        self.assertEqual((log['start'], log['last'], log['days']), (ds[0], ds[60], 3))
        k = log['kinds'][0]
        self.assertEqual((k['k'], k['n'], k['now']), ('cq_up', 2, 1))
        self.assertEqual(k['by']['20'], {'n': 2})                # 20번에 못 미쳐 평균을 내지 않는다

    def test_rules_are_shared_with_the_page(self):
        self.assertEqual(signals.RULES, {'pos_lo': signals.POS_LO, 'pos_hi': signals.POS_HI, 'cq_move': signals.CQ_MOVE, 'spike': signals.SPIKE})
        js = (ROOT / 'public/js/home.js').read_text(encoding='utf-8')
        for k in signals.RULES:
            self.assertIn(f"rule('{k}')", js)
        for k in fundamentals.RULES:
            self.assertIn(f"rule('{k}')", js)
        self.assertIn("'rules': {**signals.RULES, **fundamentals.RULES,", (ROOT / 'build_beauty.py').read_text(encoding='utf-8'))

    def test_no_advice_words_in_labels(self):
        text = ' '.join([b[1] + b[2] for b in sc.BACK] + list(sc.LOGGED.values()))
        for word in ('매수', '매도', '추천', '사라', '팔아'):
            self.assertNotIn(word, text)


if __name__ == '__main__':
    unittest.main()


class Judge(unittest.TestCase):
    """'아무 날'과 다르다고 적는 기준: 겹치는 기간은 한 묶음, z 는 높게."""

    def setUp(self):
        n = 400
        self.all = {'A': sc.series(rows([100 + k * 0.5 for k in range(n)]))}
        for i in range(6):
            self.all[f'P{i}'] = sc.series(rows([100.0] * n))

    def test_overlapping_windows_count_once(self):
        by = sc.follow(self.all, [('A', k) for k in range(100, 130)])       # 30일 연속으로 붙은 꼬리표
        self.assertEqual(by['20']['n'], 30)
        self.assertEqual(by['20']['eff'], 2)                                # 20거래일 구간 둘에 걸친다
        self.assertEqual(by['120']['eff'], 2)                               # 100~119, 120~129
        self.assertEqual(sc.follow(self.all, [('A', 120 * k) for k in range(1, 3)])['120'], {'n': 2})

    def test_needs_a_high_z_to_call_it_different(self):
        base = {'20': {'hit': 0.43}}
        weak = {'20': {'n': 100, 'eff': 100, 'hit': 0.52}}                  # z 1.8: 한 번만 보면 그럴듯하지만 기준 아래
        strong = {'20': {'n': 400, 'eff': 400, 'hit': 0.52}}                # z 3.6
        few = {'20': {'n': 400, 'eff': 20, 'hit': 0.6}}                     # 횟수는 많아도 묶음이 적다
        for by in (weak, strong, few):
            sc.judge(by, base)
        self.assertFalse(weak['20']['sig'])
        self.assertTrue(strong['20']['sig'])
        self.assertFalse(few['20']['sig'])
        untouched = {'20': {'n': 5}}
        sc.judge(untouched, base)
        self.assertNotIn('sig', untouched['20'])

    def test_neighbouring_conditions_must_agree(self):
        base = {'20': {'hit': 0.43}}
        cell = lambda hit: {'20': {'n': 400, 'eff': 400, 'hit': hit}}
        item = {'by': cell(0.52), 'alt': [{'name': '자리 기준 8%', 'by': cell(0.5)}, {'name': '실적 적용일 7일 늦춤', 'by': cell(0.45)}]}
        for by in (item['by'], *(a['by'] for a in item['alt'])):
            sc.judge(by, base)
        sc.steady(item)
        self.assertTrue(item['by']['20']['sig'])
        self.assertFalse(item['by']['20']['firm'])                          # 이웃 조건 하나가 기준(Z_SOFT)에 못 미친다
        item['alt'][1]['by'] = cell(0.5)
        sc.judge(item['alt'][1]['by'], base)
        sc.steady(item)
        self.assertTrue(item['by']['20']['firm'])
        self.assertGreaterEqual(sc.Z_MIN, 3.0)
        n = len(self.all['A']['d'])
        pos = [None] * 150 + [0.5] * 50 + [0.09] * 30 + [0.5] * (n - 230)
        back = {b['k']: b for b in sc.backtest(self.all, start='2015-01-01', bands={'A': pos}, late={'A': pos})}
        self.assertEqual([a['name'] for a in back['por_lo']['alt']], ['자리 기준 8%', '자리 기준 12%', '실적 적용일 7일 늦춤'])
        self.assertNotIn('alt', back['pos_lo'])
        js = (ROOT / 'public/js/home.js').read_text(encoding='utf-8')
        self.assertIn('경계선', js)

    def test_por_band_events_come_from_given_positions(self):
        n = len(self.all['A']['d'])
        pos = [None] * 150 + [0.5] * 50 + [0.05] * 30 + [0.5] * (n - 230)
        back = {b['k']: b for b in sc.backtest(self.all, start='2015-01-01', bands={'A': pos})}
        self.assertEqual((back['por_lo']['n'], back['por_hi']['n']), (1, 0))
        self.assertEqual(back['por_lo']['first'], self.all['A']['d'][200])

    def test_estimate_record_is_cosmetics_only_with_naive_baseline(self):
        past = lambda y2, a2, y3, a3: [{'q': '2026Q2', 'yoy': y2, 'act_yoy': a2}, {'q': '2026Q3', 'yoy': y3, 'act_yoy': a3}]
        consumer = {'nowcast': {'back': {'q': '2026Q3', 'n': 9, 'hit': 9}, 'mix': {'cos': 2, 'n': 20, 'mae': 0.08, 'mae_flow': 0.1, 'mae_prev': 0.09}},
                    'stocks': [{'sector': '화장품', 'nc': {'past': past(0.1, 0.2, 0.1, 0.3)}},          # 추정도 단순 기준도 맞음
                               {'sector': '화장품', 'nc': {'past': past(0.1, 0.2, 0.1, -0.1)}},         # 둘 다 틀림
                               {'sector': '식음료', 'nc': {'past': past(0.1, 0.2, 0.1, 0.3)}}]}        # 화장품이 아니면 세지 않는다
        e = sc.estimate_record(consumer)
        self.assertEqual((e['n'], e['hit'], e['naive_n'], e['naive']), (2, 1, 2, 1))
        self.assertEqual((e['firms'], e['mae_prev']), (2, 0.09))
        self.assertIsNone(sc.estimate_record({'nowcast': {}}))
