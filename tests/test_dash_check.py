"""배포 전 검사: 범스보드 util.js 의 U.timeLabel 이 서울 시각 고정이 아니면 아무것도 쓰거나 올리지 않는다."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import publish  # noqa: E402

FIXED = '''const U = (() => {
  return {
    timeLabel(ts) {
      const s = String(ts), zoned = /Z$/.test(s);
      const t = new Date(Date.parse(s) + (zoned ? 9 * 36e5 : 0));
      return `${t.getUTCMonth() + 1}/${t.getUTCDate()} ${t.getUTCHours()}:${t.getUTCMinutes()}`;
    },
  };
})();
'''
OLD = '''const U = (() => {
  return {
    timeLabel(ts) {
      const t = new Date(ts);
      return `${t.getMonth() + 1}/${t.getDate()} ${t.getHours()}:${t.getMinutes()}`;
    },
  };
})();
'''


class DeployCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.util = self.tmp / 'public' / 'js' / 'util.js'
        self.util.parent.mkdir(parents=True)

    def write(self, js):
        self.util.write_text(js, encoding='utf-8')
        return self.util

    def assert_stops(self, path, why):
        with self.assertRaises(SystemExit) as e:
            publish.check_util_js(path)
        msg = str(e.exception.code)
        for part in ('배포 중단', str(path), why):
            self.assertIn(part, msg)

    def test_fixed_passes(self):
        self.assertIsNone(publish.check_util_js(self.write(FIXED)))

    def test_old_time_label_fails(self):
        self.assert_stops(self.write(OLD), '서울(UTC+9) 고정 코드가 없다')

    def test_missing_file_fails(self):
        self.assert_stops(self.util, '파일이 없다')

    def test_no_function_fails(self):
        self.assert_stops(self.write('const U = { eok: v => v };\n'), '함수를 하나로 찾지 못했다')

    def test_strings_outside_time_label_do_not_count(self):
        elsewhere = OLD.replace('  return {\n', '  const seoul = t => new Date(t + 9 * 36e5).getUTCHours();\n  return {\n')
        self.assert_stops(self.write(elsewhere), '고정 코드가 없다')

    def test_commented_out_code_does_not_count(self):
        commented = OLD.replace('      const t = new Date(ts);\n',
                                '      // zoned ? 9 * 36e5 : 0; t.getUTCHours()\n      /* 9 * 36e5 t.getUTCHours() */\n      const t = new Date(ts);\n')
        self.assert_stops(self.write(commented), '고정 코드가 없다')

    def test_local_getter_left_in_fails(self):
        half = FIXED.replace('${t.getUTCMinutes()}', '${t.getMinutes()}')
        self.assert_stops(self.write(half), '보는 사람의 시간대')

    def test_second_definition_fails(self):
        self.assert_stops(self.write(FIXED + OLD), '함수를 하나로 찾지 못했다')

    def test_dashboard_util_js_now_passes(self):
        self.assertIsNone(publish.check_util_js())

    def test_stage_writes_nothing_when_old(self):
        self.write(OLD)
        out = self.tmp / 'out'
        with mock.patch.object(publish.dash, 'DASH_PUBLIC', self.tmp / 'public'), self.assertRaises(SystemExit):
            publish.stage(out, 'test-only')
        self.assertFalse(out.exists())

    def test_publish_keeps_repo_and_never_calls_git_when_old(self):
        self.write(OLD)
        repo = self.tmp / 'repo'
        repo.mkdir()
        (repo / 'index.html').write_text('앞서 올린 판', encoding='utf-8')
        with mock.patch.object(publish.dash, 'DASH_PUBLIC', self.tmp / 'public'), mock.patch.object(publish, 'REPO', repo), \
                mock.patch.object(publish.subprocess, 'run') as run, self.assertRaises(SystemExit):
            publish._publish('test-only')
        run.assert_not_called()
        self.assertEqual([p.name for p in repo.iterdir()], ['index.html'])

    def test_stage_option_keeps_previous_output_when_old(self):
        self.write(OLD)
        out = self.tmp / 'out'
        out.mkdir()
        (out / 'keep.txt').write_text('x', encoding='utf-8')
        with mock.patch.object(publish.dash, 'DASH_PUBLIC', self.tmp / 'public'), \
                mock.patch.object(publish, 'password', return_value='test-only'), \
                mock.patch.object(publish.sys, 'argv', ['publish.py', '--stage', str(out)]), self.assertRaises(SystemExit):
            publish.main()
        self.assertTrue((out / 'keep.txt').exists())


if __name__ == '__main__':
    unittest.main()
