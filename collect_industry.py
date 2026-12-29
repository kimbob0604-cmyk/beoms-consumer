"""
업계 화면 자료 → public/data/industry.json  (2026-12-29, 같은 날 신호를 보는 순서를 뒤집었다)

숫자 시황이 아니라 산업이 돌아가는 구조와 요즘 흐름을 싣는다. 흐름은 "잡지가 붙인 이름을 뒤늦게 확인"하지 않고
영상, 검색, 판매 세 신호가 어디까지 왔는지로 본다.

- primer  산업 읽는 법. industry_notes.json(사람이 조사해 정리한 글, 요점마다 출처 번호)을 그대로 싣는다.
- looks   요즘 화장법. trend_notes.json 의 looks 에 신호를 붙이고 단계(뜨는 중, 다시 오름, 정점 부근, 꾸준, 식는 중, 식음)를 매긴다.
          검색: 네이버 데이터랩(공식 API). 소비자가 치는 비슷한 말 여러 개(naver)를 한 묶음으로 더해 받는다. 한 낱말만 넣으면 0 이 나오기 쉽다.
                품목 전체 낱말(base)도 같이 받아 계절 탓인지 가린다. 값은 그 묶음의 12개월 최고점을 100 으로 본 상대 지수다.
          쇼핑: 네이버 쇼핑인사이트(같은 키). 화장품/미용 분류 안에서 그 낱말을 누른 흐름이라 구매에 더 가깝다.
          해외: 구글 트렌드(google 낱말, where 의 첫 해외 나라). 요청이 몰리면 막으므로(HTTP 429) 하루 LOOKS_PER_RUN 개까지만.
          틱톡: trend_notes.json 의 tiktok 에 크롬에서 읽어 적은 기록(태그별 상위 영상이 올라온 달)을 tag 로 잇는다.
          상품: 순위(rankings.json)의 상품 이름에 match 낱말이 든 줄과 그 브랜드의 회사(beauty_brands.json).
          영상, 기사: 유튜브 채널 새 영상 제목과 매체 새 글 제목에 match 낱말이 든 건수.
- watch   후보 낱말. 인스타 매거진 표지나 순위에서 먼저 눈에 띈 낱말. looks 와 같은 방식으로 검색 흐름과 단계만 붙인다.
- signals 아래에서 올라온 신호. 순위 상품 이름에 여러 채널에 걸쳐 나온 낱말, 구글 급상승 연관 검색어(seeds), 유튜브 채널 새 영상(channels).
- tiktok  틱톡 흐름. 정리한 태그와 읽은 기록, 순위 수집이 날마다 받는 해시태그(rankings.json 의 tiktok_us).
- insta   인스타 매거진. 크롬에서 읽어 적은 기록(trend_notes.json 의 insta)을 그대로 싣는다.
- press   매체 새 글. media 가운데 feed(RSS 주소)가 있는 매체의 새 글 제목과 링크. 최근 PRESS_DAYS 일. 본문은 받지 않는다.

인스타그램과 틱톡은 로그인한 크롬에서 읽을 때만 볼 수 있다. 이 파일은 그 화면을 직접 받지 않는다.
못 받은 값은 지난 값을 그대로 둔다. 값은 모두 관심의 흐름이지 판매량이 아니다.

  python3 collect_industry.py            # 매체, 영상은 매번. 검색 흐름은 받은 지 LOOK_STALE_DAYS 일 넘은 것만
  python3 collect_industry.py --no-web   # 받지 않고 정리한 글만 다시 묶는다
"""

import html
import json
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

import brands
import collect_trends as ct

ROOT = Path(__file__).resolve().parent
NOTES, TREND = ROOT / 'industry_notes.json', ROOT / 'trend_notes.json'
DATA = ROOT / 'public' / 'data'
OUT = DATA / 'industry.json'
DB = ROOT / 'db' / 'rankings.db'
UA = ct.UA
KST = timezone(timedelta(hours=9))
PRESS_DAYS, PRESS_PER_SOURCE, PRESS_MAX = 14, 6, 90
LOOKS_PER_RUN, LOOK_STALE_DAYS, LOOK_TIME, LOOK_PAUSE = 6, 6, 'today 12-m', 6.0
NAVER_PAUSE = 0.25
SHOP_HUB = 'https://naverapihub.apigw.ntruss.com/shopping/v1/category/keywords'      # 네이버 클라우드 NAVER API HUB 쇼핑인사이트
SHOP_DEV = 'https://openapi.naver.com/v1/datalab/shopping/category/keywords'         # 예전 개발자센터
SHOP_CATEGORY = '50000002'                                                           # 네이버쇼핑 화장품/미용
RISING_PER_RUN, RISING_TIME, RISING_KEEP = 2, 'today 3-m', 10
VIDEO_DAYS, VIDEO_MAX = 30, 150
VIDEO_FEED = 'https://www.youtube.com/feeds/videos.xml?channel_id='
VIDEO_WORDS = r'|틴트|치크|섀도|아이라인|올영|올리브영|쿠션|grwm|tutorial|sephora|メイク|コスメ|スキンケア|リップ|チーク|美容'      # 영상 제목에서 뷰티 영상을 가릴 때 더 보는 낱말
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
            except (requests.RequestException, ValueError, OSError) as e:
                row.update(ok=False, n=0, err=str(e)[:80])
                log(f"  매체 실패 {m['name']}: {str(e)[:80]} (지난 글 유지)")
        sources.append(row)
    items = sorted(kept.values(), key=lambda x: x['d'], reverse=True)[:PRESS_MAX]
    return {'at': now().isoformat(timespec='seconds'), 'days': PRESS_DAYS, 'items': items, 'sources': sources}


# ---------- 검색 흐름과 단계 ----------
def stage(v: list[float]) -> str:
    """4주 평균으로 본 지금 자리. 12개월 내내 비슷하면 꾸준, 최근 4주가 앞 4주보다 15% 넘게 늘었으면 뜨는 중(최고점 근처)이나 다시 오름,
    최고점의 85% 이상이면서 줄지 않으면 뜨는 중, 70% 이상이면 정점 부근, 35% 이상이면 식는 중, 그 밑은 식음."""
    roll = [sum(v[i - 3:i + 1]) / 4 for i in range(3, len(v))]
    top, last, prev = max(roll), roll[-1], roll[-5] if len(roll) >= 5 else 0
    r, m1 = (last / top if top else 0), (last / prev - 1 if prev >= 3 else None)
    if min(roll) >= top * 0.6:
        return '꾸준'
    if m1 is not None and m1 >= 0.15:
        return '뜨는 중' if r >= 0.85 else '다시 오름'
    if r >= 0.85 and (m1 is None or m1 >= 0):
        return '뜨는 중'
    if r >= 0.7:
        return '정점 부근'
    return '식는 중' if r >= 0.35 else '식음'


def shape(labels: list[str], v: list[float]) -> dict:
    """최근 4주 평균이 그 앞 4주, 12개월 최고점과 견주어 어디인지와 단계. 값이 거의 없거나(8주 미만) 드문드문한(처음 잡힌 뒤 열 주에 네 주도 안 되는)
    낱말은 quiet 로 적고 단계를 매기지 않는다."""
    if len(v) < 12 or max(v) <= 0:
        return {'quiet': True}
    last, prev, top = sum(v[-4:]) / 4, sum(v[-8:-4]) / 4, max(v)
    start = next((labels[i] for i in range(3, len(v)) if sum(v[i - 3:i + 1]) / 4 >= top * 0.25), None)   # 4주 평균이 최고점의 1/4 을 처음 넘긴 주
    some = sum(x > 0 for x in v)
    first = next(i for i, x in enumerate(v) if x > 0)                 # 검색이 처음 잡힌 주. 그 뒤로 빈 주가 더 많으면 드문드문한 낱말이다
    out = {'now': round(last), 'm1': round(last / prev - 1, 3) if prev >= 3 else None, 'peak': labels[v.index(top)], 'start': start,
           'quiet': some < 8 or some / (len(v) - first) < 0.4}
    if not out['quiet']:
        out['stage'] = stage(v)
    return out


def reshape(t: dict | None) -> dict | None:
    """지난번에 받아 둔 지수로 단계를 다시 매긴다(단계 규칙을 고쳤을 때 다시 받지 않아도 반영되게)."""
    if not t or 'v' not in t:
        return t
    return {**{k: v for k, v in t.items() if k not in ('now', 'm1', 'peak', 'start', 'quiet', 'stage')}, **shape(t['labels'], t['v'])}


def naver_weeks(words: list[str], shop: bool = False) -> tuple[list[str], list[float]]:
    """네이버(공식 API)의 최근 52주 주간 지수. 낱말 여러 개를 한 묶음으로 더해 받는다(검색은 20개, 쇼핑은 5개까지).
    shop 이면 쇼핑인사이트의 화장품/미용 분류 안 클릭 흐름. 쇼핑은 묶음 하나에 낱말을 하나만 받으므로(여럿이면 400) 낱말마다 묶음을 따로 보내
    돌아온 값을 주마다 더한다(한 요청 안의 값은 같은 잣대라 더할 수 있다). 검색이 없던 주는 응답에서 빠지므로 0 으로 채운다."""
    import collect_naver_trends as nv                              # 키와 모듈 경로가 있는 환경에서만 불러온다
    today = now().date()
    end = today - timedelta(days=today.weekday() + 1)             # 지난 일요일: 덜 찬 주는 받지 않는다
    start = end - timedelta(days=52 * 7 - 1)                      # 52주 전 월요일
    url, head = nv.endpoint()
    body = {'startDate': start.isoformat(), 'endDate': end.isoformat(), 'timeUnit': 'week'}
    if shop:
        url = SHOP_HUB if 'ntruss' in url else SHOP_DEV
        body.update(category=SHOP_CATEGORY, keyword=[{'name': w, 'param': [w]} for w in words[:5]], device='', gender='', ages=[])
    else:
        body['keywordGroups'] = [{'groupName': words[0], 'keywords': words[:20]}]
    r = requests.post(url, headers=head, data=json.dumps(body, ensure_ascii=False).encode('utf-8'), timeout=30)
    r.raise_for_status()
    got = {}
    for g in r.json()['results']:
        for x in g['data']:
            got[x['period']] = got.get(x['period'], 0.0) + x['ratio']
    top = max(got.values(), default=0) if shop else 100                # 쇼핑은 더한 값의 최고점을 다시 100 으로 맞춘다
    weeks = [(start + timedelta(days=7 * i)).isoformat() for i in range(52)]
    return weeks, [round(got.get(w, 0.0) * (100 / top if top else 1), 1) for w in weeks]


def abroad_keys(look: dict) -> list[tuple[str, str]]:
    """구글에서 받아 볼 (검색어, 나라). where 의 첫 해외 나라와 google 낱말 앞 둘. 앞 낱말에 검색량이 거의 없으면 다음 낱말을 받아 본다."""
    geo = next((g for g in look.get('where', []) if g in GEO_NAME and g != 'KR'), None)
    return [(w, geo) for w in (look.get('google') or [])[:2]] if geo else []


def stale(t: dict | None) -> bool:
    return not t or not t.get('at') or now() - datetime.fromisoformat(t['at']) > timedelta(days=LOOK_STALE_DAYS)


def collect_looks(looks: list[dict], old: dict, web: bool, log=print, google: dict | None = None) -> list[dict]:
    """낱말 묶음마다 네이버 검색(trend), 품목 전체(trend.base), 쇼핑 클릭(shop), 해외 구글(abroad)을 붙인다.
    받은 지 LOOK_STALE_DAYS 일이 안 된 값과 못 받은 값은 지난 값을 그대로 둔다. 낱말을 바꿨으면 지난 값은 버린다."""
    prev = {x['name']: x for x in (old or {}).get('items', [])}
    google = google if google is not None else {'left': LOOKS_PER_RUN, 'blocked': False, 's': None}
    out, bases = [], {}
    for look in looks:
        was, words, keys = prev.get(look['name'], {}), look.get('naver') or [], abroad_keys(look)
        t, sh, ab = reshape(was.get('trend')), was.get('shop'), reshape(was.get('abroad'))
        out.append({**look, 'trend': t if t and t.get('words') == words else None, 'shop': sh if sh and sh.get('words') == words[:5] else None,
                    'abroad': ab if ab and (ab.get('kw'), ab.get('geo')) in keys else None})
    if not web:
        return out
    for row in sorted(out, key=lambda x: (x['trend'] or {}).get('at', '')):          # 오래된 것부터
        words = row.get('naver') or []
        if words and stale(row['trend']):
            try:
                labels, v = naver_weeks(words)
                t = {'kw': words[0], 'words': words, 'geo': 'KR', 'by': 'naver', 'labels': labels, 'v': v, 'at': now().isoformat(timespec='seconds'), **shape(labels, v)}
                base = row.get('base') or []
                if base:
                    if tuple(base) not in bases:
                        time.sleep(NAVER_PAUSE)
                        bases[tuple(base)] = shape(*naver_weeks(base)).get('m1')
                    t['base'] = {'words': base, 'm1': bases[tuple(base)]}
                row['trend'] = t
                time.sleep(NAVER_PAUSE)
                log(f"  검색 {row['name']} ({len(words)}낱말): {t.get('stage') or '검색 적음'}")
            except Exception as e:                                # 키가 없거나 응답이 이상할 때: 지난 값을 두고 넘어간다
                log(f"  검색 실패 {row['name']}: {type(e).__name__} {str(e)[:80]} (지난 값 유지, 다음 실행에 다시)")
        if words and stale(row['shop']):
            try:
                s = shape(*naver_weeks(words, shop=True))
                row['shop'] = {'words': words[:5], 'at': now().isoformat(timespec='seconds'), **{k: s.get(k) for k in ('now', 'm1', 'stage', 'quiet')}}
                time.sleep(NAVER_PAUSE)
                log(f"  쇼핑 {row['name']}: {s.get('stage') or '클릭 적음'}")
            except Exception as e:
                log(f"  쇼핑 실패 {row['name']}: {type(e).__name__} {str(e)[:80]} (지난 값 유지, 다음 실행에 다시)")
    for row in sorted(out, key=lambda x: (x['abroad'] or {}).get('at', '')):
        if not stale(row['abroad']):
            continue
        for kw, geo in abroad_keys(row):
            if google['blocked'] or google['left'] <= 0:
                break
            try:
                google['s'] = google['s'] or ct.session()
                google['left'] -= 1
                labels, vals = ct.fetch(google['s'], [kw], geo, LOOK_TIME)
                time.sleep(LOOK_PAUSE)
                t = {'kw': kw, 'geo': geo, 'by': 'google', 'labels': labels, 'v': vals[kw], 'at': now().isoformat(timespec='seconds'), **shape(labels, vals[kw])}
                if not row['abroad'] or not t['quiet'] or row['abroad'].get('quiet'):
                    row['abroad'] = t
                log(f"  해외 {row['name']} ({kw}, {geo}): {t.get('stage') or '검색 적음'}")
                if not t['quiet']:
                    break                                         # 읽을 만한 흐름이 나왔으면 다음 낱말은 받지 않는다
            except Exception as e:                                # 막혔을 때: 지난 값을 두고, 오늘은 구글을 더 부르지 않는다
                log(f"  해외 실패 {row['name']}: {type(e).__name__} {str(e)[:80]} (지난 값 유지, 다음 실행에 다시)")
                google['blocked'] = google['blocked'] or '429' in str(e)
                break
    return out


# ---------- 아래에서 올라온 신호 ----------
NOISE = re.compile(r'pick up|meaning|lyrics|song|movie|drawing|emoji|tattoo|wallpaper|meme|quotes?\b|near me|pizza|recipe|restaurant', re.I)

TOPIC = re.compile(r'blush|lip|gloss|tint|serum|skin ?care|sunscreen|\bspf\b|makeup|make up|cream|mask|toner|cleans|moistur|foundation|concealer|mascara|eyeliner|eyeshadow|'
                   r'palette|perfume|fragrance|lash|brow|retinol|balm|primer|beauty|cosmetic|powder|bronzer|highlighter', re.I)


def on_topic(q: str, seed: str) -> bool:
    """구글이 주는 연관 검색어에는 여행, 가전 같은 무관한 말이 섞인다. 씨앗 낱말이 들어 있거나 화장품 낱말이 있는 것만 남긴다."""
    return not NOISE.search(q) and (any(t in q.lower() for t in seed.lower().split() if len(t) >= 3) or bool(TOPIC.search(q)))


def rising(s, seed: str, geo: str) -> list[dict]:
    """구글 트렌드 화면의 '급상승 연관 검색어'(최근 3개월). 값은 늘어난 비율(%)이고, 새로 생긴 검색어는 '급등'으로 적는다."""
    req = {'comparisonItem': [{'keyword': seed, 'geo': geo, 'time': RISING_TIME}], 'category': 0, 'property': ''}
    r = s.get(f'{ct.BASE}/explore', params={'hl': 'en-US', 'tz': '-540', 'req': json.dumps(req)}, timeout=30)
    if r.status_code != 200:
        raise ct.TrendsError(f'explore HTTP {r.status_code}')
    w = next(x for x in ct._json(r.text)['widgets'] if x['id'] == 'RELATED_QUERIES')
    time.sleep(2)
    r2 = s.get(f'{ct.BASE}/widgetdata/relatedsearches', params={'hl': 'en-US', 'tz': '-540', 'req': json.dumps(w['request']), 'token': w['token']}, timeout=30)
    if r2.status_code != 200:
        raise ct.TrendsError(f'relatedsearches HTTP {r2.status_code}')
    ranked = ct._json(r2.text)['default']['rankedList']
    rows = ranked[1]['rankedKeyword'] if len(ranked) > 1 else []
    return [{'q': x['query'], 'v': '급등' if x.get('formattedValue') == 'Breakout' else x.get('formattedValue', '')}
            for x in rows if on_topic(x['query'], seed)][:RISING_KEEP]


def collect_rising(seeds: list[dict], old: dict, web: bool, google: dict, log=print) -> dict:
    """씨앗 낱말(blush, serum 같은 품목)마다 급상승 연관 검색어. 하루 RISING_PER_RUN 개까지, 오래된 것부터. 막히면 지난 값을 둔다."""
    prev = {(x['seed'], x['geo']): x for x in (old or {}).get('seeds', [])}
    out = [{'at': '', 'items': [], **prev.get((s['q'], s.get('geo', 'US')), {}), 'seed': s['q'], 'geo': s.get('geo', 'US'), 'ko': s.get('ko', '')} for s in seeds]
    for x in out:                                                     # 거르는 규칙을 고치면 받아 둔 것에도 바로 반영되게
        x['items'] = [i for i in x['items'] if on_topic(i['q'], x['seed'])]
    left = RISING_PER_RUN
    for x in sorted(out, key=lambda x: x['at']) if web else []:
        if left <= 0 or google['blocked'] or not stale(x):
            continue
        try:
            google['s'] = google['s'] or ct.session()
            left -= 1
            x['items'], x['at'] = rising(google['s'], x['seed'], x['geo']), now().isoformat(timespec='seconds')
            time.sleep(LOOK_PAUSE)
            log(f"  급상승 {x['seed']} ({x['geo']}): {len(x['items'])}개")
        except Exception as e:
            log(f"  급상승 실패 {x['seed']}: {type(e).__name__} {str(e)[:80]} (지난 값 유지)")
            google['blocked'] = google['blocked'] or '429' in str(e)
    return {'seeds': out}


def sales_rows(rankings: dict) -> list[dict]:
    """판매 순위 채널의 줄만(틱톡 해시태그 같은 콘텐츠 칸은 뺀다). 견줄 글(text)은 상품 이름과 덧붙임(국문 이름)이다.
    co 는 판정표에 있는 상장사, 없으면 own 과 kind 에 표 밖 회사(비상장, 해외 기업, 화장품 아님)를 적는다. 둘 다 비면 운영사를 확인하지 못한 줄이다."""
    owners, others = brands.load(), brands.outside()
    kinds = {company: kind for company, _, kind in others}
    rows = []
    for sec in rankings.get('sections', []):
        for ch in sec.get('channels', []):
            key = ch.get('channel') or ''
            if key.startswith('tiktok_') and not key.startswith('tiktok_shop'):
                continue
            for x in ch.get('items', []):
                name = x.get('product_name') or ''
                co = brands.owner_of(x.get('brand'), name, owners) or ''
                own = '' if co else brands.owner_of(x.get('brand'), name, others) or ''
                rows.append({'ch': ch.get('label') or key, 'rank': x.get('rank'), 'brand': x.get('brand') or '', 'name': name,
                             'co': co, 'own': own, 'kind': kinds.get(own, ''), 'text': brands.clean(f"{name} {x.get('note') or ''}")})
    return rows


def owner_mix(rows: list[dict]) -> dict:
    """순위 줄이 어떤 회사 것인지의 구성: 판정표 상장사, 표 밖 종류별(표 밖 상장사, 국내 비상장, 해외 기업, 화장품 아님), 확인 못 함."""
    out = {'rows': len(rows), 'listed': sum(1 for r in rows if r['co']), 'unknown': sum(1 for r in rows if not r['co'] and not r.get('own'))}
    for k in brands.OUTSIDE_KINDS:
        out[k] = sum(1 for r in rows if r.get('kind') == k)
    return out


TOKEN = re.compile(r'[a-z][a-z\-]{2,}|[가-힣]{2,}')
# 품목 이름(크림, 세럼)과 판매 문구(기획, 증정)는 유행을 말해 주지 않아 세지 않는다
SKIP = set("""cream serum mask masks toner lotion cleanser cleansing essence ampoule moisturizer sunscreen shampoo conditioner oil balm gel foam wash
 soap sheet pad pads patch patches stick spray body face facial hair skin care skincare makeup lip lips eye eyes hand foot nail set sets pack packs
 count pcs each options option ounce fluid with and the for all new edition special limited exclusive only awards best korean korea women men
 unscented original daily ultra extra travel size mini refill double duo type free day night types natural fragrance scent color colors
 acid essential single deep relief intensive repair moisture moisturizing hydrating pouch
 크림 세럼 마스크 마스크팩 토너 로션 클렌저 클렌징 에센스 앰플 선크림 샴푸 컨디셔너 오일 스틱 스프레이 바디 페이스 헤어 스킨 케어 메이크업 립스틱 아이 핸드
 세트 기획 증정 단독 한정 리필 대용량 본품 추가 택일 종류 색상 옵션 에디션 어워즈 올영 더블 듀오 미니 선물 기획세트 구성 컬러 선택 정품 공식 신상 단품
 틴트 쿠션 글로스 미스트 립밤 블러셔 파우치 팩트 파운데이션 마스카라 아이라이너 섀도우 향수 퍼퓸""".split())
SAME = {'피디알엔': 'PDRN', 'pdrn': 'PDRN', 'collagen': '콜라겐', 'jelly': '젤리', 'mist': '미스트', 'peptide': '펩타이드', 'peptides': '펩타이드', 'retinol': '레티놀',
        'cica': '시카', 'centella': '시카', '센텔라': '시카', 'hyaluronic': '히알루론산', 'niacinamide': '나이아신아마이드', 'vitamin': '비타민', 'vita': '비타민',
        'tint': '틴트', 'tinted': '틴트', 'cushion': '쿠션', 'glow': '광채', 'exosome': '엑소좀', 'ceramide': '세라마이드', 'blush': '블러셔', 'blusher': '블러셔',
        'gloss': '글로스', 'matte': '매트', 'velvet': '벨벳', 'madecassoside': '마데카소사이드', 'rice': '쌀', 'snail': '달팽이', 'mucin': '달팽이', 'salmon': '연어',
        'brightening': '미백', 'whitening': '미백', 'firming': '탄력', 'lifting': '리프팅', 'overnight': '오버나이트',
        'wrapping': '랩핑', 'bubble': '버블', 'capsule': '캡슐', 'booster': '부스터', 'device': '디바이스', 'hydrogel': '하이드로겔', 'glutathione': '글루타치온',
        'bakuchiol': '바쿠치올', 'spicule': '스피큘', 'pore': '모공', 'pores': '모공', 'soothing': '진정', 'calming': '진정', 'barrier': '장벽',
        'harry': '해리포터', 'potter': '해리포터'}


def rank_terms(rows: list[dict], before: list[dict] | None = None) -> list[dict]:
    """판매 순위 상품 이름에 두 채널 이상, 세 브랜드 이상에 걸쳐 나온 낱말. 품목 이름과 판매 문구, 브랜드 이름은 뺀다.
    한 브랜드의 제품 줄 이름(다이브인, 아토베리어)은 브랜드 수로 걸러진다. 브랜드 칸이 영문과 한글로 갈린 것은 따로 세어진다.
    한글과 영어 표기는 같은 낱말로 센다(SAME). before(이레 전 줄들)가 있으면 그때 상품 수(was)도 적는다."""
    def count(rs):
        seen = {}
        for r in rs:
            brand = set(TOKEN.findall(brands.clean(r.get('brand'))))
            for w in {SAME.get(t, t) for t in TOKEN.findall(brands.clean(r.get('name'))) if t not in brand and t not in SKIP} - SKIP:
                seen.setdefault(w, []).append(r)
        return seen
    was = {w: len(rs) for w, rs in count(before).items()} if before else None
    out = []
    for w, rs in count(rows).items():
        chs, bs = sorted({r['ch'] for r in rs}), sorted({r['brand'] for r in rs if r.get('brand')})
        if len(bs) >= 3 and len(chs) >= 2:
            out.append({'w': w, 'n': len(rs), 'ch': chs, 'brands': bs[:6],
                        **({'was': was.get(w, 0)} if was is not None else {})})
    return sorted(out, key=lambda x: (-x['n'], x['w']))[:24]


def week_ago_rows(n_today: int) -> list[dict] | None:
    """순위 기록(db/rankings.db)의 이레 전 줄들. 그날 받은 줄이 오늘의 80% 에 못 미치면 견주지 않는다(채널이 빠진 날과 견주면 다 늘어난 것처럼 보인다)."""
    if not DB.exists():
        return None
    day = (now().date() - timedelta(days=7)).isoformat()
    try:
        with sqlite3.connect(DB) as con:
            got = con.execute('select channel, product, brand from rank_day where day = ?', (day,)).fetchall()
    except sqlite3.Error:
        return None
    return [{'ch': c, 'name': p, 'brand': b or ''} for c, p, b in got] if got and len(got) >= n_today * 0.8 else None


def video_items(raw: str) -> list[dict]:
    """유튜브 채널 공개 피드에서 (제목, 링크, 올린 때, 조회수). 글자로만 찾는다."""
    out = []
    for body in re.findall(r'<entry>(.*?)</entry>', raw, re.S):
        title = clean(m.group(1)) if (m := re.search(r'<title>(.*?)</title>', body, re.S)) else ''
        link = html.unescape(m.group(1)) if (m := re.search(r'<link\b[^>]*href="([^"]+)"', body)) else ''
        day = when(m.group(1)) if (m := re.search(r'<published>(.*?)</published>', body)) else None
        views = int(m.group(1)) if (m := re.search(r'<media:statistics\b[^>]*views="(\d+)"', body)) else None
        if title and day and link.startswith('https://www.youtube.com/'):
            out.append({'t': title[:120], 'u': link, 'd': day.isoformat(timespec='minutes'), 'views': views})
    return out


def collect_videos(channels: list[dict], old: dict, log=print) -> dict:
    """뷰티 유튜버 채널의 새 영상 제목과 조회수(공개 피드, 키 없이). 최근 VIDEO_DAYS 일. 못 받은 채널은 지난 영상을 둔다."""
    since = now() - timedelta(days=VIDEO_DAYS)
    kept = {x['u']: x for x in (old or {}).get('items', []) if datetime.fromisoformat(x['d']) >= since}
    sources = []
    for c in channels:
        row = {'name': c['name'], 'geo': c.get('geo', '')}
        try:
            got = [x for x in video_items(decode(get(VIDEO_FEED + c['id']))) if datetime.fromisoformat(x['d']) >= since]
            for x in got:
                kept[x['u']] = {**x, 'ch': c['name'], 'geo': c.get('geo', ''), 'b': bool(re.search(BEAUTY.pattern + VIDEO_WORDS, x['t'], re.I))}
            row.update(ok=True, n=len(got))
        except (requests.RequestException, ValueError, OSError) as e:
            row.update(ok=False, n=0)
            log(f"  영상 실패 {c['name']}: {str(e)[:80]} (지난 영상 유지)")
        sources.append(row)
    return {'at': now().isoformat(timespec='seconds'), 'days': VIDEO_DAYS, 'items': sorted(kept.values(), key=lambda x: x['d'], reverse=True)[:VIDEO_MAX], 'sources': sources}


# ---------- 틱톡 ----------
def tag_read(t: dict) -> dict:
    """크롬에서 읽어 적은 기록(months: 태그 상위 영상이 올라온 달별 개수)을 화면용으로. 읽은 달과 그 앞 달에 절반 넘게 몰려 있으면 '지금 몰림',
    가장 몰린 석 달(전체의 35% 이상)이 두 달 넘게 전에 끝났으면 '지나감', 나머지는 '꾸준'(철을 타지 않거나 아직 이어지는 태그)."""
    months, read = t.get('months') or {}, t.get('read') or ''
    if not months or not read:
        return {}
    n, this = sum(months.values()), read[:7]
    y, m = int(this[:4]), int(this[5:7])
    last = f'{y - (m == 1)}-{12 if m == 1 else m - 1:02d}'
    recent = (months.get(this, 0) + months.get(last, 0)) / n
    idx = lambda k: int(k[:4]) * 12 + int(k[5:7])                      # 달을 이어지는 번호로
    span = {k: sum(c for j, c in months.items() if 0 <= idx(k) - idx(j) <= 2) for k in months}      # 그 달까지 석 달 동안 올라온 수
    best = max(span, key=lambda k: (span[k], k))
    gone = span[best] / n >= 0.35 and idx(this) - idx(best) >= 2
    return {'n': n, 'recent': round(recent, 2), 'top': max(months, key=lambda k: (months[k], k)), 'state': '지금 몰림' if recent >= 0.5 else '지나감' if gone else '꾸준'}


def live_tags() -> dict:
    """순위 수집이 날마다 받는 틱톡 해시태그(rankings.json 의 틱톡 미국 칸)를 옮긴다."""
    r = load(DATA / 'rankings.json', {})
    for sec in r.get('sections', []):
        for ch in sec.get('channels', []):
            if ch.get('channel') == 'tiktok_us' and ch.get('items'):
                return {'at': ch.get('last_success_at') or '', 'source': ch['items'][0].get('source_name', ''),
                        'items': [{'tag': x.get('product_name', ''), 'views': x.get('trend_value'), 'note': x.get('note', '')} for x in ch['items']]}
    return {'at': '', 'source': '', 'items': []}


# ---------- 화장법마다 신호 잇기 ----------
def found(terms: list[str], text: str) -> bool:
    """낱말이 글에 있는지. brands.matches 와 같은 규칙: '=' 로 시작하면 낱말로 떨어져 있을 때만 맞는다."""
    return any(brands.matches(brands.clean(t), text) for t in terms or [])


def link_signals(looks: list[dict], tags: list[dict], rows: list[dict], videos: list[dict], press: list[dict]) -> list[dict]:
    """화장법마다 틱톡 기록(tag), 순위에 든 상품과 회사, 영상과 기사 제목에 낱말이 든 것들을 붙인다. match 가 없으면 잇지 않는다."""
    by_tag = {t['tag'].lower(): t for t in tags}
    for x in looks:
        terms = x.get('match') or []
        t = by_tag.get((x.get('tag') or '').lower())
        x['tiktok'] = {k: t[k] for k in ('tag', 'months', 'read', 'n', 'recent', 'top', 'state') if k in t} if t and t.get('state') else None
        hit = sorted((r for r in rows if found(terms, r['text'])), key=lambda r: (r['rank'] or 999, r['ch']))
        x['goods_hit'] = [{'ch': r['ch'], 'rank': r['rank'], 'brand': r['brand'], 'name': r['name'][:70], 'co': r['co'], 'own': r.get('own', ''), 'kind': r.get('kind', '')}
                          for r in hit[:8]]
        x['goods_n'], x['cos'] = len(hit), sorted({r['co'] for r in hit if r['co']})
        vids = [v for v in videos if found(terms, brands.clean(v['t']))]
        x['video_hit'] = [{k: v.get(k) for k in ('t', 'u', 'd', 'views', 'ch')} for v in sorted(vids, key=lambda v: -(v.get('views') or 0))[:4]]
        x['video_n'] = len(vids)
        news = [p for p in press if found(terms, brands.clean(p['t']))]
        x['press_hit'] = [{k: p.get(k) for k in ('t', 'u', 'd', 'src')} for p in news[:4]]
        x['press_n'] = len(news)
    return looks


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    web = '--no-web' not in argv
    notes, trend, old = load(NOTES, {}), load(TREND, {}), load(OUT, {})
    if not notes.get('chapters') and not trend.get('looks'):
        print('업계: 정리한 글(industry_notes.json, trend_notes.json)이 없다', file=sys.stderr)
        return 1
    sig = old.get('signals') or {}
    press = collect_press(trend.get('media', []), old.get('press')) if web else (old.get('press') or {'at': '', 'days': PRESS_DAYS, 'items': [], 'sources': []})
    video = collect_videos(trend.get('channels', []), sig.get('video')) if web else (sig.get('video') or {'at': '', 'days': VIDEO_DAYS, 'items': [], 'sources': []})
    google = {'left': LOOKS_PER_RUN, 'blocked': False, 's': None}
    looks = collect_looks(trend.get('looks', []), old.get('looks'), web, google=google)
    watch = collect_looks(trend.get('watch', []), old.get('watch'), web, google=google)
    rise = collect_rising(trend.get('seeds', []), sig.get('rising'), web, google)
    rows = sales_rows(load(DATA / 'rankings.json', {}))
    tags = [{**t, **tag_read(t)} for t in trend.get('tiktok', [])]
    link_signals(looks, tags, rows, video['items'], press['items'])
    link_signals(watch, tags, rows, video['items'], press['items'])
    out = {'built_at': now().isoformat(timespec='seconds'),
           'primer': {'checked': notes.get('checked', ''), 'chapters': notes.get('chapters', []), 'sources': notes.get('sources', [])},
           'looks': {'checked': trend.get('checked', ''), 'items': looks},
           'watch': {'checked': trend.get('checked', ''), 'items': watch},
           'signals': {'terms': {'at': now().isoformat(timespec='seconds'), 'rows': len(rows), 'items': rank_terms(rows, week_ago_rows(len(rows)))},
                       'owners': owner_mix(rows), 'rising': rise, 'video': video},
           'tiktok': {'checked': trend.get('checked', ''), 'items': tags, 'live': live_tags(), 'top': trend.get('tiktok_top') or {}},
           'insta': trend.get('insta') or {},
           'press': press}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    bad = [s['name'] for s in press['sources'] if s['feed'] and s.get('ok') is False]
    staged = sum(bool((x.get('trend') or {}).get('stage')) for x in looks)
    print(f"업계: 요점 {sum(len(c.get('points', [])) for c in out['primer']['chapters'])}개, 화장법 {len(looks)}개(단계 {staged}개), 후보 {len(watch)}개, "
          f"순위 낱말 {len(out['signals']['terms']['items'])}개, 영상 {len(video['items'])}건, 매체 새 글 {len(press['items'])}건, 못 받은 매체 {len(bad)}곳")
    return 4 if bad and len(bad) == sum(s['feed'] for s in press['sources']) else 0     # 매체를 하나도 못 받았을 때만 알린다


if __name__ == '__main__':
    sys.exit(main())
