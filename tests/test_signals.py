"""signals.py: 긴 주가에서 본 자리, 분기 컨센서스 한 달 변화. brands.py: 브랜드 연결표."""

import json
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import brands
import signals

ROOT = Path(__file__).resolve().parents[1]


def days(n, start=date(2021, 1, 4)):
    """거래일 n 개(주말 건너뜀)"""
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


class Adjusted(unittest.TestCase):
    def test_split_day_is_not_a_crash(self):
        # 10 대 1 액면분할: 종가는 1/10 이 되지만 등락률은 기준가 대비 -2%
        rows = [('2026-01-05', 100000, None), ('2026-01-06', 102000, 2.0), ('2026-01-07', 9996, -2.0)]
        adj = signals.adjusted(rows)
        self.assertAlmostEqual(adj[-1][1], 1.02 * 0.98, places=6)

    def test_missing_change_falls_back_to_close_ratio(self):
        adj = signals.adjusted([('2026-01-05', 100, None), ('2026-01-06', 110, None)])
        self.assertAlmostEqual(adj[-1][1], 1.1, places=6)


class PricePosition(unittest.TestCase):
    def rows(self, closes):
        ds = days(len(closes))
        out, prev = [], None
        for d, c in zip(ds, closes):
            out.append((d, c, None if prev is None else (c / prev - 1) * 100, c * 10))
            prev = c
        return out

    def test_too_short_history_gives_nothing(self):
        self.assertIsNone(signals.price_position(self.rows([100] * 50)))

    def test_position_between_low_and_high(self):
        closes = [100] * 100 + [50] * 100 + [200] * 100 + [125] * 100
        r = signals.price_position(self.rows(closes))
        self.assertAlmostEqual(r['pos'], 0.5, places=3)        # (125 - 50) / (200 - 50)
        self.assertAlmostEqual(r['lo'], 0.4, places=3)
        self.assertAlmostEqual(r['hi'], 1.6, places=3)
        self.assertAlmostEqual(r['dd'], -0.375, places=3)
        self.assertEqual(r['p'], 125)
        self.assertEqual(r['cap_hi'], 2000)
        self.assertIsNone(r['r3y'])                             # 기록이 3년에 못 미친다
        self.assertLess(r['yrs'], 2)

    def test_window_is_five_years_and_returns_need_history(self):
        closes = [1000] * 300 + [100] * 1400 + [150] * 20     # 6년 반쯤. 처음 300일의 1000 은 창 밖
        r = signals.price_position(self.rows(closes))
        self.assertAlmostEqual(r['yrs'], 5.0, places=1)
        self.assertAlmostEqual(r['hi'], 1.0, places=3)          # 창 안의 최고는 지금
        self.assertAlmostEqual(r['pos'], 1.0, places=3)
        self.assertAlmostEqual(r['r1y'], 0.5, places=3)
        self.assertAlmostEqual(r['r5y'], 0.5, places=3)
        self.assertLessEqual(len(r['spark']), 62)
        self.assertEqual(max(r['spark']), 1.0)

    def test_load_prices_reads_one_range(self):
        con = sqlite3.connect(':memory:')
        con.execute('CREATE TABLE hp (date TEXT, code TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, chg REAL, mcap REAL, tv REAL)')
        for d in days(1500):
            con.execute('INSERT INTO hp VALUES (?,?,0,0,0,?,0,0,?,0)', (d, 'A', 100, 1000))
            con.execute('INSERT INTO hp VALUES (?,?,0,0,0,?,0,0,?,0)', (d, 'B', 100, 1000))
        got = signals.load_prices(con, ['A'])
        self.assertEqual(list(got), ['A'])
        last = got['A'][-1][0]
        self.assertGreater(len(got['A']), 1250)
        self.assertLess(len(got['A']), 1500)                   # 5년 두 달 앞까지만
        self.assertEqual(signals.load_prices(con, []), {})
        self.assertEqual(last, days(1500)[-1])


class QuarterRevision(unittest.TestCase):
    def test_compares_with_the_snapshot_a_month_back(self):
        snaps = [('2026-11-05', 1000, 100), ('2026-11-28', 1010, 100), ('2026-12-10', 1030, 104), ('2026-12-28', 1050, 110)]
        r = signals.quarter_revision(snaps)
        self.assertEqual(r['from'], '2026-11-28')              # 28일 넘게 앞선 것 가운데 가장 가까운 값
        self.assertAlmostEqual(r['sales_m1'], 1050 / 1010 - 1, places=4)
        self.assertAlmostEqual(r['op_m1'], 0.1, places=4)
        self.assertAlmostEqual(r['opm'], 110 / 1050, places=4)

    def test_young_series_needs_two_weeks(self):
        self.assertIsNone(signals.quarter_revision([('2026-12-20', 100, 10), ('2026-12-28', 110, 10)])['from'])
        self.assertEqual(signals.quarter_revision([('2026-12-10', 100, 10), ('2026-12-28', 110, 10)])['from'], '2026-12-10')

    def test_loss_gives_difference_not_ratio(self):
        r = signals.quarter_revision([('2026-11-20', 100, -5), ('2026-12-28', 100, 3)])
        self.assertIsNone(r['op_m1'])
        self.assertEqual(r['op_d'], 8)

    def test_no_sales_no_row(self):
        self.assertIsNone(signals.quarter_revision([('2026-12-28', None, None)]))

    def test_load_and_quarter_helpers(self):
        con = sqlite3.connect(':memory:')
        con.execute('CREATE TABLE cns_quarter (as_of TEXT, code TEXT, period TEXT, sales REAL, op REAL, np REAL, cnp REAL)')
        con.executemany('INSERT INTO cns_quarter VALUES (?,?,?,?,?,0,0)',
                        [('2026-11-20', 'A', '202612', 100, 10), ('2026-12-28', 'A', '202612', 120, 12), ('2026-12-28', 'A', '202609', 999, 99),
                         ('2026-12-28', 'B', '202612', None, None)])
        got = signals.load_quarter_consensus(con, ['A', 'B', 'C'], '2026Q4')
        self.assertEqual(list(got), ['A'])
        self.assertEqual(got['A']['q'], '2026Q4')
        self.assertAlmostEqual(got['A']['sales_m1'], 0.2, places=4)
        self.assertEqual(signals.period_of('2027Q1'), '202703')
        self.assertEqual(signals.next_q('2026Q4'), '2027Q1')
        self.assertEqual(signals.next_q('2026Q3'), '2026Q4')
        self.assertEqual(signals.year_ago('2026Q4'), '2025Q4')


class Brands(unittest.TestCase):
    def test_table_file_is_lowercase_and_unique(self):
        owners = json.loads((ROOT / 'beauty_brands.json').read_text(encoding='utf-8'))['owners']
        seen = {}
        for o in owners:
            self.assertTrue(o['brands'], o['company'])
            for a in o['brands']:
                self.assertEqual(a, a.lower().strip(), a)
                self.assertNotIn(a, seen, f"{a}: {o['company']} / {seen.get(a)}")
                seen[a] = o['company']

    def test_owner_from_brand_or_product_name(self):
        owners = brands.load()
        self.assertEqual(brands.owner_of('LANEIGE', 'Lip Sleeping Mask', owners), '아모레퍼시픽')
        self.assertEqual(brands.owner_of(None, 'medicube Zero Pore Pads 2.0', owners), '에이피알')
        self.assertIsNone(brands.owner_of('eos', 'Shea Better Body Lotion', owners))
        self.assertIsNone(brands.owner_of(None, None, owners))

    def test_only_brands_the_listed_company_holds(self):
        owners = brands.load()
        self.assertIsNone(brands.owner_of('innisfree', 'Green Tea Seed Serum', owners))       # 지주사 자회사라 아모레퍼시픽(090430) 것이 아니다
        self.assertIsNone(brands.owner_of('에뛰드', '픽싱 틴트', owners))
        self.assertEqual(brands.owner_of('CNP', 'Propolis Ampule', owners), 'LG생활건강')
        self.assertEqual(brands.owner_of('루나', '롱래스팅 팁 컨실러', owners), '애경산업')

    def test_curly_quotes_and_spaced_names(self):
        owners = brands.load()
        self.assertEqual(brands.owner_of('AGE20’S', 'Essence Cover Pact', owners), '애경산업')        # 채널마다 따옴표가 다르다
        self.assertEqual(brands.owner_of('더 후', '비첩 자생 에센스', owners), 'LG생활건강')
        self.assertEqual(brands.owner_of('Dr. Groot', 'Shampoo', owners), 'LG생활건강')
        self.assertIsNone(brands.owner_of('biope', 'x', owners))                                       # iope 는 낱말로 떨어져 있을 때만
        js = (ROOT / 'public/js/home.js').read_text(encoding='utf-8')
        self.assertIn("replace(/[’‘`]/g", js)

    def test_outside_companies_carry_a_kind_and_no_code(self):
        out = brands.outside()
        kinds = {kind for _, _, kind in out}
        self.assertLessEqual(kinds, set(brands.OUTSIDE_KINDS))
        self.assertEqual(brands.owner_of('innisfree', 'Green Tea Seed Serum', out), '아모레퍼시픽홀딩스')
        self.assertEqual(brands.owner_of('Anua', 'PDRN Serum', out), '더파운더즈')
        self.assertEqual({k for c, _, k in out if c == '보다나'}, {'화장품 아님'})
        self.assertEqual(brands.owner_of('LABO-H', 'Scalp Strengthening Shampoo', brands.load()), '아모레퍼시픽')
        self.assertEqual(brands.owner_of('릴리바이레드', '러브빔 치크무스', out), '디와이디')
        self.assertEqual(brands.owner_of('닥터지', '레드 블레미쉬 클리어 수딩 크림', out), '고운세상코스메틱')
        self.assertIsNone(brands.owner_of('Dr.Groot', 'Shampoo', out))                               # dr.g 는 낱말로 떨어져 있을 때만
        self.assertIsNone(brands.owner_of(None, 'Kitschy Hair Clip 912ml', out))
        self.assertEqual(brands.outside_of('푸드올로지', '콜레올로지 컷팅제로', out), ('어댑트', '화장품 아님'))      # 같은 회사라도 종류는 맞은 줄에서 읽는다
        self.assertEqual(brands.outside_of('오브제', '내추럴 커버 파운데이션 PRO', out), ('어댑트', '국내 비상장'))
        self.assertEqual(brands.outside_of('리더스', '밀크 스폰지 마스크', out), ('리더스코스메틱', '표 밖 상장사'))
        self.assertEqual(brands.outside_of(None, 'Nizoral Anti-Dandruff Shampoo', out), ('Arcadia Consumer Healthcare', '화장품 아님'))
        self.assertEqual(brands.outside_of('리더스킨', '오브제리 크림', out), ('', ''))
        self.assertEqual(brands.outside_of('fwee', '3D Voluming Gloss', out), ('비나우', '국내 비상장'))
        self.assertEqual(brands.outside_of(None, '망고 퓌레 립밤', out), ('', ''))                                  # 퓌 는 낱말로 떨어져 있을 때만
        self.assertEqual(brands.outside_of('CAREPLUS', 'CARE PLUS Scar Cover Spot Patch', out), ('CJ올리브영', '국내 비상장'))
        self.assertEqual(brands.outside_of(None, 'Skincare Plus Toner', out), ('', ''))
        self.assertEqual(brands.outside_of('삼대오백', 'WPC 웨이프로틴 1kg', out), ('오아투엑스', '화장품 아님'))        # 상장사라도 순위 상품이 식품이면 화장품 아님
        self.assertEqual(brands.outside_of('익스트림', '밀크씨슬 플러스 60정', out), ('익스트림', '화장품 아님'))
        self.assertEqual(brands.outside_of('무신사 스탠다드 뷰티', '[익스트림 컬래버] 에너제틱 데일리 키트', out)[0], '무신사')   # 흔한 낱말은 맨 끝 줄이라 앞줄이 먼저 맞는다
        raw = json.loads((ROOT / 'beauty_brands.json').read_text(encoding='utf-8'))['outside']
        self.assertTrue(all(o.get('src') for o in raw if o['kind'] != '표 밖 상장사'))                 # 표 밖 회사는 근거 주소가 있어야 한다
        aliases = [a for o in raw for a in o['brands']]
        self.assertEqual(len(aliases), len(set(aliases)))                                             # 한 표기는 한 줄에만
        rows, missing = brands.for_page([('가', ['a'])], {'가': '000010', '나': '000020'}, [('나', ['b'], '표 밖 상장사'), ('다', ['c'], '국내 비상장')])
        self.assertEqual(rows, [{'c': '000010', 'a': ['a']}, {'n': '다', 'a': ['c'], 'k': '국내 비상장'}])      # 표 안에 든 회사는 표 밖 줄에서 뺀다

    def test_equal_sign_alias_matches_whole_words_only(self):
        self.assertTrue(brands.matches('=루나', '루나 컨실러'))
        self.assertTrue(brands.matches('=vt', '[vt] reedle shot 100'))
        self.assertFalse(brands.matches('=루나', '루나틱 마스카라'))
        self.assertFalse(brands.matches('=vt', 'kvtv serum'))
        self.assertFalse(brands.matches('=려', '수려한 크림'))
        self.assertTrue(brands.matches('=려', '려 자양윤모 샴푸'))
        self.assertTrue(brands.matches('라네즈', '뉴라네즈크림'))                 # '=' 없는 표기는 들어 있기만 하면 된다
        js = (ROOT / 'public/js/home.js').read_text(encoding='utf-8')
        self.assertIn("a[0] !== '='", js)                                          # 화면도 같은 규칙

    def test_product_list_brands_join_the_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            t, p = Path(tmp) / 'b.json', Path(tmp) / 'p.json'
            t.write_text(json.dumps({'owners': [{'company': '가', 'brands': ['alpha']}]}), encoding='utf-8')
            p.write_text(json.dumps({'items': [{'company': '가', 'brand': 'Beta'}, {'company': '나', 'brand': '짧'}, {'company': '나', 'brand': 'Gamma'}]}), encoding='utf-8')
            owners = dict(brands.load(t, p))
            self.assertEqual(owners['가'], ['beta', 'alpha'])
            self.assertEqual(owners['나'], ['gamma'])           # 두 글자 아래 브랜드는 잇지 않는다
            rows, missing = brands.for_page(list(owners.items()), {'가': '000001'})
            self.assertEqual(rows, [{'c': '000001', 'a': ['beta', 'alpha']}])
            self.assertEqual(missing, ['나'])

    def test_page_script_keeps_no_brand_table(self):
        js = (ROOT / 'public/js/home.js').read_text(encoding='utf-8')
        self.assertNotIn('OWNED', js)
        self.assertIn('data.brands', js)


if __name__ == '__main__':
    unittest.main()
