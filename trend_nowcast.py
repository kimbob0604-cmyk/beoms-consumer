"""
화장품 트렌드 → 분기 매출 통계 엔진 (docs/trend-nowcast-plan.md S2, 2026-12-12)

하는 일: 일간 지표(네이버쇼핑 클릭·네이버 검색, db/beauty_trend.db)가 회사 분기 매출을 맞히는 데 보탬이 되는지
과거 분기마다 '그 전 자료만으로' 시험하고, 기준을 이긴 지표만 매출 추정에 섞는다. 못 이기면 추정은 그대로다.

변환 (로그 전년비)
  y(q) = ln(매출 ÷ 전년 같은 분기 매출)
  x(q) = ln(지표 ÷ 전년 같은 날짜들의 지표) − 다 같이 움직인 몫
         분기 첫날부터 D 일까지만 센다(D = 30·60·90 중 지금까지 지난 날에 맞춘 것) — 덜 찬 분기를 과거에도 똑같이 덜 찬 채로 시험
         다 같이 움직인 몫: 쇼핑은 화장품/미용 분야 전체, 검색은 브랜드 중앙값

후보 모형 (지표 2개 × 시차 0·1분기)
  y(q) = y(q−1) + b × [x(q−시차) − x(q−1−시차)]
  b = (n·자기 회사 계수 + K·다른 회사들 계수) ÷ (n + K)      분기가 적을수록 다른 회사들 쪽으로 당긴다. b = 0 이면 단순 기준과 같다

기준 (둘 다 이겨야 한다)
  단순 = 직전 분기 전년비 그대로 / 수출 = 사이트의 수출 추정(nowcast.py 에서 직전 전년비와 섞기 전 값, 있는 회사만)

채택 조건 (결과를 보기 전에 정함)
  ① 시험 분기 8개 이상  ② 평균 오차가 기준보다 5% 이상 작음  ③ 앞 절반·뒤 절반 모두 단순 기준보다 나음
  ④ 우연 검사: 분기별 오차 차이의 부호 뒤집기 p 값을 모든 후보에 걸쳐 BH 로 보정(FDR 20%)

섞기: 수출 추정(있는 회사만)·단순·채택된 모형들을 과거 오차 제곱의 역수로 가중.
  수출과 단순을 섞는 것은 2026-12-12 비교 뒤에 정했다: 9개사 113분기 평균 오차 수출 9.8% · 단순 8.7% · 섞기 8.2% (반반으로만 섞어도 8.2%).
  범위 = 섞은 추정의 과거 오차 80% 분위.
한계: 매출은 지금 값(정정 반영 뒤), 수출 추정의 w 와 흐름 선택은 전체 기간을 보고 정한 것이라 과거 오차가 실제보다 작게 나온다.

출력 public/data/trend_nowcast.json (공개 배포 안 함), 기록 db/nowcast.db 의 trend_est(day, code, q, …)·trend_gate

  python3 trend_nowcast.py [--dry]      # --dry 는 표만 보여 주고 저장하지 않음
"""

import argparse
import json
import math
import random
import sqlite3
import statistics
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import consumer as K
import nowcast as NC

combine = NC.combine              # 과거 오차 제곱의 역수로 섞기 — 본판과 같은 함수

ROOT = Path(__file__).resolve().parent
SRC_DB = ROOT / 'db' / 'beauty_trend.db'
CONSUMER = ROOT / 'public' / 'data' / 'consumer.json'
TREND = ROOT / 'public' / 'data' / 'beauty_trend.json'
OUT = ROOT / 'public' / 'data' / 'trend_nowcast.json'
MARKET = '화장품/미용 전체'
IND = {'shop': '네이버쇼핑 클릭', 'naver': '네이버 검색'}
LAGS = (0, 1)
CHECK = (30, 60, 90)
POOL_K = 12            # 다른 회사 계수를 '분기 12개어치'로 친다
MIN_TRAIN = 8          # 첫 시험 전에 있어야 하는 자기 회사 분기 수
MIN_POOL = 20
DX_CAP = 1.0           # 로그 전년비의 분기 변화 상한 (약 2.7배) — 막 나온 브랜드의 폭증이 계수를 끌고 가지 않게
N_OOS, SKILL, FDR = 8, .05, .20
COVER = .8
REV_MIN = 5            # 분기 매출이 이보다 작으면(억원) 원자료 단위가 다른 것으로 보고 뺀다 (잉글우드랩은 0.3~0.4 로 들어온다)


# ---------- 분기·변환 ----------
def shift(q: str, k: int) -> str:
    i = int(q[:4]) * 4 + int(q[5]) - 1 + k
    return f'{i // 4}Q{i % 4 + 1}'


def qstart(q: str) -> date:
    return date(int(q[:4]), 3 * int(q[5]) - 2, 1)


def qdays(q: str) -> int:
    return (qstart(shift(q, 1)) - qstart(q)).days


def mean_first(s: dict, q: str, n: int):
    """분기 첫 n 일(분기가 짧으면 끝까지) 평균. 하루라도 자료가 없거나 값 있는 날이 절반이 안 되면 None"""
    a, n = qstart(q), min(n, qdays(q))
    v = [s.get((a + timedelta(days=i)).isoformat()) for i in range(n)]
    if None in v or sum(1 for x in v if x > 0) < n / 2:
        return None
    return sum(v) / n


def log_yoy(s: dict, qs, n: int) -> dict:
    out = {}
    for q in qs:
        a, b = mean_first(s, q, n), mean_first(s, shift(q, -4), n)
        if a and b:
            out[q] = math.log(a / b)
    return out


def rev_yoy(rq: dict) -> dict:
    return {q: math.log(v / rq[shift(q, -4)]) for q, v in rq.items() if v and v > 0 and (rq.get(shift(q, -4)) or 0) > 0}


def diff(m: dict, lag: int = 0) -> dict:
    """{q: m(q−lag) − m(q−1−lag)}"""
    return {shift(q, lag): v - m[shift(q, -1)] for q, v in m.items() if shift(q, -1) in m}


def features(daily: dict, qs, n: int) -> dict:
    """{src: {code: {q: x}}} — 다 같이 움직인 몫을 뺀 로그 전년비. daily = {src: {code: {날짜: 값}}}, 분야 전체는 code ''"""
    out = {}
    for src, by in daily.items():
        raw = {c: log_yoy(s, qs, n) for c, s in by.items()}
        mk = raw.pop('', None)
        if src == 'naver':
            mk = {}
            for q in qs:
                v = [m[q] for m in raw.values() if q in m]
                if len(v) >= 5:
                    mk[q] = statistics.median(v)
        out[src] = {c: {q: v - mk[q] for q, v in m.items() if q in (mk or {})} for c, m in raw.items()}
    return out


# ---------- 모형 ----------
def slope(pts):
    sxx = sum(x * x for x, _ in pts)
    return sum(x * y for x, y in pts) / sxx if sxx > 0 else 0.0


def cap(x: float) -> float:
    return max(-DX_CAP, min(DX_CAP, x))


def coef(code: str, q: str, dx: dict, dy: dict):
    """q 전 자료만으로 b. 자기 회사 분기가 MIN_TRAIN 보다 적으면 None"""
    pts = {c: [(cap(dx[c][t]), dy[c][t]) for t in dx[c] if t < q and t in dy.get(c, {})] for c in dx}
    own = pts.get(code, [])
    if len(own) < MIN_TRAIN:
        return None
    rest = [p for c, v in pts.items() if c != code for p in v]
    pool = slope(rest) if len(rest) >= MIN_POOL else 0.0
    return (len(own) * slope(own) + POOL_K * pool) / (len(own) + POOL_K)


def walk(code: str, dx: dict, y: dict, dy: dict) -> dict:
    """시험 분기마다 {q: (모형 오차, 단순 오차)} — 오차 = 추정 매출 ÷ 실제 매출 − 1"""
    out = {}
    for q in sorted(set(dx.get(code, {})) & set(dy.get(code, {}))):
        b = coef(code, q, dx, dy)
        if b is None:
            continue
        prev, act = y[code][shift(q, -1)], y[code][q]
        out[q] = (math.exp(prev + b * cap(dx[code][q]) - act) - 1, math.exp(prev - act) - 1)
    return out


def mae(e) -> float:
    return sum(abs(x) for x in e) / len(e)


def flip_p(d: list, n: int = 4000, seed: int = 7) -> float:
    """H0: 지표가 보탬이 안 됨 → 오차 차이의 부호가 아무렇게나. 평균이 지금만큼 클 확률(한쪽)"""
    rng, s = random.Random(seed), sum(d)
    hit = sum(1 for _ in range(n) if sum(x if rng.random() < .5 else -x for x in d) >= s - 1e-12)
    return (hit + 1) / (n + 1)


def bh(ps: list, q: float = FDR) -> list:
    """Benjamini–Hochberg → 통과 여부"""
    order, k = sorted(range(len(ps)), key=lambda i: ps[i]), 0
    for r, i in enumerate(order, 1):
        if ps[i] <= q * r / len(ps):
            k = r
    ok = set(order[:k])
    return [i in ok for i in range(len(ps))]


def judge(feats: dict, y: dict, site: dict, flips: int = 4000) -> list:
    """모든 회사 × 지표 × 시차 시험 → [{c, src, lag, n, mae, naive, site, skill, p, ok, why, err}]"""
    dy, rows = {c: diff(m) for c, m in y.items()}, []
    for src, by in feats.items():
        for lag in LAGS:
            dx = {c: diff(m, lag) for c, m in by.items() if c in y}
            for c in dx:
                w = walk(c, dx, y, dy)
                r = {'c': c, 'src': src, 'lag': lag, 'n': len(w), 'n_x': len(set(dx[c]) & set(dy[c])), 'p': None, 'ok': False, 'why': '시험 분기 부족', 'dx': dx,
                     'err': {q: e[0] for q, e in w.items()}}
                rows.append(r)
                if len(w) < N_OOS:
                    continue
                qs = sorted(w)
                d = [abs(w[q][1]) - abs(w[q][0]) for q in qs]
                r['mae'], r['naive'] = mae([w[q][0] for q in qs]), mae([w[q][1] for q in qs])
                sq = [q for q in qs if q in site.get(c, {})]            # 수출 추정이 있는 회사는 같은 분기끼리 비교
                r['site'] = mae([site[c][q] for q in sq]) if len(sq) >= N_OOS else None
                r['skill'] = 1 - r['mae'] / r['naive']
                r['p'] = flip_p(d, flips)
                h = len(d) // 2
                if r['skill'] < SKILL:
                    r['why'] = '단순 기준을 못 이김'
                elif r['site'] and mae([w[q][0] for q in sq]) > (1 - SKILL) * r['site']:
                    r['why'] = '수출 추정을 못 이김'
                elif sum(d[:h]) <= 0 or sum(d[h:]) <= 0:
                    r['why'] = '한쪽 기간에서만 나음'
                else:
                    r['why'] = ''
    tested = [r for r in rows if r['p'] is not None]
    for r, passed in zip(tested, bh([r['p'] for r in tested]) if tested else []):
        if not r['why']:
            r['ok'], r['why'] = passed, '' if passed else '우연일 수 있음'
    return rows


# ---------- 추정 ----------
def quantile(v: list, p: float) -> float:
    a = sorted(v)
    i = (len(a) - 1) * p
    lo = int(i)
    return a[lo] + (a[min(lo + 1, len(a) - 1)] - a[lo]) * (i - lo)


def load_daily(path: Path, names: dict) -> dict:
    """names = {(src, key): code}"""
    out = {}
    with sqlite3.connect(path) as c:
        for src, key, d, v in c.execute("SELECT src, key, d, v FROM series WHERE src IN ('shop', 'naver')"):
            code = names.get((src, key))
            if code is not None:
                out.setdefault(src, {}).setdefault(code, {})[d] = v
    return out


def export_quarters(stock: dict, months: list, fx: list) -> dict:
    """추정에 쓰는 흐름(nc.flow)의 월 수출(달러) → 세 달이 다 찬 분기 수출(억원)"""
    f = next((f for f in stock.get('flows') or [] if f['id'] == stock['nc']['flow']), None)
    by = {}
    for m, u, x in zip(months, f['usd'] if f else [], fx):
        if u is not None and x:
            by.setdefault(K.quarter(m), []).append(u * x / 1e8)
    return {q: sum(v) for q, v in by.items() if len(v) == 3}


def site_errors(exp: dict, nc: dict, rq: dict) -> dict:
    """지금 사이트의 수출 추정을 과거 분기마다 다시 계산한 오차"""
    return {p['q']: p['est'] / p['act'] - 1 for p in NC.backcast(exp, rq, nc['w'], k=40)}          # 직전 전년비와 섞기 전의 수출 추정


def run(data: dict, daily: dict, asof: date, flips: int = 4000) -> dict:
    stocks = data['stocks']
    last = max((max(s) for by in daily.values() for s in by.values()), default=None)
    asof = min(asof, date.fromisoformat(last)) if last else asof
    cur = f'{asof.year}Q{(asof.month - 1) // 3 + 1}'
    cos = [s for s in stocks if s['sector'] == '화장품' and s.get('rq')]
    rev = {s['c']: {q: v for q, v in s['rq'].items() if v} for s in cos}
    y = {c: rev_yoy(r) for c, r in rev.items()}
    site = {s['c']: site_errors(export_quarters(s, data['months'], data['fx']), s['nc'], rev[s['c']]) for s in cos if s.get('nc') and not s['nc'].get('range')}
    elapsed = (asof - qstart(cur)).days + 1
    check = max((d for d in CHECK if d <= elapsed), default=None)
    qs = [shift(cur, -i) for i in range(48, -1, -1)]
    past_q = [q for q in qs if q < cur]
    feats = features(daily, past_q, check or 90)
    judged = judge(feats, y, site, flips)
    now = features(daily, [cur], elapsed)                       # 이번 분기는 지난 날 전부
    rows = []
    for s in cos:
        c, r = s['c'], rev[s['c']]
        done = max(r)
        q = shift(done, 1)
        nc = s.get('nc') if s.get('nc') and not s['nc'].get('range') else None
        row = {'c': c, 'n': s['n'], 'q': q, 'stale': q < shift(cur, -1), 'unit': r[done] < REV_MIN, 'tests': [], 'est': None}
        rows.append(row)
        for t in judged:
            if t['c'] == c:
                row['tests'].append({k: (round(v, 4) if isinstance(v, float) else v) for k, v in t.items() if k not in ('c', 'dx', 'err')})
        base = r.get(shift(q, -4))
        if row['stale'] or row['unit'] or not base or done not in y[c]:
            continue
        naive_err = {t: math.exp(y[c][shift(t, -1)] - y[c][t]) - 1 for t in y[c] if shift(t, -1) in y[c]}
        flow = nc and (nc.get('est_flow') or nc.get('est'))          # 본판 est 는 이미 직전 전년비와 섞은 값 → 섞기 전 값으로
        if flow and nc['q'] == q and len(site.get(c, {})) >= 4:
            parts = [('수출 추정', math.log(flow / base), site[c]), ('직전 전년비', y[c][done], naive_err)]
        else:
            parts = [('직전 전년비', y[c][done], naive_err)]
        n0 = len(parts)
        for t in judged:
            if t['c'] != c or not t['ok'] or (q == cur and check is None):
                continue
            f = {**feats[t['src']].get(c, {}), **(now[t['src']].get(c, {}) if q == cur else {})}
            dx = diff(f, t['lag']).get(q)
            b = coef(c, q, t['dx'], {k: diff(m) for k, m in y.items()})
            if dx is not None and b is not None:
                parts.append((f"{IND[t['src']]}·{'같은 분기' if t['lag'] == 0 else '한 분기 앞'}", y[c][done] + b * cap(dx), t['err']))
        g, w, past = combine(parts)
        row.update({'info': 'trend' if len(parts) > n0 else 'export' if n0 == 2 else 'none', 'base_est': round(base * math.exp(combine(parts[:n0])[0]), 2), 'est': round(base * math.exp(g), 2), 'yoy': round(math.exp(g) - 1, 4),
                    'parts': [{'k': p[0], 'g': round(math.exp(p[1]) - 1, 4), 'w': round(a, 3)} for p, a in zip(parts, w)]})
        row['past'] = [{'q': t, 'est': round(r[t] * (1 + past[t]), 1), 'act': r[t]} for t in sorted(past)[-4:]]
        errs = [abs(e) for e in past.values()]
        if len(errs) >= N_OOS:
            h = quantile(errs, COVER)
            row.update({'n_err': len(errs), 'mae': round(mae(errs), 4), 'band': round(h, 4), 'lo': round(row['est'] / (1 + h), 2), 'hi': round(row['est'] / (1 - h), 2) if h < .9 else None})
        cn = (s.get('cnsq') or {}).get(q)
        if cn and cn[0]:
            row['cns'], row['gap'] = cn[0], round(row['est'] / cn[0] - 1, 4)
            row['outside'] = bool(row.get('lo') and (cn[0] < row['lo'] or (row.get('hi') and cn[0] > row['hi'])))
        sq = sorted(set(site.get(c, {})) & set(naive_err))
        if len(sq) >= N_OOS:
            mix = combine([('', 0, site[c]), ('', 0, naive_err)])[2]
            row['site_vs_naive'] = {'n': len(sq), 'mix': round(mae([mix[t] for t in sq]), 4), 'site': round(mae([site[c][t] for t in sq]), 4), 'naive': round(mae([naive_err[t] for t in sq]), 4)}
    tested = [t for t in judged if t['p'] is not None]
    panel = []                                                  # 지표 × 시차마다 회사 평균 오차 (개별 판정과 별개로 보는 참고)
    for src in IND:
        for lag in LAGS:
            g = [t for t in tested if (t['src'], t['lag']) == (src, lag)]
            if g:
                panel.append({'src': src, 'lag': lag, 'n': len(g), 'win': sum(t['mae'] < t['naive'] for t in g),
                              'mae': round(statistics.mean(t['mae'] for t in g), 4), 'naive': round(statistics.mean(t['naive'] for t in g), 4)})
    return {'asof': asof.isoformat(), 'q': cur, 'elapsed': elapsed, 'check': check, 'n_cand': len(judged), 'n_tested': len(tested), 'panel': panel,
            'n_ok': sum(t['ok'] for t in judged), 'rule': {'n_oos': N_OOS, 'skill': SKILL, 'fdr': FDR, 'cover': COVER}, 'rows': rows}


def save(d: dict, path: Path = NC.DB) -> None:
    c = NC.connect(path)
    c.execute('CREATE TABLE IF NOT EXISTS trend_est (day TEXT, code TEXT, q TEXT, est REAL, base_est REAL, lo REAL, hi REAL, cns REAL, PRIMARY KEY (day, code, q))')
    c.execute('CREATE TABLE IF NOT EXISTS trend_gate (day TEXT, code TEXT, src TEXT, lag INTEGER, n INTEGER, mae REAL, naive REAL, p REAL, ok INTEGER, why TEXT, PRIMARY KEY (day, code, src, lag))')
    for r in d['rows']:
        if r['est']:
            c.execute('INSERT OR REPLACE INTO trend_est VALUES (?,?,?,?,?,?,?,?)', (d['asof'], r['c'], r['q'], r['est'], r['base_est'], r.get('lo'), r.get('hi'), r.get('cns')))
        for t in r['tests']:
            c.execute('INSERT OR REPLACE INTO trend_gate VALUES (?,?,?,?,?,?,?,?,?,?)',
                      (d['asof'], r['c'], t['src'], t['lag'], t['n'], t.get('mae'), t.get('naive'), t['p'], int(t['ok']), t['why']))
    c.commit()
    c.close()


def load() -> tuple:
    data = json.loads(CONSUMER.read_text(encoding='utf-8'))
    items = json.loads(TREND.read_text(encoding='utf-8'))['items']
    return data, load_daily(SRC_DB, {(i['src'], i['key']): i['code'] for i in items if i['src'] in IND})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    if not (CONSUMER.exists() and TREND.exists() and SRC_DB.exists()):
        print('트렌드 엔진: 자료 없음(consumer.json·beauty_trend.json) — 건너뜀')
        return 4
    d = run(*load(), date.today())
    d['built_at'] = datetime.now().isoformat(timespec='seconds')
    print(f"트렌드 엔진: {d['q']} {d['elapsed']}일째(시험은 첫 {d['check']}일) · 후보 {d['n_cand']} · 시험 {d['n_tested']} · 채택 {d['n_ok']}")
    if a.dry:
        pc = lambda v: '   — ' if v is None else f'{v:6.1%}'
        ts = [(r['n'], t) for r in d['rows'] for t in r['tests']]
        for n, t in sorted(ts, key=lambda x: (x[1]['p'] is None, x[1]['p'] or 0)):
            print(f"  {n[:9]:10s}{IND[t['src']]:9s} 시차{t['lag']} n={t['n']:2d} 모형 {pc(t.get('mae'))} 단순 {pc(t.get('naive'))} 수출 {pc(t.get('site'))} p={t['p'] if t['p'] is not None else '—'} {'채택' if t['ok'] else t['why']}")
        print('\n  회사        분기     추정     80% 범위        컨센     차이   수출모형 vs 단순(오차)')
        for r in d['rows']:
            if r['est']:
                v = r.get('site_vs_naive')
                print(f"  {r['n'][:9]:10s} {r['q']} {r['info']:6s} {r['est']:>9,.0f} {str(r.get('lo')):>9}~{str(r.get('hi')):>9} {str(r.get('cns')):>9} {pc(r.get('gap'))} {'밖' if r.get('outside') else '  '} {pc(v['site']) + ' / ' + pc(v['naive']) + ' n=' + str(v['n']) if v else ''}")
            else:
                print(f"  {r['n'][:9]:10s} {r['q']} — {'매출 자료가 늦음' if r['stale'] else '매출 단위 확인 필요' if r['unit'] else '전년 값 없음'}")
        return 0
    OUT.write_text(json.dumps(d, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    save(d)
    return 0


if __name__ == '__main__':
    sys.exit(main())
