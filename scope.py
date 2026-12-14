"""화면에 싣지 않는 분야. 치과(임플란트, 치과 영상장비)는 소비재 화면에서 뺀다 (2026-12-14 사용자).

설정 파일과 원자료는 그대로 두고, 화면 자료를 만드는 곳에서 거른다.
"""
import re

NAMES = {'오스템임플란트', '덴티움', '디오', '덴티스', '메가젠임플란트', '바텍', '레이'}
WATCH_CATS = {'임플란트', '치과 영상장비'}
NEWS_TITLE = re.compile('치과|덴탈|임플란트|덴티움|덴티스|바텍')
MED_REST = {'치과', '안과', '한의학과', '한약방'}
MED_REST_NAME = '그 밖 진료'


def watch(w: dict) -> dict:
    return {**w, 'cats': [c for c in w['cats'] if c['name'] not in WATCH_CATS]}


def med(m):
    """작은 진료과목은 한 줄로 합친다. 전체 합계는 그대로다."""
    if not m:
        return m
    rest = [c['v'] for c in m['cats'] if c['cat'] in MED_REST]
    cats = [c for c in m['cats'] if c['cat'] not in MED_REST]
    if rest:
        total = [None if any(x is None for x in col) else sum(col) for col in zip(*rest)]
        cats.append({'cat': MED_REST_NAME, 'v': total})
    return {**m, 'cats': cats}


def news(items: list, names: dict) -> list:
    """names 는 화면에 남는 {종목코드: 이름}. 치과 기사와, 걸린 종목도 낱말도 없어진 기사를 뺀다."""
    out = []
    for it in items:
        if NEWS_TITLE.search(it['t']):
            continue
        cs = [c for c in it.get('cs', []) if c in names]
        ks = [k for k in it.get('ks', []) if not NEWS_TITLE.search(k)]
        if cs or ks:
            out.append({**it, 'cs': cs, 'ks': ks})
    return out
