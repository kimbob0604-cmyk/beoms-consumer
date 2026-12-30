"""
10일 단위 화장품 수출 속보(HS 3304): 증권사 공개 텔레그램 채널 글에서 숫자만 읽어 db/prelim.db 에 쌓는다 (2026-12-30 사용자 '매일 실행에 넣기')

관세청 10일 단위 공개 자료에는 화장품이 없고, TRASS 의 품목별 속보는 유료 회원 메뉴라 직접 받지 않는다. 채널이 11일, 21일, 1일에
올리는 글을 공개 웹 미리보기(t.me/s)로만 읽는다. 로그인이나 텔레그램 세션은 쓰지 않는다. 글 내용은 저장하지 않고 숫자와 글 번호만 남긴다.
- kmj   한투 김명주: 전체 금액과 증가율, 나라별 증가율, 조업일수를 고려한 증가율
- kyobo 교보 권우정: 전체와 나라별 금액, 월 전체에는 기초와 색조까지. 증가율은 정수
- hanwha 한화 한유정: 기초, 메이크업용, 립, 아이, 미용기기. 원화만 적힌 글은 같은 기간 전체의 달러와 원화로 바꾼다(conv = 1)
prelim(ym, span, item, area, usd 백만 달러, yoy %, day_yoy %, conv, src, post, at). span = 1~10, 11~20, 1~20, 21~말, 월
속보는 나중에 확정치와 다를 수 있다. 증권사가 정리한 숫자라 이 컴퓨터에서만 쓰고 공개 배포에는 올리지 않는다.

  python3 collect_prelim.py           # 이번 기간이 이미 있으면 바로 끝
  python3 collect_prelim.py --all     # 지난 글까지 거슬러 (처음 한 번)

종료 코드 0 = 있음 또는 받음, 4 = 아직 안 올라옴, 1 = 읽기 실패, 사흘이 지나도 없음, 두 증권사 금액이 어긋남
"""

import re
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

from channel_forward import fetch

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'db' / 'prelim.db'
# 채널 안 검색은 스물두 개쯤까지만 거슬러 간다. 다른 글이 섞이지 않게 검색말을 좁힌다
CHANNELS = {'kmj': ('kmj_retailcosmetics', '화장품 수출 데이터(잠정치)'), 'kyobo': ('kyobofnbcosmetic', '화장품 수출 전체 영업일수'), 'hanwha': ('hanwha_yujunghan', '수출 잠정치 발표')}
ITEMS = {'화장품전체': '전체', '기초화장품': '기초', '색조화장품': '메이크업용', '입술화장품': '립', '눈화장품': '아이', '미용기기': '미용기기'}
LATE, GIVE_UP = 3, 6                   # 발표일부터 며칠 뒤에 '없음'을 실패로 알리나 / 일부 채널만 빠졌을 때 언제까지 다시 찾나
NUM = r'([+-]?[\d.,]+)'


def num(s: str) -> float:
    return float(s.replace(',', ''))


def dollars(s: str) -> float | None:
    """'8억 4,577만달러', '5.21억달러', '3,037만 달러' → 백만 달러"""
    m = re.search(r'(?:([\d.]+) ?억 ?)?(?:([\d,]+) ?만)? ?달러', s)
    return round(float(m[1] or 0) * 100 + num(m[2] or '0') / 100, 3) if m and (m[1] or m[2]) else None


def span_of(a: int, b: int) -> str:
    end = b if b < 28 else 0
    return {(1, 10): '1~10', (11, 20): '11~20', (1, 20): '1~20', (21, 0): '21~말', (1, 0): '월'}.get((a, end), '')


def parse_kmj(text: str, posted: str) -> list:
    m = re.search(r'(\d\d)년 ?(\d+)월 ?1 ?~ ?(\d+)일 화장품 수출 데이터', text)
    at = text.find('(% YoY)')
    if not m or at < 0:
        return []
    ym, span = f'20{m[1]}-{int(m[2]):02d}', span_of(1, int(m[3]))
    part = text[at:].split('\n3. ')[0]
    tot = re.search(r'전체: ?([^(\n]+)\(' + NUM + '% YoY', part)
    raw, day = (re.search(k + r'([^\n]+)', part) for k in (r'미고려\)', r'일수 고려\)'))
    if not (span and tot and dollars(tot[1]) and raw):
        return []
    pick = lambda g: {n: num(v) for n, v in re.findall(r'([가-힣]+) ' + NUM + '%', g[1])} if g else {}
    raw, day = pick(raw), pick(day)
    return [(ym, span, '전체', '전체', dollars(tot[1]), num(tot[2]), day.get('전체'), 0)] + [
        (ym, span, '전체', n, None, v, day.get(n), 0) for n, v in raw.items() if n != '전체']


def parse_kyobo(text: str, posted: str) -> list:
    m = re.search(r'(\d{4})년 (\d+)(?:/1~(\d+)|월) 화장품 수출', text)
    if not m:
        return []
    ym, span = f'{m[1]}-{int(m[2]):02d}', span_of(1, int(m[3])) if m[3] else '월'
    out, item = [], ''
    for line in text[m.end():].split('※')[0].split('\n'):       # ※ 뒤는 하루 평균 표
        line = line.strip()
        if line in ('화장품', '기초', '색조'):
            item = '전체' if line == '화장품' else line
        v = re.match(r'> ?(.+?) \$([\d.,]+)m \(yy ' + NUM + '%', line)
        if v and item and span:
            out.append((ym, span, item, v[1], num(v[2]), num(v[3]), None, 0))
    return out


def parse_hanwha(text: str, posted: str, totals: dict) -> list:
    """totals = {(ym, span): (달러 금액, 증가율)}. 원화만 적힌 칸을 달러로 바꿀 때 쓴다"""
    t = re.search(r'(\d+)월 \d+ ?~ ?\d+일 수출 잠정치', text)
    if not t:
        return []
    y, mon = int(posted[:4]), int(t[1])
    ym = f'{y - (mon > int(posted[5:7]))}-{mon:02d}'             # 1월 1일에 올린 12월 글
    got = {}
    for sec in text.split('▶')[1:]:
        h = re.search(r'(\d+) ?~ ?(\d+)일', sec.split('\n')[0])
        span = span_of(int(h[1]), int(h[2])) if h else ''
        if not span:
            continue
        usd, krw = {}, {}
        for line in sec.split('\n')[1:]:
            k = re.match(r'[-•\s]*(' + '|'.join(ITEMS) + r'):? *(.*)', line)
            if not k:
                continue
            d = re.search(r'((?:[\d.]+ ?억 ?)?(?:[\d,]+ ?만)? ?달러) ?\(' + NUM + '% yoy', k[2])
            w = re.match(r'(?:(\d+)조 ?)?([\d,]+)억 ?\(' + NUM + '% yoy', k[2])
            if d and dollars(d[1]):
                usd.setdefault(ITEMS[k[1]], (dollars(d[1]), num(d[2])))
            if w:
                krw.setdefault(ITEMS[k[1]], (int(w[1] or 0) * 1e4 + num(w[2]), num(w[3])))
        for item, (v, g) in usd.items():
            got[span, item] = (v, g, 0)
        T, K = totals.get((ym, span)), krw.get('전체')
        if T and K and 1000 < K[0] / T[0] * 100 < 2000 and .8 < (1 + T[1] / 100) / (1 + K[1] / 100) < 1.25:     # 환율로 말이 되는 때만
            for item, (v, g) in krw.items():
                got.setdefault((span, item), (round(v * T[0] / K[0], 2), round(((1 + g / 100) * (1 + T[1] / 100) / (1 + K[1] / 100) - 1) * 100, 1), 1))
    return [(ym, span, item, '전체', v, g, None, c) for (span, item), (v, g, c) in got.items() if item != '전체']


def connect(path: Path = DB):
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE IF NOT EXISTS prelim (ym TEXT, span TEXT, item TEXT, area TEXT, usd REAL, yoy REAL, day_yoy REAL, conv INTEGER,'
                 ' src TEXT, post INTEGER, at TEXT, PRIMARY KEY (ym, span, item, area, src))')
    return conn


def totals(conn) -> dict:
    """전체 금액. 1~20 과 1~10 이 있으면 11~20, 월과 1~20 이 있으면 21~말도 빼서 만든다"""
    T = {(y, s): (u, g) for y, s, u, g in conn.execute("SELECT ym, span, usd, yoy FROM prelim WHERE src = 'kmj' AND item = '전체' AND area = '전체'")}
    for y in {k[0] for k in T}:
        for part, big, small in (('11~20', '1~20', '1~10'), ('21~말', '월', '1~20')):
            if (y, big) in T and (y, small) in T:
                (a, ga), (b, gb) = T[y, big], T[y, small]
                T[y, part] = (a - b, ((a - b) / (a / (1 + ga / 100) - b / (1 + gb / 100)) - 1) * 100)
    return T


def save(conn, posts: dict) -> int:
    """{src: 글 목록} → prelim. 넣은 줄 수. 한화는 달러 환산에 한투 전체가 필요해 마지막에 읽는다"""
    now, n = datetime.now().isoformat(timespec='seconds'), 0
    for src in ('kmj', 'kyobo', 'hanwha'):
        T = totals(conn) if src == 'hanwha' else None
        for p in sorted(posts.get(src, []), key=lambda p: p['id']):
            if not p['dt']:
                continue
            rows = {'kmj': parse_kmj, 'kyobo': parse_kyobo}[src](p['text'], p['dt']) if src != 'hanwha' else parse_hanwha(p['text'], p['dt'], T)
            conn.executemany('INSERT OR REPLACE INTO prelim VALUES (?,?,?,?,?,?,?,?,?,?,?)', [(*r, src, p['id'], now) for r in rows])
            n += len(rows)
    conn.commit()
    return n


def due(today: date) -> tuple:
    """지금 나와 있어야 할 가장 최근 기간 → (ym, span, 발표일)"""
    if today.day >= 21:
        return f'{today:%Y-%m}', '1~20', today.replace(day=21)
    if today.day >= 11:
        return f'{today:%Y-%m}', '1~10', today.replace(day=11)
    return f'{today.replace(day=1) - timedelta(days=1):%Y-%m}', '월', today.replace(day=1)


def missing(conn, ym: str, span: str) -> list:
    """그 기간 숫자가 아직 없는 채널"""
    last = {'1~20': '11~20', '월': '21~말'}.get(span, span)       # 한화는 마지막 열흘만 품목을 적기도 한다
    have = {r[0] for r in conn.execute("SELECT DISTINCT src FROM prelim WHERE ym = ? AND (span = ? OR (src = 'hanwha' AND span = ?))", (ym, span, last))}
    return [s for s in CHANNELS if s not in have]


def clash(conn, ym: str, span: str) -> str:
    """한투와 교보의 전체 금액이 0.5% 넘게 다르면 그 말"""
    v = dict(conn.execute("SELECT src, usd FROM prelim WHERE ym = ? AND span = ? AND item = '전체' AND area = '전체'", (ym, span)))
    if {'kmj', 'kyobo'} <= set(v) and abs(v['kmj'] / v['kyobo'] - 1) > .005:
        return f"전체 금액이 어긋남: 한투 {v['kmj']:,.1f}, 교보 {v['kyobo']:,.1f} 백만 달러"
    return ''


def read(src: str, pages: int) -> list:
    ch, q = CHANNELS[src]
    got, before = {}, None
    for _ in range(pages):
        new = [p for p in fetch(ch, before, q) if p['id'] not in got]
        if not new:
            break
        got.update({p['id']: p for p in new})
        before = min(got)
    return list(got.values())


def collect(today: date | None = None, pages: int = 1, every: bool = False, path: Path = DB, log=print) -> int:
    today = today or date.today()
    ym, span, out = due(today)
    name, days = f'{ym} {span}', (today - out).days
    conn = connect(path)
    try:
        gone = missing(conn, ym, span)
        if not every and (not gone or (days >= GIVE_UP and len(gone) < len(CHANNELS) and {'kmj', 'kyobo'} - set(gone))):
            log(f'수출 속보: {name} 이미 있음' + (f' (없는 채널 {", ".join(gone)})' if gone else ''))
            return 0
        posts, broken = {}, []
        for src in CHANNELS if every else gone:
            try:
                posts[src] = read(src, pages)
            except requests.RequestException as e:
                broken.append(src)
                log(f'수출 속보: {src} 채널을 못 읽음 ({str(e)[:120]})')
        n = save(conn, posts)
        gone, bad = missing(conn, ym, span), clash(conn, ym, span)
        t = conn.execute("SELECT usd, yoy FROM prelim WHERE ym = ? AND span = ? AND item = '전체' AND area = '전체' ORDER BY src = 'kmj' DESC", (ym, span)).fetchone()
    finally:
        conn.close()
    log(f'수출 속보: 글 {sum(map(len, posts.values()))}개에서 {n}줄. {name} ' + (f'{t[0]:,.1f}백만 달러 {t[1]:+.1f}%' if t else '아직 없음')
        + (f', 없는 채널 {", ".join(gone)}' if gone else ''))
    if bad:
        log(f'수출 속보: {bad}')
    if bad or broken:
        return 1
    if not t:
        return 1 if days >= LATE else 4
    return 0


if __name__ == '__main__':
    every = '--all' in sys.argv
    sys.exit(collect(pages=8 if every else 1, every=every))
