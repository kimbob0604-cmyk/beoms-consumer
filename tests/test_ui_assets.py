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


if __name__ == '__main__':
    unittest.main(verbosity=1)
