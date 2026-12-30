"""10일 단위 화장품 수출 속보 읽기 (collect_prelim.py). 글과 숫자는 모두 지어낸 것이다"""
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import requests

import collect_prelim as cp

KMJ = """[증권 김명주]
27년 3월 1~{d}일 화장품 수출 데이터(잠정치)

1. 국가별 수출액 증감(% MoM)
- 전체: {u}(+1.0% MoM)
- (조업일수 미고려) 중국 +9.0%, 미국 +9.0%
- (조업일수 고려) 전체 +9.0%, 중국 +9.0%, 미국 +9.0%

2. 국가별 수출액 증감(% YoY)
- 전체: {u}({g}% YoY)
- (조업일수 미고려) 중국 -5.0%, 미국 +50.0%
- (조업일수 고려) 전체 +22.0%, 중국 -1.0%, 미국 +55.0%

3. 국가별 비중(%)
- 중국 10.0%, 미국 20.0%
"""
KYOBO = """2027년 3/1~20 화장품 수출

화장품
> 전체 ${u}m (yy 20%, mm 1%)
> 미국 $90.0m (yy 50%, mm 4%)

※영업일수 감안한 일 평균 수출
화장품
> 전체 $20.0m (yy 30%, mm 1%)
"""
HANWHA = """[증권 한유정] 음식료/화장품 3월 11~20일 수출 잠정치 발표
▶ 11~20일 기준(수리일)
라면: 666억(-4.5% yoy, -23.8% mom) / 5,046만달러(6.3% yoy, -22.4% mom)
화장품전체: 2,800억(10.0% yoy, -15.2% mom) / 2억달러(20.0% yoy)
-기초화장품 1,400억(5.0% yoy, -22.2% mom) / 1억 50만달러(14.5% yoy)
-입술화장품 140억(-35.7% yoy, -15.0% mom) / 1,000만달러(-28.8% yoy)
▶ 1~20일 누적 기준(수리일)
화장품전체: 5,600억(8.0% yoy, 1.2% mom) / 4억달러
"""
HANWHA_KRW = """[증권 한유정] 음식료/화장품 3월 1~10일 수출 잠정치 발표
▶ 1~10일 기준(수리일, 원화 기준)
화장품전체 2800억({g}% yoy, 22.2% mom)
- 기초화장품 1400억(10% yoy, 14.6% mom)
"""


def post(i, text, dt='2027-03-21T00:00:00+00:00'):
    return {'id': i, 'dt': dt, 'text': text}


class ParseTest(unittest.TestCase):
    def test_dollars(self):
        for s, v in (('8억 4,577만달러', 845.77), ('5.21억달러', 521), ('3,037만 달러', 30.37), ('2억달러', 200), ('3억6,612만 달러', 366.12)):
            self.assertAlmostEqual(cp.dollars(s), v)
        self.assertIsNone(cp.dollars('5,277억'))

    def test_kmj_takes_yoy_part_only(self):
        r = {x[3]: x for x in cp.parse_kmj(KMJ.format(d=20, u='4억 달러', g='+20.0'), '2027-03-21')}
        self.assertEqual(r['전체'][:7], ('2027-03', '1~20', '전체', '전체', 400, 20.0, 22.0))
        self.assertEqual((r['중국'][5], r['중국'][6], r['미국'][5]), (-5.0, -1.0, 50.0))

    def test_kyobo_ignores_daily_average_table(self):
        r = cp.parse_kyobo(KYOBO.format(u='400.0'), '2027-03-21')
        self.assertEqual([(x[3], x[4], x[5]) for x in r], [('전체', 400.0, 20.0), ('미국', 90.0, 50.0)])

    def test_kyobo_month_has_items(self):
        r = cp.parse_kyobo('2027년 3월 화장품 수출\n\n화장품\n> 전체 $1,169.5m (yy 53%, mm -1%)\n\n색조\n> 유럽 5국 $11.5m (yy -31%, mm 18%)', '2027-04-01')
        self.assertEqual(r[0][1:6], ('월', '전체', '전체', 1169.5, 53.0))
        self.assertEqual(r[1][1:6], ('월', '색조', '유럽 5국', 11.5, -31.0))

    def test_hanwha_prefers_dollars(self):
        r = {x[2]: x for x in cp.parse_hanwha(HANWHA, '2027-03-21', {})}
        self.assertEqual(r['기초'][1:6], ('11~20', '기초', '전체', 100.5, 14.5))
        self.assertEqual((r['립'][4], r['립'][5], r['립'][7]), (10.0, -28.8, 0))
        self.assertNotIn('전체', r)

    def test_hanwha_won_is_converted_only_when_rate_makes_sense(self):
        T = {('2027-03', '1~10'): (200.0, 32.0)}
        r = cp.parse_hanwha(HANWHA_KRW.format(g=20), '2027-03-11', T)
        self.assertEqual(r[0][4:], (100.0, 21.0, None, 1))
        self.assertEqual(cp.parse_hanwha(HANWHA_KRW.format(g=621.1), '2027-03-11', T), [])      # 글의 오타
        self.assertEqual(cp.parse_hanwha(HANWHA_KRW.format(g=20), '2027-03-11', {}), [])

    def test_december_post_in_january(self):
        t = HANWHA.replace('3월 11~20일', '12월 21~31일').replace('▶ 11~20일', '▶ 21~31일')
        self.assertEqual({x[:2] for x in cp.parse_hanwha(t, '2027-01-01', {})}, {('2026-12', '21~말')})

    def test_other_posts_are_ignored(self):
        for f in (cp.parse_kmj, cp.parse_kyobo, lambda t, d: cp.parse_hanwha(t, d, {})):
            self.assertEqual(f('김치 수출 활로 찾는 회사들', '2027-03-21'), [])


class CollectTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.db, self.log = Path(d.name) / 'p.db', []

    def go(self, day, posts):
        def fake(ch, before=None, q=None):
            if isinstance(posts, Exception):
                raise posts
            return [] if before else posts.get(ch, [])
        with mock.patch.object(cp, 'fetch', side_effect=fake) as f:
            code = cp.collect(day, path=self.db, log=self.log.append)
        return code, f.call_count

    def full(self, kyobo='400.0'):
        return {'kmj_retailcosmetics': [post(1, KMJ.format(d=20, u='4억 달러', g='+20.0'))], 'kyobofnbcosmetic': [post(2, KYOBO.format(u=kyobo))], 'hanwha_yujunghan': [post(3, HANWHA)]}

    def test_due(self):
        self.assertEqual(cp.due(date(2027, 3, 25))[:2], ('2027-03', '1~20'))
        self.assertEqual(cp.due(date(2027, 3, 11))[:2], ('2027-03', '1~10'))
        self.assertEqual(cp.due(date(2027, 1, 1))[:2], ('2026-12', '월'))

    def test_second_run_does_not_call_out(self):
        self.assertEqual(self.go(date(2027, 3, 21), self.full())[0], 0)
        self.assertEqual(self.go(date(2027, 3, 22), self.full()), (0, 0))

    def test_not_yet_then_late(self):
        self.assertEqual(self.go(date(2027, 3, 21), {})[0], 4)
        self.assertEqual(self.go(date(2027, 3, 24), {})[0], 1)

    def test_two_brokers_disagree(self):
        self.assertEqual(self.go(date(2027, 3, 21), self.full('440.0'))[0], 1)
        self.assertTrue(any('어긋남' in x for x in self.log))

    def test_network_failure(self):
        self.assertEqual(self.go(date(2027, 3, 21), requests.ConnectionError('x'))[0], 1)

    def test_one_channel_silent_stops_asking(self):
        p = self.full()
        p.pop('hanwha_yujunghan')
        self.assertEqual(self.go(date(2027, 3, 21), p)[0], 0)
        self.assertGreater(self.go(date(2027, 3, 22), p)[1], 0)
        self.assertEqual(self.go(date(2027, 3, 28), p), (0, 0))

    def test_part_total_is_difference(self):
        conn = cp.connect(self.db)
        self.addCleanup(conn.close)
        cp.save(conn, {'kmj': [post(1, KMJ.format(d=10, u='1억 달러', g='+0.0')), post(2, KMJ.format(d=20, u='4억 달러', g='+100.0'))]})
        self.assertEqual(cp.totals(conn)['2027-03', '11~20'], (300.0, 200.0))


class DailyTest(unittest.TestCase):
    def test_in_daily_run_and_not_published(self):
        import publish
        import run_daily
        step = next(s for s in run_daily.STEPS if s[1] == ['collect_prelim.py'])
        self.assertEqual(step[2], (0, 4))
        self.assertFalse([f for f in publish.FILES if 'prelim' in f])


if __name__ == '__main__':
    unittest.main()
