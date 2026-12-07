"""consumer_bot.py · bot.py — 데일리 브리프·뉴스 모음·주간 모멘텀 글과 보내기 규칙"""
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import bot
import consumer_bot as B

DATA = {'date': '2026-11-26', 'last_ym': '2026-10',
        'stocks': [{'c': 'A', 'n': '가나', 'sector': '화장품', 'stage': '브랜드', 'mc': 20000, 'ch': 3.0},
                   {'c': 'B', 'n': '다라', 'sector': '화장품', 'stage': 'ODM·OEM', 'mc': 10000, 'ch': -3.0},
                   {'c': 'D', 'n': '사아', 'sector': '화장품', 'stage': '용기·부자재', 'mc': 300, 'ch': 1.0},
                   {'c': 'C', 'n': '마바', 'sector': '식음료', 'mc': 500, 'ch': 9.0},
                   {'c': 'E', 'n': '자차', 'sector': '식음료', 'mc': 5000, 'ch': -2.0}],
        'ir': [{'c': 'A', 'n': '가나', 'd': '2026-11-26', 't': '기업설명회(IR)개최', 'no': '1'},
               {'c': 'B', 'n': '다라', 'd': '2026-10-01', 't': '옛 IR', 'no': '2'}],
        'groups': [{'label': f'g{i}', 'yoy3': i / 10, 'usd12': 1e8} for i in range(7)] + [{'label': 'mix', 'yoy3': 9, 'usd12': 1e9, 'mixed': True}],
        'mom': {'date': '2026-11-27', 'cns_date': '2026-11-26', 'est_t': 0.02,
                'classes': [['up', '동행 상향'], ['lead', '추정 선행'], ['hold', '추정 하향'], ['down', '동행 하향'], ['flat', '추정 보합']],
                'rows': [{'n': '가나', 'k': 'up', 'mc': 2, 'em1': 0.05, 'r1m': 0.1, 'rsi': 75}, {'n': '다라', 'k': 'down', 'mc': 1, 'em1': -0.05, 'r1m': -0.1, 'rsi': 25}]}}


class BriefTest(unittest.TestCase):
    def test_brief(self):
        t = B.brief_text(DATA, {'A': [1, 5.0]}, '2026-11-26', {'calls': {'A': [{'d': '2026-11-26', 't': '3Q 컨콜'}]}}, date(2026, 11, 27))
        self.assertIn('소비재 데일리</b> 11/27(금)', t)
        self.assertIn('화장품 +2.3%', t)                    # (20000×5 − 10000×3 + 300×1) ÷ 30300 — quotes 의 등락률이 먼저
        # 2026-12-02: 화장품은 브랜드·ODM·용기 묶음마다 전 종목(작은 종목도), 식음료·미용 의료는 오른·내린 종목
        self.assertIn('<b>화장품 · 브랜드</b> +5.0%\n가나 +5.0%', t)
        self.assertIn('<b>화장품 · ODM</b> -3.0%\n다라 -3.0%', t)
        self.assertIn('<b>화장품 · 용기</b> +1.0%\n사아 +1.0%', t)
        self.assertLess(t.index('화장품 · 브랜드'), t.index('화장품 · ODM'))
        food = t.split('<b>식음료 상승·하락</b>')[1].split('\n\n')[0]
        self.assertIn('자차 -2.0%', food)
        self.assertNotIn('마바', food)                       # 시총 1,000억 미만은 상승·하락에서 뺀다
        self.assertIn('rcpNo=1">가나</a> 11/26', t)
        self.assertNotIn('rcpNo=2', t)                       # 오래된 IR 은 빼다
        self.assertIn('가나 — 3Q 컨콜', t)
        self.assertIn('▲ g6 +60%', t)
        self.assertNotIn('mix', t)
        self.assertTrue(all(len(ln) < 200 for ln in t.split('\n')))   # 한 줄에 한 항목

    def test_asof_intraday_vs_close(self):
        # 2026-12-02 사용자: 장중에 보낸 브리프가 '종가'로 나왔다
        self.assertEqual(B.asof('2026-12-02', '2026-12-02T11:22:06'), '12/2(수) 11:22 기준(장중)')
        self.assertEqual(B.asof('2026-12-02', '2026-12-02T15:52:00'), '12/2(수) 종가')
        self.assertEqual(B.asof('2026-12-02', None), '12/2(수) 종가')
        t = B.brief_text(DATA, {}, '2026-11-26', None, date(2026, 11, 26), '2026-11-26T10:05:00')
        self.assertIn('시세 11/26(목) 10:05 기준(장중)', t)

    def test_live_market_cap(self):
        st = B.live_stocks({'stocks': [{'c': 'A', 'n': '가나', 'sector': '화장품', 'mc': 10000, 'p': 100.0, 'ch': 1.0}]}, {'A': [110.0, 10.0]})
        self.assertEqual((st[0]['mc'], st[0]['ch']), (11000, 10.0))     # 시총 × 현재가 ÷ 빌드 때 가격

    def test_weekly(self):
        t = B.weekly_text(DATA)
        self.assertIn('<b>동행 상향 1</b>', t)
        self.assertIn('과매도(30↓) 다라 25', t)
        self.assertIn('과열(70↑) 가나 75', t)
        self.assertNotIn('멈춰 있어', t)
        many = {**DATA, 'mom': {**DATA['mom'], 'rows': [{'n': f'n{i}', 'k': 'up', 'mc': i, 'em1': 0.1, 'r1m': 0.1, 'rsi': 50} for i in range(8)]}}
        self.assertIn('외 3종목', B.weekly_text(many))

    def test_news_groups_by_sector_and_dedupes(self):
        n = {'names': {'A': '가나'}, 'items': [
            {'t': 'x1', 'link': 'l1', 'd': '2026-11-26T09:00', 'cs': ['A'], 'sec': ['화장품', '식음료']},
            {'t': 'x2', 'link': 'l2', 'd': '2026-11-26T10:00', 'cs': [], 'sec': ['식음료']},
            {'t': 'old', 'link': 'l3', 'd': '2026-11-25T10:00', 'cs': [], 'sec': ['화장품']},
            {'t': '[브랜드평판] 잡음', 'link': 'l4', 'd': '2026-11-26T11:00', 'cs': ['A'], 'sec': ['화장품']}]}
        t = B.news_text(n, '2026-11-26')
        self.assertEqual(t.count('x1'), 1)                  # 두 분야에 걸린 기사는 한 번만
        self.assertIn('>x1</a>', t)
        self.assertNotIn('old', t)
        self.assertNotIn('잡음', t)                          # NEWS_NOISE
        self.assertIsNone(B.news_text(n, '2026-11-20'))


class JobsTest(unittest.TestCase):
    def test_when(self):
        self.assertEqual([k for k, _ in B.jobs(datetime(2026, 11, 27, 8))], ['brief', 'news'])            # 금요일 아침
        self.assertEqual([k for k, _ in B.jobs(datetime(2026, 11, 28, 8))], ['news', 'weekly'])           # 토요일
        self.assertEqual(B.jobs(datetime(2026, 11, 27, 20)), [])                                          # 저녁엔 아침 글 없음
        self.assertEqual(dict(B.jobs(datetime(2026, 11, 27, 8)))['news'], 'news:2026-11-26')


class DeliverTest(unittest.TestCase):
    def setUp(self):
        self.c = B.connect(Path(':memory:'))
        p = mock.patch.object(bot, 'ENV', Path('/nonexistent/.env'))
        p.start()
        self.addCleanup(p.stop)

    def env(self, **kw):
        return mock.patch.dict('os.environ', {'CONSUMER_TG_TOKEN': 't', 'CONSUMER_TG_CHAT': 'c', 'CONSUMER_TG_ENABLED': '1', **kw})

    def test_once_and_mark_only_after_send(self):
        with self.env(), mock.patch.object(bot, 'send', side_effect=RuntimeError('x')):
            self.assertEqual(B.deliver(self.c, 'k', 'hi', False, False, log=lambda *_: None), 1)
        self.assertFalse(B.was_sent(self.c, 'k'))
        with self.env(), mock.patch.object(bot, 'send') as send:
            B.deliver(self.c, 'k', 'hi', False, False, log=lambda *_: None)
            B.deliver(self.c, 'k', 'hi', False, False, log=lambda *_: None)
        send.assert_called_once()

    def test_disabled_previews(self):
        with self.env(CONSUMER_TG_ENABLED='0'), mock.patch.object(bot, 'send') as send:
            self.assertEqual(B.deliver(self.c, 'k', 'hi', False, False, log=lambda *_: None), 4)
        send.assert_not_called()


class ChunkTest(unittest.TestCase):
    def test_split_on_lines(self):
        parts = bot.chunks('\n'.join(['a' * 10] * 10), limit=35)
        self.assertTrue(all(len(p) <= 35 for p in parts))
        self.assertEqual(''.join(parts).count('a'), 100)


if __name__ == '__main__':
    unittest.main()


class HourlyTest(unittest.TestCase):
    """평일 10~15시 매시 시세 글 — 그 시각 한 번, 오늘 장중 시세가 15분 안일 때만"""
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.c = B.connect(Path(self.tmp.name) / 'bot.db')
        self.sent = []
        self.q = ({'A': [1, 2.0], 'B': [1, -1.0]}, '2026-12-02')
        self.qt = '2026-12-02T11:01:30'
        for p in (mock.patch.object(B, 'load', lambda name, *a: DATA if name == 'consumer.json' else None),
                  mock.patch.object(B, 'quotes', lambda: self.q), mock.patch.object(B, 'quote_time', lambda: self.qt),
                  mock.patch.object(B.bot, 'tg_target', lambda: ('t', 'c', True)),
                  mock.patch.object(B.bot, 'send', lambda text, *a, **k: self.sent.append(text))):
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def go(self, h, m=2, day=2):
        return B.hourly(self.c, datetime(2026, 12, day, h, m), log=lambda *_: None)

    def test_once_per_hour_in_window(self):
        self.go(11)
        self.go(11, 5)                                        # 같은 시각 두 번째는 '이미 보냄'
        self.assertEqual(len(self.sent), 1)
        self.assertIn('소비재 시세</b> 12/2(수) 11시', self.sent[0])
        self.assertIn('11:01 기준(장중)', self.sent[0])
        self.assertIn('<b>화장품 · 브랜드</b>', self.sent[0])
        self.assertNotIn('IR 공시', self.sent[0])              # 공시·컨콜·수출은 아침 브리프에만
        self.go(9)
        self.go(16)
        self.assertEqual(len(self.sent), 1)                    # 10~15시 밖은 안 보낸다

    def test_skips_weekend_holiday_and_stale(self):
        self.go(11, day=5)                                     # 토요일
        self.q = ({'A': [1, 2.0]}, '2026-12-01')                 # 오늘 시세가 아님(휴장일)
        self.go(11)
        self.q, self.qt = ({'A': [1, 2.0]}, '2026-12-02'), '2026-12-02T10:30:00'
        self.go(11)                                            # 31분 전 시세(수집 멈춤)
        self.assertEqual(self.sent, [])

