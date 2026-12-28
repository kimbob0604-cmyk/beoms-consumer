"""전 탭 공통 테마(css/theme.css) — 연결 순서와 글자 대비를 지킨다.

화장품 탭 디자인을 전 탭으로 넓힐 때 가장 쉽게 깨지는 것은 둘이다.
한 탭만 theme.css 를 안 읽는 것, 그리고 흐린 글자가 배경에 묻히는 것.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = ['index.html', 'beauty.html', 'export.html', 'demand.html', 'industry.html', 'stocks.html', 'calls.html']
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


def _linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _oklab(hex_color):
    r, g, b = [_linear(int(hex_color[i:i + 2], 16) / 255) for i in (1, 3, 5)]
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def mix_oklab(a, b, share):
    """CSS color-mix(in oklab, a share, b) 를 #rrggbb 로"""
    L, A, B = [x * share + y * (1 - share) for x, y in zip(_oklab(a), _oklab(b))]
    l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3
    m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3
    s = (L - 0.0894841775 * A - 1.2914855480 * B) ** 3
    rgb = (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
           -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
           -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
    out = [12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in (min(1, max(0, c)) for c in rgb)]
    return '#' + ''.join(f'{round(c * 255):02x}' for c in out)


def over(top, alpha, bottom):
    """top 을 alpha 만큼 bottom 위에 얹은 색"""
    return '#' + ''.join(f'{round(int(top[i:i + 2], 16) * alpha + int(bottom[i:i + 2], 16) * (1 - alpha)):02x}' for i in (1, 3, 5))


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

    def test_deep_field_text_is_readable_on_every_product_tone(self):
        """깊은 색면(--field-deep) 위 글자는 늘 --on-deep 이다. 글자 자리에는 빛이 두 할까지만 비친다(.stage 의 --veil).
        제품 색이 아주 밝아도 그 자리에서 읽혀야 한다"""
        root = re.search(r':root\s*\{([^}]*)\}', CSS).group(1)
        t = tokens(':root')
        share = int(re.search(r'--deep-mix:\s*(\d+)%', root).group(1)) / 100
        self.assertIn('--field-deep: color-mix(in oklab, var(--field) var(--deep-mix), var(--ink))', root)
        self.assertRegex(CSS, r'linear-gradient\(90deg, var\(--field-deep\) var\(--veil, \d+%\), transparent')
        tones = [x['tone'] for x in json.loads((ROOT / 'beauty_products.json').read_text(encoding='utf-8'))['items']]
        pages = [re.search(r'--field:(#[0-9a-f]{6})', (ROOT / 'public' / n).read_text(encoding='utf-8')).group(1) for n in PAGES]
        for tone in tones + pages:
            deep = mix_oklab(tone, t['--ink'], share)
            self.assertGreaterEqual(contrast(t['--on-deep'], deep), 7, f'{tone} -> {deep}')
            self.assertGreaterEqual(contrast(t['--on-deep'], over(tone, 0.2, deep)), 4.5, f'{tone} 빛 두 할')


if __name__ == '__main__':
    unittest.main()
