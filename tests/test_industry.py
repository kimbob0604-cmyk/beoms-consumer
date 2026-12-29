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


WEEKS = [f'w{i}' for i in range(52)]


class Looks(unittest.TestCase):
    def test_abroad_words_come_from_the_first_country_outside_korea(self):
        look = {'where': ['KR', 'US', 'JP'], 'google': ['a', 'b', 'c']}
        self.assertEqual(ci.abroad_keys(look), [('a', 'US'), ('b', 'US')])
        self.assertEqual(ci.abroad_keys({**look, 'where': ['KR']}), [])

    def test_shape_marks_thin_and_patchy_words_quiet(self):
        self.assertTrue(ci.shape(WEEKS, [0.0] * 52)['quiet'])
        self.assertTrue(ci.shape(WEEKS, [0.0] * 50 + [27, 100])['quiet'])
        self.assertTrue(ci.shape(WEEKS, ([40.0] + [0.0] * 3) * 13)['quiet'])          # 13주만 값이 있고 넷에 하나꼴
        s = ci.shape(WEEKS, [10.0] * 44 + [20.0] * 4 + [40.0] * 4)
        self.assertEqual((s['quiet'], s['now'], s['m1'], s['stage']), (False, 40, 1.0, '뜨는 중'))

    def test_stage_names(self):
        cases = {'꾸준': [50.0] * 52, '식음': [100.0] * 8 + [10.0] * 44, '식는 중': [100.0] * 8 + [50.0] * 44,
                 '다시 오름': [100.0] * 8 + [20.0] * 36 + [30.0] * 4 + [45.0] * 4, '정점 부근': [100.0] * 8 + [50.0] * 36 + [75.0] * 8,
                 '뜨는 중': [10.0] * 44 + [20.0] * 4 + [40.0] * 4}
        for want, v in cases.items():
            self.assertEqual(ci.stage(v), want)

    def test_word_group_baseline_and_shopping_are_fetched_once_each(self):
        calls = []

        def weeks(words, shop=False):
            calls.append((tuple(words), shop))
            return WEEKS, [10.0] * 48 + [20.0] * 4 if words == ['품목'] else [10.0] * 44 + [20.0] * 4 + [40.0] * 4

        looks = [{'name': n, 'naver': ['가', '나', '다', '라', '마', '바'], 'base': ['품목']} for n in ('x', 'y')]
        with mock.patch.object(ci, 'naver_weeks', side_effect=weeks), mock.patch.object(ci.time, 'sleep'):
            out = ci.collect_looks(looks, {}, True, log=lambda *_: None)
        t = out[0]['trend']
        self.assertEqual((t['words'], t['stage'], t['base']), (looks[0]['naver'], '뜨는 중', {'words': ['품목'], 'm1': 1.0}))
        self.assertEqual((out[0]['shop']['words'], out[0]['shop']['stage']), (['가', '나', '다', '라', '마'], '뜨는 중'))
        self.assertEqual(calls.count((('품목',), False)), 1)                       # 같은 품목 낱말은 한 번만 받는다
        self.assertEqual(sum(1 for _, shop in calls if shop), 2)

    def test_last_values_stay_unless_the_words_changed(self):
        at = ci.now().isoformat(timespec='seconds')
        old = {'items': [{'name': 'x', 'trend': {'words': ['가'], 'labels': WEEKS, 'v': [50.0] * 52, 'at': at, 'stage': '옛 낱말'},
                          'shop': {'words': ['가'], 'at': at, 'stage': '꾸준'}}]}
        kept = ci.collect_looks([{'name': 'x', 'naver': ['가']}], old, False)[0]
        self.assertEqual((kept['trend']['stage'], kept['shop']['stage']), ('꾸준', '꾸준'))       # 단계는 받아 둔 지수로 다시 매긴다
        with mock.patch.object(ci, 'naver_weeks') as f:
            ci.collect_looks([{'name': 'x', 'naver': ['가']}], old, True, log=lambda *_: None)
        f.assert_not_called()                                                     # 받은 지 며칠 안 된 값은 다시 받지 않는다
        changed = ci.collect_looks([{'name': 'x', 'naver': ['가', '나']}], old, False)[0]
        self.assertEqual((changed['trend'], changed['shop']), (None, None))

    def test_failed_fetch_keeps_going_and_blocked_google_stops(self):
        with mock.patch.object(ci, 'naver_weeks', side_effect=RuntimeError('키 없음')), mock.patch.object(ci.time, 'sleep'):
            out = ci.collect_looks([{'name': 'x', 'naver': ['가']}, {'name': 'y', 'naver': ['나']}], {}, True, log=lambda *_: None)
        self.assertEqual([x['trend'] for x in out], [None, None])
        looks = [{'name': str(i), 'where': ['US'], 'google': ['a']} for i in range(3)]
        with mock.patch.object(ci.ct, 'session'), mock.patch.object(ci.time, 'sleep'), \
                mock.patch.object(ci.ct, 'fetch', side_effect=ci.ct.TrendsError('HTTP 429')) as f:
            ci.collect_looks(looks, {}, True, log=lambda *_: None)
        self.assertEqual(f.call_count, 1)


def row(ch, rank, brand, name, co=''):
    return {'ch': ch, 'rank': rank, 'brand': brand, 'name': name, 'co': co, 'text': ci.brands.clean(name)}


VIDEO = """<feed><entry><title>PDRN 앰플 &amp; 겨울 립</title><link rel="alternate" href="https://www.youtube.com/watch?v=abc"/>
<published>2026-12-20T03:00:00+00:00</published><media:group><media:community><media:statistics views="12345"/></media:community></media:group></entry>
<entry><title>다른 곳 링크</title><link rel="alternate" href="https://evil.test/x"/><published>2026-12-20T03:00:00+00:00</published></entry></feed>"""


class Signals(unittest.TestCase):
    rows = [row('올영', 1, 'Anua', 'Anua PDRN Hyaluronic Capsule Serum'), row('올영', 5, '메디큐브', '메디큐브 피디알엔 핑크 앰플', '에이피알'),
            row('아마존', 3, 'Losy Kim', 'Losy Kim PDRN Tinted Lip Ampoule'), row('아마존', 9, 'Torriden', 'Torriden Dive-in Serum'),
            row('올영', 2, 'Torriden', 'Torriden Dive-in Mask'), row('무신사', 4, '토리든', '토리든 dive-in 크림')]

    def test_rank_terms_need_three_brands_on_two_channels(self):
        got = {t['w']: t for t in ci.rank_terms(self.rows, before=self.rows[:1])}
        self.assertEqual((got['PDRN']['n'], got['PDRN']['ch'], got['PDRN']['was']), (3, ['아마존', '올영'], 1))      # 한글 표기도 같은 낱말로
        for gone in ('dive-in', 'serum', 'anua', 'ampoule', '앰플'):                                              # 한 회사 제품 줄, 품목, 브랜드 이름
            self.assertNotIn(gone, got)

    def test_sales_rows_skip_content_channels(self):
        r = {'sections': [{'channels': [{'channel': 'tiktok_us', 'label': '틱톡', 'items': [{'rank': 1, 'product_name': '#tag'}]},
                                        {'channel': 'tiktok_shop_us', 'label': '틱톡샵', 'items': [{'rank': 1, 'product_name': 'A Serum', 'brand': 'A', 'note': '에이 세럼'}]}]}]}
        with mock.patch.object(ci.brands, 'load', return_value=[]), mock.patch.object(ci.brands, 'outside', return_value=[]):
            got = ci.sales_rows(r)
        self.assertEqual([(x['ch'], x['co'], x['own']) for x in got], [('틱톡샵', '', '')])
        self.assertIn('에이 세럼', got[0]['text'])

    def test_rows_name_the_company_outside_the_table_only_when_no_listed_owner(self):
        r = {'sections': [{'channels': [{'channel': 'oliveyoung', 'label': '올영', 'items': [
            {'rank': 1, 'product_name': 'A Serum', 'brand': '가'}, {'rank': 2, 'product_name': 'B Cream', 'brand': '나'}, {'rank': 3, 'product_name': 'C Toner', 'brand': '다'}]}]}]}
        with mock.patch.object(ci.brands, 'load', return_value=[('상장사', ['가'])]), \
                mock.patch.object(ci.brands, 'outside', return_value=[('비상장사', ['나', '가'], '국내 비상장')]):      # 가는 상장사가 먼저 잡는다
            got = ci.sales_rows(r)
        self.assertEqual([(x['co'], x['own'], x['kind']) for x in got], [('상장사', '', ''), ('', '비상장사', '국내 비상장'), ('', '', '')])
        mix = ci.owner_mix(got)
        self.assertEqual((mix['rows'], mix['listed'], mix['국내 비상장'], mix['해외 기업'], mix['unknown']), (3, 1, 1, 0, 1))

    def test_link_signals_joins_tag_goods_videos_and_press(self):
        tags = [{'tag': '#pdrn', **ci.tag_read({'months': {'2026-11': 8, '2026-12': 4, '2026-06': 3}, 'read': '2026-12-29'}), 'months': {}, 'read': '2026-12-29'}]
        looks = [{'name': 'PDRN', 'match': ['pdrn', '피디알엔'], 'tag': '#PDRN'}, {'name': '잇는 낱말 없음'}]
        vids = ci.video_items(VIDEO)
        press = [{'t': '연어 PDRN 크림 출시', 'u': 'https://a.test/1', 'd': '2026-12-28T09:00+09:00', 'src': '시험'}, {'t': '자동차', 'u': 'https://a.test/2', 'd': '', 'src': '시험'}]
        a, b = ci.link_signals(looks, tags, self.rows, vids, press)
        self.assertEqual((a['goods_n'], a['cos'], a['goods_hit'][0]['rank'], a['video_n'], a['press_n']), (3, ['에이피알'], 1, 1, 1))
        self.assertEqual((a['tiktok']['state'], a['tiktok']['tag']), ('지금 몰림', '#pdrn'))
        self.assertEqual((b['goods_n'], b['video_n'], b['press_n'], b['tiktok']), (0, 0, 0, None))

    def test_video_items_keep_youtube_links_and_views(self):
        self.assertEqual(ci.video_items(VIDEO), [{'t': 'PDRN 앰플 & 겨울 립', 'u': 'https://www.youtube.com/watch?v=abc', 'd': '2026-12-20T12:00+09:00', 'views': 12345}])

    def test_failed_channel_keeps_last_videos(self):
        d = ci.now().isoformat(timespec='minutes')
        old = {'items': [{'t': '지난 영상', 'u': 'https://www.youtube.com/watch?v=old', 'd': d, 'views': 1, 'ch': '시험', 'geo': 'KR'}]}
        with mock.patch.object(ci, 'get', side_effect=OSError('x')), mock.patch.object(ci.time, 'sleep'):
            out = ci.collect_videos([{'name': '시험', 'id': 'UCx', 'geo': 'KR'}], old, log=lambda *_: None)
        self.assertEqual([x['t'] for x in out['items']], ['지난 영상'])

    def test_tag_read_states(self):
        read = lambda m: ci.tag_read({'months': m, 'read': '2026-12-29'}).get('state')
        self.assertEqual(read({'2026-11': 10, '2026-12': 19, '2026-10': 1}), '지금 몰림')
        self.assertEqual(read({'2026-07': 13, '2026-08': 6, '2026-09': 2, '2026-12': 2}), '지나감')
        self.assertEqual(read({f'2026-{m:02d}': 2 for m in range(1, 13)}), '꾸준')
        self.assertEqual(ci.tag_read({'months': {'2027-01': 3, '2026-12': 3, '2026-06': 4}, 'read': '2027-01-05'})['recent'], 0.6)      # 해가 바뀌어도 앞 달을 센다
        self.assertEqual(ci.tag_read({'tag': '#x'}), {})

    def test_rising_queries_drop_off_topic_words(self):
        self.assertTrue(ci.on_topic('ysl blush 44', 'blush'))
        self.assertTrue(ci.on_topic('rhode lip gloss', 'blush'))
        for q in ('best laptop for work', 'best pizza near me', 'blush song lyrics'):
            self.assertFalse(ci.on_topic(q, 'blush'), q)
        old = {'seeds': [{'seed': 'blush', 'geo': 'US', 'at': '2026-12-01T00:00:00+09:00', 'items': [{'q': 'cheapest flights to tokyo', 'v': '급등'}, {'q': 'nars blush', 'v': '+130%'}]}]}
        out = ci.collect_rising([{'q': 'blush', 'ko': '블러셔', 'geo': 'US'}, {'q': 'serum', 'geo': 'US'}], old, False, {'blocked': False, 's': None})
        self.assertEqual([(x['seed'], [i['q'] for i in x['items']]) for x in out['seeds']], [('blush', ['nars blush']), ('serum', [])])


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

    def test_looks_and_candidates_have_search_words_and_known_tags(self):
        tags = {t['tag'] for t in self.trend['tiktok']}
        for x in self.trend['looks'] + self.trend['watch']:
            self.assertTrue(1 <= len(x['naver']) <= 20 and x.get('match'), x['name'])
            self.assertTrue(x.get('tag') is None or x['tag'] in tags, x['name'])
        for t in self.trend['tiktok']:
            self.assertTrue(ci.tag_read(t).get('state'), t['tag'])
        for c in self.trend['channels']:
            self.assertRegex(c['id'], r'^UC[\w-]{22}$')

    def test_read_records_carry_a_date_and_numbers(self):
        top = self.trend['tiktok_top']
        self.assertRegex(top['read'], r'^\d{4}-\d{2}-\d{2}$')
        ranks = [x['rank'] for x in top['items']]
        self.assertEqual(ranks, sorted(set(ranks)))
        self.assertTrue(all(x['tag'].startswith('#') and x['views'] > 0 and x['posts'] > 0 and x['kind'] for x in top['items']))
        self.assertRegex(self.trend['insta']['read'], r'^\d{4}-\d{2}-\d{2}$')
        handles = [a['handle'] for a in self.trend['insta']['accounts']]
        self.assertEqual(len(handles), len(set(handles)))
        self.assertTrue(all(s.get('ko') for s in self.trend['seeds']))

    def test_wording(self):
        shown = [self.notes['chapters'], self.trend['looks'], self.trend['tiktok'], self.trend['watch'], self.trend['insta']]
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
