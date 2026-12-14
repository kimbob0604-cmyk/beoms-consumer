"""수출 탭 표지(docs/design-plan.md 13절)의 약속: 문장, 숫자 칸, 자료 순서, 움직임의 범위."""
import json
import re
import shutil
import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock
from pathlib import Path

import build_consumer

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / 'public' / 'export.html').read_text(encoding='utf-8')
CSS = (ROOT / 'public' / 'css' / 'cover.css').read_text(encoding='utf-8')
JS = (ROOT / 'public' / 'js' / 'cover.js').read_text(encoding='utf-8')


class CoverTest(unittest.TestCase):
    def test_first_beat(self):
        for part in ('class="cover"', '어디로 수출이 많았나', 'id="cover-num"', '자료로 바로',
                     'data-cut-hold="메디큐브 PDRN 핑크 펩타이드 세럼"'):
            self.assertIn(part, HTML)
        products = json.loads((ROOT / 'beauty_products.json').read_text(encoding='utf-8'))['items']
        self.assertIn('메디큐브 PDRN 핑크 펩타이드 세럼', [f"{p['brand']} {p['product']}" for p in products])

    def test_data_order(self):
        ids = re.findall(r'<section[^>]* id="([\w-]+)"', HTML)
        order = [ids.index(i) for i in ('prelim', 'decomp', 'heat', 'groups', 'firms')]
        self.assertEqual(order, sorted(order))

    def test_publish_ships_cover(self):
        publish = (ROOT / 'publish.py').read_text(encoding='utf-8')
        self.assertIn("'css/cover.css'", publish)
        self.assertIn("'js/cover.js'", publish)

    def test_motion_is_limited(self):
        # Mask Reveal 은 사진 한 곳, 숫자와 차트 칸에는 움직임이 없다
        self.assertEqual(len(re.findall(r'animation: cover-reveal', CSS)), 1)
        for rule in re.findall(r'([^{}]+)\{[^{}]*(?:animation|transition)[^{}]*\}', CSS):
            self.assertNotRegex(rule, r'cover-num|dc-|cs-watch|cs-heat|\btd\b|\bsvg\b|cs-g\b')
        self.assertIn('prefers-reduced-motion: reduce', CSS)
        self.assertIn('still()', JS)

    def test_no_middle_dot(self):
        for text in (CSS, JS, HTML[HTML.index('class="cover"'):HTML.index('<main>')]):
            self.assertNotRegex(text, '[\u00b7\u318d\u30fb\u2027]')


LOGIC = """
const fs = require('fs'), vm = require('vm');
const ctx = { window: {}, document: { getElementById: () => null, querySelector: () => null } };
ctx.window.window = ctx.window;
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), Object.assign(ctx, ctx.window, { window: ctx }));
const C = ctx.Cover;
const prelim = prev => ({ last_ym: '2026-11', decomp: { last: '2026-10' }, prelim: { ym: '2026-11', released: '2026-12-01', url: 'release',
  groups: [{ id: '화장품', usd: 120, yoy: 0.5, prev: prev.map(v => ({ released: '2026-12-01', url: 'release', ...v })), countries: [{ n: '중국', usd: 10, yoy: 0.1 }, { n: '미국', usd: 30, yoy: 1 }], span: '1~25일' }] } });
const flow = (o) => ({ id: 'a', kind: 'sigungu', group: 'skin', regions: ['경기:화성시'], label: '기초 — 화성시', usd: Array(15).fill(10), cover: 1.2, cover_q: ['2025Q4', '2026Q3'], ...o });
const stock = (c, f, mc) => ({ c, n: c, mc, main: f.id, flows: [f] });
const d = { stocks: [stock('가', flow({}), 2), stock('나', flow({ id: 'c-all', excluded: ['미용기기'], cosmetic: flow({ usd: Array(15).fill(7), parts: ['기초'] }) }), 3),
  stock('다', flow({ group: 'device' }), 1), stock('라', flow({ usd: [...Array(12).fill(10), 10, null, 10], regions: ['서울:중구'] }), 0)] };
const f = C.firms(d);
console.log(JSON.stringify({
  order: C.latest(prelim([{ ym: '2026-09', usd: 50 }, { ym: '2026-10', usd: 100 }])).mom,
  stale: C.latest(prelim([{ ym: '2026-10', usd: 100, url: 'older' }])).mom,
  absent: C.column({ names: ['a', 'b'], values: { a: [null], b: [5] } }, 0),
  dropped: C.column({ required: ['a', 'b'], names: ['b'], values: { b: [5] } }, 0),
  noPrev: C.latest(prelim([{ ym: '2026-09', usd: 50 }])).mom,
  place: C.places(prelim([])).top[0].n,
  prev: [C.prevYm('2026-01'), C.prevYm('2026-11')],
  gap: C.total([1, null, 2]),
  rows: f.rows.map(r => [r.n, r.value, r.yoy, r.shared.length]), mixed: f.mixed.map(m => m.n), label: f.rows[0].label,
}));
"""


@unittest.skipUnless(shutil.which('node'), 'node 없음')
class CoverLogicTest(unittest.TestCase):
    def test_numbers(self):
        out = subprocess.run(['node', '-e', LOGIC, str(ROOT / 'public' / 'js' / 'cover.js')], capture_output=True, text=True, check=True)
        r = json.loads(out.stdout)
        self.assertAlmostEqual(r['order'], 0.2)                      # 목록 순서와 무관하게 바로 앞 달
        for key in ('stale', 'absent', 'dropped', 'noPrev'):
            self.assertIsNone(r[key], key)                               # 바로 앞 달이 없으면 전월비 없음
        self.assertEqual(r['place'], '미국')
        self.assertEqual(r['prev'], ['2025-12', '2026-10'])
        self.assertIsNone(r['gap'])
        self.assertEqual(r['mixed'], ['다'])                          # 화장품 아닌 흐름은 순위에서 분리
        self.assertEqual([x[0] for x in r['rows']], ['나', '가', '라'])
        self.assertEqual(r['rows'][0][1], 7)                          # 혼합 흐름은 화장품만 다시 더한 값
        self.assertEqual(r['rows'][0][3], 1)                          # 같은 시군구를 쓰는 회사 수
        self.assertIsNone(r['rows'][2][2])                            # 빈 달이 끼면 3개월 전년비 없음
        self.assertEqual(r['label'], '회사 흐름 화장품 합: 기초')


class MixedPartTest(unittest.TestCase):
    def test_cosmetics_are_added_again_without_devices(self):
        t = SimpleNamespace(months=['a', 'b'], groups={'skin': {'label': '기초·메이크업'}, 'device': {'label': '미용기기'}})
        ch = [{'group': 'skin', 'usd': [1, None], 'regions': ['서울:송파구']}, {'group': 'device', 'usd': [5, 5], 'regions': ['서울:송파구']}]
        with mock.patch.object(build_consumer, 'flow_stats', lambda t, usd, fx, q: {'usd': usd, 'exp_q': {}}):
            out = build_consumer.mixed_part(t, ch, {}, {})
        self.assertEqual(out['excluded'], ['미용기기'])
        self.assertEqual(out['cosmetic']['usd'], [1, None])           # 빈 달은 빈 채로
        self.assertEqual(out['cosmetic']['regions'], ['서울:송파구'])


class NoPhotoCoverTest(unittest.TestCase):
    def test_rank_replaces_photo(self):
        css = (ROOT / 'public' / 'css' / 'cover.css').read_text(encoding='utf-8')
        self.assertIn('.cover-rank { display: none; }', css)               # 사진이 있으면 순위 목록은 감춘다
        self.assertIn('.cover.no-shot .cover-rank { display: block; }', css)
        self.assertGreater(css.index('.cover.no-shot::after'), css.index('.cover::after'))   # 뒤에 있어야 이긴다
        for part in ("get('cover') !== 'text'", 'cover-rank', 'cover-total'):
            self.assertIn(part, JS)
        rank = css[css.index('.cover-rank p'):]
        self.assertNotIn('animation', rank)                                # 순위와 막대는 움직이지 않는다
        self.assertNotIn('transition', rank)


if __name__ == '__main__':
    unittest.main()
