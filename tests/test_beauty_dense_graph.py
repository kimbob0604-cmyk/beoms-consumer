"""화장품 화면 그래프 촘촘화 검증. beauty.js 와 beauty.css 문자열 기준이다.

실행: python3 -m unittest tests.test_beauty_dense_graph -v
"""

import re
import unittest
from pathlib import Path

PUBLIC = Path(__file__).resolve().parents[1] / "public"
JS = (PUBLIC / "js" / "beauty.js").read_text(encoding="utf-8")
CSS = (PUBLIC / "css" / "beauty.css").read_text(encoding="utf-8")


def block(source, start, end):
    a = source.index(start)
    return source[a:source.index(end, a)]


HERO = block(JS, "function drawHero()", "function hbars(")
HBARS = block(JS, "function hbars(", "// ---------- 첫 화면")
CHAIN = block(JS, "function renderChain()", "// ---------- 회사 비교표")


class HeroDense(unittest.TestCase):
    def test_uses_all_months_with_36_cap(self):
        self.assertIn("Math.min(36, m.months.length)", HERO)
        self.assertNotIn("Math.min(24", HERO)

    def test_bars_are_square_with_072_slot_ratio(self):
        self.assertIn("BAR_RATIO = 0.72", JS)
        self.assertIn("slot * BAR_RATIO", HERO)
        self.assertIn("<rect class=", JS[JS.index("const rect"):JS.index("const rect") + 120])
        self.assertNotIn("q0,-", HERO)            # 둥근 모서리 경로 없음
        self.assertNotIn("rx=", HERO)

    def test_recent_three_months_are_marked_and_in_legend(self):
        self.assertIn("i >= n - 3 ? 'bar now' : 'bar'", HERO)
        self.assertIn("최근 3개월", JS)
        self.assertIn("월 수출", JS)
        self.assertIn("YoY(우)", JS)
        self.assertNotIn("1년 전 같은 달</span>", JS)
        self.assertIn("관세청", JS)                 # 출처 문구 그대로

    def test_yoy_line_from_same_monthly_values_with_right_axis(self):
        self.assertIn("m.usd[from + i - 12]", HERO)
        self.assertIn("(v / ago[i] - 1) * 100", HERO)
        self.assertIn("class=\"halo\"", HERO)
        self.assertIn("class=\"yoy\"", HERO)
        self.assertIn("yoy-tick", HERO)
        self.assertIn("x1=\"${W - R}\" x2=\"${W - R}\"", HERO)    # 오른쪽 축선
        self.assertIn("class=\"zero\"", HERO)                       # 0% 점선
        self.assertIn("pen = false", HERO)                          # 값 없는 구간에서 선 끊기

    def test_ticks_are_generated_by_nice_steps(self):
        self.assertIn("const niceTicks", JS)
        self.assertIn("steps = [1, 2, 5]", JS)
        self.assertIn("small ? 4 : 5, small ? 5 : 7", HERO)         # 왼쪽 5~7개(모바일 4~5개)
        self.assertIn("4, small ? 5 : 6", HERO)                     # 오른쪽 4~6개

    def test_x_labels_every_half_year_with_two_digit_month(self):
        self.assertIn("i -= 6", HERO)
        self.assertIn("const ymp", JS)
        self.assertIn("x.slice(5, 7)", JS)

    def test_no_grid_lines_only_axes(self):
        self.assertNotIn('class="grid"', HERO)
        self.assertEqual(HERO.count('class="axis"'), 3)             # 왼쪽, 아래, 오른쪽

    def test_tooltip_keeps_month_value_year_ago_yoy(self):
        tip = block(HERO, "tip.innerHTML", ";")
        for token in ("ym(m.months", "eokUsd(v)", "1년 전", "pct(v / a - 1)"):
            self.assertIn(token, tip)


class NiceTicksLogic(unittest.TestCase):
    """niceTicks 를 파이썬으로 옮겨 같은 규칙이 5~7개, 4~6개를 내는지 확인한다."""

    @staticmethod
    def nice(lo, hi, max_n, steps=(1, 2, 5)):
        import math
        span = max(hi - lo, 1e-9)
        p0 = math.floor(math.log10(span)) - 2
        for p in range(p0, p0 + 7):
            for k in steps:
                step = k * 10 ** p
                a = math.floor(lo / step + 1e-9) * step
                z = math.ceil(hi / step - 1e-9) * step
                n = round((z - a) / step) + 1
                if n <= max_n:
                    return a, z, n
        return None

    def test_left_axis_for_current_data(self):
        a, z, n = self.nice(0, 14.89, 7, (1, 2, 3, 4, 5))
        self.assertEqual((a, z), (0, 15))
        self.assertTrue(5 <= n <= 7, n)

    def test_right_axis_for_current_yoy_range(self):
        a, z, n = self.nice(-11.3, 53.2, 6)
        self.assertLessEqual(a, 0)
        self.assertTrue(4 <= n <= 6, n)


class HbarsAndChain(unittest.TestCase):
    def test_hbars_have_axis_ticks_and_light_vertical_lines(self):
        self.assertIn("tick }", HBARS.split("{")[1] + "tick }")      # tick 옵션을 받는다
        self.assertIn("class=\"vgrid\"", HBARS)
        self.assertIn("niceTicks(lo * tick.mult", HBARS)
        self.assertIn("Math.min(6, room)", HBARS)
        self.assertIn(".bt-plot .vgrid", CSS)

    def test_both_charts_pass_tick_units(self):
        self.assertIn("tick: { mult: 1, fmt: t => `${tickNum(t)}억$` }", JS)     # 나라별 억 달러
        self.assertIn("tick: { mult: 100, fmt: t => `${tickNum(t)}%` }", JS)     # 회사별 %

    def test_hbars_keeps_value_labels_ref_line_and_row_count(self):
        for token in ("class=\"val ", "class=\"ref\"", "rows.forEach", "refLabel"):
            self.assertIn(token, HBARS)

    def test_chain_bars_have_common_scale_labels(self):
        self.assertIn("class=\"bt-scale\"", CHAIN)
        self.assertIn("<u>0%</u>", CHAIN)
        self.assertIn("top * 50", CHAIN)         # 중간값
        self.assertIn("top * 100", CHAIN)        # 최대값
        self.assertIn("data.nodes.map(node)", CHAIN)    # 단계 수 그대로
        self.assertIn("at(s.sum)", CHAIN)               # 단계 값 그대로
        self.assertIn(".bt-scale", CSS)


class CssTokens(unittest.TestCase):
    def test_colors_are_css_variables_with_dark_variants(self):
        for var in ("--dg-bar", "--dg-now", "--dg-yoy"):
            self.assertGreaterEqual(CSS.count(var + ":"), 3, var)   # 라이트, 다크, 시스템 다크
        self.assertIn("#9dc3e6", CSS)
        self.assertIn("#a67c52", CSS)
        self.assertIn("#c00000", CSS)

    def test_yoy_and_legend_styles(self):
        self.assertIn(".bt-plot .yoy", CSS)
        self.assertIn("k-yoy", CSS)

    def test_no_middle_dot_in_changed_files(self):
        for text in (JS, CSS):
            self.assertIsNone(re.search("[" + "".join(chr(c) for c in (0xB7, 0x318D, 0x30FB, 0x2022)) + "]", text))


if __name__ == "__main__":
    unittest.main()
