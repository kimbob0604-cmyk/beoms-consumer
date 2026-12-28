"""
판정표에 붙는 두 가지 긴 기록: 지난 실적으로 잰 밸류에이션 범위, 실적 발표 때 컨센서스와 벌어진 기록.

둘 다 범스보드 DB 를 읽기만 한다 (dash.py).
- 밸류에이션: history.db fin(2015년부터 분기 매출, 영업이익, 순이익)과 hp(일별 시가총액 억). 그날까지 공시된 최근 네 분기
  영업이익 합(TTM)으로 시가총액을 나눈 배수(POR)를 날마다 구해 5년 범위 안에서 지금 자리를 잰다.
  아직 공시되지 않은 분기를 미리 쓰지 않도록 분기 끝에서 법정 공시 기한(분기, 반기 45일, 사업보고서 90일)이 지난 날부터 쓴다.
  홈의 '내년 POR'(컨센서스 영업이익 기준)과 분모가 다르다. 이쪽은 이미 나온 실적만 쓴다.
- 실적 발표 기록: earn.db earn_post(발표 때의 실제 값 o 와 그때 컨센서스 oe). 분기마다 처음 올라온 글(잠정 실적)을 쓴다.

매수, 매도로 읽히는 말은 만들지 않는다. 숫자만 낸다.
"""

import bisect
import sqlite3
from datetime import date, timedelta
from pathlib import Path

YEARS = 5
MIN_DAYS = 120                 # 배수를 구한 날이 이보다 적으면 범위를 재지 않는다
QUARTER = {'11013': 1, '11012': 2, '11014': 3, '11011': 4}     # DART 보고서 코드 → 분기
LAG = {1: 45, 2: 45, 3: 45, 4: 90}                              # 분기 끝에서 공시 기한까지(일)
END = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}
BAND_LO, BAND_HI = 0.1, 0.9    # 5년 범위에서 이 아래면 '낮은 쪽', 이 위면 '높은 쪽'
BEAT = 0.05                    # 영업이익이 컨센서스와 이만큼 넘게 벌어지면 상회, 하회로 센다
SURPRISE_N = 8                 # 최근 몇 번의 발표를 보나
RULES = {'band_lo': BAND_LO, 'band_hi': BAND_HI, 'beat': BEAT}


def _d(s: str) -> date:
    return date(int(s[:4]), int(s[5:7]), int(s[8:10]))


def _back(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year - years)
    except ValueError:
        return d.replace(year=d.year - years, day=28)


def quarters(rows: list, fx: dict | None = None) -> dict:
    """rows = [(연도, 보고서 코드, 'CFS'|'OFS', 'sales'|'op'|'ni', 그 분기 값, 누적 값[, 접수번호])] → {(연도, 분기): {'sales', 'op'[, 'filed']}} (원).
    접수번호(앞 여덟 자리가 접수일)가 있으면 'filed' = 'YYYY-MM-DD' 를 같이 싣는다. trailing() 이 그 값을 쓸 수 있게 된 날을 정할 때 쓴다.

    같은 분기에 연결(CFS)과 별도(OFS)가 다 있으면 연결을 쓴다. 사업보고서(4분기)는 한 해 값이라 3분기 누적을 빼서 분기 값을 만든다.
    fx = {'YYYY-MM': 원/달러} 를 주면 외화로 공시한 값으로 보고 그 분기 석 달 평균 환율로 바꾼다(환율이 없는 분기는 뺀다)."""
    best = {}
    for year, reprt, fs, acc, cur, add, *more in rows:
        q = QUARTER.get(reprt)
        if q is None or acc not in ('sales', 'op'):
            continue
        key = (year, q, acc)
        if key not in best or fs == 'CFS':
            best[key] = (cur, add, str(more[0])[:8] if more and more[0] else None)
    out = {}
    for (year, q, acc), (cur, add, filed) in best.items():
        if q < 4:
            v = cur
        else:
            q3 = best.get((year, 3, acc))
            v = cur - q3[1] if cur is not None and q3 and q3[1] is not None else None
        if v is not None and fx is not None:
            rates = [fx.get(f'{year}-{m:02d}') for m in range(q * 3 - 2, q * 3 + 1)]
            rates = [r for r in rates if r]
            v = v * sum(rates) / len(rates) if rates else None
        out.setdefault((year, q), {})[acc] = v
        if filed and len(filed) == 8 and filed.isdigit():
            day = f'{filed[:4]}-{filed[4:6]}-{filed[6:]}'
            out[(year, q)]['filed'] = max(day, out[(year, q)].get('filed') or '')
    return out


def trailing(qs: dict, delay: int = 0) -> list:
    """{(연도, 분기): {...}} → [(쓸 수 있는 첫날, 네 분기 영업이익 합, 네 분기 매출 합, 'YYYYQn')] 오름차순.
    네 분기가 이어져 있고 영업이익이 다 있을 때만. 쓸 수 있는 첫날 = 법정 기한(분기 끝 뒤 45일, 사업보고서 90일)과
    접수일 다음 날 가운데 늦은 날. 기한을 넘겨 냈거나 정정본만 남은 보고서를 미리 쓰지 않게 한다. delay 는 그 날을 더 늦춘다(검증의 이웃 조건)."""
    keys = sorted(qs)
    out = []
    for i in range(3, len(keys)):
        four = keys[i - 3:i + 1]
        if any(a[0] * 4 + a[1] + 1 != b[0] * 4 + b[1] for a, b in zip(four, four[1:])):
            continue
        if any(qs[k].get('op') is None for k in four):
            continue
        year, q = keys[i]
        ready = date(year, *END[q]) + timedelta(days=LAG[q])
        filed = qs[keys[i]].get('filed')
        if filed:
            ready = max(ready, _d(filed) + timedelta(days=1))
        ready += timedelta(days=delay)
        sales = [qs[k].get('sales') for k in four]
        out.append((ready.isoformat(), sum(qs[k]['op'] for k in four),
                    sum(sales) if all(s is not None for s in sales) else None, f'{year}Q{q}'))
    return out


def valuation_band(caps: list, ttm: list, years: int = YEARS) -> dict | None:
    """caps = [(날짜, 시가총액 억)] 오름차순, ttm = trailing() 결과. 최근 years 년 동안 날마다 구한 POR(시가총액 / 네 분기 영업이익)의 범위.

    now = 지금 배수(네 분기 영업이익이 적자면 None), lo/med/hi = 범위의 아래 10%, 중앙, 위 10% 값, pos = 범위 안에서 지금보다 낮았던 날의 비율(0~1),
    n = 배수를 구한 날 수, loss = 범위 안에서 적자라 배수를 못 구한 날의 비율, q = 지금 분모로 쓴 마지막 분기,
    op = 그 네 분기 영업이익 합(억), opm = 그 네 분기 영업이익률, opm_y = 한 해 전 네 분기 영업이익률."""
    caps = [c for c in caps if c[1]]
    if not caps or not ttm:
        return None
    start = _back(_d(caps[-1][0]), years).isoformat()
    ready = [t[0] for t in ttm]
    days, vals, loss = 0, [], 0
    for day, cap in caps:
        if day < start:
            continue
        i = bisect.bisect_right(ready, day) - 1
        if i < 0:
            continue
        days += 1
        op = ttm[i][1]
        if op > 0:
            vals.append(cap * 1e8 / op)
        else:
            loss += 1
    if len(vals) < MIN_DAYS:
        return None
    i = bisect.bisect_right(ready, caps[-1][0]) - 1
    _, op, sales, q = ttm[i]
    now = caps[-1][1] * 1e8 / op if op > 0 else None
    ranked = sorted(vals)
    prev = ttm[i - 4] if i >= 4 else None
    # lo, hi 는 아래 10%, 위 10%를 잘라 낸 값. 이익이 0 에 가까웠던 며칠이 배수를 수백 배로 만들어 범위를 망치지 않게 한다
    return {'now': round(now, 2) if now else None, 'lo': round(ranked[len(ranked) // 10], 2), 'med': round(ranked[len(ranked) // 2], 2),
            'hi': round(ranked[len(ranked) * 9 // 10], 2), 'pos': round(bisect.bisect_left(ranked, now) / len(ranked), 3) if now else None,
            'n': len(vals), 'loss': round(loss / days, 3), 'q': q, 'd': caps[-1][0],
            'yrs': round(len(vals) / 245, 1), 'op': round(op / 1e8, 1),
            'opm': round(op / sales, 4) if sales else None,
            'opm_y': round(prev[1] / prev[2], 4) if prev and prev[2] else None}


def band_positions(caps: list, ttm: list, years: int = YEARS) -> list:
    """caps = [(날짜, 시가총액 억)] 오름차순 → 날마다 그날까지의 years 년 범위에서 그날 배수가 있던 자리 [None | 0~1].
    valuation_band 의 pos 를 과거 날마다 구한 것(꼬리표 검증용). 범위 안에 배수를 구한 날이 MIN_DAYS 보다 적으면 None."""
    ready = [t[0] for t in ttm]
    window, order, out = [], [], []          # window = (날짜, 배수) 들어온 순서, order = 배수만 정렬
    for day, cap in caps:
        i = bisect.bisect_right(ready, day) - 1
        por = cap * 1e8 / ttm[i][1] if cap and i >= 0 and ttm[i][1] > 0 else None
        cut = _back(_d(day), years).isoformat()
        while window and window[0][0] < cut:
            order.pop(bisect.bisect_left(order, window.pop(0)[1]))
        if por is None:
            out.append(None)
            continue
        out.append(bisect.bisect_left(order, por) / len(order) if len(order) >= MIN_DAYS else None)
        window.append((day, por))
        bisect.insort(order, por)
    return out


def foreign_filers(path) -> set:
    """재무제표를 원화가 아닌 돈으로 공시하는 회사 코드 (dart_fs.db fs_line.currency). 파일이 없으면 빈 집합."""
    if not Path(path).exists():
        return set()
    con = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    try:
        return {r[0] for r in con.execute("SELECT DISTINCT code FROM fs_line WHERE currency != 'KRW'")}
    except sqlite3.OperationalError:
        return set()
    finally:
        con.close()


def load_quarters(hist, codes: list, foreign: set | None = None, fx: dict | None = None) -> dict:
    """history.db fin → {code: quarters(...)} (원). foreign 에 든 회사는 외화 공시라 fx 로 바꾸고, fx 가 없으면 뺀다."""
    if not codes:
        return {}
    marks = ','.join('?' * len(codes))
    fin = {}
    for code, year, reprt, fs, acc, cur, add, rcept in hist.execute(
            f"SELECT code, year, reprt, fs, acc, cur, cur_add, rcept FROM fin WHERE acc IN ('sales', 'op') AND code IN ({marks})", codes):
        fin.setdefault(code, []).append((year, reprt, fs, acc, cur, add, rcept))
    out = {}
    for code, rows in fin.items():
        if foreign and code in foreign and not fx:
            continue
        out[code] = quarters(rows, fx if foreign and code in foreign else None)
    return out


def load_bands(hist, codes: list, qs: dict, years: int = YEARS) -> dict:
    """history.db hp 와 load_quarters() 결과 → {code: valuation_band(...)}"""
    if not codes:
        return {}
    marks = ','.join('?' * len(codes))
    last = hist.execute('SELECT MAX(date) FROM hp').fetchone()[0]
    if not last:
        return {}
    start = _back(_d(last), years).isoformat()
    caps = {}
    for day, code, cap in hist.execute(
            f'SELECT date, code, mcap FROM hp WHERE date >= ? AND code IN ({marks}) ORDER BY date', [start, *codes]):
        caps.setdefault(code, []).append((day, cap))
    out = {}
    for code in codes:
        band = valuation_band(caps.get(code, []), trailing(qs.get(code) or {}), years)
        if band:
            out[code] = band
    return out


def cumulative(qs: dict, year: int, upto: int, acc: str = 'op') -> float | None:
    """그 해 1분기부터 upto 분기까지의 합(원). 한 분기라도 없으면 None"""
    vals = [(qs.get((year, q)) or {}).get(acc) for q in range(1, upto + 1)]
    return sum(vals) if vals and all(v is not None for v in vals) else None


def surprise(rows: list, n: int = SURPRISE_N, actual: dict | None = None) -> dict | None:
    """rows = [(분기 'YYYYQn', 올라온 때, 실제 영업이익, 그때 컨센서스 영업이익[, 글 제목])] → 최근 n 번 발표의 기록.

    분기마다 글 하나만 쓴다. actual = {'YYYYQn': 공시된 연결 영업이익(억)} 이 있는 분기는 그 값과 5%(또는 1억) 안에서 맞는 글 가운데
    가장 먼저 올라온 것을 쓰고, 맞는 글이 없으면 그 분기는 뺀다(별도 실적이나 누적 값을 연결 컨센서스와 견주지 않게).
    actual 이 없는 분기는 제목에 '연결'이 든 글을 먼저, 없으면 가장 먼저 올라온 글.
    gap = 실제 / 컨센서스 - 1 (컨센서스가 0 이하면 None). 상회, 하회는 컨센서스의 5% 넘게 벌어졌을 때(컨센서스가 0 이하면 차이의 부호로). 나머지는 부합."""
    posts = {}
    for q, ts, o, oe, *more in sorted(rows, key=lambda r: (r[0], r[1])):
        if o is None or oe is None:
            continue
        posts.setdefault(q, []).append((o, oe, str(more[0]) if more and more[0] else ''))
    first, skipped = {}, 0
    for q, cand in posts.items():
        real = (actual or {}).get(q)
        if real is not None:
            cand = [c for c in cand if abs(c[0] - real) <= max(abs(real) * 0.05, 1)]
            if not cand:
                skipped += 1
                continue
        else:
            cand = [c for c in cand if '연결' in c[2]] or cand
        first[q] = cand[0][:2]
    if not first:
        return None
    recent = sorted(first)[-n:]
    beat = miss = 0
    last = []
    for q in recent:
        o, oe = first[q]
        edge = abs(oe) * BEAT
        if o > oe + edge:
            beat += 1
        elif o < oe - edge:
            miss += 1
        last.append([q, round(o / oe - 1, 4) if oe > 0 else None, o, oe])
    return {'n': len(recent), 'beat': beat, 'miss': miss, 'meet': len(recent) - beat - miss, 'last': last[-4:], 'from': recent[0], 'to': recent[-1],
            'skip': skipped}


def load_surprises(earn, codes: list, qs: dict | None = None) -> dict:
    """earn.db earn_post → {code: surprise(...)}. qs = load_quarters() 결과(원화 공시 회사만 넘긴다)가 있으면 공시된 연결 값과 맞는 글만 쓴다."""
    if not codes:
        return {}
    marks = ','.join('?' * len(codes))
    rows = {}
    for code, q, ts, o, oe, report in earn.execute(
            f'SELECT code, period, ts, o, oe, report FROM earn_post WHERE code IN ({marks}) AND period IS NOT NULL', codes):
        rows.setdefault(code, []).append((q, ts, o, oe, report))
    real = {code: {f'{y}Q{q}': v['op'] / 1e8 for (y, q), v in per.items() if v.get('op') is not None} for code, per in (qs or {}).items()}
    return {code: s for code, r in rows.items() if (s := surprise(r, actual=real.get(code)))}
