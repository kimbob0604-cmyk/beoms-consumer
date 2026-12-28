"""암호 없이 읽히는 파일에 자료 값이 없는지, 낡음 판정이 화면 시각 기준인지 (2026-12-17 공개 전 점검)"""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUB = ROOT / 'public'
HTML = (PUB / 'beauty.html').read_text(encoding='utf-8')
JS = (PUB / 'js/beauty-pilot.js').read_text(encoding='utf-8')
PILOT = HTML[HTML.index('id="bp"'):HTML.index('<section class="stage">')]
PURE = JS[JS.index('// <pure>'):JS.index('// </pure>')]

FAKE = {
    'q': '2031Q2', 'export_yoy': 0.10,
    'nodes': [{'stage': s, 'stat': {'sum': a, 'med': b, 'top': '견본사', 'top_share': c}} for s, a, b, c in (
        ('원료/소재', 0.05, 0.04, 0.2), ('용기/부자재', 0.06, 0.07, 0.7), ('ODM/OEM', 0.30, 0.11, 0.2),
        ('브랜드', 0.02, 0.01, 0.6), ('유통/플랫폼', 0.12, 0.50, 0.1))],
    'demand': {'dest': [{'n': '미국', 'yoy': 0.5}, {'n': '중국', 'yoy': -0.1}]},
}


def node(script):
    r = subprocess.run(['node', '-e', PURE + script], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


class PublicFiles(unittest.TestCase):
    def test_no_data_numbers(self):
        for name, text in (('beauty.html', PILOT), ('beauty-pilot.js', JS)):
            self.assertEqual(re.findall(r'[+-]\d+(?:\.\d+)?%|\d+(?:\.\d+)?억|20\d\d년 ?\d', text), [], name)

    def test_no_company_names(self):
        for word in ('에이피알', '실리콘투', '펌텍', '코스맥스', '콜마', '아모레'):
            self.assertNotIn(word, PILOT, word)
            self.assertNotIn(word, JS, word)

    def test_no_next_collection_time(self):
        self.assertNotIn('다음 수집 예정', JS)
        self.assertNotIn('next_scheduled_at', JS)

    def test_raw_collection_is_ignored(self):
        self.assertIn('free-collection/', (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines())

    def test_fixtures_hold_no_collected_rows(self):
        for f in (ROOT / 'tests/fixtures').iterdir():
            self.assertNotIn('catchmoments', f.read_text(encoding='utf-8-sig').lower(), f.name)


@unittest.skipUnless(shutil.which('node'), 'node 없음')
class PilotText(unittest.TestCase):
    def test_text_comes_from_data(self):
        out = node(f'console.log(JSON.stringify(buildInsights({json.dumps(FAKE)})));')
        self.assertIn('2031년 2분기', out['jar'][2])
        self.assertIn('+11.0%', out['jar'][2])
        self.assertEqual(out['jar'][1], 'ODM 중앙값이 수출 속도에 가장 가깝습니다')
        self.assertIn('견본사', out['serum'][1])
        self.assertNotIn('견본사', out['tube'][1])      # 비중이 절반 아래면 회사 이름을 적지 않는다
        self.assertIn('미국 +50.0%', out['sphere'][2])
        self.assertNotIn('중국', out['sphere'][2])

    def test_odm_title_only_when_closest(self):
        data = dict(FAKE, export_yoy=0.50)
        out = node(f'console.log(JSON.stringify(buildInsights({json.dumps(data)})));')
        self.assertNotIn('가장 가깝', out['jar'][1])

    def test_staleness_uses_screen_time(self):
        script = '''
const now=Date.parse('2031-05-10T12:00:00+09:00');
const row=(note,src)=>({note:note||'',source_name:src||'x'});
const ch=(at,items,h)=>({last_success_at:at,items,schedule:{stale_after_hours:h}});
console.log(JSON.stringify([
  channelState(ch('2031-05-10T00:00:00+09:00',[row()],72),now),
  channelState(ch('2031-05-01T00:00:00+09:00',[row()],72),now),
  channelState(ch('2031-05-10T00:00:00+09:00',[row('관찰일 2031-05-01. 견본')],72),now),
  channelState(ch('2031-05-10T00:00:00+09:00',[row('','올리브영 화면 읽기')],72),now),
  channelState(ch(null,[],72),now)]));'''
        fresh, old, old_source, manual, empty = node(script)
        self.assertFalse(fresh['stale'])
        self.assertTrue(old['stale'])
        self.assertTrue(old_source['stale'])
        self.assertTrue(manual['manual'])
        self.assertFalse(empty['stale'])

    def test_price_keeps_source_currency(self):
        out = node('console.log(JSON.stringify([priceText({price:27,currency:"USD"}),priceText({price:15000,currency:"KRW"}),'
                   'priceText({price:null,currency:"USD"}),priceText({price:3})]));')
        self.assertEqual(out, ['정가 US$27.00', '15,000원', '', ''])


class OliveYoungGlobal(unittest.TestCase):
    def test_label(self):
        sys.path.insert(0, str(ROOT))
        import ranking_input
        self.assertEqual(ranking_input.CHANNELS['oliveyoung']['label'], '올리브영 한국 인기')              # Top in Korea, 화면 읽기로만 받는다
        self.assertEqual(ranking_input.CHANNELS['oliveyoung_global']['label'], '올리브영 글로벌 주문')      # Top Orders, 공개 주소로 매일 받는다
        self.assertIn('글로벌몰 주문 순위', JS)
        self.assertIn('Top in Korea', JS)


if __name__ == '__main__':
    unittest.main()
