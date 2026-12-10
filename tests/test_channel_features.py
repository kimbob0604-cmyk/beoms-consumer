"""교보·다올 채널 기능: 월간 의료관광 알림, 주간 모멘텀, 섹터 뉴스 (실적 공시 속보는 범스보드 tests/test_channel_features.py)"""
import unittest
from pathlib import Path
from unittest import mock

import collect_medical as CM
import collect_news as CN
import collect_trade as T
import medical_alert as MA
import momentum as MO


class MedicalAlertTest(unittest.TestCase):
    def db(self):
        c = T.connect(Path(':memory:'))
        c.executescript(CM.SCHEMA)
        rows = []
        for ym, f in (('2025-10', 1.0), ('2026-09', 1.5), ('2026-10', 2.0)):
            rows += [(ym, '000', '글로벌', '피부과', 100e8 * f, 1), (ym, '000', '글로벌', '약국', 50e8 * f, 1),
                     (ym, '840', '미국', '피부과', 30e8 * f, 1), (ym, '392', '일본', '피부과', 20e8 * f, 1)]
        c.executemany('INSERT INTO med VALUES (?,?,?,?,?,?)', rows)
        return c

    def test_message(self):
        m = MA.message(MA.build(self.db()))
        self.assertIn('2026.10월 외국인 의료관광 소비', m)
        self.assertIn('전체 300억</b> (YoY +100%, MoM +33%)', m)
        self.assertIn('피부과 200억 (YoY +100%, MoM +33%) · 비중 67%', m)
        self.assertLess(m.index('미국'), m.index('일본'))

    def test_baseline_then_new_month(self):
        c = self.db()
        with mock.patch.object(MA, 'tg_target', return_value=('t', 'c', True)), mock.patch.object(MA, 'send') as send:
            MA.notify(c, log=lambda *_: None)
            send.assert_not_called()                                        # 처음은 기준만
            c.execute("INSERT INTO med VALUES ('2026-11', '000', '글로벌', '피부과', 1e10, 1)")
            self.assertEqual(MA.notify(c, log=lambda *_: None), 0)
            MA.notify(c, log=lambda *_: None)
        send.assert_called_once()


class MomentumTest(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(MO.classify(0.05, 0.1), 'up')
        self.assertEqual(MO.classify(0.05, -0.1), 'lead')
        self.assertEqual(MO.classify(-0.05, 0.1), 'hold')
        self.assertEqual(MO.classify(-0.05, -0.1), 'down')
        self.assertEqual(MO.classify(0.01, -0.3), 'flat')
        self.assertIsNone(MO.classify(None, 0.1))

    def test_rsi(self):
        self.assertIsNone(MO.rsi([1] * 10))
        self.assertEqual(MO.rsi(list(range(1, 40))), 100.0)                # 오르기만
        self.assertLess(MO.rsi(list(range(40, 1, -1))), 1)

    def test_est_change_prefers_next_year(self):
        g = {'fy0': 2026, 'k': {'y0': {'op': {'w1': 0.01, 'm1': 0.02}}, 'y1': {'op': {'w1': 0.03, 'm1': 0.04}}}}
        self.assertEqual(MO.est_change(g), (2027, 0.03, 0.04))
        self.assertEqual(MO.est_change({'fy0': 2026, 'k': {'y0': {'op': {'w1': 0.01, 'm1': 0.02}}}}), (2026, 0.01, 0.02))
        self.assertEqual(MO.est_change(None), (None, None, None))


class NewsTest(unittest.TestCase):
    def test_name_hit_short_names(self):
        self.assertTrue(CN.name_hit('디오, 3분기 실적 개선', '디오'))
        self.assertFalse(CN.name_hit('라디오 광고 시장', '디오'))
        self.assertTrue(CN.name_hit('[단독] 휴젤, 미국 진출', '휴젤'))
        self.assertTrue(CN.name_hit('아모레퍼시픽 배당 상향', '아모레퍼시픽'))

    def test_kw_hit(self):
        self.assertTrue(CN.kw_hit('K-뷰티 열풍에 공장 풀가동', 'K뷰티'))
        self.assertTrue(CN.kw_hit('10월 라면 수출 역대 최대', '라면 수출'))
        self.assertFalse(CN.kw_hit('라면 신제품 출시', '라면 수출'))

    def test_clean(self):
        self.assertEqual(CN.clean('<b>파마리서치</b> &quot;리쥬란&quot;'), '파마리서치 "리쥬란"')


if __name__ == '__main__':
    unittest.main()


class NewsEventTest(unittest.TestCase):
    def test_event_keywords_saved_and_merged(self):
        import sqlite3
        import tempfile
        from pathlib import Path
        import collect_news as N
        self.assertTrue(N.kw_hit('K-뷰티 브랜드, 얼타뷰티 1,400곳 입점', '얼타 입점'))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 't.db'
            a = {'link': 'u1', 'd': '2026-12-10T09:00', 't': '얼타 입점', 'src': 'x', 'ks': ['얼타 입점', 'K뷰티']}
            b = {'link': 'u2', 'd': '2026-12-10T09:00', 't': '화장품 수출', 'src': 'x', 'ks': ['화장품 수출']}
            self.assertEqual(N.save_events([a, b], p), 1)
            N.save_events([{**a, 'ks': ['메가와리']}], p)
            self.assertEqual(sqlite3.connect(p).execute('SELECT kws FROM news_event').fetchall(), [('메가와리|얼타 입점',)])
