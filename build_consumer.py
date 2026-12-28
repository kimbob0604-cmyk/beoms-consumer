"""
소비재 탭 데이터: 관세청 수출 통계(db/trade.db) + 종목 설정(consumer_assets.json) → public/data/consumer.json

- 업황: 품목 묶음(consumer_hs.json)별 전국 월 수출(금액·중량 → 단가), 전년 대비, 국가별, 수출 상위 시군구
- 종목: 밸류체인 단계, 시총·POR, 수출 흐름(시군구×품목 또는 전국 묶음)의 월 시리즈,
        분기 수출(원화 환산)과 분기 매출의 전년비 상관(r)·수출이 설명하는 매출 비중, 수출로 본 분기 매출 추정(프리뷰)
- 급등 탐색: 시군구×HS6 의 3개월 수출이 크게 뛴 곳
- EU 수입(eu): Eurostat 화장품 바스켓의 한국·중국 수입액·점유율, 보고국별, HS 기여도 (collect_eu.py → eu_trade.py)
- 외국인 의료 소비(med): 한국관광 데이터랩 국적 × 진료과목 카드 결제 (collect_medical.py → medical.py)
- 미국 수입(us): UN Comtrade 미국 보고 화장품·톡신 수입 (collect_us.py → us_trade.py, EU 카드에서 전환)
- 주간 모멘텀 체크(mom): 관심 종목의 컨센서스 변화 × 주가 × 수급 × RSI (momentum.py)
- 방한 외래관광객(tour): KOSIS 한국관광공사 외래객 입국 국적별 월 입국자 (collect_tourism.py → tourism.py)
- 월간 확정치(watch): 관심 품목 × 회사 지역의 월·분기 금액 (export_watch.py — 같은 표를 텔레그램으로도 보낸다)
- 컨콜: DART 기업설명회(IR) 공시(consumer.json) + 텔레그램 컨콜 노트(consumer_calls.json — 방의 글 원문이라 공개 배포에서 뺀다)

환율은 월평균 원/달러(yfinance KRW=X, trade.db fx 표에 넣어 둔다). 분기 매출은 history.db fin(DART), 분기 컨센서스는 cns_quarter.

  python3 build_consumer.py
"""

import json
import sqlite3
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import dash  # noqa: F401  (범스보드 모듈 경로 — dash.py)
import consumer as K
import nowcast as NC            # 수출로 본 분기 매출 추정판·기록 (2026-12-07)
import db                      # 범스보드 dashboard.db
import eu_trade as EUT
import medical as MED
import momentum as MOM
import tourism as TOUR
import us_trade as UST
import export_watch as W
import scope as SCOPE
import amazon_top100 as AMZ    # NH 아마존 Top 100 PDF (2026-11-30)
import collect_motie as MO     # 산업부 월 수출입 동향 잠정치 (2026-12-01)
import export_decomp as ED     # 최근 24개월 월별 분해 차트 (2026-12-01)
import visits as V              # 범스보드
from build_naver import growth_extract, market_info, por_base
from collect_trade import DB as TRADE_DB, HS_FILE, connect as trade_connect

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'public' / 'data'
OUT, OUT_CALLS = DATA / 'consumer.json', DATA / 'consumer_calls.json'
OUT_AMZ = DATA / 'amazon_top100.json'   # 증권사 PDF 에서 옮긴 표라 이 컴퓨터에서만 — publish.py FILES 에 넣지 않는다
ASSETS = ROOT / 'consumer_assets.json'
FACTORIES = ROOT / 'consumer_factories.json'      # consumer_factories.py — DART 사업보고서의 생산·물류 사업장
HISTORY_DB = dash.DASH_DB / 'history.db'           # 범스보드 분기 실적(읽기만)
FS_DB = Path(__file__).resolve().parent / 'db' / 'dart_fs.db'   # 재무제표 통화 확인용 (collect_dart_fs.py)
CONCALL_DB = dash.DASH_DB / 'concall.db'           # 범스보드가 텔레그램에서 모은 컨콜 노트(읽기만)
COUNTRY = {'US': '미국', 'CN': '중국', 'JP': '일본', 'HK': '홍콩', 'VN': '베트남', 'TW': '대만', 'TH': '태국', 'SG': '싱가포르',
           'MY': '말레이시아', 'ID': '인도네시아', 'PH': '필리핀', 'RU': '러시아', 'AE': 'UAE', 'SA': '사우디', 'GB': '영국',
           'DE': '독일', 'FR': '프랑스', 'NL': '네덜란드', 'PL': '폴란드', 'AU': '호주', 'CA': '캐나다', 'MX': '멕시코',
           'IN': '인도', 'KZ': '카자흐스탄', 'TR': '튀르키예', 'ES': '스페인', 'IT': '이탈리아', 'BR': '브라질'}
CALL_WORDS = ('컨콜', '컨퍼런스콜', '컨퍼런스 콜', '콘퍼런스콜', '콘퍼런스 콜', '어닝콜', '어닝스콜', '실적발표회',
              'Conference Call', 'conference call', 'Earnings Call', 'earnings call')
TOP_COUNTRIES, TOP_SGG, SURGE_MIN_USD, SURGE_MIN_YOY, MAX_CALLS = 8, 8, 2_000_000, 0.5, 8
HEAT = ['US', 'CN', 'JP', 'HK', 'VN', 'TW', 'RU', 'AE', 'EU']          # 품목×국가 표의 열. EU 는 아래 나라들의 합
EU = ('DE', 'FR', 'NL', 'PL', 'ES', 'IT')
SCAN_TOP = 2          # 묶음마다 보여 줄 자동 탐색 후보 수


# ------------------------------------------------------------
# 환율 (월평균 원/달러)
# ------------------------------------------------------------

def fx_rates(tconn, ms: list) -> dict:
    """{ym: 원/달러}. 없는 달만 yfinance 로 받아 trade.db 에 넣는다. 못 받으면 가까운 달 값으로 채운다"""
    tconn.execute('CREATE TABLE IF NOT EXISTS fx (ym TEXT PRIMARY KEY, krw REAL)')
    have = dict(tconn.execute('SELECT ym, krw FROM fx'))
    this = date.today().strftime('%Y-%m')
    if any(m not in have for m in ms) or this in ms:
        try:
            import yfinance as yf
            h = yf.Ticker('KRW=X').history(start=f'{ms[0]}-01', interval='1d')['Close']
            by = defaultdict(list)
            for ts, v in h.items():
                if v == v:
                    by[ts.strftime('%Y-%m')].append(float(v))
            for ym, vs in by.items():
                if ym != this:                   # 이번 달은 아직 평균이 아니다
                    have[ym] = sum(vs) / len(vs)
                    tconn.execute('INSERT OR REPLACE INTO fx VALUES (?,?)', (ym, have[ym]))
            tconn.commit()
        except Exception as e:                   # 네트워크·형식 문제 — 있는 값으로 간다
            print('환율 받기 실패:', type(e).__name__, str(e)[:80])
    out, last = {}, None
    for m in ms:
        last = have.get(m, last)
        out[m] = last
    first = next((v for v in out.values() if v), 1350.0)
    return {m: (v or first) for m, v in out.items()}


# ------------------------------------------------------------
# 수출 시리즈
# ------------------------------------------------------------

class Trade:
    def __init__(self, tconn, hs: dict):
        self.c = tconn
        self.hs = hs
        self.groups = {g['id']: g for g in hs['groups']}
        last = tconn.execute('SELECT MAX(ym) FROM item').fetchone()[0]
        self.months = K.months(f"{hs['start_year']}-01", last) if last else []
        self.pos = {m: i for i, m in enumerate(self.months)}
        self._sgg = {}
        self._sgg_months = None
        self._greg = {}

    def _blank(self):
        return [None] * len(self.months)

    def _hs_where(self, g, col='hs'):
        """묶음의 전국 품목 조건. hs10 이 있으면 그것만(미용기기), 없으면 hs6 앞자리"""
        if g.get('hs10'):
            return f"{col} IN ({','.join('?' * len(g['hs10']))})", list(g['hs10'])
        return '(' + ' OR '.join(f'{col} LIKE ?' for _ in g['hs6']) + ')', [h + '%' for h in g['hs6']]

    def national(self, gid: str):
        """(월 금액, 월 중량) 달러·kg"""
        w, args = self._hs_where(self.groups[gid])
        usd, kg = self._blank(), self._blank()
        for ym, u, k in self.c.execute(f'SELECT ym, SUM(usd), SUM(kg) FROM item WHERE {w} GROUP BY ym', args):
            if ym in self.pos:
                usd[self.pos[ym]], kg[self.pos[ym]] = u, k
        return usd, kg

    def items(self, gid: str, n=6):
        """최근 12개월 수출이 큰 세부 품목 [(hs10, 이름, 12개월 합)]"""
        w, args = self._hs_where(self.groups[gid])
        since = self.months[-12] if len(self.months) >= 12 else self.months[0]
        return [(h, nm, u) for h, nm, u in self.c.execute(
            f'SELECT hs, MAX(name), SUM(usd) FROM item WHERE {w} AND ym >= ? GROUP BY hs ORDER BY 3 DESC LIMIT ?', args + [since, n])]

    def countries(self, gid: str):
        """{국가: 월 금액}. 국가별 통계는 HS6 줄(또는 hs10 지정 묶음은 그 HS10)"""
        g = self.groups[gid]
        keys = g.get('hs10') or g['hs6']
        out = {}
        for ym, c, u in self.c.execute(
                f"SELECT ym, country, SUM(usd) FROM item_country WHERE hs IN ({','.join('?' * len(keys))}) GROUP BY ym, country", keys):
            if ym in self.pos:
                out.setdefault(c, self._blank())[self.pos[ym]] = u
        return out

    def sgg_rows(self, hs6: str):
        """{(시도, 시군구): 월 금액} — HS6 하나"""
        if hs6 not in self._sgg:
            d = {}
            for ym, sido, sgg, u in self.c.execute('SELECT ym, sido, sgg, usd FROM sgg WHERE hs6 = ?', (hs6,)):
                if ym in self.pos and u is not None:
                    d.setdefault((sido, sgg), self._blank())[self.pos[ym]] = u
            self._sgg[hs6] = d
        return self._sgg[hs6]

    def sgg_months(self) -> set:
        """시군구 통계가 들어온 달 (백필이 덜 됐으면 일부만)"""
        if self._sgg_months is None:
            self._sgg_months = {r[0] for r in self.c.execute('SELECT DISTINCT ym FROM sgg')}
        return self._sgg_months

    def group_regions(self, gid: str) -> dict:
        """{(시도, 시군구): 그 묶음의 월 금액} — 지역 자동 탐색용 (한 번 계산해 둔다)"""
        if gid not in self._greg:
            have = self.sgg_months()
            out = {}
            for hs6 in self.groups[gid]['hs6']:
                for key, v in self.sgg_rows(hs6).items():
                    acc = out.setdefault(key, [0.0 if m in have else None for m in self.months])
                    for i, x in enumerate(v):
                        if x is not None and acc[i] is not None:
                            acc[i] += x
            self._greg[gid] = out
        return self._greg[gid]

    def regional(self, gid: str, regions: list):
        """그 지역들의 묶음 수출 월 금액. 시군구 통계가 없는 달은 None, 있는데 그 지역 값이 없으면 0"""
        have = self.sgg_months()
        out = [0.0 if m in have else None for m in self.months]
        hit = False
        for hs6 in self.groups[gid]['hs6']:
            for (sido, sgg), v in self.sgg_rows(hs6).items():
                if K.region_match(sido, sgg, regions):
                    hit = True
                    for i, x in enumerate(v):
                        if x is not None and out[i] is not None:
                            out[i] += x
        return out if hit else None


def tail(v, n):
    return [None if x is None else round(x) for x in v[-n:]]


def group_cards(t: Trade) -> list:
    out = []
    for g in t.hs['groups']:
        if g.get('sgg_only') or g.get('hidden'):          # 전국 합이 의미 없는 묶음(지역 흐름에만 쓴다)
            continue
        usd, kg = t.national(g['id'])
        price = [u / k if u and k else None for u, k in zip(usd, kg)]
        cs = t.countries(g['id'])
        last12 = lambda v: sum(x or 0 for x in v[-12:])
        total12 = last12(usd)
        top = sorted(cs.items(), key=lambda kv: -last12(kv[1]))[:TOP_COUNTRIES]
        sggs = defaultdict(lambda: [None] * len(t.months))
        for hs6 in g['hs6']:
            for (sido, name), v in t.sgg_rows(hs6).items():
                acc = sggs[(sido, name)]
                for i, x in enumerate(v):
                    if x is not None:
                        acc[i] = (acc[i] or 0) + x
        top_sgg = sorted(sggs.items(), key=lambda kv: -last12(kv[1]))[:TOP_SGG]
        out.append({
            'id': g['id'], 'sector': g['sector'], 'label': g['label'], 'note': g.get('note'), 'mixed': bool(g.get('mixed')),
            'hs6': g['hs6'], 'usd': tail(usd, len(usd)), 'yoy': K.yoy(usd), 'yoy3': K.yoy(usd, span=3), 'pace': K.pace(usd, t.months),
            'price_yoy3': K.yoy([p for p in price], span=3) if all(p is not None for p in price[-15:]) else None,
            'kg_yoy3': K.yoy(kg, span=3), 'usd12': round(total12),
            'items': [{'hs': h, 'n': nm, 'usd12': round(u or 0)} for h, nm, u in t.items(g['id'])],
            'countries': [{'c': c, 'n': COUNTRY.get(c, c), 'usd': tail(v, 36), 'usd12': round(last12(v)),
                           'share': last12(v) / total12 if total12 else None, 'yoy3': K.yoy(v, span=3), 'pace': K.pace(v, t.months)} for c, v in top],
            'sgg': [{'sido': k[0], 'n': k[1], 'usd12': round(last12(v)), 'yoy3': K.yoy(v, span=3), 'pace': K.pace(v, t.months)} for k, v in top_sgg if last12(v) > 0],
            'heat': heat_row(cs, total12, len(t.months)),
        })
    return out


def heat_row(cs: dict, total12: float, n: int) -> dict:
    """{국가: [3개월 전년비, 최근 12개월 비중]} — 품목×국가 표의 한 줄. EU 는 여섯 나라의 합"""
    eu = [None] * n
    for c in EU:
        for i, x in enumerate(cs.get(c) or []):
            if x is not None:
                eu[i] = (eu[i] or 0) + x
    out = {}
    for c in HEAT:
        v = eu if c == 'EU' else cs.get(c)
        if not v or not any(v):
            continue
        s12 = sum(x or 0 for x in v[-12:])
        out[c] = [K.yoy([x or 0 for x in v], span=3), s12 / total12 if total12 else None]
    return out


# ------------------------------------------------------------
# 종목
# ------------------------------------------------------------

def scan_regions(t: Trade, gid: str, fx: dict, rev_q: dict, skip: list) -> list:
    """그 종목의 분기 매출과 같이 움직이는 수출 지역 후보 (묶음 하나). 이미 흐름으로 잡은 지역(skip)은 뺀다.
    수백 개 지역을 훑으므로 우연히 맞는 곳이 나올 수 있다 → 기준을 더 엄하게(SCAN_R·SCAN_NQ) 보고, 후보로만 보여 준다."""
    if len(rev_q) < K.SCAN_NQ:
        return []
    last4 = sorted(rev_q)[-4:]
    rev4 = sum(rev_q[q] for q in last4)
    out = []
    for (sido, name), usd in t.group_regions(gid).items():
        if K.region_match(sido, name, skip) or rev4 <= 0:
            continue
        rough = sum((u or 0) * fx[m] / 1e8 for u, m in zip(usd[-15:], t.months[-15:])) * 12 / 15     # 대략의 연간 수출(억원)
        if not (K.COVER_MIN * 0.5 <= rough / rev4 <= K.COVER_MAX * 2):                              # 규모가 전혀 안 맞는 지역은 계산도 안 한다
            continue
        st = flow_stats(t, usd, fx, rev_q)
        if K.qualified(st['r'], st['nq'], st['cover']) and st['r'] >= K.SCAN_R and st['nq'] >= K.SCAN_NQ:
            out.append(((sido, name), st))
    return sorted(out, key=lambda x: -x[1]['r'])[:SCAN_TOP]


def returns(conn) -> dict:
    """{code: (1개월, 3개월 수정주가 수익률)} — 시총 변화로 읽는다. 신고가 탭의 가격 행렬을 같이 쓴다"""
    try:
        import build_newhigh as NH
        m = NH.matrix(conn, NH.load_base(conn.execute('SELECT MIN(date) FROM price_daily').fetchone()[0]))
    except Exception as e:            # 과거 가격 DB 가 없을 때
        print('시총 변화 계산 건너뜀:', type(e).__name__)
        return {}
    C, out = m['C'], {}
    for code, i in m['idx'].items():
        row = C[i]
        if row[-1] != row[-1]:
            continue
        r = lambda k: round(float(row[-1] / row[-1 - k] - 1), 4) if len(row) > k and row[-1 - k] == row[-1 - k] and row[-1 - k] > 0 else None
        out[code] = (r(21), r(63))
    return out


def _fin_rows(hconn, code: str, acc: str) -> dict:
    rows = defaultdict(list)
    for year, reprt, fs, cur, cur_add in hconn.execute(
            'SELECT year, reprt, fs, cur, cur_add FROM fin WHERE code = ? AND acc = ?', (code, acc)):
        rows[fs].append({'year': year, 'reprt': reprt, 'cur': cur, 'cur_add': cur_add})
    return {fs: {q: v for q, v in K.single_quarters(r).items() if v is not None} for fs, r in rows.items()}


def fin_basis(hconn, code: str) -> str:
    """연결(CFS)이 기본. 매출의 별도(OFS) 최신 분기가 연결보다 뒤면 — 자회사를 정리해 연결 공시가 끊긴 회사
    (네오팜·노바렉스·엔에프씨) — 별도로 바꾼다. 기간을 섞지 않고 시리즈 전체를 바꾸며, 영업이익도 같은 기준을 쓴다"""
    s = _fin_rows(hconn, code, 'sales')
    cfs, ofs = s.get('CFS') or {}, s.get('OFS') or {}
    return 'OFS' if ofs and (not cfs or max(ofs) > max(cfs)) else 'CFS'


def fin_quarters(hconn, code: str, acc: str = 'sales', basis: str | None = None) -> dict:
    """{분기: 매출 또는 영업이익(억)} — 기준은 fin_basis. 공시 통화 그대로(원화가 아니면 to_krw 로 환산)"""
    basis = basis or fin_basis(hconn, code)
    return {q: v / 1e8 for q, v in (_fin_rows(hconn, code, acc).get(basis) or {}).items()}


def revenue_quarters(hconn, code: str) -> dict:
    return fin_quarters(hconn, code, 'sales')


def report_currency(fsconn, code: str, basis: str):
    """그 회사 재무제표의 통화 (db/dart_fs.db). 모르면 None — 외국기업(9로 시작하는 코드)은 원화라고 가정하지 않는다"""
    got = []
    if fsconn is not None:
        try:
            got = [c for c, in fsconn.execute('SELECT DISTINCT currency FROM fs_line WHERE code = ? AND fs = ?', (code, basis))]
        except sqlite3.Error:
            got = []
    if len(got) == 1:
        return got[0]
    return None if got or code.startswith('9') else 'KRW'


def quarter_fx(rates: dict, q: str):
    """그 분기 석 달의 월평균 원/달러. 한 달이라도 없으면 None (다른 달 값으로 채우지 않는다)"""
    y, n = int(q[:4]), int(q[5])
    v = [rates.get(f'{y}-{m:02d}') for m in range(n * 3 - 2, n * 3 + 1)]
    return sum(v) / 3 if all(v) else None


def to_krw(series: dict, currency, rates: dict) -> dict:
    """{분기: 억(공시 통화)} → {분기: 억원}. 달러만 환산하고, 환율이 없는 분기·모르는 통화는 비운다"""
    if currency == 'KRW':
        return series
    if currency != 'USD':
        return {}
    return {q: v * r for q, v in series.items() if (r := quarter_fx(rates, q))}


def fin_note(basis: str, currency) -> str | None:
    """화면에 붙일 설명. 연결·원화면 없음"""
    out = []
    if basis == 'OFS':
        out.append('연결 공시가 없어 별도 재무제표 기준')
    if currency == 'USD':
        out.append('달러 공시를 분기 평균 환율로 원화 환산')
    elif currency != 'KRW':
        out.append('공시 통화를 확인하지 못해 매출·영업이익을 비움')
    return ' · '.join(out) or None


def margin_4q(rev_q: dict, op_q: dict):
    """최근 4개 분기(매출·영업이익이 둘 다 있는) 합산 영업이익률. 없으면 None"""
    qs = sorted(set(rev_q) & set(op_q))[-4:]
    rev = sum(rev_q[q] for q in qs)
    return sum(op_q[q] for q in qs) / rev if len(qs) == 4 and rev > 0 else None


def flow_stats(t: Trade, usd: list, fx: dict, rev_q: dict) -> dict:
    """흐름 하나의 통계: 전년비, 분기 수출(억원), 매출과의 상관, 수출이 설명하는 매출 비중"""
    krw = [None if u is None else u * fx[m] / 1e8 for u, m in zip(usd, t.months)]
    exp_q = {q: s for q, (s, k) in K.quarter_sums(t.months, krw).items() if k == 3}
    r, n = K.yoy_corr(exp_q, rev_q)
    common = [q for q in sorted(set(exp_q) & set(rev_q))][-4:]
    cover = sum(exp_q[q] for q in common) / sum(rev_q[q] for q in common) if len(common) == 4 and sum(rev_q[q] for q in common) > 0 else None
    return {'usd': tail(usd, len(usd)), 'yoy': K.yoy(usd), 'yoy3': K.yoy(usd, span=3), 'pace': K.pace(usd), 'r': r, 'nq': n, 'cover': cover, 'exp_q': exp_q,
            'cover_q': [common[0], common[-1]] if cover is not None else None}   # 비중을 낸 4개 분기


def mixed_part(t: Trade, ch: list, fx: dict, rev_q: dict) -> dict:
    """합친 흐름의 지역 목록과, 화장품이 아닌 품목(미용기기 등)이 섞였으면 화장품 품목만 다시 더한 값.
    화장품 품목 = 산업부 '화장품' 범위(export_decomp.COSMETIC)."""
    cos = [f for f in ch if t.groups[f['group']]['label'] in ED.COSMETIC]
    out = {'regions': list(dict.fromkeys(r for f in ch for r in f.get('regions', []))),
           'excluded': [t.groups[f['group']]['label'] for f in ch if f not in cos]}
    if out['excluded'] and cos:
        usd = [None if any(f['usd'][i] is None for f in cos) else sum(f['usd'][i] for f in cos) for i in range(len(t.months))]
        out['cosmetic'] = {**flow_stats(t, usd, fx, rev_q), 'parts': [t.groups[f['group']]['label'] for f in cos],
                           'regions': list(dict.fromkeys(r for f in cos for r in f.get('regions', [])))}
        del out['cosmetic']['exp_q']
    return out


def with_factories(s: dict, fac: dict) -> list:
    """종목 설정의 흐름 + DART 사업보고서의 공장·물류 사업장으로 만든 흐름(basis factory).
    품목 묶음마다 '사업장 전체 합' 하나와, 사업장이 여럿이면 사업장 하나씩. 이미 설정에 있는 지역 조합은 다시 넣지 않는다."""
    flows = list(s['flows'])
    f = fac.get(s['code']) or {}
    sites = [x['region'] for x in f.get('sites', []) if x['kind'] in ('factory', 'logistics')]
    if not sites:
        return flows
    have = {(x['group'], tuple(sorted(x.get('regions') or []))) for x in flows if x['kind'] == 'sigungu'}
    src = f"DART {f.get('report', '사업보고서')} 생산설비 현황 (접수번호 {f.get('rcept_no')})"
    for g in s['groups']:
        combos = [sites] + ([[r] for r in sites] if len(sites) > 1 else [])
        for i, regs in enumerate(combos):
            key = (g, tuple(sorted(regs)))
            if key in have:
                continue
            have.add(key)
            flows.append({'id': f"f-{g}" if i == 0 else f"f-{g}-{regs[0]}", 'kind': 'sigungu', 'group': g, 'regions': regs,
                          'basis': 'factory', 'nature': 'company', 'src': src})
    return flows


def place(names: list) -> str:
    """지역 이름 줄임: 셋까지는 모두, 넘으면 앞의 셋 + 외 N곳"""
    u = list(dict.fromkeys(names))
    if not u:
        return '전국'
    return '·'.join(u) if len(u) <= 3 else f"{'·'.join(u[:3])} 외 {len(u) - 3}곳"


def export_fit(flows: list) -> dict:
    """종목의 수출 연동 판정 → {k, why}.
    ok    = 회사 수출로 확인된 지역 흐름이 있다 (상관 0.6↑ · 8분기↑ · 수출÷매출 10~120%)
    loose = 매출의 의미 있는 몫(10~120%)인 지역 흐름은 있는데 매출과 같이 움직이지 않는다
    short = 그런 흐름은 있는데 비교할 분기가 모자라다 (상장·실적 이력이 짧다)
    small = 지역 흐름이 매출의 10%도 안 된다 — 해외 생산·내수·다른 사업이 크다
    mixed = 지역 흐름이 매출보다 크다 — 그 지역의 다른 회사 물량이 대부분이다
    none  = 회사 지역 흐름이 없다 — 전국 업황으로만 본다"""
    reg = [f for f in flows if f['kind'] == 'sigungu' and f['basis'] != 'scan' and f['cover'] is not None]
    good = [f for f in reg if f.get('ok')]
    if good:
        f = max(good, key=lambda x: x['r'])
        return {'k': 'ok', 'why': f"{f['label']} — 상관 {f['r']:.2f}, 매출의 {f['cover'] * 100:.0f}%"}
    sized = [f for f in reg if K.COVER_MIN <= f['cover'] <= K.COVER_MAX]
    if [f for f in sized if f['r'] is not None]:
        f = max((f for f in sized if f['r'] is not None), key=lambda x: x['r'])
        return {'k': 'loose', 'why': f"{f['label']} — 매출의 {f['cover'] * 100:.0f}%인데 매출과의 상관 {f['r']:.2f}"}
    if sized:
        f = sized[0]
        return {'k': 'short', 'why': f"{f['label']} — 매출의 {f['cover'] * 100:.0f}%, 비교할 분기가 {f['nq']}개뿐이라 판정 보류"}
    if reg and min(f['cover'] for f in reg) > K.COVER_MAX:
        f = min(reg, key=lambda x: x['cover'])
        return {'k': 'mixed', 'why': f"{f['label']} 수출이 매출의 {f['cover']:.1f}배 — 같은 지역 다른 회사 물량이 대부분"}
    if reg:
        f = max((f for f in reg if f['cover'] < K.COVER_MIN), key=lambda x: x['cover'])
        return {'k': 'small', 'why': f"가장 큰 지역 흐름({f['label']})도 매출의 {f['cover'] * 100:.1f}%"}
    return {'k': 'none', 'why': '회사 지역 흐름이 없어 전국 업황으로만 본다'}


def is_qualified(f: dict) -> bool:
    """회사 수출로 확인된 흐름인가. 자동 탐색 후보(scan)는 검수 전이라 확인으로 치지 않는다"""
    return f['kind'] == 'sigungu' and f['basis'] != 'scan' and K.qualified(f['r'], f['nq'], f['cover'])


def pick_main(flows: list) -> dict:
    """대표 흐름: 회사 수출로 확인된 지역 흐름(상관·비중 통과) → 채널 근거 지역 흐름 → 공장 소재지 흐름(사업장 전체 합) → 전국 묶음.
    본사 소재지 흐름(hq)은 확인되지 않으면 대표로 쓰지 않는다."""
    good = sorted((f for f in flows if is_qualified(f)), key=lambda f: -f['r'])
    if good:
        return good[0]
    for basis in ('channel', 'factory'):
        ch = [f for f in flows if f['kind'] == 'sigungu' and f['basis'] == basis and (basis != 'factory' or f['id'].count('-') == 1)]
        if ch:
            return ch[0]
    nat = [f for f in flows if f['kind'] == 'national']
    return nat[0] if nat else (flows[0] if flows else None)


def consensus_quarter(conn, code: str, q: str) -> tuple:
    """분기 컨센서스 (매출, 영업이익) 억. cns_quarter 의 period 는 분기 끝 달(YYYYMM). 없으면 (None, None)"""
    period = f'{q[:4]}{int(q[5]) * 3:02d}'
    r = conn.execute('SELECT sales, op FROM cns_quarter WHERE code = ? AND period = ? AND sales IS NOT NULL ORDER BY as_of DESC LIMIT 1',
                     (code, period)).fetchone()
    return (r[0], r[1]) if r else (None, None)


def consensus_sales(conn, code: str, q: str):
    return consensus_quarter(conn, code, q)[0]


def build_stocks(conn, hconn, t: Trade, assets: dict, fx: dict, d: str, fsconn=None) -> list:
    info, _ = market_info(conn, d)
    pv, gx = por_base(d), growth_extract(d)
    ret = returns(conn)
    fac = json.loads(FACTORIES.read_text(encoding='utf-8')) if FACTORIES.exists() else {}
    labels = {g['id']: g['label'] for g in t.hs['groups']}
    rates = dict(t.c.execute('SELECT ym, krw FROM fx'))         # 채우지 않은 원본 환율 (달러 공시 환산용)
    out = []
    for s in assets['stocks']:
        code = s['code']
        rev_q, op_q, note = {}, {}, None
        if hconn is not None:
            basis = fin_basis(hconn, code)
            raw = fin_quarters(hconn, code, 'sales', basis)
            if raw:
                ccy = report_currency(fsconn, code, basis)
                rev_q = to_krw(raw, ccy, rates)
                op_q = to_krw(fin_quarters(hconn, code, 'op', basis), ccy, rates)
                note = fin_note(basis, ccy)
        flows = []
        cand = with_factories(s, fac)
        for f in cand:
            usd = t.regional(f['group'], f['regions']) if f['kind'] == 'sigungu' else t.national(f['group'])[0]
            if usd is None or not any(usd):
                continue
            st = flow_stats(t, usd, fx, rev_q)
            names = [r.split(':')[1] for r in f.get('regions', [])]
            flows.append({'id': f['id'], 'kind': f['kind'], 'group': f['group'], 'basis': f['basis'], 'nature': f['nature'],
                          'label': f"{labels[f['group']]} — {place(names)}", **st,
                          **({'regions': f['regions']} if f['kind'] == 'sigungu' else {}),
                          **({'src': f['src']} if f.get('src') else {})})
            flows[-1]['ok'] = is_qualified(flows[-1])
        ch = [f for f in flows if f['kind'] == 'sigungu' and f['basis'] == 'channel']
        if len(ch) > 1:                               # 채널 근거 지역 흐름이 여럿이면 합친 '회사 흐름'도 본다
            usd = [None if any(f['usd'][i] is None for f in ch) else sum(f['usd'][i] for f in ch) for i in range(len(t.months))]
            flows.insert(0, {'id': 'c-all', 'kind': 'sigungu', 'group': ch[0]['group'], 'basis': 'channel', 'nature': 'company',
                             'label': '회사 흐름 합 — ' + ' + '.join(f['label'].split(' — ')[0] for f in ch), **flow_stats(t, usd, fx, rev_q),
                             **mixed_part(t, ch, fx, rev_q)})
            flows[0]['ok'] = is_qualified(flows[0])
        main = pick_main(flows)
        taken = [r for f in cand if f['kind'] == 'sigungu' for r in f['regions']]
        for gid in s['groups']:                       # 자동 탐색 후보 (대표 흐름 선정에는 쓰지 않는다)
            for (sido, name), st in scan_regions(t, gid, fx, rev_q, taken):
                flows.append({'id': f's-{gid}-{sido}-{name}', 'kind': 'sigungu', 'group': gid, 'basis': 'scan', 'nature': 'candidate',
                              'label': f"{labels[gid]} — {name}", 'ok': False, **st})
        fit = export_fit(flows)
        prev, past, nxt = None, [], None
        opm = margin_4q(rev_q, op_q)
        if main and is_qualified(main):
            todo = [q for q in sorted(main['exp_q']) if q not in rev_q]
            if todo:
                cs, co = consensus_quarter(conn, code, todo[-1])
                prev = K.preview(main['exp_q'], rev_q, todo[-1], cs, opm=opm, cns_op=co)
            # 진행 중인 분기: 들어온 달만으로 분기 수출을 어림해 같은 식에 넣는다 (달이 다 차면 위의 프리뷰로 바뀐다)
            krw = [None if u is None else u * fx[m] / 1e8 for u, m in zip(main['usd'], t.months)]
            part = K.partial_quarter(t.months, krw)
            if part and part[0] not in rev_q:
                cs, co = consensus_quarter(conn, code, part[0])
                nxt = K.preview({**main['exp_q'], part[0]: part[1]}, rev_q, part[0], cs, opm=opm, cns_op=co)
                if nxt:
                    nxt = {**nxt, 'months': part[2], 'verdict': None}      # 덜 찬 분기는 판정을 내지 않는다
            past = [{'q': h['q'], 'est': round(h['est']), 'act': round(h['act']), 'err': round(h['err'], 4)}
                    for h in K.hindcast(main['exp_q'], rev_q)]
        nc = nowcast_row(t, fx, flows, rev_q, opm, s['sector'] in NC.MIX_SECTORS)
        qs = sorted(set(rev_q) | set(main['exp_q'] if main else {}))[-14:]
        # 화면에서 프록시(흐름)를 바꿔 다시 계산할 때 쓰는 값: 분기 매출, 아직 실적이 안 나온 분기의 컨센서스, 영업이익률
        last_rev = max(rev_q) if rev_q else ''
        cnsq = {q: list(consensus_quarter(conn, code, q)) for q in sorted({K.quarter(m) for m in t.months}) if q > last_rev}
        i = info.get(code) or {}
        out.append({
            'c': code, 'n': s['name'], 'sector': s['sector'], 'stage': s['stage'], 'memo': s.get('memo') or None,
            'reviewed': bool(s.get('reviewed')), 'mk': i.get('mk'), 'w': i.get('w'), 'mc': i.get('mc'), 'p': i.get('p'), 'ch': i.get('ch'),
            **(pv.get(code) or {'fy0': None, 'ops': []}), 'gx': gx.get(code),
            'ret1': (ret.get(code) or (None, None))[0], 'ret3': (ret.get(code) or (None, None))[1],
            'main': main['id'] if main else None,
            'flows': [{k: v for k, v in f.items() if k != 'exp_q'} for f in flows],
            'q': [{'q': q, 'rev': round(rev_q[q]) if q in rev_q else None,
                   'exp': round(main['exp_q'][q]) if main and q in main['exp_q'] else None} for q in qs],
            'preview': prev, 'next': nxt, 'past': past, 'fit': fit, 'nc': nc,
            'rq': {q: round(v, 1) for q, v in sorted(rev_q.items())[-28:]}, 'opm': round(opm, 4) if opm is not None else None,
            'cnsq': {q: v for q, v in cnsq.items() if v[0] is not None},
            **({'fin_note': note} if note else {}),
        })
    return out


def nowcast_row(t: Trade, fx: dict, flows: list, rev_q: dict, opm, mix: bool = False) -> dict | None:
    """수출로 본 분기 매출 추정판의 한 줄 (nowcast.py). 회사 지역 흐름 중 수출 가중치가 가장 큰 것(같으면 상관 높은 것)을 쓴다.
    mix = 직전 분기 전년비와 섞는 업종(화장품)"""
    cands = [(NC.weight(f['r'], f['nq'], f['cover']), f) for f in flows if f['kind'] == 'sigungu' and f['basis'] != 'scan']
    cands = [(w, f) for w, f in cands if w is not None]
    if not cands:
        return None
    w, f = max(cands, key=lambda x: (x[0], x[1]['r']))
    krw = [None if u is None else u * fx[m] / 1e8 for u, m in zip(f['usd'], t.months)]
    tg = NC.target(t.months, krw, f['exp_q'], rev_q)
    if not tg:
        return None
    q, eq, months = tg
    b = NC.blend(eq, rev_q, q, w)
    if not b:
        return None
    if mix:
        b = NC.with_prev(b, f['exp_q'], rev_q)
    r1 = lambda v: None if v is None else round(v, 1)
    r4 = lambda v: None if v is None else round(v, 4)
    op = b['est'] * opm if b['est'] is not None and opm is not None else None
    # 전분기 대비: 추정 ÷ 바로 앞 분기 실적 − 1. qoq_ly = 작년 같은 분기의 전분기 대비(계절을 견줄 값)
    before, ago = rev_q.get(NC.prev_q(q)), rev_q.get(NC.prev_q(K.prev_year(q)))
    qoq = b['est'] / before - 1 if b['est'] is not None and before and before > 0 else None
    qoq_ly = b['base'] / ago - 1 if b['base'] is not None and ago and ago > 0 else None
    return {'prev': r1(before), 'qoq': r4(qoq), 'qoq_ly': r4(qoq_ly), 'q': q, 'months': months, 'flow': f['id'], 'label': f['label'], 'r': r4(f['r']), 'cover': r4(f['cover']),
            'w': b['w'], 'base': r1(b['base']), 'est': r1(b['est']), 'yoy': r4(b['yoy']), 'range': b['range'],
            'x': r4(b['x']), 'g_exp': r4(b['g_exp']), 'est_exp': r1(b['est_exp']), 'g_season': r4(b['g_season']),
            'est_season': r1(b['est_season']), 'a': r4(b['a']), 'b': r4(b['b']), 'r2': r4(b['r2']), 'n': b['n'],
            'op': r1(op), 'exp_q': r1(eq[q]),
            # 외삽: 이번 분기 수출 전년비가 직선을 맞춘 분기들의 범위 밖. pts4 = 최근 네 분기의 [수출 전년비, 매출 전년비]
            'x_lo': r4(b.get('x_lo')), 'x_hi': r4(b.get('x_hi')), 'pts4': b.get('pts4'),
            'out': bool(b.get('x') is not None and b.get('x_lo') is not None and not b['x_lo'] <= b['x'] <= b['x_hi']),
            'past': [{k: (r1(v) if k in ('est', 'act') else r4(v) if k != 'q' else v) for k, v in h.items()}
                     for h in (b.get('past') or NC.backcast(f['exp_q'], rev_q, b['w']))],
            **({'est_flow': r1(b['est_flow']), 'yoy_flow': r4(b['yoy_flow']), 'g_prev': r4(b['g_prev']), 'mix_w': b['mix_w'],
                'mix': {k: r4(v) for k, v in b['mix'].items()}} if b.get('mix') else {})}


def nowcast_board(stocks: list, last_ym: str, nc_conn=None) -> dict | None:
    """추정판 머리: 분기·진행률·늘고 주는 곳 수, 기록(상향·하향·적중). nc_conn 이 있으면 이번 추정을 db/nowcast.db 에 남긴다"""
    rows = [s for s in stocks if s.get('nc')]
    if not rows:
        return None
    qs = [s['nc']['q'] for s in rows]
    q = max(set(qs), key=qs.count)
    shown = [s for s in rows if s['nc']['q'] == q and s['nc']['est'] is not None]
    acc, back = [], None
    if nc_conn is not None:
        NC.save(nc_conn, last_ym, [{'c': s['c'], 'q': s['nc']['q'], 'est': s['nc']['est'], 'yoy': s['nc']['yoy'],
                                    'w': s['nc']['w'], 'months': s['nc']['months']} for s in rows])
        rev = NC.revisions(nc_conn, last_ym)
        for s in rows:
            if s['c'] in rev:
                r = rev[s['c']]
                s['nc']['rev'] = {'asof': r['prev_asof'], 'prev': round(r['prev'], 1), 'chg': round(r['chg'], 4)}
        actual = {s['c']: s['rq'] for s in stocks if s.get('rq')}
        acc = list(NC.accuracy(nc_conn, actual).values())
    past = {}
    for s in rows:                                    # 되맞춤 — 저장 기록이 쌓이기 전 참고
        for h in s['nc']['past']:
            past.setdefault(h['q'], []).append(h)
    if past:
        lq = max(past)
        back = {**NC.summarize(lq, past[lq]), 'q': lq}
    mx = [s['nc']['mix'] for s in rows if s['nc'].get('mix') and s['nc']['mix']['n']]      # 화장품 섞기의 과거 오차 (분기 수로 가중)
    nm = sum(m['n'] for m in mx)
    mix = {'cos': len(mx), 'n': nm, **{k: round(sum(m[k] * m['n'] for m in mx) / nm, 4) for k in ('mae', 'mae_flow', 'mae_prev')}} if nm else None
    up = sum(1 for s in shown if s['nc']['yoy'] >= 0)
    return {'q': q, 'last_ym': last_ym, 'progress': NC.progress(q, last_ym), 'n': len(shown), 'up': up, 'down': len(shown) - up,
            'out': sum(1 for s in rows if s['nc']['q'] == q and s['nc']['range']), 'acc': acc, 'back': back, 'mix': mix,
            'lo': NC.LO, 'hi': NC.HI, 'r_low': NC.R_LOW, 'rev_min': NC.REV_MIN}


def exporters(path: Path | None = None) -> dict:
    """consumer_unmapped.json → {(시군구 이름, 품목 묶음 id): {'cand': [{n, kind, what, url}], 'note'}}.
    종목을 잇지 못한 지역 흐름마다 공개 자료로 확인한 수출자 후보. 관세청 통계는 수출자를 밝히지 않으므로 후보일 뿐이다."""
    path = path or ROOT / 'consumer_unmapped.json'
    if not path.exists():
        return {}
    out = {}
    for row in json.loads(path.read_text(encoding='utf-8')).get('flows', []):
        for g in row.get('groups') or []:
            out[(row['sgg'], g)] = {'cand': row.get('cand') or [], 'note': row.get('note') or ''}
    return out


def surges(t: Trade, assets: dict) -> list:
    out = []
    known = exporters()
    fac = json.loads(FACTORIES.read_text(encoding='utf-8')) if FACTORIES.exists() else {}
    for g in t.hs['groups']:
        if g.get('mixed') or g.get('sgg_mixed') or g.get('hidden'):
            continue
        for hs6 in g['hs6']:
            for (sido, name), v in t.sgg_rows(hs6).items():
                if len(v) < 15 or any(x is None for x in v[-3:]):
                    continue
                cur = sum(v[-3:])
                y = K.yoy([x or 0 for x in v], span=3)
                if cur < SURGE_MIN_USD or y is None or y < SURGE_MIN_YOY:
                    continue
                stocks = [s['name'] for s in assets['stocks'] for f in with_factories(s, fac)
                          if f['kind'] == 'sigungu' and f['group'] == g['id'] and K.region_match(sido, name, f['regions'])]
                out.append({'g': g['id'], 'label': g['label'], 'hs6': hs6, 'sgg': name, 'usd3': round(cur), 'yoy3': y,
                            'inc': round(cur - cur / (1 + y)), 'stocks': sorted(set(stocks)), 'spark': tail(v, 24), 'pace': K.pace([x or 0 for x in v], t.months),
                            **({} if stocks else known.get((name, g['id'])) or {})})
    return sorted(out, key=lambda x: -x['inc'])[:40]


# ------------------------------------------------------------
# 컨콜 · 탐방
# ------------------------------------------------------------

def ir_filings(conn, codes: dict, d: str, days: int = 60) -> list:
    since = (date.fromisoformat(d) - timedelta(days=days)).isoformat()
    return [{'c': c, 'n': codes[c], 'd': dt, 't': title, 'no': no} for no, dt, c, title in conn.execute(
        "SELECT rcept_no, date, code, title FROM dart_filing WHERE kind = 'ir' AND date >= ? ORDER BY date DESC, rcept_no DESC", (since,))
            if c in codes]


def call_notes(codes: dict, names: dict, path: Path = CONCALL_DB) -> dict:
    """{종목코드: [컨콜 노트…]} — 텔레그램에서 받은 글 가운데 제목 구역에 컨콜 낱말이 있고 그 종목의 글인 것"""
    if not path.exists():
        return {}
    conn = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    raw = [dict(r) for r in conn.execute('SELECT * FROM msg ORDER BY date')]
    dm_rooms = {m['chat'] for m in raw if m['chat_id'] > 0}
    notes = V.group_dupes([m for m in raw if V.is_note(m['text'], CALL_WORDS) and V.kind(m['text'], CALL_WORDS) == 'note'])
    matcher = V.Matcher(names)
    out = defaultdict(list)
    for m in notes:
        p = V.primary(matcher.find(m['text']))
        if not p or p['c'] not in codes or len(out[p['c']]) >= MAX_CALLS:
            continue
        out[p['c']].append({'id': f"{m['chat_id']}:{m['id']}", 'd': m['date'][:10], 'tm': m['date'][11:16], 't': V.title(m['text']),
                            'rooms': m['rooms'], 'link': m['link'] or None, 'lines': V.key_lines(m['text'], 6), 'x': m['text'][:5000],
                            'dm': m['chat_id'] > 0, 'pub': bool(m.get('chat_user')), 'rp': [r for r in m['rooms'] if r not in dm_rooms]})
    return dict(out)


def calls_public(calls: dict) -> dict:
    """공개 배포용 컨콜 노트 (탐방 탭 build_visits.public_view 와 같은 기준):
    1:1 대화 글은 빼고, 공개 채널 글은 제목·날짜·방·링크만, 비공개 방 글은 원문까지. 방 목록에서 1:1 상대 이름은 지운다."""
    out = {}
    for code, ns in calls.items():
        keep = []
        for n in ns:
            if n.get('dm'):
                continue
            n = {**{k: v for k, v in n.items() if k != 'rp'}, 'rooms': n.get('rp', n['rooms'])}
            keep.append({**n, 'x': '', 'lines': [], 'lim': True} if n.get('pub') else n)
        if keep:
            out[code] = keep
    return out


def visit_counts(path: Path = dash.DASH_DATA / 'visits.json') -> dict:
    if not path.exists():
        return {}
    return {c['c']: {'n': sum(1 for n in c['notes'] if n.get('k') == 'note'), 'last': c['last']}
            for c in json.loads(path.read_text(encoding='utf-8'))['cos']}


def prelim_part(tconn):
    """산업부 월 수출입 동향 잠정치(collect_motie.py) — 확정치보다 새 달일 때만, 아니면 None(칸 숨김)"""
    tconn.executescript(MO.SCHEMA)
    return MO.build(tconn)


def decomp_part(tconn):
    """최근 24개월 월별 분해(export_decomp.py) — 수출 업황 탭이 직접 그린다. 텔레그램 잠정치 알림 사진과 같은 숫자"""
    try:
        out = ED.site(ED.data(tconn))
        got = tconn.execute("SELECT v FROM meta WHERE k = 'refreshed_at'").fetchone()     # 확정치를 받은 때 (발표일은 통계에 없다)
        out['collected'] = got[0] if got else None
        return out
    except (sqlite3.Error, KeyError, TypeError, ZeroDivisionError) as e:
        print(f'월별 분해 건너뜀: {e}')
        return None


def amazon_part(stocks) -> dict:
    """아마존 Top 100(amazon_top100.py 가 쌓은 db/amazon.db) → 화면용. 상장사 코드는 이번 빌드의 종목 이름으로"""
    if not AMZ.DB_PATH.exists():
        return {}
    aconn = AMZ.connect()
    try:
        return AMZ.build(aconn, {s['n']: s['c'] for s in stocks})
    finally:
        aconn.close()


def build(conn, tconn, hconn=None, nc_conn=None, fsconn=None) -> tuple:
    hs = json.loads(HS_FILE.read_text(encoding='utf-8'))
    assets = json.loads(ASSETS.read_text(encoding='utf-8'))
    t = Trade(tconn, hs)
    if not t.months:
        return None, None
    d = conn.execute('SELECT MAX(date) FROM price_daily').fetchone()[0]
    fx = fx_rates(tconn, t.months)
    stocks = build_stocks(conn, hconn, t, assets, fx, d, fsconn)
    codes = {s['c']: s['n'] for s in stocks}
    from build_visits import load_names
    calls = call_notes(codes, load_names(conn))
    vis = visit_counts()
    for s in stocks:
        s['calls'] = {'n': len(calls.get(s['c'], [])), 'last': calls[s['c']][0]['d'] if calls.get(s['c']) else None}
        s['visits'] = vis.get(s['c'])
    sm = sorted(t.sgg_months())
    watch = SCOPE.watch(W.build(tconn))
    info, _ = market_info(conn, d)
    for c in watch['cats']:
        for it in c['items']:
            it['mc'] = info.get(it['c'], {}).get('mc') if it['c'] else None
    data = {
        'date': d, 'built_at': datetime.now().isoformat(timespec='seconds'), 'last_ym': t.months[-1], 'months': t.months,
        'sgg_from': sm[0] if sm else None, 'sgg_to': sm[-1] if sm else None,
        'fx_last': round(fx[t.months[-1]], 1), 'fx': [round(fx[m], 1) for m in t.months], 'chains': assets['chains'], 'groups': group_cards(t), 'stocks': stocks,
        'surge': surges(t, assets), 'ir': ir_filings(conn, codes, d), 'watch': watch, 'prelim': prelim_part(tconn), 'decomp': decomp_part(tconn), 'eu': EUT.build(tconn), 'tour': TOUR.build(tconn), 'med': SCOPE.med(MED.build(tconn)), 'us': UST.build(tconn),
        'mom': MOM.build(conn, {**{s['c']: s['n'] for s in stocks}, **{it['c']: it['n'] for c in watch['cats'] for it in c['items'] if it['c']}},
                         {s['c']: s['sector'] for s in stocks}),
        'r_ok': K.R_OK, 'band': K.BAND, 'cover_min': K.COVER_MIN, 'cover_max': K.COVER_MAX, 'mae_ok': K.MAE_OK,
        'min_q': K.MIN_Q, 'min_nq': K.MIN_NQ,
        'nowcast': nowcast_board(stocks, t.months[-1], nc_conn),
    }
    return data, {'built_at': data['built_at'], 'calls': calls}


def main() -> int:
    if not TRADE_DB.exists():
        print('수출 통계 DB 가 아직 없습니다 (collect_trade.py 먼저). 건너뜁니다.')
        return 0
    conn, tconn = db.connect(), trade_connect()
    hconn = sqlite3.connect(f'file:{HISTORY_DB}?mode=ro', uri=True) if HISTORY_DB.exists() else None
    fsconn = sqlite3.connect(f'file:{FS_DB}?mode=ro', uri=True) if FS_DB.exists() else None
    data, calls = build(conn, tconn, hconn, NC.connect(), fsconn)
    if data is None:
        print('수출 통계가 비어 있습니다. 건너뜁니다.')
        return 0
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    amz = amazon_part(data['stocks'])
    if amz:
        OUT_AMZ.write_text(json.dumps(amz, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    OUT_CALLS.write_text(json.dumps(calls, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    OUT_CALLS.with_name('consumer_calls_pub.json').write_text(
        json.dumps({**calls, 'calls': calls_public(calls['calls']), 'public': True}, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    pv = [s for s in data['stocks'] if s['preview']]
    nb = data['nowcast']
    if nb:
        print(f"분기 매출 추정판: {nb['q']} ({sum(p['done'] for p in nb['progress'])}/3개월) · {nb['n']}곳 중 늘어남 {nb['up']} · 범위 밖 {nb['out']}")
    print(f"consumer.json: {data['last_ym']}까지 · 묶음 {len(data['groups'])} · 종목 {len(data['stocks'])} · 프리뷰 {len(pv)} · "
          f"급등 {len(data['surge'])} · IR {len(data['ir'])} · 컨콜 노트 {sum(len(v) for v in calls['calls'].values())}건 "
          f"(시군구 {data['sgg_from']}~{data['sgg_to']})")
    return 0


if __name__ == '__main__':
    sys.exit(main())
