"""정리 시각은 보는 사람의 시간대와 상관없이 서울 시각: public/js/ui.js 가 U.timeLabel 을 바꾼 것을 시간대별 노드로 돌려 본다."""
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZONES = ['Asia/Seoul', 'America/Los_Angeles', 'UTC']
PAGES = ['index.html', 'beauty.html', 'export.html', 'demand.html', 'stocks.html', 'calls.html']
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
        js = (ROOT / 'public' / 'js' / 'ui.js').read_text(encoding='utf-8')
        code = ('globalThis.window = globalThis; globalThis.addEventListener = () => {};\n'
                'globalThis.MutationObserver = class { observe() {} };\n'     # ui.js 가 실릴 때 쓰는 화면 객체만 흉내낸다
                'globalThis.document = { addEventListener() {}, documentElement: {}, body: { appendChild() {} },'
                ' createElement: () => ({ setAttribute() {} }), querySelectorAll: () => [] };\n'
                "const U = { timeLabel: () => '바뀌지 않음' };\n"
                f'{js}\nconsole.log(JSON.stringify({{ zone: Intl.DateTimeFormat().resolvedOptions().timeZone, '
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

    def test_every_page_loads_override_between_util_and_screen_script(self):
        for page in PAGES:
            with self.subTest(page=page):
                src = re.findall(r'src="js/([\w-]+)\.js"', (ROOT / 'public' / page).read_text(encoding='utf-8'))
                screen = [i for i, n in enumerate(src) if n in ('beauty', 'consumer', 'home')]
                self.assertTrue(screen)
                self.assertLess(src.index('util'), src.index('ui'))
                self.assertLess(src.index('ui'), min(screen))


if __name__ == '__main__':
    unittest.main()
