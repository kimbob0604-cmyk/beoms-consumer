"""
월간 수출 확정치: 관심 품목 × 회사 지역(export_watch.json) → 월·분기 표, 텔레그램 알림

관세청 시군구 × HS6 수출(db/trade.db, collect_trade.py)에서 품목마다 회사 공장·신고 지역의 금액을 더한다.
- 월: 최근 13개월 금액과 전년 동월비(YoY)·전월비(MoM)
- 분기: 진행 중인 분기(QTD, 들어온 달까지)와 지난 8개 분기, 전년 동기비·전분기비.
  QTD 의 전년비는 작년 같은 달들끼리(10월만 있으면 작년 10월과) 비교한다. 전분기비는 완결 분기만.

확정치는 매월 15일 전후에 올라온다. collect_trade.py 가 전월 확정치를 빠짐없이 받아야(실패 없이 끝난 갱신) trade.db meta 의
complete_ym 이 그 달이 되고, 여기서는 그 달까지만 쓴다(중간에 끊긴 수집으로 반쪽짜리 숫자를 보내지 않게).

알림은 새 달(complete_ym)이 처음 생긴 날 한 번만 보낸다(meta watch_notified). 봇은 @beomjun_consumer_bot(bot.py —
이 폴더 .env 의 CONSUMER_TG_TOKEN·CONSUMER_TG_CHAT). CONSUMER_TG_ENABLED=1 이어야 실제로 보낸다 — 아니면 미리보기만 남긴다.
보내는 것 (2026-12-13 사용자 '중요한 건 화장품 및 식품'): 화장품 한 통, 식품 한 통. 통마다 품목별, 국가별 누적 막대 차트(charts, 다올 그림 모양) 아래에
품목별(전국), 국가별, 회사별 '이름 금액' / '(YoY, MoM)' 글을 붙인다(의료관광 알림과 같은 양식). 구성은 export_watch.json 의 alert.
회사는 그 지역 수출이 회사 것으로 확인되는 곳만 넣는다(수출입 채널 기록이 있거나, 매출과의 상관 0.5 이상에 비중 10% 이상).
회사마다 어느 지역, 품목, 기간으로 볼지와 맞춰 볼 실적(fit)은 2026-12-14 에 과거 추정 오차로 골랐다(설정의 why).
에이피알과 달바글로벌은 지역 수출이 매출과 맞지 않아 틱톡샵 주간 판매액(다올 채널의 추정치, collect_sellthrough.py)과 아마존 점유율(newsbot 집계)로 대신한다
(설정의 online, db/altdata.db. 참고용). 남의 집계라 이 봇(개인 대화)에만 쓰고 공개 사이트에는 올리지 않는다.
톡신, 미용 의료기기, 임플란트 등은 알림에서 빼고 사이트 표(cats)에만 둔다. run_daily.py 가 사이트 빌드와 배포 뒤에 부른다.

  python3 export_watch.py                  # 최신 달 메시지 미리보기 (보내지 않음)
  python3 export_watch.py --notify         # 새 달이면 보낸다 (daily.py 가 수출 통계 수집 뒤에 부른다)
  python3 export_watch.py --notify --force # 이미 보낸 달이어도 다시 보낸다
  python3 export_watch.py --mark 2026-10   # 그 달은 보낸 것으로 표시만 (첫 설정 때 지난 달을 다시 보내지 않게)
  python3 export_watch.py --png out.png    # 차트 사진만 그려 본다 (out_화장품.png, out_식음료.png, 보내지 않음)
"""

import argparse
import calendar
import html
import json
import math
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean, median

import requests

import consumer as K
import export_decomp as D
import tg_chart
from bot import CAPTION_MAX, caption_len, send, send_photo, tg_target  # noqa: F401  (@beomjun_consumer_bot — 테스트가 W.send 를 바꿔 끼운다)

ROOT = Path(__file__).resolve().parent
CFG = ROOT / 'export_watch.json'
TRADE_DB = ROOT / 'db' / 'trade.db'
ALT_DB = ROOT / 'db' / 'altdata.db'             # collect_altdata.py 가 날마다 쌓는 아마존, 틱톡 지표
PNG = ROOT / 'logs' / 'export_watch.png'      # export_watch_분야.png 로 보낼 때마다 새로 그린다 (logs/ 는 git 밖)
N_MONTHS, N_QUARTERS = 13, 8
# 차트에서 아래부터 쌓는 색. 설정(alert)의 첫 품목과 '기타' 나라가 갈색으로 맨 위에 온다
COLORS = (tg_chart.GRAY, tg_chart.BLUE, tg_chart.BLACK, tg_chart.TAN, tg_chart.DARK)
AMAZON = {'US': '미국', 'UK': '영국', 'DE': '독일', 'FR': '프랑스', 'ES': '스페인'}
FULL_MONTH, WEEK_DAYS, MONTH_WEEKS, N_WEEKS = 0.8, 4, 3, 52     # 한 달의 80% 이상, 한 주에 4일 이상, 주간 값은 한 달에 3주 이상 있어야 평균을 낸다
CHART_NATIONS = ('미국', '중국', '유럽', '일본', '아세안')     # 순서와 색을 고정한다(달마다 순위로 바꾸지 않는다), 나머지는 기타


# ------------------------------------------------------------
# 계산
# ------------------------------------------------------------

def load_cfg(path: Path = CFG) -> dict:
    return json.loads(path.read_text(encoding='utf-8'))


def ym_add(ym: str, k: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + k
    return f'{y + m // 12:04d}-{m % 12 + 1:02d}'


def complete_ym(tconn) -> str:
    """빠짐없이 받은 마지막 달. meta complete_ym 이 없으면(예전 DB) 시군구 통계의 마지막 달"""
    row = tconn.execute("SELECT v FROM meta WHERE k = 'complete_ym'").fetchone()
    if row and row[0]:
        return row[0]
    return tconn.execute('SELECT MAX(ym) FROM sgg').fetchone()[0]


def region_series(tconn, hs6: list, regions: list, months: list) -> list:
    """그 지역들 × HS6 들의 월 금액(달러). 시군구 통계가 없는 달은 None, 있는데 그 지역 값이 없으면 0"""
    have = {r[0] for r in tconn.execute(
        'SELECT DISTINCT ym FROM sgg WHERE ym BETWEEN ? AND ?', (months[0], months[-1]))}
    out = {m: (0.0 if m in have else None) for m in months}
    q = (f'SELECT ym, sido, sgg, SUM(usd) FROM sgg WHERE hs6 IN ({",".join("?" * len(hs6))}) AND ym BETWEEN ? AND ? '
         'GROUP BY ym, sido, sgg')
    for ym, sido, sgg, usd in tconn.execute(q, (*hs6, months[0], months[-1])):
        if out.get(ym) is not None and usd and K.region_match(sido, sgg, regions):
            out[ym] += usd
    return [out[m] for m in months]


def ratio(a, b):
    return None if a is None or not b else a / b - 1


def quarter_label(ym: str) -> str:
    return f'{(int(ym[5:7]) - 1) // 3 + 1}Q{ym[2:4]}'


def quarters(months: list, v: list, n: int = N_QUARTERS) -> list:
    """[{q, v, yoy, qoq, qtd, nm}] 최근 분기부터. 진행 중인 분기는 qtd=True, nm=들어온 달 수"""
    by = dict(zip(months, v))
    last = months[-1]
    qi = (int(last[5:7]) - 1) // 3
    q_start = f'{last[:4]}-{qi * 3 + 1:02d}'
    out = []
    for k in range(n + 1):
        s = ym_add(q_start, -3 * k)
        ms = [ym_add(s, i) for i in range(3)]
        got = [m for m in ms if m <= last]
        nm = len(got)
        vals = [by.get(m) for m in got]
        if any(x is None for x in vals):
            break
        cur = sum(vals)
        py = [by.get(ym_add(m, -12)) for m in got]
        yoy = ratio(cur, sum(py)) if all(x is not None for x in py) else None
        out.append({'q': quarter_label(s), 'v': round(cur), 'yoy': yoy, 'qtd': nm < 3, 'nm': nm})
    for i, x in enumerate(out):
        nxt = out[i + 1] if i + 1 < len(out) else None
        x['qoq'] = ratio(x['v'], nxt['v']) if nxt and not x['qtd'] else None
    return out[:n + 1]


def build(tconn, cfg: dict = None) -> dict:
    """화면·메시지에 쓰는 표. 월은 최근 13개월, 분기는 QTD + 8개 분기"""
    cfg = cfg or load_cfg()
    last = complete_ym(tconn)
    span = [ym_add(last, -k) for k in range(12 * 3 + 2, -1, -1)]     # 계산용 3년+ (분기 전년비)
    cats = []
    for c in cfg['cats']:
        items = []
        for it in c['items']:
            v = region_series(tconn, it.get('hs6') or c['hs6'], it['regions'], span)
            cur, prev, py = v[-1], v[-2], v[-13]
            items.append({
                'n': it['n'], 'c': it.get('c'), 'un': bool(it.get('unlisted')), 'label': it['label'], 'hs6': it.get('hs6') or c['hs6'],
                'usd': cur, 'yoy': ratio(cur, py), 'mom': ratio(cur, prev),
                'm': [None if x is None else round(x) for x in v[-N_MONTHS:]],
                'q': quarters(span, v),
            })
        cats.append({'name': c['name'], 'hs6': c['hs6'], 'items': items})
    return {'last_ym': last, 'months': span[-N_MONTHS:], 'cats': cats, 'link': cfg.get('link')}


def gone_regions(tconn, regions: list, ym: str) -> list:
    """ym 통계에 이름이 아예 없는 지역. 행정구역이 바뀌면(2026-07 인천 중구 → 제물포구, 영종구 등) 값이 말없이 0 이 되므로
    그런 회사는 틀린 숫자를 보내는 대신 빼고 글 끝에 적는다"""
    have = tconn.execute('SELECT DISTINCT sido, sgg FROM sgg WHERE ym = ?', (ym,)).fetchall()
    return [r for r in regions if not any(K.region_match(a, b, [r]) for a, b in have)]


def _layers(named: list) -> list:
    """[(이름, 값)] → [(이름, 색, 값)] 아래부터. 첫 줄(대표 품목)이 갈색으로 맨 위"""
    return [(n, c, v) for (n, v), c in zip(named[1:], COLORS)] + [(named[0][0], tg_chart.BROWN, named[0][1])]


def estimate(fit: dict, months: list, v: list, fx: dict) -> dict | None:
    """수출로 본 이번 분기 실적 전년비 {k, yoy, err}. ln(실적 전년비) = a + b × ln(원화 수출 전년비) (설정의 fit).
    수출 전년비는 이번 분기에 들어온 달까지(q 가 2 면 지난 분기도 더해서)를 작년 같은 달들과 비교한다.
    err 는 들어온 달 수(1~3)마다 다르다. 직전 분기 전년비가 그대로 간다고 본 오차(base)보다 못한 달에는 추정하지 않는다"""
    last = months[-1]
    start = ym_add(f'{last[:4]}-{(int(last[5:7]) - 1) // 3 * 3 + 1:02d}', -3 * (fit['q'] - 1))
    krw = {ym: u * fx[ym] for ym, u in zip(months, v) if u is not None and fx.get(ym)}
    now = [ym for ym in months if ym >= start]
    err = fit['err'][(int(last[5:7]) - 1) % 3]
    if err >= fit['base'] or any(ym not in krw or ym_add(ym, -12) not in krw for ym in now):
        return None
    r = ratio(sum(krw[ym] for ym in now), sum(krw[ym_add(ym, -12)] for ym in now))
    return None if r is None or r <= -1 else {'k': fit['k'], 'yoy': math.exp(fit['a'] + fit['b'] * math.log(1 + r)) - 1, 'err': err}


def _panel(name: str, months: list, series: list, start: str) -> dict:
    """차트 한 칸 {name, months, series, line}. line 은 합계의 전년비. start 부터, 앞쪽에 자료가 아예 없는 달은 빼고 자른다"""
    tot = [None if any(v[i] is None for _, _, v in series) else sum(v[i] for _, _, v in series) for i in range(len(months))]
    line = [ratio(t, tot[i - 12]) if i >= 12 and t is not None else None for i, t in enumerate(tot)]
    k = next((i for i, ym in enumerate(months) if ym >= start and any(v[i] is not None for _, _, v in series)), len(months) - 1)
    return {'name': name, 'months': months[k:], 'series': [(n, c, v[k:]) for n, c, v in series], 'line': line[k:]}


def chained(rows: list) -> dict:
    """[(기준 기간, 날짜, 지수)] → {날짜: 지수}. 원자료는 기준 기간이 날마다 밀려 같은 날도 값이 다르다 →
    최신 기준에 맞춰, 옛 기준은 겹치는 날의 배율(중앙값)을 곱해 이어 붙인다. 겹치는 날이 없으면 거기서 멈춘다"""
    by = {}
    for base, d, v in rows:
        by.setdefault(base, {})[d] = v
    out = {}
    for base in sorted(by, reverse=True):
        same = [out[d] / v for d, v in by[base].items() if d in out and v]
        if out and not same:
            break
        k = median(same) if same else 1
        for d, v in by[base].items():
            out.setdefault(d, v * k)
    return out


def month_avg(days: dict, ym: str):
    """그 달 하루 값의 평균. 값이 있는 날이 80% 미만이면 None (반쪽 달로 전월비를 내지 않는다)"""
    v = [x for d, x in days.items() if d[:7] == ym]
    return fmean(v) if len(v) >= FULL_MONTH * calendar.monthrange(int(ym[:4]), int(ym[5:7]))[1] else None


def week_avg(days: dict, weeks: list) -> list:
    out = []
    for w in weeks:
        v = [days[k] for k in ((w + timedelta(i)).isoformat() for i in range(7)) if k in days]
        out.append(fmean(v) if len(v) >= WEEK_DAYS else None)
    return out


def online(rows: list, last: str, path: Path = None) -> dict:
    """수출 대신 보는 회사의 틱톡샵 판매(주평균 달러)와 아마존 점유율(%) → {items: 글 칸, panels: 주간 차트 칸, base: 지수 100 인 달}.
    틱톡샵 판매액은 다올 채널의 주간 추정치(sell 표). 그 달 값이 모자라면 newsbot 판매 지수(처음 온전한 달 = 100)로 대신하고 base 를 적는다.
    last 달까지만 쓴다. 그 달이 반쪽이거나 자료가 없으면 그 칸을 뺀다"""
    out = {'items': [], 'panels': [], 'base': None}
    path = path or ALT_DB
    if not rows or not path.exists():
        return out
    conn = sqlite3.connect(f'{path.resolve().as_uri()}?mode=ro', uri=True)
    prev, end = ym_add(last, -1), f'{last}-31'
    get = lambda c, src, key: conn.execute(
        'SELECT base, d, v FROM series WHERE code = ? AND src = ? AND key = ? AND d <= ? AND v IS NOT NULL ORDER BY base, d', (c, src, key, end)).fetchall()
    has_sell = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'sell'").fetchone()
    try:
        for x in rows:
            sell = {}                                        # {그 7일의 가운데 날: 백만달러} → 달과 주는 가운데 날로 가른다
            for e, usd in conn.execute('SELECT end, usd FROM sell WHERE code = ? ORDER BY end', (x['c'],)) if has_sell else ():
                mid = (date.fromisoformat(e) - timedelta(3)).isoformat()
                if mid <= end:
                    sell[mid] = usd / 1e6
            weekly = lambda ym: (lambda v: fmean(v) if len(v) >= MONTH_WEEKS else None)([u for d, u in sell.items() if d[:7] == ym])
            if weekly(last) is not None:
                tt, cur, was, by_week = sell, weekly(last), weekly(prev), lambda ws: [next((u for d, u in sell.items() if w <= date.fromisoformat(d) < w + timedelta(7)), None) for w in ws]
                name, shown, key = '틱톡샵', f'주 {cur:,.1f}백만$', '틱톡샵(백만달러)'
            else:
                tt = chained(get(x['c'], 'tiktok', 'index'))
                first = next((m for m in sorted({d[:7] for d in tt}) if month_avg(tt, m)), None)
                k = 100 / month_avg(tt, first) if first else 1
                tt = {d: v * k for d, v in tt.items()}
                cur, was, by_week = month_avg(tt, last), month_avg(tt, prev), lambda ws, tt=tt: week_avg(tt, ws)
                name, shown, key = '틱톡 지수', f'{cur or 0:,.0f}', '틱톡 지수'
                if cur is not None:
                    out['base'] = max(out['base'] or first, first)
            if cur is not None:
                out['items'].append({'n': f'{x["n"]} {name}', 'v': shown, 'mom': None if not was else _pct(cur / was - 1)})
            cur_tt = cur
            shares = {cc: {d: v for _, d, v in get(x['c'], 'amazon', cc)} for cc in x['amazon']}
            for cc, days in shares.items():
                cur, was = month_avg(days, last), month_avg(days, prev)
                if cur is not None:
                    out['items'].append({'n': f'{x["n"]} 아마존 {AMAZON[cc]}', 'v': f'{cur:.1f}%', 'mom': None if was is None else f'{cur - was:+.1f}%p'})
            cc = x['amazon'][0]
            seen = sorted({*tt, *shares[cc]})
            if cur_tt is not None and seen:
                a, b = date.fromisoformat(seen[0]), date.fromisoformat(seen[-1])
                a -= timedelta(a.weekday())
                weeks = [a + timedelta(7 * i) for i in range((b - a).days // 7 + 1)][-N_WEEKS:]
                while by_week(weeks[-1:]) == week_avg(shares[cc], weeks[-1:]) == [None]:      # 며칠뿐인 마지막 주는 빈칸으로 남기지 않는다
                    weeks.pop()
                out['panels'].append({'name': x['n'], 'weeks': weeks, 'series': [(key, tg_chart.TAN, by_week(weeks))],
                                      'line': [None if v is None else v / 100 for v in week_avg(shares[cc], weeks)],
                                      'keys': (key, f'아마존 {AMAZON[cc]} 점유율(우)')})
    finally:
        conn.close()
    return out


def alerts(tconn, cfg: dict = None) -> list:
    """텔레그램으로 보낼 분야(화장품, 식품)마다 {name, sector, last_ym, cats, charts(누적 칸), corp(회사 칸), online(아마존, 틱톡), gone}.
    품목별과 국가별은 전국 통계, 회사별은 시군구 통계"""
    cfg = cfg or load_cfg()
    last = complete_ym(tconn)
    y = int(last[:4])
    start_long, start_short = f'{y - 5}-01', f'{y - 2}-01'          # 품목별은 길게, 국가별과 회사별은 짧게
    months = [ym_add(start_long, k) for k in range(60 + int(last[5:7]))]
    fx = dict(tconn.execute('SELECT ym, krw FROM fx'))
    if last not in fx and fx:                                       # 환율이 아직 안 들어온 새 달은 직전 달 값으로
        fx[last] = fx[max(fx)]
    G = {g['id']: g for g in json.loads(D.HS_FILE.read_text(encoding='utf-8'))['groups']}

    def item(name: str, v: list, fit: dict = None) -> dict:
        return {'n': name, 'usd': v[-1], 'yoy': ratio(v[-1], v[-13]), 'mom': ratio(v[-1], v[-2]), 'est': estimate(fit, months, v, fx) if fit else None}

    def nation(ids: list) -> list:
        """묶음 합. 한 묶음이라도 빠진 달은 None (반쪽 합을 내지 않는다)"""
        rows = [D.group_usd(tconn, G[i], months) for i in ids]
        return [None if any(x is None for x in col) else sum(col) for col in zip(*rows)]

    out = []
    for a in cfg.get('alert', []):
        big = lambda xs: sorted(xs, key=lambda it: -(it['usd'] or 0))
        goods = [(x['n'], nation([x['g']])) for x in a['items']]
        rows = big([item(n, v) for n, v in goods])
        if a.get('total'):
            rows.insert(0, item('전체', nation(a['total'])))
        cats = [{'name': '품목별', 'items': rows}]
        charts = [_panel(f'{a["name"]} 품목별 수출', months, _layers(goods), start_long)]
        ct = a.get('country')
        if ct:
            hs6 = sorted({h for i in ct['g'] for h in G[i]['hs6']})
            by = D.region_usd(tconn, hs6, months, nation(ct['g']))
            rows = big([item(n.replace('·', ', ') + '향', v) for n, v in by.items() if n != '그 밖'])
            cats.append({'name': ct['name'], 'items': rows[:ct['top']]})
            rest = [None if any(x is None for x in col) else sum(col) for col in zip(*(v for n, v in by.items() if n not in CHART_NATIONS))]
            charts.append(_panel(f'{ct["chart"]} 국가별 수출', months, _layers([('기타', rest)] + [(n, by[n]) for n in CHART_NATIONS]), start_short))
        corp, gone = [], []
        for x in a['companies']:
            if x.get('nation'):                              # 지역이 아니라 전국 통계로 보는 회사는 이름에 적는다
                corp.append(({**x, 'n': f'{x["n"]}(전국 {", ".join(i["n"] for i in a["items"] if i["g"] in x["g"])})'}, nation(x['g'])))
                continue
            if gone_regions(tconn, x['regions'], last):
                gone.append(x['n'])
                continue
            hs6 = sorted({h for i in x['g'] for h in G[i]['hs6']})
            corp.append((x, region_series(tconn, hs6, x['regions'] + x.get('was', []), months)))
        cats.append({'name': '회사별', 'items': big([item(x['n'], v, x.get('fit')) for x, v in corp])})
        out.append({'name': a['name'], 'sector': a['sector'], 'last_ym': last, 'cats': cats, 'charts': charts,
                    'corp': [_panel(x['n'], months, [(x['n'], tg_chart.BLUE, v)], start_short) for x, v in corp],
                    'online': online(a.get('online', []), last), 'gone': gone})
    return out


# ------------------------------------------------------------
# 메시지
# ------------------------------------------------------------

def _musd(v) -> str:
    return '–' if v is None else f'{v / 1e6:,.1f}백만$'


def _pct(r) -> str:
    """+26% · -3.5% · +103% (100% 넘으면 소수점 없이, .0 은 뗌) — 숫자 알림 공통 규칙(medical_alert 도 이걸 쓴다)"""
    if r is None:
        return '–'
    v = round(r * 100, 0 if abs(r) >= 1 else 1)
    return '0%' if v == 0 else f'{v:+.0f}%' if v == int(v) else f'{v:+.1f}%'


def block(it: dict) -> str:
    """회사 한 칸: 이름 <b>금액</b> / (YoY …, MoM …). 비교할 값이 없는 쪽은 뺀다"""
    notes = [f'{k} {_pct(it[f])}' for k, f in (('YoY', 'yoy'), ('MoM', 'mom')) if it[f] is not None]
    return f'{html.escape(it["n"])} <b>{_musd(it["usd"])}</b>' + (f'\n({", ".join(notes)})' if notes else '')


def est_line(it: dict, last_ym: str) -> str:
    """회사 칸 셋째 줄: 수출로 본 이번 분기 실적 전년비와 과거 평균 오차"""
    e = it.get('est')
    return f'\n→ {(int(last_ym[5:7]) - 1) // 3 + 1}분기 {e["k"]} <b>{e["yoy"] * 100:+.0f}%</b> 추정 (오차 {e["err"] * 100:.0f}%)' if e else ''


def message(a: dict) -> str:
    """분야 하나의 텔레그램 HTML 글 (2026-12-12 의료관광 알림과 같은 양식). 첫 품목이 '전체'면 제목 바로 아래에 둔다"""
    y, m = a['last_ym'][:4], int(a['last_ym'][5:7])
    out = [f'<b>{y}.{m}월 {a["name"]} 수출 확정치 현황</b> (관세청)']
    for c in a['cats']:
        items = c['items']
        if items and items[0]['n'] == '전체':
            out.append(block(items[0]))
            items = items[1:]
        if items:
            out.append(f'<b>[{html.escape(c["name"])}]</b>\n' + '\n\n'.join(block(it) + est_line(it, a['last_ym']) for it in items))
    on = a.get('online') or {}
    if on.get('items'):
        out.append('<b>[온라인 판매]</b>\n' + '\n\n'.join(
            f'{html.escape(it["n"])} <b>{it["v"]}</b>' + (f'\n(MoM {it["mom"]})' if it['mom'] else '') for it in on['items']))
    nc = nowcast_lines(a['last_ym'], sector=a['sector'])
    if nc:
        out.append('\n'.join(nc))
    foot = ['※ 회사별은 본사, 공장 지역 수출 기준']
    if any(it.get('est') for c in a['cats'] for it in c['items']):
        foot.append(f'※ 추정은 YoY, {m}월까지 수출만 반영')
    if on.get('items'):
        base = f', 틱톡 지수는 {int(on["base"][:4])}.{int(on["base"][5:])}월=100' if on['base'] else ''
        src = ', 틱톡샵은 다올투자증권 추정 미국 판매액' if any('틱톡샵' in it['n'] for it in on['items']) else ''
        foot.append(f'※ 온라인 판매는 참고용(매출 검증 전){src}{base}')
    if a['gone']:
        foot.append(f'※ 지역 이름이 바뀌어 뺀 회사: {html.escape(", ".join(a["gone"]))}')
    return '\n\n'.join(out + ['\n'.join(foot)])


def nowcast_lines(last_ym: str, path: Path = None, top: int = 5, sector: str = None) -> list:
    """종목 탭 추정판(build_consumer → consumer.json 'nowcast')의 요약 — 이번 달 수출로 다시 계산한 분기 매출의 상향·하향 (2026-12-07 사용자 '봇에도 붙여').
    consumer.json 이 이번 달 수출로 빌드된 것일 때만 (run_daily 는 빌드 뒤에 알림을 보낸다). 없으면 []. sector 를 주면 그 분야 종목만"""
    path = path or ROOT / 'public' / 'data' / 'consumer.json'
    try:
        d = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    b = d.get('nowcast')
    if not b or b.get('last_ym') != last_ym:
        return []
    rows = [s for s in d.get('stocks', []) if s.get('nc') and s['nc']['q'] == b['q'] and sector in (None, s.get('sector'))]
    shown = [s for s in rows if s['nc']['est'] is not None]
    if not shown:
        return []
    base, est = sum(s['nc']['base'] for s in shown), sum(s['nc']['est'] for s in shown)
    q = f"{b['q'][2:4]}년 {b['q'][5]}분기"
    done = sum(1 for x in b['progress'] if x['done'])
    out = [f'<b>[수출로 본 {q} 매출]</b>',
           f"{len(shown)}곳 중 <b>{sum(1 for s in shown if s['nc']['yoy'] >= 0)}곳 증가</b>",
           f"(합계 YoY {_pct(est / base - 1 if base else None)}, {int(last_ym[5:7])}월까지 {done}/3개월)"]
    revs = [s for s in rows if s['nc'].get('rev') and abs(s['nc']['rev']['chg']) >= b.get('rev_min', 0.02)]
    ups = sorted((s for s in revs if s['nc']['rev']['chg'] > 0), key=lambda s: -s['nc']['rev']['chg'])[:top]
    dns = sorted((s for s in revs if s['nc']['rev']['chg'] < 0), key=lambda s: s['nc']['rev']['chg'])[:top]
    item = lambda s: f"{html.escape(s['n'])} {_pct(s['nc']['rev']['chg'])}"
    out += [f"{k} {', '.join(item(s) for s in v)}" for k, v in (('상향', ups), ('하향', dns)) if v]     # 없으면 줄을 뺀다
    if b.get('mix') and sector in (None, '화장품'):
        out.append('화장품은 직전 분기 흐름과 섞은 값')
    return out


# ------------------------------------------------------------
# 차트 사진
# ------------------------------------------------------------

def week_ticks(weeks: list) -> tuple:
    """달이 바뀌는 첫 주에 26.10. 눈금은 여섯 개까지"""
    at = [i for i, w in enumerate(weeks) if i == 0 or w.month != weeks[i - 1].month]
    at = at[::-(-len(at) // 6)]
    return at, [f'{weeks[i]:%y.%m}' for i in at]


def charts(a: dict, path: Path = None) -> list:
    """사진 두 장: 품목별과 국가별 누적 막대(합계 전년비 선), 회사마다 한 칸씩(막대 + 전년비 선). 모양은 의료관광 차트와 같다(tg_chart.py)"""
    last, src = a['last_ym'], '자료: 관세청 수출입 무역통계(공공데이터포털)'
    til = f'(~{last[:4]}.{int(last[5:])}월)'
    path = Path(path or PNG.with_name(f'{PNG.stem}_{a["sector"]}.png'))
    mil = lambda p: {**p, 'series': [(n, c, [None if x is None else x / 1e6 for x in v]) for n, c, v in p['series']]}
    out = [tg_chart.stack([{**mil(p), 'title': f'{p["name"]} {til}', 'unit': '백만달러'} for p in a['charts']], path, src)]
    if a['corp']:
        cells = [{**mil(p), 'title': p['name'], 'note': f'{_musd(p["series"][0][2][-1])}, YoY {_pct(p["line"][-1])}'} for p in a['corp']]
        head, note = f'{a["name"]} 회사별 수출 {til}', f'{src}, 본사와 공장 지역의 수출'
        on = (a.get('online') or {}).get('panels')
        if on:                                               # 수출 칸과 섞이지 않게 새 줄에서 시작한다
            cells += [None] * (len(cells) % 2) + [{**p, 'title': p['name'], 'ticks': week_ticks(p['weeks'])} for p in on]
            head, note = f'{a["name"]} 회사별 수출, 온라인 판매 {til}', f'{note} / 온라인 판매는 다올투자증권 추정, newsbot 집계(참고용)'
        out.append(tg_chart.grid(head, '백만달러', cells, path.with_name(f'{path.stem}_회사{path.suffix}'), note))
    return out


# ------------------------------------------------------------
# 보내기
# ------------------------------------------------------------

def get_meta(tconn, k: str):
    row = tconn.execute('SELECT v FROM meta WHERE k = ?', (k,)).fetchone()
    return row[0] if row else None


def set_meta(tconn, k: str, v: str) -> None:
    tconn.execute('INSERT OR REPLACE INTO meta VALUES (?, ?)', (k, v))
    tconn.commit()


def deliver(a: dict, token: str, chat: str, log=print) -> None:
    """분야 하나를 사진 두 장으로: 품목별, 국가별 차트 + 글, 이어서 회사별 차트(소리 없이). 묶음으로 보내면 두 장이 반쪽 크기로 나란히 떠서 따로 보낸다.
    글이 사진 설명 한도를 넘으면 첫 사진 뒤에 글을 따로, 차트를 못 그리면 글만"""
    text = message(a)
    try:
        first, *rest = charts(a)
    except Exception as e:                                   # 그림이 안 그려져도 글은 보낸다
        log(f'수출 알림({a["name"]}): 차트를 못 그려 글만 보낸다 ({e})')
        return send(text, token, chat)
    if caption_len(text) <= CAPTION_MAX:
        send_photo(first, text, token, chat)
    else:
        send_photo(first, text.split('\n', 1)[0], token, chat)
        send(text, token, chat)
    for png in rest:
        try:
            send_photo(png, '', token, chat, silent=True)
        except (requests.RequestException, RuntimeError, OSError) as e:      # 글은 이미 나갔다. 실패로 두면 다음 실행이 글까지 또 보낸다
            log(f'수출 알림({a["name"]}): 회사별 차트를 못 보냄 ({e})')


def notify(tconn, force: bool = False, log=print) -> int:
    """새 달이면 보내고 0. 보낼 것 없으면 0, 설정이 꺼져 있으면 4, 실패 1"""
    last, done = complete_ym(tconn), get_meta(tconn, 'watch_notified')
    if not force and done and last <= done:
        log(f'수출 알림: {last} 은 이미 보냈다')
        return 0
    todo = alerts(tconn)
    token, chat, enabled = tg_target()
    if not (enabled and token and chat):
        text = '\n\n'.join(message(a) for a in todo)
        log(f'수출 알림: 보내기가 꺼져 있다 (.env CONSUMER_TG_ENABLED=1, CONSUMER_TG_TOKEN, CONSUMER_TG_CHAT). 미리보기:\n{text}')
        return 4
    for a in todo:
        key = f'watch_sent_{a["name"]}'                      # 한 통만 가고 끊기면 다음 실행에서 안 간 것만 보낸다
        if not force and get_meta(tconn, key) == last:
            continue
        try:
            deliver(a, token, chat, log)
        except (requests.RequestException, RuntimeError, OSError) as e:
            log(f'수출 알림 실패({a["name"]}): {e}')
            return 1
        set_meta(tconn, key, last)
    set_meta(tconn, 'watch_notified', last)
    log(f'수출 알림: {last} 보냄 ({", ".join(a["name"] for a in todo)})')
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--notify', action='store_true')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--mark')
    ap.add_argument('--png')
    a = ap.parse_args()
    if not TRADE_DB.exists():
        print('수출 통계 DB 가 아직 없습니다 (collect_trade.py 먼저). 건너뜁니다.')
        return 4
    tconn = sqlite3.connect(str(TRADE_DB), timeout=60)
    if a.mark:
        set_meta(tconn, 'watch_notified', a.mark)
        print(f'{a.mark} 을 보낸 것으로 표시했다')
        return 0
    if a.png:
        for x in alerts(tconn):
            out = Path(a.png)
            print(*charts(x, out.with_name(f'{out.stem}_{x["sector"]}{out.suffix or ".png"}')), sep='\n')
        return 0
    if a.notify:
        return notify(tconn, a.force)
    print('\n\n----------\n\n'.join(message(x) for x in alerts(tconn)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
