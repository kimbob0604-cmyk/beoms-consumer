"""화면이 부르는 css·js 와 데이터 파일이 배포 목록(publish.py·lock.js)에 있는지. 빠지면 공개판 화면이 깨진다."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import publish  # noqa: E402


class AssetTest(unittest.TestCase):
    def test_every_page_asset_is_published(self):
        listed = set(publish.OWN_ASSETS) | set(publish.DASH_ASSETS)
        for page in (ROOT / 'public').glob('*.html'):
            used = set(re.findall(r'(?:src|href)="((?:js|css)/[^"?]+)"', page.read_text(encoding='utf-8')))
            self.assertEqual(used - listed, set(), page.name)

    def test_ratios_is_published_encrypted_and_unlocked(self):
        self.assertIn('ratios.json', publish.FILES.values())
        lock = (ROOT / 'public' / 'js' / 'lock.js').read_text(encoding='utf-8')
        own = re.search(r'const OWN = new Set\(\[(.*?)\]\)', lock).group(1)
        for name in publish.FILES.values():
            self.assertIn(f"'{name}'", own, name)

    def test_ui_does_not_reuse_click_attributes(self):
        """본판은 main 안의 data-s·data-g·data-f 를 '종목·품목 열기' 클릭으로 읽는다 — 상태 띠가 쓰면 '다시 받기'가 다른 탭으로 샌다"""
        js = (ROOT / 'public' / 'js' / 'ui.js').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'dataset\.(s|g|f|k)\b|data-(s|g|f|k)\b', js), [])

    def test_design_sample_shares_the_same_ui(self):
        for name, sub in (('ui.js', 'js'), ('ui.css', 'css')):
            self.assertEqual((ROOT / 'design' / name).resolve(), (ROOT / 'public' / sub / name).resolve())

    def test_no_middle_dot_in_page_sources(self):
        """화면 파일에 가운데점을 쓰지 않는다. 자료에서 오는 것은 dots.js 가 쉼표로 바꾼다.
        consumer.js 는 옛 문구가 많아 dots.js 에 맡긴다"""
        pub = ROOT / 'public'
        for f in [*pub.glob('*.html'), *pub.glob('css/*.css'), *pub.glob('js/*.js')]:
            if f.name != 'consumer.js':
                self.assertNotRegex(f.read_text(encoding='utf-8'), '[\u00B7\u318D\u30FB\u2027]', f.name)
        for page in pub.glob('*.html'):
            order = re.findall(r'src="js/([a-z]+)\.js"', page.read_text(encoding='utf-8'))
            self.assertLess(order.index('dots'), order.index('util'), page.name)


if __name__ == '__main__':
    unittest.main(verbosity=1)
