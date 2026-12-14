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
import tg_chart as TC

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

HS = {'groups': [
    {'id': 'skin', 'hs6': ['330499']}, {'id': 'color', 'hs6': ['330410', '330420']}, {'id': 'ramen', 'hs6': ['190230']}]}
ALERT = {'cats': CFG['cats'], 'alert': [
    {'name': '화장품', 'sector': '화장품', 'total': ['skin', 'color'],
     'items': [{'n': '색조', 'g': 'color'}, {'n': '기초화장품', 'g': 'skin'}],
     'country': {'name': '국가별', 'chart': '화장품', 'g': ['skin', 'color'], 'top': 2},
     'companies': [{'n': '실리콘투', 'g': ['skin'], 'regions': ['41:성남시']}]},
    {'name': '식품', 'sector': '식음료', 'items': [{'n': '라면', 'g': 'ramen'}],
     'companies': [{'n': 'A&B', 'g': ['ramen'], 'regions': ['12:북구'], 'was': ['29:북구']}]}]}


def alert_db(tmp):
    """2025-09 ~ 2026-10. 기초 3 → 10월 6, 색조 1(330420 절반), 라면 2. 광주 북구는 2026-07 부터 새 시도 이름"""
    conn = trade_db([])
    for k in range(14):
        ym = W.ym_add('2025-09', k)
        last = ym == '2026-10'
        conn.executemany('INSERT INTO item VALUES (?,?,?,?,0)', [
            (ym, '3304991000', '기초', 6e6 if last else 3e6), (ym, '3304101000', '립', 5e5), (ym, '3304201000', '아이', 5e5),
            (ym, '1902301010', '라면', 2e6)])
        conn.executemany('INSERT INTO item_country VALUES (?,?,?,?,0)', [
            (ym, '330499', 'US', 2e6 if last else 1e6), (ym, '330499', 'CN', 5e5), (ym, '330410', 'DE', 4e5), (ym, '330410', 'GB', 4e5)])
        sido = ('12', '전남광주통합특별시 북구') if ym >= '2026-07' else ('29', '광주광역시 북구')
        conn.executemany('INSERT INTO sgg VALUES (?,?,?,?,?,0)', [
            (ym, '41', '경기도 성남시', '330499', 1e6), (ym, *sido, '190230', 1e6)])
    conn.execute("INSERT INTO meta VALUES ('complete_ym', '2026-10')")
    conn.execute('CREATE TABLE fx (ym TEXT PRIMARY KEY, krw REAL)')                  # build_consumer.fx_rates 가 만드는 표
    conn.executemany('INSERT INTO fx VALUES (?, 1400)', [(W.ym_add('2025-09', k),) for k in range(13)])       # 10월 환율은 아직
    p = tmp / 'hs.json'
    p.write_text(json.dumps(HS), encoding='utf-8')
    return conn, p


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

    def test_build_uses_complete_month(self):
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

    def test_block_drops_missing_comparison(self):
        it = {'n': 'A&B', 'usd': 1.25e6, 'yoy': None, 'mom': -0.035}
        self.assertEqual(W.block(it), 'A&amp;B <b>1.2백만$</b>\n(MoM -3.5%)')
        self.assertEqual(W.block({**it, 'usd': None, 'mom': None}), 'A&amp;B <b>–</b>')


class AlertTest(unittest.TestCase):
    """텔레그램으로 보내는 화장품과 식품 (2026-12-13)"""
    def setUp(self):
        import tempfile
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name)
        self.conn, hs = alert_db(self.tmp)
        p = mock.patch.object(W.D, 'HS_FILE', hs)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(W, 'nowcast_lines', return_value=[])            # 실제 consumer.json 에 기대지 않게
        q.start()
        self.addCleanup(q.stop)

    def test_cosmetics_message(self):
        a = W.alerts(self.conn, ALERT)[0]
        self.assertEqual(W.message(a), '<b>2026.10월 화장품 수출 확정치 현황</b> (관세청)\n\n'
                         '전체 <b>7.0백만$</b>\n(YoY +75%, MoM +75%)\n\n'
                         '<b>[품목별]</b>\n기초화장품 <b>6.0백만$</b>\n(YoY +100%, MoM +100%)\n\n'      # 금액 큰 순
                         '색조 <b>1.0백만$</b>\n(YoY 0%, MoM 0%)\n\n'
                         '<b>[국가별]</b>\n미국향 <b>2.0백만$</b>\n(YoY +100%, MoM +100%)\n\n'
                         '유럽향 <b>0.8백만$</b>\n(YoY 0%, MoM 0%)\n\n'                                  # 독일 + 영국, 위 2개까지
                         '<b>[회사별]</b>\n실리콘투 <b>1.0백만$</b>\n(YoY 0%, MoM 0%)\n\n'
                         '※ 회사별은 본사, 공장 지역 수출 기준')

    def test_renamed_region_joins_old_name(self):
        corp = W.alerts(self.conn, ALERT)[1]['cats'][-1]['items'][0]
        self.assertEqual((corp['usd'], corp['yoy'], corp['mom']), (1e6, 0.0, 0.0))       # 작년 10월은 옛 이름(29:북구)

    def test_nation_company_with_estimate(self):
        cfg = json.loads(json.dumps(ALERT))
        cfg['alert'][0]['companies'].append({'n': '만드는곳', 'g': ['skin'], 'nation': True,
                                             'fit': {'k': '매출', 'a': 0, 'b': 1, 'q': 1, 'err': [0.07, 0.05, 0.04], 'base': 0.08}})
        a = W.alerts(self.conn, cfg)[0]
        text = W.message(a)
        self.assertIn('<b>[회사별]</b>\n만드는곳(전국 기초화장품) <b>6.0백만$</b>\n(YoY +100%, MoM +100%)\n→ 4분기 매출 <b>+100%</b> 추정 (오차 7%)\n\n실리콘투', text)
        self.assertTrue(text.endswith('※ 회사별은 본사, 공장 지역 수출 기준\n※ 추정은 YoY, 10월까지 수출만 반영'))

    def test_vanished_region_is_dropped_and_told(self):
        cfg = json.loads(json.dumps(ALERT))
        cfg['alert'][1]['companies'].append({'n': '옛동네', 'g': ['ramen'], 'regions': ['29:북구']})
        a = W.alerts(self.conn, cfg)[1]
        self.assertEqual([it['n'] for it in a['cats'][-1]['items']], ['A&B'])
        self.assertIn('※ 지역 이름이 바뀌어 뺀 회사: 옛동네', W.message(a))

    def test_missing_group_month_is_not_half_sum(self):
        self.conn.execute("DELETE FROM item WHERE ym = '2026-10' AND hs LIKE '330499%'")
        goods = W.alerts(self.conn, ALERT)[0]['cats'][0]['items']
        self.assertIsNone(goods[0]['usd'])                                                # 전체 = 기초가 빠져 값 없음

    def test_png_without_library_trace(self):
        pngs = W.charts(W.alerts(self.conn, ALERT)[0], self.tmp / 'w.png')
        self.assertEqual([p.name for p in pngs], ['w.png', 'w_회사.png'])
        for b in (p.read_bytes() for p in pngs):
            self.assertTrue(b.startswith(b'\x89PNG'))
            self.assertNotIn(b'matplotlib', b.lower())                  # 그림 파일에 라이브러리 흔적을 남기지 않는다

    def test_stacked_panels_keep_fixed_order_and_colors(self):
        a = W.alerts(self.conn, ALERT)[0]
        self.assertEqual([p['name'] for p in a['charts']], ['화장품 품목별 수출', '화장품 국가별 수출'])
        goods, nations = (p['series'] for p in a['charts'])
        self.assertEqual([(n, c) for n, c, _ in goods], [('기초화장품', TC.GRAY), ('색조', TC.BROWN)])       # 설정의 첫 품목(여기서는 색조)이 갈색으로 맨 위
        self.assertEqual([n for n, _, _ in nations], [*W.CHART_NATIONS, '기타'])                         # 순위가 바뀌어도 순서와 색은 그대로
        self.assertEqual(sum(v[-1] for _, _, v in nations), sum(v[-1] for _, _, v in goods))            # 나라 합 = 품목 합
        for p in a['charts'] + a['corp']:
            self.assertEqual(p['months'][-1], '2026-10')
            self.assertTrue(all(len(v) == len(p['months']) for v in [p['line'], *(v for _, _, v in p['series'])]))

    def test_line_is_yoy_of_total_and_matches_text(self):
        a = W.alerts(self.conn, ALERT)[0]
        total = a['cats'][0]['items'][0]
        self.assertEqual((total['n'], a['charts'][0]['line'][-1]), ('전체', total['yoy']))                 # 글의 전체 YoY 와 같은 값
        self.assertEqual(a['charts'][0]['line'][:12], [None] * 12)                                       # 전년이 없는 첫 열두 달은 비운다

    def test_each_company_has_its_own_panel(self):
        for a in W.alerts(self.conn, ALERT):
            text = {it['n']: it for it in a['cats'][-1]['items']}
            self.assertEqual([p['name'] for p in a['corp']], list(text))
            for p in a['corp']:
                self.assertEqual((len(p['series']), p['series'][0][2][-1], p['line'][-1]), (1, text[p['name']]['usd'], text[p['name']]['yoy']))

    def test_chart_starts_where_data_starts(self):
        p = W._panel('x', ['2025-01', '2025-02', '2025-03'], [('a', 'x', [None, 1, 2]), ('b', 'y', [None, None, 3])], '2024-01')
        self.assertEqual((p['months'], p['series'][1][2], p['line']), (['2025-02', '2025-03'], [None, 3], [None, None]))


class EstimateTest(unittest.TestCase):
    """수출로 본 이번 분기 실적 (2026-12-14)"""
    MS = [W.ym_add('2025-01', k) for k in range(24)]
    FIT = {'k': '매출', 'a': 0.0, 'b': 1.0, 'q': 1, 'err': [0.09, 0.05, 0.04], 'base': 0.08}

    def est(self, v, last='2026-11', **kw):
        n = self.MS.index(last) + 1
        return W.estimate({**self.FIT, **kw}, self.MS[:n], v[:n], {m: 1400.0 if m < '2026' else 1300.0 for m in self.MS})

    def test_compares_same_months_in_won(self):
        v = [1e6] * 12 + [9e6] * 9 + [2e6, 3e6, None]                                     # 10월 2배, 11월 3배, 12월은 아직
        e = self.est(v)
        self.assertEqual((e['k'], e['err']), ('매출', 0.05))
        self.assertAlmostEqual(e['yoy'], 5 / 2 * 1300 / 1400 - 1)                         # 10, 11월만, 원화로

    def test_two_quarters_join(self):
        v = [1e6] * 18 + [2e6] * 3 + [4e6] * 3
        self.assertAlmostEqual(self.est(v, q=2)['yoy'], (3 * 2 + 2 * 4) / 5 * 1300 / 1400 - 1)        # 3분기 석 달 + 10, 11월

    def test_hidden_when_not_better_than_last_quarter(self):
        v = [1e6] * 24
        self.assertIsNone(self.est(v, '2026-10'))                                         # 한 달치 오차 9% ≥ 기준 8%
        self.assertIsNotNone(self.est(v, '2026-12'))
        self.assertIsNone(self.est([None] + v[1:21] + [None] * 3))                        # 자료가 빈 달

    def test_line(self):
        self.assertEqual(W.est_line({'est': {'k': '해외매출', 'yoy': -0.021, 'err': 0.108}}, '2026-11'), '\n→ 4분기 해외매출 <b>-2%</b> 추정 (오차 11%)')
        self.assertEqual(W.est_line({'est': None}, '2026-11'), '')

    def test_real_fits(self):
        for a in W.load_cfg()['alert']:
            for x in a['companies']:
                f = x['fit']
                self.assertEqual((set(f), len(f['err'])), ({'k', 'a', 'b', 'err', 'base', 'q'}, 3), x['n'])
                self.assertLess(f['err'][2], f['base'], x['n'])                           # 분기 전체로도 기준을 못 이기면 넣지 않는다


class SellTest(unittest.TestCase):
    """다올 채널 주간 글 → 틱톡샵 판매액 (2026-12-14). 글 모양만 흉내 낸 가짜 숫자"""
    def post(self, i, title, body, dt='2026-11-16T22:48:00+00:00'):
        return {'id': i, 'dt': dt, 'text': f'[다올 화장품 박종현] - K-뷰티 Sell-Through weekly{title}\n\n▶ Implication\n\n{body}'}

    def read(self, body, title='(~11/16)', **kw):
        import collect_sellthrough as CS
        p = self.post(1, title, body, **kw)
        return CS.parse(p['text'], p['dt'])

    def test_wordings_seen_since_august(self):
        both = lambda a, d: {'278470': a, '483650': d}
        self.assertEqual(self.read('합계 $99.0M, 메디큐브($9.9M)\n\n에이피알(BUY, TP 1만원)은 메디큐브 TikTok $1.50M(직전 4주 평균 대비 +1%), 아마존 US 4.0%\n\n'
                                   '달바글로벌(BUY, TP 1만원)은 TikTok $34K(+1%)', ' (~11/16)'), ('2026-11-16', both(1.5e6, 34e3)))
        self.assertEqual(self.read('에이피알은 메디큐브 TikTok 추정 GMV $2.45M(WoW +1%)\n달바글로벌은 달바 Amazon 스페인 20.5%. 반면 TikTok 추정 GMV $93K(WoW)')[1], both(2.45e6, 93e3))
        self.assertEqual(self.read('에이피알(BUY)은 TikTok 7일 추정 GMV $3.8M(-1%)\n달바글로벌(BUY)은 Amazon 스페인 17.5%')[1], {'278470': 3.8e6})
        self.assertEqual(self.read('합계 $1.0M · 메디큐브 $4.6M(4주 평균)\n12주로 넓히면 달바 $45K→$119K · 다른곳 $46K→$108K')[1], both(4.6e6, 119e3))
        self.assertEqual(self.read('에이피알은 틱톡 -24.3%, 채널 GMV $581K')[1], {})       # 누구 것인지 모르는 숫자는 넣지 않는다

    def test_year_and_other_posts(self):
        import collect_sellthrough as CS
        self.assertEqual(self.read('', '(~12/28)', dt='2027-01-04T22:00:00+00:00')[0], '2026-12-28')
        self.assertIsNone(CS.parse('12/11 화장품 뉴스 메디큐브 $1.0M', '2026-12-11T00:00:00+00:00'))

    def test_save_skips_wild_value(self):
        import collect_sellthrough as CS
        conn = CS.connect(':memory:')
        body = lambda v: f'에이피알은 메디큐브 TikTok ${v}(+1%)'
        posts = [self.post(i, f'(~11/{i})', body(v)) for i, v in ((1, '5.0M'), (8, '6.0M'), (15, '7.0M'), (16, '6.0K'))]
        self.assertEqual(CS.save(conn, posts, log=lambda *_: None), 3)
        self.assertEqual(conn.execute('SELECT end, usd, post FROM sell ORDER BY end').fetchall()[-1], ('2026-11-15', 7e6, 15))


class OnlineTest(unittest.TestCase):
    """수출 대신 아마존 점유율과 틱톡 판매 지수로 보는 회사 (2026-12-14)"""
    ROWS = [{'n': '가나', 'c': '000001', 'amazon': ['US', 'UK']}]

    def setUp(self):
        import tempfile
        import collect_altdata as CA
        from datetime import timedelta
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.db = Path(d.name) / 'alt.db'
        days = [(date(2026, 9, 20) + timedelta(i)).isoformat() for i in range(75)]            # 9월은 11일뿐, 12월은 3일뿐
        step = lambda a, b: [a if x < '2026-11' else b for x in days]
        CA.archive({'companies': {'000001': {
            'amazon': {'labels': days, 'by_country': {'US': step(20.0, 15.0), 'UK': [None] * 60 + [9.0] * 15}},
            'tiktok': {'labels': days, 'index': step(50.0, 125.0), 'base_from': 'a', 'base_to': 'b'}}}}, self.db)

    def test_month_average_with_mom_in_points_for_share(self):
        o = W.online(self.ROWS, '2026-11', self.db)
        self.assertEqual(o['items'], [{'n': '가나 틱톡 지수', 'v': '250', 'mom': '+150%'},            # 10월 = 100
                                      {'n': '가나 아마존 미국', 'v': '15.0%', 'mom': '-5.0%p'}])      # 영국은 11월이 반쪽이라 뺀다
        self.assertEqual(o['base'], '2026-10')

    def test_weekly_dollars_come_first(self):
        import collect_sellthrough as CS
        conn = CS.connect(self.db)
        conn.executemany('INSERT INTO sell VALUES (?,?,?,1,?)', [('000001', e, u * 1e6, '') for e, u in (
            ('2026-10-12', 2), ('2026-10-19', 3), ('2026-11-02', 4),                                  # 11-02 까지 7일은 가운데 날이 10월
            ('2026-11-09', 6), ('2026-11-16', 6), ('2026-11-30', 9), ('2026-12-07', 99))])
        conn.commit()
        conn.close()
        o = W.online(self.ROWS, '2026-11', self.db)
        self.assertEqual(o['items'][0], {'n': '가나 틱톡샵', 'v': '주 7.0백만$', 'mom': '+133%'})
        self.assertIsNone(o['base'])
        p = o['panels'][0]
        self.assertEqual([v for w, v in zip(p['weeks'], p['series'][0][2]) if str(w) >= '2026-10-26'], [4, 6, 6, None, 9])       # 글이 없는 주는 빈칸
        self.assertEqual(W.online(self.ROWS, '2026-12', self.db)['items'], [])                         # 12월은 한 주뿐

    def test_half_month_gives_nothing(self):
        for ym in ('2026-09', '2026-12'):
            self.assertEqual(W.online(self.ROWS, ym, self.db)['items'], [])
        self.assertIsNone(W.online(self.ROWS, '2026-10', self.db)['items'][0]['mom'])                 # 9월이 반쪽이라 전월비가 없다
        self.assertEqual(W.online(self.ROWS, '2026-11', self.db.with_name('none.db')), {'items': [], 'panels': [], 'base': None})

    def test_weekly_panel_stops_at_last_month(self):
        p = W.online(self.ROWS, '2026-11', self.db)['panels'][0]
        self.assertEqual((str(p['weeks'][0]), str(p['weeks'][-1])), ('2026-09-14', '2026-11-23'))    # 11-30 은 하루뿐이라 뺀다
        self.assertEqual((p['series'][0][2][0], p['series'][0][2][-1], p['line'][-1]), (None, 250.0, 0.15))
        self.assertEqual(W.week_ticks(p['weeks'])[1], ['26.09', '26.10', '26.11'])

    def test_chained_index_scales_old_base_and_stops_without_overlap(self):
        rows = [('2026-09-01~07', 'd1', 10.0), ('2026-09-01~07', 'd2', 20.0), ('2026-09-02~08', 'd2', 40.0), ('2026-09-02~08', 'd3', 60.0)]
        self.assertEqual(W.chained(rows), {'d1': 20.0, 'd2': 40.0, 'd3': 60.0})
        self.assertEqual(W.chained([('2026-08', 'd0', 5.0)] + rows), {'d1': 20.0, 'd2': 40.0, 'd3': 60.0})

    def test_message_and_chart(self):
        a = {'name': '화장품', 'sector': '화장품', 'last_ym': '2026-11', 'cats': [], 'charts': [], 'gone': [], 'online': W.online(self.ROWS, '2026-11', self.db)}
        with mock.patch.object(W, 'nowcast_lines', return_value=[]):
            self.assertEqual(W.message(a).split('\n\n', 1)[1], '<b>[온라인 판매]</b>\n가나 틱톡 지수 <b>250</b>\n(MoM +150%)\n\n'
                             '가나 아마존 미국 <b>15.0%</b>\n(MoM -5.0%p)\n\n'
                             '※ 회사별은 본사, 공장 지역 수출 기준\n※ 온라인 판매는 참고용(매출 검증 전), 틱톡 지수는 2026.10월=100')
        months = [W.ym_add('2024-01', k) for k in range(35)]
        a['charts'] = a['corp'] = [W._panel('다라', months, [('다라', TC.BLUE, [1e6] * 35)], '2024-01')]
        with mock.patch.object(TC, 'grid', wraps=TC.grid) as g:
            W.charts(a, self.db.with_name('w.png'))
        self.assertEqual([p and p['title'] for p in g.call_args[0][2]], ['다라', None, '가나'])            # 온라인 칸은 새 줄에서

    def test_real_config_keeps_a_company_in_one_place(self):
        for a in W.load_cfg()['alert']:
            names = [x['n'] for x in a['companies'] + a.get('online', [])]
            self.assertEqual(len(names), len(set(names)))
            self.assertTrue(all(cc in W.AMAZON for x in a.get('online', []) for cc in x['amazon']))


class ChartStyleTest(unittest.TestCase):
    """다올 그림 모양의 누적 막대 (tg_chart.py)"""
    def months(self, start, n):
        return [W.ym_add(start, k) for k in range(n)]

    def test_ticks_follow_length(self):
        self.assertEqual(TC.ticks(self.months('2024-01', 34))[1], ['24.01', '24.07', '25.01', '25.07', '26.01', '26.07'])
        self.assertEqual(TC.ticks(self.months('2021-01', 70))[1], ['2021', '2022', '2023', '2024', '2025', '2026'])
        self.assertEqual(TC.ticks(self.months('2018-01', 107))[1], ['2018', '2020', '2022', '2024', '2026'])

    def test_rate_axis_stays_above_minus_100_and_keeps_line_high(self):
        for line in ([None, 0.23, 8.59, -0.23], [0.1, 0.5], [-0.4, 0.9], [-0.1, -0.3], [None]):
            lo, hi, at = TC._rate_axis(line)
            v = [x * 100 for x in line if x is not None] or [0]
            self.assertTrue(at[0] >= -100 and 0 in at and hi >= max(v), (line, at))
            self.assertTrue(all((x - lo) / (hi - lo) >= TC.LIFT - 1e-9 for x in v), (line, lo, hi))       # 선은 칸 높이의 30% 위에서만 움직인다

    def test_month_with_a_hole_is_left_blank(self):
        import tempfile
        import matplotlib
        matplotlib.use('Agg')
        from matplotlib.axes import Axes
        real, seen = Axes.bar, []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(Axes, 'bar', autospec=True, side_effect=lambda ax, x, ys, **k: seen.append(ys) or real(ax, x, ys, **k)):
            TC.stack([{'title': 't', 'unit': 'u', 'months': self.months('2026-01', 3),
                       'series': [('a', TC.GRAY, [1, 2, 3]), ('b', TC.BROWN, [4, None, 6])]}], Path(d) / 'x.png', 's')
        self.assertEqual(seen, [[1, 0.0, 3], [4, 0.0, 6]])                  # 둘째 달은 반쪽 합을 그리지 않는다


class NotifyTest(unittest.TestCase):
    def setUp(self):
        self.conn = trade_db([])
        self.conn.execute("INSERT INTO meta VALUES ('complete_ym', '2026-10')")
        two = [{'name': n, 'sector': s, 'last_ym': '2026-10', 'cats': [], 'gone': []} for n, s in (('화장품', '화장품'), ('식품', '식음료'))]
        for p in (mock.patch.object(W, 'alerts', return_value=two),
                  mock.patch.object(bot, 'ENV', Path('/nonexistent/.env')),              # 이 컴퓨터의 실제 .env 를 읽지 않게
                  mock.patch.object(W, 'nowcast_lines', return_value=[]),
                  mock.patch.object(W, 'charts', return_value=[Path('/tmp/x.png'), Path('/tmp/x_회사.png')])):       # 그림은 AlertTest 에서 따로 본다
            p.start()
            self.addCleanup(p.stop)
        self.photo = mock.patch.object(W, 'send_photo').start()
        self.send = mock.patch.object(W, 'send').start()
        self.addCleanup(mock.patch.stopall)

    def env(self, **kw):
        base = {'CONSUMER_TG_TOKEN': 't', 'CONSUMER_TG_CHAT': 'c', 'CONSUMER_TG_ENABLED': '1'}
        return mock.patch.dict('os.environ', {**base, **kw}, clear=False)

    def run_notify(self, **kw):
        return W.notify(self.conn, log=lambda *_: None, **kw)

    def test_text_photo_then_silent_company_photo_once_a_month(self):
        with self.env():
            self.assertEqual(self.run_notify(), 0)
            self.assertEqual(self.run_notify(), 0)
        self.assertEqual([(c[0][0].name, c[0][1].split('\n')[0], c[1].get('silent', False)) for c in self.photo.call_args_list],
                         [('x.png', '<b>2026.10월 화장품 수출 확정치 현황</b> (관세청)', False), ('x_회사.png', '', True),
                          ('x.png', '<b>2026.10월 식품 수출 확정치 현황</b> (관세청)', False), ('x_회사.png', '', True)])
        self.send.assert_not_called()
        self.assertEqual(W.get_meta(self.conn, 'watch_notified'), '2026-10')

    def test_force_sends_again(self):
        with self.env():
            self.run_notify()
            self.run_notify(force=True)
        self.assertEqual(self.photo.call_count, 8)

    def test_long_text_goes_after_photo(self):
        with self.env(), mock.patch.object(W, 'message', return_value='<b>제목</b>\n' + '가' * 1100):
            self.assertEqual(self.run_notify(), 0)
        self.assertEqual([c[0][1] for c in self.photo.call_args_list], ['<b>제목</b>', ''] * 2)
        self.assertEqual(self.send.call_count, 2)

    def test_chart_failure_still_sends_text(self):
        with self.env(), mock.patch.object(W, 'charts', side_effect=ValueError('no font')):
            self.assertEqual(self.run_notify(), 0)
        self.photo.assert_not_called()
        self.assertEqual(self.send.call_count, 2)

    def test_second_failure_resends_only_the_missing_one(self):
        self.photo.side_effect = [None, None, RuntimeError('x'), None, None]        # 화장품 두 장, 식품 실패, 다시 식품 두 장
        with self.env():
            self.assertEqual(self.run_notify(), 1)
            self.assertIsNone(W.get_meta(self.conn, 'watch_notified'))
            self.assertEqual(self.run_notify(), 0)
        self.assertEqual(['식품' in c[0][1] for c in self.photo.call_args_list], [False, False, True, True, False])
        self.assertEqual(W.get_meta(self.conn, 'watch_notified'), '2026-10')

    def test_company_photo_failure_does_not_resend_text(self):
        self.photo.side_effect = [None, RuntimeError('x'), None, None]
        with self.env():
            self.assertEqual(self.run_notify(), 0)
            self.assertEqual(self.run_notify(), 0)
        self.assertEqual(self.photo.call_count, 4)
        self.assertEqual(W.get_meta(self.conn, 'watch_notified'), '2026-10')

    def test_disabled_does_not_send_or_mark(self):
        with self.env(CONSUMER_TG_ENABLED='0'):
            self.assertEqual(self.run_notify(), 4)
        self.photo.assert_not_called()
        self.assertIsNone(W.get_meta(self.conn, 'watch_notified'))

    def test_own_chat_overrides(self):
        with self.env(CONSUMER_TG_CHAT='mine'):
            self.run_notify()
        self.assertEqual(self.photo.call_args[0][3], 'mine')

    def test_old_shared_bot_is_never_used(self):
        # 2026-11-26: 옛 공용 봇 변수만 있으면 보내지 않는다 (전용 봇 @beomjun_consumer_bot 로만)
        old = {'TELEGRAM_BOT_TOKEN': 't', 'TELEGRAM_CHAT_ID': 'c', 'EXPORT_TG_ENABLED': '1',
               'CONSUMER_TG_TOKEN': '', 'CONSUMER_TG_CHAT': '', 'CONSUMER_TG_ENABLED': ''}
        with mock.patch.dict('os.environ', old):
            self.assertEqual(self.run_notify(), 4)
        self.photo.assert_not_called()


class CaptionTest(unittest.TestCase):
    def test_tags_do_not_count(self):
        self.assertEqual(bot.caption_len('<b>KT&amp;G</b> 1'), 6)

    def test_photo_caption_is_not_cut_inside_limit(self):
        import tempfile
        text = '<b>가</b>' * 900                                          # 태그까지 세면 7,200자, 보이는 글자는 900자
        ok = mock.Mock(status_code=200, json=lambda: {'ok': True})
        with tempfile.NamedTemporaryFile(suffix='.png') as f, mock.patch.object(bot.requests, 'post', return_value=ok) as post:
            bot.send_photo(f.name, text, 't', 'c')
        self.assertEqual(post.call_args[1]['data']['caption'], text)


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


    def test_alert_config(self):
        cfg = json.loads((ROOT / 'export_watch.json').read_text(encoding='utf-8'))
        hs = {g['id']: g for g in json.loads((ROOT / 'consumer_hs.json').read_text(encoding='utf-8'))['groups']}
        names = {s['name'] for s in json.loads((ROOT / 'consumer_assets.json').read_text(encoding='utf-8'))['stocks']}
        self.assertEqual([a['name'] for a in cfg['alert']], ['화장품', '식품'])
        for a in cfg['alert']:
            for i in a.get('total', []) + a['country']['g'] + [x['g'] for x in a['items']]:
                self.assertFalse(hs[i].get('sgg_only'), i)                                # 전국 통계가 있는 묶음만
            for x in a['companies']:
                self.assertIn(x['n'], names)
                self.assertTrue(x['why'] and (x.get('nation') or x['regions']), x)
                self.assertTrue(set(x['g']) <= set(hs), x)

    def test_no_retired_region_names(self):
        """2026-07 행정구역 개편으로 사라진 이름(광주 29, 전남 46, 인천 중구 동구 서구)은 was 에만 쓴다"""
        cfg = json.loads((ROOT / 'export_watch.json').read_text(encoding='utf-8'))
        rows = [x for c in cfg['cats'] for x in c['items']] + [x for a in cfg['alert'] for x in a['companies']]
        for x in rows:
            for r in x.get('regions', []):
                self.assertFalse(r[:2] in ('29', '46') or r in ('28:중구', '28:동구', '28:서구'), f'{x["n"]} {r}')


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

    def test_sector_filter(self):
        p = self.write('2026-10', [('A', None), ('B', None)])
        d = json.loads(p.read_text(encoding='utf-8'))
        d['stocks'][0]['sector'], d['stocks'][1]['sector'] = '화장품', '식음료'
        d['nowcast']['mix'] = {'cos': 1}
        p.write_text(json.dumps(d, ensure_ascii=False), encoding='utf-8')
        self.assertEqual(W.nowcast_lines('2026-10', p, sector='식음료')[1], '1곳 중 <b>0곳 증가</b>')
        self.assertIn('화장품은 직전 분기 흐름과 섞은 값', W.nowcast_lines('2026-10', p, sector='화장품'))
        self.assertNotIn('화장품은 직전 분기 흐름과 섞은 값', W.nowcast_lines('2026-10', p, sector='식음료'))

    def test_first_month_and_stale(self):
        p = self.write('2026-10', [('A', None)])
        self.assertEqual(len(W.nowcast_lines('2026-10', p)), 3)         # 지난 기록이 없으면 상향·하향 줄을 뺀다
        self.assertEqual(W.nowcast_lines('2026-11', p), [])             # 지난달 빌드면 붙이지 않는다
        self.assertEqual(W.nowcast_lines('2026-11', Path('/nonexistent.json')), [])


if __name__ == '__main__':
    unittest.main()
