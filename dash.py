"""범스보드(~/Beom's Dashboard)와 잇는 곳 — 이 사이트가 범스보드에서 빌려 쓰는 것은 모두 여기를 거친다.

범스보드에서 읽기만 하는 것
- 모듈: config(.env 키), db(dashboard.db 시세·시총·컨센서스), build_naver(성장·시총·POR 뽑기), visits, collect_history(DART 고유번호),
  tg_notify(텔레그램 보내기), earn_alert(관심 종목 = 이 폴더의 consumer_assets.json·export_watch.json)
- DB: history.db(분기 실적), concall.db(텔레그램 컨콜 노트 — 텔레그램 로그인이 범스보드에 있어 수집은 범스보드 daily/live 가 한다)
- 데이터: names.json(종목 이름), growth·flow 날짜별 JSON(주간 모멘텀), visits.json(탐방 노트 수)
- 화면: 종목 패널(차트·리포트·수급·공시·펀더)과 공용 스크립트·스타일은 serve.py 가 범스보드 public/ 에서 그대로 내준다

범스보드 폴더를 옮겼으면 환경변수 BEOMS_DASHBOARD 로 알려 준다.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DASH = Path(os.environ.get('BEOMS_DASHBOARD') or Path.home() / "Beom's Dashboard")
DASH_DB = DASH / 'db'
DASH_PUBLIC = DASH / 'public'
DASH_DATA = DASH_PUBLIC / 'data'
DASH_URL = 'http://127.0.0.1:8765'        # 범스보드 로컬 서버(launchd com.kimbob.beomdashboard.serve) — 탐방 노트 링크

# 이 폴더가 먼저, 범스보드는 뒤에 — 이름이 겹치면 이 폴더 것이 이긴다(겹치는 이름을 만들지 말 것)
if str(DASH) not in sys.path:
    sys.path.append(str(DASH))
