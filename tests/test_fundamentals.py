"""fundamentals.py: 분기 실적에서 네 분기 합, 실적 기준 POR 의 5년 범위, 실적 발표 때 컨센서스와 벌어진 기록."""

import json
import unittest
from datetime import date, timedelta
from pathlib import Path

import build_beauty as B
import consumer as K
import fundamentals as F


def weekdays(start, n):
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


class Quarters(unittest.TestCase):
    ROWS = [(2025, '11013', 'OFS', 'op', 9, 9), (2025, '11013', 'CFS', 'op', 10, 10), (2025, '11013', 'CFS', 'sales', 100, 100),
            (2025, '11012', 'CFS', 'op', 20, 30), (2025, '11014', 'CFS', 'op', 30, 60), (2025, '11011', 'CFS', 'op', 100, 100),
            (2025, '11011', 'CFS', 'ni', 1, 1), (2025, '99999', 'CFS', 'op', 1, 1)]

    def test_consolidated_wins_and_q4_is_annual_minus_three_quarters(self):
        qs = F.quarters(self.ROWS)
        self.assertEqual(qs[(2025, 1)], {'op': 10, 'sales': 100})        # 별도(9)가 아니라 연결(10)
        self.assertEqual(qs[(2025, 4)]['op'], 40)                         # 100 - 3분기 누적 60
        self.assertEqual(sorted(qs), [(2025, 1), (2025, 2), (2025, 3), (2025, 4)])

    def test_foreign_filer_uses_quarter_average_rate(self):
        qs = F.quarters([(2025, '11013', 'CFS', 'op', 2, 2)], fx={'2025-01': 1400, '2025-02': 1500, '2025-03': 1600})
        self.assertEqual(qs[(2025, 1)]['op'], 3000)
        self.assertIsNone(F.quarters([(2025, '11012', 'CFS', 'op', 2, 4)], fx={})[(2025, 2)]['op'])     # 환율이 없으면 뺀다

    def test_trailing_needs_four_joined_quarters_and_waits_for_filing(self):
        qs = {(2024, q): {'op': 10.0, 'sales': 100.0} for q in range(1, 5)}
        qs[(2025, 2)] = {'op': 50.0, 'sales': 100.0}                      # 2025년 1분기가 빠져 이어지지 않는다
        t = F.trailing(qs)
        self.assertEqual(len(t), 1)
        self.assertEqual(t[0], ('2025-03-31', 40.0, 400.0, '2024Q4'))     # 사업보고서는 해 끝에서 90일 뒤부터 쓴다
        self.assertEqual(F.cumulative(qs, 2024, 3), 30.0)
        self.assertIsNone(F.cumulative(qs, 2025, 3))


class Band(unittest.TestCase):
    def setUp(self):
        self.days = weekdays(date(2024, 1, 1), 300)
        self.ttm = [('2023-01-01', 100e8, 1000e8, '2022Q3'), (self.days[150], 200e8, 1000e8, '2023Q4')]

    def test_multiple_uses_cap_in_eok_and_profit_in_won(self):
        caps = [(d, 1000 + k) for k, d in enumerate(self.days)]            # 억
        b = F.valuation_band(caps, self.ttm)
        self.assertAlmostEqual(b['now'], (1000 + 299) / 200, places=2)     # 1,299억 / 200억
        self.assertEqual((b['n'], b['loss'], b['q'], b['op'], b['opm']), (300, 0.0, '2023Q4', 200.0, 0.2))
        self.assertLess(b['lo'], b['med'])
        self.assertLess(b['med'], b['hi'])
        self.assertLess(b['hi'], 11.5)                                     # 위 10%를 잘라 낸 값이라 최고(11.5배)보다 낮다
        self.assertGreater(b['pos'], 0.4)

    def test_loss_gives_no_multiple_and_short_history_gives_no_band(self):
        caps = [(d, 1000) for d in self.days]
        b = F.valuation_band(caps, [('2023-01-01', 100e8, 1000e8, '2022Q3'), (self.days[200], -5e8, 900e8, '2023Q4')])
        self.assertIsNone(b['now'])
        self.assertIsNone(b['pos'])
        self.assertGreater(b['loss'], 0.3)
        self.assertIsNone(F.valuation_band(caps[:100], self.ttm))
        self.assertIsNone(F.valuation_band([], self.ttm))

    def test_daily_positions_only_look_back(self):
        caps = [(d, 1000 + k) for k, d in enumerate(self.days)]
        pos = F.band_positions(caps, self.ttm)
        self.assertEqual(len(pos), 300)
        self.assertIsNone(pos[F.MIN_DAYS - 1])                             # 그날까지 쌓인 날이 모자라다
        self.assertEqual(pos[149], 1.0)                                    # 오르기만 했으니 그날이 가장 비싸다
        self.assertEqual(pos[150], 0.0)                                    # 이익이 두 배로 공시된 날 가장 싸진다
        self.assertEqual(F.band_positions([(d, None) for d in self.days], self.ttm), [None] * 300)


class Surprise(unittest.TestCase):
    def test_first_post_per_quarter_and_five_percent_edge(self):
        rows = [('2026Q1', '2026-05-01', 110, 100), ('2026Q1', '2026-05-09', 50, 100),      # 같은 분기의 뒤 글은 버린다
                ('2026Q2', '2026-08-01', 96, 100), ('2026Q3', '2026-11-01', 90, 100), ('2025Q4', '2026-02-01', -5, -20),
                ('2025Q3', '2025-11-01', None, 100)]
        s = F.surprise(rows)
        self.assertEqual((s['n'], s['beat'], s['miss'], s['meet'], s['from']), (4, 2, 1, 1, '2025Q4'))
        self.assertEqual(s['last'][0], ['2025Q4', None, -5, -20])           # 컨센서스가 적자면 비율은 내지 않는다
        self.assertEqual(s['last'][-1][:2], ['2026Q3', -0.1])
        self.assertIsNone(F.surprise([]))
        self.assertEqual(F.surprise(rows, n=2)['n'], 2)


class Consensus(unittest.TestCase):
    QS = {**{(2025, q): {'op': 100e8, 'sales': 1000e8} for q in range(1, 5)}, **{(2026, q): {'op': 150e8, 'sales': 1200e8} for q in range(1, 4)}}

    def firm(self, q4, annual):
        return {'cq': {'q': '2026Q4', 'op': q4, 'sales': 1300}, 'ops': [[2025, 400, False], [2026, annual, True], [2027, 900, True]]}

    def test_year_ago_profit_and_annual_minus_three_quarters(self):
        f = self.firm(160, 620)
        self.assertIsNone(B.consensus_check(f, self.QS))                   # 620 - 450 = 170, 4분기 컨센 160 과 10억 차이
        self.assertEqual((f['cq']['op_ly'], f['cq']['opm_ly'], f['cq']['op_annual']), (100.0, 0.1, 170.0))
        self.assertAlmostEqual(f['cq']['op_yoy'], 0.6)

    def test_flag_when_annual_and_quarter_disagree(self):
        flag = B.consensus_check(self.firm(100, 620), self.QS)             # 170 대 100
        self.assertEqual((flag['k'], flag['label']), ('cns', '연간, 분기 컨센 어긋남'))
        self.assertIn('170억', flag['why'])
        for word in ('매수', '매도', '추천'):
            self.assertNotIn(word, flag['why'])

    def test_only_fourth_quarter_and_only_with_data(self):
        f = {'cq': {'q': '2026Q3', 'op': 100, 'sales': 1300}, 'ops': [[2026, 620, True]]}
        self.assertIsNone(B.consensus_check(f, self.QS))
        self.assertNotIn('op_annual', f['cq'])
        self.assertIsNone(B.consensus_check({'cq': None}, self.QS))
        self.assertIsNone(B.consensus_check(self.firm(100, 620), {}))


class Extrapolation(unittest.TestCase):
    def test_estimate_reports_the_range_it_was_fitted_on(self):
        qs = [f'{y}Q{q}' for y in range(2022, 2027) for q in range(1, 5)]
        exp = {q: 100 * (1.05 ** i) * (1.3 if i % 5 == 0 else 1) for i, q in enumerate(qs)}
        rev = {q: 500 * (1.04 ** i) * (1.2 if i % 5 == 0 else 1) for i, q in enumerate(qs[:-1])}
        e = K.estimate(exp, rev, qs[-1])
        self.assertLessEqual(e['x_lo'], e['x_hi'])
        self.assertEqual(len(e['pts4']), 4)
        self.assertTrue(all(e['x_lo'] - 1e-4 <= x <= e['x_hi'] + 1e-4 for x, _ in e['pts4']))       # pts4 는 소수 넷째 자리로 줄인 값


if __name__ == '__main__':
    unittest.main()


class SecondPass(unittest.TestCase):
    """2026-12-29 2차: 실적을 쓸 수 있게 된 날에 접수일을 반영하고, 상회/하회 기록은 공시된 연결 실적과 맞는 글만."""

    def test_trailing_waits_for_a_late_filing(self):
        rows = [(2025, c, 'CFS', 'op', 10, 10 * i, n) for i, (c, n) in enumerate(
            [('11013', '20250514000001'), ('11012', '20250814000001'), ('11014', '20251230000001')], 1)]
        rows.append((2025, '11011', 'CFS', 'op', 40, 40, '20260318000001'))
        qs = F.quarters(rows)
        self.assertEqual(qs[(2025, 3)]['filed'], '2025-12-30')
        ttm = F.trailing(qs)
        self.assertEqual(ttm[-1][0], '2026-03-31')                         # 사업보고서: 기한(90일)이 접수일보다 늦다
        late = F.quarters([r if r[1] != '11011' else (*r[:6], '20260520000001') for r in rows])
        self.assertEqual(F.trailing(late)[-1][0], '2026-05-21')            # 기한을 넘겨 낸 보고서는 접수일 다음 날부터
        self.assertEqual(F.trailing(late, delay=7)[-1][0], '2026-05-28')
        self.assertNotIn('filed', F.quarters([r[:6] for r in rows])[(2025, 1)])     # 접수번호가 없는 옛 자료도 그대로 돈다

    def test_surprise_uses_the_post_that_matches_the_consolidated_figure(self):
        rows = [('2026Q2', '2026-08-12 09:14', 708, 942, '영업(잠정)실적(공정공시)'),                  # 별도 실적이 먼저 올라온다
                ('2026Q2', '2026-08-12 09:15', 1103, 952, '연결재무제표기준영업(잠정)실적(공정공시)'),
                ('2026Q1', '2026-05-08 09:09', 512, 662, '영업(잠정)실적(공정공시)')]
        s = F.surprise(rows, actual={'2026Q2': 1103.4, '2026Q1': 789.0})
        self.assertEqual((s['n'], s['beat'], s['miss'], s['skip']), (1, 1, 0, 1))      # 1분기는 맞는 글이 없어 뺀다
        self.assertEqual((s['from'], s['to']), ('2026Q2', '2026Q2'))
        loose = F.surprise(rows)                                                        # 공시 값이 없으면 제목에 '연결'이 든 글을 먼저
        self.assertEqual(loose['last'][-1][2], 1103)
        self.assertEqual(loose['last'][0][2], 512)


class Scope(unittest.TestCase):
    """회사 범위와 판단 지도의 자리."""

    def test_cover_counts_what_is_in_and_says_why_the_rest_is_out(self):
        firms = [{'c': '000010', 'n': '가'}, {'c': '000020', 'n': '업종 밖'}]
        c = B.cover(['000010', '000030', '000035', '000040', '000050', '000060'],
                    {'000030': '나홀딩스', '000035': '나우', '000040': '작은곳', '000050': '큰곳'},
                    {'000010': 1000, '000030': 800, '000035': 50, '000040': 100, '000050': 900}, firms)
        self.assertEqual((c['n'], c['hit'], c['cap'], c['cap_in'], c['extra']), (6, 1, 2850, 1000, ['업종 밖']))
        why = {o['n']: o['why'] for o in c['out']}
        self.assertEqual(why, {'나홀딩스': '지주사', '나우': '우선주', '작은곳': '시총 500억 아래', '큰곳': '공시 업종 확인 전', '000060': '시세 없음'})
        scope = {'ksic': {'204': '기타 화학제품 제조'}, 'firms': {'000050': '204', '000040': '20423'}, 'holding': ['000050']}
        self.assertEqual(B.cover(['000050'], {'000050': '큰곳'}, {'000050': 900}, firms, scope)['out'][0]['why'], '지주사')
        scope['holding'] = []
        self.assertEqual(B.cover(['000050'], {'000050': '큰곳'}, {'000050': 900}, firms, scope)['out'][0]['why'], '공시 업종이 기타 화학제품 제조')
        self.assertEqual(B.cover(['000040'], {}, {'000040': 900}, firms, scope)['out'][0]['why'], '화장품 제조, 다음에 넣을 곳')
        real = json.loads((Path(B.__file__).parent / 'beauty_scope.json').read_text(encoding='utf-8'))
        self.assertLessEqual(set(real['firms'].values()), set(real['ksic']))                # 업종 코드마다 이름이 있다
        self.assertEqual([o['n'] for o in c['out']][:2], ['큰곳', '나홀딩스'])          # 시가총액 큰 순

    def test_stance_splits_valuation_and_expectation(self):
        band = lambda pos, loss=0.0: {'pos': pos, 'loss': loss}
        self.assertEqual(B.stance({'band': band(0.1), 'cq': {'op_m1': 0.05}}, None), {'val': 'lo', 'exp': 'up', 'why': None})
        self.assertEqual(B.stance({'band': band(0.9), 'cq': {'op_m1': -0.05}}, 0.0)['exp'], 'down')
        self.assertEqual(B.stance({'band': band(0.5), 'cq': {'op_m1': 0.05}}, -0.05), {'val': 'mid', 'exp': 'mixed', 'why': None})
        self.assertEqual(B.stance({'band': band(0.5), 'cq': {'op_m1': 0.01}}, 0.0)['exp'], 'flat')
        self.assertEqual(B.stance({'band': band(None)}, None), {'val': None, 'exp': None, 'why': '영업손실'})
        self.assertEqual(B.stance({'band': band(0.05, 0.6)}, 0.1)['why'], '범위의 절반 넘게 영업손실')
        self.assertEqual(B.stance({'band': None}, None)['why'], '기록 짧음')
        self.assertIn("'val_lo': VAL_LO", Path(B.__file__).read_text(encoding='utf-8'))      # 화면이 같은 기준을 읽는다
