"""
브랜드 이름을 상장사로 잇는 표 (beauty_brands.json). 순위 한 줄(브랜드 칸, 제품 이름)이 어느 회사 것인지 여기서만 정한다.

쓰는 곳: build_beauty.py(beauty.json 의 brands, 홈 채널별 순위), rank_history.py(회사별 순위 기록).
표에 브랜드를 더하면 두 곳에 같이 반영된다. 화면 스크립트에 따로 적지 않는다.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATH = ROOT / 'beauty_brands.json'
PRODUCTS = ROOT / 'beauty_products.json'
MIN_PRODUCT_BRAND = 3      # 대표 제품 목록의 브랜드는 세 글자부터 잇는다 (두 글자는 다른 말에 섞여 잘못 잡힌다)


def load(path: Path = PATH, products: Path = PRODUCTS) -> list:
    """[(회사 이름, [소문자 브랜드 표기])]. 대표 제품 목록(beauty_products.json)의 브랜드가 먼저 오고, 그다음이 연결표다.
    같은 회사는 한 줄로 합친다. 파일이 없으면 빈 목록."""
    out = {}

    def add(company, alias):
        alias = str(alias or '').strip().lower()
        if company and alias and alias not in out.setdefault(company, []):
            out[company].append(alias)

    if products.exists():
        for x in json.loads(products.read_text(encoding='utf-8')).get('items', []):
            if len(str(x.get('brand') or '')) >= MIN_PRODUCT_BRAND:
                add(x.get('company'), x['brand'])
    if path.exists():
        for o in json.loads(path.read_text(encoding='utf-8')).get('owners', []):
            for a in o.get('brands', []):
                add(o.get('company'), a)
    return list(out.items())


def clean(text) -> str:
    """견주기 전에 소문자로, 굽은 따옴표는 곧은 따옴표로 (AGE20’S, d’Alba 처럼 채널마다 다르게 적는다)."""
    return str(text or '').lower().replace('’', "'").replace('‘', "'").replace('`', "'")


OUTSIDE_KINDS = ('표 밖 상장사', '국내 비상장', '해외 기업', '화장품 아님')


def outside(path: Path = PATH) -> list:
    """판정표에 없는 회사의 [(회사 이름, [표기], 종류)]. 종류는 OUTSIDE_KINDS 가운데 하나(없으면 '표 밖 상장사').
    순위에 주가 없이 이름과 종류만 적는 데 쓴다: 회사를 잇지 못한 줄이 비상장인지, 해외 기업인지, 화장품이 아닌지 가려 보이려는 것."""
    if not path.exists():
        return []
    return [(o.get('company'), [clean(a) for a in o.get('brands', [])], o.get('kind') or OUTSIDE_KINDS[0])
            for o in json.loads(path.read_text(encoding='utf-8')).get('outside', [])]


def matches(alias: str, text: str) -> bool:
    """표기가 글 안에 있는지. '=' 로 시작하는 표기는 낱말로 떨어져 있을 때만 맞는다(앞뒤가 글자나 숫자가 아님).
    짧거나 다른 말에 섞이기 쉬운 이름(루나, 려, vt)에 쓴다. 화면(home.js ownerOf)도 같은 규칙이다."""
    if not alias.startswith('='):
        return alias in text
    word, at = alias[1:], 0
    while word and (at := text.find(word, at)) >= 0:
        before, after = text[at - 1] if at else ' ', text[at + len(word)] if at + len(word) < len(text) else ' '
        if not before.isalnum() and not after.isalnum():
            return True
        at += 1
    return False


def owner_of(brand, product, owners: list):
    """순위 한 줄의 브랜드 칸과 제품 이름에 표기가 들어 있는 첫 회사 이름. 없으면 None."""
    text = clean(f"{brand or ''} {product or ''}")
    for company, aliases, *_ in owners:
        if any(matches(a, text) for a in aliases):
            return company
    return None


def outside_of(brand, product, others: list) -> tuple:
    """순위 한 줄이 표 밖 어느 회사 것인지 (회사 이름, 종류). 없으면 ('', '').
    한 회사가 화장품 브랜드와 식품 브랜드를 같이 하면 줄이 둘이라, 종류는 회사가 아니라 맞은 줄에서 읽는다."""
    text = clean(f"{brand or ''} {product or ''}")
    for company, aliases, kind in others:
        if any(matches(a, text) for a in aliases):
            return company, kind
    return '', ''


def for_page(owners: list, codes: dict, others: list | None = None) -> tuple:
    """화면에 실을 모양 [{'c': 종목 코드, 'a': [표기]}] 과, 표(beauty.json 회사 목록)에 없어 빠진 회사 이름들.
    others(outside() 결과)는 코드 없이 [{'n': 회사 이름, 'a': [표기], 'k': 종류}] 로 뒤에 붙는다. 표 안에 든 회사는 뺀다."""
    rows, missing = [], []
    for company, aliases in owners:
        if company in codes:
            rows.append({'c': codes[company], 'a': aliases})
        else:
            missing.append(company)
    rows += [{'n': company, 'a': aliases, 'k': kind} for company, aliases, kind in others or [] if company not in codes]
    return rows, missing
