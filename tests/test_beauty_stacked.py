"""화장품 탭 누적 막대(품목별, 국가별) — 자료 묶음(build_beauty.stacked)과 그리기 규칙(beauty.js, beauty.css)."""

import re
import unittest
from pathlib import Path

import build_beauty as B

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / 'public' / 'js' / 'beauty.js').read_text(encoding='utf-8')
CSS = (ROOT / 'public' / 'css' / 'beauty.css').read_text(encoding='utf-8')
HTML = (ROOT / 'public' / 'beauty.html').read_text(encoding='utf-8')
MID_DOT = ''.join(chr(c) for c in (0xb7, 0x2022, 0x2219, 0x30fb, 0xff65, 0x2027))


def block(source, start, end):
    a = source.index(start)
    return source[a:source.index(end, a)]


STACK = block(JS, "function drawStack(", "function drawStacked(")
RENDER = block(JS, "function renderStacked()", "function drawStack(")
LABEL = {'skin': '기초/메이크업', 'color': '색조', 'mask': '마스크팩/기타', 'hair': '헤어', 'cleanse': '클렌징/세정'}
NAMES = ['미국', '중국', '일본', '홍콩/대만', '아세안', '유럽', '러시아/중앙아', '그 밖']


def months(n, start=(2021, 1)):
    y, m = start
    out = []
    for _ in range(n):
        out.append(f'{y}-{m:02d}')
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def fake(n=71, hole=None):
    """다섯 품목이 달마다 정해진 값이고, 나라 패널은 그 합을 여덟 나라로 나눈 값인 가짜 consumer.json."""
    ms = months(n)
    groups = []
    for k, cid in enumerate(B.CATS):
        usd = [float(1000 * (k + 1) + i) for i in range(n)]
        groups.append({'id': cid, 'label': LABEL[cid], 'usd': usd})
    if hole is not None:
        groups[2]['usd'][hole] = None
    tot = [sum(g['usd'][i] for g in groups) if all(g['usd'][i] is not None for g in groups) else None for i in range(n)]
    d_months = ms[-24:]
    vals = {nm: [] for nm in NAMES}
    for m in d_months:
        t = tot[ms.index(m)]
        for j, nm in enumerate(NAMES):
            vals[nm].append(None if t is None else (t * (j + 1) / 36 if j < 7 else t - sum(t * (q + 1) / 36 for q in range(7))))
    return {'months': ms, 'last_ym': ms[-1], 'groups': groups,
            'decomp': {'months': d_months, 'panels': [{'title': '화장품 — 나라별', 'names': NAMES, 'values': vals}]}}


class StackedData(unittest.TestCase):
    def test_cats_has_five_series_all_months(self):
        d = fake()
        c = B.stacked_cats(d)
        self.assertEqual([s['id'] for s in c['series']], B.CATS)
        for s in c['series']:
            self.assertEqual(len(s['usd']), len(c['months']))
        self.assertEqual(len(c['months']), 71)

    def test_decomp_fallback_when_trade_db_unavailable(self):
        d = fake()
        out = B.stacked(d, None)                        # con 이 없으면 trade.db 경로는 실패한다
        self.assertEqual(out['dest']['source'], 'decomp')
        self.assertEqual(len(out['dest']['months']), 24)
        self.assertEqual([s['n'] for s in out['dest']['series']], NAMES)
        for s in out['dest']['series']:
            self.assertEqual(len(s['usd']), len(out['dest']['months']))

    def test_cats_sum_equals_monthly_total_on_overlap(self):
        d = fake()
        c = B.stacked(d, None)['cats']
        mon = B.monthly_series(d['groups'], d['months'])
        idx = {m: i for i, m in enumerate(c['months'])}
        for m, u in zip(mon['months'], mon['usd']):
            self.assertEqual(B.stack_total(c['series'], idx[m]), u)

    def test_dest_sum_equals_cats_sum_on_overlap(self):
        out = B.stacked(fake(), None)
        ok, checked = B.totals_match(out['cats'], out['dest'])
        self.assertTrue(ok)
        self.assertEqual(checked, 24)
        ci = {m: i for i, m in enumerate(out['cats']['months'])}
        for j, m in enumerate(out['dest']['months']):
            self.assertAlmostEqual(B.stack_total(out['dest']['series'], j), B.stack_total(out['cats']['series'], ci[m]), delta=1)

    def test_missing_month_keeps_none_and_total_is_none(self):
        d = fake(hole=60)
        c = B.stacked_cats(d)
        self.assertIsNone(c['series'][2]['usd'][60])
        self.assertIsNone(B.stack_total(c['series'], 60))
        self.assertIsNotNone(B.stack_total(c['series'], 59))

    def test_mismatch_gives_no_stacked(self):
        d = fake()
        d['decomp']['panels'][0]['values']['미국'][5] += 5000      # 합계가 어긋나면 내보내지 않는다
        self.assertIsNone(B.stacked(d, None))

    def test_demand_source_records_path(self):
        src = (ROOT / 'build_beauty.py').read_text(encoding='utf-8')
        for token in ("'trade.db'", "'decomp'", "'stacked': stk"):
            self.assertIn(token, src)


class StackedDraw(unittest.TestCase):
    def test_bar_width_072_and_square(self):
        self.assertIn("BAR_RATIO = 0.72", JS)
        self.assertIn("bw = slot * BAR_RATIO", STACK)
        self.assertNotIn("rx=", STACK)

    def test_missing_month_total_none_rule_in_code(self):
        self.assertIn("S.some(s => s.usd[i] == null) ? null", JS)
        self.assertIn("if (tot[i] == null) return;", STACK)

    def test_yoy_right_axis_zero_dotted(self):
        for token in ("class=\"yoy\"", "class=\"halo\"", "class=\"zero\"", "niceTicks(Math.min(0", "yoy-tick", "tot[i - 12]"):
            self.assertIn(token.replace('class=\\"', 'class="'), STACK.replace("\\\"", '"'))
        self.assertIn("small ? 5 : 6", STACK)
        self.assertRegex(CSS, r"\.zero\s*\{[^}]*stroke-dasharray")

    def test_left_ticks_at_most_seven(self):
        self.assertIn("small ? 5 : 7", STACK)

    def test_full_legend_with_yoy_and_wrap(self):
        self.assertIn("order.slice().reverse().map(s =>", STACK)
        self.assertIn("합계 YoY(우)", STACK)
        self.assertRegex(CSS, r"\.bt-stk-legend\s*\{[^}]*flex-wrap:\s*wrap")

    def test_no_grid(self):
        self.assertNotIn('class="grid"', STACK)
        self.assertNotIn('class="vgrid"', STACK)
        self.assertEqual(STACK.count('class="axis"'), 3)   # 왼쪽, 아래, (YoY 있을 때) 오른쪽

    def test_half_year_labels_and_unit(self):
        self.assertIn("slot * 6 >= 38 ? 6 : 12", STACK)
        self.assertIn("ymp(months[i])", STACK)
        self.assertIn("억$", STACK)
        self.assertIn("단위 억 달러", RENDER)
        self.assertIn("확정치", RENDER)

    def test_tooltip_has_month_series_total_yoy(self):
        tip = block(STACK, "tip.innerHTML", "tip.hidden = false")
        for token in ("ymp(months[i])", "eokUsd(s.usd[i])", "합계 ${eokUsd(tot[i])}", "YoY"):
            self.assertIn(token, tip)

    def test_top_series_brown_and_stack_colors(self):
        self.assertIn("k-top", STACK)
        self.assertRegex(CSS, r"\.stk\.k-top\s*\{\s*fill:\s*var\(--dg-now\)")
        for hexv in ("#d0cece", "#9dc3e6", "#000000", "#d9c8b4", "#595959"):
            self.assertIn(hexv, CSS)

    def test_dark_variables_exist(self):
        self.assertGreaterEqual(CSS.count("--stk-2: #f1eff4"), 2)    # 검정 칸은 어두운 화면에서 밝게

    def test_fallback_when_stacked_absent(self):
        self.assertIn("t?.cats?.series?.length && t?.dest?.series?.length ? t : null", JS)
        self.assertIn("if (!t) return;", RENDER)
        self.assertIn("$('stacked')?.remove()", RENDER)
        self.assertIn("function drawHero()", JS)                    # 기존 대표 차트는 그대로
        self.assertIn("renderStacked(); drawHero(); drawStacked();", JS)

    def test_resize_and_fonts_redraw(self):
        self.assertEqual(JS.count("drawStacked();"), 3)    # 처음 그림, 창 크기 바뀔 때, 글꼴 로드 뒤

    def test_existing_areas_kept(self):
        for token in ('id="chain"', 'id="firms"', 'id="bp"', 'id="hero-chart"'):
            self.assertIn(token, HTML)

    def test_no_middle_dot_in_changed_files(self):
        pat = re.compile('[' + MID_DOT + ']')
        for name, text in (('build_beauty.py', (ROOT / 'build_beauty.py').read_text(encoding='utf-8')), ('beauty.js', JS), ('beauty.css', CSS), ('test', Path(__file__).read_text(encoding='utf-8'))):
            hits = [l for l in text.splitlines() if pat.search(l)]
            self.assertEqual(hits, [], name)


if __name__ == '__main__':
    unittest.main()
