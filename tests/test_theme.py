"""전 탭 공통 테마(css/theme.css) — 연결 순서와 글자 대비를 지킨다.

화장품 탭 디자인을 전 탭으로 넓힐 때 가장 쉽게 깨지는 것은 둘이다.
한 탭만 theme.css 를 안 읽는 것, 그리고 흐린 글자가 배경에 묻히는 것.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = ['index.html', 'beauty.html', 'export.html', 'demand.html', 'stocks.html', 'calls.html']
CSS = (ROOT / 'public' / 'css' / 'theme.css').read_text(encoding='utf-8')


def tokens(selector):
    m = re.search(re.escape(selector) + r'\s*\{([^}]*)\}', CSS)
    assert m, selector
    return dict(re.findall(r'(--[\w-]+):\s*(#[0-9a-fA-F]{6})', m.group(1)))


def luminance(hex_color):
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def contrast(fg, bg):
    lo, hi = sorted((luminance(fg), luminance(bg)))
    return (hi + 0.05) / (lo + 0.05)


class ThemeLinkTest(unittest.TestCase):
    def test_every_tab_loads_theme_after_ui(self):
        for name in PAGES:
            html = (ROOT / 'public' / name).read_text(encoding='utf-8')
            self.assertIn('css/theme.css', html, name)
            self.assertLess(html.index('css/ui.css'), html.index('css/theme.css'), name)
            if 'css/beauty.css' in html:  # 화장품 고유 규칙이 공통 테마를 덮어야 한다
                self.assertLess(html.index('css/theme.css'), html.index('css/beauty.css'), name)
            self.assertIn('pretendard', html, name)
            self.assertNotIn('fonts.googleapis', html, name)  # 글꼴은 Pretendard 하나
            self.assertIn('--field:#', html, name)  # 탭마다 제품 색 한 칸
            self.assertEqual(html.count('aria-current="page"'), 1, name)

    def test_publish_ships_theme(self):
        publish = (ROOT / 'publish.py').read_text(encoding='utf-8')
        self.assertIn("'css/theme.css'", publish)


class ThemeContrastTest(unittest.TestCase):
    def test_text_colors_meet_wcag_aa(self):
        for selector in (':root', ':root[data-theme="dark"]'):
            t = tokens(selector)
            for fg in ('--text', '--sub', '--muted', '--up', '--down', '--accent', '--plum'):
                for bg in ('--bg', '--card'):
                    self.assertGreaterEqual(
                        contrast(t[fg], t[bg]), 4.5,
                        f'{selector} {fg} {t[fg]} on {bg} {t[bg]}')

    def test_field_text_is_readable_on_every_product_tone(self):
        """색면 위 글자는 늘 먹색이다. 새 제품 색이 너무 어두우면 여기서 걸린다"""
        ink = tokens(':root')['--on-field']
        tones = [x['tone'] for x in json.loads((ROOT / 'beauty_products.json').read_text(encoding='utf-8'))['items']]
        pages = [re.search(r'--field:(#[0-9a-f]{6})', (ROOT / 'public' / n).read_text(encoding='utf-8')).group(1) for n in PAGES]
        pans = re.findall(r'--pan: (#[0-9a-f]{6})', (ROOT / 'public' / 'css' / 'home.css').read_text(encoding='utf-8'))
        self.assertEqual(len(pans), 5)
        for tone in tones + pages + pans:
            self.assertGreaterEqual(contrast(ink, tone), 4.5, tone)


if __name__ == '__main__':
    unittest.main()
