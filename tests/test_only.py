"""화면은 화장품만 싣는다: public/js/only.js 가 자료에서 화장품이 아닌 것을 걷어 내는지 노드로 돌려 본다."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = ['index.html', 'beauty.html', 'export.html', 'demand.html', 'industry.html', 'stocks.html', 'calls.html']

DATA = {
    'consumer.json': {
        'chains': {'화장품': [1], '식음료': [2]},
        'stocks': [
            {'c': '1', 'n': '가', 'sector': '화장품', 'nc': {'q': '2026Q4', 'past': [{'q': '2026Q3', 'yoy': 0.2, 'act_yoy': 0.0}]}},
            {'c': '2', 'n': '라면', 'sector': '식음료', 'nc': {'q': '2026Q4', 'past': [{'q': '2026Q3', 'yoy': 0.9, 'act_yoy': -0.1}]}}],
        'groups': [{'id': 'skin', 'sector': '화장품'}, {'id': 'noodle', 'sector': '식음료'}],
        'surge': [{'g': 'skin', 'stocks': ['가', '라면']}, {'g': 'noodle', 'stocks': []}],
        'ir': [{'c': '1'}, {'c': '2'}], 'watch': [1], 'med': {'a': 1},
        'mom': {'rows': [{'sec': '화장품'}, {'sec': '의료기기'}]},
        'nowcast': {'q': '2026Q4', 'back': {'q': '2026Q3', 'n': 2, 'hit': 1, 'mae': 0.5}}},
    'news.json': {'items': [
        {'t': '가 신제품', 'sec': ['화장품'], 'cs': ['1', '2'], 'ks': []},
        {'t': '라면 수출', 'sec': ['식음료'], 'cs': ['2'], 'ks': []},
        {'t': '병원 소식', 'sec': ['화장품'], 'cs': [], 'ks': ['의료관광']}]},
}


@unittest.skipUnless(shutil.which('node'), 'node 없음')
class OnlyCosmetics(unittest.TestCase):
    def test_other_sectors_are_dropped_in_place(self):
        js = (ROOT / 'public' / 'js' / 'only.js').read_text(encoding='utf-8')
        code = (f'const D = {json.dumps(DATA, ensure_ascii=False)};\n'
                'const U = { json: async u => D[u.replace("data/", "").split("?")[0]], fresh: async u => D[u.replace("data/", "")] };\n'
                f'{js}\n(async () => {{ const c = await U.json("data/consumer.json?t=1"); await U.fresh("data/consumer.json"); const n = await U.json("data/news.json");\n'
                'console.log(JSON.stringify({ c, n, same: c === D["consumer.json"] })); })();')
        r = json.loads(subprocess.run(['node', '-e', code], capture_output=True, text=True, check=True).stdout)
        c = r['c']
        self.assertTrue(r['same'])                                # 시세를 덧입히는 util.js 와 같은 객체를 쓴다
        self.assertEqual([s['n'] for s in c['stocks']], ['가'])
        self.assertEqual(list(c['chains']), ['화장품'])
        self.assertEqual([g['id'] for g in c['groups']], ['skin'])
        self.assertEqual(c['surge'], [{'g': 'skin', 'stocks': ['가']}])
        self.assertEqual((len(c['ir']), len(c['mom']['rows']), c['watch'], c['med']), (1, 1, None, None))
        self.assertEqual((c['nowcast']['back']['n'], c['nowcast']['back']['hit']), (1, 1))
        self.assertAlmostEqual(c['nowcast']['back']['mae'], 0.2)  # 남은 회사로 다시 센다
        self.assertEqual([(x['t'], x['cs']) for x in r['n']['items']], [('가 신제품', ['1'])])


class PageScope(unittest.TestCase):
    def test_every_page_filters_before_page_scripts(self):
        for name in PAGES:
            html = (ROOT / 'public' / name).read_text(encoding='utf-8')
            order = re.findall(r'src="js/([a-z]+)\.js"', html)
            self.assertLess(order.index('util'), order.index('only'), name)
            self.assertTrue(all(order.index('only') < order.index(x) for x in ('stock', 'ui', 'stage')), name)
            self.assertNotRegex(html, r'식음료|의료|톡신|치과|담배|라면', name)

    def test_stage_products_exist(self):
        names = {f"{x['brand']} {x['product']}" for x in json.loads((ROOT / 'beauty_products.json').read_text(encoding='utf-8'))['items']}
        for name in PAGES[1:]:
            html = (ROOT / 'public' / name).read_text(encoding='utf-8')
            self.assertIn(re.search(r'data-cut(?:-hold)?="([^"]+)"', html).group(1), names, name)


if __name__ == '__main__':
    unittest.main()
