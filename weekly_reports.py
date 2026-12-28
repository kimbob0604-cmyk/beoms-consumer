"""증권사 화장품 위클리 — 목록 수집 → PDF 저장 → MinerU 파싱 → 한 건씩 묶음 (public/data/weekly.json).

  python3.14 weekly_reports.py              # 목록 → 내려받기 → 파싱 → 묶음 (한 달 치)
  python3.14 weekly_reports.py list         # 목록만 (내려받지 않는다)
  python3.14 weekly_reports.py digest       # 이미 파싱한 것만 다시 묶는다
종료 코드 0 = 묶음 새로 씀, 1 = 목록을 못 받아 지난 목록으로 묶음만 유지

원천 (2026-12-29 확인, 둘 다 로그인 없이 열리는 목록)
- 알파스퀘어 시장이슈 산업 리포트 목록: 업종 꼬리표('화장품')와 PDF 주소가 같이 온다. 한 번에 20건, offset 으로 넘긴다.
  하나증권 Weekly Retail-Cos. Letter, SK증권 Weekly Amazon Beauty Check, 신한, 키움, 교보, 대신이 여기 있다.
- 한경컨센서스 산업 리포트 목록: 상상인증권 뷰티인사이트, 메리츠증권처럼 위 목록에 없는 곳을 채운다.
네이버 증권 리서치는 자동 접근이 막혀 쓰지 않는다.

묶음 한 건 = 머리(날짜, 증권사, 시리즈, 쪽수, 원문 주소) + 원문 발췌(밑줄 친 문장 먼저, 쪽 번호) + 숫자(이름, 기준, 값, 쪽)
+ 그래프(제목, 자료 줄, 쪽, 잘라낸 그림) + 언급한 판정표 회사.
리포트는 재배포가 금지된 저작물이다. 그림과 발췌는 이 컴퓨터의 public/data/ 에만 두고 publish.py 목록에 넣지 않는다.
발췌는 건당 3문장, 문장당 160자까지만 쓴다.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WK = ROOT / 'weekly'                         # 내려받은 PDF 와 파싱 결과 (gitignore)
OUT = ROOT / 'public' / 'data' / 'weekly.json'
IMG = ROOT / 'public' / 'data' / 'weekly'    # 잘라낸 그래프 (이 컴퓨터에서만)
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36'
DAYS = 31
QUOTES, QUOTE_LEN, NUMS, CHARTS = 3, 160, 8, 4

ALPHA = 'https://api.alphasquare.co.kr/data/v2/issue/market?issue_type=industry&limit=20&offset='
HANK = 'https://consensus.hankyung.com/analysis/list?skinType=industry&sdate={s}&edate={e}&search_text={q}&now_page={p}'
HANK_PDF = 'https://consensus.hankyung.com/analysis/downpdf?report_idx='
HANK_WORDS = ('화장품', '뷰티', 'Beauty')
# 원문을 자기 누리집에서 로그인한 사람에게만 여는 증권사. 목록 원천에는 PDF 대신 누리집 화면이 저장돼 있다(2026-12-29 확인).
# 한경컨센서스에도 올라오지 않는다. 로그인을 돌아가지 않고, 제목과 날짜만 싣고 열람할 곳을 적는다.
# 사용자가 직접 받은 PDF 를 weekly/pdf/<id>/report.pdf 에 두면 다음 실행 때 다른 리포트와 똑같이 읽는다.
GATED = {'신한투자증권': ('https://www.shinhansec.com/siw/insights/research/list/view-popup.do', '신한투자증권 누리집에서 로그인 뒤 열람')}

BEAUTY = re.compile(r'화장품|뷰티|beauty|cosmetic|Retail-Cos|미용기기', re.I)
WEEKLY = re.compile(r'weekly|위클리|주간|\d+월\s*\d주|인사이트\s*\(', re.I)
# 제목이 매주 바뀌어도 같은 시리즈로 묶는다: (증권사, 제목 패턴, 시리즈 이름)
SERIES = [('하나증권', r'Weekly Retail-Cos', 'Weekly Retail-Cos. Letter'),
          ('SK증권', r'Weekly Amazon Beauty Check', 'Weekly Amazon Beauty Check'),
          ('상상인증권', r'뷰티인사이트', '뷰티인사이트')]


# ---------- 목록 ----------
def curl(url: str, head: bool = False) -> bytes:
    return subprocess.run(['curl', '-s', '-m', '40', '-L', '-A', UA] + (['-I'] if head else []) + [url], capture_output=True).stdout


def is_beauty(cat: str, title: str) -> bool:
    return cat == '화장품' or bool(BEAUTY.search(title or ''))


def series_of(broker: str, title: str) -> tuple[str | None, str]:
    """(시리즈 이름, 'weekly' | 'note'). 시리즈 표에 없으면 제목에 주간 표시가 있는지만 본다."""
    for b, pat, name in SERIES:
        if b == broker and re.search(pat, title, re.I):
            return name, 'weekly'
    return None, ('weekly' if WEEKLY.search(title) else 'note')


def norm(title: str) -> str:
    return re.sub(r'[\s\[\]().,:;!?\-~·\'"‘’“”]+', '', title).lower()


def rid(day: str, broker: str, title: str) -> str:
    """파일 이름으로 쓸 수 있는, 다시 만들어도 같은 이름."""
    return f"{day.replace('-', '')}-{hashlib.sha1((broker + '|' + norm(title)).encode()).hexdigest()[:10]}"


def from_alpha(rows: list[dict]) -> list[dict]:
    return [{'date': r['dt'][:10], 'broker': r.get('source', ''), 'title': (r.get('title') or '').strip(), 'url': r.get('link', ''),
             'cat': r.get('category', ''), 'from': '알파스퀘어'} for r in rows if r.get('link')]


def from_hankyung(page: str) -> list[dict]:
    out = []
    for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', page, re.S):
        tds = re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S)
        m = re.search(r'downpdf\?report_idx=(\d+)', tr)
        if len(tds) < 5 or not m:
            continue
        text = [re.sub(r'\s+', ' ', html.unescape(re.sub(r'<.*?>', ' ', x))).strip() for x in tds]
        a = re.search(r'<a[^>]*>(.*?)</a>', tds[1], re.S)
        title = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<.*?>', ' ', a.group(1)))).strip() if a else text[1]
        broker = next((x for x in reversed(text) if x.endswith('증권') or x.endswith('투자') or x.endswith('리서치')), '')
        cat = m2.group(1) if (m2 := re.match(r'\[(.+?)\]', title)) else ''
        out.append({'date': text[0], 'broker': broker, 'title': title, 'url': HANK_PDF + m.group(1), 'cat': cat, 'from': '한경컨센서스'})
    return out


def merge(rows: list[dict], since: str) -> list[dict]:
    """화장품 리포트만. 같은 (증권사, 제목)이 같은 날짜로 또 오면 버린다. 날짜가 달라도 다른 원천에서 온 단발 자료면 같은 글로 본다
    (원천마다 올린 날이 다르다). 제목이 매주 같은 시리즈는 날짜가 다르면 다른 호다. 최신순."""
    seen, out = {}, []
    for r in rows:
        if r['date'] < since or not is_beauty(r['cat'], r['title']) or not r['broker']:
            continue
        key = (r['broker'], norm(re.sub(r'^\[.+?\]\s*', '', r['title'])))
        name, kind = series_of(r['broker'], r['title'])
        if any(d == r['date'] or (kind == 'note' and src != r['from']) for d, src in seen.get(key, [])):
            continue
        seen.setdefault(key, []).append((r['date'], r['from']))
        out.append({**r, 'id': rid(r['date'], *key), 'series': name, 'kind': kind})
    return sorted(out, key=lambda r: (r['date'], r['broker']), reverse=True)


def listing(since: str, until: str) -> list[dict]:
    rows, off = [], 0
    while off < 4000:                                         # 알파스퀘어: 한 달이면 400건 남짓
        try:
            page = json.loads(curl(ALPHA + str(off)))
        except ValueError:
            break
        if not isinstance(page, list) or not page:
            break
        rows += from_alpha(page)
        off += 20
        if page[-1]['dt'][:10] < since:
            break
        time.sleep(0.25)
    if not rows:
        print('weekly: 알파스퀘어 목록을 받지 못했다', file=sys.stderr)
    for word in HANK_WORDS:
        for p in range(1, 6):
            raw = curl(HANK.format(s=since, e=until, q=urllib.parse.quote(word), p=p))
            got = from_hankyung(raw.decode('utf-8', 'ignore'))
            rows += got
            if len(got) < 20:
                break
    return merge(rows, since)


# ---------- 내려받기, 파싱 ----------
def download(r: dict) -> bool:
    """PDF 를 건마다 따로 둔 빈 폴더에 받는다. 이미 있으면 그대로 둔다."""
    path = WK / 'pdf' / r['id'] / 'report.pdf'
    if path.exists() and path.stat().st_size > 1000:
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['curl', '-s', '-m', '120', '-L', '-A', UA, '-o', str(path), r['url']], check=False)
    ok = path.exists() and path.read_bytes()[:4] == b'%PDF'
    if not ok:
        path.unlink(missing_ok=True)
    return ok


def parse(ids: list[str]) -> None:
    """아직 파싱하지 않은 PDF 를 MinerU 로 한 번에 돌린다 (모델을 한 번만 올리려고).

    글자 그대로 읽은 결과는 weekly/parsed/<id>.zip. 글꼴 정보가 빠져 본문이나 그래프 제목이 깨진 문서는
    문자 인식으로 한 번 더 읽어 weekly/parsed_ocr/<id>.zip 에 둔다. 묶을 때 둘을 골라 쓴다(digest).
    """
    todo = [i for i in ids if (WK / 'pdf' / i / 'report.pdf').exists()
            and not (WK / 'parsed' / f'{i}.zip').exists() and not (WK / 'parsed_ocr' / f'{i}.zip').exists()]
    if not todo:
        return
    tool = shutil.which('mineru-kit')
    if not tool:
        print('weekly: mineru-kit 이 없어 파싱을 건너뛴다', file=sys.stderr)
        return
    stage = WK / 'stage'
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    for i in todo:
        shutil.copy2(WK / 'pdf' / i / 'report.pdf', stage / f'{i}.pdf')
    (WK / 'parsed').mkdir(exist_ok=True)
    subprocess.run([tool, 'parse', str(stage), '-f', 'zip', '-o', str(WK / 'parsed')], check=False, capture_output=True)
    again = []
    for i in todo:
        z = WK / 'parsed' / f'{i}.zip'
        if z.exists() and (body_garbled(read_blocks(z)[0]) or caption_garbled(read_blocks(z)[0])):
            again.append(i)
    for f in stage.glob('*.pdf'):
        if f.stem not in again:
            f.unlink()
    if again:
        (WK / 'parsed_ocr').mkdir(exist_ok=True)
        subprocess.run([tool, 'parse', str(stage), '-f', 'zip', '--ocr-mode', 'ocr', '-o', str(WK / 'parsed_ocr')], check=False, capture_output=True)
    shutil.rmtree(stage, ignore_errors=True)


def read_blocks(z: Path) -> tuple[list[dict], dict]:
    with zipfile.ZipFile(z) as zf:
        doc = json.loads(zf.read('structured_content.json'))
    return [{**b, 'page': p['page_idx'] + 1} for p in doc['pages'] for b in p['blocks']], doc


# ---------- 묶음 ----------
NOISE = re.compile(r'Compliance|당사는|동 자료|본 조사분석자료|본 자료는|본 자료의|투자의견|투자등급|금융투자분석사|무단|저작권|이해관계|준법감시|배포될 수 없|^\s*자료\s*:|@|페이지 참고')
UNDER = re.compile(r'<u>(.*?)</u>', re.S)
ENDS = re.compile(r'(?:다|요|음|임|함|됨|듯)[.]?$')
HEADING = re.compile(r'^(?:\d+[).]|[IVX]+[.]|[▣■□▶▷●◆#]|도표|그림|표\s?\d)')
TAIL = re.compile(r'(?:으로|로|에도|에서|에는|에서는|으로는|로는|은|는|이|가|도|과|와|및|봐도|보면|인)$')
VALUE = re.compile(r'^[\d,.]+\s*(?:만|억|조|천|백|십억|달러|원|명|개|배|%|pt|년|월|분기)')
PAIR = re.compile(r'([가-힣A-Za-z0-9][가-힣A-Za-z0-9·/&\-\~ ]{0,26}?)\s*\(\s*(?:[^()]{0,24}?[,;]\s*)?(YoY|QoQ|MoM|전년비|전분기비|전월비|전년 대비|전분기 대비|전월 대비)\s*([+\-−–]?\s?\d[\d,.]*\s?%p?)')
LEAD = re.compile(r'([가-힣A-Za-z0-9][가-힣A-Za-z0-9·/&\-\~ ]{1,26}?)(?:은|는|이|가)\s+(YoY|QoQ|MoM)\s*([+\-−–]?\s?\d[\d,.]*\s?%p?)')
POINT = re.compile(r'([A-Za-z가-힣][A-Za-z가-힣0-9 .&\']{1,24}?)\s*([\d,]{2,7})\s*p?t\s*\(\s*([+\-−–]\s?[\d,]+)\s*pt\s*\)')
BASIS = {'전년비': 'YoY', '전년 대비': 'YoY', '전분기비': 'QoQ', '전분기 대비': 'QoQ', '전월비': 'MoM', '전월 대비': 'MoM'}
WHO = [re.compile(r'Analyst\s*[:|]?\s*([가-힣]{2,4})'), re.compile(r'([가-힣]{2,4})\s*(?:수석연구위원|연구위원|선임연구원|책임연구원|연구원|애널리스트)'),
       re.compile(r'([가-힣]{2,4})\s+[\w.]+\s?@[\w.]+')]
CHART_WORDS = ('수출', '화장품', '아마존', 'Amazon', 'BSR', '순위', '랭킹', '미국', '일본', '중국', '유럽', '매출', '점유율', '틱톡', '올리브영', '뷰티')
CHART_OFF = ('유통', '백화점', '편의점', '면세', '음식료', '의류', '코스피')


def plain(s: str) -> str:
    s = re.sub(r'<[^>]+>', ' ', s.replace('\\~', '~').replace('\\', '').replace('**', ''))
    return re.sub(r'\s+', ' ', s).strip()


def sentences(s: str) -> list[str]:
    return [x.strip() for x in re.split(r'(?<=[다요음임함됨][.])\s+|(?<=[.!?])\s+(?=[가-힣A-Z0-9])', s) if x.strip()]


def respace(sentence: str, truth: str) -> str:
    """파서는 줄을 이을 때 빈칸을 넣어 낱말이 갈라진다('화 장품'). 원본 줄 정보로 만든 글(truth)에서 같은 글자열을 찾아 띄어쓰기를 되살린다."""
    want = re.sub(r'\s+', '', sentence)
    if not want or not truth:
        return sentence
    keep = [i for i, ch in enumerate(truth) if not ch.isspace()]
    at = ''.join(truth[i] for i in keep).find(want)
    if at < 0:
        return sentence
    return re.sub(r'\s+', ' ', truth[keep[at]:keep[at + len(want) - 1] + 1]).strip()


def clip(s: str, n: int = QUOTE_LEN) -> str:
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def body_garbled(blocks: list[dict]) -> bool:
    """글꼴 정보가 빠진 PDF 는 한글이 한자나 기호로 나온다. 본문이 그러면 문자 인식 결과를 쓴다."""
    return len(re.findall(r'[\u4e00-\u9fff]', ' '.join(b.get('content', '') for b in blocks))) >= 20


def caption_garbled(blocks: list[dict]) -> bool:
    """본문은 멀쩡한데 그래프 제목만 깨지는 문서가 있다(제목이 다른 글꼴). 그러면 그래프만 문자 인식 결과에서 가져온다."""
    caps = [plain(' '.join(c.get('content', '') for c in b.get('captions') or [])) for b in blocks if b['type'] == 'chart']
    bad = sum(1 for c in caps if len(re.findall(r'[가-힣A-Za-z]', c)) < 4)
    return len(caps) >= 3 and bad / len(caps) >= 0.3


def body_blocks(blocks: list[dict]) -> list[dict]:
    return [b for b in blocks if b['type'] == 'text' and not NOISE.search(b['content'])]


def quotes(blocks: list[dict], truth=lambda b: '') -> list[dict]:
    """밑줄 친 문장을 먼저, 모자라면 문단의 첫 문장, 그래도 없으면 글머리 줄. 앞쪽(3쪽까지)을 먼저 쓴다. 건당 QUOTES 문장."""
    marked, lead, bullet = [], [], []
    last = max((b['page'] for b in blocks), default=1)
    for b in body_blocks(blocks):
        if last >= 4 and b['page'] == last:                              # 마지막 쪽은 대개 작성 방법이나 고지다
            continue
        fix = lambda x: clip(respace(x, truth(b)))
        for u in UNDER.findall(b['content']):
            marked += [{'t': fix(x), 'p': b['page'], 'u': True} for x in sentences(plain(u))[:1] if len(x) >= 25 and ENDS.search(x)]
        raw = b['content'].strip()
        first = sentences(plain(raw))[:1]
        if not first or raw.startswith('**') or HEADING.match(first[0]):
            continue
        if len(first[0]) >= 30 and ENDS.search(first[0]):
            lead.append({'t': fix(first[0]), 'p': b['page'], 'u': False})
        elif len(first[0]) >= 30 and raw.lstrip('\\').startswith('-'):
            bullet.append({'t': fix(first[0].lstrip('- ')), 'p': b['page'], 'u': False})
    out, seen = [], set()
    ranked = [(q['p'] > 3, rank, q['p'], i, q) for rank, group in enumerate((marked, lead, bullet)) for i, q in enumerate(group)]
    for *_, q in sorted(ranked, key=lambda x: x[:4]):               # 앞쪽 3쪽 안의 것이 먼저, 그 안에서 밑줄 > 문단 첫 문장 > 글머리 줄
        if q['t'][:30] not in seen and len(out) < QUOTES:
            seen.add(q['t'][:30])
            out.append(q)
    return sorted(out, key=lambda q: q['p'])


def label_of(raw: str) -> str | None:
    """숫자 앞의 이름을 다듬는다: '증가액 상위 5개국은 미국' → '미국', '과 북미' → '북미'. 이름이 아니라 값이면 버린다."""
    words = re.sub(r'^.*[,;]\s*', '', raw.strip()).split()
    while words and VALUE.match(words[-1]):                           # '방한 아시아인 151만명' → '방한 아시아인'
        words.pop()
    words = words[-4:]
    while len(words) > 1 and ((len(words[0]) == 1 and not words[0].isdigit()) or TAIL.search(words[0])):
        words.pop(0)                                                  # 앞 절의 끝말('…로', '…에도', '…은')을 떼어 낸다
    s = re.sub(r'(?<=[가-힣]{2})(?:은|는)$', '', ' '.join(words).strip(' -~'))
    if len(s) < 2 or not re.search(r'[가-힣A-Za-z]', s) or VALUE.match(s) or re.search(r'(?:이다|한다|했다|된다)$', s) or (len(words) == 1 and TAIL.search(s) and len(s) <= 2):
        return None
    return s


def numbers(blocks: list[dict], truth=lambda b: '') -> list[dict]:
    """'유럽(YoY +97%)', '10~11월 수출은 YoY +54%', 'medicube 1033pt(+227pt)' 꼴에서 이름, 기준, 값을 뽑는다."""
    out, seen = [], set()
    for b in body_blocks(blocks):
        for sent in sentences(plain(b['content'])):
            text = respace(sent, truth(b))
            hits = [(m.start(), m.group(1), BASIS.get(m.group(2), m.group(2)), re.sub(r'\s', '', m.group(3))) for m in list(LEAD.finditer(text)) + list(PAIR.finditer(text))]
            hits += [(m.start(), m.group(1), '전주 대비', f"{m.group(2)}pt ({re.sub(r'\s', '', m.group(3))})") for m in POINT.finditer(text)]
            for at, raw, basis, value in sorted(hits):
                label, value = label_of(re.sub(r'^#\d+\s*', '', raw)), value.replace('−', '-').replace('–', '-')
                if value[0].isdigit() and basis in ('YoY', 'QoQ', 'MoM'):
                    value = '+' + value                                  # 'YoY 53%' 처럼 부호 없이 쓰는 곳
                if not label or (label, value) in seen:
                    continue
                seen.add((label, value))
                out.append({'l': label, 'b': basis, 'v': value, 'p': b['page']})
    return out[:NUMS]


def charts(blocks: list[dict]) -> list[dict]:
    """제목이 붙은 그래프만. 화장품 낱말이 든 제목을 앞에 두고 CHARTS 장까지."""
    got = []
    for b in blocks:
        if b['type'] != 'chart' or not b.get('image_source'):
            continue
        cap = re.sub(r'^(?:도표|그림)\s*\d+[.:]?\s*', '', plain(' '.join(c.get('content', '') for c in b.get('captions') or [])))
        if len(re.findall(r'[가-힣A-Za-z]', cap)) < 4:
            continue
        note = plain(' '.join(c.get('content', '') for c in b.get('footnotes') or []))
        got.append({'cap': cap, 'note': clip(note, 120), 'p': b['page'], 'src': b['image_source'],
                    'score': sum(w in cap for w in CHART_WORDS) - 2 * sum(w in cap for w in CHART_OFF)})
    got.sort(key=lambda c: (-c['score'], c['p']))
    return sorted(got[:CHARTS], key=lambda c: c['p'])


def analyst(blocks: list[dict]) -> str | None:
    head = ' '.join(plain(b['content']) for b in blocks if b['page'] <= 2 and b['type'] in ('text', 'header', 'doc_title', 'paragraph_title', 'footer', 'table'))
    for pat in WHO:
        if m := pat.search(head):
            return m.group(1)
    return None


def mentions(text: str, firms: list[dict]) -> list[dict]:
    out = [{'c': f['c'], 'n': f['n'], 'k': text.count(f['n'])} for f in firms if len(f['n']) >= 2 and f['n'] in text]
    return sorted(out, key=lambda x: -x['k'])[:6]


def truth_of(pdf: Path):
    """원본 PDF 의 줄 정보로 띄어쓰기가 맞는 글을 돌려주는 함수. PyMuPDF 가 없으면 빈 글."""
    try:
        import pymupdf
    except ImportError:
        return lambda b: ''
    doc = pymupdf.open(pdf)

    def get(b: dict) -> str:
        pg = doc[b['page'] - 1]
        x0, y0, x1, y1 = b['bbox']
        box = pymupdf.Rect(x0 * pg.rect.width - 2, y0 * pg.rect.height - 2, x1 * pg.rect.width + 2, y1 * pg.rect.height + 2)
        lines = [''.join(s['text'] for s in ln['spans']) for blk in pg.get_text('dict', clip=box)['blocks'] for ln in blk.get('lines', [])]
        return ''.join(lines)                                 # 줄 끝에 빈칸이 있으면 띄어 쓴 것이고, 없으면 낱말 중간이다
    return get


def digest(r: dict, firms: list[dict]) -> dict:
    """리포트 한 건의 묶음. 파싱 결과가 없으면 머리만.

    글은 글자 그대로 읽은 결과에서(밑줄 친 문장이 남아 있고 오자가 없다), 본문이 깨진 문서만 문자 인식 결과에서 가져온다.
    그래프는 문자 인식 결과가 있으면 거기서 가져온다(제목이 온전하다).
    """
    card = {k: r[k] for k in ('id', 'date', 'broker', 'title', 'url', 'series', 'kind', 'from')}
    day = date.fromisoformat(r['date'])
    card['week'] = (day - timedelta(days=day.weekday())).isoformat()
    txt, ocr = WK / 'parsed' / f"{r['id']}.zip", WK / 'parsed_ocr' / f"{r['id']}.zip"
    if not txt.exists() and not ocr.exists():
        if r['broker'] in GATED and not (WK / 'pdf' / r['id'] / 'report.pdf').exists():
            card['url'], card['gate'] = GATED[r['broker']]
        return {**card, 'parsed': False}
    blocks, doc = read_blocks(txt) if txt.exists() else ([], {})
    by_ocr = not blocks or (ocr.exists() and body_garbled(blocks))
    if by_ocr:
        blocks, doc = read_blocks(ocr)
    pic_zip = ocr if ocr.exists() else txt
    pic_blocks = read_blocks(pic_zip)[0]
    pics = charts(pic_blocks)
    shutil.rmtree(IMG / r['id'], ignore_errors=True)
    with zipfile.ZipFile(pic_zip) as zf:
        for i, c in enumerate(pics):
            (IMG / r['id']).mkdir(parents=True, exist_ok=True)
            name = f"{i + 1}{Path(c['src']).suffix}"
            (IMG / r['id'] / name).write_bytes(zf.read(c['src']))
            c['img'] = f"data/weekly/{r['id']}/{name}"
    body = ' '.join(plain(b['content']) for b in blocks if b['type'] in ('text', 'paragraph_title', 'doc_title'))
    truth = (lambda b: '') if by_ocr else truth_of(WK / 'pdf' / r['id'] / 'report.pdf')
    return {**card, 'parsed': True, 'pages': doc['metadata']['document'].get('page_count'), 'analyst': analyst(blocks) or analyst(pic_blocks),
            'quotes': quotes(blocks, truth), 'nums': numbers(blocks, truth), 'ocr': by_ocr,
            'charts': [{k: c[k] for k in ('cap', 'note', 'p', 'img')} for c in pics],
            'tables': sum(b['type'] == 'table' for b in blocks), 'firms': mentions(body, firms)}


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else 'all'
    until = date.today()
    since = (until - timedelta(days=DAYS)).isoformat()
    index, lost = WK / 'index.json', False
    if mode == 'digest' and index.exists():
        rows = json.loads(index.read_text(encoding='utf-8'))
    else:
        rows = listing(since, until.isoformat())
        if not rows and index.exists():                       # 목록을 못 받은 날은 지난 목록으로 묶음만 유지한다
            print('weekly: 목록을 받지 못해 지난 목록을 그대로 쓴다', file=sys.stderr)
            rows, mode, lost = json.loads(index.read_text(encoding='utf-8')), 'digest', True
        else:
            WK.mkdir(exist_ok=True)
            index.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    if mode == 'list':
        for r in rows:
            print(r['date'], r['broker'], r['kind'], r['title'], sep=' | ')
        return 0
    if mode == 'all':
        failed = [r['title'] for r in rows if not download(r)]
        if failed:
            print('weekly: 받지 못한 PDF', failed, file=sys.stderr)
        parse([r['id'] for r in rows])
    try:
        firms = [{'c': f['c'], 'n': f['n']} for f in json.loads((ROOT / 'public' / 'data' / 'beauty.json').read_text(encoding='utf-8'))['firms']]
    except (OSError, ValueError, KeyError):
        firms = []
    cards = [digest(r, firms) for r in rows]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({'built_at': datetime.now().astimezone().isoformat(timespec='seconds'), 'since': since,
                               'sources': ['알파스퀘어 시장이슈 산업 리포트', '한경컨센서스 산업 리포트'], 'reports': cards},
                              ensure_ascii=False), encoding='utf-8')
    print(f"weekly: {len(cards)}건, 파싱 {sum(c['parsed'] for c in cards)}건, 주간 {sum(c['kind'] == 'weekly' for c in cards)}건")
    return 1 if lost else 0


if __name__ == '__main__':
    sys.exit(main())
