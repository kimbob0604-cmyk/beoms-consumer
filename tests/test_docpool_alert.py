"""docpool_alert.py — 소비재 리포트 고르기, 다시 올린 글, 글 모양, 처음 실행 기준·보낸 뒤에만 진도 넘기기"""
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import consumer_bot as B
import docpool as D
import docpool_alert as A

CFG = {'sectors': {'화장품': ['화장품', '뷰티'], '식음료': ['음식료', '식품'], '소비재': ['소비재']},
       'strip': ['경기관련소비재', '식품의약품'], 'max_age_hours': 24}
UNI = {'278470': {'c': '278470', 'n': '에이피알', 'sector': '화장품', 'mc': 120000, 'p': 300000.0},
       '069960': {'c': '069960', 'n': '현대백화점', 'sector': '유통', 'mc': 15000, 'p': 60000.0}}
BY_CODE = {'278470': '에이피알', '069960': '현대백화점', '005930': '삼성전자', '900001': '진코스텍', '900002': 'DYP'}
NAMES = {D.norm(n): c for c, n in BY_CODE.items()}
NOW = datetime(2026, 11, 28, 12, 0)


def text(topic, title, broker, op=None, goal=None):
    s = f'[{topic}]\n제목: {title}\n작성자: 홍길동 ({broker})\n'
    if op:
        s += f'투자의견: {op}\n'
    if goal:
        s += f'목표주가: {goal:,}원\n'
    return s + '\n요약 본문'


def row(i, minutes_ago, t, file='x.pdf'):
    return (i, (NOW - timedelta(minutes=minutes_ago)).isoformat(timespec='seconds'), file, None, t, None, '')


def parse(rows):
    return D.dedupe([D.parse_post({'id': r[0], 'ts': r[1], 'file': r[2], 'text': r[4]}, NAMES, set(BY_CODE)) for r in rows])


class PickTest(unittest.TestCase):
    def kind(self, topic, title, broker='메리츠증권'):
        p = parse([row(1, 5, text(topic, title, broker))])[0]
        return A.classify(p, UNI, CFG)

    def test_universe_stock_always(self):
        self.assertEqual(self.kind('에이피알 / 화장품', '브랜드501 인수'), ('stock', '화장품'))
        self.assertEqual(self.kind('현대백화점 / 유통', '가계소득 모멘텀'), ('stock', '유통'))   # 관심 종목이면 업종 낱말 없어도

    def test_industry_and_outside_stock_by_words(self):
        self.assertEqual(self.kind('화장품 / 산업분석', 'K뷰티 스케일 업'), ('industry', '화장품'))
        self.assertEqual(self.kind('진코스텍 / 화장품 ODM', 'IR 자료'), ('other', '화장품'))
        self.assertEqual(self.kind('로레알 / 개인관리용품', '더마톨로지컬 뷰티 고성장'), ('industry', '화장품'))   # 해외 종목은 제목의 낱말로

    def test_not_consumer(self):
        self.assertIsNone(self.kind('삼성전자 / 반도체', 'HBM 점유율'))
        self.assertIsNone(self.kind('DYP / 경기관련소비재', '피스톤 제조기술'))            # strip 뒤 '소비재'가 안 남는다
        self.assertIsNone(self.kind('제약 / 산업분석', '식품의약품안전처 허가 일정'))


class RepostTest(unittest.TestCase):
    def kept(self, a, b, days_apart, broker='하나증권'):
        rows = [(1, (NOW - timedelta(days=days_apart)).isoformat(timespec='seconds'), 'a.pdf', None, text('화장품 / 산업분석', a, broker), None, ''),
                (2, NOW.isoformat(timespec='seconds'), 'b.pdf', None, text('화장품 / 산업분석', b, broker), None, '')]
        return parse(rows)

    def test_renamed_repost_next_day(self):
        k = self.kept('K뷰티 Scale Up / 가계소득 모멘텀을 기다리며', '화장품/유통: K뷰티 Scale Up / 가계소득 모멘텀을 기다리며', 1.5)
        self.assertTrue(A.repost(k, k[-1]))

    def test_weekly_series_is_new(self):
        k = self.kept('K-뷰티 Sell-Through 위클리 - 대체데이터 리포트', 'K-뷰티 Sell-Through 위클리 - 대체데이터 리포트', 7)
        self.assertFalse(A.repost(k, k[-1]))                 # 주간 연재물은 같은 제목이라도 7일 뒤면 새 글
        k = self.kept('키움 음식료 Weekly (11/23)', '키움 음식료 Weekly (11/30)', 1)
        self.assertFalse(A.repost(k, k[-1]))                 # 숫자가 다르면 다른 회차

    def test_other_broker_is_new(self):
        rows = [(1, NOW.isoformat(timespec='seconds'), 'a.pdf', None, text('화장품 / 산업분석', '2027년 화장품 전망', '하나증권'), None, ''),
                (2, NOW.isoformat(timespec='seconds'), 'b.pdf', None, text('화장품 / 산업분석', '2027년 화장품 전망', '신영증권'), None, '')]
        k = parse(rows)
        self.assertFalse(A.repost(k, k[-1]))


class MessageTest(unittest.TestCase):
    def test_stock_group_with_target_cap_and_change(self):
        rows = [row(1, 3000, text('에이피알 / 화장품', '이전 리포트', '메리츠증권', 'BUY', 450000)),
                row(2, 5, text('에이피알 / 화장품', 'M&A 승부수', '메리츠증권', 'BUY', 480000)),
                row(3, 4, text('화장품 / 산업분석', '더마톨로지컬 뷰티', 'IBK투자증권').replace('[화장품 / 산업분석]', '[로레알 / 개인관리용품]'))]
        k = parse(rows)
        items = [(p, *A.classify(p, UNI, CFG)) for p in k if p['id'] > 1]
        m = A.message(items, UNI, BY_CODE, {'278470': [320000, 1.0]}, k)
        self.assertTrue(m.startswith('📑 <b>소비재 리포트</b> 2건 · 11/28 11:55~11:56'))
        self.assertIn('<b>에이피알</b> 화장품 · 시총 12.8조', m)              # 12조 × 32만/30만
        self.assertIn('메리츠 <a href="https://t.me/DOC_POOL/2">M&amp;A 승부수</a>', m)
        self.assertIn('매수 · 목표 시총 19.2조 (+50%) · 목표가 45만원→48만원 ▲', m)   # 12조 × 48만/30만, 48만/32만
        self.assertIn('<b>산업 · 화장품</b>\nIBK투자 로레알 · <a', m)

    def test_won(self):
        self.assertEqual(A.won(165000), '16.5만원')
        self.assertEqual(A.won(9800), '9,800원')


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.pool = d / 'docpool.db'
        pc = sqlite3.connect(self.pool)
        pc.execute('CREATE TABLE post (id INTEGER PRIMARY KEY, ts TEXT, file TEXT, size INTEGER, text TEXT, text_id INTEGER, fetched_at TEXT)')
        pc.execute('INSERT INTO post VALUES (?,?,?,?,?,?,?)', row(10, 600, text('삼성전자 / 반도체', '옛 글', 'KB증권')))
        pc.commit()
        self.pc = pc
        self.bot_db = d / 'bot.db'
        self.sent = []
        self.on = ('tok', 'chat', True)
        cfg = d / 'w.json'
        cfg.write_text('{"sectors": {"화장품": ["화장품"]}, "strip": [], "max_age_hours": 24}', encoding='utf-8')
        self.p = [mock.patch.object(A, 'POOL', self.pool), mock.patch.object(A, 'CFG', cfg),
                  mock.patch.object(A, 'connect', lambda: B.connect(self.bot_db)),
                  mock.patch.object(A, 'universe', lambda: UNI),
                  mock.patch.object(A, 'name_maps', lambda uni: (NAMES, set(BY_CODE), BY_CODE)),
                  mock.patch.object(A, 'quotes', lambda: ({}, None)),
                  mock.patch.object(A.bot, 'tg_target', lambda: self.on),
                  mock.patch.object(A.bot, 'send', lambda t, *a, **k: self.sent.append(t))]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        self.pc.close()
        self.tmp.cleanup()

    def add(self, *rows):
        self.pc.executemany('INSERT INTO post VALUES (?,?,?,?,?,?,?)', rows)
        self.pc.commit()

    def last(self):
        return B.connect(self.bot_db).execute("SELECT last FROM chan WHERE u='DOC_POOL'").fetchone()[0]

    def go(self):
        return A.run(log=lambda *a: None, now=NOW)

    def test_first_run_marks_only(self):
        self.assertEqual(self.go(), 0)
        self.assertEqual(self.last(), 10)
        self.assertEqual(self.sent, [])

    def test_sends_consumer_only_and_advances(self):
        self.go()
        self.add(row(11, 20, text('에이피알 / 화장품', '좋은 리포트', '메리츠증권', 'BUY', 450000)),
                 row(12, 19, text('삼성전자 / 반도체', 'HBM', 'KB증권')),
                 row(13, 18, text('화장품 / 산업분석', '업황 점검', '하나증권')))
        self.assertEqual(self.go(), 0)
        self.assertEqual(len(self.sent), 1)
        self.assertIn('2건', self.sent[0])
        self.assertNotIn('HBM', self.sent[0])
        self.assertEqual(self.last(), 13)
        self.assertEqual(self.go(), 0)                         # 다시 돌려도 같은 글은 안 간다
        self.assertEqual(len(self.sent), 1)

    def test_waits_for_summary_reply(self):
        self.go()
        self.add(row(11, 20, text('화장품 / 산업분석', '업황 점검', '하나증권')),
                 (12, (NOW - timedelta(minutes=3)).isoformat(timespec='seconds'), '에이피알_리포트_메리츠증권_261128.pdf', None, '', None, ''))
        self.go()
        self.assertEqual(self.last(), 11)                      # 요약이 안 붙은 3분 된 PDF 글 앞에서 멈춤
        self.assertEqual(len(self.sent), 1)

    def test_disabled_or_failed_keeps_progress(self):
        self.go()
        self.add(row(11, 20, text('화장품 / 산업분석', '업황 점검', '하나증권')))
        self.on = ('tok', 'chat', False)
        self.assertEqual(self.go(), 4)
        self.assertEqual(self.last(), 10)
        self.on = ('tok', 'chat', True)
        with mock.patch.object(A.bot, 'send', side_effect=RuntimeError('x')):
            self.assertEqual(self.go(), 1)
        self.assertEqual(self.last(), 10)
        self.assertEqual(self.go(), 0)
        self.assertEqual(self.last(), 11)

    def test_old_posts_are_skipped(self):
        self.go()
        self.add(row(11, 60 * 30, text('화장품 / 산업분석', '30시간 전 글', '하나증권')))
        self.go()
        self.assertEqual(self.sent, [])
        self.assertEqual(self.last(), 11)


if __name__ == '__main__':
    unittest.main()
