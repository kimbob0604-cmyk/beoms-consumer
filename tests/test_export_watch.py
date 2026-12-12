import json
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import collect_eu as CE
import collect_trade as T
import eu_trade as EUT
import bot
import export_watch as W

ROOT = Path(__file__).resolve().parent.parent


def trade_db(rows):
    """rows: (ym, sido, sgg, hs6, usd)"""
    conn = T.connect(Path(':memory:'))
    conn.executemany('INSERT INTO sgg VALUES (?,?,?,?,?,0)', rows)
    return conn


CFG = {'link': 'https://example/consumer.html#watch', 'cats': [
    {'name': '톡신', 'hs6': ['300249'], 'items': [{'n': '휴젤', 'c': '145020', 'regions': ['51:춘천시'], 'label': '춘천시'}]},
    {'name': '화장품', 'hs6': ['330499'], 'items': [
        {'n': '실리콘투', 'c': '257720', 'regions': ['41:성남시', '28:중구'], 'label': '성남시+인천 중구'}]},
]}


class SeriesTest(unittest.TestCase):
    def test_ym_add(self):
        self.assertEqual(W.ym_add('2026-01', -1), '2025-12')
        self.assertEqual(W.ym_add('2026-10', 3), '2027-01')
        self.assertEqual(W.ym_add('2026-10', -12), '2025-10')

    def test_region_series_sums_regions_and_keeps_missing_months(self):
        conn = trade_db([
            ('2026-09', '41', '경기도 성남시', '330499', 10.0), ('2026-09', '28', '인천광역시 중구', '330499', 5.0),
            ('2026-09', '11', '서울특별시 중구', '330499', 99.0),            # 서울 중구는 다른 곳
            ('2026-10', '41', '경기도 성남시', '330499', 7.0),
        ])
        v = W.region_series(conn, ['330499'], ['41:성남시', '28:중구'], ['2026-08', '2026-09', '2026-10'])
        self.assertEqual(v, [None, 15.0, 7.0])                       # 8월은 통계가 없다(None), 0 과 다르다

    def test_quarters_qtd_compares_same_months(self):
        ms = [W.ym_add('2024-01', k) for k in range(34)]             # 2024-01 ~ 2026-10
        v = [100.0] * 21 + [200.0] * 12 + [300.0]                    # 2025-10 부터 200, 2026-10 은 300
        qs = W.quarters(ms, v)
        self.assertEqual(qs[0]['q'], '4Q26')
        self.assertTrue(qs[0]['qtd'])
        self.assertEqual(qs[0]['nm'], 1)
        self.assertAlmostEqual(qs[0]['yoy'], 300 / 200 - 1)          # 작년 10월 한 달과 비교
        self.assertIsNone(qs[0]['qoq'])                              # 진행 중인 분기는 전분기비를 내지 않는다
        self.assertEqual(qs[1]['q'], '3Q26')
        self.assertEqual(qs[1]['v'], 600)
        self.assertAlmostEqual(qs[1]['yoy'], 600 / 300 - 1)
        self.assertAlmostEqual(qs[1]['qoq'], 0.0)                    # 3Q26(600) vs 2Q26(600)
        self.assertEqual((qs[4]['q'], qs[4]['v'], qs[5]['v']), ('4Q25', 600, 300))
        self.assertAlmostEqual(qs[4]['qoq'], 600 / 300 - 1)          # 4Q25 vs 3Q25
        self.assertEqual(len(qs), W.N_QUARTERS + 1)

    def test_build_uses_complete_month_and_message(self):
        rows = []
        for k in range(26):
            ym = W.ym_add('2024-09', k)                              # 2024-09 ~ 2026-10
            rows.append((ym, '51', '강원특별자치도 춘천시', '300249', 1_000_000.0 * (2 if ym == '2026-10' else 1)))
            rows.append((ym, '41', '경기도 성남시', '330499', 3_000_000.0))
        rows.append(('2026-11', '51', '강원특별자치도 춘천시', '300249', 9e9))   # 반쪽 수집된 달
        conn = trade_db(rows)
        conn.execute("INSERT INTO meta VALUES ('complete_ym', '2026-10')")
        w = W.build(conn, CFG)
        self.assertEqual(w['last_ym'], '2026-10')
        it = w['cats'][0]['items'][0]
        self.assertEqual(it['usd'], 2_000_000.0)
        self.assertAlmostEqual(it['yoy'], 1.0)
        self.assertAlmostEqual(it['mom'], 1.0)
        self.assertEqual(len(it['m']), W.N_MONTHS)
        with mock.patch.object(W, 'nowcast_lines', return_value=[]):   # 실제 consumer.json 에 기대지 않게
            text = W.message(w)
        self.assertEqual(text, '<b>2026.10월 수출 확정치 현황</b> (관세청)\n\n'
                               '<b>[톡신]</b>\n휴젤 <b>2.0백만$</b>\n(YoY +100%, MoM +100%)\n\n'
                               '<b>[화장품]</b>\n실리콘투 <b>3.0백만$</b>\n(YoY 0%, MoM 0%)\n\n'
                               '※ 회사 공장·신고 지역 수출 기준')

    def test_block_drops_missing_comparison(self):
        it = {'n': 'A&B', 'usd': 1.25e6, 'yoy': None, 'mom': -0.035}
        self.assertEqual(W.block(it), 'A&amp;B <b>1.2백만$</b>\n(MoM -3.5%)')
        self.assertEqual(W.block({**it, 'usd': None, 'mom': None}), 'A&amp;B <b>–</b>')


class NotifyTest(unittest.TestCase):
    def setUp(self):
        rows = [(W.ym_add('2025-09', k), '51', '강원특별자치도 춘천시', '300249', 1e6) for k in range(14)]
        self.conn = trade_db(rows)
        self.conn.execute("INSERT INTO meta VALUES ('complete_ym', '2026-10')")
        p = mock.patch.object(W, 'load_cfg', return_value=CFG)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(bot, 'ENV', Path('/nonexistent/.env'))          # 이 컴퓨터의 실제 .env 를 읽지 않게
        q.start()
        self.addCleanup(q.stop)
        r = mock.patch.object(W, 'chart', return_value=Path('/tmp/x.png'))    # 그림은 ChartTest 에서 따로 본다
        r.start()
        self.addCleanup(r.stop)
        self.photo = mock.patch.object(W, 'send_photo').start()
        self.addCleanup(mock.patch.stopall)

    def env(self, **kw):
        base = {'CONSUMER_TG_TOKEN': 't', 'CONSUMER_TG_CHAT': 'c', 'CONSUMER_TG_ENABLED': '1'}
        return mock.patch.dict('os.environ', {**base, **kw}, clear=False)

    def test_sends_once_per_month(self):
        with self.env(), mock.patch.object(W, 'send') as send:
            self.assertEqual(W.notify(self.conn, log=lambda *_: None), 0)
            self.assertEqual(W.notify(self.conn, log=lambda *_: None), 0)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(W.get_meta(self.conn, 'watch_notified'), '2026-10')

    def test_chart_photo_then_table_text(self):
        order = []
        self.photo.side_effect = lambda *a: order.append('photo')
        with self.env(), mock.patch.object(W, 'send', side_effect=lambda *a: order.append('text')):
            self.assertEqual(W.notify(self.conn, log=lambda *_: None), 0)
        self.assertEqual(order, ['photo', 'text'])
        self.assertIn('2026.10월 수출 확정치', self.photo.call_args[0][1])

    def test_chart_failure_still_sends_text(self):
        with self.env(), mock.patch.object(W, 'chart', side_effect=ValueError('no font')), \
                mock.patch.object(W, 'send') as send:
            self.assertEqual(W.notify(self.conn, log=lambda *_: None), 0)
        self.photo.assert_not_called()
        send.assert_called_once()

    def test_photo_failure_keeps_month_unsent(self):
        self.photo.side_effect = RuntimeError('x')
        with self.env(), mock.patch.object(W, 'send'):
            self.assertEqual(W.notify(self.conn, log=lambda *_: None), 1)
        self.assertIsNone(W.get_meta(self.conn, 'watch_notified'))

    def test_disabled_does_not_send_or_mark(self):
        with self.env(CONSUMER_TG_ENABLED='0'), mock.patch.object(W, 'send') as send:
            self.assertEqual(W.notify(self.conn, log=lambda *_: None), 4)
        send.assert_not_called()
        self.assertIsNone(W.get_meta(self.conn, 'watch_notified'))

    def test_failure_keeps_month_unsent(self):
        with self.env(), mock.patch.object(W, 'send', side_effect=RuntimeError('x')):
            self.assertEqual(W.notify(self.conn, log=lambda *_: None), 1)
        self.assertIsNone(W.get_meta(self.conn, 'watch_notified'))

    def test_own_chat_overrides(self):
        with self.env(CONSUMER_TG_CHAT='mine'), mock.patch.object(W, 'send') as send:
            W.notify(self.conn, log=lambda *_: None)
        self.assertEqual(send.call_args[0][2], 'mine')

    def test_old_shared_bot_is_never_used(self):
        # 2026-11-26: 옛 공용 봇 변수만 있으면 보내지 않는다 (전용 봇 @beomjun_consumer_bot 로만)
        old = {'TELEGRAM_BOT_TOKEN': 't', 'TELEGRAM_CHAT_ID': 'c', 'EXPORT_TG_ENABLED': '1',
               'CONSUMER_TG_TOKEN': '', 'CONSUMER_TG_CHAT': '', 'CONSUMER_TG_ENABLED': ''}
        with mock.patch.dict('os.environ', old), mock.patch.object(W, 'send') as send:
            self.assertEqual(W.notify(self.conn, log=lambda *_: None), 4)
        send.assert_not_called()


class ChartTest(unittest.TestCase):
    def test_png_per_company_without_library_trace(self):
        import tempfile
        rows = [(W.ym_add('2025-09', k), '51', '강원특별자치도 춘천시', '300249', 1e6 * (k + 1)) for k in range(14)]
        conn = trade_db(rows)
        conn.execute("INSERT INTO meta VALUES ('complete_ym', '2026-10')")
        with mock.patch.object(W, 'load_cfg', return_value=CFG), tempfile.TemporaryDirectory() as d:
            out = W.chart(W.build(conn), Path(d) / 'w.png')
            b = out.read_bytes()
        self.assertTrue(b.startswith(b'\x89PNG'))
        self.assertNotIn(b'matplotlib', b.lower())                      # 그림 파일에 라이브러리 흔적을 남기지 않는다


class DueTest(unittest.TestCase):
    def test_probe_only_in_release_week_until_month_arrives(self):
        conn = T.connect(Path(':memory:'))
        conn.execute("INSERT INTO meta VALUES ('refreshed_at', '2026-11-16T07:10:00')")
        yes, no = (lambda ym: True), (lambda ym: False)
        self.assertFalse(T.due(conn, date(2026, 11, 16), probe=no))     # 오늘 받았고 아직 안 올라옴
        self.assertTrue(T.due(conn, date(2026, 11, 16), probe=yes))     # 오늘 받았지만 그 뒤에 올라옴
        conn.execute("INSERT INTO sgg VALUES ('2026-10', '11', '서울특별시 강남구', '330499', 1, 1)")
        self.assertFalse(T.due(conn, date(2026, 11, 16), probe=yes))    # 이미 들어왔다
        conn.execute("UPDATE meta SET v = '2026-11-12T07:10:00' WHERE k = 'refreshed_at'")
        self.assertFalse(T.due(conn, date(2026, 11, 12), probe=yes))    # 발표 주간이 아니면 찔러 보지 않는다

    def test_prev_ym(self):
        self.assertEqual(T.prev_ym(date(2026, 1, 15)), '2025-12')
        self.assertEqual(T.prev_ym(date(2026, 11, 15)), '2026-10')


class YearEndTest(unittest.TestCase):
    """2026-11-30 점검: 지난해 창은 12월에 이미 받아 done 이라, 1월 중순에 올라오는 12월 확정치를 영영 못 받던 문제"""
    HS = {'start_year': 2026, 'countries': [], 'groups': [{'hs6': ['330499'], 'sgg_only': True}]}

    def run_on(self, conn, today, **patches):
        got = []
        with mock.patch.object(T, 'load_hs', return_value=self.HS), mock.patch.object(T.config, 'DATAGO_KEY', 'k'), \
                mock.patch.object(T, 'fetch_job', side_effect=lambda kind, args: got.append(args) or []), \
                mock.patch.multiple(T, **patches) if patches else mock.patch.object(T, 'PAUSE', 0):
            code = T.collect(conn, today=today, log=lambda *_: None)
        return code, {a[0][:4] for a in got}

    def setUp(self):
        self.conn = T.connect(Path(':memory:'))
        for key, y, kind, args in T.jobs(T.plan(self.HS), [], 2026, date(2026, 12, 20)):
            self.conn.execute('INSERT INTO done VALUES (?,?,?)', (key, '2026-12-20', 1))
        self.conn.execute("INSERT INTO meta VALUES ('refreshed_at', '2026-12-20T07:10:00')")

    def test_last_year_is_refetched_in_january_only(self):
        code, years = self.run_on(self.conn, date(2027, 1, 16))
        self.assertEqual(code, 0)
        self.assertEqual(years, {'2026', '2027'})                       # 12월 치가 든 2026 창을 다시 받는다
        code, years = self.run_on(self.conn, date(2027, 3, 16))
        self.assertEqual(years, {'2027'})                               # 3월부터는 올해 창만

    def test_time_cap_stops_without_marking_complete(self):
        code, _ = self.run_on(self.conn, date(2027, 1, 16), MAX_SECONDS=-1)
        self.assertEqual(code, 1)
        self.assertIsNone(self.conn.execute("SELECT v FROM meta WHERE k = 'complete_ym'").fetchone())


class ConfigTest(unittest.TestCase):
    def test_watch_config_uses_collected_hs_and_valid_regions(self):
        cfg = json.loads((ROOT / 'export_watch.json').read_text(encoding='utf-8'))
        hs = json.loads((ROOT / 'consumer_hs.json').read_text(encoding='utf-8'))
        collected = {h for g in hs['groups'] for h in g['hs6']}
        for c in cfg['cats']:
            for h in c['hs6']:
                self.assertIn(h, collected, f'{c["name"]} 의 HS {h} 를 collect_trade 가 받지 않는다')
            for it in c['items']:
                self.assertTrue(it['regions'])
                for r in it['regions']:
                    code, _, name = r.partition(':')
                    self.assertTrue(code.isdigit() and len(code) == 2 and name, r)
                self.assertTrue(it['c'] is None or (len(it['c']) == 6 and it['c'].isdigit()), it)


class EUTest(unittest.TestCase):
    CSV = """DATAFLOW,LAST UPDATE,freq,reporter,partner,product,flow,indicators,TIME_PERIOD,OBS_VALUE
ESTAT:DS-045409(1.0),x,M,EU27_2020,KR,330499,1,VALUE_IN_EUROS,2026-09,1000
ESTAT:DS-045409(1.0),x,M,EU27_2020,KR,330499,1,QUANTITY_IN_100KG,2026-09,2.5
ESTAT:DS-045409(1.0),x,M,EU27_2020,CN,330499,1,VALUE_IN_EUROS,2026-09,
"""

    def test_parse_values_and_kg(self):
        out = CE.parse(self.CSV)
        self.assertEqual(out[('2026-09', 'EU27_2020', 'KR', '330499')], [1000.0, 250.0])
        self.assertNotIn(('2026-09', 'EU27_2020', 'CN', '330499'), out)   # 빈 값(비밀 보호)은 뺀다

    def test_build_sums_basket_and_shares(self):
        conn = T.connect(Path(':memory:'))
        conn.executescript(CE.SCHEMA)
        rows = []
        for k in range(15):
            ym = W.ym_add('2025-07', k)                                     # 2025-07 ~ 2026-09
            f = 2 if ym >= '2026-07' else 1
            rows += [(ym, 'EU27_2020', 'KR', '330499', 100.0 * f, 10.0), (ym, 'EU27_2020', 'KR', '340130', 50.0 * f, 5.0),
                     (ym, 'EU27_2020', 'CN', '330499', 80.0, 40.0), (ym, 'EU27_2020', 'EXT_EU27_2020', '330499', 600.0, 1.0),
                     (ym, 'EU27_2020', 'KR', '300249', 7.0, None)]
        conn.executemany('INSERT INTO eu VALUES (?,?,?,?,?,?)', rows)
        e = EUT.build(conn)
        self.assertEqual(e['last_ym'], '2026-09')
        self.assertEqual(e['kr'][-1], 300)                                  # 바스켓 = 330499 + 340130, 톡신은 빠진다
        self.assertEqual(e['tox']['kr'][-1], 7)
        eu27 = e['rep'][0]
        self.assertEqual(eu27['r'], 'EU27_2020')
        self.assertAlmostEqual(eu27['kr_yoy3'], 1.0)
        self.assertAlmostEqual(eu27['kr_sh3'], 900 / 1800)
        self.assertIsNone(e['rep'][1]['kr3'])                               # 독일 자료가 없다 → 0 합 아님
        self.assertIsNone(EUT.build(T.connect(Path(':memory:'))))


class NowcastLinesTest(unittest.TestCase):
    """월간 확정치 글 끝의 추정판 요약 (2026-12-07)"""
    def write(self, last_ym, revs):
        import json, tempfile, os
        st = []
        for i, (n, chg) in enumerate(revs):
            nc = {'q': '2026Q4', 'base': 100.0, 'est': 110.0 if i % 2 == 0 else 95.0, 'yoy': 0.1 if i % 2 == 0 else -0.05}
            if chg is not None:
                nc['rev'] = {'asof': '2026-10', 'prev': 100.0, 'chg': chg}
            st.append({'n': n, 'nc': nc})
        f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump({'nowcast': {'q': '2026Q4', 'last_ym': last_ym, 'rev_min': 0.02,
                               'progress': [{'done': True}, {'done': True}, {'done': False}]}, 'stocks': st}, f, ensure_ascii=False)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return Path(f.name)

    def test_revisions(self):
        p = self.write('2026-11', [('A', 0.05), ('B', -0.03), ('C', 0.01), ('D', None)])
        out = W.nowcast_lines('2026-11', p)
        self.assertEqual(out, ['<b>[수출로 본 26년 4분기 매출]</b>', '4곳 중 <b>2곳 증가</b>', '(합계 YoY +2.5%, 11월까지 2/3개월)',
                               '상향 A +5%', '하향 B -3%'])                # C(+1%)는 2% 문턱 아래

    def test_first_month_and_stale(self):
        p = self.write('2026-10', [('A', None)])
        self.assertEqual(len(W.nowcast_lines('2026-10', p)), 3)         # 지난 기록이 없으면 상향·하향 줄을 뺀다
        self.assertEqual(W.nowcast_lines('2026-11', p), [])             # 지난달 빌드면 붙이지 않는다
        self.assertEqual(W.nowcast_lines('2026-11', Path('/nonexistent.json')), [])


if __name__ == '__main__':
    unittest.main()
