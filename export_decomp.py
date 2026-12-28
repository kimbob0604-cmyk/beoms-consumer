"""
월별 수출 분해 차트: 최근 24개월 확정치(관세청 HS, db/trade.db) + 이번 달 잠정치(산업부, collect_motie.py) → PNG 한 장

2026-12-01 사용자 "그래프로 — 최근 2개년치를 monthly 기준으로 분해해서". 칸 넷(위에서부터):
  1. 화장품 — 품목 묶음(기초·메이크업·색조·마스크팩·헤어·클렌징)으로 쌓은 막대. 이 다섯 묶음의 합이 산업부 '화장품'과 거의 같다
     (2026-10: 13.96억$ vs 14.2억$) → 맨 끝에 산업부 잠정 총액을 빗금 막대로 붙인다(나눠진 값은 15일 확정치에)
  2. 화장품 — 나라(미국·중국·일본·홍콩대만·아세안·유럽·러시아중앙아·그 밖)로 쌓은 막대. 그 밖 = 전체 − 28개국 합
  3. 식음료 — 관심 HS 묶음(산업부 '농수산식품'의 일부 — 커피·축산·수산 대부분이 빠져 범위가 다르다)
  4. 미용 의료, 기기 — 미용기기, 톡신, 미용 의료기기, 창상피복재, 콘택트렌즈
  칸마다 아래에 합계 전년비(YoY) 선. 색은 dataviz 기본 범주 순서를 고정(나라·품목이 늘 같은 색), '그 밖'은 회색.

같은 날 사용자 "대시보드에 올리고 차트 하나씩 잘라서 따로 보내라, 설명 각각 달아서":
  - panel_pngs(): 칸마다 PNG 한 장(logs/export_decomp_1~4.png) + 숫자로만 만든 설명(caption — 합계·YoY·2년 전, 잠정치, 가장 큰 것,
    가장 빨리/느리게 는 것, 비중이 가장 는/준 것, 최근 3개월 전년비 흐름). collect_motie.py --notify 가 칸마다 사진+설명으로 따로 보낸다
  - site(): consumer.json 'decomp' — 사이트 수출 업황 탭이 같은 숫자로 직접 그린다(테마·마우스 올림 값)

  python3 export_decomp.py                 # logs/export_decomp.png (네 칸 한 장) + export_decomp_1~4.png, 설명 출력
  python3 export_decomp.py --png out.png --months 24
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TRADE_DB = ROOT / 'db' / 'trade.db'
HS_FILE = ROOT / 'consumer_hs.json'
PNG = ROOT / 'logs' / 'export_decomp.png'

# dataviz 기본 범주 색(밝은 화면, 이웃 쌍 CVD 검사 통과 — 순서 고정) + 그 밖 회색
CAT = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6']
OTHER = '#c3c2b7'
INK, INK2, MUTED, GRID, SURFACE = '#0b0b0b', '#52514e', '#898781', '#e1e0d9', '#fcfcfb'

COSMETIC = ['기초·메이크업', '색조', '마스크팩·기타', '헤어', '클렌징·세정']           # 고른 품목 묶음의 합. 산업부 '화장품' 집계와 범위가 같은지는 확인하지 못했다
BEAUTY_MED = ['미용기기', '보툴리눔 톡신', '피부 미용 의료기기', '창상피복재', '콘택트렌즈']
REGIONS = [('미국', ['US']), ('중국', ['CN']), ('일본', ['JP']), ('홍콩·대만', ['HK', 'TW']),
           ('아세안', ['VN', 'TH', 'SG', 'MY', 'ID', 'PH']), ('유럽', ['GB', 'DE', 'FR', 'NL', 'PL', 'ES', 'IT']),
           ('러시아·중앙아', ['RU', 'KZ'])]


def ym_add(ym: str, k: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + k
    return f'{y + m // 12:04d}-{m % 12 + 1:02d}'


def groups() -> dict:
    return {g['label']: g for g in json.loads(HS_FILE.read_text(encoding='utf-8'))['groups'] if not g.get('sgg_only')}


def group_usd(conn, g: dict, months: list) -> list:
    """전국 × HS10 표(item)에서 그 묶음 HS6 들의 월 합(달러). 묶음에 hs10 이 지정돼 있으면 그 코드만"""
    codes = g.get('hs10') or g['hs6']
    q = ' OR '.join(['hs LIKE ?'] * len(codes))
    got = dict(conn.execute(f'SELECT ym, SUM(usd) FROM item WHERE ym BETWEEN ? AND ? AND ({q}) GROUP BY ym',
                            (months[0], months[-1], *[c + '%' for c in codes])).fetchall())
    return [got.get(m) for m in months]


def region_usd(conn, hs6: list, months: list, total: list) -> dict:
    """전국 × HS6 × 나라 표(item_country, HS6 줄)에서 나라 묶음별 월 합. 그 밖 = 전체 − 28개국 합"""
    q = ','.join('?' * len(hs6))
    rows = conn.execute(f'SELECT ym, country, SUM(usd) FROM item_country WHERE length(hs) = 6 AND hs IN ({q}) '
                        'AND ym BETWEEN ? AND ? GROUP BY ym, country', (*hs6, months[0], months[-1])).fetchall()
    by = {}
    for ym, cc, usd in rows:
        by.setdefault(ym, {})[cc] = usd or 0
    out = {name: [sum(by.get(m, {}).get(c, 0) for c in ccs) if m in by else None for m in months] for name, ccs in REGIONS}
    out['그 밖'] = [None if t is None or m not in by else max(t - sum(out[n][i] for n, _ in REGIONS), 0)
                   for i, (m, t) in enumerate(zip(months, total))]
    return out


def total_at(series: dict, i: int, required=None):
    """필수 묶음이 한 달이라도 비면 해당 월 합계를 보류한다. 관측된 0은 유효하다."""
    names = list(series) if required is None else required
    if not names or any(k not in series or series[k][i] is None for k in names):
        return None
    return sum(series[k][i] for k in names)


def required_names(p: dict) -> list:
    """화장품은 고정 범위, 그 외 관심 묶음은 관측 기간에 등장한 항목만 포함한다."""
    if 'required' in p:
        return p['required']
    return [k for k, v in p['series'].items() if any(x is not None for x in v)]


def panel_totals(p: dict, span: list) -> list:
    names = required_names(p)
    return [total_at(p['series'], i, names) for i in range(len(span))]


def fold(series: dict, keep: int) -> dict:
    """묶음이 많으면 최근 12개월 큰 순으로 keep 개만 두고 나머지는 '그 밖'"""
    if len(series) <= keep + 1:
        return series
    rank = sorted(series, key=lambda k: -sum(x or 0 for x in series[k][-12:]))
    out = {k: series[k] for k in rank[:keep]}
    rest = [k for k in rank[keep:] if any(x is not None for x in series[k])]
    out['그 밖'] = [total_at(series, i, rest) for i in range(len(series[rank[0]]))]
    return out


def motie(conn, item: str):
    try:
        return conn.execute('SELECT ym, usd, yoy, released FROM motie WHERE item = ? ORDER BY ym DESC LIMIT 1', (item,)).fetchone()
    except sqlite3.OperationalError:
        return None


def data(conn, n: int = 24) -> dict:
    last = conn.execute("SELECT v FROM meta WHERE k = 'complete_ym'").fetchone()[0]
    months = [ym_add(last, -k) for k in range(n - 1, -1, -1)]
    span = [ym_add(months[0], k) for k in range(-12, n)]       # YoY 를 내려고 12개월 앞부터
    G = groups()

    def by_group(labels):
        return {lb: group_usd(conn, G[lb], span) for lb in labels if lb in G}

    cos = by_group(COSMETIC)
    cos_total = [total_at(cos, i, COSMETIC) for i in range(len(span))]
    hs6 = sorted({h for lb in COSMETIC for h in G[lb]['hs6']})
    food = fold(by_group([g['label'] for g in G.values() if g['sector'] == '식음료']), 6)
    med = by_group(BEAUTY_MED)
    pre = {k: motie(conn, k) for k in ('화장품', '농수산식품', '바이오헬스')}
    return {'months': months, 'span': span, 'last': last, 'panels': [
        {'title': '화장품 — 품목별', 'sector': '화장품', 'unit': '억$', 'series': cos, 'required': COSMETIC, 'pre': pre['화장품'], 'note': '기초(쿠션, 파운데이션 포함), 색조(립, 아이, 파우더만), 마스크팩, 헤어, 클렌징. 고른 품목 묶음의 합이며 산업부 집계와 범위가 꼭 같지는 않습니다'},
        {'title': '화장품 — 나라별', 'sector': '화장품', 'unit': '억$', 'required': [k for k, _ in REGIONS] + ['그 밖'],
         'series': region_usd(conn, hs6, span, cos_total), 'pre': pre['화장품'],
         'note': '유럽 = 영·독·프·네·폴·스·이 · 아세안 = 베·태·싱·말·인니·필 · 그 밖 = 전체 − 28개국'},
        {'title': '식음료 — 관심 품목별', 'sector': '식음료', 'unit': '억$', 'series': food, 'pre': None, 'pre_note': pre['농수산식품'],
         'note': '산업부 \'농수산식품\'의 일부(커피·축산·수산 대부분 빠짐) — 잠정치는 범위가 달라 막대로 붙이지 않음'},
        {'title': '미용 의료·기기 — 품목별', 'sector': '미용 의료·의료기기', 'unit': '억$', 'series': med, 'pre': None, 'pre_note': pre['바이오헬스'],
         'note': '미용기기, 톡신, 미용 의료기기 등 (산업부 \'바이오헬스\'는 의약품이 대부분이라 범위가 다름)'},
    ]}


# ------------------------------------------------------------
# 설명 — 숫자로만 만든다(문장 지어내지 않음)
# ------------------------------------------------------------

def _ml(ym: str) -> str:
    return f'{ym[2:4]}.{ym[5:]}'


def summary(d: dict, p: dict) -> dict:
    s = p['series']
    last = len(d['span']) - 1                                   # 마지막 확정 달, 그 12달 앞 = 작년 같은 달, 12 = 24개월 전
    totals = panel_totals(p, d['span'])
    t, tp, t0 = totals[last], totals[last - 12], totals[12]
    rows = []
    for k, v in s.items():
        now, py = v[last], v[last - 12]
        if now is None or t is None:
            continue
        rows.append({'name': k, 'usd': now, 'yoy': now / py - 1 if py else None, 'sh': now / t if t else 0, 'sh0': py / tp if tp and py is not None else None})
    core = [r for r in rows if r['name'] != '그 밖' and r['sh'] >= 0.03 and r['yoy'] is not None]
    shares = [r for r in core if r['sh0'] is not None]
    yoys = _yoy(totals, len(d['months']))[-6:]
    pre = p.get('pre') if p.get('pre') and p['pre'][0] > d['last'] else None
    note = p.get('pre_note') if p.get('pre_note') and p['pre_note'][0] > d['last'] else None
    return {'last': d['last'], 'first': d['months'][0], 'total': t, 'yoy': t / tp - 1 if tp and t is not None else None, 'total0': t0,
            'big': max(rows, key=lambda r: r['usd']) if rows else None,
            'big_core': max(core, key=lambda r: r['usd']) if core else None,
            'fast': max(core, key=lambda r: r['yoy']) if core else None, 'slow': min(core, key=lambda r: r['yoy']) if core else None,
            'gain': max(shares, key=lambda r: r['sh'] - r['sh0']) if shares else None, 'loss': min(shares, key=lambda r: r['sh'] - r['sh0']) if shares else None,
            'yoy3': sum(yoys[3:]) / 3 if len(yoys) == 6 and all(x is not None for x in yoys[3:]) else None,
            'yoy3p': sum(yoys[:3]) / 3 if len(yoys) == 6 and all(x is not None for x in yoys[:3]) else None, 'pre': pre, 'pre_note': note}


def lines(d: dict, p: dict) -> list:
    """설명 줄(일반 글자). 텔레그램 사진 설명과 사이트 칸 아래에 같이 쓴다"""
    m = summary(d, p)
    pct = lambda r: '–' if r is None else f'{r * 100:+.0f}%'
    if m['total'] is None:
        return [f"{_ml(d['last'])} 일부 품목 값이 없어 합계를 내지 않음"]
    out = [f"{_ml(m['last'])} {m['total'] / 1e8:,.1f}억$ (YoY {pct(m['yoy'])})"]
    if m['total0'] is not None:
        out[0] += f" / 첫 달({_ml(m['first'])}) {m['total0'] / 1e8:,.1f}억$"
    if m['pre']:
        out.append(f"{int(m['pre'][0][5:])}월 잠정(산업부) {m['pre'][1] / 1e8:,.1f}억$ ({pct(m['pre'][2])}) — 품목·나라 나뉜 값은 15일경 확정치")
    elif m['pre_note']:
        out.append(f"참고: 산업부 {int(m['pre_note'][0][5:])}월 잠정 {m['pre_note'][1] / 1e8:,.1f}억$ ({pct(m['pre_note'][2])}) — 범위가 달라 막대에 안 붙임")
    b = m['big_core']
    if b:
        out.append(f"가장 큰 것: {b['name']} {b['usd'] / 1e8:,.2f}억$ (비중 {b['sh'] * 100:.0f}%, YoY {pct(b['yoy'])})")
    if m['fast'] and m['slow'] and m['fast'] is not m['slow']:
        out.append(f"가장 빨리 는 것 {m['fast']['name']} {pct(m['fast']['yoy'])} · 가장 느린 것 {m['slow']['name']} {pct(m['slow']['yoy'])}")
    g, l = m['gain'], m['loss']
    if g and g['sh'] - g['sh0'] >= 0.01:
        out.append(f"비중이 가장 는 것 {g['name']} {g['sh0'] * 100:.0f}%→{g['sh'] * 100:.0f}%"
                   + (f" · 가장 준 것 {l['name']} {l['sh0'] * 100:.0f}%→{l['sh'] * 100:.0f}%" if l and l['sh'] - l['sh0'] <= -0.01 else ''))
    if m['yoy3'] is not None and m['yoy3p'] is not None:
        out.append(f"합계 전년비 최근 3개월 평균 {pct(m['yoy3'])} (그 앞 3개월 {pct(m['yoy3p'])})")
    return out


def caption(d: dict, p: dict, head: str = '') -> str:
    """텔레그램 사진 설명(HTML, 1,024자 안)"""
    import html
    body = '\n'.join('· ' + html.escape(x) for x in lines(d, p))
    return f"<b>{html.escape(head + p['title'])}</b>\n{body}"[:1020]


# ------------------------------------------------------------
# 그림
# ------------------------------------------------------------

def _font():
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    for d in (Path.home() / 'Library/Fonts', Path('/Library/Fonts')):
        for f in d.glob('Pretendard-*.otf') if d.exists() else ():
            if f.stem.split('-')[-1] in ('Regular', 'Medium', 'Bold'):
                font_manager.fontManager.addfont(str(f))
    names = {f.name for f in font_manager.fontManager.ttflist}
    fam = next((n for n in ('Pretendard', 'Apple SD Gothic Neo', 'AppleGothic', 'NanumGothic') if n in names), None)
    if fam:
        plt.rcParams['font.family'] = fam
    plt.rcParams['axes.unicode_minus'] = False


def _yoy(total: list, n: int) -> list:
    """total 은 앞 12개월 + 보여 줄 n 개월"""
    return [None if total[i] is None or not total[i - 12] else total[i] / total[i - 12] - 1 for i in range(12, 12 + n)]


def chart(d: dict, path: Path = PNG, only: int = None) -> Path:
    """only 가 없으면 네 칸 한 장, 있으면 그 칸만(머리글이 그 칸 제목)"""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    _font()
    months, n = d['months'], len(d['months'])
    P = d['panels'] if only is None else [d['panels'][only]]
    H = 5.2 * len(P) + 1.3                                       # 인치: 칸마다 막대 3.1 + 전년비 1.0 + 사이 1.1, 머리·바닥
    fig = plt.figure(figsize=(13, H), dpi=130)
    fig.patch.set_facecolor(SURFACE)
    gs = fig.add_gridspec(len(P) * 3 - 1, 1, height_ratios=([3.1, 1.0, 1.1] * len(P))[:-1], hspace=0.08,
                          left=0.06, right=0.84, top=1 - 1.75 / H, bottom=0.55 / H)
    y0, m0 = months[0][:4], int(months[0][5:7])
    head = '월별 수출 분해' if only is None else f'{P[0]["title"].split(" — ")[0]} 수출'
    fig.text(0.06, 1 - 0.4 / H, f'{head} — 최근 24개월 ({y0[2:]}.{m0:02d}~{d["last"][2:4]}.{d["last"][5:]} 확정치)',
             fontsize=18, fontweight='bold', color=INK, va='center')
    fig.text(0.06, 1 - 0.75 / H, '관세청 HS 통계(통관, 달러) · 막대 = 금액(억 달러), 아래 선 = 합계 전년비 · 빗금 막대 = 산업부 잠정치(품목·나라로 나뉘기 전 총액)',
             fontsize=10.5, color=INK2, va='center')
    fig.text(0.06, 0.18 / H, "자료: 관세청 수출입 무역통계(공공데이터포털), 산업통상부 수출입 동향 · Beom's Consumer", fontsize=8.5, color=MUTED)
    x = list(range(n))
    for k, p in enumerate(P):
        ax = fig.add_subplot(gs[3 * k])
        ay = fig.add_subplot(gs[3 * k + 1], sharex=ax)
        names = list(p['series'])
        colors = [OTHER if nm == '그 밖' else CAT[i % len(CAT)] for i, nm in enumerate(names)]
        total_full = panel_totals(p, d['span'])
        vals = {nm: [(v or 0) / 1e8 if total_full[i] is not None else 0
                     for i, v in enumerate(p['series'][nm][12:], 12)] for nm in names}
        bottom = [0.0] * n
        for nm, c in zip(names, colors):
            ax.bar(x, vals[nm], bottom=bottom, width=0.76, color=c, edgecolor=SURFACE, linewidth=1.2, label=nm, zorder=2)
            bottom = [b + v for b, v in zip(bottom, vals[nm])]
        hi = max(bottom) or 1                                       # 빈 칸(자료 없음)도 그림은 그린다
        pre = p.get('pre')
        xs_lab = [f"{m[2:4]}.{m[5:]}" for m in months]
        if pre and pre[0] > d['last']:                                  # 잠정치 빗금 막대
            ax.bar([n], [pre[1] / 1e8], width=0.76, color='none', edgecolor=INK2, hatch='////', linewidth=1.0, zorder=2)
            ax.text(n, pre[1] / 1e8 + hi * 0.02, f'{pre[1] / 1e8:,.1f}\n{pre[2] * 100:+.0f}%', ha='center', va='bottom', fontsize=8.5,
                    color=INK, fontweight='bold')
            xs_lab.append(f"{pre[0][2:4]}.{pre[0][5:]}\n잠정")
            hi = max(hi, pre[1] / 1e8)
        # 선택 표시: 마지막 확정 달 합계, 작년 같은 달 합계
        for i in (n - 1, n - 13):
            if 0 <= i < n and total_full[i + 12] is not None:
                ax.text(i, bottom[i] + hi * 0.02, f'{bottom[i]:,.1f}', ha='center', va='bottom', fontsize=8.5, color=INK, fontweight='bold')
        # 마지막 확정 달 막대 옆 이름·비중 (색만으로 구분하지 않게)
        lastv = {nm: vals[nm][-1] for nm in names}
        tot = sum(lastv.values()) or 1
        xr = n + (1.0 if pre and pre[0] > d['last'] else 0) + 0.6
        labs, cum = [], 0
        for nm in names:
            v = lastv[nm]
            if v / tot >= 0.03:
                labs.append([cum + v / 2, f'{nm} {v / tot * 100:.0f}%'])
            cum += v
        gap = hi * 1.12 * 0.075                                      # 이름끼리 겹치지 않게 위로 민다
        for i in range(1, len(labs)):
            labs[i][0] = max(labs[i][0], labs[i - 1][0] + gap)
        for y, t in labs:
            ax.text(xr, y, t, va='center', ha='left', fontsize=8.5, color=INK2, clip_on=False)
        ax.set_ylim(0, hi * 1.12)
        ax.set_xlim(-0.6, n + (1 if pre and pre[0] > d['last'] else 0) - 0.4)
        ax.set_facecolor(SURFACE)
        ax.grid(axis='y', color=GRID, lw=0.8, zorder=0)
        for s in ('top', 'right', 'left'):
            ax.spines[s].set_visible(False)
        ax.spines['bottom'].set_color('#c3c2b7')
        ax.tick_params(axis='y', length=0, labelsize=8.5, colors=MUTED)
        ax.tick_params(axis='x', length=0, labelbottom=False)
        ax.set_title(p['title'], loc='left', fontsize=13.5, fontweight='bold', color=INK, pad=34)
        ax.text(0, 1.09, p['note'] + (f" · 산업부 {int(p['pre_note'][0][5:])}월 잠정 {p['pre_note'][1] / 1e8:,.1f}억$ ({p['pre_note'][2] * 100:+.1f}%)"
                                       if p.get('pre_note') and p['pre_note'][0] > d['last'] else ''),
                transform=ax.transAxes, fontsize=9, color=MUTED, va='bottom')
        handles = [Patch(facecolor=c, edgecolor='none', label=nm) for nm, c in zip(names, colors)]
        ax.legend(handles=handles, loc='lower left', ncol=len(names), fontsize=8.5, frameon=False, handlelength=1.0,
                  columnspacing=1.0, labelcolor=INK2, bbox_to_anchor=(0, 0.995), borderaxespad=0)
        # 아래: 합계 전년비
        yy = [None if v is None else v * 100 for v in _yoy(total_full, n)]
        if pre and pre[0] > d['last']:
            yy.append(pre[2] * 100)
        ay.axhline(0, color='#c3c2b7', lw=0.8)
        xs = [i for i, v in enumerate(yy) if v is not None]
        if xs:
            ay.plot(range(len(yy)), yy, color=INK2, lw=2, zorder=3)
            ay.scatter([xs[-1]], [yy[xs[-1]]], s=22, color=INK2, zorder=4)
            ay.text(xs[-1] + 0.25, yy[xs[-1]], f'{yy[xs[-1]]:+.0f}%', fontsize=8.5, color=INK, va='center', fontweight='bold')
        ay.set_facecolor(SURFACE)
        for s in ('top', 'right', 'left', 'bottom'):
            ay.spines[s].set_visible(False)
        ay.tick_params(axis='y', length=0, labelsize=8, colors=MUTED)
        ay.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f'{v:+.0f}%'))
        ay.set_xticks(range(len(xs_lab)), xs_lab)
        ay.tick_params(axis='x', length=0, labelsize=8, colors=MUTED)
        for lab in ay.get_xticklabels():
            if '잠정' not in lab.get_text() and not lab.get_text().endswith(('.01', '.04', '.07', '.10')):
                lab.set_visible(False)
        ay.set_ylabel('YoY', fontsize=8.5, color=MUTED, rotation=0, ha='right', va='center')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=SURFACE, metadata={'Software': None})          # 그림 파일에 라이브러리 이름을 남기지 않는다
    plt.close(fig)
    return path


def panel_pngs(d: dict, head: str = '') -> list:
    """칸마다 (PNG, 설명 HTML) — logs/export_decomp_1~4.png"""
    out = []
    for k, p in enumerate(d['panels']):
        out.append((chart(d, PNG.with_name(f'export_decomp_{k + 1}.png'), only=k), caption(d, p, head)))
    return out


def site(d: dict) -> dict:
    """consumer.json 'decomp' — 사이트가 직접 그린다. 금액은 달러, 앞 12개월은 YoY 계산에만 쓰고 빼서 보낸다"""
    n = len(d['months'])
    panels = []
    for p in d['panels']:
        s = p['series']
        tot_full = panel_totals(p, d['span'])
        pre = p['pre'] if p.get('pre') and p['pre'][0] > d['last'] else None
        panels.append({'title': p['title'], 'sector': p['sector'], 'note': p['note'],
                       'required': required_names(p), 'names': list(s), 'values': {k: [None if x is None else round(x) for x in v[12:]] for k, v in s.items()},
                       'yoy': [None if x is None else round(x, 4) for x in _yoy(tot_full, n)],
                       'pre': {'ym': pre[0], 'usd': pre[1], 'yoy': pre[2]} if pre else None, 'lines': lines(d, p)})
    return {'months': d['months'], 'last': d['last'], 'panels': panels}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--png', default=str(PNG))
    ap.add_argument('--months', type=int, default=24)
    a = ap.parse_args()
    conn = sqlite3.connect(f'file:{TRADE_DB}?mode=ro', uri=True)
    d = data(conn, a.months)
    print(chart(d, Path(a.png)))
    for path, cap in panel_pngs(d):
        print(path, '\n' + cap + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
