import json
import tempfile
import datetime as dt
import unittest
from pathlib import Path

import collect_medical as CM
import collect_us as CU
import medical as MD
import us_trade as UT
from unittest import mock
import collect_tourism as CT
import collect_trade as T
import collect_trends as GT
import tourism as TO

OK_XML = """<?xml version="1.0" encoding="UTF-8"?><response><header><resultCode>00</resultCode><resultMsg>NORMAL SERVICE.</resultMsg></header>
<body><items>
<item><ed>방한외래관광객</ed><edCd>E</edCd><natCd>112</natCd><natKorNm>중국</natKorNm><num>500000</num><rnum>1</rnum><ym>202609</ym></item>
<item><ed>방한외래관광객</ed><edCd>E</edCd><natCd>130</natCd><natKorNm>일본</natKorNm><num>300,000</num><rnum>2</rnum><ym>202609</ym></item>
</items><numOfRows>999</numOfRows><pageNo>1</pageNo><totalCount>2</totalCount></body></response>"""
BAD_KEY = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><response><header><resultCode>30</resultCode><resultMsg>SERVICE KEY IS NOT REGISTERED ERROR.</resultMsg></header></response>"""


class TourismTest(unittest.TestCase):
    def test_parse_rows_and_errors(self):
        rows = CT.parse(OK_XML)
        self.assertEqual(rows[1], {'ym': '2026-09', 'nat_cd': '130', 'nat': '일본', 'num': 300000.0})
        with self.assertRaises(CT.NotRegistered):
            CT.parse(BAD_KEY)

    def test_months(self):
        self.assertEqual(CT.months('2025-11', '2026-02'), ['2025-11', '2025-12', '2026-01', '2026-02'])

    def test_parse_kosis_keeps_countries_and_total_only(self):
        rows = [{'C1': '13102314422A.1', 'C1_NM': '총계', 'PRD_DE': '202610', 'DT': '2155791'},
                {'C1': '13102314422A.2', 'C1_NM': '아시아주', 'PRD_DE': '202610', 'DT': '1700000'},
                {'C1': '13102314422A.6', 'C1_NM': '아프리카', 'PRD_DE': '202610', 'DT': '5000'},
                {'C1': '13102314422A.2002', 'C1_NM': '중국', 'PRD_DE': '202610', 'DT': '592141'},
                {'C1': '13102314422A.2003', 'C1_NM': '일본', 'PRD_DE': '202610', 'DT': '-'}]
        got = CT.parse_kosis(rows)
        self.assertEqual(got, [{'ym': '2026-10', 'nat_cd': '1', 'nat': '총계', 'num': 2155791.0},
                               {'ym': '2026-10', 'nat_cd': '2002', 'nat': '중국', 'num': 592141.0}])
        t = TO.build(self.db([(r['ym'], r['nat_cd'], r['nat'], r['num']) for r in got]))
        self.assertEqual(t['total'][-1], 2155791)                 # 총계 줄을 쓴다
        self.assertEqual(t['total_src'], 'row')

    def test_aggregate_names(self):
        self.assertTrue(TO.is_aggregate('아시아주'))
        self.assertTrue(TO.is_aggregate('합계'))
        self.assertFalse(TO.is_aggregate('호주'))
        self.assertFalse(TO.is_aggregate('중국'))

    def db(self, rows):
        conn = T.connect(Path(':memory:'))
        conn.executescript(CT.SCHEMA)
        conn.executemany('INSERT INTO tour VALUES (?,?,?,?)', rows)
        return conn

    def test_build_sums_countries_without_total_row(self):
        conn = self.db([('2026-09', '112', '중국', 500.0), ('2026-09', '130', '일본', 300.0), ('2026-09', '100', '아시아주', 800.0),
                        ('2026-08', '112', '중국', 400.0)])
        t = TO.build(conn)
        self.assertEqual(t['last_ym'], '2026-09')
        self.assertEqual(t['total'][-1], 800)                     # 아시아주 소계는 두 번 세지 않는다
        self.assertEqual(t['total_src'], 'sum')
        self.assertEqual([x['n'] for x in t['nats']], ['중국', '일본'])
        self.assertEqual(t['nats'][1]['v'][-2], 0)                # 8월에 일본 줄이 없으면 0 (그 달 자료는 있다)
        self.assertIsNone(t['nats'][1]['v'][0])                   # 2019-01 은 자료 자체가 없다

    def test_build_prefers_total_row(self):
        t = TO.build(self.db([('2026-09', '000', '합계', 1000.0), ('2026-09', '112', '중국', 500.0)]))
        self.assertEqual(t['total'][-1], 1000)
        self.assertEqual(t['total_src'], 'row')
        self.assertIsNone(TO.build(self.db([])))


class TrendsTest(unittest.TestCase):
    def test_batches_carry_anchor(self):
        kws = ['A', 'b', 'c', 'd', 'e', 'f', 'g']
        self.assertEqual(GT.batches(kws[:5], 'A'), [kws[:5]])
        self.assertEqual(GT.batches(kws, 'A'), [['A', 'b', 'c', 'd', 'e'], ['A', 'f', 'g']])

    def test_stitch_scales_by_anchor(self):
        p1 = {'A': [100, 50], 'b': [10, 10]}
        p2 = {'A': [50, 25], 'f': [20, 40]}                       # 두 번째 묶음에서 A 가 절반 → f 를 두 배로
        out = GT.stitch([p1, p2], 'A')
        self.assertEqual(out['f'], [40.0, 80.0])
        self.assertEqual(out['A'], [100, 50])

    def test_blend_averages_geos(self):
        self.assertEqual(GT.blend([{'x': [10, 20]}, {'x': [30, 40]}]), {'x': [20.0, 30.0]})

    def test_json_prefix(self):
        self.assertEqual(GT._json(")]}',\n{\"a\": 1}"), {'a': 1})


class UsImportTest(unittest.TestCase):
    def test_parse_keeps_total_rows_only(self):
        base = {'flowCode': 'M', 'partner2Code': 0, 'motCode': 0, 'customsCode': 'C00', 'period': '202608'}
        d = {'data': [{**base, 'partnerCode': 410, 'cmdCode': '330499', 'primaryValue': 100.0, 'netWgt': 5.0},
                      {**base, 'partnerCode': 410, 'cmdCode': '330499', 'primaryValue': 7.0, 'netWgt': 1.0, 'motCode': 1000},
                      {**base, 'partnerCode': 999, 'cmdCode': '330499', 'primaryValue': 1.0, 'netWgt': 1.0}]}
        self.assertEqual(CU.parse(d), [('2026-08', 'KR', '330499', 100.0, 5.0)])
        with self.assertRaises(CU.ComtradeError):
            CU.parse({'error': 'Maximum number of periods for preview is 1'})

    def test_build_shape_matches_eu_card(self):
        conn = T.connect(Path(':memory:'))
        conn.executescript(CU.SCHEMA)
        rows = []
        for k in range(14):
            ym = CT.months('2025-07', '2026-08')[k]
            rows += [(ym, 'KR', '330499', 200.0, 10.0), (ym, 'WLD', '330499', 800.0, 80.0), (ym, 'KR', '300249', 9.0, 0.1),
                     (ym, 'JP', '330499', 50.0, 1.0)]
        conn.executemany('INSERT INTO us VALUES (?,?,?,?,?)', rows)
        u = UT.build(conn)
        self.assertEqual(u['last_ym'], '2026-08')
        self.assertEqual((u['kr'][-1], u['ext'][-1], u['tox']['kr'][-1]), (200, 800, 9))
        self.assertEqual(u['oth'][0][0], '일본산')
        self.assertEqual(u['oth'][0][1][-1], 50)
        self.assertEqual(u['rep'], [])
        self.assertIsNone(u['cn'][0])                            # 2022-09 등 자료 없는 달은 None


class MedicalTest(unittest.TestCase):
    def test_query_parses_amount_and_count(self):
        class R:
            status_code = 200
            def __init__(self, lst): self.lst = lst
            def json(self): return {'list': self.lst}
        s = mock.Mock()
        s.post.return_value = R([{'BASE_YM': '202609', 'KTO_CATE_SCLS_NM': '피부과', 'CARD_COMPT_AMT_SUM': 5e9},
                                 {'BASE_YM': '2026', 'KTO_CATE_SCLS_NM': '약국', 'CARD_COMPT_AMT_SUM': 1.0}])
        self.assertEqual(CM.query(s, 'AMT', '000', '2026-09', '2026-09'), [('2026-09', '피부과', 5e9)])
        self.assertEqual(s.post.call_args[1]['data']['qid'], 'BY_TH_MEDIC_003_001_AMT')
        s.post.return_value = R([{'BASE_YM': '202609', 'KTO_CATE_SCLS_NM': '약국', 'CARD_COMPT_CNT_SUM': 7.0}])
        self.assertEqual(CM.query(s, 'CNT', '392', '2026-09', '2026-09'), [('2026-09', '약국', 7.0)])

    def _db(self, refreshed=None):
        conn = T.connect(Path(':memory:'))
        conn.executescript(CM.SCHEMA)
        conn.execute("INSERT INTO med VALUES ('2026-10', '000', '글로벌', '피부과', 1e9, 1)")
        if refreshed:
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('med_refreshed_at', ?)", (refreshed,))
        return conn

    def test_collect_12_month_window(self):          # 13개월로 부르면 데이터랩이 끝 달을 뺀다 → 2025-12~2026-11
        conn = self._db()
        with mock.patch.object(CM, 'session'), mock.patch.object(CM, 'nations', return_value=[('000', '글로벌')]), \
                mock.patch.object(CM, 'query', return_value=[('2026-11', '피부과', 2e9)]) as q, mock.patch.object(CM.time, 'sleep'):
            self.assertEqual(CM.collect(conn, today=dt.date(2026, 12, 11), log=lambda *_: None), 0)
        self.assertEqual(q.call_args_list[0][0][3:], ('2025-12', '2026-11'))
        self.assertTrue(conn.execute("SELECT 1 FROM med WHERE ym = '2026-11'").fetchone())

    def test_collect_rechecks_missing_month_same_day(self):
        conn = self._db('2026-12-11T08:26:16')
        with mock.patch.object(CM, 'session'), mock.patch.object(CM, 'nations') as nats, \
                mock.patch.object(CM, 'query', return_value=[]) as q:
            self.assertEqual(CM.collect(conn, today=dt.date(2026, 12, 11), log=lambda *_: None), 0)
        self.assertEqual(q.call_args[0][1:], ('AMT', '000', '2026-11', '2026-11'))   # 글로벌만 한 번 물어봄
        nats.assert_not_called()                                                    # 아직 안 올라왔으면 끝
        conn.execute("INSERT INTO med VALUES ('2026-11', '000', '글로벌', '피부과', 1e9, 1)")
        with mock.patch.object(CM, 'session') as ses:
            self.assertEqual(CM.collect(conn, today=dt.date(2026, 12, 11), log=lambda *_: None), 0)
        ses.assert_not_called()                                                     # 지난달까지 있으면 오늘은 건너뜀

    def test_build_global_cats_and_nations(self):
        conn = T.connect(Path(':memory:'))
        conn.executescript(CM.SCHEMA)
        conn.executemany('INSERT INTO med VALUES (?,?,?,?,?,?)', [
            ('2026-09', '000', '글로벌', '피부과', 3e9, 100.0), ('2026-09', '000', '글로벌', '약국', 1e9, 50.0),
            ('2026-09', '392', '일본', '피부과', 2e9, 40.0), ('2026-09', '392', '일본', '치과', 1e9, 10.0),
            ('2026-09', '156', '중국', '약국', 5e8, 30.0)])
        m = MD.build(conn)
        self.assertEqual(m['last_ym'], '2026-09')
        self.assertEqual([c['cat'] for c in m['cats']], ['피부과', '약국'])
        self.assertEqual(m['cats'][0]['v'][-1], 3000)             # 백만원
        jp = m['nats'][0]
        self.assertEqual((jp['n'], jp['amt'][-1], jp['피부과'][-1], jp['cnt'][-1]), ('일본', 3000, 2000, 50))
        self.assertEqual(m['nats'][1]['피부과'][-1], 0)
        self.assertIsNone(MD.build(T.connect(Path(':memory:'))))


if __name__ == '__main__':
    unittest.main()


class AltdataArchiveTest(unittest.TestCase):
    def test_rows_and_archive_overwrite(self):
        import collect_altdata as CA
        d = {'fetched_at': '2026-12-11T00:00:00', 'companies': {'278470': {
            'amazon': {'labels': ['2026-12-01', '2026-12-02'], 'by_country': {'US': [11.0, None]}},
            'tiktok': {'labels': ['2026-12-01'], 'index': [100.0], 'base_from': '2026-09-10', 'base_to': '2026-09-16'},
            'reddit': {'labels': ['2026-12-01'], 'total': [3], 'stacks': [{'kr': '메디큐브', 'data': [3]}]}}}}
        rows = CA.rows_of(d)
        self.assertIn(('278470', 'amazon', 'US', '2026-12-01', '', 11.0), rows)
        self.assertEqual(len([r for r in rows if r[1] == 'amazon']), 1)          # None 은 뺀다
        self.assertIn(('278470', 'tiktok', 'index', '2026-12-01', '2026-09-10~2026-09-16', 100.0), rows)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'a.db'
            self.assertEqual(CA.archive(d, p), 4)
            d['companies']['278470']['amazon']['by_country']['US'][0] = 12.0
            CA.archive(d, p)
            import sqlite3
            v = sqlite3.connect(p).execute("SELECT v FROM series WHERE src='amazon'").fetchall()
            self.assertEqual(v, [(12.0,)])                                     # 같은 날은 나중 값으로
