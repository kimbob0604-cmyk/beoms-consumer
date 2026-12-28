"""
판정표의 읽기 꼬리표가 그 뒤에 어떻게 이어졌는지 세어 보고, 오늘 붙은 꼬리표를 날마다 남긴다 → public/data/signal_check.json.

두 갈래다.
1. 과거 기록으로 바로 셀 수 있는 것(주가만으로 정해지는 꼬리표): '5년 저점 근처', '5년 고점 근처', '급등', '급락'.
   범스보드 history.db hp 의 2010년부터 기록에서 꼬리표가 새로 붙은 날을 찾고, 그 뒤 20, 60, 120 거래일 동안
   그 회사 주가가 같은 표의 다른 회사 평균보다 얼마나 더 올랐는지를 센다.
2. 과거 기록이 없어 지금부터 쌓아야 하는 것(컨센서스 변화, 추정 대 컨센서스, 재무 꼬리표): 오늘 붙은 꼬리표를
   db/signals.db 에 날마다 남기고, 기간이 찬 것부터 같은 방식으로 센다. 컨센서스를 받은 날이 2026년 가을부터라 과거로 거슬러 셀 수 없다.

읽는 법과 한계(화면에도 적는다)
- 동종 대비 = 그 회사 수익률 − 같은 기간 표의 다른 회사 수익률 평균(같은 가중). 5곳 넘게 견줄 수 있을 때만 센다.
- 꼬리표가 붙어 있는 날을 모두 세지 않고 새로 붙은 날만 센다(20거래일 넘게 떨어져 있다가 다시 붙으면 새로 센다). 급등, 급락은 5거래일 안에 겹치면 한 번.
- 지금 상장돼 있는 회사만 본다. 그사이 상장폐지된 회사는 빠져 있어서 결과가 실제보다 좋게 나올 수 있다.
- 지난 일을 센 것이다. 앞으로도 그렇다는 뜻이 아니고 매수나 매도 의견이 아니다.

  python3 signal_check.py           # 세고, 오늘 꼬리표를 남기고, signal_check.json 쓰기
  python3 signal_check.py --show    # 쌓인 꼬리표 날 수만 보기

종료 코드 0 = 정상, 4 = beauty.json 이나 범스보드 history.db 가 없음.
"""

import json
import math
import sqlite3
import sys
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, median

import dash
import fundamentals
import signals

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'public' / 'data'
DB = ROOT / 'db' / 'signals.db'
KST = timezone(timedelta(hours=9))

HORIZONS = (20, 60, 120)      # 거래일. 대략 1개월, 3개월, 6개월
START = '2015-01-01'          # 이날부터 붙은 꼬리표를 센다 (그 앞 5년은 자리를 재는 데 쓴다)
REARM = 20                    # 상태 꼬리표: 이만큼 떨어져 있다가 다시 붙으면 새로 센다
SPIKE_GAP = 5                 # 급등, 급락: 이 안에 겹치면 한 번
MIN_PEERS = 5
MIN_EVENTS = 20               # 이보다 적게 모인 꼬리표는 평균을 내지 않는다
Z_MIN = 3.0                   # '아무 날'과 다르다고 적는 기준. 꼬리표 여섯에 기간 셋을 한꺼번에 보므로 한 번 볼 때의 1.96 보다 높게 잡는다
Z_SOFT = 2.0                  # 이웃 조건(자리 기준, 실적 적용일을 조금 바꾼 것)에서도 이 값은 넘어야 '높았음, 낮았음'으로 적는다
ALT_CUTS = (0.08, 0.12)       # POR 자리 기준(10%)의 이웃 값
ALT_DELAY = 7                 # 실적을 쓸 수 있게 된 날을 이만큼 늦춘 이웃 조건(달력일)
BASE_STEP = 20                # 견줄 기준: 회사마다 이 간격으로 아무 날이나 골랐을 때의 기록

BACK = [('pos_lo', '5년 저점 근처', f'최근 5년 주가 범위의 아래 {round(signals.POS_LO * 100)}% 안으로 들어온 날'),
        ('pos_hi', '5년 고점 근처', f'최근 5년 주가 범위의 위 {round((1 - signals.POS_HI) * 100)}% 안으로 들어온 날'),
        ('por_lo', 'POR 5년 낮은 쪽', f'실적 기준 POR 이 자기 5년 범위의 아래 {round(fundamentals.BAND_LO * 100)}% 안으로 들어온 날'),
        ('por_hi', 'POR 5년 높은 쪽', f'실적 기준 POR 이 자기 5년 범위의 위 {round((1 - fundamentals.BAND_HI) * 100)}% 안으로 들어온 날'),
        ('spike_up', '급등', f'하루에 {signals.SPIKE:g}% 넘게 오른 날'),
        ('spike_down', '급락', f'하루에 {signals.SPIKE:g}% 넘게 내린 날')]
LOGGED = {'cq_up': '분기 컨센서스 상향', 'cq_down': '분기 컨센서스 하향',
          'mom_up': '추정 상향, 주가 상승', 'mom_lead': '추정 상향, 주가 하락', 'mom_hold': '추정 하향, 주가 상승', 'mom_down': '추정 하향, 주가 하락',
          'gap_hi': '추정이 컨센서스보다 높음', 'gap_lo': '추정이 컨센서스보다 낮음'}

SCHEMA = """
CREATE TABLE IF NOT EXISTS signal_day (
    day TEXT NOT NULL,        -- 주가 기준일 (자료의 마지막 종가 날)
    code TEXT NOT NULL,
    kind TEXT NOT NULL,       -- pos_lo, cq_up, mom_lead, gap_hi, flag_<이름> ...
    label TEXT NOT NULL,      -- 화면에 적힌 말
    value REAL,
    PRIMARY KEY (day, code, kind)
);
"""


# ---------- 주가 줄 ----------
def series(rows: list) -> dict:
    """rows = [(날짜, 종가, 등락률, 시가총액)] → {'d': [날짜], 'a': [수정주가 지수], 'c': [등락률], 'i': {날짜: 순번}}"""
    rows = [r for r in rows if r[1]]
    adj = signals.adjusted([(r[0], r[1], r[2]) for r in rows])
    days = [d for d, _ in adj]
    return {'d': days, 'a': [v for _, v in adj], 'c': [r[2] for r in rows], 'i': {d: k for k, d in enumerate(days)}}


def positions(s: dict, years: int = signals.YEARS) -> list:
    """날마다 그날까지의 최근 years 년 범위에서 본 자리(0 ~ 1). 기록이 MIN_DAYS 에 못 미치는 날은 None.
    화면의 5년 자리(signals.price_position)와 같은 규칙이다."""
    days, adj = s['d'], s['a']
    lo, hi, first, out = deque(), deque(), 0, []
    for k, (d, v) in enumerate(zip(days, adj)):
        start = signals._back(signals._d(d), years).isoformat()
        while days[first] < start:
            first += 1
        while lo and adj[lo[-1]] >= v:
            lo.pop()
        lo.append(k)
        while hi and adj[hi[-1]] <= v:
            hi.pop()
        hi.append(k)
        while lo[0] < first:
            lo.popleft()
        while hi[0] < first:
            hi.popleft()
        low, high = adj[lo[0]], adj[hi[0]]
        out.append((v - low) / (high - low) if k - first + 1 >= signals.MIN_DAYS and high > low else None)
    return out


def starts(on: list, rearm: int) -> list:
    """on = 날마다 꼬리표가 붙었는지. 새로 붙은 날의 순번들: 앞의 rearm 일 동안 붙어 있지 않았던 날."""
    out, last = [], None
    for k, flag in enumerate(on):
        if flag:
            if last is None or k - last > rearm:
                out.append(k)
            last = k
    return out


def events(s: dict) -> dict:
    """한 회사의 꼬리표별 새로 붙은 날 순번."""
    pos = positions(s)
    chg = s['c']
    return {'pos_lo': starts([p is not None and p <= signals.POS_LO for p in pos], REARM),
            'pos_hi': starts([p is not None and p >= signals.POS_HI for p in pos], REARM),
            'spike_up': starts([c is not None and c >= signals.SPIKE for c in chg], SPIKE_GAP),
            'spike_down': starts([c is not None and c <= -signals.SPIKE for c in chg], SPIKE_GAP)}


# ---------- 그 뒤 수익률 ----------
def forward(all_series: dict, code: str, k: int, h: int):
    """code 의 k 번째 날에서 h 거래일 뒤까지: (그 회사 수익률, 동종 대비). 기간이 차지 않았거나 견줄 회사가 모자라면 None."""
    s = all_series[code]
    if k + h >= len(s['d']):
        return None
    d0, d1 = s['d'][k], s['d'][k + h]
    own = s['a'][k + h] / s['a'][k] - 1
    peers = []
    for other, o in all_series.items():
        if other == code:
            continue
        a, b = o['i'].get(d0), o['i'].get(d1)
        if a is not None and b is not None:
            peers.append(o['a'][b] / o['a'][a] - 1)
    if len(peers) < MIN_PEERS:
        return None
    return own, own - mean(peers)


def tally(pairs: list, eff: int | None = None) -> dict:
    """[(수익률, 동종 대비)] → 횟수, 동종 대비 평균과 중앙값, 동종보다 오른 비율, 수익률 평균. 적으면 횟수만.
    eff = 서로 겹치지 않는 묶음의 수(한 회사의 같은 기간 구간에 든 것은 한 묶음). 판정에는 n 대신 이 값을 쓴다."""
    n = len(pairs)
    if n < MIN_EVENTS:
        return {'n': n}
    rel = [r for _, r in pairs]
    return {'n': n, 'eff': eff or n, 'rel': round(mean(rel), 4), 'med': round(median(rel), 4),
            'hit': round(sum(1 for r in rel if r > 0) / n, 3), 'abs': round(mean(a for a, _ in pairs), 4)}


def follow(all_series: dict, hits: list) -> dict:
    """hits = [(code, 순번)] → 기간마다 tally. 한 회사에서 같은 기간 구간(순번 // 기간)에 든 것은 한 묶음으로 센다(기간이 겹치는 것을 두 번 세지 않으려고)."""
    by = {}
    for h in HORIZONS:
        got = [(p, (code, k // h)) for code, k in hits if (p := forward(all_series, code, k, h))]
        by[str(h)] = tally([p for p, _ in got], len({key for _, key in got}))
    return by


def judge(by: dict, base: dict) -> None:
    """기간마다 '아무 날'과 견준 z 와 다르다고 적을지(sig)를 붙인다. z = (오른 비율 - 기준 비율) / sqrt(기준 비율 × (1 - 기준 비율) / 묶음 수).
    회사끼리 같은 때 같이 움직이는 것은 빼지 못했으므로 z 는 실제보다 크게 나오는 쪽이다. 그래서 기준(Z_MIN)을 높게 둔다."""
    for h, t in by.items():
        b = base.get(h) or {}
        if t.get('hit') is None or b.get('hit') is None:
            continue
        z = (t['hit'] - b['hit']) / math.sqrt(b['hit'] * (1 - b['hit']) / t['eff'])
        t['z'], t['sig'] = round(z, 2), abs(z) >= Z_MIN


def steady(item: dict) -> None:
    """이웃 조건(item['alt'])에서도 같은 쪽으로 Z_SOFT 를 넘는 칸만 firm = True. 기준값이나 실적 적용일을 조금 바꾸면 사라지는 결과를 '높았음'으로 적지 않으려는 것."""
    for h, t in item['by'].items():
        if not t.get('sig'):
            continue
        zs = [(a['by'].get(h) or {}).get('z') for a in item.get('alt') or []]
        t['alt'] = zs
        t['firm'] = all(z is not None and z * t['z'] > 0 and abs(z) >= Z_SOFT for z in zs)


def backtest(all_series: dict, start: str = START, bands: dict | None = None, late: dict | None = None) -> list:
    """과거 기록으로 다시 만들 수 있는 꼬리표의 그 뒤 기록: 주가만으로 정해지는 넷, 그리고 실적과 시가총액으로 정해지는 POR 자리 둘.
    bands = {code: 날마다의 POR 자리(all_series 의 날짜와 같은 순서)}. 없으면 POR 꼬리표는 0 번.
    POR 꼬리표에는 이웃 조건의 결과(alt)를 같이 싣는다: 자리 기준을 ALT_CUTS 로 바꾼 것, 그리고 late(실적 적용일을 ALT_DELAY 일 늦춘 자리)가 있으면 그것."""
    found = {code: events(s) for code, s in all_series.items()}

    def cuts(src, lo, hi):
        return {code: {'por_lo': starts([p is not None and p <= lo for p in pos], REARM),
                       'por_hi': starts([p is not None and p >= hi for p in pos], REARM)} for code, pos in (src or {}).items()}

    def tally_of(per, kind):
        hits = [(code, k) for code, ev in per.items() for k in ev.get(kind, []) if all_series[code]['d'][k] >= start]
        return hits, follow(all_series, hits)

    for code, ev in cuts(bands, fundamentals.BAND_LO, fundamentals.BAND_HI).items():
        found[code].update(ev)
    alts = [(f'자리 기준 {lo * 100:.0f}%', cuts(bands, lo, 1 - lo)) for lo in ALT_CUTS] if bands else []
    if late:
        alts.append((f'실적 적용일 {ALT_DELAY}일 늦춤', cuts(late, fundamentals.BAND_LO, fundamentals.BAND_HI)))
    out = []
    for kind, label, rule in BACK:
        hits, by = tally_of(found, kind)
        days = sorted(all_series[code]['d'][k] for code, k in hits)
        item = {'k': kind, 'label': label, 'rule': rule, 'n': len(hits), 'firms': len({c for c, _ in hits}),
                'first': days[0] if days else None, 'last': days[-1] if days else None, 'by': by}
        if kind in ('por_lo', 'por_hi') and alts:
            item['alt'] = [{'name': name, 'by': tally_of(per, kind)[1]} for name, per in alts]
        out.append(item)
    return out


def baseline(all_series: dict, start: str = START) -> dict:
    """꼬리표와 상관없이 회사마다 BASE_STEP 거래일 간격으로 고른 날의 그 뒤 기록. 꼬리표의 기록은 이것과 견줘 읽는다.
    평균보다 오른 회사는 늘 절반에 못 미친다(크게 오른 몇 곳이 평균을 끌어올린다). 그래서 '동종보다 오른 비율'의 기준은 50%가 아니라 이 값이다."""
    hits = [(code, k) for code, s in all_series.items() for k in range(0, len(s['d']), BASE_STEP) if s['d'][k] >= start]
    return follow(all_series, hits)


# ---------- 오늘의 꼬리표를 남긴다 ----------
def todays(beauty: dict, mom_rows: list) -> tuple:
    """화면(home.js reads)과 같은 규칙으로 오늘 붙은 꼬리표. (기준일, [(code, kind, label, value)])"""
    mom = {r['c']: r for r in mom_rows}
    rows, day = [], None
    for f in beauty['firms']:
        code, px, cq, nc, band = f['c'], f.get('px'), f.get('cq'), f.get('nc'), f.get('band')
        if band and band.get('pos') is not None and band['pos'] <= fundamentals.BAND_LO:
            rows.append((code, 'por_lo', 'POR 5년 낮은 쪽', band['pos']))
        if band and band.get('pos') is not None and band['pos'] >= fundamentals.BAND_HI:
            rows.append((code, 'por_hi', 'POR 5년 높은 쪽', band['pos']))
        if px:
            day = max(day or '', px['d'])
            if px.get('pos') is not None and px['pos'] <= signals.POS_LO:
                rows.append((code, 'pos_lo', '5년 저점 근처', px['pos']))
            if px.get('pos') is not None and px['pos'] >= signals.POS_HI:
                rows.append((code, 'pos_hi', '5년 고점 근처', px['pos']))
        if cq and cq.get('op_m1') is not None and abs(cq['op_m1']) >= signals.CQ_MOVE:
            rows.append((code, 'cq_up' if cq['op_m1'] > 0 else 'cq_down', LOGGED['cq_up' if cq['op_m1'] > 0 else 'cq_down'], cq['op_m1']))
        k = (mom.get(code) or {}).get('k')
        if f'mom_{k}' in LOGGED:
            rows.append((code, f'mom_{k}', LOGGED[f'mom_{k}'], (mom[code] or {}).get('em1')))
        if nc and nc.get('gap') is not None and nc.get('mae') is not None and abs(nc['gap']) > nc['mae']:
            rows.append((code, 'gap_hi' if nc['gap'] > 0 else 'gap_lo', LOGGED['gap_hi' if nc['gap'] > 0 else 'gap_lo'], nc['gap']))
        for x in f.get('flags') or []:
            rows.append((code, f"flag_{x['k']}", x['label'], None))
    return day, rows


def record(conn, day: str, rows: list) -> int:
    """그날 것을 갈아 끼운다(하루 한 벌)."""
    conn.executescript(SCHEMA)
    if not day:
        return 0
    conn.execute('DELETE FROM signal_day WHERE day = ?', (day,))
    conn.executemany('INSERT OR REPLACE INTO signal_day VALUES (?,?,?,?,?)', [(day, c, k, label, v) for c, k, label, v in rows])
    conn.commit()
    return len(rows)


def logged(conn, all_series: dict) -> dict:
    """쌓인 꼬리표 → 종류마다 새로 붙은 횟수와, 기간이 찬 것의 그 뒤 기록.
    새로 붙은 날 = 그 회사에 그 꼬리표가 남은 날 가운데, 바로 앞에 남은 날과 주가 기준으로 REARM 거래일 넘게 떨어진 날."""
    conn.executescript(SCHEMA)
    days = [r[0] for r in conn.execute('SELECT DISTINCT day FROM signal_day ORDER BY day')]
    runs = {}
    for code, kind, label, day in conn.execute('SELECT code, kind, label, day FROM signal_day ORDER BY code, kind, day'):
        runs.setdefault((kind, label), {}).setdefault(code, []).append(day)
    kinds = []
    for (kind, label), per in sorted(runs.items()):
        hits = []
        for code, ds in per.items():
            s, last = all_series.get(code), None
            for d in ds:
                k = s['i'].get(d) if s else None
                if k is None:
                    continue
                if last is None or k - last > REARM:
                    hits.append((code, k))
                last = k
        by = follow(all_series, hits)
        kinds.append({'k': kind, 'label': label, 'n': len(hits), 'now': sum(1 for ds in per.values() if days and ds[-1] == days[-1]), 'by': by})
    return {'start': days[0] if days else None, 'last': days[-1] if days else None, 'days': len(days), 'kinds': kinds}


def por_history(hist, codes: list, all_series: dict, consumer: dict, delay: int = 0) -> dict:
    """{code: 날마다의 POR 자리} (all_series 의 날짜 순서). 재무 기록(fin)이 없으면 빈 값. delay = 실적을 쓸 수 있게 된 날을 더 늦추는 날수."""
    try:
        qs = fundamentals.load_quarters(hist, codes, None, None)
    except sqlite3.OperationalError:
        return {}
    foreign = fundamentals.foreign_filers(dash.DASH_DB / 'dart_fs.db')
    marks = ','.join('?' * len(codes))
    caps = {}
    for day, code, cap in hist.execute(f'SELECT date, code, mcap FROM hp WHERE code IN ({marks}) ORDER BY date', codes):
        caps.setdefault(code, {})[day] = cap
    out = {}
    for code, s in all_series.items():
        ttm = fundamentals.trailing(qs.get(code) or {}, delay)
        if code in foreign or (ttm and ttm[-1][1] and abs(ttm[-1][1]) < 1e9):        # 외화로 공시하는 회사(값이 억 단위에 못 미침)는 과거 환율이 없어 뺀다
            continue
        if ttm:
            out[code] = fundamentals.band_positions([(d, caps.get(code, {}).get(d)) for d in s['d']], ttm)
    return out


def estimate_record(consumer: dict) -> dict | None:
    """수출로 낸 분기 매출 추정의 지난 성적, 화장품 회사만. naive = 직전 분기의 늘고 줄어든 방향을 그대로 썼을 때 맞힌 수(견줄 기준)."""
    nc = (consumer or {}).get('nowcast') or {}
    q = (nc.get('back') or {}).get('q')
    if not q:
        return None
    before = f'{int(q[:4]) - 1}Q4' if q[5] == '1' else f'{q[:5]}{int(q[5]) - 1}'
    n = hit = naive = naive_n = 0
    for s in consumer.get('stocks') or []:
        if s.get('sector') != '화장품' or not (s.get('nc') or {}).get('past'):
            continue
        past = {p['q']: p for p in s['nc']['past']}
        p, b = past.get(q), past.get(before)
        if not p or p.get('yoy') is None or p.get('act_yoy') is None:
            continue
        n += 1
        hit += (p['yoy'] >= 0) == (p['act_yoy'] >= 0)
        if b and b.get('act_yoy') is not None:
            naive_n += 1
            naive += (b['act_yoy'] >= 0) == (p['act_yoy'] >= 0)
    mix = nc.get('mix') or {}
    return {'q': q, 'n': n, 'hit': hit, 'naive': naive, 'naive_n': naive_n, 'firms': mix.get('cos'),
            'mae': mix.get('mae'), 'mae_flow': mix.get('mae_flow'), 'mae_n': mix.get('n'), 'mae_prev': mix.get('mae_prev')}


def build(beauty: dict, consumer: dict, hist, conn) -> dict:
    codes = [f['c'] for f in beauty['firms']]
    last = hist.execute('SELECT MAX(date) FROM hp').fetchone()[0]
    span = int(last[:4]) - 2010 + 1
    all_series = {c: series(rows) for c, rows in signals.load_prices(hist, codes, years=span).items() if rows}
    day, rows = todays(beauty, ((consumer or {}).get('mom') or {}).get('rows') or [])
    record(conn, day, rows)
    base = baseline(all_series)
    back = backtest(all_series, bands=por_history(hist, codes, all_series, consumer),
                    late=por_history(hist, codes, all_series, consumer, delay=ALT_DELAY))
    log = logged(conn, all_series)
    for item in [*back, *log['kinds']]:
        judge(item['by'], base)
        for a in item.get('alt') or []:
            judge(a['by'], base)
        steady(item)
    return {'built_at': datetime.now(KST).isoformat(timespec='seconds'), 'to': last, 'from': START, 'firms': len(all_series),
            'horizons': list(HORIZONS), 'min_events': MIN_EVENTS, 'z_min': Z_MIN, 'z_soft': Z_SOFT,
            'back': back, 'base': base, 'log': log,
            # 수출로 낸 분기 매출 추정의 지난 성적: 화장품 회사만, 단순 기준과 나란히
            'est': estimate_record(consumer)}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    DB.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(str(DB), timeout=30)
    conn.executescript(SCHEMA)
    if '--show' in argv:
        for kind, label, n, first, last in conn.execute('SELECT kind, label, COUNT(*), MIN(day), MAX(day) FROM signal_day GROUP BY kind, label ORDER BY 3 DESC'):
            print(f'{label}({kind}): {n}줄 ({first} ~ {last})')
        return 0
    hist_path = dash.DASH_DB / 'history.db'
    if not (DATA / 'beauty.json').exists() or not hist_path.exists():
        print('beauty.json 과 범스보드 history.db 가 먼저 있어야 함')
        return 4
    beauty = json.loads((DATA / 'beauty.json').read_text(encoding='utf-8'))
    consumer = json.loads((DATA / 'consumer.json').read_text(encoding='utf-8')) if (DATA / 'consumer.json').exists() else {}
    hist = sqlite3.connect(f'file:{hist_path}?mode=ro', uri=True)
    out = build(beauty, consumer, hist, conn)
    tmp = DATA / 'signal_check.json.tmp'
    tmp.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    tmp.replace(DATA / 'signal_check.json')
    for b in out['back']:
        t = b['by']['60']
        print(f"{b['label']}: {b['n']}번 ({b['first']} ~ {b['last']}), 60거래일 뒤 동종 대비 "
              + (f"{t['rel'] * 100:+.1f}%, 동종보다 오른 비율 {t['hit'] * 100:.0f}% (기간 찬 {t['n']}번)" if 'rel' in t else f"기간 찬 것 {t['n']}번, 평균 내기엔 모자람"))
    t = out['base']['60']
    print(f"견줄 기준(아무 날): 60거래일 뒤 동종 대비 {t['rel'] * 100:+.1f}%, 중앙값 {t['med'] * 100:+.1f}%, 동종보다 오른 비율 {t['hit'] * 100:.0f}% ({t['n']}번)")
    log = out['log']
    print(f"오늘 꼬리표: 기준일 {log['last']}, 쌓인 날 {log['days']}일, 종류 {len(log['kinds'])}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
