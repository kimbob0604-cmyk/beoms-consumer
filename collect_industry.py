"""
업계 화면 자료 → public/data/industry.json  (2026-12-29)

숫자 시황이 아니라 산업이 돌아가는 구조와 요즘 흐름을 싣는다. 네 묶음이다.

- primer  산업 읽는 법. industry_notes.json(사람이 조사해 정리한 글, 요점마다 출처 번호)을 그대로 싣는다.
- looks   요즘 화장법. trend_notes.json 의 looks(조사해 정리한 목록)에 검색 관심도(최근 12개월, 주간)를 붙인다.
          한국에서 뜨는 것은 네이버 데이터랩(공식 API, 한국어 낱말), 그 밖에는 구글 트렌드(영어, 일본어 낱말)로 받는다.
          구글에는 한국어 화장법 낱말의 검색량이 거의 잡히지 않는다(2026-12-29 확인).
          값은 그 낱말의 12개월 최고점을 100 으로 본 상대 지수다. 판매량이 아니고, 낱말끼리 크기를 견줄 수 없다.
          구글이 요청이 몰리면 막으므로(HTTP 429) 하루에 LOOKS_PER_RUN 개까지만, 받은 지 6일 넘은 것부터 받는다.
          못 받은 낱말은 지난 값을 그대로 둔다.
- tiktok  틱톡 흐름. trend_notes.json 의 tiktok(정리한 목록)과, 순위 수집이 날마다 받는 해시태그(rankings.json 의 tiktok_us)를 같이 싣는다.
- press   매체 새 글. trend_notes.json 의 media 가운데 feed(RSS 주소)가 있는 매체의 새 글 제목과 링크. 최근 PRESS_DAYS 일.
          뷰티 전문이 아닌 매체(only_beauty 가 false)는 제목이나 분류에 뷰티 낱말이 있는 글만 싣는다. 본문은 받지 않는다.
          인스타그램과 틱톡 앱 화면은 로그인이 필요해 읽지 않는다. 매거진은 누리집의 공개 RSS 로 대신한다.

  python3 collect_industry.py            # 매체 새 글은 매번, 검색 관심도는 오래된 것 몇 개만
  python3 collect_industry.py --no-web   # 받지 않고 정리한 글만 다시 묶는다
"""

import html
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

import collect_trends as ct

ROOT = Path(__file__).resolve().parent
NOTES, TREND = ROOT / 'industry_notes.json', ROOT / 'trend_notes.json'
DATA = ROOT / 'public' / 'data'
OUT = DATA / 'industry.json'
UA = ct.UA
KST = timezone(timedelta(hours=9))
PRESS_DAYS, PRESS_PER_SOURCE, PRESS_MAX = 14, 6, 90
LOOKS_PER_RUN, LOOK_STALE_DAYS, LOOK_TIME, LOOK_PAUSE = 6, 6, 'today 12-m', 6.0
BEAUTY = re.compile(r'뷰티|화장|메이크업|스킨케어|립|블러셔|쿠션|파운데이션|선크림|세럼|앰플|향수|헤어|네일|피부|beauty|makeup|skincare|skin care|lipstick|blush|'
                    r'foundation|sunscreen|serum|fragrance|perfume|hair|nail|cosmetic', re.I)
GEO_NAME = {'KR': '한국', 'US': '미국', 'JP': '일본'}


def now() -> datetime:
    return datetime.now(KST)


def load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


# ---------- 매체 새 글 ----------
def clean(text: str) -> str:
    text = re.sub(r'<!\[CDATA\[(.*?)\]\]>', r'\1', text or '', flags=re.S)
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', html.unescape(text)))).strip()


def when(text: str):
    """RSS 의 pubDate(RFC 822)와 Atom 의 updated(ISO 8601) 둘 다 읽는다. 못 읽으면 None."""
    text = clean(text)
    if not text:
        return None
    try:
        d = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(text.replace('Z', '+00:00'))
        except ValueError:
            return None
    return (d if d.tzinfo else d.replace(tzinfo=KST)).astimezone(KST)


def feed_items(raw: str) -> list[dict]:
    """RSS 2.0 과 Atom 에서 (제목, 링크, 날짜, 분류)만 꺼낸다. XML 을 풀어 읽지 않고 글자로 찾는다(바깥 문서를 그대로 풀지 않으려고)."""
    out = []
    for body in re.findall(r'<(?:item|entry)\b[^>]*>(.*?)</(?:item|entry)>', raw, re.S):
        tag = lambda name: (m.group(1) if (m := re.search(rf'<{name}\b[^>]*>(.*?)</{name}>', body, re.S)) else '')
        link = clean(tag('link'))
        if not link:
            m = re.search(r'<link\b[^>]*href="([^"]+)"', body)
            link = html.unescape(m.group(1)) if m else ''
        day = when(tag('pubDate')) or when(tag('published')) or when(tag('updated')) or when(tag('dc:date'))
        cats = [clean(c) for c in re.findall(r'<category\b[^>]*>(.*?)</category>', body, re.S)] + re.findall(r'<category\b[^>]*term="([^"]+)"', body)
        title = clean(tag('title'))
        if title and link.startswith('http'):
            out.append({'t': title[:140], 'u': link, 'd': day.isoformat(timespec='minutes') if day else '', 'cat': ' '.join(cats)[:200]})
    return out


def pick(items: list[dict], only_beauty: bool, since: datetime) -> list[dict]:
    """뷰티 전문 매체가 아니면 제목이나 분류에 뷰티 낱말이 있는 글만. 날짜를 읽지 못한 글과 기간 밖의 글은 뺀다."""
    out = []
    for x in items:
        if not x['d'] or datetime.fromisoformat(x['d']) < since:
            continue
        if not only_beauty and not BEAUTY.search(x['t'] + ' ' + x['cat']):
            continue
        out.append({k: x[k] for k in ('t', 'u', 'd')})
    return sorted(out, key=lambda x: x['d'], reverse=True)[:PRESS_PER_SOURCE]


def decode(raw: bytes) -> str:
    """XML 머리에 적힌 글자 집합으로 푼다(없으면 UTF-8). 한국 매체 일부는 EUC-KR 로 준다."""
    m = re.search(rb'encoding=["\']([\w-]+)', raw[:300])
    try:
        return raw.decode(m.group(1).decode() if m else 'utf-8', 'ignore')
    except LookupError:
        return raw.decode('utf-8', 'ignore')


def get(url: str) -> bytes:
    """뷰티누리는 파이썬의 TLS 설정과 맞지 않아 연결이 끊긴다(2026-12-29). 그때만 같은 주소를 curl 로 받는다."""
    try:
        r = requests.get(url, headers={'User-Agent': UA}, timeout=25)
    except requests.exceptions.SSLError:
        out = subprocess.run(['curl', '-sSf', '-m', '25', '-L', '-A', UA, url], capture_output=True)
        if out.returncode:
            raise ValueError(f'curl {out.returncode}') from None
        return out.stdout
    r.raise_for_status()
    return r.content


def collect_press(media: list[dict], old: dict, log=print) -> dict:
    since = now() - timedelta(days=PRESS_DAYS)
    kept = {x['u']: x for x in (old or {}).get('items', []) if x.get('d') and datetime.fromisoformat(x['d']) >= since}
    sources = []
    for m in media:
        row = {'name': m['name'], 'kind': m.get('kind', ''), 'url': m.get('url', ''), 'insta': m.get('insta', ''), 'feed': bool(m.get('feed'))}
        if m.get('feed'):
            try:
                got = pick(feed_items(decode(get(m['feed']))), m.get('only_beauty', m.get('kind') != '매거진'), since)
                for x in got:
                    kept[x['u']] = {**x, 'src': m['name'], 'kind': m.get('kind', '')}
                row.update(ok=True, n=len(got))
            except (requests.RequestException, ValueError) as e:
                row.update(ok=False, n=0, err=str(e)[:80])
                log(f"  매체 실패 {m['name']}: {str(e)[:80]} (지난 글 유지)")
        sources.append(row)
    items = sorted(kept.values(), key=lambda x: x['d'], reverse=True)[:PRESS_MAX]
    return {'at': now().isoformat(timespec='seconds'), 'days': PRESS_DAYS, 'items': items, 'sources': sources}


# ---------- 화장법 검색 관심도 ----------
def look_keys(look: dict) -> list[tuple[str, str]]:
    """받아 볼 (검색어, 나라) 후보를 차례로. 뜨는 나라 목록의 첫 나라 기준: 한국이면 한국어 낱말들, 그 밖에는 영어나 일본어 낱말들.
    앞 낱말에 검색량이 거의 없으면 다음 낱말을 받아 본다."""
    geo = next((g for g in look.get('where', []) if g in GEO_NAME), 'US')
    words = look.get('naver') if geo == 'KR' else look.get('google')
    if not words:
        geo, words = ('US', look.get('google')) if look.get('google') else ('KR', look.get('naver'))
    return [(w, geo) for w in (words or [])[:2]]


def shape(labels: list[str], v: list[float]) -> dict:
    """최근 4주 평균이 그 앞 4주, 12개월 최고점과 견주어 어디인지. 값이 거의 없는 낱말은 quiet 로 적는다."""
    if len(v) < 12 or max(v) <= 0:
        return {'quiet': True}
    last, prev, top = sum(v[-4:]) / 4, sum(v[-8:-4]) / 4, max(v)
    start = next((labels[i] for i in range(3, len(v)) if sum(v[i - 3:i + 1]) / 4 >= top * 0.25), None)   # 4주 평균이 최고점의 1/4 을 처음 넘긴 주
    return {'now': round(last), 'm1': round(last / prev - 1, 3) if prev >= 3 else None, 'peak': labels[v.index(top)], 'start': start,
            'quiet': sum(x > 0 for x in v) < 8}


def naver_weeks(kw: str) -> tuple[list[str], list[float]]:
    """네이버 데이터랩(공식 API)의 최근 52주 주간 지수. 검색이 없던 주는 응답에서 빠지므로 0 으로 채운다."""
    import collect_naver_trends as nv                              # 키와 모듈 경로가 있는 환경에서만 불러온다
    today = now().date()
    end = today - timedelta(days=today.weekday() + 1)             # 지난 일요일: 덜 찬 주는 받지 않는다
    start = end - timedelta(days=52 * 7 - 1)                      # 52주 전 월요일
    labels, vals = nv.fetch([kw], start.isoformat(), end.isoformat())
    got = dict(zip(labels, vals.get(kw, [])))
    weeks = [(start + timedelta(days=7 * i)).isoformat() for i in range(52)]
    return weeks, [round(got.get(w, 0.0), 1) for w in weeks]


def collect_looks(looks: list[dict], old: dict, web: bool, log=print) -> list[dict]:
    """한국 낱말은 네이버 데이터랩, 그 밖에는 구글 트렌드. 구글은 막히기 쉬워 하루에 몇 개만 받는다."""
    prev = {x['name']: x.get('trend') for x in (old or {}).get('items', []) if x.get('trend')}
    out, due = [], []
    for look in looks:
        keys = look_keys(look)
        t = prev.get(look['name'])
        if t and (t.get('kw'), t.get('geo')) not in keys:
            t = None                                              # 검색어를 바꿨으면 지난 값은 버린다
        out.append({**look, 'trend': t})
        if keys and (not t or now() - datetime.fromisoformat(t['at']) > timedelta(days=LOOK_STALE_DAYS)):
            due.append((t['at'] if t else '', len(out) - 1, keys))
    if not web or not due:
        return out
    s, left, blocked = None, LOOKS_PER_RUN, False
    for _, i, keys in sorted(due, key=lambda x: x[:2]):            # 오래된 것부터
        for kw, geo in keys:
            by = 'naver' if geo == 'KR' else 'google'
            if by == 'google' and (blocked or left <= 0):
                break
            try:
                if by == 'naver':
                    labels, v = naver_weeks(kw)
                else:
                    s = s or ct.session()
                    left -= 1
                    labels, vals = ct.fetch(s, [kw], geo, LOOK_TIME)
                    v = vals[kw]
                    time.sleep(LOOK_PAUSE)
                t = {'kw': kw, 'geo': geo, 'by': by, 'labels': labels, 'v': v, 'at': now().isoformat(timespec='seconds'), **shape(labels, v)}
                if not out[i]['trend'] or not t['quiet'] or out[i]['trend'].get('quiet'):
                    out[i]['trend'] = t
                log(f"  관심도 {out[i]['name']} ({kw}, {geo}, {by}): {sum(x > 0 for x in v)}주에 검색 있음")
                if not t['quiet']:
                    break                                         # 읽을 만한 흐름이 나왔으면 다음 낱말은 받지 않는다
            except Exception as e:                                # 키가 없거나(네이버) 막혔을 때(구글): 지난 값을 두고 넘어간다
                log(f"  관심도 실패 {out[i]['name']}: {type(e).__name__} {str(e)[:80]} (지난 값 유지, 다음 실행에 다시)")
                if by == 'google' and '429' in str(e):
                    blocked = True                                # 막혔으면 오늘은 구글을 더 부르지 않는다
                break
    return out


# ---------- 틱톡 ----------
def live_tags() -> dict:
    """순위 수집이 날마다 받는 틱톡 해시태그(rankings.json 의 틱톡 미국 칸)를 옮긴다."""
    r = load(DATA / 'rankings.json', {})
    for sec in r.get('sections', []):
        for ch in sec.get('channels', []):
            if ch.get('channel') == 'tiktok_us' and ch.get('items'):
                return {'at': ch.get('last_success_at') or '', 'source': ch['items'][0].get('source_name', ''),
                        'items': [{'tag': x.get('product_name', ''), 'views': x.get('trend_value'), 'note': x.get('note', '')} for x in ch['items']]}
    return {'at': '', 'source': '', 'items': []}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    web = '--no-web' not in argv
    notes, trend, old = load(NOTES, {}), load(TREND, {}), load(OUT, {})
    if not notes.get('chapters') and not trend.get('looks'):
        print('업계: 정리한 글(industry_notes.json, trend_notes.json)이 없다', file=sys.stderr)
        return 1
    press = collect_press(trend.get('media', []), old.get('press')) if web else (old.get('press') or {'at': '', 'days': PRESS_DAYS, 'items': [], 'sources': []})
    looks = collect_looks(trend.get('looks', []), old.get('looks'), web)
    out = {'built_at': now().isoformat(timespec='seconds'),
           'primer': {'checked': notes.get('checked', ''), 'chapters': notes.get('chapters', []), 'sources': notes.get('sources', [])},
           'looks': {'checked': trend.get('checked', ''), 'items': looks},
           'tiktok': {'checked': trend.get('checked', ''), 'items': trend.get('tiktok', []), 'live': live_tags()},
           'press': press}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    bad = [s['name'] for s in press['sources'] if s['feed'] and s.get('ok') is False]
    print(f"업계: 요점 {sum(len(c.get('points', [])) for c in out['primer']['chapters'])}개, 화장법 {len(looks)}개(관심도 {sum(bool(x.get('trend')) for x in looks)}개), "
          f"매체 새 글 {len(press['items'])}건, 못 받은 매체 {len(bad)}곳")
    return 4 if bad and len(bad) == sum(s['feed'] for s in press['sources']) else 0     # 매체를 하나도 못 받았을 때만 알린다


if __name__ == '__main__':
    sys.exit(main())
