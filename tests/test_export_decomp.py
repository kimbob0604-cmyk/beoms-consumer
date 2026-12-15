"""export_decomp.py — 24개월 분해 숫자, 숫자로만 만든 설명, 칸마다 사진, 사이트용 dict"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import collect_motie as M
import collect_trade as T
import export_decomp as E


def trade():
    conn = T.connect(Path(':memory:'))
    conn.executescript(M.SCHEMA)
    conn.execute("INSERT INTO meta VALUES ('complete_ym', '2026-10')")
    months = [E.ym_add('2023-11', k) for k in range(36)]
    for k, ym in enumerate(months):
        conn.execute('INSERT INTO item VALUES (?,?,?,?,?)', (ym, '3304991000', '기초', 1e8 * (1 + k / 35), 0))      # 1억 → 2억$
        conn.execute('INSERT INTO item VALUES (?,?,?,?,?)', (ym, '3304100000', '립', 2e7, 0))                     # 색조 0.2억$ 고정
        for hs in ('3307900000', '3305100000', '3401300000'):
            conn.execute('INSERT INTO item VALUES (?,?,?,?,?)', (ym, hs, '관측한 영', 0, 0))
        conn.execute('INSERT INTO item_country VALUES (?,?,?,?,?)', (ym, '330499', 'US', 4e7 * (1 + k / 17), 0))
        conn.execute('INSERT INTO item_country VALUES (?,?,?,?,?)', (ym, '330499', 'CN', 3e7, 0))
    conn.execute("INSERT INTO motie VALUES ('2026-11', '화장품', 2.3e8, 0.4, '2026-12-01', '')")
    return conn


class DecompTest(unittest.TestCase):
    def setUp(self):
        self.d = E.data(trade())

    def test_window_and_preliminary(self):
        self.assertEqual((self.d['months'][0], self.d['last'], len(self.d['months'])), ('2024-11', '2026-10', 24))
        p = self.d['panels'][0]
        self.assertEqual(p['pre'][0], '2026-11')                          # 확정치 다음 달 잠정치를 빗금 막대로
        self.assertEqual(len(p['series']['기초·메이크업']), 36)          # 앞 12개월은 YoY 계산용

    def test_lines_are_numbers_only(self):
        ls = E.lines(self.d, self.d['panels'][0])
        self.assertTrue(ls[0].startswith('26.10 2.2억$ (YoY'))           # 기초 2.0 + 색조 0.2
        self.assertIn('11월 잠정(산업부) 2.3억$ (+40%)', ls[1])
        self.assertIn('가장 큰 것: 기초·메이크업', ls[2])
        self.assertIn('가장 느린 것 색조 +0%', ls[3])
        ls2 = E.lines(self.d, self.d['panels'][1])
        self.assertTrue(any('미국' in x for x in ls2))
        self.assertLessEqual(len(E.caption(self.d, self.d['panels'][1], '📊 11월 잠정치 · ')), 1024)

    def test_missing_month_is_not_added_as_zero(self):
        conn = trade()
        conn.execute("DELETE FROM item WHERE ym = '2026-10' AND hs = '3304100000'")   # 색조만 빠진 달
        d = E.data(conn)
        self.assertIsNone(E.site(d)['panels'][0]['yoy'][-1])
        self.assertEqual(E.lines(d, d['panels'][0]), ['26.10 일부 품목 값이 없어 합계를 내지 않음'])

    def test_required_category_missing_for_all_months(self):
        conn = trade()
        conn.execute("DELETE FROM item WHERE hs = '3304100000'")
        d = E.data(conn)
        p = d['panels'][0]
        self.assertIsNone(E.summary(d, p)['total'])
        self.assertIsNone(E.summary(d, p)['yoy'])
        for panel in E.site(d)['panels'][:2]:
            self.assertEqual(panel['required'], panel['names'])
            self.assertEqual(panel['yoy'], [None] * 24)
            self.assertIn('합계를 내지 않음', panel['lines'][0])
        del p['series']['색조']
        self.assertIsNone(E.summary(d, p)['total'])

    def test_comparison_month_missing(self):
        p = self.d['panels'][0]
        p['series']['색조'][-13] = None
        m = E.summary(self.d, p)
        self.assertEqual(m['total'], 2.2e8)
        self.assertIsNone(m['yoy'])
        self.assertIsNone(m['gain'])
        self.assertIsNone(m['yoy3'])
        self.assertIn('YoY –', E.lines(self.d, p)[0])

    def test_optional_empty_category_and_zero(self):
        p = {'series': {'가': [0, 1, 2], '나': [None, None, None]}}
        self.assertEqual(E.panel_totals(p, range(3)), [0, 1, 2])
        p['required'] = ['가', '나']
        self.assertEqual(E.panel_totals(p, range(3)), [None] * 3)

    def test_site_shape(self):
        s = E.site(self.d)
        p = s['panels'][1]
        self.assertEqual(len(s['panels']), 4)
        self.assertEqual(len(p['values']['미국']), 24)
        self.assertEqual(len(p['yoy']), 24)
        self.assertIn('그 밖', p['names'])                               # 전체 − 28개국
        self.assertEqual(s['panels'][0]['pre']['ym'], '2026-11')
        self.assertIsNone(s['panels'][2]['pre'])                         # 식음료는 범위가 달라 막대로 안 붙인다

    def test_panel_pngs_one_per_panel(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(E, 'PNG', Path(t) / 'export_decomp.png'):
            out = E.panel_pngs(self.d)
            self.assertEqual([p.name for p, _ in out], [f'export_decomp_{i}.png' for i in range(1, 5)])
            self.assertTrue(all(p.read_bytes()[:4] == b'\x89PNG' and b'matplotlib' not in p.read_bytes().lower() for p, _ in out))


if __name__ == '__main__':
    unittest.main()
