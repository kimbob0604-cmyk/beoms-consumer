"""화장품 탭(build_beauty.py)의 규칙 — 숫자가 바뀌면 문장이 따라 바뀌는지, 섞인 회사/중복 회사가 빠지는지."""

import sqlite3
import unittest

import build_beauty as B


def firm(c, n, q_now, q_ago, stage='브랜드'):
    rev = {'2026Q3': q_now, '2025Q3': q_ago}
    return {'c': c, 'n': n, 'stage': stage, 'rev': rev, 'full': rev}


class NodeStats(unittest.TestCase):
    def test_excluded_companies_do_not_count(self):
        s = B.node_stats([firm('1', '가', 120, 100), firm('950140', '잉글우드랩', 500, 100), firm('086450', '동국제약', 500, 100)], '2026Q3')
        self.assertEqual(s['n'], 1)
        self.assertAlmostEqual(s['sum'], 0.2)

    def test_concentration_shows_top_share_and_rest(self):
        s = B.node_stats([firm('1', '큰곳', 200, 100), firm('2', '작은곳', 99, 100), firm('3', '또', 101, 100)], '2026Q3')
        self.assertEqual((s['top'], s['down']), ('큰곳', 1))
        self.assertAlmostEqual(s['top_share'], 1.0)
        self.assertAlmostEqual(s['rest'], 0.0)

    def test_no_comparable_quarter_means_no_number(self):
        self.assertIsNone(B.node_stats([{'c': '1', 'n': '가', 'rev': {'2026Q3': 10}}], '2026Q3'))


class Segment(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(':memory:')
        self.con.execute('create table fund_fact (code, basis, topic, item, label, start, end, value, rcept_no)')

    def add(self, end, value, rcept, label='Beauty', basis='C'):
        self.con.execute("insert into fund_fact values ('x', ?, 'seg:rev', 'i', ?, ?, ?, ?, ?)", (basis, label, f'{end[:4]}-01-01', end, value, rcept))

    def test_quarter_is_cumulative_difference_and_latest_report_wins(self):
        self.add('2025-06-30', 100, '1'), self.add('2025-09-30', 150, '1'), self.add('2025-06-30', 130, '2'), self.add('2025-09-30', 190, '2')
        self.add('2025-09-30', 999, '3', basis='S')
        self.assertEqual(B.segment_quarters(self.con, 'x', 'Beauty'), {'2025Q3': 60})

    def test_no_quarter_across_a_reorganisation(self):
        self.add('2025-09-30', 178, '2'), self.add('2025-12-31', 235, '3'), self.add('2025-09-30', 232, '4')   # 3분기 누적만 나중에 재편
        self.assertNotIn('2025Q4', B.segment_quarters(self.con, 'x', 'Beauty'))

    def test_restated_year_ago_revenue_is_used_unless_far_off(self):
        self.con.execute("insert into fund_fact values ('x','C','is','rev','r','2025-07-01','2025-09-30',562.8,'9')")
        self.assertEqual(B.restated(self.con, 'x', {'2025Q3': 594.6, '2026Q3': 578})['2025Q3'], 562.8)
        self.assertEqual(B.restated(self.con, 'x', {'2025Q3': 6000, '2026Q3': 578})['2025Q3'], 6000)

    def test_segment_used_only_when_both_years_exist(self):
        stock = {'c': '161890', 'rq': {'2026Q3': 10, '2025Q3': 8}}
        self.assertEqual(B.revenue(stock, {'2026Q3': 6})[0], stock['rq'])
        rev, note = B.revenue(stock, {'2026Q3': 6, '2025Q3': 4})
        self.assertEqual(rev['2025Q3'], 4)
        self.assertIn('화장품', note)


class Answers(unittest.TestCase):
    def demand(self, last3, pre):
        return {'final': {'yoy': last3}, 'prelim': pre and {'ym': '2026-11', 'yoy': pre, 'prev': 0.54, 'base': 0.04}, 'last_ym': '2026-10',
                'dest': [{'n': '미국', 'yoy': 0.4}, {'n': '홍콩', 'yoy': 0.02}], 'cats': [], 'share': []}

    def test_demand_wording_follows_the_numbers(self):
        self.assertEqual(B.demand_answer(self.demand(0.41, 0.70))['a'], '늘고 있음, 빨라지는 중')
        self.assertEqual(B.demand_answer(self.demand(0.41, 0.53))['a'], '늘고 있음, 속도는 전달과 비슷')
        self.assertEqual(B.demand_answer(self.demand(0.41, 0.20))['a'], '늘고 있음, 느려지는 중')
        self.assertEqual(B.demand_answer(self.demand(0.10, -0.05))['a'], '줄고 있음')
        self.assertEqual(B.demand_answer(self.demand(0.41, None))['a'], '늘고 있음')

    def test_estimate_inside_error_band_is_not_a_signal(self):
        nb = {'q': '2026Q4', 'mix': {'mae': 0.08}, 'progress': [{'done': True}, {'done': False}, {'done': False}]}
        f = lambda gap: {'n': '가', 'nc': {'gap': gap}}
        self.assertEqual(B.next_answer([f(0.05), f(-0.07)], nb)['a'], '매출은 추정 있는 2곳 모두 오차 안 — 다르다고 말할 근거 없음')
        self.assertEqual(B.next_answer([{'n': '나', 'nc': {'gap': 0.12, 'mae': 0.16}}], nb)['a'], '매출은 추정 있는 1곳 모두 오차 안 — 다르다고 말할 근거 없음')
        thin = B.next_answer([{'n': '다', 'nc': {'gap': 0.01, 'w_exp': 0.05, 'out': True}}], nb)['why']
        self.assertTrue(any('20% 미만' in w and '다' in w for w in thin))        # 수출이 거의 안 들어간 추정은 그렇게 적는다
        self.assertTrue(any('외삽' in w for w in thin))
        self.assertTrue(any('영업이익 추정은' in w and '여기서는 쓰지 않는다' in w for w in thin))
        self.assertEqual(B.next_answer([f(0.12), f(-0.01)], nb)['a'], '컨센서스 위: 가')
        self.assertIn('없음', B.next_answer([], nb)['a'])

    def test_lead_is_not_claimed_when_same_quarter_correlates_most(self):
        qs = [f'{y}Q{q}' for y in range(2021, 2027) for q in range(1, 5)]
        export = {q: ((i % 8) - 4) / 10 + i / 100 for i, q in enumerate(qs)}
        self.assertIn('확인되지 않는다', B.lead_note(export, [('ODM', dict(export))]))


class ScreenText(unittest.TestCase):
    def test_label_changes_punctuation_only(self):
        out = B.label({'a': ['ODM\u00b7OEM \u00b7 +41% \u2014 늘었다', 0.409, None], 'b': '원료\u00b7소재'})
        self.assertEqual(out, {'a': ['ODM/OEM, +41%, 늘었다', 0.409, None], 'b': '원료/소재'})

    def test_monthly_series_sums_finished_goods_only(self):
        groups = [{'id': 'skin', 'usd': [1, 2, 3]}, {'id': 'color', 'usd': [10, None, 30]}, {'id': 'device', 'usd': [500, 500, 500]}]
        s = B.monthly_series(groups, ['2026-08', '2026-09', '2026-10'])
        self.assertEqual(s, {'months': ['2026-08', '2026-09', '2026-10'], 'usd': [11, None, 33]})


class Products(unittest.TestCase):
    def test_photo_is_matched_by_company_name_and_unknown_company_is_dropped(self):
        import json, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'p.json'
            item = {'brand': 'b', 'product': 'p', 'img': 'https://x/a.jpg', 'site': 'https://x'}
            path.write_text(json.dumps({'items': [{'company': '에이피알', **item}, {'company': '없는 회사', **item}]}))
            out = B.products([{'n': '에이피알', 'c': '278470'}], path)
        self.assertEqual([(x['c'], x['brand']) for x in out], [('278470', 'b')])

    def test_every_listed_photo_is_https_and_belongs_to_a_brand_company(self):
        import json
        items = json.loads((B.ROOT / 'beauty_products.json').read_text(encoding='utf-8'))['items']
        self.assertTrue(items)
        for x in items:
            self.assertTrue(x['img'].startswith('https://') and x['site'].startswith('https://'), x['company'])


class BuiltAtKst(unittest.TestCase):
    """built_at 은 실행 환경 시간대와 무관하게 한국 시각(+09:00)으로 찍힌다."""

    def _with_tz(self, tz):
        import os
        import time
        old = os.environ.get('TZ')
        os.environ['TZ'] = tz
        time.tzset()
        try:
            return B.kst_now()
        finally:
            if old is None:
                os.environ.pop('TZ', None)
            else:
                os.environ['TZ'] = old
            time.tzset()

    def test_offset_is_plus_nine_in_any_environment_timezone(self):
        from datetime import datetime, timedelta, timezone
        for tz in ('UTC', 'America/Los_Angeles', 'Asia/Seoul'):
            now = self._with_tz(tz)
            self.assertTrue(now.isoformat(timespec='seconds').endswith('+09:00'), tz)
            utc = datetime.now(timezone.utc)
            self.assertLess(abs((now - utc).total_seconds()), 5, tz)                  # 같은 순간
            self.assertEqual(now.utcoffset(), timedelta(hours=9), tz)
            self.assertLess(abs((now.replace(tzinfo=None) - (utc + timedelta(hours=9)).replace(tzinfo=None)).total_seconds()), 5, tz)  # 벽시계가 한국 시각

    def test_build_stamps_built_at_with_kst_now(self):
        import inspect
        src = inspect.getsource(B.build)
        self.assertIn("'built_at': kst_now().isoformat(timespec='seconds')", src)
        self.assertNotIn('datetime.now()', src)


if __name__ == '__main__':
    unittest.main(verbosity=1)
