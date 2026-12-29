"""
화장품 브랜드 일간 관심 지표 → db/beauty_trend.db + public/data/beauty_trend.json (docs/trend-nowcast-plan.md S0)

  네이버   데이터랩 검색어 트렌드(API HUB, 공식) 일간 — 브랜드마다 따로 요청하므로 값은 '그 브랜드 자신의 최고 = 100', 브랜드끼리 크기 비교 X
  쇼핑    네이버 쇼핑인사이트(API HUB, 공식) 일간 클릭 — 화장품/미용 분야 전체와, 그 분야 안 브랜드 검색어별 클릭. 2017-08부터 통째로 받는다
  위키백과 Wikimedia pageviews API(키 없음) 일간 조회수 — 영어판 문서가 있는 브랜드만. 하루 수십 건이라 참고용

받을 때마다 네이버 값의 기준(최고 = 100)이 달라지므로 series 는 통째로 갈아 끼우고, 그날 계산한 변화율은 snap 에 날마다 남긴다.
  wow = 최근 7일 평균 ÷ 그 앞 7일 평균 − 1
  yoy = 최근 7일 평균 ÷ 364일 전 같은 요일 7일 평균 − 1
  z   = 이번 wow 가 지난 1년 wow 들의 흩어짐에서 몇 배인지 (|z| ≥ 2 면 '크게 움직임')
  rel / yoy_rel = 다 같이 움직인 몫(세일·명절)을 뺀 값. 검색은 브랜드 중앙값, 쇼핑은 화장품/미용 분야 전체를 뺀다

올리브영·@cosme·Qoo10 랭킹은 넣지 않았다: 2026-12-12 접속 확인에서 세 곳 모두 자동 접속을 막았다(봇 확인 화면·Cloudflare·IP 제한).

  python3 collect_beauty_daily.py [--force]
"""

import argparse
import json
import os
import sqlite3
import statistics
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import requests

import dash  # noqa: F401  (범스보드 모듈 경로 — dash.py)
import config  # noqa: F401
from collect_naver_trends import endpoint

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'public' / 'data' / 'beauty_trend.json'
DB = ROOT / 'db' / 'beauty_trend.db'
DAYS = 365 * 3
SHOP_URL = 'https://naverapihub.apigw.ntruss.com/shopping/v1'
SEARCH_FROM = date(2016, 1, 1)        # 데이터랩 검색어 트렌드가 주는 첫날
SHOP_FROM = date(2017, 8, 1)          # 쇼핑인사이트가 주는 첫날 — 분기 매출과 맞춰 보려면 길수록 좋다
BEAUTY = '50000002'                   # 네이버쇼핑 분야 코드: 화장품/미용
MARKET = '화장품/미용 전체'
UA = {'User-Agent': 'beoms-consumer/0.1 (personal research, low volume)'}

# 종목코드 → (화면 이름, 함께 세는 검색어)
NAVER = {'278470': ('메디큐브', ['메디큐브']), '090430': ('설화수·라네즈', ['설화수', '라네즈']), '051900': ('더후·빌리프', ['더후', '빌리프']),
         '018290': ('리들샷', ['리들샷']), '237880': ('클리오·페리페라', ['클리오', '페리페라']), '439090': ('마녀공장', ['마녀공장']),
         '114840': ('롬앤', ['롬앤']), '214420': ('토니모리', ['토니모리']), '078520': ('미샤', ['미샤']), '018250': ('에이지투웨니스', ['에이지투웨니스']),
         '092730': ('에스트라·아토팜', ['에스트라', '아토팜']), '483650': ('달바', ['달바']), '451250': ('삐아', ['삐아']),
         '086450': ('센텔리안24', ['센텔리안24', '마데카크림'])}
# (종목코드, 화면 이름, 영어판 문서). 코드가 빈 것은 업종 전체
WIKI = [('', 'K-beauty', 'K-beauty'), ('090430', 'Laneige', 'Laneige'), ('090430', 'Sulwhasoo', 'Sulwhasoo'),
        ('090430', 'Amorepacific', 'Amorepacific_Corporation')]


def stats(vals: list) -> dict:
    """일간 값(빠진 날 0) → {avg7, wow, yoy, z}. 셀 수 없으면 None"""
    def avg(end):
        w = vals[end - 7:end] if end >= 7 else []
        return sum(w) / 7 if len(w) == 7 else None

    def chg(end):
        a, b = avg(end), avg(end - 7)
        return a / b - 1 if a is not None and b else None

    n = len(vals)
    now, ago = avg(n), avg(n - 364)
    wow = chg(n)
    past = [x for x in (chg(n - 7 * i) for i in range(1, 53)) if x is not None]
    sd = statistics.stdev(past) if len(past) >= 20 else 0
    return {'avg7': now, 'wow': wow, 'yoy': now / ago - 1 if now is not None and ago else None,
            'z': (wow - statistics.mean(past)) / sd if wow is not None and sd else None}


def relative(items: list) -> None:
    """rel(wow)·yoy_rel 을 붙인다. 검색은 브랜드 중앙값(5개보다 적으면 None), 쇼핑은 분야 전체를 뺀다"""
    nv = [i for i in items if i['src'] == 'naver']
    market = next((i for i in items if i['src'] == 'shop' and i['key'] == MARKET), {})
    for k, out in (('wow', 'rel'), ('yoy', 'yoy_rel')):
        xs = [i[k] for i in nv if i[k] is not None]
        base = {'naver': statistics.median(xs) if len(xs) >= 5 else None, 'shop': market.get(k)}
        for i in items:
            b = None if i is market else base.get(i['src'])
            i[out] = round(i[k] - b, 4) if b is not None and i[k] is not None else None


def fill(d: dict, start: date, end: date) -> tuple:
    days = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
    return days, [float(d.get(x, 0)) for x in days]


def post(url: str, h: dict, body: dict, timeout: int) -> dict:
    """네이버가 멀쩡한 요청도 가끔 400 으로 거절한다(12-28 1건, 12-29 아침 16건, 같은 요청이 낮에는 정상).
    5초 뒤 한 번 더 해 보고, 그래도 안 되면 네이버가 준 사유를 오류 글 앞에 붙인다"""
    for again in (True, False):
        r = requests.post(url, headers=h, data=json.dumps(body, ensure_ascii=False).encode('utf-8'), timeout=timeout)
        if r.ok or r.status_code in (401, 403) or not again:
            break
        time.sleep(5)
    if not r.ok:
        raise requests.HTTPError(f'{r.status_code} {" ".join(r.text.split())[:90]}', response=r)
    return r.json()


def naver(kws: list, start: date, end: date) -> dict:
    url, h = endpoint()
    body = {'startDate': start.isoformat(), 'endDate': end.isoformat(), 'timeUnit': 'date', 'keywordGroups': [{'groupName': kws[0], 'keywords': kws}]}
    return {x['period']: x['ratio'] for x in post(url, h, body, 30)['results'][0]['data']}


def shop(kws, start: date, end: date) -> dict:
    """kws 가 None 이면 분야 전체. 검색어는 묶음마다 하나만 되므로 한 요청에 나란히 넣어(같은 기준으로 매겨진다) 날짜별로 더한다"""
    _, h = endpoint()
    body = {'startDate': start.isoformat(), 'endDate': end.isoformat(), 'timeUnit': 'date'}
    if kws is None:
        path, body['category'] = '/categories', [{'name': MARKET, 'param': [BEAUTY]}]
    else:
        path, body['category'], body['keyword'] = '/category/keywords', BEAUTY, [{'name': k, 'param': [k]} for k in kws]
    out = {}
    for g in post(SHOP_URL + path, h, body, 60)['results']:
        for x in g['data']:
            out[x['period']] = out.get(x['period'], 0) + x['ratio']
    return out


def wiki(title: str, start: date, end: date) -> dict:
    u = f'https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/{quote(title, safe="")}/daily/{start:%Y%m%d}/{end:%Y%m%d}'
    r = requests.get(u, headers=UA, timeout=30)
    r.raise_for_status()
    return {f"{x['timestamp'][:4]}-{x['timestamp'][4:6]}-{x['timestamp'][6:8]}": x['views'] for x in r.json()['items']}


def save(rows: list, path: Path = DB) -> None:
    with sqlite3.connect(path) as c:
        c.execute('CREATE TABLE IF NOT EXISTS series (src TEXT, key TEXT, d TEXT, v REAL, PRIMARY KEY (src, key, d))')
        c.execute('CREATE TABLE IF NOT EXISTS snap (src TEXT, key TEXT, d TEXT, code TEXT, avg7 REAL, wow REAL, yoy REAL, z REAL, fetched TEXT, PRIMARY KEY (src, key, d))')
        for r in rows:
            c.execute('DELETE FROM series WHERE src=? AND key=?', (r['src'], r['key']))
            c.executemany('INSERT INTO series VALUES (?,?,?,?)', [(r['src'], r['key'], d, v) for d, v in zip(r['days'], r['vals'])])
            c.execute('INSERT OR REPLACE INTO snap VALUES (?,?,?,?,?,?,?,?,?)',
                      (r['src'], r['key'], r['days'][-1], r['code'], r['avg7'], r['wow'], r['yoy'], r['z'], r['at']))


def collect(force: bool = False, log=print) -> int:
    old = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    if not force and old.get('ok_day') == date.today().isoformat():
        log('화장품 일간 지표: 오늘 이미 받음')
        return 0
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=DAYS)
    jobs = [('wiki', c, n, n, t) for c, n, t in WIKI]
    if os.environ.get('NAVER_HUB_KEY_ID'):
        jobs = ([('naver', c, n, ' + '.join(k), k) for c, (n, k) in NAVER.items()] + [('shop', '', MARKET, '분야 50000002', None)]
                + [('shop', c, n, ' + '.join(k), k) for c, (n, k) in NAVER.items()] + jobs)
    else:
        log('화장품 일간 지표: 네이버 API HUB 키 없음 — 위키백과만')
    rows, fail = [], 0
    for src, code, key, query, arg in jobs:
        try:
            s0 = {'shop': SHOP_FROM, 'naver': SEARCH_FROM}.get(src, start)
            d = {'naver': naver, 'shop': shop, 'wiki': wiki}[src](arg, s0, end)
            if not d:
                raise ValueError('빈 응답')
            last = min(end, date.fromisoformat(max(d)))          # 아직 안 나온 날을 0 으로 채우지 않는다
            if (end - last).days > 7:
                raise ValueError(f'마지막 값이 {last}')
            days, vals = fill(d, s0, last)
            rows.append({'src': src, 'code': code, 'key': key, 'query': query, 'days': days, 'vals': vals, **stats(vals),
                         'at': datetime.now().isoformat(timespec='seconds')})
        except (requests.RequestException, KeyError, IndexError, ValueError) as e:
            fail += 1
            log(f'  실패 {src} {key}: {str(e)[:120]} — 직전 값 유지')
        time.sleep(.2)
    if not rows:
        return 1
    save(rows)
    got = {(r['src'], r['key']) for r in rows}
    items = [{'src': r['src'], 'code': r['code'], 'key': r['key'], 'query': r['query'], 'd': r['days'][-1], 'at': r['at'],
              **{k: None if r[k] is None else round(r[k], 4) for k in ('avg7', 'wow', 'yoy', 'z')},
              'days': r['days'][-120:], 'vals': [round(v, 2) for v in r['vals'][-120:]]} for r in rows]
    items += [i for i in old.get('items', []) if (i['src'], i['key']) not in got]
    relative(items)
    OUT.write_text(json.dumps({'built_at': datetime.now().isoformat(timespec='seconds'), 'ok_day': '' if fail else date.today().isoformat(),
                               'items': items}, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    log(f'화장품 일간 지표: {len(rows)}개 받음, 실패 {fail}')
    return 1 if fail else 0


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true')
    sys.exit(collect(ap.parse_args().force))
