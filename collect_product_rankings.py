#!/usr/bin/env python3
"""국내 4개 몰(올리브영, 화해, 무신사, 카카오선물하기) 화장품 순위 → public/data/product_rankings.json

출처는 CatchMoments 첫 화면(https://catchmoments.ai/). 로그인 없이 공개된 첫 화면 한 장만, 하루 한 번 읽는다.
2026-12-14 확인: 첫 화면의 '상품 랭킹' 칸에는 제목만 있고 목록이 없다. 목록을 주는 주소(/api/)와 상세 화면(/service/)은
robots.txt 가 자동 접근을 막았다. 그래서 로그인 세션을 저장해 돌리거나 그 주소를 부르지 않는다.

- 받으면 새 값으로 바꾸고 ok_at(마지막 성공)을 새로 적는다.
- 못 받으면 이전 값과 ok_at 을 그대로 두고 tried_at(마지막 시도)과 why(이유)만 적는다.
- 사람이 본 순위는 파일로 넣을 수 있다: {"ok_at": "2026-12-13", "malls": [{"name": "올리브영", "items": [{"rank": 1, "name": "…"}]}]}

  python3 collect_product_rankings.py                 # 하루 한 번 (오늘 시도했으면 건너뜀, --force 로 다시)
  python3 collect_product_rankings.py --import 파일    # 직접 본 순위 넣기 (더 오래된 값으로는 바꾸지 않는다)

종료 코드 0 = 새로 받음 또는 오늘 이미 시도, 4 = 공개 화면에 목록이 없음(이전 값 유지), 1 = 연결 실패(이전 값 유지)
"""
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

URL = 'https://catchmoments.ai/'
OUT = Path(__file__).resolve().parent / 'public' / 'data' / 'product_rankings.json'
MALLS = ('올리브영', '화해', '무신사', '카카오선물하기')
# 화장품이 아닌 것과 선물 묶음
SKIP = ('드라이기', '고데기', '테이크핏', '단백질', '향수', '오드뚜왈렛', '오드퍼퓸', 'EDT', 'EDP', '코롱', '핸드크림', '바디크림', '베이비', '부스팅젤')
KST = timezone(timedelta(hours=9))
NO_LIST = '공개 화면에 순위 목록이 없었습니다'
NO_LINK = '출처에 연결하지 못했습니다'


class Lines(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ('script', 'style', 'noscript')

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'noscript') and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        text = re.sub(r'\s+', ' ', data).strip()
        if text and not self.skip:
            self.lines.append(text)


def tidy(name: str) -> str:
    name = re.sub(r'^\[[^\]]*\]\s*', '', name.strip())
    name = re.split(r'\s*\+\s*(?:증정|기획|사은품)', name)[0]
    return re.sub(r'\s*[·ㆍ・]\s*', ', ', re.sub(r'\s+', ' ', name)).strip(' ,-')


def clean(rows) -> list:
    """(원래 순위, 이름) → 화장품만. 같은 제품의 묶음(2개, 3개)은 앞 순위 하나로. 순위 번호는 몰의 원래 번호 그대로"""
    out, seen = [], set()
    for rank, raw in rows:
        name = tidy(raw)
        key = re.sub(r'\s+', '', re.sub(r'\d+\s*(?:개|세트|입|팩)', '', name)).lower()
        if len(name) < 3 or key in seen or any(w in name for w in SKIP):
            continue
        seen.add(key)
        out.append({'rank': rank, 'name': name})
    return out


def parse(html: str) -> list:
    """첫 화면 → 몰별 순위. 목록이 없거나 모양이 예상과 다르면(몰마다 3~10줄이 아님) 빈 목록"""
    p = Lines()
    p.feed(html)
    lines = p.lines
    start = next((i for i, t in enumerate(lines) if t == '상품 랭킹'), None)
    if start is None:
        return []
    lines = lines[start + 1:]
    at = sorted((lines.index(m), m) for m in MALLS if m in lines)
    malls = []
    for k, (i, mall) in enumerate(at):
        end = at[k + 1][0] if k + 1 < len(at) else next((j for j in range(i + 1, len(lines)) if lines[j] == '최근 이벤트'), len(lines))
        rows = [t for t in lines[i + 1:end] if not re.fullmatch(r'TOP ?10|전체보기|\d+|.*수집.*', t)]
        if not 3 <= len(rows) <= 10:
            return []
        malls.append({'name': mall, 'items': clean(enumerate(rows, 1))})
    return malls if len(malls) >= 2 else []


def load() -> dict:
    try:
        return json.loads(OUT.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def save(d: dict) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix('.tmp')
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, OUT)


def fetch() -> str:
    req = urllib.request.Request(URL, headers={'User-Agent': 'Mozilla/5.0 beoms-consumer'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode('utf-8', 'replace')


def collect(old: dict, now: datetime, get=fetch) -> tuple:
    """(새 자료, 종료 코드). 실패하면 이전 값과 마지막 성공 시각은 손대지 않는다"""
    stamp = now.isoformat(timespec='minutes')
    d = {**old, 'source': 'CatchMoments', 'source_url': URL, 'tried_at': stamp}
    try:
        malls = parse(get())
    except Exception as e:  # noqa: BLE001  연결, 시간 초과, 응답 오류 모두 같은 처리
        print(f'{NO_LINK}: {e}')
        return {**d, 'ok': False, 'why': NO_LINK}, 1
    if not malls:
        return {**d, 'ok': False, 'why': NO_LIST}, 4
    return {**d, 'ok': True, 'why': None, 'ok_at': stamp, 'malls': malls}, 0


def put(old: dict, given: dict) -> dict:
    """사람이 본 순위 넣기. ok_at 이 지금 것보다 오래됐으면 거절"""
    ok_at = given['ok_at']
    datetime.fromisoformat(ok_at)
    if old.get('malls') and ok_at[:10] < old['ok_at'][:10]:
        raise SystemExit(f'지금 값({old["ok_at"]})보다 오래된 순위라 넣지 않았다: {ok_at}')
    malls = [{'name': m['name'], 'items': clean((i['rank'], i['name']) for i in m['items'])} for m in given['malls'] if m['name'] in MALLS]
    if not malls or not all(m['items'] for m in malls):
        raise SystemExit('몰 이름이나 순위가 비어 있다')
    return {**old, 'source': 'CatchMoments', 'source_url': URL, 'ok_at': ok_at, 'ok': True, 'why': None, 'malls': malls}


def main() -> int:
    old, now = load(), datetime.now(KST)
    if '--import' in sys.argv:
        new = put(old, json.loads(Path(sys.argv[sys.argv.index('--import') + 1]).read_text(encoding='utf-8')))
        code = 0
    elif old.get('tried_at', '')[:10] == f'{now:%Y-%m-%d}' and '--force' not in sys.argv:
        print(f'오늘 이미 확인함({old["tried_at"]}), 마지막 성공 {old.get("ok_at") or "없음"}')
        return 0
    else:
        new, code = collect(old, now)
    save(new)
    print(f'{"새로 받음" if code == 0 else new["why"] + ". 이전 값 유지"}. 마지막 성공 {new.get("ok_at") or "없음"}, 몰 {len(new.get("malls", []))}곳 {sum(len(m["items"]) for m in new.get("malls", []))}개')
    return code


if __name__ == '__main__':
    sys.exit(main())
