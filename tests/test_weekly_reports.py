"""증권사 화장품 위클리 묶음(weekly_reports.py) 테스트.

실행: python3 -m unittest tests.test_weekly_reports -v
글과 숫자는 모두 이 파일에서 만든 시험용 값이다. 실제 리포트 문장은 넣지 않았다.
"""
import re
import unittest
from pathlib import Path

import publish
import run_daily
import weekly_reports as wr

BASE = Path(__file__).resolve().parents[1]


def text(content, page=1, kind='text'):
    return {'type': kind, 'content': content, 'page': page, 'bbox': [0, 0, 1, 1]}


def chart(caption, page=2, src='images/a.webp', note=''):
    return {'type': 'chart', 'content': '', 'page': page, 'image_source': src,
            'captions': [{'content': caption}], 'footnotes': [{'content': note}] if note else []}


class Listing(unittest.TestCase):
    def test_beauty_filter_uses_tag_or_title(self):
        self.assertTrue(wr.is_beauty('화장품', '아무 제목'))
        self.assertTrue(wr.is_beauty('유통', 'Weekly Retail-Cos.Letter: 시험'))
        self.assertTrue(wr.is_beauty('', 'K-뷰티 시험 제목'))
        self.assertFalse(wr.is_beauty('반도체', '메모리 가격 시험'))

    def test_series_names_survive_changing_titles(self):
        self.assertEqual(wr.series_of('하나증권', 'Weekly Retail-Cos.Letter: 이번 주 시험 제목'), ('Weekly Retail-Cos. Letter', 'weekly'))
        self.assertEqual(wr.series_of('SK증권', 'Weekly Amazon Beauty Check'), ('Weekly Amazon Beauty Check', 'weekly'))
        self.assertEqual(wr.series_of('상상인증권', '뷰티인사이트 (12월 2주)'), ('뷰티인사이트', 'weekly'))
        self.assertEqual(wr.series_of('시험증권', '화장품 시험 단발 자료'), (None, 'note'))
        self.assertEqual(wr.series_of('시험증권', '화장품 주간 시험'), (None, 'weekly'))

    def test_id_is_stable_and_ignores_punctuation(self):
        a = wr.rid('2026-12-07', '시험증권', wr.norm('화장품: 시험 제목'))
        self.assertEqual(a, wr.rid('2026-12-07', '시험증권', wr.norm('화장품 시험  제목')))
        self.assertRegex(a, r'^20261207-[0-9a-f]{10}$')
        self.assertNotEqual(a, wr.rid('2026-12-14', '시험증권', wr.norm('화장품: 시험 제목')))

    def test_alphasquare_rows(self):
        got = wr.from_alpha([{'dt': '2026-12-07T08:00:00', 'category': '화장품', 'title': ' 시험 제목 ', 'link': 'https://example.com/a.pdf', 'source': '시험증권'},
                             {'dt': '2026-12-07T08:00:00', 'category': '화장품', 'title': '주소 없는 줄', 'link': '', 'source': '시험증권'}])
        self.assertEqual(got, [{'date': '2026-12-07', 'broker': '시험증권', 'title': '시험 제목', 'url': 'https://example.com/a.pdf', 'cat': '화장품', 'from': '알파스퀘어'}])

    def test_hankyung_rows(self):
        page = ('<table><tr><td>2026-12-10</td><td><a href="/x">[화장품] 시험 &amp; 제목</a></td><td>시험자</td><td>시험증권</td>'
                '<td><a href="/analysis/downpdf?report_idx=123">pdf</a></td></tr><tr><td>머리</td></tr></table>')
        got = wr.from_hankyung(page)
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0]['date'], got[0]['broker'], got[0]['title'], got[0]['cat']), ('2026-12-10', '시험증권', '[화장품] 시험 & 제목', '화장품'))
        self.assertEqual(got[0]['url'], wr.HANK_PDF + '123')

    def test_merge_keeps_each_weekly_issue_and_drops_repeats(self):
        row = lambda day, title, src, broker='SK증권', cat='화장품': {'date': day, 'broker': broker, 'title': title, 'url': 'u', 'cat': cat, 'from': src}
        rows = [row('2026-12-02', 'Weekly Amazon Beauty Check', '알파스퀘어'), row('2026-12-16', 'Weekly Amazon Beauty Check', '알파스퀘어'),
                row('2026-12-16', 'Weekly Amazon Beauty Check', '한경컨센서스'),                      # 같은 날 같은 호
                row('2026-12-10', '[화장품] 시험 단발', '한경컨센서스', '시험증권'), row('2026-12-11', '시험 단발', '알파스퀘어', '시험증권'),  # 원천마다 올린 날이 다른 같은 글
                row('2026-12-12', '반도체 시험', '알파스퀘어', '시험증권', '반도체'), row('2026-10-01', '화장품 옛 글', '알파스퀘어', '시험증권')]
        got = wr.merge(rows, '2026-11-29')
        self.assertEqual([(r['date'], r['broker'], r['kind']) for r in got],
                         [('2026-12-16', 'SK증권', 'weekly'), ('2026-12-10', '시험증권', 'note'), ('2026-12-02', 'SK증권', 'weekly')])
        self.assertEqual(len({r['id'] for r in got}), 3)


class Digest(unittest.TestCase):
    def test_quotes_prefer_underlined_sentences_and_skip_titles_and_notices(self):
        blocks = [text('**시험 리포트 제목 I 2026.12.28**'), text('1) 번호가 붙은 소제목은 발췌로 쓰지 않는다고 적어 둔 시험 문장이다.'),
                  text('앞 문장은 평범하다. <u>밑줄을 친 이 문장이 시험에서 가장 먼저 뽑혀야 하는 핵심 문장이다.</u> 뒤 문장도 평범하다.'),
                  text('본 조사분석자료는 시험용 고지 문장이며 발췌에 들어가면 안 되는 긴 문장이다.'),
                  text('두 번째 문단의 첫 문장은 밑줄이 없지만 충분히 길어서 뒤이어 뽑히는 문장이다. 그다음 문장.', page=2),
                  text('마지막 쪽의 작성 방법 설명은 충분히 길어도 발췌로 쓰지 않는 문장이다.', page=5)]
        got = wr.quotes(blocks)
        self.assertEqual([(q['p'], q['u']) for q in got], [(1, True), (2, False)])
        self.assertTrue(got[0]['t'].startswith('밑줄을 친 이 문장'))
        self.assertFalse(any('고지' in q['t'] or '제목' in q['t'] or '소제목' in q['t'] or '작성 방법' in q['t'] for q in got))

    def test_quotes_are_capped_in_count_and_length(self):
        long = '가' * 300 + '이다.'
        blocks = [text(f'<u>{i}번째 밑줄 문장은 시험을 위해 길게 적어 둔 문장이다.</u>') for i in range(6)] + [text(f'<u>{long}</u>')]
        got = wr.quotes(blocks)
        self.assertEqual(len(got), wr.QUOTES)
        self.assertTrue(all(len(q['t']) <= wr.QUOTE_LEN for q in wr.quotes([text(f'<u>{long}</u>')])))

    def test_numbers_read_three_shapes(self):
        blocks = [text('지역별로는 유럽(YoY +97%)과 북미(YoY +49%)가 높았다. 10~11월 수출은 YoY +54%로 연중 가장 높았다.'),
                  text('**#1 시험브랜드** 1033pt(+227pt)', page=2), text('방한 시험객 151만명(YoY 18%)으로 늘었다.', page=3)]
        got = [(n['l'], n['b'], n['v'], n['p']) for n in wr.numbers(blocks)]
        self.assertIn(('유럽', 'YoY', '+97%', 1), got)
        self.assertIn(('북미', 'YoY', '+49%', 1), got)
        self.assertIn(('10~11월 수출', 'YoY', '+54%', 1), got)
        self.assertIn(('시험브랜드', '전주 대비', '1033pt (+227)', 2), got)
        self.assertIn(('방한 시험객', 'YoY', '+18%', 3), got)
        self.assertLessEqual(len(wr.numbers(blocks * 9)), wr.NUMS)

    def test_number_labels_drop_values_and_clause_ends(self):
        self.assertEqual(wr.label_of('과 북미'), '북미')
        self.assertEqual(wr.label_of('방한 아시아인 151만명'), '방한 아시아인')
        self.assertEqual(wr.label_of('로 애초 예상치'), '애초 예상치')
        self.assertIsNone(wr.label_of('245만명'))
        self.assertIsNone(wr.label_of('화장품이다'))

    def test_respace_restores_spacing_from_the_original_line_text(self):
        truth = '올해 화장품 수출은 크게 늘었다. 다음 문장.'
        self.assertEqual(wr.respace('올해 화 장품 수출은 크 게 늘었다.', truth), '올해 화장품 수출은 크게 늘었다.')
        self.assertEqual(wr.respace('원문에 없는 문장이다.', truth), '원문에 없는 문장이다.')

    def test_charts_need_a_readable_title_and_put_cosmetics_first(self):
        blocks = [chart('백화점 기존점 성장률', 5, 'images/1.webp'), chart('2 (20210)', 5, 'images/2.webp'), chart('도표 3. 화장품 월별 수출 추이', 2, 'images/3.webp', '자료: 시험'),
                  chart('미국 아마존 순위', 3, 'images/4.webp'), chart('대 일본 화장품 수출', 4, 'images/5.webp'), chart('대 중국 화장품 수출', 6, 'images/6.webp'),
                  {'type': 'chart', 'content': '', 'page': 2, 'captions': [{'content': '그림 없는 화장품 그래프'}]}]
        got = wr.charts(blocks)
        self.assertEqual([c['cap'] for c in got], ['화장품 월별 수출 추이', '미국 아마존 순위', '대 일본 화장품 수출', '대 중국 화장품 수출'])
        self.assertEqual(got[0]['note'], '자료: 시험')

    def test_broken_text_is_detected_in_body_and_in_captions(self):
        self.assertTrue(wr.body_garbled([text('歪' * 25)]))
        self.assertFalse(wr.body_garbled([text('한글 본문과 漢字 몇 자')]))
        self.assertTrue(wr.caption_garbled([chart('1.'), chart('3.00 #'), chart('화장품 수출 추이')]))
        self.assertFalse(wr.caption_garbled([chart('화장품 수출 추이'), chart('미국 아마존 순위'), chart('권역별 증가율')]))

    def test_analyst_name_from_first_pages(self):
        self.assertEqual(wr.analyst([text('Analyst 김시험 test@example.com')]), '김시험')
        self.assertEqual(wr.analyst([text('박시험 연구위원', kind='header')]), '박시험')
        self.assertIsNone(wr.analyst([text('Analyst 김시험', page=4)]))

    def test_mentions_count_table_companies(self):
        got = wr.mentions('시험화장품 수주가 늘었다. 시험화장품과 보기코스 모두 좋았다.', [{'c': '000001', 'n': '시험화장품'}, {'c': '000002', 'n': '보기코스'}, {'c': '000003', 'n': '없는회사'}])
        self.assertEqual([(f['n'], f['k']) for f in got], [('시험화장품', 2), ('보기코스', 1)])


class Gated(unittest.TestCase):
    def test_login_only_broker_gets_its_own_site_link_instead_of_a_dead_pdf_link(self):
        r = {'id': '20261223-notondisk00', 'date': '2026-12-23', 'broker': '신한투자증권', 'title': '시험 제목', 'url': 'https://example.com/a.pdf',
             'series': None, 'kind': 'note', 'from': '알파스퀘어'}
        card = wr.digest(r, [])
        self.assertFalse(card['parsed'])
        self.assertIn('shinhansec.com', card['url'])
        self.assertIn('로그인', card['gate'])
        other = wr.digest({**r, 'broker': '시험증권'}, [])
        self.assertEqual(other['url'], 'https://example.com/a.pdf')
        self.assertNotIn('gate', other)


class Wiring(unittest.TestCase):
    def test_reports_stay_on_this_computer(self):
        src = (BASE / 'publish.py').read_text(encoding='utf-8')
        self.assertNotIn('weekly', src)                                       # 재배포가 금지된 자료: 배포 목록에 없다
        self.assertRegex((BASE / '.gitignore').read_text(encoding='utf-8'), r'(?m)^weekly/$')
        self.assertTrue(hasattr(publish, 'main'))

    def test_daily_job_runs_the_digest(self):
        self.assertIn(['weekly_reports.py'], [s[1] for s in run_daily.STEPS])

    def test_news_tab_draws_the_section(self):
        page = (BASE / 'public' / 'calls.html').read_text(encoding='utf-8')
        self.assertLess(page.index('id="weekly"'), page.index('id="calls"'))
        js = (BASE / 'public' / 'js' / 'consumer.js').read_text(encoding='utf-8')
        for word in ("'data/weekly.json'", 'renderWeekly', '증권사 화장품 위클리', '원문 PDF', '주간만'):
            self.assertIn(word, js)
        body = js[js.index('function renderWeekly'):]
        body = body[:body.index('\n  function ', 10)]
        self.assertIsNone(re.search(r'매수|매도|추천|목표주가', body))                 # 투자 권유로 읽힐 말은 쓰지 않는다
        self.assertNotIn('·', re.sub(r'//.*', '', body))


if __name__ == '__main__':
    unittest.main()
