import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

import collect_beauty_daily as b


class Stats(unittest.TestCase):
    def test_changes(self):
        s = b.stats([10.0] * 364 + [20.0] * 7)
        self.assertAlmostEqual(s['wow'], 1.0)
        self.assertAlmostEqual(s['yoy'], 1.0)

    def test_big_move(self):
        base = [10 + (i // 7 % 2) for i in range(700)]
        self.assertGreater(b.stats(base + [30.0] * 7)['z'], 2)

    def test_short_or_zero(self):
        self.assertEqual(b.stats([1.0] * 5), {'avg7': None, 'wow': None, 'yoy': None, 'z': None})
        self.assertIsNone(b.stats([0.0] * 30)['wow'])

    def test_relative(self):
        it = [{'src': 'naver', 'key': 'x', 'wow': w, 'yoy': None} for w in (-.3, -.2, -.1, 0, .1)] + [{'src': 'wiki', 'key': 'x', 'wow': 1, 'yoy': 1}]
        b.relative(it)
        self.assertEqual([i['rel'] for i in it], [-.2, -.1, 0, .1, .2, None])
        self.assertIsNone(it[0]['yoy_rel'])

    def test_relative_shop_uses_market(self):
        it = [{'src': 'shop', 'key': b.MARKET, 'wow': -.1, 'yoy': -.2}, {'src': 'shop', 'key': 'a', 'wow': .1, 'yoy': None}]
        b.relative(it)
        self.assertEqual([(i['rel'], i['yoy_rel']) for i in it], [(None, None), (.2, None)])

    def test_fill(self):
        days, v = b.fill({'2026-01-01': 3, '2026-01-03': 5}, date(2026, 1, 1), date(2026, 1, 3))
        self.assertEqual((days[1], v), ('2026-01-02', [3.0, 0.0, 5.0]))

    def test_rescaled_series_replaced(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'x.db'
            r = {'src': 'naver', 'code': '1', 'key': 'a', 'days': ['2026-01-01', '2026-01-02'], 'vals': [50, 100], 'avg7': None, 'wow': None, 'yoy': None, 'z': None, 'at': ''}
            b.save([r], p)
            b.save([{**r, 'days': ['2026-01-02', '2026-01-03'], 'vals': [40, 100]}], p)
            c = sqlite3.connect(p)
            self.assertEqual(c.execute('SELECT d, v FROM series ORDER BY d').fetchall(), [('2026-01-02', 40.0), ('2026-01-03', 100.0)])
            self.assertEqual(c.execute('SELECT COUNT(*) FROM snap').fetchone()[0], 2)
            c.close()


if __name__ == '__main__':
    unittest.main()
