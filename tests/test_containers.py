"""상표 없는 용기 그림: 사진 없는 회사에만 붙고, 그림 파일이 있고, 화면과 배포가 그 그림을 안다."""
import json
import tempfile
import unittest
from pathlib import Path

import build_beauty as B

ROOT = Path(__file__).resolve().parents[1]
PUB = ROOT / 'public'
KINDS = ('dropper', 'pump', 'tube', 'jar', 'compact', 'carton', 'lip', 'pouch')


class GenericProductsTest(unittest.TestCase):
    FIRMS = [{'c': '1', 'n': '원료사', 'stage': '원료/소재'}, {'c': '2', 'n': '용기사', 'stage': '용기/부자재'},
             {'c': '3', 'n': '제조사 가', 'stage': 'ODM/OEM'}, {'c': '4', 'n': '제조사 나', 'stage': 'ODM/OEM'},
             {'c': '5', 'n': '브랜드사', 'stage': '브랜드'}, {'c': '6', 'n': '유통사', 'stage': '유통/플랫폼'}]

    def test_only_firms_without_a_photo(self):
        out = B.generic_products(self.FIRMS, {'5'})
        self.assertEqual([p['c'] for p in out], ['1', '2', '3', '4', '6'])

    def test_marked_and_never_passed_off_as_a_product(self):
        for p in B.generic_products(self.FIRMS, set()):
            self.assertTrue(p['generic'])
            self.assertIsNone(p['site'])                     # 공식몰 링크가 없다
            self.assertIn('상표 없는 그림', p['product'])
            self.assertTrue(p['img'].startswith('assets/containers/'))

    def test_same_stage_takes_turns(self):
        out = {p['c']: p['img'] for p in B.generic_products(self.FIRMS, set())}
        self.assertNotEqual(out['3'], out['4'])

    def test_every_stage_is_covered_and_points_at_a_file(self):
        self.assertEqual(set(B.GENERIC), set(B.STAGES))
        for kinds, tone, _ in B.GENERIC.values():
            self.assertRegex(tone, r'^#[0-9a-f]{6}$')
            for k in kinds:
                self.assertTrue((PUB / 'assets' / 'containers' / f'{k}.webp').exists(), k)

    def test_products_appends_generics_after_real_photos(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'p.json'
            path.write_text(json.dumps({'items': [{'company': '브랜드사', 'brand': 'B', 'product': 'P', 'img': 'https://example.com/a.jpg', 'site': 'https://example.com'}]}), encoding='utf-8')
            out = B.products(self.FIRMS, path)
        self.assertFalse(out[0].get('generic'))
        self.assertEqual(sum(1 for p in out if p.get('generic')), 5)


class ByFirm(unittest.TestCase):
    def test_firm_table_overrides_the_stage_drawing(self):
        firms = [{'c': '1', 'n': '씨앤씨인터내셔널', 'stage': 'ODM/OEM'}, {'c': '2', 'n': '제닉', 'stage': 'ODM/OEM'},
                 {'c': '3', 'n': '에스엠씨지', 'stage': '용기/부자재'}, {'c': '4', 'n': '이름 없는 회사', 'stage': 'ODM/OEM'}]
        out = {p['brand']: p for p in B.generic_products(firms, set())}
        self.assertTrue(out['씨앤씨인터내셔널']['img'].endswith('lip.webp'))          # 립 색조 ODM 에 튜브가 붙지 않는다
        self.assertTrue(out['제닉']['img'].endswith('pouch.webp'))
        self.assertTrue(out['에스엠씨지']['img'].endswith('jar.webp'))
        self.assertIn('상표 없는 그림', out['제닉']['product'])
        self.assertRegex(out['이름 없는 회사']['img'], r'(tube|jar)\.webp$')
        for kind, _ in B.GENERIC_BY_FIRM.values():
            self.assertIn(kind, KINDS)


class AssetsTest(unittest.TestCase):
    def test_small_webp_files(self):
        files = sorted(p.name for p in (PUB / 'assets' / 'containers').iterdir())
        self.assertEqual(files, sorted(f'{k}.webp' for k in KINDS))
        total = sum((PUB / 'assets' / 'containers' / f).stat().st_size for f in files)
        self.assertLessEqual(total, 200 * 1024)
        for f in files:
            head = (PUB / 'assets' / 'containers' / f).read_bytes()[:16]
            self.assertEqual(head[:4] + head[8:12], b'RIFFWEBP')

    def test_page_and_publish_know_the_drawings(self):
        stage = (PUB / 'js' / 'stage.js').read_text(encoding='utf-8')
        self.assertIn('p.generic', stage)
        self.assertIn('is-generic', stage)
        home = (PUB / 'js' / 'home.js').read_text(encoding='utf-8')
        self.assertIn("p.site ? `<a", home)                  # 공식몰이 없으면 링크를 그리지 않는다
        self.assertIn('실제 제품이 아닙니다', home)
        self.assertIn("'containers'", (ROOT / 'publish.py').read_text(encoding='utf-8'))

    def test_script_draws_no_text_or_logo(self):
        src = (ROOT / 'make_containers.py').read_text(encoding='utf-8')
        for word in ('text_add', 'FONT', 'image_add', 'ShaderNodeTexImage'):
            self.assertNotIn(word, src)


if __name__ == '__main__':
    unittest.main()
