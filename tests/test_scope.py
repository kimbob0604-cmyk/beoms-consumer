import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import scope


class Scope(unittest.TestCase):
    def test_watch_drops_dental_tables_only(self):
        w = {'unit': 'x', 'cats': [{'name': '톡신'}, {'name': '임플란트'}, {'name': '치과 영상장비'}]}
        self.assertEqual([c['name'] for c in scope.watch(w)['cats']], ['톡신'])
        self.assertEqual(scope.watch(w)['unit'], 'x')

    def test_med_keeps_the_total(self):
        m = {'cats': [{'cat': '피부과', 'v': [5, 6]}, {'cat': '치과', 'v': [1, None]}, {'cat': '안과', 'v': [2, 3]}]}
        out = scope.med(m)['cats']
        self.assertEqual([c['cat'] for c in out], ['피부과', '그 밖 진료'])
        self.assertEqual(out[1]['v'], [3, None])
        self.assertIsNone(scope.med(None))

    def test_news_drops_dental_titles_and_orphans(self):
        items = [{'t': '덴티움 다낭 심포지엄', 'cs': ['145720'], 'ks': []},
                 {'t': '척추 관련 수출탑', 'cs': ['145720'], 'ks': []},
                 {'t': '라면 수출 최대', 'cs': [], 'ks': ['라면 수출']}]
        self.assertEqual([i['t'] for i in scope.news(items, {'003230': '삼양식품'})], ['라면 수출 최대'])


if __name__ == '__main__':
    unittest.main()
