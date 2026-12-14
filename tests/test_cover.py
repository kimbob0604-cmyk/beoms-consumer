"""수출 탭 표지(docs/design-plan.md 13절)의 약속: 문장, 숫자 칸, 자료 순서, 움직임의 범위."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / 'public' / 'export.html').read_text(encoding='utf-8')
CSS = (ROOT / 'public' / 'css' / 'cover.css').read_text(encoding='utf-8')
JS = (ROOT / 'public' / 'js' / 'cover.js').read_text(encoding='utf-8')


class CoverTest(unittest.TestCase):
    def test_first_beat(self):
        for part in ('class="cover"', '어느 나라가 더 사는가', 'id="cover-num"', '자료로 바로',
                     'data-cut="메디큐브 PDRN 핑크 펩타이드 세럼"'):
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


if __name__ == '__main__':
    unittest.main()
