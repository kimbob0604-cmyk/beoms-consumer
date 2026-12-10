"""
방한 외래관광객 (한국문화관광연구원 출입국관광통계서비스, 공공데이터포털) → db/trade.db 의 tour 표

getEdrcntTourismStatsList 에 YM(필수)·ED_CD=E(방한 외래)만 주면(NAT_CD 생략) 그 달 국적별 줄이 모두 온다.
키는 관세청과 같은 공공데이터포털 키(config.DATAGO_KEY). 2026-11-16 사용자가 이 서비스 활용 신청을 승인받았다
(승인 직후엔 'SERVICE KEY IS NOT REGISTERED' 가 한두 시간 나온다 — 그때는 4 로 조용히 건너뛴다).

처음엔 2015-01 부터, 그 뒤로는 하루 한 번 최근 13개월만 다시 받아 소급 정정을 반영한다.

  python3 collect_tourism.py            # 오늘 아직 안 받았으면
  python3 collect_tourism.py --force
  python3 collect_tourism.py --status

2026-12-11: 위 서비스가 11-16 승인 뒤에도 계속 'SERVICE KEY IS NOT REGISTERED' 라 표가 비어 있었다.
그래서 KOSIS(한국관광공사 '외래객 입국-목적별/국적별', 같은 출입국 통계)를 먼저 쓴다 — KOSIS 키가 있으면 KOSIS, 없으면 공공데이터포털.
- 표가 둘로 나뉜다: 314 DT_TGT_ENT_AGG_MONTH(2003-01~2021-12) · 314 DT_TRD_TGT_ENT_AGG_MONTH(2022-01~). 항목 '계'(목적 합)만.
- 국적 코드는 'A.' 뒤 숫자(중국 2002) — 두 표가 같다. 대륙 소계(A.2 아시아주 … A.8 교포 묶음)는 넣지 않고, 총계(A.1)는 '총계' 줄로 넣는다.
- 두 출처의 국적 코드가 달라 섞이면 국적 시리즈가 갈라진다 → meta tour_src 가 바뀌면 표를 비우고 처음부터 받는다.
- KOSIS 키: 이 프로젝트 .env 의 KOSIS_KEY, 없으면 KBJ 의 KBJ_KOSIS_KEY.
"""

import argparse
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path

import requests

import dash  # noqa: F401  (범스보드 모듈 경로 — dash.py)
import config
from collect_trade import connect

URL = 'http://openapi.tour.go.kr/openapi/service/EdrcntTourismStatsService/getEdrcntTourismStatsList'
START = '2015-01'
SCHEMA = """
CREATE TABLE IF NOT EXISTS tour (ym TEXT, nat_cd TEXT, nat TEXT, num REAL, PRIMARY KEY (ym, nat_cd));
"""


class TourError(RuntimeError):
    pass


class NotRegistered(TourError):
    pass


def parse(text: str) -> list:
    """XML → [{ym, nat_cd, nat, num}]. 결과 코드가 00 이 아니면 TourError"""
    root = ET.fromstring(text)
    code = (root.findtext('.//resultCode') or '').strip()
    msg = (root.findtext('.//resultMsg') or root.findtext('.//returnAuthMsg') or '').strip()
    if code == '30' or 'NOT REGISTERED' in msg or 'SERVICE_KEY_IS_NOT_REGISTERED' in text:
        raise NotRegistered(msg or 'SERVICE KEY IS NOT REGISTERED')
    if code not in ('00', '0000', ''):
        raise TourError(f'{code} {msg}')
    out = []
    for it in root.iter('item'):
        g = lambda k: (it.findtext(k) or '').strip()          # noqa: E731
        ym, num = re.sub(r'\D', '', g('ym')), g('num')
        if len(ym) != 6 or not num:
            continue
        out.append({'ym': f'{ym[:4]}-{ym[4:]}', 'nat_cd': g('natCd'), 'nat': g('natKorNm'), 'num': float(num.replace(',', ''))})
    return out


def fetch_month(session, key: str, ym: str) -> list:
    r = session.get(URL, params={'serviceKey': key, 'YM': ym.replace('-', ''), 'ED_CD': 'E', 'numOfRows': '999', 'pageNo': '1'},
                    timeout=30)
    if r.status_code != 200:
        raise TourError(f'HTTP {r.status_code}')
    return parse(r.text)


KOSIS_URL = 'https://kosis.kr/openapi/Param/statisticsParameterData.do'
# (표, 첫 달, 끝 달, '계' 항목 id)
KOSIS_TABLES = [('DT_TGT_ENT_AGG_MONTH', '2003-01', '2021-12', '13103314002T01'),
                ('DT_TRD_TGT_ENT_AGG_MONTH', '2022-01', '9999-12', '13103314422T01')]


def kosis_key() -> str:
    return os.environ.get('KOSIS_KEY') or config._other_key(Path.home() / 'kbj' / '.env', 'KBJ_KOSIS_KEY')


def parse_kosis(rows: list) -> list:
    """KOSIS 줄 → [{ym, nat_cd, nat, num}]. 국적(A.NNNN)과 총계(A.1)만, 대륙 소계는 뺀다"""
    out = []
    for x in rows:
        cd = str(x.get('C1', '')).rpartition('A.')[2]
        prd, dt = str(x.get('PRD_DE', '')), str(x.get('DT', '')).replace(',', '')
        if len(prd) != 6 or not dt or not cd.isdigit():
            continue
        if cd == '1':
            nat = '총계'
        elif len(cd) == 4:
            nat = x.get('C1_NM', '')
        else:
            continue                                            # 대륙·묶음 소계
        try:
            num = float(dt)
        except ValueError:
            continue
        out.append({'ym': f'{prd[:4]}-{prd[4:]}', 'nat_cd': cd, 'nat': nat, 'num': num})
    return out


def fetch_kosis(session, key: str, a: str, b: str) -> list:
    """a~b 달(YYYY-MM)을 표 경계에 맞춰 나눠 받는다. 데이터 없음(오류 30)은 빈 목록"""
    out = []
    for tbl, lo, hi, itm in KOSIS_TABLES:
        s, e = max(a, lo), min(b, hi)
        if s > e:
            continue
        r = session.get(KOSIS_URL, params={'method': 'getList', 'apiKey': key, 'orgId': '314', 'tblId': tbl, 'itmId': itm,
                                           'objL1': 'ALL', 'format': 'json', 'jsonVD': 'Y', 'prdSe': 'M',
                                           'startPrdDe': s.replace('-', ''), 'endPrdDe': e.replace('-', '')}, timeout=60)
        if r.status_code != 200:
            raise TourError(f'KOSIS HTTP {r.status_code}')
        d = r.json()
        if isinstance(d, dict):
            if str(d.get('err')) == '30':
                continue
            raise TourError(f"KOSIS {d.get('err')} {d.get('errMsg', '')}")
        out += parse_kosis(d)
    return out


def collect_kosis(conn, key: str, todo: list, log=print) -> int:
    """todo 달들을 해마다 한 번씩 받아 넣는다. 반환 = 넣은 줄 수"""
    s = requests.Session()
    n = 0
    for y in sorted({m[:4] for m in todo}, reverse=True):
        want = [m for m in todo if m[:4] == y]
        rows = fetch_kosis(s, key, min(want), max(want))
        got = sorted({r['ym'] for r in rows})
        for ym in got:
            conn.execute('DELETE FROM tour WHERE ym = ?', (ym,))
        conn.executemany('INSERT OR REPLACE INTO tour VALUES (:ym, :nat_cd, :nat, :num)', rows)
        n += len(rows)
        time.sleep(0.3)
    return n


def months(a: str, b: str) -> list:
    out, (y, m) = [], (int(a[:4]), int(a[5:]))
    while f'{y}-{m:02d}' <= b:
        out.append(f'{y}-{m:02d}')
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


def collect(conn, force: bool = False, today: date = None, log=print) -> int:
    today = today or date.today()
    conn.executescript(SCHEMA)
    row = conn.execute("SELECT v FROM meta WHERE k = 'tour_refreshed_at'").fetchone()
    if row and row[0][:10] == today.isoformat() and not force:
        log('방한 관광객: 오늘 이미 받음')
        return 0
    kkey = kosis_key()
    src = 'kosis' if kkey else 'datago'
    if src == 'datago' and not config.DATAGO_KEY:
        log('KOSIS·DATAGO 키 없음 — 건너뜀')
        return 4
    old = conn.execute("SELECT v FROM meta WHERE k = 'tour_src'").fetchone()
    if (old[0] if old else None) != src:                   # 출처가 바뀌면 국적 코드가 달라 처음부터
        conn.execute('DELETE FROM tour')
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('tour_src', ?)", (src,))
    y, m = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    end = f'{y}-{m:02d}'
    have = {r[0] for r in conn.execute('SELECT DISTINCT ym FROM tour')}
    recent = months(f'{y - 1}-{m:02d}', end)
    todo = [ym for ym in months(START, end) if ym not in have or ym in recent]
    if src == 'kosis':
        try:
            n = collect_kosis(conn, kkey, todo, log)
        except (TourError, requests.RequestException, ValueError) as e:
            conn.commit()
            log(f'방한 관광객(KOSIS): 실패 {str(e)[:120]}')
            return 1
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('tour_refreshed_at', ?)", (datetime.now().isoformat(timespec='seconds'),))
        conn.commit()
        log(f'방한 관광객(KOSIS): {len(todo)}개월 요청, {n:,}줄 · 마지막 달 {conn.execute("SELECT MAX(ym) FROM tour").fetchone()[0]}')
        return 0
    s = requests.Session()
    n = fail = 0
    for ym in sorted(todo, reverse=True):
        try:
            rows = fetch_month(s, config.DATAGO_KEY, ym)
        except NotRegistered as e:
            log(f'방한 관광객: 키가 이 서비스에 아직 등록되지 않음({e}) — 승인 뒤 한두 시간 걸린다. 건너뜀')
            return 4
        except (TourError, requests.RequestException, ET.ParseError) as e:
            fail += 1
            log(f'  실패 {ym}: {str(e)[:120]}')
            if fail >= 5:
                break
            continue
        if rows:
            conn.execute('DELETE FROM tour WHERE ym = ?', (ym,))
            conn.executemany('INSERT OR REPLACE INTO tour VALUES (:ym, :nat_cd, :nat, :num)', rows)
            n += len(rows)
        time.sleep(0.2)
    if not fail:
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('tour_refreshed_at', ?)", (datetime.now().isoformat(timespec='seconds'),))
    conn.commit()
    log(f'방한 관광객: {len(todo)}개월 요청, {n:,}줄, 실패 {fail} · 마지막 달 {conn.execute("SELECT MAX(ym) FROM tour").fetchone()[0]}')
    return 1 if fail else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--status', action='store_true')
    a = ap.parse_args()
    conn = connect()
    conn.executescript(SCHEMA)
    if a.status:
        r = conn.execute('SELECT COUNT(*), MIN(ym), MAX(ym), COUNT(DISTINCT nat_cd) FROM tour').fetchone()
        print(f'tour {r[0]:,}줄  {r[1]} ~ {r[2]}  국적 {r[3]}')
        return 0
    return collect(conn, a.force)


if __name__ == '__main__':
    sys.exit(main())
