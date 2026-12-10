"""
미국·EU 밖 나라의 화장품 수입(원산지 기준): UN Comtrade 공개 미리보기 → db/trade.db 의 imp 표
docs/cosmetics-plan.md 2.1 '해외 수입(한국산 점유)' — 화장품 구조 탭 0.5단계 (2026-12-11)

- 보고국: 일본(392)·영국(826)·캐나다(124)·호주(36)·중국(156). 미국은 collect_us.py(us 표), EU 는 collect_eu.py(Eurostat).
  UAE·러시아·베트남은 월간 보고가 없어 한국 수출(관세청)로 대신 본다.
- 상대국(원산지): 세계(0)·한국(410)·중국(156)·일본(392)·프랑스(251)·미국(842) — 보고국 자신은 뺀다.
- 품목: EU·미국과 같은 K뷰티 바스켓 9개 HS6 + 톡신(300249). 값은 달러(primaryValue)·순중량 kg.
- 보통 2~3개월 늦게 올라온다. 중국은 429(요청 많음)가 잦아 collect_us.fetch 의 쉬었다 다시 받기를 그대로 쓴다.

처음엔 2023-01 부터 빠진 달을 받고(연속 실패 5번이나 호출 한도 403 'Out of call volume quota'면 멈추고 다음 실행에서 이어 받음 —
2026-12-11 처음 채울 때 약 190번 부른 뒤 한도에 걸림),
그 뒤로는 빠진 달은 매일, 최근 4개월 정정 다시 받기는 7일에 한 번만. 3초씩 쉰다.
  python3 collect_imports.py [--force] [--status] [--only JP]
"""
import argparse
import sys
import time
from datetime import date, datetime

import requests

import collect_us as CU
from collect_trade import connect

REPORTERS = {'JP': '392', 'UK': '826', 'CA': '124', 'AU': '36', 'CN': '156'}
ALL_PARTNERS = {0: 'WLD', 410: 'KR', 156: 'CN', 392: 'JP', 251: 'FR', 842: 'US'}
START = '2023-01'
RECENT = 4
SCHEMA = """
CREATE TABLE IF NOT EXISTS imp (reporter TEXT, ym TEXT, partner TEXT, hs TEXT, usd REAL, kg REAL, PRIMARY KEY (reporter, ym, partner, hs));
"""


def partners_for(rep: str) -> dict:
    code = int(REPORTERS[rep])
    return {k: v for k, v in ALL_PARTNERS.items() if k != code}


def plan(conn, rep: str, end: str, refresh: bool) -> list:
    """받을 달: 빠진 달 전부 + (refresh 면) 최근 RECENT 개월"""
    have = {r[0] for r in conn.execute("SELECT DISTINCT ym FROM imp WHERE reporter = ? AND partner = 'WLD'", (rep,))}
    ms = CU.months(START, end)
    recent = set(ms[-RECENT:]) if refresh else set()
    return [m for m in ms if m not in have or m in recent]


def collect(conn, force: bool = False, today: date = None, log=print, only: list = None, session=None) -> int:
    today = today or date.today()
    conn.executescript(SCHEMA)
    row = conn.execute("SELECT v FROM meta WHERE k = 'imp_checked_at'").fetchone()
    if row and row[0][:10] == today.isoformat() and not force:
        log('해외 수입(Comtrade): 오늘 이미 받음')
        return 0
    last_full = conn.execute("SELECT v FROM meta WHERE k = 'imp_refreshed_at'").fetchone()
    refresh = force or not last_full or (today - date.fromisoformat(last_full[0][:10])).days >= 7
    y, m = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    end = f'{y}-{m:02d}'
    s = session or requests.Session()
    s.headers['User-Agent'] = 'Mozilla/5.0'
    fail = streak = 0
    quota = False
    for rep in only or list(REPORTERS):
        todo = plan(conn, rep, end, refresh)
        n = 0
        for ym in sorted(todo, reverse=True):
            try:
                rows = CU.fetch(s, ym, REPORTERS[rep], partners_for(rep))
                streak = 0
            except (CU.ComtradeError, requests.RequestException, ValueError) as e:
                fail += 1
                streak += 1
                log(f'  실패 {rep} {ym}: {str(e)[:100]}')
                if 'quota' in str(e).lower():          # 미리보기 호출 한도(403) — 오늘은 더 불러도 소용없다
                    quota = True
                    break
                if streak >= 5:
                    break
                continue
            finally:
                time.sleep(CU.PAUSE)
            if rows:
                conn.executemany('INSERT OR REPLACE INTO imp VALUES (?,?,?,?,?,?)', [(rep,) + r for r in rows])
                conn.commit()
                n += len(rows)
        last = conn.execute("SELECT MAX(ym) FROM imp WHERE reporter = ? AND partner = 'WLD'", (rep,)).fetchone()[0]
        log(f'  {rep}: {len(todo)}개월 요청, {n:,}줄 · 마지막 달 {last}')
        if quota:
            log('  Comtrade 호출 한도 — 멈춤, 다음 실행에서 빠진 달부터 이어 받음')
            break
        if streak >= 5:
            log('  연속 5번 실패 — 서버 문제로 보고 멈춤, 다음 실행에서 이어 받음')
            break
    now = datetime.now().isoformat(timespec='seconds')
    if not fail:
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('imp_checked_at', ?)", (now,))
        if refresh and not only:
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('imp_refreshed_at', ?)", (now,))
    conn.commit()
    return 1 if fail else 0


def status(conn):
    conn.executescript(SCHEMA)
    for rep, n, a, b in conn.execute("SELECT reporter, COUNT(*), MIN(ym), MAX(ym) FROM imp GROUP BY reporter"):
        print(f'{rep}  {n:6,}줄  {a} ~ {b}')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--status', action='store_true')
    ap.add_argument('--only', nargs='*', choices=list(REPORTERS))
    a = ap.parse_args()
    conn = connect()
    if a.status:
        status(conn)
        return 0
    return collect(conn, a.force, only=a.only)


if __name__ == '__main__':
    sys.exit(main())
