"""
화장품 국내 소비·면세·역직구·생산 (KOSIS 공식 통계) → db/trade.db 의 kosis_beauty 표
docs/cosmetics-plan.md 2.2 — 화장품 구조 탭의 '국내 소비·면세·역직구' 칸 원천 (2026-12-11 0.5단계)

| 계열(series) 머리 | 표 | 주기 | 값 |
| online:<계·모바일쇼핑·인터넷쇼핑> / online_all:… | 101 DT_1KE10071 온라인쇼핑 상품군별 거래액 | 월 | 백만원 (화장품 / 전체 합계) |
| xborder:<지역>:<계·면세점·면세점 이외> / xborder_all:… | 101 DT_1KE10081 온라인 해외직접판매액(역직구) | 분기 | 백만원 (화장품 / 전 상품) |
|   — 중국 면세점 = 따이공(대리 구매) 대리 지표 |
| retail:<백화점·대형마트·면세점·전문소매점·무점포 소매>:<경상·불변> | 101 DT_1K41014 업태별 상품군 판매액지수 | 월 | 2020=100 (화장품만) |
| prod:<유형> | 145 DT_145011_A013 식약처 유형별 생산실적 | 연 | 억원 |
| firms:<업체수·품목수·생산금액> | 145 DT_145011_A004 | 연 | 개·건·백만원 |
| top:<1위…10위·소계> | 145 DT_145011_A005 상위 10개사 생산액 | 연 | 백만원 |

기간(prd): 월 'YYYY-MM', 분기 'YYYY-Qn', 연 'YYYY'.
처음엔 표의 첫 기간부터, 그 뒤로는 하루 한 번 최근 2년(연간 표는 3년)만 다시 받아 소급 정정을 반영한다.
키가 없으면 4. 한 표가 실패해도 나머지 표는 받고 1 을 돌려준다(직전 값 유지).
  python3 collect_kosis_beauty.py [--force] [--status]
"""
import argparse
import sys
import time
from datetime import date, datetime

import requests

import kosis
from collect_trade import connect

SCHEMA = """
CREATE TABLE IF NOT EXISTS kosis_beauty (tbl TEXT, prd TEXT, series TEXT, v REAL, unit TEXT, PRIMARY KEY (tbl, prd, series));
"""

RETAIL = {'A1': '백화점', 'A2': '대형마트', 'A3': '면세점', 'A7': '전문소매점', 'A8': '무점포 소매'}
INDEX_KIND = {'T1': '경상', 'T2': '불변'}


def s_online(x):
    head = {'010': 'online', '000': 'online_all'}.get(x.get('C1'))
    return f"{head}:{x['C2_NM']}" if head else None


def s_xborder(x):
    head = {'B09': 'xborder', 'B00': 'xborder_all'}.get(x.get('C2'))
    return f"{head}:{x['C1_NM'].strip()}:{x['C3_NM'].strip()}" if head else None


def s_retail(x):
    c = x.get('C1', '')
    if not c.endswith('G33') or c[:2] not in RETAIL:
        return None
    return f"retail:{RETAIL[c[:2]]}:{INDEX_KIND.get(x.get('ITM_ID'), x.get('ITM_NM'))}"


def s_prod(x):
    return f"prod:{x['C1_NM'].strip()}"


def s_firms(x):
    return f"firms:{x['ITM_NM'].strip()}"


def s_top(x):
    return f"top:{x['C1_NM'].strip()}"


# (org, tbl, 주기, 첫 기간(KOSIS 형식), 분류 objL, 계열 이름 함수, 한 번에 받을 기간 수)
TABLES = [
    ('101', 'DT_1KE10071', 'M', '201701', {1: 'ALL', 2: 'ALL'}, s_online, 60),
    ('101', 'DT_1KE10081', 'Q', '201401', {1: 'ALL', 2: 'ALL', 3: 'ALL'}, s_xborder, 8),
    ('101', 'DT_1K41014', 'M', '201001', {1: 'ALL'}, s_retail, 60),
    ('145', 'DT_145011_A013', 'Y', '2016', {1: 'ALL'}, s_prod, 20),
    ('145', 'DT_145011_A004', 'Y', '2012', {1: 'ALL'}, s_firms, 20),
    ('145', 'DT_145011_A005', 'Y', '2016', {1: 'ALL'}, s_top, 20),
]
RECENT = {'M': 24, 'Q': 8, 'Y': 3}


def prd_label(se: str, raw: str) -> str:
    raw = str(raw)
    if se == 'M':
        return f'{raw[:4]}-{raw[4:6]}'
    if se == 'Q':
        return f'{raw[:4]}-Q{int(raw[4:6])}'
    return raw[:4]


def periods(se: str, start: str, today: date) -> list:
    """start(KOSIS 형식) ~ 오늘까지의 KOSIS 기간 목록 (아직 안 나온 기간은 빈 응답으로 끝난다)"""
    out = []
    if se == 'Y':
        return [str(y) for y in range(int(start), today.year + 1)]
    y, k = int(start[:4]), int(start[4:6])
    last = (today.year, today.month if se == 'M' else (today.month - 1) // 3 + 1)
    step = 12 if se == 'M' else 4
    while (y, k) <= last:
        out.append(f'{y}{k:02d}')
        y, k = (y, k + 1) if k < step else (y + 1, 1)
    return out


def parse(rows: list, namer, se: str) -> list:
    out = []
    for x in rows:
        s = namer(x)
        v = kosis.num(x.get('DT'))
        if not s or v is None or not x.get('PRD_DE'):
            continue
        out.append((prd_label(se, x['PRD_DE']), s, v, x.get('UNIT_NM', '')))
    return out


def collect(conn, force: bool = False, today: date = None, log=print, session=None) -> int:
    today = today or date.today()
    conn.executescript(SCHEMA)
    row = conn.execute("SELECT v FROM meta WHERE k = 'kosis_beauty_at'").fetchone()
    if row and row[0][:10] == today.isoformat() and not force:
        log('KOSIS 화장품: 오늘 이미 받음')
        return 0
    k = kosis.key()
    if not k:
        log('KOSIS 키 없음 — 건너뜀')
        return 4
    s = session or requests.Session()
    fail = 0
    for org, tbl, se, first, objs, namer, chunk in TABLES:
        have = conn.execute('SELECT COUNT(*) FROM kosis_beauty WHERE tbl = ?', (tbl,)).fetchone()[0]
        ps = periods(se, first, today)
        if have:
            ps = ps[-RECENT[se]:]
        n = 0
        try:
            for i in range(0, len(ps), chunk):
                part = ps[i:i + chunk]
                rows = parse(kosis.fetch(s, k, org, tbl, se, part[0], part[-1], objs), namer, se)
                conn.executemany('INSERT OR REPLACE INTO kosis_beauty VALUES (?,?,?,?,?)', [(tbl,) + r for r in rows])
                n += len(rows)
                time.sleep(0.3)
        except (kosis.KosisError, requests.RequestException, ValueError) as e:
            fail += 1
            log(f'  실패 {tbl}: {str(e)[:120]}')
            continue
        last = conn.execute('SELECT MAX(prd) FROM kosis_beauty WHERE tbl = ?', (tbl,)).fetchone()[0]
        log(f'  {tbl}: {n:,}줄 · 마지막 {last}')
    if not fail:
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('kosis_beauty_at', ?)", (datetime.now().isoformat(timespec='seconds'),))
    conn.commit()
    return 1 if fail else 0


def status(conn):
    conn.executescript(SCHEMA)
    for tbl, n, a, b, m in conn.execute('SELECT tbl, COUNT(*), MIN(prd), MAX(prd), COUNT(DISTINCT series) FROM kosis_beauty GROUP BY tbl'):
        print(f'{tbl:16} {n:6,}줄  {a} ~ {b}  계열 {m}')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--status', action='store_true')
    a = ap.parse_args()
    conn = connect()
    if a.status:
        status(conn)
        return 0
    return collect(conn, a.force)


if __name__ == '__main__':
    sys.exit(main())
