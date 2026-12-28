"""
수출로 본 분기 매출 추정판 (2026-12-07, 세종데이터 '수출 기반 분기 추정' 구조 참고 — 숫자·문장은 옮기지 않고 계산은 직접)

consumer.py 의 프리뷰(회사 수출로 확인된 흐름만, 7곳 남짓)를 넓히고, 추정을 달마다 기록해 상향·하향과 적중을 본다.

계산 (종목마다, 실적이 아직 안 나온 가장 최근 분기 q)
  ① 수출 쪽   E = 전년 같은 분기 매출 × (1 + a + b × 수출 전년비)        ← consumer.estimate (지난 12분기 직선)
     덜 찬 분기는 들어온 달 × (전년 같은 분기 합 ÷ 전년 같은 달 합)으로 분기 수출을 늘려 넣는다 (consumer.partial_quarter)
  ② 계절 쪽   S = 전년 같은 분기 매출 × (1 + 최근 4분기 매출 전년비)      ← 수출을 안 보고 작년 같은 분기와 최근 추세만
  ③ 섞기      추정 = w × E + (1 − w) × S
     w = 1                         회사 수출로 확인된 흐름 (상관 ≥ 0.6 · 8분기 이상 · 수출 ÷ 매출 10~120%)
     w = (상관 − 0.3) ÷ 0.3         상관 0.3~0.6 이고 나머지 조건은 같은 흐름 — 수출과 덜 같이 움직일수록 계절 쪽을 더 믿는다
     그 밖(상관 0.3 미만·수출이 너무 작거나 큼·분기 부족)은 판에 넣지 않는다
  ③-2 화장품만  추정 = 위 추정과 '직전 분기 전년비 그대로'를 과거 오차 제곱의 역수로 가중해 섞는다 (with_prev, 2026-12-12)
     과거 분기를 그 전 자료로 다시 계산한 평균 오차 — 화장품 9곳(113분기): 수출 추정 9.8% · 직전 8.7% · 섞기 8.2%
     그 밖 11곳(132분기, 식음료·의료기기): 수출 추정 10.2% · 직전 14.4% · 섞기 10.7% → 섞으면 나빠져서 그대로 둔다
  ④ 범위      전년 같은 분기 대비 −70% 미만이거나 +100% 넘으면 숫자를 숨기고 '범위 밖'으로만 적는다(순위·합계에서 뺌)
  ⑤ 공시 우선 q 의 실적이 공시되면 추정 대신 실제 — 다음 분기로 넘어간다

기록 db/nowcast.db
  est(asof, code, q, est, yoy, w, months, at) — asof = 반영한 마지막 수출 달. 같은 달에 다시 빌드하면 덮어쓴다.
  상향·하향 = 같은 q 를 지난 asof 기록과 비교 / 적중 = 실적이 나온 q 의 마지막 기록(공시 전 마지막 추정)과 실제.
  저장 기록이 아직 없는 분기는 '되맞춤'(그 분기 전 자료로 다시 계산, 수출은 확정치)으로 참고만 보여 준다.
"""

import math
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import consumer as K

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'db' / 'nowcast.db'
R_LOW = 0.3                 # 이 상관 미만이면 수출을 섞지 않는다 (판에서 뺀다)
LO, HI = -0.70, 1.00        # 전년 같은 분기 대비 이 범위 밖이면 숫자를 숨긴다
MIX_SECTORS = ('화장품',)   # '직전 분기 전년비'와 섞는 업종 — 과거 시험에서 오차가 줄어든 곳만
REV_MIN = 0.02              # 지난 기록 대비 이만큼(2%) 넘게 바뀌어야 상향·하향으로 친다


# ---------- 계산 ----------
def weight(r: Optional[float], nq: int, cover: Optional[float]) -> Optional[float]:
    """수출 쪽 가중치 w (판에 못 넣으면 None)"""
    if r is None or nq < K.MIN_NQ or cover is None or not (K.COVER_MIN <= cover <= K.COVER_MAX):
        return None
    if r >= K.R_OK:
        return 1.0
    if r > R_LOW:
        return (r - R_LOW) / (K.R_OK - R_LOW)
    return None


def trail_growth(rev_q: Dict[str, float], before: str) -> Optional[float]:
    """before 분기 전까지 최근 4분기 매출 합 ÷ 그 전년 4분기 합 − 1"""
    qs = [q for q in sorted(rev_q) if q < before][-4:]
    if len(qs) < 4 or any(K.prev_year(q) not in rev_q for q in qs):
        return None
    prev = sum(rev_q[K.prev_year(q)] for q in qs)
    return sum(rev_q[q] for q in qs) / prev - 1 if prev > 0 else None


def season(rev_q: Dict[str, float], q: str) -> Optional[dict]:
    """② 계절 쪽 추정 → {est, g}"""
    base = rev_q.get(K.prev_year(q))
    g = trail_growth(rev_q, q)
    if not base or base <= 0 or g is None:
        return None
    return {'est': base * (1 + g), 'g': g}


def blend(exp_q: Dict[str, float], rev_q: Dict[str, float], q: str, w: float) -> Optional[dict]:
    """①②③ — exp_q 에는 q 의 (어림) 분기 수출이 들어 있어야 한다"""
    base = rev_q.get(K.prev_year(q))
    if not base or base <= 0:
        return None
    e = K.estimate(exp_q, rev_q, q) if w > 0 else None
    s = season(rev_q, q) if w < 1 else None
    if w > 0 and not e:
        return None
    if w < 1 and not s:
        if not e:
            return None
        w = 1.0                                   # 계절 쪽을 못 내면 수출 쪽만 (w 를 1 로 적어 둔다)
    est = (w * e['est'] if e else 0) + ((1 - w) * s['est'] if s else 0)
    yoy = est / base - 1
    out = {'q': q, 'w': round(w, 3), 'base': base, 'x': e['x'] if e else None, 'g_exp': e['g'] if e else None,
           'est_exp': e['est'] if e else None, 'g_season': s['g'] if s else None, 'est_season': s['est'] if s else None,
           'a': e['a'] if e else None, 'b': e['b'] if e else None, 'r2': e['r2'] if e else None, 'n': e['n'] if e else None,
           'x_lo': e['x_lo'] if e else None, 'x_hi': e['x_hi'] if e else None, 'pts4': e['pts4'] if e else None}
    if yoy < LO or yoy > HI:
        return {**out, 'est': None, 'yoy': None, 'range': True}
    return {**out, 'est': est, 'yoy': yoy, 'range': False}


def combine(parts: list) -> tuple:
    """parts = [(이름, 로그 성장률, {q: 과거 오차})] → (로그 성장률, 가중치, 과거 오차). 공통 시험 분기의 오차 제곱 역수로 가중.
    과거 오차도 그 분기 전 오차만으로 가중을 다시 정해 계산한다"""
    qs = sorted(set.intersection(*(set(p[2]) for p in parts)))

    def weights(use):
        if len(use) < 4:
            return [1 / len(parts)] * len(parts)
        v = [1 / max(sum(p[2][q] ** 2 for q in use) / len(use), 1e-6) for p in parts]
        return [x / sum(v) for x in v]

    w = weights(qs)
    past = {}
    for i, q in enumerate(qs):
        wq = weights(qs[:i])
        past[q] = math.exp(sum(a * math.log(1 + p[2][q]) for a, p in zip(wq, parts))) - 1
    return sum(a * p[1] for a, p in zip(w, parts)), w, past


def prev_q(q: str) -> str:
    return f'{int(q[:4]) - 1}Q4' if q[5] == '1' else f'{q[:5]}{int(q[5]) - 1}'


def rev_growth(rev_q: Dict[str, float], q: str) -> Optional[float]:
    a, b = rev_q.get(q), rev_q.get(K.prev_year(q))
    return a / b - 1 if a and b and a > 0 and b > 0 else None


def with_prev(b: dict, exp_q: Dict[str, float], rev_q: Dict[str, float], k: int = 4) -> dict:
    """③-2 blend 결과에 '직전 분기 전년비 그대로'를 섞는다 → est·yoy 를 바꾸고 섞기 전 값은 est_flow·yoy_flow 로 남긴다.
    과거 분기의 두 오차(그 분기 전 자료로만 계산)로 무게를 정한다. 견줄 분기가 4개보다 적으면 반반. 못 섞으면 그대로(mix_w None)"""
    q, g1 = b['q'], rev_growth(rev_q, prev_q(b['q']))
    none = {**b, 'est_flow': b['est'], 'yoy_flow': b['yoy'], 'g_prev': g1, 'mix_w': None, 'mix': None}
    if b['est'] is None or g1 is None:
        return none
    prior = {x: v for x, v in rev_q.items() if x < q}
    flow = {h['q']: h['est'] / h['act'] - 1 for h in backcast(exp_q, prior, b['w'], k=40) if h['act'] > 0}
    prev = {}
    for x in flow:
        g, act = rev_growth(prior, prev_q(x)), rev_growth(prior, x)
        if g is not None and act is not None:
            prev[x] = (1 + g) / (1 + act) - 1
    g, w, past = combine([('수출 추정', math.log(b['est'] / b['base']), flow), ('직전', math.log(1 + g1), prev)])
    yoy = math.exp(g) - 1
    mean = lambda e: sum(abs(e[x]) for x in past) / len(past) if past else None
    mix = {'n': len(past), 'mae': mean(past), 'mae_flow': mean(flow), 'mae_prev': mean(prev)}
    hist = [{'q': x, 'est': rev_q[x] * (1 + past[x]), 'act': rev_q[x], 'yoy': rev_q[x] * (1 + past[x]) / rev_q[K.prev_year(x)] - 1,
             'act_yoy': rev_growth(rev_q, x)} for x in sorted(past)[-k:]]
    out = {**none, 'mix_w': round(w[0], 3), 'mix': mix, 'past': hist}
    if yoy < LO or yoy > HI:
        return {**out, 'est': None, 'yoy': None, 'range': True}
    return {**out, 'est': b['base'] * (1 + yoy), 'yoy': yoy}


def target(ms: List[str], krw: List[Optional[float]], exp_q: Dict[str, float], rev_q: Dict[str, float]):
    """실적이 아직 없는 가장 최근 분기 → (q, 그 분기 수출을 넣은 exp_q, 들어온 달 수). 없으면 None"""
    part = K.partial_quarter(ms, krw)
    if part and part[0] not in rev_q:
        return part[0], {**exp_q, part[0]: part[1]}, part[2]
    todo = [q for q in sorted(exp_q) if q not in rev_q]
    return (todo[-1], exp_q, 3) if todo else None


def backcast(exp_q: Dict[str, float], rev_q: Dict[str, float], w: float, k: int = 4) -> List[dict]:
    """되맞춤: 실적이 있는 최근 k 분기를 그 분기 전 자료로 다시 계산 → [{q, est, act, yoy, act_yoy}]"""
    out = []
    for q in [q for q in sorted(set(exp_q) & set(rev_q))][-k:]:
        prior = {x: v for x, v in rev_q.items() if x < q}
        b = blend(exp_q, prior, q, w)
        base = rev_q.get(K.prev_year(q))
        if b and b['est'] and base:
            out.append({'q': q, 'est': b['est'], 'act': rev_q[q], 'yoy': b['yoy'], 'act_yoy': rev_q[q] / base - 1})
    return out


def eta(ym: str) -> str:
    """'2026-11' 월 확정치가 나올 때 — 관세청 품목별 확정치는 다음 달 15일 무렵"""
    y, m = int(ym[:4]), int(ym[5:7])
    return f'{1 if m == 12 else m + 1}월 중순'


def progress(q: str, last_ym: str) -> List[dict]:
    """분기의 세 달 → [{ym, done, eta}]"""
    y, m0 = int(q[:4]), (int(q[5]) - 1) * 3
    out = []
    for i in (1, 2, 3):
        ym = f'{y}-{m0 + i:02d}'
        out.append({'ym': ym, 'done': ym <= last_ym, 'eta': None if ym <= last_ym else eta(ym)})
    return out


def median(v: List[float]) -> Optional[float]:
    a = sorted(v)
    if not a:
        return None
    n = len(a)
    return a[n // 2] if n % 2 else (a[n // 2 - 1] + a[n // 2]) / 2


# ---------- 기록 ----------
def connect(path: Path = DB) -> sqlite3.Connection:
    path.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(str(path), timeout=30)
    c.execute('CREATE TABLE IF NOT EXISTS est (asof TEXT, code TEXT, q TEXT, est REAL, yoy REAL, w REAL, months INTEGER, at TEXT, '
              'PRIMARY KEY (asof, code, q))')
    return c


def save(c: sqlite3.Connection, asof: str, rows: List[dict]) -> int:
    """rows: [{c, q, est, yoy, w, months}] (범위 밖은 est None 으로 남긴다 — 뒤에 '범위 밖이었다'도 기록)"""
    at = datetime.now().isoformat(timespec='seconds')
    c.executemany('INSERT OR REPLACE INTO est VALUES (?,?,?,?,?,?,?,?)',
                  [(asof, r['c'], r['q'], r['est'], r['yoy'], r['w'], r['months'], at) for r in rows])
    c.commit()
    return len(rows)


def revisions(c: sqlite3.Connection, asof: str) -> dict:
    """이번 asof 와, 같은 분기를 추정한 바로 전 asof 기록 비교 → {code: {prev_asof, prev, chg}}"""
    out = {}
    for code, q, est in c.execute('SELECT code, q, est FROM est WHERE asof = ?', (asof,)).fetchall():
        row = c.execute('SELECT asof, est FROM est WHERE code = ? AND q = ? AND asof < ? ORDER BY asof DESC LIMIT 1',
                        (code, q, asof)).fetchone()
        if row and row[1] and est:
            out[code] = {'prev_asof': row[0], 'prev': row[1], 'chg': est / row[1] - 1}
    return out


def accuracy(c: sqlite3.Connection, actual: Dict[str, Dict[str, float]]) -> dict:
    """저장한 추정 중 실적이 나온 분기 → 분기마다 {q, n, hit, mae, rows}.
    actual = {code: rev_q}. 그 분기의 마지막 기록(공시 전 마지막 추정)을 쓴다. 범위 밖으로 숨긴 것은 뺀다."""
    last = {}
    for asof, code, q, est in c.execute('SELECT asof, code, q, est FROM est ORDER BY asof'):
        last[(code, q)] = (asof, est)
    by_q = {}
    for (code, q), (asof, est) in last.items():
        rq = actual.get(code) or {}
        base = rq.get(K.prev_year(q))
        if est is None or q not in rq or not base:
            continue
        by_q.setdefault(q, []).append({'c': code, 'asof': asof, 'est': est, 'act': rq[q],
                                       'yoy': est / base - 1, 'act_yoy': rq[q] / base - 1, 'err': est / rq[q] - 1})
    return {q: summarize(q, rows) for q, rows in sorted(by_q.items())}


def summarize(q: str, rows: List[dict]) -> dict:
    """방향 적중(늘지·줄지)과 절대 오차 중앙값"""
    hit = sum(1 for r in rows if (r['yoy'] >= 0) == (r['act_yoy'] >= 0))
    return {'q': q, 'n': len(rows), 'hit': hit, 'mae': median([abs(r['est'] / r['act'] - 1) for r in rows])}
