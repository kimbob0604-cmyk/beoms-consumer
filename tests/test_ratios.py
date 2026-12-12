"""ratios.py·collect_dart_fs.py 시험: 계정 매핑, 분기 단독값, TTM·평균잔액, N/M, 배지 경계, 연결·별도 선택, 정정 보관."""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import collect_dart_fs as F  # noqa: E402
import ratios as R  # noqa: E402

REPRT = ('11013', '11012', '11014', '11011')


def line(sj, aid, nm, cur, add=None):
    return {'sj': sj, 'account_id': aid, 'account_nm': nm, 'cur': cur, 'cur_add': add}


def reports(years=(2024, 2025, 2026), flows=None, bal=None, upto=(2026, 3)):
    """분기마다 같은 값: 손익은 분기당 flows, 잔액 bal. DART 처럼 누적을 함께 넣고 사업보고서는 1년 치"""
    flows = {'revenue': 100, 'cogs': 60, 'op': 20, 'ni': 10, 'ni_parent': 10, **(flows or {})}
    bal = {'assets': 1000, 'liabilities': 400, 'equity': 600, 'equity_parent': 600, 'cur_assets': 500, 'cur_liab': 250,
           'inventory': 120, 'ar': 100, 'ap': 60, **(bal or {})}
    out = {}
    for y in years:
        for i, rp in enumerate(REPRT, 1):
            if (y, i) > upto:
                continue
            r = {k: (v, None) for k, v in bal.items()}
            for k, v in flows.items():
                r[k] = (v * 4, None) if i == 4 else (v, v * i)
            out[(y, rp)] = r
    return out


class ExtractTest(unittest.TestCase):
    def test_account_id_beats_name(self):
        got = R.extract([line('CIS', 'ifrs-full_Revenue', '수익', 100, 300), line('CIS', 'ifrs-full_ProfitLoss', '분기순이익', 9, 27)])
        self.assertEqual(got['revenue'], (100, 300))
        self.assertEqual(got['ni'], (9, 27))

    def test_name_fallback_only_for_nonstandard_code(self):
        got = R.extract([line('BS', '-표준계정코드 미사용-', '매출채권', 5), line('BS', 'ifrs-full_Other', '매입채무', 7)])
        self.assertEqual(got['ar'], (5, None))
        self.assertNotIn('ap', got)

    def test_income_statement_preferred_over_comprehensive(self):
        got = R.extract([line('CIS', 'ifrs-full_ProfitLoss', '당기순이익', 1), line('IS', 'ifrs-full_ProfitLoss', '당기순이익', 2)])
        self.assertEqual(got['ni'][0], 2)

    def test_wide_code_with_pure_name_is_pure(self):
        got = R.extract([line('BS', 'ifrs-full_TradeAndOtherCurrentReceivables', '매출채권', 8),
                         line('BS', 'ifrs-full_TradeAndOtherCurrentPayables', '매입채무 및 기타 유동 채무', 6)])
        self.assertEqual(got['ar'], (8, None))
        self.assertNotIn('ap', got)
        self.assertEqual(got['ap_wide'], (6, None))

    def test_parent_profit_picked_by_identity(self):
        nc = '-표준계정코드 미사용-'
        got = R.extract([line('CIS', 'ifrs-full_ProfitLoss', '당기순이익', 100, 100),
                         line('CIS', nc, '지배기업의 소유주지분', 180, 180), line('CIS', nc, '비지배지분', -10, -10),   # 총포괄이익 쪽
                         line('CIS', nc, '지배기업의 소유지분', 103, 103), line('CIS', nc, '비지배지분', -3, -3),
                         line('BS', 'ifrs-full_NoncontrollingInterests', '비지배지분', 5)])
        self.assertEqual(got['ni_parent'][0], 103)

    def test_profit_filled_when_no_nci(self):
        got = R.extract([line('CIS', 'ifrs-full_ProfitLossAttributableToOwnersOfParent', '지배', 11, 30)])
        self.assertEqual(got['ni'], (11, 30))
        got = R.extract([line('CIS', 'ifrs-full_ProfitLoss', '당기순이익', 11, 30), line('BS', 'ifrs-full_NoncontrollingInterests', '비지배', 4)])
        self.assertNotIn('ni_parent', got)                  # 비지배지분이 있는데 지배분이 없으면 지어내지 않는다


class QuarterTest(unittest.TestCase):
    def test_q4_is_annual_minus_three_quarters(self):
        r = {(2025, '11013'): {'revenue': (10, 10)}, (2025, '11012'): {'revenue': (12, 22)},
             (2025, '11014'): {'revenue': (13, 35)}, (2025, '11011'): {'revenue': (50, None)}}
        q = R.quarterize(r)
        self.assertEqual([q[f'2025Q{i}']['revenue'] for i in range(1, 5)], [10, 12, 13, 15])

    def test_cumulative_difference_beats_three_month_column(self):
        q = R.quarterize({(2025, '11013'): {'revenue': (10, 10)}, (2025, '11012'): {'revenue': (99, 22)}})
        self.assertEqual(q['2025Q2']['revenue'], 12)        # 1분기 정정분이 반기 누적에 흡수된다

    def test_missing_quarter_gives_no_q4_or_ttm(self):
        q = R.quarterize({(2025, '11011'): {'revenue': (50, None)}})
        self.assertNotIn('revenue', q['2025Q4'])
        self.assertIsNone(R.ttm(q, '2025Q4', 'revenue'))

    def test_shift(self):
        self.assertEqual(R.shift('2026Q1', -1), '2025Q4')
        self.assertEqual(R.shift('2026Q3', -4), '2025Q3')


class ComputeTest(unittest.TestCase):
    def test_values(self):
        m = R.compute(R.quarterize(reports()), '2026Q3')['m']
        self.assertAlmostEqual(m['gross_margin'], 0.4)
        self.assertEqual(m['op_amt'], 80)
        self.assertAlmostEqual(m['op_margin'], 0.2)
        self.assertAlmostEqual(m['ni_margin'], 0.1)
        self.assertAlmostEqual(m['roe'], 40 / 600)
        self.assertAlmostEqual(m['roa'], 40 / 1000)
        self.assertAlmostEqual(m['debt_ratio'], 400 / 600)
        self.assertAlmostEqual(m['current_ratio'], 2.0)
        self.assertAlmostEqual(m['quick_ratio'], (500 - 120) / 250)
        self.assertAlmostEqual(m['dso'], 100 / 400 * 365)
        self.assertAlmostEqual(m['dio'], 120 / 240 * 365)
        self.assertAlmostEqual(m['dpo'], 60 / 240 * 365)
        self.assertAlmostEqual(m['ccc'], m['dso'] + m['dio'] - m['dpo'])

    def test_average_uses_balance_four_quarters_earlier(self):
        q = R.quarterize(reports())
        q['2025Q3']['ar'] = 300
        self.assertAlmostEqual(R.compute(q, '2026Q3')['m']['dso'], 200 / 400 * 365)

    def test_roe_uses_parent_and_roa_uses_total(self):
        q = R.quarterize(reports(flows={'ni': 15, 'ni_parent': 9}, bal={'equity_parent': 450, 'nci': 150}))
        m = R.compute(q, '2026Q3')['m']
        self.assertAlmostEqual(m['roe'], 36 / 450)
        self.assertAlmostEqual(m['roa'], 60 / 1000)

    def test_negative_equity_is_nm(self):
        r = R.compute(R.quarterize(reports(bal={'equity': -10, 'equity_parent': -10, 'liabilities': 1010})), '2026Q3')
        self.assertIsNone(r['m']['roe'])
        self.assertIsNone(r['m']['debt_ratio'])
        self.assertEqual(r['nm']['roe'], '자본이 0 이하')

    def test_zero_denominator_is_nm(self):
        r = R.compute(R.quarterize(reports(flows={'revenue': 0, 'cogs': 0})), '2026Q3')
        for k in ('gross_margin', 'op_margin', 'dso', 'dio', 'dpo', 'ccc'):
            self.assertIsNone(r['m'][k], k)

    def test_wide_receivable_is_used_and_labelled(self):
        rep = reports()
        for v in rep.values():
            v['ar_wide'] = v.pop('ar')
        r = R.compute(R.quarterize(rep), '2026Q3')
        self.assertIsNotNone(r['m']['dso'])
        self.assertEqual(r['wide'], ['dso'])


def pair(cur=None, prev=None, **extra):
    base = {'gross_margin': 0.4, 'op_margin': 0.2, 'dso': 60.0, 'dio': 90.0, 'current_ratio': 2.0, 'debt_ratio': 0.5}
    c = {'m': {**base, **(cur or {})}, 'loss': False, 'eq_neg': False, 'inv': 100, 'rev_ttm': 100, 'equation_gap': 0, 'assets': 1e12, **extra}
    p = {'m': {**base, **(prev or {})}, 'inv': 100, 'rev_ttm': 100}
    return c, p


def keys(c, p, stage='브랜드'):
    return [f['k'] for f in R.flags(c, p, stage)]


class FlagTest(unittest.TestCase):
    def test_nothing_when_healthy(self):
        self.assertEqual(keys(*pair()), [])

    def test_liquidity_boundary(self):
        self.assertEqual(keys(*pair({'current_ratio': 1.0})), [])
        self.assertEqual(keys(*pair({'current_ratio': 0.999})), ['liquidity'])

    def test_leverage_boundary(self):
        self.assertEqual(keys(*pair({'debt_ratio': 1.999})), [])
        self.assertEqual(keys(*pair({'debt_ratio': 2.0})), ['leverage'])

    def test_dso_boundary(self):
        self.assertEqual(keys(*pair({'dso': 69.9})), [])
        self.assertEqual(keys(*pair({'dso': 70.0})), ['receivable'])

    def test_inventory_boundary(self):
        self.assertEqual(keys(*pair({'dio': 100.0}, inv=109)), [])
        self.assertEqual(keys(*pair({'dio': 100.0}, inv=111)), ['inventory'])

    def test_inventory_needs_dio_up_too(self):
        self.assertEqual(keys(*pair({'dio': 99.9}, inv=130)), [])
        self.assertEqual(keys(*pair({'dio': 100.0}, inv=130)), ['inventory'])
        self.assertEqual(keys(*pair(inv=130)), [])                                  # 매출만 늦게 따라온 경우
        self.assertEqual(keys(*pair({'dio': None}, inv=130)), [])                   # DIO 를 못 구하면 붙이지 않음
        self.assertEqual(keys(*pair({'dio': 100.0}, {'dio': None}, inv=130)), [])

    def test_margin_boundary(self):
        self.assertEqual(keys(*pair({'gross_margin': 0.3701})), [])
        self.assertEqual(keys(*pair({'gross_margin': 0.3699})), ['margin'])

    def test_sga_only_for_brand_with_flat_gross_margin(self):
        c, p = pair({'op_margin': 0.169})
        self.assertEqual(keys(c, p), ['sga'])
        self.assertEqual(keys(c, p, 'ODM·OEM'), [])
        self.assertEqual(keys(*pair({'op_margin': 0.171})), [])
        self.assertEqual(keys(*pair({'op_margin': 0.1, 'gross_margin': 0.38})), [])      # 매출총이익률이 ±1%p 밖

    def test_error_and_loss_come_first(self):
        c, p = pair({'current_ratio': 0.5}, loss=True, equation_gap=5e10)
        self.assertEqual(keys(c, p), ['error', 'loss', 'liquidity'])

    def test_small_rounding_gap_is_not_error(self):
        self.assertEqual(keys(*pair(equation_gap=1e8)), [])

    def test_thresholds_are_adjustable(self):
        c, p = pair({'current_ratio': 1.2})
        self.assertEqual([f['k'] for f in R.flags(c, p, th={**R.THRESHOLDS, 'current_ratio_min': 1.5})], ['liquidity'])


class BasisTest(unittest.TestCase):
    def test_consolidated_is_default(self):
        self.assertEqual(R.company({'CFS': reports(), 'OFS': reports()})['fs'], 'CFS')

    def test_separate_when_latest_has_no_consolidated(self):
        got = R.company({'CFS': reports(upto=(2025, 4)), 'OFS': reports()})
        self.assertEqual((got['fs'], got['q']), ('OFS', '2026Q3'))

    def test_separate_when_consolidated_history_too_short(self):
        got = R.company({'CFS': {(2026, '11014'): reports()[(2026, '11014')]}, 'OFS': reports()})
        self.assertEqual(got['fs'], 'OFS')

    def test_no_data(self):
        self.assertIsNone(R.company({'CFS': {}, 'OFS': {}}))

    def test_median_skips_missing(self):
        rows = [{'m': {'dso': 10}}, {'m': {'dso': None}}, {'m': {'dso': 30}}]
        self.assertEqual(R.medians(rows, ('dso',)), {'dso': 20})


class CollectTest(unittest.TestCase):
    def test_due(self):
        today, recent = date(2026, 12, 12), {(2026, '11014')}
        self.assertTrue(F.due(None, 2026, '11014', today, recent))
        self.assertFalse(F.due(('ok', '2026-12-10'), 2026, '11014', today, recent))
        self.assertTrue(F.due(('ok', '2026-12-01'), 2026, '11014', today, recent))      # 최근 칸은 7일마다(정정)
        self.assertFalse(F.due(('ok', '2025-01-01'), 2024, '11013', today, recent))
        self.assertTrue(F.due(('none', '2026-12-11'), 2026, '11014', today, recent))     # 갓 지난 분기는 하루 한 번
        self.assertFalse(F.due(('none', '2026-12-11'), 2024, '11013', today, recent))    # 오래 빈 칸은 30일

    def test_periods_only_past_quarter_ends(self):
        self.assertEqual(F.periods(date(2024, 7, 1)), [(2024, '11013'), (2024, '11012')])

    def test_correction_keeps_history_and_empty_does_not_erase(self):
        c = F.connect(Path(':memory:'))
        row = lambda v, r: [('BS', 1, 'ifrs-full_Assets', '자산총계', v, None, 'KRW', r)]
        F.save(c, 'A', 2026, '11014', 'CFS', 'ok', row(1, 'r1'), 'r1', '2026-11-14')
        F.save(c, 'A', 2026, '11014', 'CFS', 'ok', row(2, 'r2'), 'r2', '2026-12-01')
        F.save(c, 'A', 2026, '11014', 'CFS', 'none', [], None, '2026-12-08')
        self.assertEqual(c.execute('SELECT cur, rcept FROM fs_line').fetchall(), [(2.0, 'r2')])
        self.assertEqual(c.execute('SELECT cur, rcept FROM fs_hist').fetchall(), [(1.0, 'r1')])
        self.assertEqual(c.execute('SELECT status, rcept FROM fs_meta').fetchone(), ('ok', 'r2'))


if __name__ == '__main__':
    unittest.main(verbosity=1)


class RevenueSeriesBasisTest(unittest.TestCase):
    """분기 매출 시계열(history.db): 연결이 끊긴 회사는 별도, 달러 공시는 원화로 (2026-12-12)"""

    def _db(self, rows):
        import sqlite3
        c = sqlite3.connect(':memory:')
        c.execute('CREATE TABLE fin (code TEXT, year INT, reprt TEXT, fs TEXT, acc TEXT, cur REAL, cur_add REAL)')
        c.executemany('INSERT INTO fin VALUES (?,?,?,?,?,?,?)', [(code, y, r, fs, 'sales', v, None) for code, y, r, fs, v in rows])
        return c

    def test_stale_consolidated_switches_whole_series_to_separate(self):
        import build_consumer as B
        c = self._db([('000001', 2025, '11013', 'CFS', 100e8), ('000001', 2025, '11013', 'OFS', 99e8),
                      ('000001', 2026, '11013', 'OFS', 120e8)])
        self.assertEqual(B.fin_basis(c, '000001'), 'OFS')
        self.assertEqual(B.fin_quarters(c, '000001'), {'2025Q1': 99.0, '2026Q1': 120.0})   # 연결 값과 섞지 않는다

    def test_consolidated_is_default_when_current(self):
        import build_consumer as B
        c = self._db([('000001', 2026, '11013', 'CFS', 100e8), ('000001', 2026, '11013', 'OFS', 80e8)])
        self.assertEqual(B.fin_basis(c, '000001'), 'CFS')
        self.assertEqual(B.fin_quarters(c, '000001'), {'2026Q1': 100.0})

    def test_usd_uses_quarter_average_rate_and_blanks_missing_months(self):
        import build_consumer as B
        rates = {'2026-01': 1400.0, '2026-02': 1500.0, '2026-03': 1450.0, '2026-04': 1400.0}
        self.assertEqual(B.quarter_fx(rates, '2026Q1'), 1450.0)
        self.assertIsNone(B.quarter_fx(rates, '2026Q2'))                       # 석 달이 다 없으면 채우지 않는다
        self.assertEqual(B.to_krw({'2026Q1': 0.4, '2026Q2': 0.3}, 'USD', rates), {'2026Q1': 580.0})
        self.assertEqual(B.to_krw({'2026Q1': 0.4}, 'KRW', rates), {'2026Q1': 0.4})

    def test_unknown_currency_is_blank_not_assumed_won(self):
        import build_consumer as B
        self.assertIsNone(B.report_currency(None, '950140', 'CFS'))             # 외국기업 코드는 확인 전엔 비운다
        self.assertEqual(B.report_currency(None, '005930', 'CFS'), 'KRW')
        self.assertEqual(B.to_krw({'2026Q1': 1.0}, None, {}), {})
        self.assertIn('비움', B.fin_note('CFS', None))
        self.assertIsNone(B.fin_note('CFS', 'KRW'))
