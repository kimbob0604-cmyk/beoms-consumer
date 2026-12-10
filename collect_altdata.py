"""
K뷰티 대체데이터 (Amazon 점유율·TikTok Shop GMV 지수·Reddit 언급) — newsbot 커버리지 대시보드의 공개 JSON 을 그대로 받아 둔다

원자료(Amazon 순위 가중 SKU 점유율, Kalodata TikTok Shop GMV, Reddit 글 분석)는 유료·자체 수집이라 직접 만들 수 없어서,
2026-11-16 사용자 요청으로 newsbot 이 공개한 kbeauty_altdata.json 을 하루 한 번 받아 public/data/altdata.json 으로 둔다.
남의 집계라 **공개 배포에는 올리지 않는다**(publish.py FILES 에 없고 publish_hold.txt 에도 적었다) — 이 컴퓨터 화면에서만 본다.
받기에 실패하면 직전 파일을 그대로 둔다.

2026-12-11: 원자료는 최근 90일 창이라 날마다 오래된 날이 빠진다 → 받을 때마다 계열을 db/altdata.db 에 쌓는다(archive).
- series(code, src, key, d, base, v, fetched): src = amazon(key = 나라, 순위 가중 SKU 점유율 %) · tiktok(key = index, base = 지수 기준 기간 —
  기준이 바뀌면 같은 날도 값이 달라서 base 별로 따로 둔다. 이어 붙일 땐 겹치는 날로 배율을 맞춘다) · reddit(key = total 또는 브랜드, 언급 글 수).
- 같은 (code, src, key, d, base) 는 나중 값으로 덮는다(원자료 정정 반영). 이 컴퓨터에만 둔다(공개 배포 제외).

  python3 collect_altdata.py           # 오늘 아직 안 받았으면
  python3 collect_altdata.py --force
"""

import argparse
import json
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'public' / 'data' / 'altdata.json'
HIST = ROOT / 'db' / 'altdata.db'
SRC = 'https://newsbot-3uj.pages.dev/kbeauty_altdata.json'
PAGE = 'https://newsbot-3uj.pages.dev/coverage/coverage'


def rows_of(d: dict) -> list:
    """altdata.json → [(code, src, key, d, base, v)]"""
    out = []
    for code, c in (d.get('companies') or {}).items():
        a = c.get('amazon') or {}
        for cc, vals in (a.get('by_country') or {}).items():
            out += [(code, 'amazon', cc, day, '', v) for day, v in zip(a.get('labels') or [], vals) if v is not None]
        tt = c.get('tiktok') or {}
        base = f"{tt.get('base_from', '')}~{tt.get('base_to', '')}"
        out += [(code, 'tiktok', 'index', day, base, v) for day, v in zip(tt.get('labels') or [], tt.get('index') or []) if v is not None]
        rd = c.get('reddit') or {}
        labels = rd.get('labels') or []
        out += [(code, 'reddit', 'total', day, '', v) for day, v in zip(labels, rd.get('total') or []) if v is not None]
        for st in rd.get('stacks') or []:
            out += [(code, 'reddit', st.get('kr', ''), day, '', v) for day, v in zip(labels, st.get('data') or []) if v is not None]
    return out


def archive(d: dict, path: Path = HIST) -> int:
    conn = sqlite3.connect(path)
    conn.execute("""CREATE TABLE IF NOT EXISTS series (code TEXT, src TEXT, key TEXT, d TEXT, base TEXT, v REAL, fetched TEXT,
                    PRIMARY KEY (code, src, key, d, base))""")
    rows = rows_of(d)
    at = d.get('fetched_at') or datetime.now().isoformat(timespec='seconds')
    conn.executemany('INSERT OR REPLACE INTO series VALUES (?,?,?,?,?,?,?)', [r + (at,) for r in rows])
    conn.commit()
    conn.close()
    return len(rows)


def collect(force: bool = False, log=print) -> int:
    if OUT.exists() and not force:
        old = json.loads(OUT.read_text(encoding='utf-8'))
        if old.get('fetched_at', '')[:10] == date.today().isoformat():
            log('대체데이터: 오늘 이미 받음')
            return 0
    try:
        r = requests.get(SRC, headers={'User-Agent': 'Mozilla/5.0'}, timeout=30)
        r.raise_for_status()
        d = r.json()
        if not isinstance(d.get('companies'), dict):
            raise ValueError('companies 없음 — 형식이 바뀌었다')
    except (requests.RequestException, ValueError) as e:
        log(f'대체데이터 실패: {str(e)[:150]} — 직전 파일 유지')
        return 1
    d['fetched_at'] = datetime.now().isoformat(timespec='seconds')
    d['src'], d['page'] = SRC, PAGE
    OUT.write_text(json.dumps(d, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    try:
        log(f'대체데이터 이력: {archive(d):,}줄 쌓음 → db/altdata.db')
    except sqlite3.Error as e:
        log(f'대체데이터 이력 실패: {e}')
    log(f"대체데이터: {len(d['companies'])}개 회사 · 원자료 {d.get('data_through')} (갱신 {d.get('updated_at')})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--archive', action='store_true', help='받지 않고 지금 파일만 이력에 쌓는다')
    a = ap.parse_args()
    if a.archive:
        print(f"대체데이터 이력: {archive(json.loads(OUT.read_text(encoding='utf-8'))):,}줄")
        return 0
    return collect(a.force)


if __name__ == '__main__':
    sys.exit(main())
