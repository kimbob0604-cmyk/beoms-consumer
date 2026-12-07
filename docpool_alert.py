"""
@DOC_POOL 에 올라온 소비재 리포트 → 봇(@beomjun_consumer_bot) 속보 (2026-11-28 사용자 요청: "소비재 관련 업데이트 된 리포트가 있으면 실시간으로").

- DOC_POOL 은 웹 미리보기(t.me/s/)가 막혀 있어, 범스보드가 본인 계정 로그인으로 5분마다 받아 둔다(collect_docpool.py → db/docpool.db).
  여기서는 그 DB 를 읽기만 하고, 글 머리(종목·제목·증권사·의견·목표가)는 범스보드 docpool.py 로 푼다. 요약 본문·PDF 는 보내지 않는다.
- 소비재로 치는 글: ① 관심 종목(consumer.json stocks) 리포트 ② 그 밖의 글 중 주제 머리글·제목에 docpool_watch.json 업종 낱말이 든 것
  (산업 리포트, 관심 밖 종목, 해외 종목).
- 한 번 돌 때 새로 온 것을 한 통으로 묶어 종목별로 보낸다. 관심 종목은 지금 시총, 리포트마다 의견·목표 시총(목표가 × 주식 수)과
  지금 대비 여력, 같은 증권사 직전 목표가에서 올렸는지 내렸는지를 붙인다. 제목을 누르면 텔레그램의 그 글(PDF)로 간다.
- 같은 리포트를 다시 올린 글(docpool.dedupe + 4일 안 같은 증권사·비슷한 제목 repost)은 건너뛴다. 요약이 아직 안 붙은 PDF 글(올라온 지 15분 안)은 다음 차례로 미룬다.
- 처음 돌릴 때는 지금까지의 글을 본 것으로 표시만 한다. 진도는 db/bot.db chan 표의 'DOC_POOL' 행 — 보낸 뒤에만 넘긴다.
- 범스보드 live.py --slow 가 collect_docpool.py 바로 뒤에 5분마다(06~24시), run_daily.py 가 하루 한 번 부른다.
  새 글이 없으면 바로 끝난다. 봇이 꺼져 있으면(CONSUMER_TG_ENABLED) 미리보기만 찍고 4.

  python3 docpool_alert.py               # 새 글 확인 → 보내기
  python3 docpool_alert.py --dry         # 보내지 않고 무엇을 보낼지만 (진도도 그대로)
  python3 docpool_alert.py --reset       # 지금 글까지 본 것으로 다시 표시
  python3 docpool_alert.py --replay 8    # 시험: 최근 소비재 리포트 8건을 지금 모양으로 다시 보내기 (진도는 그대로)
"""
import html
import json
import re
import sqlite3
import sys
from datetime import datetime, timedelta

import requests

import bot
import dash
import docpool as D                      # 범스보드 docpool.py — 글 머리 풀기·같은 리포트 묶기 (읽기만)
from consumer_bot import SHORT, connect, eok, load, quotes

CFG = dash.ROOT / 'docpool_watch.json'
POOL = dash.DASH_DB / 'docpool.db'
KEY = 'DOC_POOL'
HOLD = timedelta(minutes=15)             # 요약 답글을 기다리는 시간
REPOST_DAYS = 4                          # 이 기간 안의 같은 증권사 글과 견줘 다시 올린 글을 거른다 (주간 연재물은 7일 간격이라 넘는다)
esc = html.escape


# ---------- 고르기 ----------
def universe() -> dict:
    """관심 종목 {코드: consumer.json stocks 행}"""
    return {s['c']: s for s in (load('consumer.json') or {}).get('stocks', [])}


def name_maps(uni: dict):
    """({견줄 꼴 종목명: 코드}, 코드 모음, {코드: 이름}) — 범스보드 names.json(상장 종목 전부) + 관심 종목"""
    rows = load('names.json', dash.DASH_DATA) or []
    by_code = {r[0]: r[1] for r in rows}
    by_code.update({c: s['n'] for c, s in uni.items()})
    return {D.norm(n): c for c, n in by_code.items()}, set(by_code), by_code


def classify(p: dict, uni: dict, cfg: dict):
    """소비재 리포트면 (종류, 업종), 아니면 None. 종류: stock(관심 종목) · other(관심 밖 국내 종목) · industry(산업·해외 종목 등)"""
    if p['code'] in uni:
        sec = uni[p['code']].get('sector', '')
        return 'stock', SHORT.get(sec, sec)
    text = f"{p['topic']} {p['title']}"
    for w in cfg.get('strip', []):
        text = text.replace(w, ' ')
    low = text.lower()
    for sec, words in cfg['sectors'].items():
        if any(w.lower() in low for w in words):
            return ('other' if p['code'] else 'industry'), sec
    return None


def words(t: str):
    """제목 → (낱말 모음, 숫자 모음). 숫자는 따로 — 'Weekly (11/23)'·'Databook (Nov 1-20)'처럼 숫자만 다른 연재물은 다른 리포트다"""
    toks = re.findall(r'\d[\d./\-]*|[a-z&]+|[가-힣]+', (t or '').lower())
    return {x for x in toks if not x[0].isdigit()}, {x for x in toks if x[0].isdigit()}


def repost(kept: list, p: dict, days: int = REPOST_DAYS) -> bool:
    """같은 증권사·같은 종목(없으면 둘 다 없음)이 days 일 안에 낸 글과 숫자가 같고 낱말이 90% 넘게 겹치면 다시 올린 글로 본다.
    docpool.dedupe 는 작성일이 같은 것만 묶어, 밤에 하루 지난 리포트를 제목만 조금 바꿔 다시 올리는 것('K뷰티 Scale Up' 11/26 → 11/27)을 놓친다"""
    w, n = words(p['title'])
    if not p['broker'] or len(w) < 3:
        return False
    lo = (datetime.fromisoformat(p['ts']) - timedelta(days=days)).isoformat()
    for q in kept:
        if q['id'] >= p['id']:
            break
        if q['ts'] < lo or q['broker'] != p['broker'] or (q['code'] or '') != (p['code'] or ''):
            continue
        qw, qn = words(q['title'])
        small, big = sorted((w, qw), key=len)
        if qn == n and len(small) >= 3 and len(small & big) / len(small) >= 0.9:
            return True
    return False


def prev_goal(kept: list, p: dict):
    """같은 증권사가 같은 종목에 낸 직전 리포트의 목표가 (kept: id 오름차순)"""
    g = None
    for q in kept:
        if q['id'] >= p['id']:
            break
        if q['goal'] and q['code'] == p['code'] and q['broker'] == p['broker']:
            g = q['goal']
    return g


# ---------- 글 ----------
def won(v: float) -> str:
    """325000 → 32.5만원, 9800 → 9,800원"""
    if v >= 10000:
        return f"{f'{v / 10000:,.2f}'.rstrip('0').rstrip('.')}만원"
    return f'{v:,.0f}원'


def broker_short(b: str) -> str:
    """메리츠증권 → 메리츠, 한국투자증권 → 한국투자. 증권사를 모르는 글(IR 자료 등)은 빈칸"""
    return re.sub(r'증권$', '', b or '')


def when(items: list) -> str:
    """11/27 12:10 · 11/27 12:10~16:17 · 11/27 22:28~11/28 08:10"""
    ts = sorted(p['ts'] for p, *_ in items)
    a, b = ts[0], ts[-1]
    f = lambda t: f'{int(t[5:7])}/{int(t[8:10])} {t[11:16]}'  # noqa: E731
    if a[:16] == b[:16]:
        return f(a)
    return f'{f(a)}~{b[11:16] if a[:10] == b[:10] else f(b)}'


def src(p: dict) -> str:
    b = broker_short(p['broker'])
    return f'{esc(b)} ' if b else ''


def link(p: dict, n: int = 60) -> str:
    t = p['title'] if len(p['title']) <= n else p['title'][:n - 1] + '…'
    return f'<a href="{p["link"]}">{esc(t)}</a>'


def stock_line(p: dict, s: dict, price, prev) -> str:
    """의견 · 목표 시총(지금 대비) · 목표가 직전→이번 ▲▼ — 목표 시총 = 지금 시총 × 목표가 / 지금 주가"""
    bits = [p['op']] if p['op'] else []
    g = p['goal']
    if not g:
        return ' · '.join(bits)
    if s.get('mc') and s.get('p'):
        bits.append(f"목표 시총 {eok(s['mc'] * g / s['p'])}" + (f' ({(g / price - 1) * 100:+.0f}%)' if price else ''))
    if prev and abs(g / prev - 1) > 0.001:
        bits.append(f"목표가 {won(prev)}→{won(g)} {'▲' if g > prev else '▼'}")
    else:
        bits.append(f'목표가 {won(g)}' + (' 유지' if prev else ''))
    return ' · '.join(bits)


def message(items: list, uni: dict, by_code: dict, q: dict, kept: list, title: str = '소비재 리포트') -> str:
    """items: [(글, 종류, 업종)] id 오름차순 → 한 통. 관심 종목 → 관심 밖 종목 → 산업 순, 종목 안에서는 올라온 순"""
    groups = {}
    for p, kind, sec in items:
        if kind == 'industry':
            key = (2, sec)
        else:
            key = (0 if kind == 'stock' else 1, p['code'])
        groups.setdefault(key, []).append(p)
    out = [f'📑 <b>{title}</b> {len(items)}건 · {when(items)}']
    for key in sorted(groups, key=lambda k: (k[0], list(groups).index(k))):
        ps = groups[key]
        out.append('')
        if key[0] == 0:
            s = uni[key[1]]
            price = (q.get(key[1]) or [None])[0] or s.get('p')
            mc = s['mc'] * price / s['p'] if s.get('mc') and s.get('p') and price else s.get('mc')
            out.append(f"<b>{esc(s['n'])}</b> {esc(SHORT.get(s.get('sector', ''), s.get('sector', '')))} · 시총 {eok(mc)}")
            for p in ps:
                out.append(f"{src(p)}{link(p)}")
                extra = stock_line(p, s, price, prev_goal(kept, p))
                if extra:
                    out.append(f'   {esc(extra)}')
        elif key[0] == 1:
            sec = next(sec for p, _, sec in items if p is ps[0])
            out.append(f"<b>{esc(by_code.get(key[1], key[1]))}</b> {esc(sec)} · 관심 종목 밖")
            for p in ps:
                out.append(f"{src(p)}{link(p)}")
        else:
            out.append(f'<b>산업 · {esc(key[1])}</b>')
            for p in ps:
                out.append(f"{src(p)}{esc(lead(p))}{link(p)}")
    return '\n'.join(out)


def lead(p: dict) -> str:
    """산업 묶음의 글 앞에 붙일 주제: 머리글 첫 토막이 업종 말이 아니면('로레알 / 개인관리용품') 그 이름을 붙인다"""
    first = re.split(r'\s*/\s*', p['topic'])[0].strip() if p['topic'] else ''
    if not first or re.search(r'화장품|뷰티|음식료|식품|음료|소비재|미용|의료|유통|산업|K-?\w', first, re.I):
        return ''
    return f'{first} · '


# ---------- 돌리기 ----------
def pool():
    c = sqlite3.connect(f'file:{POOL}?mode=ro', uri=True, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def set_last(c, last: int) -> None:
    c.execute('INSERT OR REPLACE INTO chan VALUES (?, ?, ?)', (KEY, last, datetime.now().isoformat(timespec='seconds')))
    c.commit()


def parsed(pc, upto: int, uni: dict):
    """upto 까지의 글 전부 → (같은 리포트를 묶은 목록 id 오름차순, 코드→이름). 직전 목표가·다시 올린 글을 가리려고 처음부터 다 푼다(1만 건에 0.3초)"""
    names, codes, by_code = name_maps(uni)
    rows = [dict(r) for r in pc.execute('SELECT id, ts, file, text FROM post WHERE id <= ? ORDER BY id', (upto,))]
    return D.dedupe([D.parse_post(r, names, codes) for r in rows]), by_code


def run(dry: bool = False, reset: bool = False, log=print, now: datetime | None = None) -> int:
    now = now or datetime.now()
    if not POOL.exists():
        log(f'범스보드 DOC_POOL 수집 DB 가 없습니다: {POOL}')
        return 4
    cfg = json.loads(CFG.read_text(encoding='utf-8'))
    c, pc = connect(), pool()
    c.execute('CREATE TABLE IF NOT EXISTS chan (u TEXT PRIMARY KEY, last INTEGER, at TEXT)')
    row = c.execute('SELECT last FROM chan WHERE u=?', (KEY,)).fetchone()
    top = pc.execute('SELECT MAX(id) FROM post').fetchone()[0] or 0
    if row is None or reset:
        if not dry:
            set_last(c, top)
        log(f'@{KEY}: {top}번 글까지 본 것으로 표시 (다음부터 새 리포트만)')
        return 0
    last = row[0]
    new = [dict(r) for r in pc.execute('SELECT id, ts, file, text FROM post WHERE id > ? ORDER BY id', (last,))]
    upto = last
    for r in new:                       # 요약 답글이 아직 안 붙은 새 PDF 글에서 멈춘다 (그 앞까지만)
        if r['file'] and not (r['text'] or '').strip() and now - datetime.fromisoformat(r['ts']) < HOLD:
            break
        upto = r['id']
    if upto == last:
        log(f'@{KEY}: 새 리포트 없음' + (f' (요약을 기다리는 글 {len(new)}건)' if new else ''))
        return 0
    uni = universe()
    kept, by_code = parsed(pc, upto, uni)
    cutoff = now - timedelta(hours=cfg.get('max_age_hours', 24))
    items = []
    for p in kept:
        if p['id'] > last and datetime.fromisoformat(p['ts']) >= cutoff:
            k = classify(p, uni, cfg)
            if k and not repost(kept, p):
                items.append((p, *k))
    n = sum(1 for p in kept if p['id'] > last)
    if not items:
        if not dry:
            set_last(c, upto)
        log(f'@{KEY}: 새 리포트 {n}건 중 소비재 0건')
        return 0
    text = message(items, uni, by_code, quotes()[0], kept)
    token, chat, enabled = bot.tg_target()
    if dry or not (enabled and token and chat):
        log(text + '\n')
        log(f'@{KEY}: 새 리포트 {n}건 중 소비재 {len(items)}건 미리보기' + ('' if dry else ' (봇 꺼짐 — CONSUMER_TG_ENABLED)'))
        return 0 if dry else 4
    try:
        bot.send(text, token, chat)
    except (requests.RequestException, RuntimeError) as e:
        log(f'@{KEY}: 보내기 실패 {e} — 다음 차례에 다시')
        return 1
    set_last(c, upto)
    log(f'@{KEY}: 새 리포트 {n}건 중 소비재 {len(items)}건 보냄 (#{upto} 까지)')
    return 0


def replay(n: int, log=print) -> int:
    """시험: 가장 최근 소비재 리포트 n건을 지금 모양으로 다시 보낸다 (진도는 건드리지 않는다)"""
    cfg = json.loads(CFG.read_text(encoding='utf-8'))
    pc = pool()
    uni = universe()
    kept, by_code = parsed(pc, pc.execute('SELECT MAX(id) FROM post').fetchone()[0] or 0, uni)
    items = [(p, *k) for p in kept if (k := classify(p, uni, cfg)) and not repost(kept, p)][-n:]
    if not items:
        log('소비재 리포트가 없습니다')
        return 0
    text = message(items, uni, by_code, quotes()[0], kept, title='소비재 리포트 (시험 · 다시 보내기)')
    token, chat, enabled = bot.tg_target()
    if not (enabled and token and chat):
        log(text)
        return 4
    bot.send(text, token, chat)
    log(f'시험: 최근 소비재 리포트 {len(items)}건 보냄')
    return 0


if __name__ == '__main__':
    if '--replay' in sys.argv:
        i = sys.argv.index('--replay')
        sys.exit(replay(int(sys.argv[i + 1]) if len(sys.argv) > i + 1 else 8))
    sys.exit(run(dry='--dry' in sys.argv, reset='--reset' in sys.argv))
