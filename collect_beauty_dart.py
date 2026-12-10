"""
화장품 회사 정기보고서 'II. 사업의 내용' 표 → db/trade.db 의 dart_biz · dart_util 표
docs/cosmetics-plan.md 2.1 — 화장품 구조 탭의 '공급 병목(E)'·'관계 지도(C)' 원천 (2026-12-11 0.5단계)

토픽(표 바로 앞 제목 줄의 낱말로 가른다):
  capa    생산능력·생산실적·가동률 (ODM·용기·브랜드 자가 공장)
  buyer   주요 매출처 (콜마 상위 5: 구다이·애터미·올리브영… → 관계 지도)
  route   판매경로 (펌텍·연우: Sales Partner·ODM 경유 비중)
  channel 판매채널·유통채널별 (에이피알 온라인 비중)
범스보드 펀더(fund.db)는 주석·XBRL 숫자(비용·지역·부문)를 받고, 이 표들은 회사마다 모양이 달라 여기서 따로 받는다.

- 표는 칸 글자 그대로(cols = 머리말, rows = [{label, cells}]) 저장한다 — 화면·검수에서 원문 모양을 보고, 숫자는 쓸 때 읽는다.
  줄 이름 = 숫자 앞의 글 칸을 이어 붙임(품목 · 사업소). 가로·세로 병합(COLSPAN·ROWSPAN)은 펼친다.
- dart_util: capa 표에서 '가동률' 열(콜마·연우 꼴) 또는 '가동률' 줄(펌텍 꼴)을 찾아 (줄, 열, %) 로 뽑는다.
  코스맥스처럼 '가동률 측정 불가'라고 적은 회사는 생산실적 ÷ 생산능력을 화면에서 계산한다(여기선 안 함).
- 대상: consumer_assets.json 의 sector '화장품' 종목. 2025-01 이후 정기보고서(사업·반기·분기) 전부, 한 번 받은 접수번호는 다시 안 받는다.
- 키: DART_API_KEY(범스보드 설정이 읽는 .env), 없으면 KBJ_DART_API_KEY. 없으면 4.
  python3 collect_beauty_dart.py [--status] [--code 161890 ...] [--redo]
"""
import argparse
import io
import json
import os
import re
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

import requests

import dash  # noqa: F401  (범스보드 모듈 경로 — dash.py)
import config
from collect_history import corp_codes
from collect_trade import connect

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / 'consumer_assets.json'
API = 'https://opendart.fss.or.kr/api'
SINCE = '20250101'
TOPICS = {
    'capa': ('생산능력', '생산실적', '가동률', '생산가능수량'),
    'buyer': ('주요매출처', '주요거래처', '매출처'),
    'route': ('판매경로',),
    'channel': ('판매채널', '유통채널별', '채널별매출', '채널별'),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS dart_biz (code TEXT, rcept_no TEXT, period TEXT, topic TEXT, seq INTEGER, title TEXT, unit TEXT,
    cols TEXT, rows TEXT, PRIMARY KEY (rcept_no, seq));
CREATE TABLE IF NOT EXISTS dart_util (code TEXT, rcept_no TEXT, period TEXT, label TEXT, col TEXT, v REAL,
    PRIMARY KEY (rcept_no, label, col));
CREATE TABLE IF NOT EXISTS dart_note (code TEXT, rcept_no TEXT, period TEXT, topic TEXT, seq INTEGER, sentence TEXT, pct REAL,
    PRIMARY KEY (rcept_no, seq));
CREATE TABLE IF NOT EXISTS dart_biz_reports (code TEXT, rcept_no TEXT PRIMARY KEY, report_nm TEXT, period TEXT, n INTEGER, fetched TEXT);
"""
_UNIT = re.compile(r'단위\s*[:：]\s*([^)\]]{1,30})')


def text(html: str) -> str:
    return re.sub(r'\s+', ' ', re.sub(r'&nbsp;|&#160;|&amp;', ' ', re.sub(r'<[^>]+>', ' ', html))).strip()


def num(s: str):
    """'1,020,508' '32.7%' '(1,234)' '△5' → 수. 글·빈칸은 None"""
    t = re.sub(r'[\s,%]', '', s or '')
    if not re.search(r'\d', t):
        return None
    neg = t.startswith(('(', '△', '-', '▲')) and len(t) > 1
    t = re.sub(r'[()△▲\-]', '', t)
    if not re.fullmatch(r'\d+(\.\d+)?', t):
        return None
    return -float(t) if neg else float(t)


def grid(table: str) -> list:
    """<TABLE> → 칸 글자 2차원 목록 (COLSPAN·ROWSPAN 펼침)"""
    out, pend = [], {}
    for tr in re.findall(r'<TR[^>]*>(.*?)</TR>', table, re.S | re.I):
        row, c = [], 0

        def fill():
            nonlocal c
            while c in pend:
                left, t = pend[c]
                row.append(t)
                if left <= 1:
                    del pend[c]
                else:
                    pend[c] = (left - 1, t)
                c += 1
        for m in re.finditer(r'<T([HDUE])([^>]*)>(.*?)</T[HDUE]>', tr, re.S | re.I):
            fill()
            attr = m.group(2)
            cs = re.search(r'COLSPAN="?(\d+)', attr, re.I)
            rs = re.search(r'ROWSPAN="?(\d+)', attr, re.I)
            t = text(m.group(3))
            for _ in range(int(cs.group(1)) if cs else 1):
                row.append(t)
                if rs and int(rs.group(1)) > 1:
                    pend[c] = (int(rs.group(1)) - 1, t)
                c += 1
        fill()
        if any(x for x in row):
            out.append(row)
    return out


def is_value(x: str) -> bool:
    return num(x) is not None or x.strip() in ('-', '－', '–', '―')


def year_like(x: str) -> bool:
    return bool(re.fullmatch(r'(19|20)\d\d\s*(년|년도)?(\s*\d분기)?', x.strip()))


def shape(g: list):
    """칸 표 → (cols, rows). 첫 값 줄 위는 머리말(위아래 이어 붙임), 줄 이름 = 값 시작 칸 앞의 글을 ' · '로"""
    is_data = lambda r: any(is_value(x) and not year_like(x) for x in r[1:])      # noqa: E731
    first = next((i for i, r in enumerate(g) if is_data(r)), None)
    if first is None or first == 0:
        return None
    starts = [next((i for i, x in enumerate(r) if i and is_value(x)), len(r)) for r in g[first:] if is_data(r)]
    vstart = max(set(starts), key=starts.count)
    width = max(len(r) for r in g)
    cols = [' '.join(dict.fromkeys(h[c] for h in g[:first] if c < len(h) and h[c])) for c in range(vstart, width)]
    rows = []
    for r in g[first:]:
        if not is_data(r):
            continue
        label = ' · '.join(dict.fromkeys(x for x in r[:vstart] if x.strip() and not is_value(x)))
        rows.append({'label': label, 'cells': r[vstart:] + [''] * (width - len(r))})
    return (cols, rows) if rows else None


def title_of(lead: str) -> str:
    """표 앞 글에서 마지막 제목 줄('다. 판매경로 [기간] (단위: 천원)')만 — 앞 문단 낱말로 잘못 가르지 않게.
    바로 앞 문장이 '다음과/아래와 같습니다'면 그 문장이 표 설명이라 같이 붙인다(달바 '라. 주요 매출처 … 다음과 같습니다')"""
    parts = re.split(r'((?:니다|있음|없음|함)\s*\.)\s*', lead)
    tail = parts[-1].strip()
    if len(parts) >= 3 and re.search(r'(다음|아래)과\s*같습$', parts[-3].strip()):
        tail = (parts[-3] + parts[-2] + ' ' + tail).strip()
    return tail[-260:]


def topic_of(title: str, head: str):
    """제목에서 가장 뒤에 나온 토픽 낱말('주요 매출처 등 … (2) 판매경로' → route)"""
    flat = re.sub(r'\s+', '', title)
    pos = [(flat.rfind(w), t) for t, ws in TOPICS.items() for w in ws if w in flat]
    if pos:
        return max(pos)[1]
    flat_h = re.sub(r'\s+', '', head)
    if '가동률' in flat_h and ('생산' in flat_h):              # 제목 없이 머리말에만 '평균가동률(%)'
        return 'capa'
    return None


def section(xml: str) -> str:
    a = re.search(r'<TITLE[^>]*>[^<]*사업의\s*내용', xml)
    if not a:
        return ''
    b = re.search(r'<TITLE[^>]*>\s*III\.', xml[a.end():])
    return xml[a.start(): a.end() + b.start()] if b else xml[a.start():]


def tables(xml: str) -> list:
    """사업의 내용 구역 → [{topic, title, unit, cols, rows}]"""
    sec = section(xml)
    out, carry = [], None            # carry = (제목, 단위) — '(단위 : 천개)'만 든 작은 표가 제목과 진짜 표 사이에 끼는 꼴
    for m in re.finditer(r'<TABLE\b.*?</TABLE>', sec, re.S | re.I):
        body = m.group(0)
        prev = sec.rfind('</TABLE>', 0, m.start())
        lead = text(sec[max(prev + 8 if prev >= 0 else 0, m.start() - 600):m.start()])
        g = grid(body)
        if len(g) < 2:
            um = _UNIT.search(text(body))
            own = title_of(lead)
            carry = (own if len(own) >= 6 or not carry else carry[0], um.group(1).strip() if um else None)
            continue
        title = title_of(lead)
        unit = None
        if carry and len(re.sub(r'\s', '', title)) < 6:
            title, unit = carry
        carry = None
        tp = topic_of(title, ' '.join(g[0]) + ' ' + ' '.join(g[1]))
        sh = shape(g)
        if not sh:
            continue
        if not tp and out and out[-1]['cols'] == sh[0] and m.start() - out[-1]['_end'] < 3000:
            tp, title = out[-1]['topic'], f"{out[-1]['title'][-80:]} / {title}"     # '(나) 중국' — 앞 표와 머리말이 같은 이어지는 표
        if not tp:
            continue
        um = _UNIT.search(title)
        out.append({'topic': tp, 'title': title, 'unit': (um.group(1).strip() if um else unit) or '', 'cols': sh[0], 'rows': sh[1],
                    '_end': m.end()})
    for x in out:
        x.pop('_end')
    return out


_PCT = re.compile(r'(?:비중|차지)[^.%]{0,40}?(약\s*)?(\d{1,3}(?:\.\d+)?)\s*%')


def buyer_notes(sec_text: str) -> list:
    """'주요 매출처로는 구다이글로벌, 애터미… 등이 있으며 상위 5개사가 차지하는 비중은 41.2%입니다.' → [(문장, 41.2)].
    '주요 매출처/고객사/거래처' 바로 뒤에 '로는·는·은'이 오고, 회사 이름을 쉼표로 늘어놓고, 비중(%)이나 '등이 있'이 든 문장만. 300자까지"""
    out, seen = [], set()
    sent = r'(?:[^.。]|(?<=\d)\.(?=\d))'
    for m in re.finditer(r'주요\s*(?:매출처|고객사?|거래처)(?:로는|는|은)\s*' + sent + r'{4,300}?니다\s*\.', sec_text):
        s = re.sub(r'\s+', ' ', m.group(0)).strip()
        if ',' not in s or not ('%' in s or re.search(r'등이\s*있', s)) or s in seen:
            continue
        seen.add(s)
        pm = _PCT.search(s)
        out.append((s[:300], float(pm.group(2)) if pm else None))
    return out


def utilization(t: dict) -> list:
    """capa 표 → [(줄, 열, 가동률 %)] — '가동률' 열 또는 '가동률' 줄"""
    out = []
    ci = [i for i, c in enumerate(t['cols']) if '가동률' in c.replace(' ', '')]
    for r in t['rows']:
        if ci:
            for i in ci:
                v = num(r['cells'][i]) if i < len(r['cells']) else None
                if v is not None:
                    out.append((r['label'], t['cols'][i], v))
        elif '가동률' in r['label'].replace(' ', ''):
            for c, x in zip(t['cols'], r['cells']):
                v = num(x)
                if v is not None and 0 <= v <= 300:
                    out.append((r['label'], c, v))
    return out


def period_of(report_nm: str) -> str:
    m = re.search(r'\((\d{4})\.(\d{2})\)', report_nm)
    return f'{m.group(1)}-{m.group(2)}' if m else ''


def dart_key() -> str:
    return os.environ.get('DART_API_KEY') or config._other_key(Path.home() / 'kbj' / '.env', 'KBJ_DART_API_KEY')


def report_xml(session, key: str, rcept_no: str) -> str:
    z = zipfile.ZipFile(io.BytesIO(session.get(f'{API}/document.xml', params={'crtfc_key': key, 'rcept_no': rcept_no},
                                               timeout=120).content))
    raw = max((z.read(n) for n in z.namelist()), key=len)
    for enc in ('utf-8', 'euc-kr', 'cp949'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', 'replace')


def reports(session, key: str, corp: str) -> list:
    r = session.get(f'{API}/list.json', params={'crtfc_key': key, 'corp_code': corp, 'bgn_de': SINCE, 'pblntf_ty': 'A',
                                                 'page_count': 40}, timeout=30).json()
    return [(x['rcept_no'], x['report_nm']) for x in r.get('list', [])
            if re.search(r'(사업|반기|분기)보고서', x['report_nm']) and '첨부' not in x['report_nm']]


def beauty_codes() -> list:
    a = json.loads(ASSETS.read_text(encoding='utf-8'))
    return [(s['code'], s['name']) for s in a['stocks'] if s.get('sector') == '화장품']


def save(conn, code: str, rcept_no: str, report_nm: str, tbs: list, notes: list = ()):
    p = period_of(report_nm)
    conn.execute('DELETE FROM dart_note WHERE rcept_no = ?', (rcept_no,))
    conn.executemany('INSERT INTO dart_note VALUES (?,?,?,?,?,?,?)', [(code, rcept_no, p, 'buyer', i, s, v) for i, (s, v) in enumerate(notes)])
    conn.execute('DELETE FROM dart_biz WHERE rcept_no = ?', (rcept_no,))
    conn.execute('DELETE FROM dart_util WHERE rcept_no = ?', (rcept_no,))
    for i, t in enumerate(tbs):
        conn.execute('INSERT INTO dart_biz VALUES (?,?,?,?,?,?,?,?,?)', (code, rcept_no, p, t['topic'], i, t['title'], t['unit'],
                     json.dumps(t['cols'], ensure_ascii=False), json.dumps(t['rows'], ensure_ascii=False)))
        if t['topic'] == 'capa':
            conn.executemany('INSERT OR REPLACE INTO dart_util VALUES (?,?,?,?,?,?)',
                             [(code, rcept_no, p, lb, c, v) for lb, c, v in utilization(t)])
    conn.execute('INSERT OR REPLACE INTO dart_biz_reports VALUES (?,?,?,?,?,?)',
                 (code, rcept_no, report_nm, p, len(tbs), datetime.now().isoformat(timespec='seconds')))
    conn.commit()


def collect(conn, codes: list = None, redo: bool = False, log=print) -> int:
    conn.executescript(SCHEMA)
    key = dart_key()
    if not key:
        log('DART 키 없음 — 건너뜀')
        return 4
    s = requests.Session()
    try:
        cmap = corp_codes(s, key)
    except (requests.RequestException, ValueError) as e:
        log(f'DART 회사 코드 실패: {e}')
        return 1
    done = {r[0] for r in conn.execute('SELECT rcept_no FROM dart_biz_reports')}
    fail = new = 0
    for code, name in codes or beauty_codes():
        corp = cmap.get(code)
        if not corp:
            log(f'  {name}({code}): DART 회사 코드 없음')
            continue
        try:
            todo = [(r, n) for r, n in reports(s, key, corp) if redo or r not in done]
            for rno, nm in todo:
                xml = report_xml(s, key, rno)
                tbs, notes = tables(xml), buyer_notes(text(section(xml)))
                save(conn, code, rno, nm, tbs, notes)
                new += 1
                log(f'  {name} {nm}: 표 {len(tbs)} ({", ".join(sorted({t["topic"] for t in tbs})) or "없음"}) · 매출처 문장 {len(notes)}')
                time.sleep(0.5)
        except (requests.RequestException, ValueError, zipfile.BadZipFile, KeyError) as e:
            fail += 1
            log(f'  실패 {name}({code}): {str(e)[:120]}')
        time.sleep(0.2)
    log(f'DART 사업의 내용: 새 보고서 {new}건, 실패 {fail}')
    return 1 if fail else 0


def status(conn):
    conn.executescript(SCHEMA)
    for code, p, n in conn.execute('SELECT code, MAX(period), COUNT(*) FROM dart_biz_reports GROUP BY code ORDER BY code'):
        tp = dict(conn.execute('SELECT topic, COUNT(*) FROM dart_biz WHERE code = ? AND period = ? GROUP BY topic', (code, p)).fetchall())
        ut = conn.execute('SELECT label, col, v FROM dart_util WHERE code = ? AND period = ? LIMIT 2', (code, p)).fetchall()
        print(f'{code} 보고서 {n} · 최신 {p} · {tp} · 가동률 {ut}')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--status', action='store_true')
    ap.add_argument('--redo', action='store_true')
    ap.add_argument('--code', nargs='*')
    a = ap.parse_args()
    conn = connect()
    if a.status:
        status(conn)
        return 0
    codes = None
    if a.code:
        names = dict(beauty_codes())
        codes = [(c, names.get(c, c)) for c in a.code]
    return collect(conn, codes, a.redo)


if __name__ == '__main__':
    sys.exit(main())
