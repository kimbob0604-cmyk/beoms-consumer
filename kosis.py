"""
KOSIS OpenAPI 공용 (통계표 값 받기). collect_tourism.py · collect_kosis_beauty.py 가 쓴다.

- 키: 이 프로젝트 .env 의 KOSIS_KEY, 없으면 KBJ 프로젝트 .env 의 KBJ_KOSIS_KEY (관세청 키와 같은 방식, 그 파일의 다른 값은 읽지 않는다)
- 호출: Param/statisticsParameterData.do. 표마다 분류(objL) 단수가 다르다 — 모자라면 오류 20, 넘치면 21.
- '데이터가 존재하지 않습니다'(오류 30)는 빈 목록으로 돌려준다.
- 한 번에 4만 셀까지라 긴 기간은 부르는 쪽에서 나눠 받는다.
"""
import os
from pathlib import Path

import dash  # noqa: F401  (범스보드 모듈 경로 — dash.py)
import config

URL = 'https://kosis.kr/openapi/Param/statisticsParameterData.do'


class KosisError(RuntimeError):
    pass


def key() -> str:
    return os.environ.get('KOSIS_KEY') or config._other_key(Path.home() / 'kbj' / '.env', 'KBJ_KOSIS_KEY')


def fetch(session, apikey: str, org: str, tbl: str, prd_se: str, start: str, end: str, objs: dict, itm: str = 'ALL',
          timeout: float = 90) -> list:
    """start·end 는 KOSIS 형식(월 YYYYMM, 분기 YYYYQQ(예 202603), 연 YYYY). objs = {1: 'ALL', 2: 'B09', ...}"""
    p = {'method': 'getList', 'apiKey': apikey, 'orgId': org, 'tblId': tbl, 'itmId': itm, 'format': 'json', 'jsonVD': 'Y',
         'prdSe': prd_se, 'startPrdDe': start, 'endPrdDe': end}
    p.update({f'objL{k}': v for k, v in objs.items()})
    r = session.get(URL, params=p, timeout=timeout)
    if r.status_code != 200:
        raise KosisError(f'HTTP {r.status_code}')
    d = r.json()
    if isinstance(d, dict):
        if str(d.get('err')) == '30':
            return []
        raise KosisError(f"{d.get('err')} {d.get('errMsg', '')}")
    return d


def num(v):
    try:
        return float(str(v).replace(',', ''))
    except (TypeError, ValueError):
        return None                                  # '-', 'x'(비밀보호) 등
