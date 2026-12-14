"""collect_motie.py — 산업부 '수출입 동향' 품목 표·나라 읽기, 확정치보다 새 달만 화면에, 알림은 새 달에 한 번"""
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import bot
import collect_motie as M

# 2026-10 보도자료(2026-11-01) PDF 의 글자 그대로 — 표 머리·줄바꿈 모양을 지킨다
TABLE = """- 11 -
참 고
 20대 주요 수출 품목 규모 및 증감률
(단위: 백만 달러, %)
순번
품목
’25.10.
‘26.8.
‘26.9.
‘26.10.
금액
증감률
1
반도체
15,701
(25.2)
46,651 (209.0) 60,295 (262.8) 56,438 (259.4)
12
바이오헬스
1,175
(△4.5)
1,410
(22.3)
1,547
(△8.6)
1,530
(30.2)
15
농수산식품
991
(△3.9)
977
(1.5)
1,107
(△4.7)
1,105
(11.6)
16
화장품
917
(△11.3)
1,301
(50.8)
1,506
(31.4)
1,444
(57.5)
18
생활
용품
862
(23.8)
642
(△4.1)
726
(△5.1)
747
(△13.4)
전체
59,512
(3.5)
98,374
(68.9) 121,050 (83.7) 115,276 (93.7)
"""
DETAIL = """□ (화장품: 57.5%) K-뷰티 브랜드의 제품력·가격경쟁력을 기반으로 최대 수출시장인 미국을 비롯
* 화장품 수출액/증감률(억달러) : (’25.10.) 9.2(△11.3%) →(’26.10.) 14.4(+57.5%)
* 10.1~25일 수출액/증감률(억달러) : (美) 2.3(+62.7%), (中) 1.4(+23.4%), (EU) 1.3(+106.1%)
□ (생활용품: △13.4%) ①문구 및 완구 증가
* 10.1~25일 수출액/증감률(억달러) : (美) 1.3(+40.5%), (中) 0.9(△26.6%)
□ (전기기기: 74.0%) AI 데이터센터向
"""


class ParseTest(unittest.TestCase):
    def test_table_four_months_and_split_names(self):
        t = M.parse_table(TABLE)
        self.assertEqual(t['화장품'][-1], ('2026-10', 1444e6, 0.575))
        self.assertEqual(t['화장품'][0], ('2025-10', 917e6, -0.113))
        self.assertEqual(t['생활용품'][-1][2], -0.134)                 # '생활\n용품' 처럼 끊긴 이름
        self.assertAlmostEqual(t['전체'][-1][1], 115276e6)             # 한 줄에 몰린 칸
        self.assertEqual([r[0] for r in t['농수산식품']], ['2025-10', '2026-08', '2026-09', '2026-10'])

    def test_places_only_for_that_month(self):
        p = M.parse_places(DETAIL, '2026-10')
        self.assertEqual(p['화장품'][0], ('미국', 2.3e8, 0.627, '1~25일'))
        self.assertEqual(p['생활용품'][1][2], -0.266)
        self.assertEqual(M.parse_places(DETAIL, '2026-11'), {})        # 다른 달 설명이면 버린다


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.conn = M.connect(Path(':memory:'))
        self.conn.execute("INSERT INTO meta VALUES ('complete_ym', '2026-09')")
        M.store(self.conn, M.parse_table(TABLE), M.parse_places(DETAIL, '2026-10'), '2026-11-01', 'https://x/view')
        p = mock.patch.object(bot, 'ENV', Path('/nonexistent/.env'))
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(M, 'decomp_pngs', return_value=[(Path(f'/tmp/d{i}.png'), f'<b>칸 {i}</b>') for i in range(1, 5)])   # 그림은 export_decomp 에서
        q.start()
        self.addCleanup(q.stop)
        self.photo = mock.patch.object(M, 'send_photo').start()
        self.addCleanup(mock.patch.stopall)

    def test_build_only_while_newer_than_final(self):
        b = M.build(self.conn)
        self.assertEqual((b['ym'], b['label'], b['released']), ('2026-10', '10월 잠정', '2026-11-01'))
        g = next(x for x in b['groups'] if x['id'] == '화장품')
        self.assertEqual((g['sector'], g['span'], g['countries'][0]['n']), ('화장품', '1~25일', '미국'))
        self.assertEqual([x['ym'] for x in g['prev']], ['2026-09', '2026-08'])
        self.conn.execute("UPDATE meta SET v = '2026-10' WHERE k = 'complete_ym'")
        self.assertIsNone(M.build(self.conn))                          # 확정치가 들어오면 칸을 숨긴다

    def test_previous_values_use_current_release(self):
        M.store(self.conn, {'화장품': [('2026-10', 1417e6, .545), ('2026-11', 1446e6, .528)]},
                {}, '2026-12-01', 'https://x/nov')
        b = M.build(self.conn)
        g = b['groups'][0]
        self.assertEqual(g['prev'], [{'ym': '2026-10', 'usd': 1417e6, 'yoy': .545,
                                      'released': b['released'], 'url': b['url']}])
        self.assertAlmostEqual(g['usd'] / g['prev'][0]['usd'] - 1, 29 / 1417)

    def test_previous_values_require_matching_release_date_and_url(self):
        self.conn.execute("UPDATE motie SET url = 'https://x/old' WHERE ym = '2026-09'")
        self.conn.execute("UPDATE motie SET released = '2026-10-01' WHERE ym = '2026-08'")
        self.assertEqual(M.build(self.conn)['groups'][0]['prev'], [])
        self.conn.execute("UPDATE motie SET url = ''")
        self.assertEqual(M.build(self.conn)['groups'][0]['prev'], [])

    def test_previous_values_do_not_fill_gaps_with_last_year(self):
        M.store(self.conn, {'화장품': [('2026-01', 5, .1), ('2026-11', 7, .1), ('2027-01', 8, .1)]},
                {}, '2027-02-01', 'https://x/jan')
        self.assertEqual([x['ym'] for x in M.build(self.conn)['groups'][0]['prev']], ['2026-11'])

    def test_collect_skips_network_when_month_present(self):
        with mock.patch.object(M, 'find_release', side_effect=AssertionError('부르면 안 됨')):
            self.assertEqual(M.collect(self.conn, today=date(2026, 11, 2), log=lambda *_: None), 0)

    def test_collect_not_yet_is_4_then_failure(self):
        with mock.patch.object(M, 'find_release', return_value=(None, None, None)):
            self.assertEqual(M.collect(self.conn, today=date(2026, 12, 1), log=lambda *_: None), 4)
            self.assertEqual(M.collect(self.conn, today=date(2026, 12, 4), log=lambda *_: None), 1)   # 사흘 지나도 없으면 알린다

    def test_notify_once_per_month(self):
        env = {'CONSUMER_TG_TOKEN': 't', 'CONSUMER_TG_CHAT': 'c', 'CONSUMER_TG_ENABLED': '1'}
        with mock.patch.dict('os.environ', env), mock.patch.object(M, 'send') as send:
            self.assertEqual(M.notify(self.conn, log=lambda *_: None), 0)
            self.assertEqual(M.notify(self.conn, log=lambda *_: None), 0)
        self.assertEqual(send.call_count, 1)
        text = send.call_args[0][0]
        self.assertIn('2026.10월 수출 잠정치', text)
        self.assertIn('화장품 14.4억달러 (YoY +57.5%)', text)
        self.assertIn('미국 2.3억 (+63%)', text)

    def test_notify_photo_then_text_and_chart_failure_sends_text(self):
        env = {'CONSUMER_TG_TOKEN': 't', 'CONSUMER_TG_CHAT': 'c', 'CONSUMER_TG_ENABLED': '1'}
        order = []
        self.photo.side_effect = lambda *a: order.append('photo')
        with mock.patch.dict('os.environ', env), mock.patch.object(M, 'send', side_effect=lambda *a: order.append('text')):
            M.notify(self.conn, log=lambda *_: None)
        self.assertEqual(order, ['photo'] * 4 + ['text'])                 # 칸마다 사진 한 장씩, 표 글은 맨 뒤
        self.assertEqual([c[0][1] for c in self.photo.call_args_list], [f'<b>칸 {i}</b>' for i in range(1, 5)])
        with mock.patch.dict('os.environ', env), mock.patch.object(M, 'decomp_pngs', side_effect=ValueError('x')), \
                mock.patch.object(M, 'send') as send:
            self.photo.reset_mock()
            self.assertEqual(M.notify(self.conn, force=True, log=lambda *_: None), 0)
        self.photo.assert_not_called()
        send.assert_called_once()

    def test_notify_disabled_keeps_month(self):
        with mock.patch.dict('os.environ', {'CONSUMER_TG_ENABLED': '0', 'CONSUMER_TG_TOKEN': 't', 'CONSUMER_TG_CHAT': 'c'}), \
                mock.patch.object(M, 'send') as send:
            self.assertEqual(M.notify(self.conn, log=lambda *_: None), 4)
        send.assert_not_called()


if __name__ == '__main__':
    unittest.main()
