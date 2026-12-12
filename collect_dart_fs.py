"""
DART 전체 재무제표(fnlttSinglAcntAll) → db/dart_fs.db (재무상태표·손익계산서 원본 줄). 계산은 ratios.py, 화면용 JSON 은 build_ratios.py

  python3 collect_dart_fs.py            # 새로 받을 것만 (받은 것은 건너뜀)
  python3 collect_dart_fs.py --code 237880

- 대상: consumer_assets.json 종목. 기간: 2024년 1분기부터 (TTM·1년 전 비교·평균잔액에 필요한 만큼)
- 연결(CFS)을 먼저 받고 없으면 별도(OFS). 연결이 빠진 칸이 하나라도 있는 회사는 별도를 전 기간 받는다(대체할 때 기간이 섞이지 않게).
- 다시 받기: 아직 안 나온 최근 보고서는 하루 한 번, 최근 두 보고서는 7일에 한 번(정정 반영), 오래 비어 있는 칸은 30일에 한 번.
  접수번호가 바뀌면 옛 줄은 fs_hist 에 남긴다.
- 키: DART_API_KEY(범스보드 설정이 읽는 .env). 종료 코드 0 정상, 1 일부 실패, 4 키 없음·호출 한도
"""
import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

import dash  # noqa: F401  (범스보드 모듈 경로)
import config  # noqa: F401  (.env → 환경변수)
import collect_history as H

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'db' / 'dart_fs.db'
FIRST_YEAR = 2024
ENDS = {'11013': (3, 31), '11012': (6, 30), '11014': (9, 30), '11011': (12, 31)}
SJ = ('BS', 'IS', 'CIS')

SCHEMA = """
CREATE TABLE IF NOT EXISTS fs_line (code TEXT, year INTEGER, reprt TEXT, fs TEXT, sj TEXT, ord INTEGER, account_id TEXT, account_nm TEXT,
    cur REAL, cur_add REAL, currency TEXT, rcept TEXT);
CREATE INDEX IF NOT EXISTS fs_line_i ON fs_line (code, year, reprt, fs);
CREATE TABLE IF NOT EXISTS fs_hist (code TEXT, year INTEGER, reprt TEXT, fs TEXT, sj TEXT, ord INTEGER, account_id TEXT, account_nm TEXT,
    cur REAL, cur_add REAL, currency TEXT, rcept TEXT, replaced_at TEXT);
CREATE TABLE IF NOT EXISTS fs_meta (code TEXT, year INTEGER, reprt TEXT, fs TEXT, status TEXT, rcept TEXT, fetched TEXT,
    PRIMARY KEY (code, year, reprt, fs));
"""


def connect(path: Path = DB) -> sqlite3.Connection:
    path.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(path)
    c.executescript(SCHEMA)
    return c


def periods(today: date) -> list:
    return [(y, r) for y in range(FIRST_YEAR, today.year + 1) for r, (m, d) in ENDS.items() if date(y, m, d) < today]


def due(meta, year: int, reprt: str, today: date, recent: set) -> bool:
    """이 칸을 지금 (다시) 받아야 하나. meta = (status, fetched 'YYYY-MM-DD') 또는 None"""
    if meta is None:
        return True
    status, fetched = meta
    age = (today - date.fromisoformat(fetched[:10])).days
    if status == 'ok':
        return (year, reprt) in recent and age >= 7
    end = date(year, *ENDS[reprt])
    return age >= (1 if (today - end).days <= 200 else 30)


def num(v):
    s = str(v or '').replace(',', '').strip()
    try:
        return float(s) if s not in ('', '-') else None
    except ValueError:
        return None


class Limit(Exception):
    pass


def fetch(s, key, corp, year, reprt, fs):
    """→ ('ok', 줄 목록, 접수번호) | ('none', [], None). 호출 한도면 Limit, 그 밖의 실패는 RuntimeError"""
    for attempt in range(3):
        try:
            r = s.get(f'{H.DART}/fnlttSinglAcntAll.json', params={'crtfc_key': key, 'corp_code': corp, 'bsns_year': str(year),
                      'reprt_code': reprt, 'fs_div': fs}, timeout=60)
            r.raise_for_status()
            j = r.json()
            break
        except (requests.RequestException, ValueError) as e:
            if attempt == 2:
                raise RuntimeError(type(e).__name__)          # 예외 글에는 열쇠가 든 주소가 있어 종류만 남긴다
            time.sleep(2)
    st = j.get('status')
    if st == '013':
        return 'none', [], None
    if st == '020':
        raise Limit
    if st != '000':
        raise RuntimeError(f'DART {st}')
    rows = [(x.get('sj_div'), int(x.get('ord') or 0), x.get('account_id') or '', x.get('account_nm') or '', num(x.get('thstrm_amount')),
             num(x.get('thstrm_add_amount')), x.get('currency') or 'KRW', x.get('rcept_no')) for x in j.get('list') or [] if x.get('sj_div') in SJ]
    return 'ok', rows, rows[0][-1] if rows else None


def save(c, code, year, reprt, fs, status, rows, rcept, now: str):
    old = c.execute('SELECT status, rcept FROM fs_meta WHERE code=? AND year=? AND reprt=? AND fs=?', (code, year, reprt, fs)).fetchone()
    with c:
        if status == 'ok':
            if old and old[0] == 'ok' and old[1] != rcept:       # 정정 → 옛 줄 보관
                c.execute('INSERT INTO fs_hist SELECT *, ? FROM fs_line WHERE code=? AND year=? AND reprt=? AND fs=?', (now, code, year, reprt, fs))
            c.execute('DELETE FROM fs_line WHERE code=? AND year=? AND reprt=? AND fs=?', (code, year, reprt, fs))   # 같은 칸을 새 값으로 바꿈
            c.executemany('INSERT INTO fs_line VALUES (?,?,?,?,?,?,?,?,?,?,?,?)', [(code, year, reprt, fs, *r) for r in rows])
        elif old and old[0] == 'ok':
            return                                              # 받아 둔 것이 있으면 '없음' 응답으로 덮지 않는다
        c.execute('INSERT OR REPLACE INTO fs_meta VALUES (?,?,?,?,?,?,?)', (code, year, reprt, fs, status, rcept, now))


def collect_code(c, s, key, code, corp, today, delay=0.08) -> int:
    """한 종목. 반환: 호출 수"""
    now = datetime.now().isoformat(timespec='seconds')
    ps = periods(today)
    recent = set(sorted(ps, key=lambda p: (p[0], ENDS[p[1]]))[-3:])       # 마지막 분기 말 직후 칸은 아직 안 나왔을 수 있어 셋
    calls = 0

    def one(year, reprt, fs):
        nonlocal calls
        meta = c.execute('SELECT status, fetched FROM fs_meta WHERE code=? AND year=? AND reprt=? AND fs=?', (code, year, reprt, fs)).fetchone()
        if due(meta, year, reprt, today, recent):
            status, rows, rcept = fetch(s, key, corp, year, reprt, fs)
            calls += 1
            save(c, code, year, reprt, fs, status, rows, rcept, now)
            time.sleep(delay)
        return c.execute('SELECT status FROM fs_meta WHERE code=? AND year=? AND reprt=? AND fs=?', (code, year, reprt, fs)).fetchone()[0]

    for year, reprt in ps:
        if one(year, reprt, 'CFS') != 'ok':
            one(year, reprt, 'OFS')
    if c.execute("SELECT 1 FROM fs_meta WHERE code=? AND fs='OFS' AND status='ok'", (code,)).fetchone():
        for year, reprt in ps:                                   # 연결이 빠진 칸이 있는 회사 → 별도를 전 기간(대체 때 섞이지 않게)
            one(year, reprt, 'OFS')
    return calls


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--code', help='한 종목만')
    a = ap.parse_args()
    key = os.environ.get('DART_API_KEY')
    if not key:
        print('DART_API_KEY 없음 — 건너뜀')
        return 4
    stocks = json.loads((ROOT / 'consumer_assets.json').read_text(encoding='utf-8'))['stocks']
    if a.code:
        stocks = [x for x in stocks if x['code'] == a.code]
    c, s, today = connect(), requests.Session(), date.today()
    corp = H.corp_codes(s, key)
    calls, failed = 0, []
    for x in stocks:
        if x['code'] not in corp:
            failed.append(f"{x['name']}(고유번호 없음)")
            continue
        try:
            calls += collect_code(c, s, key, x['code'], corp[x['code']], today)
        except Limit:
            print(f'DART 호출 한도 — {calls}번 부르고 멈춤, 내일 이어 받음')
            return 4
        except RuntimeError as e:
            failed.append(f"{x['name']}({e})")
    print(f"재무제표: {len(stocks)}종목 · DART {calls}번" + (f" · 실패 {', '.join(failed[:5])}" if failed else ''))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
