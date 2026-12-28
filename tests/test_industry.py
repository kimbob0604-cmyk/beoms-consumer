"""업계 화면(collect_industry.py, industry.js) 테스트. 네트워크를 쓰지 않는다. 피드와 지수는 여기서 만든 시험용 값이다.

실행: python3 -m unittest tests.test_industry -v
"""
import json
import re
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import collect_industry as ci
import run_daily

ROOT = Path(__file__).resolve().parents[1]
RSS = """<rss><channel><title>시험 매체</title>
<item><title><![CDATA[가을 블러셔 &amp; 립]]></title><link>https://a.test/1</link><pubDate>{new}</pubDate><category>Beauty</category></item>
<item><title>자동차 시승기</title><link>https://a.test/2</link><pubDate>{new}</pubDate></item>
<item><title>오래된 립 기사</title><link>https://a.test/3</link><pubDate>Mon, 01 Jan 2024 09:00:00 +0900</pubDate></item>
<item><title>링크가 이상한 립 기사</title><link>javascript:alert(1)</link><pubDate>{new}</pubDate></item></channel></rss>"""


class Press(unittest.TestCase):
    def setUp(self):
        self.items = ci.feed_items(RSS.format(new=ci.now().strftime('%a, %d %b %Y %H:%M:%S +0900')))
        self.since = ci.now() - timedelta(days=ci.PRESS_DAYS)

    def test_feed_items_unescape_and_drop_non_http_links(self):
        self.assertEqual([x['u'] for x in self.items], ['https://a.test/1', 'https://a.test/2', 'https://a.test/3'])
        self.assertEqual(self.items[0]['t'], '가을 블러셔 & 립')

    def test_pick_keeps_recent_and_beauty_only_for_general_media(self):
        self.assertEqual([x['u'] for x in ci.pick(self.items, False, self.since)], ['https://a.test/1'])
        self.assertEqual([x['u'] for x in ci.pick(self.items, True, self.since)], ['https://a.test/1', 'https://a.test/2'])

    def test_atom_entry(self):
        got = ci.feed_items('<feed><entry><title>Blush</title><link rel="alternate" href="https://b.test/x"/><updated>2026-12-28T01:00:00Z</updated></entry></feed>')
        self.assertEqual((got[0]['u'], got[0]['d']), ('https://b.test/x', '2026-12-28T10:00+09:00'))

    def test_failed_feed_keeps_last_items(self):
        old = {'items': [{'t': '지난 글', 'u': 'https://a.test/9', 'd': ci.now().isoformat(timespec='minutes'), 'src': '시험', 'kind': '매거진'}]}
        with mock.patch.object(ci.requests, 'get', side_effect=ci.requests.ConnectionError('x')):
            out = ci.collect_press([{'name': '시험', 'kind': '매거진', 'feed': 'https://a.test/rss'}], old, log=lambda *_: None)
        self.assertEqual([x['t'] for x in out['items']], ['지난 글'])
        self.assertIs(out['sources'][0]['ok'], False)


class Looks(unittest.TestCase):
    def test_first_country_picks_the_word_list(self):
        look = {'where': ['KR', 'US'], 'naver': ['가', '나', '다'], 'google': ['a']}
        self.assertEqual(ci.look_keys(look), [('가', 'KR'), ('나', 'KR')])
        self.assertEqual(ci.look_keys({**look, 'where': ['JP']}), [('a', 'JP')])

    def test_shape_marks_thin_words_quiet(self):
        labels = [f'w{i}' for i in range(52)]
        self.assertTrue(ci.shape(labels, [0.0] * 52)['quiet'])
        self.assertTrue(ci.shape(labels, [0.0] * 50 + [27, 100])['quiet'])
        s = ci.shape(labels, [10.0] * 44 + [20.0] * 4 + [40.0] * 4)
        self.assertEqual((s['quiet'], s['now'], s['m1']), (False, 40, 1.0))

    def test_second_word_is_tried_and_blocked_google_stops(self):
        weeks = [f'w{i}' for i in range(52)]
        with mock.patch.object(ci, 'naver_weeks', side_effect=lambda k: (weeks, [0.0] * 52 if k == '가' else [50.0] * 52)):
            out = ci.collect_looks([{'name': 'x', 'where': ['KR'], 'naver': ['가', '나']}], {}, True, log=lambda *_: None)
        self.assertEqual(out[0]['trend']['kw'], '나')
        looks = [{'name': str(i), 'where': ['US'], 'google': ['a']} for i in range(3)]
        with mock.patch.object(ci.ct, 'session'), mock.patch.object(ci.time, 'sleep'), \
                mock.patch.object(ci.ct, 'fetch', side_effect=ci.ct.TrendsError('HTTP 429')) as f:
            ci.collect_looks(looks, {}, True, log=lambda *_: None)
        self.assertEqual(f.call_count, 1)


class Notes(unittest.TestCase):
    notes = json.loads((ROOT / 'industry_notes.json').read_text(encoding='utf-8'))
    trend = json.loads((ROOT / 'trend_notes.json').read_text(encoding='utf-8'))

    def test_every_point_has_a_listed_source(self):
        known = {s['n'] for s in self.notes['sources']}
        for c in self.notes['chapters']:
            self.assertGreaterEqual(len(c['points']), 4, c['id'])
            for p in c['points']:
                self.assertTrue(p['src'] and set(p['src']) <= known, p['h'])

    def test_every_look_and_tag_has_an_article(self):
        for x in self.trend['looks'] + self.trend['tiktok']:
            self.assertTrue(x['src'] and all(u.startswith('https://') for u in x['src']), x)

    def test_wording(self):
        shown = [self.notes['chapters'], self.trend['looks'], self.trend['tiktok']]
        js = (ROOT / 'public/js/industry.js').read_text(encoding='utf-8')
        for text in [json.dumps(x, ensure_ascii=False) for x in shown] + [js]:
            for bad in ('매수', '매도', '추천', '목표주가', '\u00b7'):
                self.assertNotIn(bad, text)


class Wiring(unittest.TestCase):
    def test_daily_step_runs_after_rankings(self):
        names = [s[0] for s in run_daily.STEPS]
        self.assertGreater(names.index('업계'), names.index('무료 순위 변환'))

    def test_every_page_links_to_the_tab(self):
        for p in (ROOT / 'public').glob('*.html'):
            self.assertEqual(len(re.findall(r'<a class="tab[^"]*" href="industry.html"', p.read_text(encoding='utf-8'))), 1, p.name)


if __name__ == '__main__':
    unittest.main()
