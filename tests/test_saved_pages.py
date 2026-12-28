import json
import tempfile
import unittest
from pathlib import Path

import saved_pages as sp


def page(url='https://a.test/rank', text='', at='2026-12-28T00:00:00.000Z'):
    return json.dumps({'v': 1, 'url': url, 'title': 'T', 'saved_at': at, 'text': text}, ensure_ascii=False)


class SavedPages(unittest.TestCase):
    def setUp(self):
        self.words = sp.load_words()

    def test_count_uses_word_edges_for_english_only(self):
        got = sp.count('PDRN serum, Anua 아누아 pdrn. mistake VTX 리들샷 d’Alba', self.words)
        self.assertEqual(got['PDRN'], 2)
        self.assertEqual(got['아누아'], 2)
        self.assertEqual(got['VT'], 1)
        self.assertEqual(got['달바'], 1)
        self.assertNotIn('미스트', got)

    def test_copied_image_text_is_not_counted_twice(self):
        button = '01\n아누아\nPDRN 세럼 30ml\n02\n메디힐\n마스크팩 10매'
        copied = '01PDRN 세럼 30ml\n아누아\nPDRN 세럼 30ml\n02마스크팩 10매\n메디힐\n마스크팩 10매'
        self.assertEqual(sp.count(button, self.words), sp.count(copied, self.words))

    def test_move_compare_and_skip_bad(self):
        with tempfile.TemporaryDirectory() as t:
            src, out = Path(t) / 'in', Path(t) / 'out'
            src.mkdir()
            (src / 'beomsave-a-1.json').write_text(page(text='PDRN', at='2026-12-21T01:00:00.000Z'), encoding='utf-8')
            sp.run(src, out, self.words)
            (src / 'beomsave-a-2.json').write_text(page(text='PDRN PDRN PDRN'), encoding='utf-8')
            (src / 'beomsave-bad.json').write_text('{"v": 1}', encoding='utf-8')
            report = sp.run(src, out, self.words)
            self.assertIn('PDRN 3 (+2)', report)
            self.assertIn('건너뜀 beomsave-bad.json', report)
            self.assertEqual([p.name for p in src.iterdir()], ['beomsave-bad.json'])
            self.assertEqual(len(list(out.glob('*/beomsave-*.json'))), 2)

    def test_clip_rejects_wrong_copy(self):
        ok = sp.clip_page('아누아 ' * 200, 'https://a.test/r?x=1#top', 'T')
        self.assertEqual(ok['url'], 'https://a.test/r?x=1')
        for text, url in (('짧음', 'https://a.test/'), ('javascript:' + 'x' * 900, 'https://a.test/'), ('가' * 900, 'file:///x.html')):
            with self.assertRaises(SystemExit):
                sp.clip_page(text, url, 'T')


if __name__ == '__main__':
    unittest.main()
