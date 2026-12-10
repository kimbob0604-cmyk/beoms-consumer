import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import collect_kosis_beauty as KB
import collect_trade as T
import kosis


class Resp:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def json(self):
        return self.data


class KosisBeautyTest(unittest.TestCase):
    def test_series_names(self):
        self.assertEqual(KB.s_online({'C1': '010', 'C2_NM': '모바일쇼핑'}), 'online:모바일쇼핑')
        self.assertEqual(KB.s_online({'C1': '000', 'C2_NM': '계'}), 'online_all:계')
        self.assertIsNone(KB.s_online({'C1': '005', 'C2_NM': '계'}))                 # 의복은 안 받는다
        self.assertEqual(KB.s_xborder({'C1_NM': '중국', 'C2': 'B09', 'C3_NM': '면세점'}), 'xborder:중국:면세점')
        self.assertEqual(KB.s_retail({'C1': 'A3G33', 'ITM_ID': 'T2'}), 'retail:면세점:불변')
        self.assertIsNone(KB.s_retail({'C1': 'A3G22', 'ITM_ID': 'T1'}))              # 화장품 아님
        self.assertIsNone(KB.s_retail({'C1': 'A4G33', 'ITM_ID': 'T1'}))              # 업태 목록 밖

    def test_periods_and_labels(self):
        self.assertEqual(KB.periods('Q', '202503', date(2026, 2, 1)), ['202503', '202504', '202601'])
        self.assertEqual(KB.periods('M', '202511', date(2026, 1, 5)), ['202511', '202512', '202601'])
        self.assertEqual(KB.periods('Y', '2024', date(2026, 1, 5)), ['2024', '2025', '2026'])
        self.assertEqual(KB.prd_label('Q', '202603'), '2026-Q3')
        self.assertEqual(KB.prd_label('M', '202610'), '2026-10')

    def test_parse_skips_secret_and_blank(self):
        rows = [{'C1': '010', 'C2_NM': '계', 'PRD_DE': '202610', 'DT': '1241897', 'UNIT_NM': '백만원'},
                {'C1': '010', 'C2_NM': '모바일쇼핑', 'PRD_DE': '202610', 'DT': 'x'}]
        self.assertEqual(KB.parse(rows, KB.s_online, 'M'), [('2026-10', 'online:계', 1241897.0, '백만원')])

    def test_collect_keeps_other_tables_when_one_fails(self):
        conn = T.connect(Path(':memory:'))
        ok = [{'C1': '010', 'C2_NM': '계', 'PRD_DE': '202610', 'DT': '1', 'UNIT_NM': '백만원'}]

        def fake_fetch(s, k, org, tbl, se, a, b, objs, itm='ALL'):
            if tbl == 'DT_1K41014':
                raise kosis.KosisError('21 잘못된 요청 변수')
            return ok if tbl == 'DT_1KE10071' else []
        with mock.patch.object(kosis, 'key', return_value='k'), mock.patch.object(kosis, 'fetch', fake_fetch), \
                mock.patch.object(KB.time, 'sleep'):
            rc = KB.collect(conn, today=date(2026, 12, 11), log=lambda *_: None)
        self.assertEqual(rc, 1)
        self.assertEqual(conn.execute('SELECT COUNT(*) FROM kosis_beauty').fetchone()[0], 1)
        self.assertIsNone(conn.execute("SELECT v FROM meta WHERE k = 'kosis_beauty_at'").fetchone())   # 실패한 날은 다시 시도

    def test_no_key_returns_4(self):
        with mock.patch.object(kosis, 'key', return_value=''):
            self.assertEqual(KB.collect(T.connect(Path(':memory:')), log=lambda *_: None), 4)

    def test_fetch_error_30_is_empty(self):
        s = mock.Mock()
        s.get.return_value = Resp({'err': '30', 'errMsg': '데이터가 존재하지 않습니다.'})
        self.assertEqual(kosis.fetch(s, 'k', '101', 't', 'M', '202611', '202611', {1: 'ALL'}), [])
        s.get.return_value = Resp({'err': '20', 'errMsg': '필수요청변수값이 누락되었습니다.'})
        with self.assertRaises(kosis.KosisError):
            kosis.fetch(s, 'k', '101', 't', 'M', '202611', '202611', {1: 'ALL'})


if __name__ == '__main__':
    unittest.main()


class ImportsQuotaTest(unittest.TestCase):
    def test_stops_all_reporters_on_quota(self):
        import collect_imports as CI
        import collect_us as CU
        calls = []

        def fake(s, ym, rep, partners):
            calls.append((rep, ym))
            raise CU.ComtradeError('HTTP 403: Out of call volume quota')
        conn = T.connect(Path(':memory:'))
        with mock.patch.object(CU, 'fetch', fake), mock.patch.object(CI.time, 'sleep'):
            rc = CI.collect(conn, today=date(2026, 12, 11), log=lambda *_: None, session=mock.Mock(headers={}))
        self.assertEqual(rc, 1)
        self.assertEqual(len(calls), 1)                       # 첫 403 에서 모든 나라를 멈춘다
