"""
월간 수출 잠정치: 산업통상부 '○월 수출입 동향' 보도자료(매월 1일, 관세청 통관 잠정치) → db/trade.db motie·motie_cc 표 → 사이트 '수출 잠정치' 칸

관세청 HS 단위 잠정치는 공개 출처가 없어(2026-11-30 조사 — 10일 잠정은 10대 성질별 품목뿐, HS 품목별은 확정치만, 다음 달 15일경),
산업부가 1일에 내는 보도자료의 '20대 주요 수출 품목' 금액(백만 달러)·전년비를 쓴다. 2026-12-01 사용자 선택 '산업부 1일 총액'.

- motie     (ym, item, usd, yoy, released, url): 품목 표 '20대 주요 수출 품목 규모 및 증감률' — 이번 달과 앞 두 달·작년 같은 달 4칸.
            나중 보도자료가 같은 달을 다시 실으면 새 값으로 바꾼다(정정 반영). usd 는 달러(백만 달러 × 1e6), yoy 는 비율(0.575)
- motie_cc  (ym, item, place, usd, yoy, span): 품목 설명의 'N.1~25일 수출액/증감률(억달러) : (美) 2.3(+62.7%) …' — 나라 3곳 남짓, 그 달 25일까지
- 찾기: 산업부 보도·참고자료 게시판(robots 허용) 첫 쪽에서 제목 'YYYY년 M월 수출입 동향'(ICT 제외) → 글의 PDF 첨부.
  전월 치가 이미 있으면 네트워크 없이 바로 끝난다(run_daily 가 하루 세 번 부른다). 보도는 1일 09시 — 그 전이면 4.
- 알림(--notify): 새 달이 처음 들어온 실행에서 한 번 @beomjun_consumer_bot 으로 (meta motie_notified). run_daily 가 배포 뒤에 부른다.
  최근 24개월 월별 분해 차트(export_decomp.py — 화장품 품목·나라, 식음료, 미용 의료 + 이번 잠정치 빗금 막대)를 칸마다 사진 한 장 +
  숫자로 만든 설명으로 따로 보내고, 표 글을 뒤에(2026-12-01 사용자 '붙여 줘' → '하나씩 잘라서 따로, 설명 각각').

  python3 collect_motie.py               # 새 보도자료가 있으면 받는다
  python3 collect_motie.py --pdf 파일.pdf  # 받아 둔 PDF 로 (시험·되받기)
  python3 collect_motie.py --notify      # 새 달이면 텔레그램 (보내기 꺼져 있으면 미리보기만)
  python3 collect_motie.py --status
"""

import argparse
import html
import re
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

import requests

from bot import send, send_photo, tg_target  # noqa: F401  (@beomjun_consumer_bot — 테스트가 M.send 를 바꿔 끼운다)

ROOT = Path(__file__).resolve().parent
TRADE_DB = ROOT / 'db' / 'trade.db'
SITE = 'https://www.motir.go.kr'
BOARD = SITE + '/kor/article/ATCL3f49a5a8c'          # 보도·참고자료 (robots: /attach/viewer·검색만 막힘)
UA = {'User-Agent': 'Mozilla/5.0 (Macintosh) beoms-consumer'}
SOURCE = '산업통상부 수출입 동향(관세청 통관 잠정치)'

# 화면에 싣는 품목(산업부 MTI 기준 — 우리 HS 묶음과 범위가 다르다) → 사이트 분야. 분야가 None 이면 '전체' 필터에서만
ITEMS = {'화장품': '화장품', '농수산식품': '식음료', '바이오헬스': '미용 의료·의료기기', '생활용품': None, '전체': None}
PLACE = {'美': '미국', '中': '중국', '日': '일본', '亞': '아시아', 'EU': 'EU', '越': '베트남', '中東': '중동', '印': '인도', '아세안': '아세안'}

SCHEMA = """
CREATE TABLE IF NOT EXISTS motie (ym TEXT, item TEXT, usd REAL, yoy REAL, released TEXT, url TEXT, PRIMARY KEY (ym, item));
CREATE TABLE IF NOT EXISTS motie_cc (ym TEXT, item TEXT, place TEXT, usd REAL, yoy REAL, span TEXT, PRIMARY KEY (ym, item, place));
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


def connect(path: Path = TRADE_DB) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=60)
    conn.executescript(SCHEMA)
    return conn


# ------------------------------------------------------------
# 읽기
# ------------------------------------------------------------

def _pct(s: str) -> float:
    s = s.strip()
    neg = s.startswith('△') or s.startswith('-')
    v = float(s.lstrip('△+-'))
    return round(-v / 100 if neg else v / 100, 6)


def _name_re(name: str) -> str:
    return r'\s*'.join(map(re.escape, name))          # PDF 글자 사이 줄바꿈·띄어쓰기 허용 ('생활 용품')


def parse_table(text: str) -> dict:
    """'20대 주요 수출 품목 규모 및 증감률' 표 → {item: [(ym, usd, yoy), …]} (머리의 ’25.10. ‘26.8. … 순서)"""
    t = ' '.join(text.split())
    i = t.find('주요 수출 품목 규모')
    if i < 0:
        return {}
    t = t[i:]
    months = [f'20{y}-{int(m):02d}' for y, m in re.findall(r"[’‘']\s*(\d{2})\.\s*(\d{1,2})\.", t[:300])]
    if len(months) < 2:
        return {}
    out = {}
    pair = r'([\d,]+)\s*\(\s*([△+\-]?[\d.]+)\s*\)'
    for name in ITEMS:
        m = re.search(_name_re(name) + r'\s+((?:' + pair + r'\s*){' + str(len(months)) + '})', t)
        if not m:
            continue
        vals = re.findall(pair, m.group(1))
        out[name] = [(ym, round(float(v.replace(',', '')) * 1e6), _pct(p)) for ym, (v, p) in zip(months, vals)]
    return out


def parse_places(text: str, ym: str) -> dict:
    """품목 설명 '□ (화장품: 57.5%) … * 10.1~25일 수출액/증감률(억달러) : (美) 2.3(+62.7%), …' → {item: [(place, usd, yoy, span)]}"""
    t = ' '.join(text.split())
    out = {}
    for name in ITEMS:
        m = re.search(r'□\s*\(\s*' + _name_re(name) + r'\s*:[^)]*\)(.*?)(?=□|$)', t)
        if not m:
            continue
        d = re.search(r'(\d{1,2})\.\s*1\s*[~∼]\s*(\d{1,2})일\s*수출액\s*/\s*증감률\s*\(억\s*달러\)\s*:\s*(.*?)(?=\*|□|$)', m.group(1))
        if not d or int(d.group(1)) != int(ym[5:7]):
            continue
        rows = [(PLACE.get(p.strip(), p.strip()), round(float(v) * 1e8), _pct(r))
                for p, v, r in re.findall(r'\(([^)]{1,6})\)\s*([\d.]+)\s*\(\s*([△+\-]?[\d.]+)\s*%\s*\)', d.group(3))]
        if rows:
            out[name] = [(p, v, r, f'1~{int(d.group(2))}일') for p, v, r in rows]
    return out


def parse_pdf(data: bytes) -> tuple:
    """보도자료 PDF → (표, 나라). 표가 있는 쪽을 찾아 읽는다"""
    import pymupdf
    doc = pymupdf.open(stream=data, filetype='pdf')
    pages = [p.get_text() for p in doc]
    table = {}
    for t in pages:
        if '주요 수출 품목 규모' in ' '.join(t.split()):
            table = parse_table(t)
            if table:
                break
    ym = max((r[0] for rows in table.values() for r in rows), default=None)
    places = parse_places('\n'.join(pages), ym) if ym else {}
    return table, places


# ------------------------------------------------------------
# 찾기·받기
# ------------------------------------------------------------

def prev_ym(today: date) -> str:
    y, m = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    return f'{y}-{m:02d}'


def find_release(ym: str, session=None) -> tuple:
    """게시판 첫 네 쪽에서 'YYYY년 M월 수출입 동향' 글 → (글 주소, 등록일, PDF 주소). 없으면 (None, None, None)"""
    s = session or requests.Session()
    want = re.compile(rf'{int(ym[:4])}년\s*{int(ym[5:7])}월\s*수출입\s*동향')
    for page in (1, 2, 3, 4):                       # 하루 보도가 열 건 넘는 날도 있어 넉 쪽까지 (맥이 며칠 꺼져 있어도)
        r = s.get(BOARD, params={'pageIndex': page}, headers=UA, timeout=30)
        r.raise_for_status()
        for href, title in re.findall(r'href="(/kor/article/ATCL3f49a5a8c/\d+/view[^"]*)"[^>]*>(.*?)</a>', r.text, re.S):
            t = html.unescape(' '.join(re.sub(r'<[^>]+>', '', title).split()))
            if want.search(t) and 'ICT' not in t and '정보통신' not in t:
                v = s.get(SITE + html.unescape(href), headers=UA, timeout=30)
                v.raise_for_status()
                day = re.search(r'등록일\s*(?:<[^>]+>\s*)*(\d{4}-\d{2}-\d{2})', v.text)
                pdf = next((SITE + html.unescape(a) for a, n in re.findall(r'href="(/attach/down/[^"]+)"[^>]*>(.*?)</a>', v.text, re.S)
                            if '.pdf' in n.lower()), None)
                return SITE + html.unescape(href).split('?')[0], day.group(1) if day else None, pdf
    return None, None, None


def store(conn, table: dict, places: dict, released: str, url: str) -> str:
    for item, rows in table.items():
        for ym, usd, yoy in rows:
            conn.execute('INSERT OR REPLACE INTO motie VALUES (?,?,?,?,?,?)', (ym, item, usd, yoy, released, url))
    ym = max(r[0] for rows in table.values() for r in rows)
    conn.execute('DELETE FROM motie_cc WHERE ym = ?', (ym,))
    for item, rows in places.items():
        for place, usd, yoy, span in rows:
            conn.execute('INSERT OR REPLACE INTO motie_cc VALUES (?,?,?,?,?,?)', (ym, item, place, usd, yoy, span))
    conn.execute("INSERT OR REPLACE INTO meta VALUES ('motie_ym', ?)", (ym,))
    conn.commit()
    return ym


def collect(conn, today: date = None, log=print) -> int:
    """0 = 받았거나 이미 있음, 4 = 아직 안 올라옴, 1 = 실패"""
    today = today or date.today()
    want = prev_ym(today)
    if conn.execute('SELECT 1 FROM motie WHERE ym = ? LIMIT 1', (want,)).fetchone():
        return 0
    try:
        s = requests.Session()
        url, day, pdf = find_release(want, s)
        if not url:
            log(f'산업부 {int(want[5:7])}월 수출입 동향: 아직 안 올라옴')
            return 4 if today.day <= 2 else 1           # 3일이 지나도 없으면 게시판·제목 모양이 바뀐 것 — 실패로 알린다
        if not pdf:
            log(f'산업부 수출입 동향: PDF 첨부를 못 찾음 {url}')
            return 1
        r = s.get(pdf, headers=UA, timeout=60)
        r.raise_for_status()
        table, places = parse_pdf(r.content)
    except (requests.RequestException, RuntimeError, ValueError) as e:
        log(f'산업부 수출입 동향 받기 실패: {e}')
        return 1
    if '화장품' not in table or max(x[0] for x in table['화장품']) != want:
        log(f'산업부 수출입 동향: {want} 품목 표를 못 읽음 (읽은 품목 {list(table)}) — PDF 모양이 바뀌었나 확인')
        return 1
    store(conn, table, places, day or today.isoformat(), url)
    log(f'산업부 수출입 동향: {want} 잠정치 — ' + ', '.join(f'{k} {v[-1][1] / 1e8:,.1f}억$ ({v[-1][2] * 100:+.1f}%)' for k, v in table.items())
        + f' · 나라 {sum(len(v) for v in places.values())}줄')
    return 0


# ------------------------------------------------------------
# 화면·알림
# ------------------------------------------------------------

def final_ym(conn):
    row = conn.execute("SELECT v FROM meta WHERE k = 'complete_ym'").fetchone()
    return row[0] if row else None


def build(conn) -> dict:
    """사이트 consumer.json 'prelim'. 확정치(complete_ym)보다 새 달의 잠정치가 없으면 None"""
    row = conn.execute("SELECT v FROM meta WHERE k = 'motie_ym'").fetchone()
    if not row:
        return None
    ym, fin = row[0], final_ym(conn)
    if fin and fin >= ym:
        return None
    # 같은 달을 다룬 자료가 여럿이면 표지 품목의 출처를 우선한다.
    rel = conn.execute("SELECT released, url FROM motie WHERE ym = ? ORDER BY (item = '화장품') DESC, item LIMIT 1", (ym,)).fetchone()
    if not rel:
        return None
    before = prev_ym(date.fromisoformat(ym + '-01'))
    older = prev_ym(date.fromisoformat(before + '-01'))
    groups = []
    for item, sector in ITEMS.items():
        r = conn.execute('SELECT usd, yoy FROM motie WHERE ym = ? AND item = ? AND released IS ? AND url IS ?',
                         (ym, item, rel[0], rel[1])).fetchone()
        if not r:
            continue
        # 전월 최초 발표와 이번 표의 전월값이 다를 수 있다. 같은 발표의 직전 두 달만 쓴다.
        hist = []
        if rel[0] and rel[1]:
            hist = conn.execute('SELECT ym, usd, yoy FROM motie WHERE item = ? AND ym IN (?, ?) '
                                'AND released = ? AND url = ? ORDER BY ym DESC',
                                (item, before, older, rel[0], rel[1])).fetchall()
        cc = conn.execute('SELECT place, usd, yoy, span FROM motie_cc WHERE ym = ? AND item = ? ORDER BY usd DESC', (ym, item)).fetchall()
        groups.append({'id': item, 'label': item, 'sector': sector, 'hs': [], 'usd': r[0], 'yoy': r[1],
                       'prev': [{'ym': h[0], 'usd': h[1], 'yoy': h[2], 'released': rel[0], 'url': rel[1]} for h in hist],
                       'countries': [{'cc': p, 'n': p, 'usd': u, 'yoy': y} for p, u, y, _ in cc],
                       'span': cc[0][3] if cc else None})
    return {'ym': ym, 'period': 'M', 'label': f'{int(ym[5:7])}월 잠정', 'released': rel[0], 'url': rel[1], 'source': SOURCE,
            'final_ym': fin, 'groups': groups}


def message(p: dict) -> str:
    y, m = p['ym'][:4], int(p['ym'][5:7])
    lines = [f'<b>📦 {y}.{m}월 수출 잠정치</b> <i>(산업부 {p["released"][5:].replace("-", "/")} · 관세청 통관)</i>', '']
    for g in p['groups']:
        cc = ', '.join(f'{c["n"]} {c["usd"] / 1e8:,.1f}억 ({c["yoy"] * 100:+.0f}%)' for c in g['countries'][:3])
        lines.append(f' &gt; {html.escape(g["label"])} {g["usd"] / 1e8:,.1f}억달러 (YoY {g["yoy"] * 100:+.1f}%)'
                     + (f'\n    <i>{g["span"]}: {html.escape(cc)}</i>' if cc else ''))
    lines += ['', '확정치(회사 지역별)는 15일경 · 산업부 품목 기준(MTI)이라 사이트의 HS 묶음과 범위가 다릅니다']
    if p.get('url'):
        lines.append(f'▶ <a href="{html.escape(p["url"])}">보도자료</a>')
    return '\n'.join(lines)


def decomp_pngs(conn, head: str = '') -> list:
    """최근 24개월 월별 분해 차트(export_decomp.py) 칸마다 (PNG, 설명 HTML) — logs/export_decomp_1~4.png"""
    import export_decomp as ED
    return ED.panel_pngs(ED.data(conn), head)


def notify(conn, force: bool = False, log=print) -> int:
    p = build(conn)
    if not p:
        return 0
    done = conn.execute("SELECT v FROM meta WHERE k = 'motie_notified'").fetchone()
    if not force and done and p['ym'] <= done[0]:
        return 0
    text = message(p)
    token, chat, enabled = tg_target()
    if not (enabled and token and chat):
        log(f'잠정치 알림: 보내기가 꺼져 있다. 미리보기:\n{text}')
        return 4
    pngs = []
    try:
        pngs = decomp_pngs(conn, f'📊 {int(p["ym"][5:7])}월 잠정치 · ')
    except Exception as e:                                   # 그림이 안 그려져도 표 글은 보낸다
        log(f'잠정치 알림: 분해 차트를 못 그림 — 글만 보낸다 ({e})')
    try:
        for png, cap in pngs:
            send_photo(png, cap, token, chat)
        send(text, token, chat)
    except (requests.RequestException, RuntimeError, OSError) as e:
        log(f'잠정치 알림 실패: {e}')
        return 1
    conn.execute("INSERT OR REPLACE INTO meta VALUES ('motie_notified', ?)", (p['ym'],))
    conn.commit()
    log(f'잠정치 알림: {p["ym"]} 보냄')
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--pdf')
    ap.add_argument('--notify', action='store_true')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--status', action='store_true')
    a = ap.parse_args()
    conn = connect()
    if a.status:
        for r in conn.execute('SELECT ym, item, usd, yoy, released FROM motie ORDER BY ym DESC, item LIMIT 20'):
            print(r[0], r[1], f'{r[2] / 1e8:,.1f}억$', f'{r[3] * 100:+.1f}%', r[4])
        return 0
    if a.pdf:
        table, places = parse_pdf(Path(a.pdf).read_bytes())
        if not table:
            print('품목 표를 못 읽음')
            return 1
        print('넣은 달', store(conn, table, places, datetime.now().date().isoformat(), ''), '·', {k: len(v) for k, v in places.items()})
        return 0
    if a.notify:
        return notify(conn, a.force)
    return collect(conn)


if __name__ == '__main__':
    sys.exit(main())
