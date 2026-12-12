"""
db/dart_fs.db(원본 줄) + ratios.py(계산) → public/data/ratios.json. 종료 코드 0 정상, 4 원본이 아직 없음

  python3 build_ratios.py

원본(DB)과 계산값(JSON)은 따로 둔다. JSON 에는 산식 버전과 배지 기준을 함께 적는다.
원화가 아닌 재무제표(잉글우드랩 = USD)는 비율은 그대로 쓰고 금액(영업이익)만 consumer.json 의 월평균 환율로 원화 환산한다.
"""
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import collect_dart_fs as F
import ratios as R

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'public' / 'data' / 'ratios.json'
CONSUMER = ROOT / 'public' / 'data' / 'consumer.json'
NODE_COLS = ('gross_margin', 'op_margin', 'dso', 'dio', 'dpo', 'debt_ratio', 'current_ratio', 'roe')
NODES = ('원료·소재', '용기·부자재', 'ODM·OEM', '브랜드', '유통·플랫폼')      # 밸류체인 앞 → 뒤


def load(c: sqlite3.Connection, code: str) -> tuple:
    """→ ({'CFS': {(year, reprt): extract()}, 'OFS': {...}}, {fs: 통화})"""
    raw, cur = {}, {}
    for year, reprt, fs, sj, aid, nm, v, va, ccy in c.execute(
            'SELECT year, reprt, fs, sj, account_id, account_nm, cur, cur_add, currency FROM fs_line WHERE code=? ORDER BY year, reprt, fs, sj, ord', (code,)):
        raw.setdefault((fs, year, reprt), []).append({'sj': sj, 'account_id': aid, 'account_nm': nm, 'cur': v, 'cur_add': va})
        cur[fs] = ccy
    out = {'CFS': {}, 'OFS': {}}
    for (fs, year, reprt), lines in raw.items():
        out[fs][(year, reprt)] = R.extract(lines)
    return out, cur


def fx_rates() -> dict:
    """{'2026-09': 원/달러} — consumer.json 의 월 환율"""
    try:
        d = json.loads(CONSUMER.read_text(encoding='utf-8'))
        return dict(zip(d['months'], d['fx']))
    except (OSError, ValueError, KeyError):
        return {}


def ttm_fx(rates: dict, q: str):
    """그 분기까지 12개월의 평균 환율 (없는 달은 빼고, 하나도 없으면 None)"""
    y, n = int(q[:4]), int(q[5])
    months = [f'{(y * 12 + n * 3 - 1 - i) // 12}-{(y * 12 + n * 3 - 1 - i) % 12 + 1:02d}' for i in range(12)]
    v = [rates[m] for m in months if rates.get(m)]
    return sum(v) / len(v) if v else None


def r4(v):
    return None if v is None else round(v, 4)


def build(c: sqlite3.Connection, stocks: list, rates: dict) -> dict:
    rows = []
    for s in stocks:
        data, ccy = load(c, s['code'])
        r = R.company(data, s.get('stage') or '')
        if not r:
            continue
        money = ccy.get(r['fs'], 'KRW')
        rate = 1 if money == 'KRW' else ttm_fx(rates, r['q']) if money == 'USD' else None
        for side in ('m', 'prev'):
            v = r[side].get('op_amt')
            r[side]['op_amt'] = None if v is None or not rate else round(v * rate / 1e8, 1)          # 억원
        rows.append({'c': s['code'], 'n': s['name'], 'sector': s['sector'], 'stage': s['stage'], 'q': r['q'], 'fs': r['fs'],
                     **({'ccy': money} if money != 'KRW' else {}),
                     'm': {k: r4(v) for k, v in r['m'].items()}, 'prev': {k: r4(v) for k, v in r['prev'].items()},
                     'nm': r['nm'], **({'wide': r['wide']} if r['wide'] else {}), 'flags': r['flags']})
    cos = [x for x in rows if x['sector'] == '화장품']
    order = [n for n in NODES if any(x['stage'] == n for x in cos)] + sorted({x['stage'] for x in cos} - set(NODES))
    nodes = [{'stage': n, 'n': sum(x['stage'] == n for x in cos), 'med': {k: r4(v) for k, v in R.medians([x for x in cos if x['stage'] == n], NODE_COLS).items()}}
             for n in order]
    return {'built_at': datetime.now().isoformat(timespec='seconds'), 'version': R.FORMULA_VERSION,
            'thresholds': R.THRESHOLDS, 'nodes': nodes, 'rows': rows}


def main() -> int:
    if not F.DB.exists():
        print('재무제표 원본(db/dart_fs.db)이 아직 없음 — 건너뜀')
        return 4
    c = sqlite3.connect(f'file:{F.DB}?mode=ro', uri=True)
    stocks = json.loads((ROOT / 'consumer_assets.json').read_text(encoding='utf-8'))['stocks']
    d = build(c, stocks, fx_rates())
    if not d['rows']:
        print('계산할 종목이 없음 — 직전 결과 유지')
        return 4
    OUT.write_text(json.dumps(d, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f"ratios.json: {len(d['rows'])}/{len(stocks)}종목 · 화장품 노드 {len(d['nodes'])} · 배지 {sum(len(x['flags']) for x in d['rows'])}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
