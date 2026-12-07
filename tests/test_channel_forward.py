"""channel_forward.py — 공개 채널 미리보기 읽기, 키워드, 처음 실행 기준, 보낸 뒤에만 표시"""
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import bot
import channel_forward as F
import consumer_bot as B

NOW = datetime.now(timezone.utc)


def post(i, text, hours=1, fwd=None):
    return {'id': i, 'dt': (NOW - timedelta(hours=hours)).isoformat(), 'text': text, 'fwd': fwd, 'photo': False}


HTML = '''<div class="tgme_widget_message_wrap"><div class="tgme_widget_message" data-post="alexppark/5206">
<div class="tgme_widget_message_forwarded_from"><a class="tgme_widget_message_forwarded_from_name" href="x"><span>K-뷰티 트래커 by 알렉스빡</span></a></div>
<div class="tgme_widget_message_text js-message_text" dir="auto">📊 Amazon K-Beauty 데일리 (2026-11-26)<br/>순위 &amp; 점유율</div>
<time datetime="2026-11-25T13:39:00+00:00" class="time">22:39</time></div></div>
<div class="tgme_widget_message_wrap"><div class="tgme_widget_message" data-post="alexppark/5207">
<div class="tgme_widget_message_text js-message_text" dir="auto">의료기기 뉴스</div><time datetime="2026-11-25T14:00:00+00:00"></time></div></div>'''


class ParseTest(unittest.TestCase):
    def test_fetch_parses_preview(self):
        r = mock.Mock(text=HTML)
        with mock.patch.object(F.requests, 'get', return_value=r):
            ps = F.fetch('alexppark')
        self.assertEqual([p['id'] for p in ps], [5206, 5207])
        self.assertEqual(ps[0]['fwd'], 'K-뷰티 트래커 by 알렉스빡')
        self.assertIn('순위 & 점유율', ps[0]['text'])
        self.assertEqual(F.hit(ps[0], ['아마존', 'amazon', '틱톡']), ['amazon'])
        self.assertEqual(F.hit(ps[1], ['아마존', 'Amazon']), [])

    def test_message_is_link_card(self):
        ch = {'username': 'alexppark', 'label': '다올 박종현'}
        m = F.message(ch, post(5206, '📊 Amazon K-Beauty 데일리\n본문', fwd='K-뷰티 트래커'), ['Amazon'])
        self.assertTrue(m.endswith('https://t.me/alexppark/5206'))
        self.assertIn('Amazon K-Beauty 데일리', m)
        self.assertNotIn('본문', m)                         # 원문은 옮기지 않는다 (첫 줄 제목만)


class RunTest(unittest.TestCase):
    def setUp(self):
        self.c = B.connect(Path(':memory:'))
        for target, val in ((F, 'connect'), (bot, 'ENV')):
            p = mock.patch.object(target, val, (lambda: self.c) if val == 'connect' else Path('/nonexistent/.env'))
            p.start()
            self.addCleanup(p.stop)
        self.env = mock.patch.dict('os.environ', {'CONSUMER_TG_TOKEN': 't', 'CONSUMER_TG_CHAT': 'c', 'CONSUMER_TG_ENABLED': '1'})
        self.env.start()
        self.addCleanup(self.env.stop)

    def run_with(self, pages, send=None):
        with mock.patch.object(F, 'fetch', side_effect=lambda u, before=None: pages), \
                mock.patch.object(bot, 'send', send or mock.Mock()) as s:
            code = F.run(log=lambda *_: None)
        return code, s

    def last(self):
        return self.c.execute("SELECT last FROM chan WHERE u='alexppark'").fetchone()[0]

    def test_first_run_marks_only_then_sends_new_keyword_posts(self):
        code, s = self.run_with([post(10, 'Amazon 데일리')])
        s.assert_not_called()
        self.assertEqual(self.last(), 10)
        code, s = self.run_with([post(10, 'Amazon'), post(11, '틱톡 위클리'), post(12, '공시'), post(13, 'old 아마존', hours=100)])
        self.assertEqual(s.call_count, 1)                   # 11 만 (12 키워드 없음, 13 너무 오래됨)
        self.assertTrue(s.call_args.kwargs.get('preview'))
        self.assertEqual(self.last(), 13)

    def test_failure_keeps_unsent(self):
        self.run_with([post(10, 'x')])
        code, _ = self.run_with([post(11, 'Amazon')], send=mock.Mock(side_effect=RuntimeError('x')))
        self.assertEqual(code, 1)
        self.assertEqual(self.last(), 10)


if __name__ == '__main__':
    unittest.main()
