"""
틱톡샵 주간 판매액(달러): 다올 박종현 공개 채널(@alexppark)의 'K-뷰티 Sell-Through weekly' 글에서 숫자만 읽어 db/altdata.db 에 쌓는다

틱톡샵 판매액 원자료(FastMoss, Kalodata 등)는 유료라 직접 받지 않고, 채널이 매주 화요일 아침 공개로 올리는 추정치를 쓴다
(2026-12-14 사용자 '데이터 원천이 유료면 텔레그램에서 긁어와'). 공개 웹 미리보기(t.me/s)만 읽는다. 로그인이나 텔레그램 세션은 쓰지 않는다.
- sell(code, end, usd, post, at): end = 글 제목의 '~12/7' (그날까지 7일), usd = 그 회사 브랜드의 미국 틱톡샵 추정 판매액, post = 글 번호.
- 글에 그 회사 숫자가 없는 주는 비워 둔다(지어내지 않는다). 같은 주는 나중 글로 덮는다.
- 증권사 추정치라 이 컴퓨터와 봇 개인 대화에만 쓴다. 공개 배포에는 올리지 않는다. 쓰는 곳은 export_watch.py(에이피알, 달바글로벌).

  python3 collect_sellthrough.py           # 최근 글
  python3 collect_sellthrough.py --all     # 지난 글까지 거슬러 (처음 한 번)
"""

import re
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path
from statistics import median

import requests

from channel_forward import fetch

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'db' / 'altdata.db'
CHANNEL, QUERY = 'alexppark', 'Sell-Through weekly'
BRANDS = {'278470': ('에이피알', '메디큐브'), '483650': ('달바글로벌', '달바')}
USD = r'(?:\$[\d.,]+[MK]→)?\$(\d[\d.,]*)([MK])'                 # '$45K→$119K' 는 뒤의 값
TITLE = re.compile(r'Sell-Through weekly\s*\(~(\d{1,2})/(\d{1,2})\)')
FAR = 10                                                        # 지난 값들 중앙값의 10배를 넘거나 1/10 아래면 잘못 읽은 것으로 본다


def parse(text: str, posted: str) -> tuple | None:
    """(주 끝 날짜, {종목코드: 달러}). 주간 글이 아니면 None"""
    m = TITLE.search(text)
    if not m:
        return None
    at = date.fromisoformat(posted[:10])
    end = date(at.year, int(m[1]), int(m[2]))
    if (end - at).days > 31:                                    # 1월 초에 올린 '~12/28'
        end = end.replace(year=at.year - 1)
    out = {}
    for code, (name, brand) in BRANDS.items():
        own = next((p for p in text.split('\n') if re.match(rf'{name}(\(|은|는)', p)), '')
        hit = (re.search(rf'TikTok[^$\n]{{0,25}}{USD}', own) or re.search(rf'{brand} ?\(?{USD}', own)
               or re.search(rf'(?<![가-힣]){brand} ?\(?{USD}', text))
        if hit:
            out[code] = float(hit[1].replace(',', '')) * (1e6 if hit[2] == 'M' else 1e3)
    return end.isoformat(), out


def connect(path: Path = DB):
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE IF NOT EXISTS sell (code TEXT, end TEXT, usd REAL, post INTEGER, at TEXT, PRIMARY KEY (code, end))')
    return conn


def save(conn, posts: list, log=print) -> int:
    """글 목록 → sell 표. 넣은 줄 수"""
    n = 0
    for p in sorted(posts, key=lambda p: p['id']):
        got = parse(p['text'], p['dt']) if p['dt'] else None
        if not got:
            continue
        end, vals = got
        for code, usd in vals.items():
            old = [r[0] for r in conn.execute('SELECT usd FROM sell WHERE code = ? AND end != ?', (code, end))]
            if len(old) >= 3 and not median(old) / FAR <= usd <= median(old) * FAR:
                log(f'틱톡샵 판매액: {BRANDS[code][0]} {end} {usd:,.0f}달러는 지난 값과 너무 달라 넣지 않음 (t.me/{CHANNEL}/{p["id"]})')
                continue
            conn.execute('INSERT OR REPLACE INTO sell VALUES (?,?,?,?,?)', (code, end, usd, p['id'], datetime.now().isoformat(timespec='seconds')))
            n += 1
    conn.commit()
    return n


def collect(pages: int = 1, log=print) -> int:
    posts, before = {}, None
    try:
        for _ in range(pages):
            got = fetch(CHANNEL, before, QUERY)
            new = [p for p in got if p['id'] not in posts]
            if not new:
                break
            posts.update({p['id']: p for p in new})
            before = got[0]['id']
    except requests.RequestException as e:
        log(f'틱톡샵 판매액: 채널을 못 읽음 ({str(e)[:120]})')
        return 1
    conn = connect()
    try:
        n = save(conn, list(posts.values()), log)
        last = conn.execute('SELECT MAX(end) FROM sell').fetchone()[0]
    finally:
        conn.close()
    log(f'틱톡샵 판매액: 글 {len(posts)}개에서 {n}줄, 마지막 주 {last}')
    if not n:
        log('틱톡샵 판매액: 읽은 숫자가 없다. 글 모양이 바뀌었는지 확인 (collect_sellthrough.py)')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(collect(10 if '--all' in sys.argv else 1))
