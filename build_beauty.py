#!/usr/bin/env python3
"""화장품 탭 자료 — public/data/beauty.json.

세 가지만 답한다: 수요는 늘고 있나 / 그 수요가 밸류체인 어디의 매출로 잡히나 / 다음 분기는 컨센서스와 다른가.
문장은 손으로 쓰지 않고 아래 규칙이 숫자에서 만든다(다음 달 숫자가 바뀌면 문장도 바뀐다). 노드의 '하는 일/반응하는 구조'만
고정 설명이며, 데이터로 검증한 것이 아니라고 화면에 적는다. 자료가 없으면 없다고 적고 채우지 않는다.

입력(모두 읽기만): public/data/consumer.json, public/data/ratios.json, db/trade.db(DART 가동률/매출처/판매채널, Comtrade, KOSIS),
범스보드 db/fund.db(사업부별 매출 — 콜마/LG생활건강/아모레의 화장품 부문, 판관비 항목)

    python3 build_beauty.py
"""

import json
import sqlite3
import sys
from datetime import datetime
from zoneinfo import ZoneInfo
from statistics import median

import brands
import consumer as K
import dash
import fundamentals
import signals

ROOT = dash.ROOT
DATA = ROOT / 'public' / 'data'
KST = ZoneInfo('Asia/Seoul')


def kst_now():
    """built_at 용 한국 시각. 실행 환경 시간대와 무관하게 +09:00 오프셋을 명시한다(UTC 서버에서 9시간 이른 값이 찍히던 문제)."""
    return datetime.now(KST)


STAGES = ['원료/소재', '용기/부자재', 'ODM/OEM', '브랜드', '유통/플랫폼']          # 만드는 순서 — 먼저 움직인다는 뜻이 아니다
CATS = ['skin', 'color', 'mask', 'hair', 'cleanse']                              # 화장품 완제품 수출 (기기/용기 제외)
# 여러 사업이 섞인 회사: 화장품 부문 매출만 쓴다 (fund.db seg:rev 의 label 안에 든 글자)
SEGMENT = {'161890': ('화장품', '화장품 부문만 (제약/패키징 뺌)'), '051900': ('Beauty', 'Beauty 부문만 (생활용품/음료 뺌)'),
           '090430': ('화장품', '화장품 사업부문만')}
# 노드 합계/중앙값에서 빼는 회사와 이유
EXCLUDE = {'086450': '제약이 대부분이라 화장품 매출만 따로 떼지 못함', '018250': '올해 3분기 화장품 부문 값이 없음 (생활용품 혼재)',
           '950140': '코스메카코리아 연결 매출에 이미 들어 있음'}
REPORTERS = [('JP', '일본'), ('UK', '영국'), ('CA', '캐나다'), ('AU', '호주')]
FAST, GAP = 0.05, 0.05          # 가속/둔화, 쏠림을 말하는 문턱 (5%p)

NODE_TEXT = {
    '원료/소재': {'role': '자외선 차단/기능성 원료를 만들어 ODM/브랜드에 댄다', 'driver': 'ODM 생산량, 새 원료 채택',
              'react': 'ODM 생산이 늘면 원료 발주가 늘어난다', 'next': '4분기 원료 매출이 ODM 만큼 따라오는지',
              'missing': '원료 단가, 고객 비중, 회사별 화장품 원료 매출 비중'},
    '용기/부자재': {'role': '펌프/튜브/견본 용기를 만든다', 'driver': '신제품/리뉴얼 수, ODM 생산량',
               'react': '신제품이 나오면 용기 발주가 먼저 필요해진다', 'next': '가동률과 수출 경로 비중',
               'missing': '용기 단가, 신제품 수, 연우만의 매출(콜마 패키징 부문으로만 공시)'},
    'ODM/OEM': {'role': '브랜드가 맡긴 제품을 개발해 만든다', 'driver': '고객 브랜드의 발주, 수출 물량',
                'react': '고객 브랜드가 잘 팔리면 발주가 늘고 가동률이 오른다', 'next': '가동률/증설 계획, 상위 고객 비중',
                'missing': '수주잔고, 증설 계획, 코스맥스/코스메카의 고객 비중, 코스맥스 가동률(공시에 비율이 없음)'},
    '브랜드': {'role': '제품을 기획해 자기 이름으로 판다', 'driver': '해외 채널 확대, 마케팅 지출',
            'react': '수출/채널 판매가 매출에 잡히고, 마케팅비와 재고가 이익을 가른다', 'next': '재고일수, 광고비/판매수수료 비율, 채널 비중',
            'missing': '에이피알/에이블씨엔씨 밖의 광고비/수수료, 나라별 매출, 국내 유통점 판매량'},
    '유통/플랫폼': {'role': '브랜드 제품을 사서 해외 바이어에게 도매/소매한다', 'driver': '해외 바이어의 재고 보충 주문',
               'react': '바이어가 재고를 채울 때 늘고, 재고를 줄일 때 함께 준다', 'next': '지역별 매출, 바이어 재고 조정 신호',
               'missing': '해외 소매점 재고, 면세점 매출, 올리브영(비상장)'},
}


def ro(path):
    return sqlite3.connect(f'file:{path}?mode=ro', uri=True)


def yoy(now, ago):
    return now / ago - 1 if now is not None and ago else None


def pct(v, nd=0, sign=True):
    return '–' if v is None else f'{v * 100:+.{nd}f}%' if sign else f'{v * 100:.{nd}f}%'


def prev_q(q, back=1):
    n = int(q[:4]) * 4 + int(q[-1]) - 1 - back
    return f'{n // 4}Q{n % 4 + 1}'


def year_ago(q):
    return prev_q(q, 4)


# ---------- 회사별 분기 매출 (섞인 회사는 화장품 부문) ----------
def segment_quarters(con, code, word):
    """fund.db 의 사업부 누적 매출(1~3/6/9/12월) → 분기 매출 {q: 억원}. 같은 기간은 가장 나중 보고서 값(정정/재편 반영).
    앞 누적이 뒤 누적보다 나중에 다시 나뉘었으면(LG생활건강 2025: 연간은 재편 전, 3분기 누적은 재편 후) 그 분기는 만들지 않는다."""
    hist = {}
    for start, end, value, rcept in con.execute(
            "select start, end, value, rcept_no from fund_fact where code=? and topic='seg:rev' and basis!='S' and label like ? "
            "and substr(start, 6) = '01-01' order by rcept_no", (code, f'%{word}%')):
        hist.setdefault((int(end[:4]), int(end[5:7]) // 3), []).append((rcept, value))
    out = {}
    for (y, n), rows in hist.items():
        rcept, value = rows[-1]
        if n == 1:
            out[f'{y}Q1'] = value
        elif (y, n - 1) in hist:
            before = hist[(y, n - 1)]
            known = [v for r, v in before if r <= rcept]          # 뒤 누적을 낼 때 알던 앞 누적
            if not known or abs(known[-1] - before[-1][1]) <= abs(before[-1][1]) * 0.001:
                out[f'{y}Q{n}'] = value - before[-1][1]
    return out


def restated(con, code, rq):
    """1년 전 분기 매출이 올해 보고서에서 정정됐으면 그 값을 쓴다 (에이블씨엔씨 2025Q3). 크게 어긋나는 값(단위/기준이 다름)은 무시."""
    if not rq:
        return rq
    q = year_ago(max(rq))
    y, n = int(q[:4]), int(q[-1])
    if q not in rq or n == 4:
        return rq
    row = con.execute("select value from fund_fact where code=? and basis='C' and topic='is' and item='rev' and start=? and end=? order by rcept_no desc limit 1",
                      (code, f'{y}-{n * 3 - 2:02d}-01', f'{y}-{n * 3:02d}-{31 if n == 1 else 30}')).fetchone()
    return {**rq, q: row[0]} if row and rq[q] and 0.8 <= row[0] / rq[q] <= 1.25 else rq


def revenue(stock, seg):
    """노드 계산에 쓰는 분기 매출과 그 근거 글. 부문 값에 그 분기와 1년 전이 다 있을 때만 부문을 쓴다."""
    rq = stock.get('rq') or {}
    q = max(rq) if rq else None
    if stock['c'] in SEGMENT and q and q in seg and year_ago(q) in seg:
        return seg, SEGMENT[stock['c']][1]
    return rq, None


def node_stats(firms, q):
    """노드 합계/중앙값 전년비. 그 분기와 1년 전이 다 있고 EXCLUDE 가 아닌 회사만."""
    use = [f for f in firms if f['c'] not in EXCLUDE and f['rev'].get(q) and f['rev'].get(year_ago(q))]
    if not use:
        return None
    now = sum(f['rev'][q] for f in use)
    ago = sum(f['rev'][year_ago(q)] for f in use)
    each = [yoy(f['rev'][q], f['rev'][year_ago(q)]) for f in use]
    top = max(use, key=lambda f: f['rev'][q] - f['rev'][year_ago(q)])
    inc = now - ago
    return {'n': len(use), 'sum': yoy(now, ago), 'med': median(each), 'down': sum(1 for v in each if v < 0),
            'top': top['n'], 'top_share': (top['rev'][q] - top['rev'][year_ago(q)]) / inc if inc > 0 else None,
            'rest': yoy(now - top['rev'][q], ago - top['rev'][year_ago(q)])}


# ---------- 수요 ----------
def month_sum(values, end, n=3):
    xs = values[end - n:end]
    return sum(xs) if len(xs) == n and all(x is not None for x in xs) else None


def export_quarters(groups, months):
    """화장품 완제품 수출의 분기 전년비 {q: 전년비} — 석 달이 다 있는 분기만."""
    tot = {}
    for g in groups:
        if g['id'] not in CATS:
            continue
        for m, v in zip(months, g['usd']):
            if v is not None:
                q = f'{m[:4]}Q{(int(m[5:7]) - 1) // 3 + 1}'
                tot.setdefault(q, {}).setdefault(m, 0)
                tot[q][m] += v
    full = {q: sum(v.values()) for q, v in tot.items() if len(v) == 3}
    return {q: yoy(v, full.get(year_ago(q))) for q, v in sorted(full.items()) if full.get(year_ago(q))}


def month_yoy(groups, months, ym):
    """그 달 화장품 완제품 수출의 전년비 (확정치)."""
    def total(m):
        if m not in months:
            return None
        xs = [g['usd'][months.index(m)] for g in groups if g['id'] in CATS]
        return sum(xs) if xs and all(x is not None for x in xs) else None
    return yoy(total(ym), total(f'{int(ym[:4]) - 1}{ym[4:]}'))


def monthly_series(groups, months, n=36):
    """대표 차트용 월별 화장품 완제품 수출(확정치, 달러). 다섯 품목 중 하나라도 비면 그 달은 None."""
    ids = [g for g in groups if g['id'] in CATS]
    tot = []
    for i in range(len(months)):
        xs = [g['usd'][i] for g in ids]
        tot.append(sum(xs) if xs and all(x is not None for x in xs) else None)
    return {'months': months[-n:], 'usd': tot[-n:]}


def import_share(con, reporter):
    last = con.execute('select max(ym) from imp where reporter=?', (reporter,)).fetchone()[0]
    if not last:
        return None
    y, m = int(last[:4]), int(last[5:7])
    months = [f'{(y * 12 + m - 1 - k) // 12}-{(y * 12 + m - 1 - k) % 12 + 1:02d}' for k in range(3)]

    def total(ms, partner):
        return con.execute(f"select sum(usd) from imp where reporter=? and partner=? and hs!='300249' and ym in ({','.join('?' * len(ms))})",
                           (reporter, partner, *ms)).fetchone()[0]
    ago = [f'{int(x[:4]) - 1}{x[4:]}' for x in months]
    kr, world, kr0, world0 = total(months, 'KR'), total(months, 'WLD'), total(ago, 'KR'), total(ago, 'WLD')
    if not (kr and world and kr0 and world0):
        return None
    return {'ym': last, 'share': kr / world, 'prev': kr0 / world0}


def kosis_yoy(con, tbl, series):
    last = con.execute('select max(prd) from kosis_beauty where tbl=? and series=?', (tbl, series)).fetchone()[0]
    if not last:
        return None
    ago = f'{int(last[:4]) - 1}{last[4:]}'
    get = lambda p: (con.execute('select v from kosis_beauty where tbl=? and series=? and prd=?', (tbl, series, p)).fetchone() or [None])[0]
    return {'prd': last, 'yoy': yoy(get(last), get(ago))}


STACK_DEST_N = 35                  # 국가별 누적 막대는 최근 35개월(export_watch 와 같은 길이)


def stacked_cats(data):
    """품목별 누적 막대 원천: consumer.json groups 의 다섯 품목(CATS) 월간 달러, 71개월 전부. 결측은 None 그대로(반쪽 합을 만들지 않는다)."""
    series = [{'id': g['id'], 'label': g['label'], 'usd': list(g['usd'])} for i in CATS for g in data['groups'] if g['id'] == i]
    return {'months': list(data['months']), 'top': CATS[0], 'series': series}


def stack_total(series, i):
    """한 달 합계. 한 시리즈라도 None 이면 그 달 합계는 None (반쪽 합 금지)."""
    xs = [s['usd'][i] for s in series]
    return sum(xs) if xs and all(x is not None for x in xs) else None


def totals_match(a, b):
    """두 누적 묶음이 겹치는 달에서 합계가 달러 단위까지 같은지. (같은지, 비교한 달 수). 어느 한쪽 합계가 None 인 달은 비교하지 않는다."""
    ai = {m: i for i, m in enumerate(a['months'])}
    checked = 0
    for j, m in enumerate(b['months']):
        if m not in ai:
            continue
        x, y = stack_total(a['series'], ai[m]), stack_total(b['series'], j)
        if x is None or y is None:
            continue
        checked += 1
        if abs(x - y) > 1:
            return False, checked
    return checked > 0, checked


def stacked_dest_trade(data, con, n=STACK_DEST_N):
    """국가별 1순위 경로: trade.db(item, item_country) 에서 export_decomp 와 같은 규칙으로 n개월. 나라 구분은 화면의 기존 8개 그대로."""
    import export_decomp as XD
    months = list(data['months'][-n:])
    G = XD.groups()
    cos = {lb: XD.group_usd(con, G[lb], months) for lb in XD.COSMETIC}
    total = [XD.total_at(cos, i, XD.COSMETIC) for i in range(len(months))]
    hs6 = sorted({h for lb in XD.COSMETIC for h in G[lb]['hs6']})
    reg = XD.region_usd(con, hs6, months, total)
    names = [k for k, _ in XD.REGIONS] + ['그 밖']
    return {'months': months, 'top': '그 밖', 'series': [{'n': k, 'label': k, 'usd': reg[k]} for k in names]}


def stacked_dest_decomp(data):
    """국가별 대체 경로: decomp panels 의 화장품 나라별 패널(최근 24개월). trade.db 가 안 열리거나 합계 검산이 어긋날 때만 쓴다."""
    panel = next(p for p in data['decomp']['panels'] if p['title'].startswith('화장품') and '미국' in p['names'])
    series = [{'n': k, 'label': k, 'usd': list(panel['values'][k])} for k in panel['names']]
    return {'months': list(data['decomp']['months']), 'top': '그 밖', 'series': series}


def stacked(data, con):
    """demand.stacked = {cats, dest}. 확정치만 쓴다(잠정치 prelim 은 섞지 않는다).
    dest 는 trade.db 35개월을 먼저 시도하고, 실패하거나 품목 합계(cats)와 겹치는 달에서 어긋나면 decomp 패널 24개월로 바꾼다.
    어느 경로를 썼는지 dest.source 에 'trade.db' 또는 'decomp' 로 적는다."""
    cats = stacked_cats(data)
    dest, source, note = None, None, None
    try:
        dest = stacked_dest_trade(data, con)
        ok, checked = totals_match(cats, dest)
        if ok:
            source, note = 'trade.db', checked
        else:
            dest, note = None, f'합계 검산 어긋남({checked}개월 비교)'
    except Exception as e:                         # DB 없음, 표 없음, 묶음 정의 없음 등
        dest, note = None, f'{type(e).__name__}'
    if dest is None:
        dest = stacked_dest_decomp(data)
        ok, checked = totals_match(cats, dest)
        if not ok:
            return None                           # 두 경로 모두 검산 실패면 누적 막대를 내보내지 않는다(화면은 기존 대표 차트)
        source = 'decomp'
    dest['source'], dest['checked'] = source, checked
    if source == 'decomp':
        dest['fallback_reason'] = note
    return {'cats': cats, 'dest': dest}


def demand(data, con):
    months = data['months']
    panels = data['decomp']['panels']
    dest_panel = next(p for p in panels if p['title'].startswith('화장품') and '미국' in p['names'])   # 나라별 칸
    dest = []
    for name in dest_panel['names']:
        v = dest_panel['values'][name]
        now = month_sum(v, len(v))
        dest.append({'n': name, 'usd': now, 'yoy': yoy(now, month_sum(v, len(v) - 12)), 'pace': K.pace(v, data['decomp']['months'])})
    tot = sum(sum(dest_panel['values'][n][-3:]) for n in dest_panel['names'])
    tot0 = sum(sum(dest_panel['values'][n][-15:-12]) for n in dest_panel['names'])
    cats = [{'id': g['id'], 'n': g['label'], 'usd': month_sum(g['usd'], len(months)), 'yoy': g['yoy3'], 'kg': g.get('kg_yoy3'), 'price': g.get('price_yoy3'), 'pace': g.get('pace')}
            for i in CATS for g in data['groups'] if g['id'] == i]
    share = [{'cc': cc, 'n': name, **s} for cc, name in REPORTERS if (s := import_share(con, cc))]
    pre = next((g for g in (data.get('prelim') or {}).get('groups', []) if g.get('sector') == '화장품'), None)
    prelim = None
    if pre:
        ym = data['prelim']['ym']
        before = next((x['yoy'] for x in pre.get('prev') or [] if x['ym'] < ym), None)
        prelim = {'ym': ym, 'usd': pre['usd'], 'yoy': pre['yoy'], 'prev': before, 'base': month_yoy(data['groups'], months, f'{int(ym[:4]) - 1}{ym[4:]}')}
    last3 = yoy(tot, tot0)
    # 같은 석 달을 달마다의 평균 환율로 원화로 바꾼 증가율. 회사 매출은 원화라 달러 증가율만 보면 환율이 내린 해에는 크게 읽힌다
    rates = (data.get('fx') or [])[-len(next(iter(dest_panel['values'].values()))):]
    won = lambda lo, hi: sum(v * r for n in dest_panel['names'] for v, r in zip(dest_panel['values'][n][lo:hi], rates[lo:hi]) if v is not None and r)
    full = len(rates) == len(next(iter(dest_panel['values'].values()))) and all(rates[-3:]) and all(rates[-15:-12])
    krw = yoy(won(-3, None), won(-15, -12)) if full else None
    if prelim and prelim['ym'] <= data['last_ym']:
        prelim = None                                       # 확정치가 이미 나온 달의 잠정치는 쓰지 않는다
    stk = stacked(data, con)
    whole = monthly_series(data['groups'], months, n=len(months))       # 전월 대비, 직전 3개월 대비와 '평소'는 긴 기록으로 잰다
    return {'monthly': monthly_series(data['groups'], months), 'last_ym': data['last_ym'],
            'final': {'usd': tot, 'yoy': last3, 'krw_yoy': krw, 'pace': K.pace(whole['usd'], whole['months'])}, 'prelim': prelim, 'dest': dest, 'cats': cats, 'stacked': stk, 'share': share,
            'online': kosis_yoy(con, 'DT_1KE10071', 'online:계'), 'xborder': kosis_yoy(con, 'DT_1KE10081', 'xborder:합계:계'),
            'xborder_cn': kosis_yoy(con, 'DT_1KE10081', 'xborder:중국:계')}


def demand_answer(d):
    last3, pre = d['final']['yoy'], d['prelim']
    if last3 is None:
        return {'a': '자료 없음', 'why': []}
    now = pre['yoy'] if pre else last3
    before = pre.get('prev') if pre else None
    move = None if before is None else ('빨라지는 중' if pre['yoy'] - before >= FAST else '느려지는 중' if pre['yoy'] - before <= -FAST else '속도는 전달과 비슷')
    head = ('줄고 있음' if now < 0 else '늘고 있음') + (f', {move}' if move and now >= 0 else '')
    base = pre.get('base') if pre else None
    note = ', '.join(x for x in (f'전달 {pct(before)}' if pre and before is not None else '',
                                 f"1년 전 같은 달이 {pct(base)}로 낮았음" if base is not None and base < 0.1 else '') if x)
    why = [(f"{int(pre['ym'][5:])}월 잠정 {pct(pre['yoy'])}" + (f' ({note})' if note else '') + ', ' if pre else '')
           + f"{int(d['last_ym'][5:])}월까지 3개월 확정 {pct(last3)}"]
    vol = [c for c in d['cats'] if c['id'] == 'skin' and c['kg'] is not None and c['price'] is not None]
    if vol:
        c = vol[0]
        lead = '물량' if c['kg'] > c['price'] else '단가'
        why.append(f"가장 큰 품목(기초/메이크업)은 물량 {pct(c['kg'])}, 단가 {pct(c['price'])} — {lead}이 끄는 증가")
    regions = [x for x in d['dest'] if x['n'] != '그 밖' and x['yoy'] is not None]
    fast = [x for x in regions if x['yoy'] >= 0.15]
    slow = [x for x in regions if x['yoy'] < 0.15]
    if regions:
        why.append(f"지역 {len(regions)}곳 중 {len(fast)}곳이 +15% 이상" + (f" (낮은 곳: {', '.join(x['n'] + ' ' + pct(x['yoy'], 1) for x in slow)})" if slow else ''))
    if d['share']:
        up = [s for s in d['share'] if s['share'] > s['prev']]
        why.append(f"수입국 통계: {len(d['share'])}개국 중 {len(up)}개국에서 한국산 점유 상승")
    return {'a': head, 'why': why}


# ---------- 노드 ----------
def util_rows(con, code, like=None):
    """(period, label, %) — 평균가동률 행. like 는 label 에 들어야 하는 글자."""
    rows = con.execute("select period, label, v from dart_util where code=? and (col like '%가동률%' or label like '%가동률%' or label like '%가 동 률%') "
                       "order by period, rcept_no", (code,)).fetchall()
    return [r for r in rows if like is None or like in r[1]]


def latest_util(con, code, like):
    """가장 최근 값과 1년 전 값 (없으면 None)."""
    rows = util_rows(con, code, like)
    if not rows:
        return None
    by = {p: v for p, _, v in rows}
    p = max(by)
    return {'period': p, 'v': by[p] / 100, 'prev': by[f'{int(p[:4]) - 1}{p[4:]}'] / 100 if f'{int(p[:4]) - 1}{p[4:]}' in by else None}


def buyer(con, code):
    """상위 고객 비중 — 가장 최근과 1년 전."""
    by = {}
    for period, v in con.execute("select period, pct from dart_note where code=? and topic='buyer' and pct is not null order by period, rcept_no, seq desc", (code,)):
        by[period] = v / 100
    if not by:
        return None
    p = max(by)
    return {'period': p, 'v': by[p], 'prev': by.get(f'{int(p[:4]) - 1}{p[4:]}')}


def channel(con, code, label='온라인'):
    r = con.execute("select rows from dart_biz where code=? and topic='channel' order by period desc, rcept_no desc limit 1", (code,)).fetchone()
    for row in json.loads(r[0]) if r else []:
        if row['label'] == label:
            try:
                return [float(x) / 100 for x in row['cells']]          # [올해, 지난해, 지지난해]
            except ValueError:
                return None
    return None


def cum_ratios(fund, code, q):
    """그 해 1분기부터 q 까지 누적의 (광고+판매수수료)/매출총이익/영업이익 ÷ 매출. 올해와 1년 전."""
    month = int(q[-1]) * 3

    def cum(year):
        end = f'{year}-{month:02d}-' + ('31' if month in (3, 12) else '30')
        items = {}
        for item, value in fund.execute("select item, value from fund_fact where code=? and basis='C' and topic='sga' and start=? and end=? "
                                        "and item in ('ad','promo') order by rcept_no", (code, f'{year}-01-01', end)):
            items[item] = value
        pl = {}
        for item, value in fund.execute("select item, value from fund_fact where code=? and basis='C' and topic='is' and item in ('rev','gp','op') "
                                        "and start=? and end=? order by rcept_no", (code, f'{year}-01-01', end)):
            pl[item] = value
        if len(items) < 2 or not pl.get('rev') or 'gp' not in pl or 'op' not in pl:
            return None
        return {'ad': (items['ad'] + items['promo']) / pl['rev'], 'gm': pl['gp'] / pl['rev'], 'opm': pl['op'] / pl['rev']}
    y = int(q[:4])
    return {'now': cum(y), 'prev': cum(y - 1)}


def label(x):
    """화면에 나가는 글의 문장 부호: 가운데 점(U+00B7)은 쉼표나 빗금으로, 긴 줄표는 쉼표로. 값과 숫자는 건드리지 않는다."""
    if isinstance(x, str):
        return x.replace(' \u00b7 ', ', ').replace('\u00b7', '/').replace(' \u2014 ', ', ')
    if isinstance(x, list):
        return [label(v) for v in x]
    if isinstance(x, dict):
        return {k: label(v) for k, v in x.items()}
    return x


def line(k, t):
    return {'k': k, 't': t}


def node_lines(stage, st, ctx):
    """노드의 '지금 숫자가 뜻하는 것'. 조건에 맞는 줄만 나온다."""
    out = []
    firms, con, fund, q, export = ctx['firms'], ctx['con'], ctx['fund'], ctx['q'], ctx['export']
    by = {f['c']: f for f in ctx['all']}
    if st and export is not None:
        if stage == '원료/소재':
            odm = ctx['odm']
            if odm and st['sum'] - odm['sum'] <= -GAP:
                out.append(line('warn', f"ODM({pct(odm['sum'])})보다 느리게 늘었다 — 원료까지 같은 속도는 아니다"))
        elif st['sum'] >= export - GAP:
            out.append(line('up', f"수출({pct(export)})과 같은 속도로 늘었다"))
        else:
            out.append(line('warn', f"수출({pct(export)})보다 느리게 늘었다"))
    if st and st['n'] >= 5 and st['sum'] - st['med'] >= GAP and st['top_share'] and st['top_share'] >= 0.6:
        out.append(line('warn', f"늘어난 매출의 {st['top_share'] * 100:.0f}%가 {st['top']} 몫 — 빼면 {pct(st['rest'])}. "
                                f"{st['n']}곳 중 {st['down']}곳은 감소"))
    if st and st['n'] < 5 and st['top_share'] and st['top_share'] >= 0.8 and abs(st['sum'] - st['rest']) >= GAP:
        out.append(line('warn', f"{st['n']}곳 합계라 {st['top']} 한 곳에 좌우된다 — 늘어난 매출의 {st['top_share'] * 100:.0f}%, 빼면 {pct(st['rest'])}"))
    if stage == '원료/소재':
        all_rows = util_rows(con, '052260')
        rows = [(l, v) for p, l, v in all_rows if p == all_rows[-1][0]] if all_rows else []
        if rows:
            out.append(line('info', '현대바이오랜드 가동률 ' + ', '.join(f"{l.replace('공장', '')} {v:.0f}%" for l, v in rows)))
    if stage == '용기/부자재':
        rows = con.execute("select col, v from dart_util where code='251970' and period=(select max(period) from dart_util where code='251970')").fetchall()
        now = next((v for c, v in rows if '분기' in c), None)
        last = next((v for c, v in rows if str(int(q[:4]) - 1) in c), None)
        if now and last:
            tail = ' — 남는 생산 여력이 줄고 있다' if now - last >= 2 else ''
            out.append(line('up' if tail else 'info', f"펌텍코리아 가동률 {now:.1f}% (작년 연간 {last:.1f}%){tail}"))
        y = latest_util(con, '161890', '펌프류')
        if y and y['v'] < 0.5:
            out.append(line('warn', f"콜마 자회사 연우의 펌프 라인 가동률은 {y['v'] * 100:.0f}% — 용기 수요가 모두에게 가지는 않는다"))
    if stage == 'ODM/OEM':
        u = latest_util(con, '161890', '한국콜마')
        if u:
            tail = f", 1년 전 {u['prev'] * 100:.0f}%" if u['prev'] else ''
            hot = u['v'] >= 0.8 and ctx['trend'] and ctx['trend'][-1] > ctx['trend'][-2]
            out.append(line('up' if hot else 'info', f"콜마 국내 가동률 {u['v'] * 100:.0f}%{tail}" + (' — 높은 가동에서 매출이 빨라진 구간, 증설/단가를 볼 때' if hot else '')))
        for code, name in (('161890', '콜마 상위 5곳'), ('352480', '씨앤씨 상위 3곳')):
            b = buyer(con, code)
            if b and b['prev'] is not None:
                d = b['v'] - b['prev']
                word = ' — 몇몇 고객에 더 기대게 됐다' if d >= 0.05 else ' — 고객이 분산됐다' if d <= -0.05 else ''
                out.append(line('warn' if d >= 0.05 else 'info', f"{name} 고객 매출 비중 {b['prev'] * 100:.0f}% → {b['v'] * 100:.0f}%{word}"))
        for f in firms:
            if f['opm'] is None or f['opm'] >= 0.05:
                continue
            g = yoy(f['rev'].get(q), f['rev'].get(year_ago(q)))
            word = '매출이 줄고 이익도 거의 없다' if g is not None and g < 0 else '매출은 늘었지만 이익이 거의 안 남는다'
            out.append(line('warn', f"{f['n']} 매출 {pct(g)}, 영업이익률(최근 4개 분기) {f['opm'] * 100:.1f}% — {word}"))
    if stage == '브랜드' and '278470' in by:
        apr = by['278470']
        c = cum_ratios(fund, '278470', q)
        now, was = c['now'], c['prev']
        if now and was and now['ad'] - was['ad'] >= 0.02:
            held = now['opm'] - was['opm'] >= -0.01
            out.append(line('info' if held else 'warn', f"에이피알 1~{int(q[-1]) * 3}월: 광고비/판매수수료가 매출의 {was['ad'] * 100:.0f}% → {now['ad'] * 100:.0f}%, "
                                                       f"영업이익률 {was['opm'] * 100:.1f}% → {now['opm'] * 100:.1f}% — "
                                                       + ('마케팅을 크게 늘리고도 이익률은 지켰다' if held else '늘린 비용이 이익률을 깎았다')))
        if apr['dio'] and apr['dio_prev'] and apr['dio'] - apr['dio_prev'] >= 10:
            out.append(line('warn', f"에이피알 재고일수 {apr['dio_prev']:.0f}일 → {apr['dio']:.0f}일 — 재고가 매출보다 빨리 늘었다. 다음 분기 판매를 확인"))
        ch = channel(con, '278470')
        if ch and len(ch) == 3:
            out.append(line('info', f"에이피알 온라인 비중 {ch[2] * 100:.0f}% → {ch[0] * 100:.0f}% (2년 전 → 올해) — 오프라인 유통을 타는 쪽으로 옮겨감"))
    if stage == '유통/플랫폼':
        s = by.get('257720')
        y = yoy(s['rev'].get(q), s['rev'].get(year_ago(q))) if s else None
        if y is not None and export is not None:
            word = '수출보다 빠르다' if y - export >= GAP else '수출보다 느리다' if y - export <= -GAP else '수출과 비슷하다'
            out.append(line('up' if y - export >= -GAP else 'warn', f"실리콘투 {pct(y)} — {word}. 매출의 대부분이 해외 바이어 도매라 바이어 재고에 달렸다"))
        d = ctx['demand']
        if d['online'] and d['xborder']:
            on, xb = d['online'], d['xborder']
            out.append(line('info', f"국내 온라인 화장품 거래 {pct(on['yoy'])} ({int(on['prd'][5:])}월), "
                                    f"온라인 해외직접판매(인터넷면세점 포함) {pct(xb['yoy'])} ({xb['prd'][-1]}분기)"))
    return out


def corr(a, b):
    n = len(a)
    if n < 8:
        return None
    ma, mb = sum(a) / n, sum(b) / n
    va, vb = sum((x - ma) ** 2 for x in a), sum((y - mb) ** 2 for y in b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (va * vb) ** 0.5 if va and vb else None


def lead_note(export_q, series):
    """수출 전년비가 노드 매출 전년비를 앞서는지: 시차 0/1/2분기 상관. 같은 분기가 가장 높으면 '선행 확인 안 됨'."""
    out = []
    for name, s in series:
        rs = []
        for lag in (0, 1, 2):
            qs = [q for q in s if prev_q(q, lag) in export_q]
            rs.append(corr([export_q[prev_q(q, lag)] for q in qs], [s[q] for q in qs]))
        if all(r is not None for r in rs):
            out.append((name, rs))
    if not out:
        return None
    same = all(rs[0] >= max(rs[1:]) for _, rs in out)
    nums = ', '.join(f"{n} {rs[0]:.2f} / {rs[1]:.2f} / {rs[2]:.2f}" for n, rs in out)
    head = ('분기 자료로는 수출이 먼저 움직이는지 확인되지 않는다 — 같은 분기끼리의 상관이 가장 높다' if same
            else '일부 노드에서 시차를 둔 상관이 더 높다 — 표본이 작아 선행이라고 말하기엔 이르다')
    return f'{head} (상관계수, 시차 0/1/2분기: {nums}, 연결 매출 기준)'


def history(firms, last):
    """노드 합계 전년비의 분기 흐름 {q: 전년비} — 두 시점이 다 있는 회사끼리. 연결 매출(full)로 잰다:
    사업부 값은 재편이 있으면 과거 분기의 기준이 달라져(LG생활건강 2026) 흐름에 쓸 수 없다."""
    firms = [{**f, 'rev': f['full']} for f in firms]
    qs = sorted({q for f in firms for q in f['rev'] if q <= last})
    out = {}
    for q in qs:
        s = node_stats(firms, q)
        if s and s['n'] >= 2:
            out[q] = s['sum']
    return out


# ---------- 다음 분기 ----------
def next_answer(firms, nowcast):
    band = round((nowcast.get('mix') or {}).get('mae') or 0.08, 2)
    have = [f for f in firms if f['nc'] and f['nc']['gap'] is not None]
    if not have:
        return {'a': '컨센서스와 견줄 추정 없음', 'why': [], 'band': band}
    own = lambda f: f['nc'].get('mae') or band
    over = [f for f in have if f['nc']['gap'] > own(f)]
    under = [f for f in have if f['nc']['gap'] < -own(f)]
    q = nowcast['q']
    months = sum(1 for p in nowcast['progress'] if p['done'])
    if not over and not under:
        a = f'매출은 추정 있는 {len(have)}곳 모두 오차 안 — 다르다고 말할 근거 없음'
    else:
        a = ', '.join(x for x in (f"컨센서스 위: {', '.join(f['n'] for f in over)}" if over else '',
                                   f"아래: {', '.join(f['n'] for f in under)}" if under else '') if x)
    big = sorted(have, key=lambda f: -abs(f['nc']['gap']))[:3]
    why = [f"{q[2:4]}년 {q[-1]}분기 매출 추정이 있는 곳은 화장품 {len(firms)}곳 중 {len(have)}곳. 회사별 과거 오차(±{min(map(own, have)) * 100:.0f}~{max(map(own, have)) * 100:.0f}%) 안은 차이로 보지 않음",
           f'수출은 분기 석 달 중 {months}달만 반영됨' + (' — 아직 바뀔 수 있다' if months < 3 else ''),
           '차이가 큰 곳: ' + ', '.join(f"{f['n']} {pct(f['nc']['gap'], 1)}" for f in big),
           '매출만 견준 결론. 종목 탭의 영업이익 추정은 이익률을 최근 네 분기 평균으로 둔 참고 값이라(4분기 비용 계절성을 놓친다) 여기서는 쓰지 않는다']
    weak = [f['n'] for f in have if f['nc'].get('w_exp') is not None and f['nc']['w_exp'] < 0.2]
    if weak:
        why.append(f"수출이 추정에 20% 미만으로 들어간 곳(사실상 직전 추세 추정): {', '.join(weak)}")
    far = [f['n'] for f in have if f['nc'].get('out')]
    if far:
        why.append(f"수출 증가율이 맞춘 기간의 범위 밖이라 직선을 늘려 쓴 곳(외삽): {', '.join(far)}")
    return {'a': a, 'why': why, 'band': band}


# 제품 사진이 없는 회사가 홈 무대와 라인업에 설 때 쓰는 상표 없는 용기 그림 (make_containers.py 가 Blender 로 그린 것).
# 단계마다 (그림 이름들, 색, 제품 자리에 적는 말). 색은 홈 섹터 팔레트(home.css --pan)와 같은 값이다
GENERIC = {'원료/소재': (('dropper',), '#a9cfae', '원료 회사, 상표 없는 그림'),
           '용기/부자재': (('pump',), '#a9c3ea', '용기 회사, 상표 없는 그림'),
           'ODM/OEM': (('tube', 'jar'), '#f4bb8c', '제품을 대신 만드는 회사, 상표 없는 그림'),
           '브랜드': (('compact', 'jar'), '#f29db0', '대표 제품 사진 없음, 상표 없는 그림'),
           '유통/플랫폼': (('carton',), '#bfa2de', '유통 회사, 상표 없는 그림')}


# 단계만으로 고르면 실제 주력과 어긋나는 회사는 그림을 따로 정한다 (2026-12-29 업계 점검: 색조 ODM 에 튜브, 마스크팩 회사에 튜브, 유리 용기 회사에 펌프가 붙어 있었다)
GENERIC_BY_FIRM = {'씨앤씨인터내셔널': ('lip', '립 색조를 대신 만드는 회사, 상표 없는 그림'),
                   '제닉': ('pouch', '마스크팩을 대신 만드는 회사, 상표 없는 그림'),
                   '에스엠씨지': ('jar', '유리 용기 회사, 상표 없는 그림'),
                   '한국콜마': ('tube', None), '코스맥스': ('compact', None), '코스메카코리아': ('tube', None),
                   '한국화장품제조': ('jar', None), '잉글우드랩': ('jar', None)}


def generic_products(firms, have):
    """제품 사진이 없는 회사마다 상표 없는 그림 한 장: 회사별 지정(GENERIC_BY_FIRM)이 먼저, 없으면 단계에 맞는 그림. have = 이미 사진이 있는 회사 코드."""
    out, seen = [], {}
    for f in firms:
        if f['c'] in have or f.get('stage') not in GENERIC:
            continue
        kinds, tone, text = GENERIC[f['stage']]
        k = seen.get(f['stage'], 0)
        seen[f['stage']] = k + 1
        kind, own = GENERIC_BY_FIRM.get(f.get('n'), (kinds[k % len(kinds)], None))
        out.append({'c': f['c'], 'brand': f['n'], 'product': own or text, 'img': f'assets/containers/{kind}.webp',
                    'site': None, 'tone': tone, 'generic': True})
    return out


def products(firms, path=ROOT / 'beauty_products.json'):
    """대표 제품 사진 주소. 회사 이름이 표에 없으면 빼고 알린다(다른 회사의 사진이 붙지 않게).
    사진이 없는 회사는 뒤에 상표 없는 그림으로 붙는다(generic)."""
    if not path.exists():
        return generic_products(firms, set())
    codes = {f['n']: f['c'] for f in firms}
    out = []
    for x in json.loads(path.read_text(encoding='utf-8'))['items']:
        if x['company'] not in codes:
            print(f"  제품 사진: 표에 없는 회사 {x['company']}")
            continue
        out.append({'c': codes[x['company']], 'brand': x['brand'], 'product': x['product'], 'img': x['img'], 'site': x['site'],
                    'tone': x.get('tone', '#e6e3ea')})
    return out + generic_products(firms, {x['c'] for x in out})


def long_signals(firms, q):
    """범스보드 DB 에서 읽는 두 가지 (signals.py): 5년 주가 자리 {code: px}, 다음 분기 컨센서스와 한 달 변화 {code: cq}.
    DB 가 없으면 빈 값. 컨센서스의 전년비는 연결 전체 매출(full)과 견준다(컨센서스가 연결 기준이라 부문 매출과 견주지 않는다)."""
    codes = [f['c'] for f in firms]
    px, cq = {}, {}
    hist, board = dash.DASH_DB / 'history.db', dash.DASH_DB / 'dashboard.db'
    if hist.exists():
        con = ro(hist)
        for code, rows in signals.load_prices(con, codes).items():
            r = signals.price_position(rows)
            if r:
                px[code] = r
        con.close()
    if board.exists():
        con = ro(board)
        nq = signals.next_q(q)
        cq = signals.load_quarter_consensus(con, codes, nq)
        con.close()
        full = {f['c']: f['full'] for f in firms}
        for code, r in cq.items():
            r['sales_yoy'] = yoy(r['sales'], full[code].get(signals.year_ago(nq)))
    return px, cq


MIN_CAP = 500         # 범위 점검: 화장품 업종 보통주 가운데 시가총액이 이만큼(억) 넘는 곳은 표에 있거나 빠진 까닭이 적혀 있어야 한다


def cover(sector: list, names: dict, caps: dict, firms: list, scope: dict = None) -> dict:
    """거래소 화장품 업종 종목(sector = 코드들)과 견준 이 표의 범위. names = {코드: 이름}, caps = {코드: 시가총액 억}.

    n = 업종 종목 수, hit = 그 가운데 표에 있는 수, cap, cap_in = 시가총액 합(억), extra = 업종 밖에서 더한 회사 이름,
    out = 표에 없는 업종 종목 [{c, n, mc, why}] 시가총액 큰 순. why 는 기계적으로 가린다:
    우선주(코드가 0 으로 끝나지 않음), 지주사(이름에 홀딩스, 또는 scope 의 holding, 업종 코드 64992), 시세 없음, 시총 MIN_CAP 아래,
    공시 업종이 화장품 제조가 아니면 그 업종 이름. scope = beauty_scope.json (DART 기업개황 업종 코드). 거기 없는 종목은 '공시 업종 확인 전'."""
    scope = scope or {}
    ksic, held = scope.get('firms') or {}, set(scope.get('holding') or [])

    def business(code):
        k = ksic.get(code)
        if not k:
            return '공시 업종 확인 전'
        return '화장품 제조, 다음에 넣을 곳' if k == '20423' else f"공시 업종이 {(scope.get('ksic') or {}).get(k, k)}"
    mine = {f['c'] for f in firms}
    rows = []
    for code in sector:
        if code in mine:
            continue
        name, cap = names.get(code) or code, caps.get(code) or 0
        why = ('우선주' if not code.endswith('0') else '지주사' if '홀딩스' in name or code in held or ksic.get(code) == '64992'
               else '시세 없음' if not cap else f'시총 {MIN_CAP}억 아래' if cap < MIN_CAP else business(code))
        rows.append({'c': code, 'n': name, 'mc': round(cap), 'why': why})
    rows.sort(key=lambda r: -r['mc'])
    return {'n': len(sector), 'hit': sum(1 for c in sector if c in mine), 'cap': round(sum(caps.get(c) or 0 for c in sector)),
            'cap_in': round(sum(caps.get(c) or 0 for c in sector if c in mine)), 'extra': [f['n'] for f in firms if f['c'] not in set(sector)],
            'out': rows, 'min_cap': MIN_CAP}


def coverage(firms):
    """범스보드 DB(네이버 업종 분류, 이름, 시가총액) → cover(). 원본이 없으면 None."""
    meta, hist = dash.DASH_DB / 'dashboard.db', dash.DASH_DB / 'history.db'
    if not meta.exists() or not hist.exists():
        return None
    try:
        con = ro(meta)
        sector = [r[0] for r in con.execute("SELECT code FROM naver_sector WHERE name = '화장품'")]
        names = dict(con.execute('SELECT code, name FROM stock_meta'))
        con.close()
        con = ro(hist)
        names = {**dict(con.execute('SELECT code, name FROM hname')), **names}      # 범스보드 종목 표에 없는 곳은 시세 쪽 이름
        last = con.execute('SELECT MAX(date) FROM hp').fetchone()[0]
        caps = dict(con.execute('SELECT code, mcap FROM hp WHERE date = ?', (last,)))
        con.close()
    except sqlite3.OperationalError:
        return None
    path = ROOT / 'beauty_scope.json'
    scope = json.loads(path.read_text(encoding='utf-8')) if path.exists() else None
    return {**cover(sector, names, caps, firms, scope), 'asof': last, 'source': '네이버 금융 업종 분류(화장품)'} if sector else None


VAL_LO, VAL_HI = 1 / 3, 2 / 3   # 판단 지도: POR 5년 범위의 아래 셋째, 위 셋째
EXP_MOVE = 0.02                 # 판단 지도: 영업이익 컨센서스 1개월 변화가 이만큼 넘어야 방향으로 센다
COOL = 0.05                     # 전분기 대비가 작년 같은 분기의 전분기 대비보다 이만큼 넘게 낮으면 '식는 중'으로 표시


def stance(f: dict, em1) -> dict:
    """판단 지도에서 그 회사가 놓이는 자리. val = 실적 기준 POR 이 자기 5년 범위의 어디인가('lo' | 'mid' | 'hi' | None),
    exp = 영업이익 컨센서스(다음 분기 op_m1, 연간 em1)의 1개월 방향('up' | 'down' | 'flat' | 'mixed' | None).
    val 이 None 인 까닭은 why 에: 영업손실, 범위의 절반 넘게 영업손실, 기록 짧음. 값을 매기는 것이 아니라 지금 자리를 나눈 것이다."""
    band = f.get('band')
    why = None
    if not band:
        why = '기록 짧음'
    elif band.get('pos') is None:
        why = '영업손실'
    elif (band.get('loss') or 0) >= 0.5:
        why = '범위의 절반 넘게 영업손실'
    pos = None if why else band['pos']
    val = None if pos is None else 'lo' if pos <= VAL_LO else 'hi' if pos >= VAL_HI else 'mid'
    moves = [v for v in ((f.get('cq') or {}).get('op_m1'), em1) if v is not None]
    if not moves:
        exp = None
    elif max(moves) >= EXP_MOVE and min(moves) <= -EXP_MOVE:
        exp = 'mixed'
    elif max(moves) >= EXP_MOVE:
        exp = 'up'
    elif min(moves) <= -EXP_MOVE:
        exp = 'down'
    else:
        exp = 'flat'
    return {'val': val, 'exp': exp, 'why': why}


def long_records(firms, data):
    """범스보드 DB 에서 읽는 긴 기록 (fundamentals.py): 5년 밸류에이션 범위 {code: band}, 실적 발표 때 컨센서스와 벌어진 기록 {code: sp},
    분기 실적 {code: {(연도, 분기): {sales, op}}} (원). DB 가 없으면 빈 값. 외화로 공시하는 회사는 consumer.json 의 달별 환율로 바꾼다."""
    codes = [f['c'] for f in firms]
    band, sp, qs = {}, {}, {}
    hist, earn, fs = dash.DASH_DB / 'history.db', dash.DASH_DB / 'earn.db', dash.DASH_DB / 'dart_fs.db'
    if hist.exists():
        foreign = fundamentals.foreign_filers(fs)
        con = ro(hist)
        qs = fundamentals.load_quarters(con, codes, foreign, dict(zip(data.get('months') or [], data.get('fx') or [])))
        band = fundamentals.load_bands(con, codes, qs)
        con.close()
    if earn.exists():
        con = ro(earn)
        sp = fundamentals.load_surprises(con, codes, {c: v for c, v in qs.items() if c not in foreign} if hist.exists() else None)
        con.close()
    return band, sp, qs


MISMATCH = 0.3        # 연간 컨센서스에서 역산한 분기 영업이익과 분기 컨센서스가 이만큼 넘게 벌어지면 꼬리표
MISMATCH_FLOOR = 10   # 억. 이보다 작은 차이는 보지 않는다


def consensus_check(f, qs):
    """다음 분기 컨센서스(cq)에 붙이는 견줄 값: 작년 같은 분기의 실제 영업이익과 이익률, 연간 컨센서스에서 역산한 값.
    4분기일 때만 역산한다(연간 컨센서스 - 3분기 누적 실적). 어긋나면 꼬리표 하나를 돌려준다."""
    cq = f.get('cq')
    if not cq:
        return None
    year, n = int(cq['q'][:4]), int(cq['q'][5])
    ago = (qs.get((year - 1, n)) or {})
    if ago.get('op') is not None:
        cq['op_ly'] = round(ago['op'] / 1e8, 1)
        cq['opm_ly'] = round(ago['op'] / ago['sales'], 4) if ago.get('sales') else None
        cq['op_yoy'] = yoy(cq['op'], cq['op_ly']) if cq.get('op') is not None and cq['op_ly'] > 0 else None
    annual = next((op for y, op, est in f.get('ops') or [] if y == year and est), None)
    done = fundamentals.cumulative(qs, year, 3)
    if n != 4 or annual is None or done is None or cq.get('op') is None:
        return None
    implied = annual - done / 1e8
    cq['op_annual'] = round(implied, 1)
    gap = implied - cq['op']
    if abs(gap) < max(MISMATCH_FLOOR, MISMATCH * abs(cq['op'])):
        return None
    return {'k': 'cns', 'label': '연간, 분기 컨센 어긋남',
            'why': f"{year % 100}년 연간 영업이익 컨센서스 {annual:,.0f}억에서 3분기 누적 실적 {done / 1e8:,.0f}억을 빼면 4분기 {implied:,.0f}억인데 "
                   f"4분기 컨센서스는 {cq['op']:,.0f}억. 연간 추정이 덜 갱신됐을 수 있고, 그러면 연간 이익으로 낸 POR 도 낮게 보인다"}


def build():
    data = json.loads((DATA / 'consumer.json').read_text())
    ratios = json.loads((DATA / 'ratios.json').read_text())
    con, fund = ro(ROOT / 'db' / 'trade.db'), ro(dash.DASH_DB / 'fund.db')
    rat = {r['c']: r for r in ratios['rows']}
    nowcast = data.get('nowcast') or {}

    firms = []
    for s in data['stocks']:
        if s['sector'] != '화장품':
            continue
        r = rat.get(s['c']) or {}
        m, p = r.get('m') or {}, r.get('prev') or {}
        s = {**s, 'rq': restated(fund, s['c'], s.get('rq') or {})}
        rev, basis = revenue(s, segment_quarters(fund, s['c'], SEGMENT[s['c']][0]) if s['c'] in SEGMENT else {})
        nc, por = s.get('nc') or {}, (s.get('gx') or {}).get('por')
        cns = (s.get('cnsq') or {}).get(nc.get('q') or '', [None])[0]
        firms.append({'c': s['c'], 'n': s['n'], 'stage': label(s['stage']),
                      # p, ch 가 있으면 화면(util.js)이 실시간 시세로 시총을 맞춘다. op1(내년 영업이익)로 POR 도 같이 움직인다
                      'mc': s.get('mc'), 'p': s.get('p'), 'ch': s.get('ch'), 'por': por, 'op1': s['mc'] / por if por and s.get('mc') else None, 'rev': rev, 'full': s.get('rq') or {},
                      'fy1': s['fy0'] + 1 if por and s.get('fy0') else None, 'ops': s.get('ops') or [],      # fy1 = POR 의 분모로 쓴 회계연도
                      'basis': basis, 'excluded': EXCLUDE.get(s['c']), 'opm': m.get('op_margin'), 'gm': m.get('gross_margin'), 'gm_prev': p.get('gross_margin'),
                      'dio': m.get('dio'), 'dio_prev': p.get('dio'), 'flags': r.get('flags') or [],
                      'nc': {'q': nc['q'], 'est': nc['est'], 'cns': cns, 'gap': yoy(nc['est'], cns), 'mae': (nc.get('mix') or {}).get('mae'),
                             # 수출이 추정에 실제로 들어간 무게: 수출 쪽 무게 w × 직전 전년비와 섞을 때의 무게 mix_w
                             'w_exp': round(nc['w'] * (nc['mix_w'] if nc.get('mix_w') is not None else 1), 3),
                             'out': bool(nc.get('out')), 'fit': (s.get('fit') or {}).get('k')} if nc.get('est') is not None else None})

    q = max(max(f['rev']) for f in firms if f['rev'])
    export_q = export_quarters(data['groups'], data['months'])
    export = export_q.get(q)
    d = demand(data, con)
    stats = {st: node_stats([f for f in firms if f['stage'] == st], q) for st in STAGES}
    trends = {st: history([f for f in firms if f['stage'] == st], q) for st in STAGES}

    nodes = []
    for stage in STAGES:
        mine = [f for f in firms if f['stage'] == stage]
        st = stats[stage]
        ctx = {'firms': mine, 'all': firms, 'con': con, 'fund': fund, 'q': q, 'export': export, 'odm': stats['ODM/OEM'],
               'trend': [trends[stage][k] for k in sorted(trends[stage])], 'demand': d}
        same = [f for f in mine if not f['excluded'] and f['rev'].get(q) and f['rev'].get(year_ago(q))]
        opm = [f['opm'] for f in same if f['opm'] is not None]
        dio = [f['dio'] for f in same if f['dio'] is not None]
        nodes.append({'stage': stage, **NODE_TEXT[stage], 'stat': st,
                      'opm': median(opm) if opm else None, 'dio': median(dio) if dio else None,
                      'lines': node_lines(stage, st, ctx), 'firms': [f['n'] for f in mine],
                      'notes': [f"{f['n']}: {f['basis'] or f['excluded']}" for f in mine if f['basis'] or f['excluded']]})

    ahead = [n for n in nodes if n['stat'] and export is not None and n['stat']['sum'] >= export - GAP]
    behind = [n for n in nodes if n['stat'] and export is not None and n['stat']['sum'] < export - GAP]
    # 두세 곳뿐인 단계가 한 회사 때문에 수출만큼으로 보일 때는 결론 줄에 그 회사를 같이 적는다 (유통 = 실리콘투)
    lone = lambda st: st['top'] if st['n'] < 5 and st['top_share'] and st['top_share'] >= 0.8 and st['rest'] is not None and st['rest'] < export - GAP else None
    names = lambda ns: '/'.join(n['stage'].split('/')[0] + (f"({lone(n['stat'])} 비중 {n['stat']['top_share'] * 100:.0f}%)" if lone(n['stat']) else '') for n in ns)
    brand = stats['브랜드']
    who = {'a': (', '.join(x for x in (f'{names(ahead)}은 수출만큼' if ahead else '', f'{names(behind)}는 뒤처짐' if behind else '') if x)) or '자료 없음',
           'why': [f"{q[2:4]}년 {q[-1]}분기 매출 전년비(합계): " + ', '.join(f"{n['stage'].split('/')[0]} {pct(n['stat']['sum'])}" for n in nodes if n['stat'])
                   + f" / 같은 분기 화장품 완제품 수출 {pct(export)}"]}
    if brand and brand['top_share'] and brand['sum'] - brand['med'] >= GAP:
        who['why'].append(f"브랜드는 {brand['top']} 쏠림: 합계 {pct(brand['sum'])}, 중앙값 {pct(brand['med'])}, {brand['top']} 빼면 {pct(brand['rest'])}")
    for stage, st in stats.items():
        if st and st['n'] < 5 and st['top_share'] and st['top_share'] >= 0.8 and st['sum'] - st['rest'] >= GAP:
            who['why'].append(f"{stage.split('/')[0]}은 {st['n']}곳뿐 — {st['top']} 빼면 {pct(st['rest'])}")
    note = lead_note(export_q, [('ODM', trends['ODM/OEM']), ('브랜드', trends['브랜드'])])

    px, cq = long_signals(firms, q)
    owners, missing = brands.for_page(brands.load(), {f['n']: f['c'] for f in firms}, brands.outside())
    for name in missing:
        print(f'  브랜드 연결표: 표에 없는 회사 {name}')
    band, sp, qs = long_records(firms, data)
    em1 = {r['c']: r.get('em1') for r in (data.get('mom') or {}).get('rows') or []}
    for f in firms:
        f['px'], f['cq'] = px.get(f['c']), cq.get(f['c'])
        f['band'], f['sp'] = band.get(f['c']), sp.get(f['c'])
        # g1 = 주가에 들어 있는 이익 증가: POR 의 분모(fy1 영업이익 컨센서스)가 최근 네 분기 실적보다 얼마나 큰가
        f['g1'] = yoy(f['op1'], f['band']['op']) if f['band'] and f['op1'] and f['band']['op'] > 0 else None
        f['stance'] = stance(f, em1.get(f['c']))
        flag = consensus_check(f, qs.get(f['c']) or {})
        if flag:
            f['flags'] = [*f['flags'], flag]
        f['q'] = max(f['rev']) if f['rev'] else None
        f['yoy'] = yoy(f['rev'].get(q), f['rev'].get(year_ago(q)))
        # 전분기 대비와, 계절을 견줄 작년 같은 분기의 전분기 대비. run = 최근 네 분기의 전년비(옛 분기부터)
        f['qoq'] = yoy(f['rev'].get(q), f['rev'].get(prev_q(q)))
        f['qoq_ly'] = yoy(f['rev'].get(year_ago(q)), f['rev'].get(prev_q(q, 5)))
        f['run'] = [[prev_q(q, k), yoy(f['rev'].get(prev_q(q, k)), f['rev'].get(prev_q(q, k + 4)))] for k in (3, 2, 1, 0)]
        for k in ('rev', 'full', 'gm', 'gm_prev', 'dio_prev', 'ops'):
            del f[k]
    order = {st: i for i, st in enumerate(STAGES)}
    firms.sort(key=lambda f: (order.get(f['stage'], 9), -(f['mc'] or 0)))
    return label({'built_at': kst_now().isoformat(timespec='seconds'), 'q': q, 'export_yoy': export, 'demand': d,
            'answers': [{'q': '수요는 늘고 있나', **demand_answer(d), 'to': 'demand'},
                        {'q': '그 수요가 어디의 매출로 잡히나', **who, 'to': 'chain'},
                        {'q': '다음 분기는 컨센서스와 다른가', **next_answer(firms, nowcast), 'to': 'firms'}],
            'nodes': nodes, 'lead': note, 'firms': firms, 'products': products(firms), 'brands': owners, 'coverage': coverage(firms),
            'rules': {**signals.RULES, **fundamentals.RULES, 'val_lo': VAL_LO, 'val_hi': VAL_HI, 'exp_move': EXP_MOVE, 'cool': COOL}})


def main():
    if not (DATA / 'consumer.json').exists() or not (DATA / 'ratios.json').exists():
        print('consumer.json, ratios.json 이 먼저 있어야 함 (build_consumer.py, build_ratios.py)')
        return 4
    out = build()
    (DATA / 'beauty.json').write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')))
    print(f"beauty.json: {out['q']}, 노드 {len(out['nodes'])}, 회사 {len(out['firms'])}, "
          f"5년 주가 {sum(1 for f in out['firms'] if f['px'])}곳, 분기 컨센서스 {sum(1 for f in out['firms'] if f['cq'])}곳")
    for a in out['answers']:
        print(f"  {a['q']} → {a['a']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
