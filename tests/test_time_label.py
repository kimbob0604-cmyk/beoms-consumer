"""정리 시각은 보는 사람의 시간대와 상관없이 서울 시각: 이 사이트가 실어 나르는 범스보드 util.js 의 U.timeLabel 을 시간대별 노드로 돌려 본다."""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import dash  # noqa: E402  (배포본과 로컬 화면이 쓰는 util.js 가 있는 곳)
ZONES = ['Asia/Seoul', 'America/Los_Angeles', 'UTC']
PAGES = ['index.html', 'beauty.html', 'export.html', 'demand.html', 'industry.html', 'stocks.html', 'calls.html']
CASES = [
    ('2026-12-17T02:10:19+09:00', '12/17(목) 02:10'),
    ('2026-12-16T17:10:19Z', '12/17(목) 02:10'),
    ('2026-12-16T09:10:19-08:00', '12/17(목) 02:10'),
    ('2026-12-17T02:10:19', '12/17(목) 02:10'),          # 표기 없는 예전 값은 한국 벽시계
    ('2026-12-17 02:10:19', '12/17(목) 02:10'),
    ('2026-12-31T23:30:00Z', '1/1(금) 08:30'),           # 해가 넘어간다
    ('2026-03-08T02:30:00', '3/8(일) 02:30'),            # 미국 서머타임에는 없는 시각
    ('', '–'),
    (None, '–'),
]


@unittest.skipUnless(shutil.which('node'), 'node 없음')
class SeoulTimeLabel(unittest.TestCase):
    def labels(self, zone):
        js = (dash.DASH_PUBLIC / 'js' / 'util.js').read_text(encoding='utf-8')
        body = js[js.index('    timeLabel(ts) {'):js.index('    // 억 단위 값')]   # 화면 객체 없이 이 함수만 돌린다
        code = ("const DOW = '일월화수목금토';\n"
                f'const U = {{\n{body}}};\n'
                'console.log(JSON.stringify({ zone: Intl.DateTimeFormat().resolvedOptions().timeZone, '
                f'out: {json.dumps([c for c, _ in CASES])}.map(t => U.timeLabel(t)) }}));')
        r = subprocess.run(['node', '-e', code], capture_output=True, text=True, check=True,
                           env={**os.environ, 'TZ': zone})
        return json.loads(r.stdout)

    def test_same_label_in_every_zone(self):
        for zone in ZONES:
            with self.subTest(zone=zone):
                r = self.labels(zone)
                self.assertEqual(r['zone'], zone)                 # TZ 가 실제로 먹었는지
                self.assertEqual(r['out'], [want for _, want in CASES])

    def test_every_page_loads_util_before_screen_script(self):
        for page in PAGES:
            with self.subTest(page=page):
                src = re.findall(r'src="js/([\w-]+)\.js"', (ROOT / 'public' / page).read_text(encoding='utf-8'))
                screen = [i for i, n in enumerate(src) if n in ('beauty', 'consumer', 'home')]
                self.assertTrue(screen)
                self.assertLess(src.index('util'), min(screen))

    def test_no_second_time_label_in_this_site(self):
        for f in (ROOT / 'public' / 'js').glob('*.js'):
            with self.subTest(file=f.name):
                self.assertNotRegex(f.read_text(encoding='utf-8'), r'\bU\.timeLabel\s*=[^=]')


if __name__ == '__main__':
    unittest.main()
