"""
채널별 순위를 날마다 쌓는다. public/data/rankings.json 은 받을 때마다 덮어써서 어제 순위가 남지 않는다.
여기서 채널마다 받은 날의 순위를 db/rankings.db 에 한 벌씩 남기고, 지난번과 견준 값을 public/data/rank_moves.json 으로 낸다.

- 날짜는 그 채널을 마지막으로 받은 날(last_success_at, 한국 시간)이다. 못 받은 채널은 새 날이 생기지 않는다(이전 값을 오늘 것처럼 쌓지 않는다).
- 같은 날 다시 돌리면 그날 것을 갈아 끼운다(하루 한 벌, 마지막에 받은 것).
- 틱톡 콘텐츠 지표처럼 순위가 없는 줄은 쌓지 않는다.
- 제품은 채널 안에서 이름(소문자, 공백 정리)이 같으면 같은 제품으로 본다.
- 회사는 beauty_brands.json 연결표로 잇는다(brands.py). 쌓을 때의 연결표 기준이다.

  python3 rank_history.py            # 쌓고 rank_moves.json 쓰기
  python3 rank_history.py --show     # 쌓인 날 수만 보기

종료 코드 0 = 정상, 4 = rankings.json 이 아직 없음.
"""

import json
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import brands

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'public' / 'data'
DB = ROOT / 'db' / 'rankings.db'
KST = timezone(timedelta(hours=9))
SERIES_DAYS = 60          # 회사별 기록으로 내보내는 날 수
STREAK_DAYS = 14          # '며칠째 순위 안'을 세는 범위

SCHEMA = """
CREATE TABLE IF NOT EXISTS rank_day (
    day TEXT NOT NULL,        -- 그 채널을 받은 날 (한국 시간)
    channel TEXT NOT NULL,
    category TEXT NOT NULL,
    rank INTEGER NOT NULL,
    product TEXT NOT NULL,
    key TEXT NOT NULL,        -- 제품 이름을 소문자, 공백 정리한 것 (채널 안에서 같은 제품 찾기)
    brand TEXT,
    company TEXT,             -- 연결표로 이은 상장사 이름, 없으면 NULL
    at TEXT NOT NULL,         -- 받은 시각
    PRIMARY KEY (day, channel, category, rank)
);
CREATE INDEX IF NOT EXISTS rank_day_channel ON rank_day (channel, day);
"""


def key_of(name) -> str:
    return re.sub(r'\s+', ' ', str(name or '').strip().lower())


def day_of(stamp) -> str | None:
    """'2026-12-28T12:33:02+09:00' → '2026-12-28' (한국 시간). 읽지 못하면 None."""
    if not stamp:
        return None
    try:
        t = datetime.fromisoformat(str(stamp))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=KST)
    return t.astimezone(KST).date().isoformat()


def channels_of(rankings: dict) -> list:
    return [c for s in rankings.get('sections', []) for c in s.get('channels', [])]


def record(conn, rankings: dict, owners: list) -> dict:
    """rankings.json 한 벌을 쌓는다. {채널: 쌓은 줄 수} (그날 것을 갈아 끼운 채널만)."""
    conn.executescript(SCHEMA)
    done = {}
    for ch in channels_of(rankings):
        day = day_of(ch.get('last_success_at'))
        rows = [x for x in ch.get('items', []) if x.get('rank') is not None and x.get('product_name')]
        if not day or not rows:
            continue
        name = ch['channel']
        conn.execute('DELETE FROM rank_day WHERE day = ? AND channel = ?', (day, name))
        seen = set()
        for x in rows:
            slot = (x.get('category') or '', int(x['rank']))
            if slot in seen:
                continue
            seen.add(slot)
            conn.execute('INSERT INTO rank_day VALUES (?,?,?,?,?,?,?,?,?)',
                         (day, name, slot[0], slot[1], x['product_name'], key_of(x['product_name']), x.get('brand'),
                          brands.owner_of(x.get('brand'), x['product_name'], owners), ch.get('last_success_at')))
        done[name] = len(seen)
    conn.commit()
    return done


def moves(conn, labels: dict | None = None) -> dict:
    """쌓인 기록 → 채널마다 가장 최근 날과 그 앞 날을 견준 값, 회사별 날짜 기록.

    items: 순위, 제품, 지난번 순위(prev, 없었으면 None), 새로 들어왔는지(new), 최근 14일 가운데 순위 안에 있던 날 수(days).
    firms: 회사마다 [날짜, 가장 높은 순위, 줄 수] 를 날짜순으로(최근 60일 안, 기록이 있는 날만).
    지난번 기록이 없으면(첫날) prev_day 가 None 이고 prev, new 는 채우지 않는다."""
    labels = labels or {}
    out = []
    for (name,) in conn.execute('SELECT DISTINCT channel FROM rank_day ORDER BY channel').fetchall():
        days = [r[0] for r in conn.execute('SELECT DISTINCT day FROM rank_day WHERE channel = ? ORDER BY day DESC', (name,))]
        day, prev_day = days[0], (days[1] if len(days) > 1 else None)
        now = conn.execute('SELECT category, rank, product, key, brand, company FROM rank_day WHERE day = ? AND channel = ? ORDER BY category, rank',
                           (day, name)).fetchall()
        before = {(c, k): r for c, r, k in conn.execute('SELECT category, rank, key FROM rank_day WHERE day = ? AND channel = ?',
                                                        (prev_day, name))} if prev_day else {}
        recent = days[:STREAK_DAYS]
        marks = ','.join('?' * len(recent))
        streak = {(c, k): n for c, k, n in conn.execute(
            f'SELECT category, key, COUNT(DISTINCT day) FROM rank_day WHERE channel = ? AND day IN ({marks}) GROUP BY category, key',
            [name, *recent])}
        items = []
        for cat, rank, product, key, brand, company in now:
            prev = before.get((cat, key))
            items.append({'category': cat, 'rank': rank, 'product': product, 'brand': brand, 'company': company,
                          'prev': prev, 'new': bool(prev_day) and prev is None, 'days': streak.get((cat, key), 1)})
        series = {}
        for d, company, best, n in conn.execute(
                'SELECT day, company, MIN(rank), COUNT(*) FROM rank_day WHERE channel = ? AND company IS NOT NULL AND day >= ? '
                'GROUP BY day, company ORDER BY day', (name, days[min(len(days), SERIES_DAYS) - 1])):
            series.setdefault(company, []).append([d, best, n])
        total = {d: n for d, n in conn.execute('SELECT day, COUNT(*) FROM rank_day WHERE channel = ? GROUP BY day', (name,))}
        out.append({'channel': name, 'label': labels.get(name, name), 'day': day, 'prev_day': prev_day, 'days': len(days),
                    'rows': total.get(day, 0), 'items': items,
                    'firms': [{'company': c, 'series': s} for c, s in sorted(series.items(), key=lambda kv: kv[1][-1][1])]})
    return {'built_at': datetime.now(KST).isoformat(timespec='seconds'), 'channels': out}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    src = DATA / 'rankings.json'
    DB.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(str(DB), timeout=30)
    conn.executescript(SCHEMA)
    if '--show' in argv:
        for name, n, first, last in conn.execute('SELECT channel, COUNT(DISTINCT day), MIN(day), MAX(day) FROM rank_day GROUP BY channel'):
            print(f'{name}: {n}일 ({first} ~ {last})')
        return 0
    if not src.exists():
        print('rankings.json 이 아직 없음 (ranking_input.py convert 가 먼저)')
        return 4
    rankings = json.loads(src.read_text(encoding='utf-8'))
    done = record(conn, rankings, brands.load())
    out = moves(conn, {c['channel']: c.get('label') or c['channel'] for c in channels_of(rankings)})
    tmp = DATA / 'rank_moves.json.tmp'
    tmp.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    tmp.replace(DATA / 'rank_moves.json')
    for ch in out['channels']:
        owned = sum(1 for x in ch['items'] if x['company'])
        print(f"{ch['label']}: {ch['day']} {ch['rows']}줄, 상장사 브랜드 {owned}줄, 쌓인 날 {ch['days']}일"
              + ('' if ch['prev_day'] else ', 견줄 지난 기록 없음') + ('' if ch['channel'] in done else ' (오늘 새로 쌓지 않음)'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
