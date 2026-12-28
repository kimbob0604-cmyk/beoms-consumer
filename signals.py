"""
판정표에 붙는 두 가지 원천: 긴 주가 기록에서 본 지금 자리, 분기 컨센서스가 한 달 사이 움직인 폭.

둘 다 범스보드 DB 를 읽기만 한다 (dash.py).
- 주가: history.db hp(2010년부터 일별 종가, 등락률, 시가총액). 종가는 액면분할과 권리락을 반영하지 않은 값이라
  그대로 이으면 분할한 날 90%가 빠진 것처럼 보인다. 그래서 등락률 chg(기준가 대비, 분할과 권리락 반영)를 이어 붙여 만든 지수로 자리를 잰다.
- 분기 컨센서스: dashboard.db cns_quarter(받은 날 as_of 마다 한 줄). 받은 날이 쌓여 있어서 한 달 전 값과 견줄 수 있다.

화면은 px.p(계산에 쓴 마지막 종가)와 지금 시세의 비율로 자리를 다시 맞춘다. 그래서 낮은 값, 높은 값은 마지막 종가를 1로 둔 비율로 적는다.
매수, 매도로 읽히는 말은 만들지 않는다. 숫자만 낸다.
"""

from datetime import date, timedelta

YEARS = 5                 # 자리를 재는 기간
MIN_DAYS = 120            # 이보다 짧은 기록은 자리를 재지 않는다 (상장 반년 안쪽)
REVISION_DAYS = 28        # 컨센서스를 견주는 간격
REVISION_MIN_DAYS = 14    # 한 달 전 값이 없을 때 가장 오래된 값이라도 이만큼은 떨어져 있어야 견준다

# 읽기 꼬리표의 기준. 화면(home.js)은 beauty.json 의 rules 로 받아 쓰고, 검증(signal_check.py)도 같은 값을 쓴다
POS_LO, POS_HI = 0.1, 0.9   # 5년 자리가 이 아래면 '저점 근처', 이 위면 '고점 근처'
CQ_MOVE = 0.03              # 분기 영업이익 컨센서스가 한 달에 이만큼 움직이면 '상향', '하향'
SPIKE = 5.0                 # 하루 등락률 %가 이만큼 넘으면 '급등', '급락'
RULES = {'pos_lo': POS_LO, 'pos_hi': POS_HI, 'cq_move': CQ_MOVE, 'spike': SPIKE}


def _d(s: str) -> date:
    return date(int(s[:4]), int(s[5:7]), int(s[8:10]))


def _back(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year - years)
    except ValueError:      # 2월 29일
        return d.replace(year=d.year - years, day=28)


def adjusted(rows: list) -> list:
    """rows = [(날짜, 종가, 등락률 %)] 오름차순 → [(날짜, 지수)]. 첫날을 1로 두고 등락률을 이어 붙인다.
    등락률이 비어 있으면 종가 비율로 잇는다(둘 다 없으면 그날은 그대로)."""
    out, level, prev = [], 1.0, None
    for day, close, chg in rows:
        if out:
            if chg is not None:
                level *= 1 + chg / 100
            elif close and prev:
                level *= close / prev
        out.append((day, level))
        prev = close or prev
    return out


def price_position(rows: list, years: int = YEARS) -> dict | None:
    """rows = [(날짜, 종가, 등락률 %, 시가총액 억)] 오름차순. 최근 years 년 안에서 지금 주가가 어디쯤인지.

    lo, hi 는 마지막 종가를 1로 둔 기간 최저, 최고(수정주가 기준). pos = 0(최저) ~ 1(최고), dd = 최고 대비 등락.
    r1y, r3y, r5y 는 그만큼 거슬러 간 날의 기록이 있을 때만. yrs 는 실제로 본 기간(상장이 늦으면 5보다 짧다).
    spark 는 달마다 마지막 거래일의 지수를 기간 최고 = 1 로 줄인 값."""
    rows = [r for r in rows if r[1]]
    if len(rows) < MIN_DAYS:
        return None
    last_day = _d(rows[-1][0])
    start = _back(last_day, years).isoformat()
    adj = adjusted([(r[0], r[1], r[2]) for r in rows])
    win = [(d, v) for d, v in adj if d >= start]
    if len(win) < MIN_DAYS:
        return None
    last = win[-1][1]
    lo_day, lo = min(win, key=lambda x: x[1])
    hi_day, hi = max(win, key=lambda x: x[1])

    def ret(n):
        cut = _back(last_day, n).isoformat()
        if adj[0][0] > cut:
            return None
        base = [v for d, v in adj if d <= cut][-1]
        return round(last / base - 1, 4)

    months = {}
    for d, v in win:
        months[d[:7]] = v
    caps = [(r[0], r[3]) for r in rows if r[0] >= start and r[3]]
    cap_day, cap = max(caps, key=lambda x: x[1]) if caps else (None, None)
    return {'d': rows[-1][0], 'p': rows[-1][1], 'from': win[0][0],
            'yrs': round((last_day - _d(win[0][0])).days / 365.25, 1),
            'lo': round(lo / last, 4), 'hi': round(hi / last, 4), 'lo_d': lo_day, 'hi_d': hi_day,
            'pos': round((last - lo) / (hi - lo), 3) if hi > lo else None, 'dd': round(last / hi - 1, 4),
            'r1y': ret(1), 'r3y': ret(3), 'r5y': ret(5),
            'cap_hi': round(cap) if cap else None, 'cap_hi_d': cap_day,
            'spark': [round(v / hi, 3) for v in months.values()]}


def load_prices(conn, codes: list, years: int = YEARS, until: str | None = None) -> dict:
    """history.db hp → {code: [(날짜, 종가, 등락률, 시가총액)]}. 날짜 범위로 한 번만 읽는다(hp 의 기본 키가 날짜, 코드 순).
    r5y 를 내려면 5년 전 날의 기록이 필요해서 두 달을 더 거슬러 읽는다."""
    if not codes:
        return {}
    last = until or conn.execute('SELECT MAX(date) FROM hp').fetchone()[0]
    if not last:
        return {}
    start = (_back(_d(last), years) - timedelta(days=62)).isoformat()
    marks = ','.join('?' * len(codes))
    out = {c: [] for c in codes}
    for day, code, close, chg, mcap in conn.execute(
            f'SELECT date, code, close, chg, mcap FROM hp WHERE date >= ? AND date <= ? AND code IN ({marks}) ORDER BY date',
            [start, last, *codes]):
        out[code].append((day, close, chg, mcap))
    return out


def period_of(q: str) -> str:
    """'2026Q4' → cns_quarter 의 period '202612' (분기 끝 달)"""
    return f'{q[:4]}{int(q[5]) * 3:02d}'


def quarter_revision(snaps: list) -> dict | None:
    """snaps = [(받은 날, 매출 억, 영업이익 억)] 오름차순, 한 회사 한 분기.

    가장 최근 값과, 그보다 28일 넘게 앞선 값 가운데 가장 가까운 것을 견준다. 그런 값이 없으면 가장 오래된 값이
    14일 넘게 떨어져 있을 때만 견준다. 영업이익이 적자였거나 적자로 바뀌면 비율 대신 차이(op_d, 억)를 적는다."""
    snaps = [s for s in snaps if s[1] is not None]
    if not snaps:
        return None
    day, sales, op = snaps[-1]
    out = {'as_of': day, 'sales': sales, 'op': op, 'opm': round(op / sales, 4) if op is not None and sales else None,
           'from': None, 'sales_m1': None, 'op_m1': None, 'op_d': None}
    now = _d(day)
    older = [s for s in snaps[:-1] if (now - _d(s[0])).days >= REVISION_DAYS]
    base = older[-1] if older else (snaps[0] if (now - _d(snaps[0][0])).days >= REVISION_MIN_DAYS else None)
    if base:
        out['from'] = base[0]
        if base[1]:
            out['sales_m1'] = round(sales / base[1] - 1, 4)
        if op is not None and base[2] is not None:
            if base[2] > 0 and op > 0:
                out['op_m1'] = round(op / base[2] - 1, 4)
            else:
                out['op_d'] = round(op - base[2], 1)
    return out


def load_quarter_consensus(conn, codes: list, q: str) -> dict:
    """dashboard.db cns_quarter → {code: quarter_revision(...)}. 그 분기 컨센서스가 없는 회사는 빠진다."""
    if not codes:
        return {}
    marks = ','.join('?' * len(codes))
    snaps = {}
    for code, day, sales, op in conn.execute(
            f'SELECT code, as_of, sales, op FROM cns_quarter WHERE period = ? AND code IN ({marks}) ORDER BY as_of',
            [period_of(q), *codes]):
        snaps.setdefault(code, []).append((day, sales, op))
    out = {}
    for code, rows in snaps.items():
        r = quarter_revision(rows)
        if r:
            out[code] = {'q': q, **r}
    return out


def next_q(q: str) -> str:
    y, n = int(q[:4]), int(q[5])
    return f'{y + 1}Q1' if n == 4 else f'{y}Q{n + 1}'


def year_ago(q: str) -> str:
    return f'{int(q[:4]) - 1}{q[4:]}'
