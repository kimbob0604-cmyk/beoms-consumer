"""rank_history.py: 채널별 순위를 받은 날마다 한 벌씩 쌓고 지난번과 견준다."""

import sqlite3
import unittest

import rank_history as rh

OWNERS = [('에이피알', ['medicube', '메디큐브']), ('아모레퍼시픽', ['laneige'])]


def rankings(stamp, names, channel='amazon_us', extra=None):
    items = [{'channel': channel, 'category': 'beauty', 'rank': i + 1, 'product_name': n, 'brand': None} for i, n in enumerate(names)]
    return {'sections': [{'id': 'amazon', 'channels': [{'channel': channel, 'label': '아마존 미국', 'last_success_at': stamp, 'items': items}] + (extra or [])}]}


class Record(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(':memory:')

    def test_day_is_the_channel_success_day_in_kst(self):
        self.assertEqual(rh.day_of('2026-12-28T12:33:02+09:00'), '2026-12-28')
        self.assertEqual(rh.day_of('2026-12-27T16:00:00+00:00'), '2026-12-28')
        self.assertIsNone(rh.day_of(None))
        self.assertIsNone(rh.day_of('어제'))

    def test_same_day_replaces_and_stale_channel_adds_no_day(self):
        rh.record(self.con, rankings('2026-12-27T08:00:00+09:00', ['A', 'B', 'C']), OWNERS)
        rh.record(self.con, rankings('2026-12-28T08:00:00+09:00', ['A', 'B', 'C']), OWNERS)
        rh.record(self.con, rankings('2026-12-28T15:00:00+09:00', ['B', 'A']), OWNERS)      # 같은 날 다시: 갈아 끼운다
        rh.record(self.con, rankings('2026-12-28T15:00:00+09:00', ['B', 'A']), OWNERS)      # 못 받아 이전 값 그대로: 새 날 없음
        rows = self.con.execute('SELECT day, rank, product FROM rank_day ORDER BY day, rank').fetchall()
        self.assertEqual(rows, [('2026-12-27', 1, 'A'), ('2026-12-27', 2, 'B'), ('2026-12-27', 3, 'C'), ('2026-12-28', 1, 'B'), ('2026-12-28', 2, 'A')])

    def test_rows_without_rank_or_success_time_are_skipped(self):
        tiktok = {'channel': 'tiktok_us', 'last_success_at': '2026-12-28T08:00:00+09:00',
                  'items': [{'rank': None, 'product_name': '#tag', 'category': 'x'}]}
        never = {'channel': 'amazon_kr', 'last_success_at': None, 'items': []}
        done = rh.record(self.con, rankings('2026-12-28T08:00:00+09:00', ['A'], extra=[tiktok, never]), OWNERS)
        self.assertEqual(done, {'amazon_us': 1})

    def test_moves_against_previous_day(self):
        rh.record(self.con, rankings('2026-12-26T08:00:00+09:00', ['medicube Pad', 'X', 'Y']), OWNERS)
        rh.record(self.con, rankings('2026-12-27T08:00:00+09:00', ['X', 'medicube Pad', 'Y']), OWNERS)
        rh.record(self.con, rankings('2026-12-28T08:00:00+09:00', ['Medicube  pad', 'LANEIGE Lip', 'X']), OWNERS)
        ch = rh.moves(self.con, {'amazon_us': '아마존 미국'})['channels'][0]
        self.assertEqual((ch['day'], ch['prev_day'], ch['days'], ch['rows'], ch['label']), ('2026-12-28', '2026-12-27', 3, 3, '아마존 미국'))
        first, second, third = ch['items']
        self.assertEqual((first['prev'], first['new'], first['days'], first['company']), (2, False, 3, '에이피알'))   # 대소문자, 공백이 달라도 같은 제품
        self.assertEqual((second['prev'], second['new'], second['days'], second['company']), (None, True, 1, '아모레퍼시픽'))
        self.assertEqual((third['prev'], third['company']), (1, None))
        series = {f['company']: f['series'] for f in ch['firms']}
        self.assertEqual(series['에이피알'], [['2026-12-26', 1, 1], ['2026-12-27', 2, 1], ['2026-12-28', 1, 1]])
        self.assertEqual(series['아모레퍼시픽'], [['2026-12-28', 2, 1]])

    def test_first_day_has_nothing_to_compare(self):
        rh.record(self.con, rankings('2026-12-28T08:00:00+09:00', ['A', 'B']), OWNERS)
        ch = rh.moves(self.con)['channels'][0]
        self.assertIsNone(ch['prev_day'])
        self.assertEqual([(x['prev'], x['new']) for x in ch['items']], [(None, False), (None, False)])


if __name__ == '__main__':
    unittest.main()
