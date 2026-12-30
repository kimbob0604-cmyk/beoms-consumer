"""
매일 갱신: 수출 통계·해외 수요·검색·뉴스 수집 → 알림 → consumer.json 빌드 → 텔레그램 봇 아침 글 → 암호 배포 → 월간 수출 잠정치·확정치 알림.

범스보드 daily.py 가 자기 수집(가격·컨센서스·네이버·DART·텔레그램 컨콜) 뒤에 이 파일을 부른다
(월~토 07:10, 12:10, 평일 20:40 — 시총·POR·분기 실적·컨콜 노트를 범스보드 DB 에서 읽으므로 그 뒤여야 한다).
따로 예약(launchd)은 없다. 손으로 돌려도 된다. 같은 날 다시 돌려도 안전하다(수집기마다 오늘 받은 것은 건너뛴다).

종료 코드 0 = 정상, 1 = 일부 실패(범스보드 daily 가 알림에 '범스 컨슈머 …' 로 붙인다). 출력은 logs/daily_YYYYMMDD.log.

  python3 run_daily.py
  python3 run_daily.py --build-only    # 수집·봇 없이 빌드·배포만
"""

import fcntl
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import logmask

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / 'logs'

# (단계, 명령, 괜찮은 종료 코드, 실패 때 남길 말). 4 = 키·권한·로그인이 없어 건너뜀, 아직 할 때가 아님
STEPS = [
    # 관세청 수출 통계: 올해 창은 14~21일에 하루 한 번(매월 15일경 전월 확정), 그 밖엔 7일에 한 번만 다시 받는다 — 아니면 바로 끝난다
    ('수출 통계', ['collect_trade.py'], (0, 4), '관세청 수출 통계 일부 실패 — 다음 실행에서 이어 받음'),
    # EU 화장품 수입(Eurostat, 키 없음): 하루 한 번, 최근 14개월만. 실패해도 직전 값으로 빌드
    ('EU 수입', ['collect_eu.py'], (0,), 'EU 수입(Eurostat) 일부 실패 — 다음 실행에서 다시 받음'),
    # 미국 수입(UN Comtrade 공개 미리보기, 키 없음 — 한 달에 한 번 호출, 하루 한 번 최근 6개월)
    ('미국 수입', ['collect_us.py'], (0,), '미국 수입(UN Comtrade) 일부 실패 — 다음 실행에서 다시 받음'),
    # 일본·영국·캐나다·호주·중국의 화장품 수입(같은 Comtrade 미리보기): 빠진 달은 매일, 최근 4개월 정정은 7일에 한 번 — 화장품 구조 탭
    ('해외 수입', ['collect_imports.py'], (0,), '해외 수입(UN Comtrade 일·영·캐·호·중) 일부 실패 — 다음 실행에서 이어 받음'),
    # 외국인 의료 소비(한국관광 데이터랩 화면의 조회 주소, 하루 한 번 최근 13개월) → 새 달이 들어온 날 한 번 텔레그램
    ('외국인 의료 소비', ['collect_medical.py'], (0,), '외국인 의료 소비(데이터랩) 일부 실패 — 직전 값 유지'),
    ('의료관광 알림', ['medical_alert.py', '--notify'], (0, 4), '월간 의료관광 텔레그램 알림 실패 — 다음 실행에서 다시 보냄'),
    # 방한 외래관광객(KOSIS 관광공사 외래객 입국, 없으면 공공데이터포털): 하루 한 번 최근 13개월. 키가 없으면 4
    ('방한 관광객', ['collect_tourism.py'], (0, 4), '방한 관광객 통계 일부 실패 — 다음 실행에서 다시 받음'),
    # 화장품 국내 온라인·역직구(중국 면세=따이공)·업태별 판매지수·식약처 생산(KOSIS, 하루 한 번 최근 2년) — 화장품 구조 탭 원천
    ('KOSIS 화장품', ['collect_kosis_beauty.py'], (0, 4), 'KOSIS 화장품 통계 일부 실패 — 직전 값 유지'),
    # 화장품 회사 정기보고서 '사업의 내용' 표(가동률·판매경로·판매채널)와 주요 매출처 문장 — 새 접수번호만 받는다
    ('DART 사업의 내용', ['collect_beauty_dart.py'], (0, 4), 'DART 사업의 내용 표 일부 실패 — 다음 실행에서 다시'),
    # 구글 트렌드(주 1회, 막히면 묶음별로 직전 값), 네이버 데이터랩(시술·톡신, 주 1회, 권한 전이면 4 — 실패를 알리지 않는다)
    # DART 전체 재무제표(재무상태표·손익계산서) → db/dart_fs.db. 새 보고서·정정만 받는다 (재무비율 원본)
    ('DART 재무제표', ['collect_dart_fs.py'], (0, 4), 'DART 재무제표 일부 실패 — 다음 실행에서 이어 받음'),
    ('구글 트렌드', ['collect_trends.py'], (0,), '구글 트렌드 일부 실패 — 직전 값 유지'),
    ('네이버 트렌드', ['collect_naver_trends.py'], None, ''),
    # 화장품 브랜드 일간 검색(네이버 API HUB)·위키백과 조회수 — 하루 한 번, 트렌드→매출 추정의 지표
    ('화장품 일간 지표', ['collect_beauty_daily.py'], (0,), '화장품 일간 지표(네이버 검색·위키백과) 일부 실패 — 직전 값 유지'),
    # 국내 4개 몰 화장품 순위(CatchMoments 공개 첫 화면 한 장, 하루 한 번). 목록이 공개되지 않으면 4: 이전 값과 마지막 성공 시각 유지
    ('제품 순위', ['collect_product_rankings.py'], (0, 4), '제품 순위 출처에 연결 실패: 이전 값 유지'),
    # (12-29) 카카오선물하기, 올리브영 글로벌 주문 순위, 틱톡샵 미국을 공개 주소로 같이 받는다. 맥북 화면 읽기가 필요한 것은 올리브영 국내 순위(Top in Korea) 하나다
    # 무료 역설계 순위(화해, 무신사, 아마존, 틱톡 공개 경로와 맥북 세션 채널). 스케줄 계약은 ranking_schedule.json, 맥북 세션 의존 채널은 세션이 없으면 이전 값 유지
    ('무료 순위 수집', ['free_collectors.py'], (0, 4), '무료 순위 수집 일부 실패: 이전 값 유지'),
    # 변환은 맥북 세션 행(free-collection/mac-session-output.json)을 합친 뒤 한다. 같은 channel, category, rank 는 맥북 세션 행이 이기고, 두 채널 행이 없으면 이전 값을 오래됨 표시로 유지하거나 변환을 실패시킨다
    ('무료 순위 변환', ['ranking_input.py', 'convert', 'free-collection/collector-output.json', '--session-input', 'free-collection/mac-session-output.json', '--schedule', 'ranking_schedule.json', '--out', 'public/data/rankings.json', '--status-out', 'public/data/rankings-status.json', '--data-origin', 'collector'], (0, 4), '무료 순위 변환 연결 확인 필요: 이전 값 유지'),
    # 변환한 순위를 채널마다 받은 날 기준으로 한 벌씩 쌓는다(db/rankings.db) → 지난번과 견준 움직임 public/data/rank_moves.json. rankings.json 이 없으면 4
    ('순위 기록', ['rank_history.py'], (0, 4), '순위 기록(rank_history.py) 실패: 다음 실행에서 다시 쌓음'),
    # 관심 종목·키워드 기사 제목(네이버 뉴스 검색). 장중에는 범스보드 live.py 가 15분마다 따로 부른다
    ('섹터 뉴스', ['collect_news.py'], (0, 4), '섹터 뉴스(네이버 검색) 일부 실패'),
    # newsbot 의 Amazon·TikTok·Reddit 집계(하루 한 번, 공개 배포 안 함)
    ('대체데이터', ['collect_altdata.py'], (0,), 'newsbot 대체데이터 받기 실패 — 직전 값 유지'),
    # 틱톡샵 주간 판매액(원자료가 유료라 다올 박종현 공개 채널의 주간 글에서 숫자만) → db/altdata.db sell, 수출 알림의 에이피알, 달바 칸
    ('틱톡샵 판매액', ['collect_sellthrough.py'], (0,), '틱톡샵 주간 판매액(다올 채널) 읽기 실패: 직전 값 유지'),
    # 다올 박종현 채널의 아마존·틱톡 글 → 봇 (보통은 범스보드 live.py 가 10분마다 — 여기는 그게 멈췄을 때의 보충)
    ('채널 전달', ['channel_forward.py'], (0, 4), '채널 키워드 글 전달 실패 — 다음 실행에서 다시'),
    # @DOC_POOL 소비재 리포트 → 봇 (보통은 범스보드 live.py 가 DOC_POOL 을 받은 직후 5분마다 — 여기는 보충. 범스보드 DB 를 읽기만)
    ('리포트 속보', ['docpool_alert.py'], (0, 4), 'DOC_POOL 소비재 리포트 전달 실패 — 다음 실행에서 다시'),
    # NH 아마존 Top 100 PDF: ~/Downloads·research/amazon/ 에 새 파일이 있으면 db/amazon.db 로 (없으면 바로 끝, 화면은 이 컴퓨터에서만)
    # 산업부 '○월 수출입 동향'(매월 1일 09시) 품목 잠정치 — 전월 치가 있으면 바로 끝, 아직이면 4
    ('수출 잠정치', ['collect_motie.py'], (0, 4), '산업부 수출입 동향 잠정치 받기 실패 — PDF 모양 확인(collect_motie.py)'),
    # 10일 단위 화장품 수출 속보(11일, 21일, 1일): 증권사 공개 채널 글에서 숫자만 → db/prelim.db. 이번 기간이 있으면 바로 끝, 아직이면 4. 공개 배포 안 함
    ('수출 속보', ['collect_prelim.py'], (0, 4), '화장품 10일 수출 속보 못 받음: 채널 글 모양 확인(collect_prelim.py)'),
    ('아마존 Top 100', ['amazon_top100.py', '--scan'], (0,), '아마존 Top 100 PDF 읽기 실패 — 파일 모양 확인(amazon_top100.py)'),
    # 저장 버튼(save_button.html)으로 ~/Downloads 에 내려받은 페이지 → research/saved/ 로 옮기고 감시말 세기 (없으면 바로 끝)
    ('저장 페이지', ['saved_pages.py'], (0,), '저장 버튼 파일 읽기 실패 — ~/Downloads 의 beomsave 파일 확인(saved_pages.py)'),
    # 증권사 화장품 위클리: 알파스퀘어, 한경컨센서스 공개 목록에서 최근 한 달 화장품 리포트를 찾아 새 PDF 만 받고 MinerU 로 읽어 묶는다
    # (public/data/weekly.json, 그림은 public/data/weekly/). 재배포가 금지된 자료라 배포 목록에는 없다: 이 컴퓨터의 소식 탭에서만 보인다
    ('증권사 위클리', ['weekly_reports.py'], (0,), '증권사 위클리 목록 받기 실패: 지난 묶음 유지'),
    ('업계', ['collect_industry.py'], (0,), '업계 매체 새 글 받기 실패: 지난 글 유지'),
]
BUILD = ('소비재 빌드', ['build_consumer.py'], (0,), 'consumer.json 빌드 실패')
# 빌드 뒤(환율을 consumer.json 에서 읽는다): 재무비율 → public/data/ratios.json. 원본이 아직 없으면 4
RATIOS = ('재무비율', ['build_ratios.py'], (0, 4), '재무비율(ratios.json) 계산 실패 — 직전 결과 유지')
# 재무비율 뒤: 화장품 탭(수요 → 밸류체인 노드 → 다음 분기) → public/data/beauty.json. 원본이 없으면 4
BEAUTY = ('화장품 탭', ['build_beauty.py'], (0, 4), '화장품 탭(beauty.json) 계산 실패 — 직전 결과 유지')
# 화장품 탭 뒤: 판정표 꼬리표의 과거 기록을 세고 오늘 꼬리표를 남긴다 (db/signals.db) → public/data/signal_check.json. 원본이 없으면 4
PROOF = ('꼬리표 검증', ['signal_check.py'], (0, 4), '꼬리표 검증(signal_check.json) 계산 실패 — 직전 결과 유지')
# 빌드 뒤: 화장품 트렌드 엔진 — 일간 지표를 과거 분기로 시험하고 4분기 추정·범위를 하루 한 줄 기록 (db/nowcast.db trend_est, 공개 배포 안 함)
TREND = ('트렌드 엔진', ['trend_nowcast.py'], (0, 4), '화장품 트렌드 엔진 실패 — 직전 결과 유지')
# 빌드 뒤: 텔레그램 봇 아침 글(평일 데일리 브리프·매일 뉴스 모음·토요일 주간 모멘텀 — 13시 전, 하루 한 번, 꺼져 있으면 4)
BOT = ('텔레그램 봇', ['consumer_bot.py', 'daily'], (0, 4), '텔레그램 봇(@beomjun_consumer_bot) 아침 글 실패 — 다음 실행에서 다시 보냄')
# 암호 배포 https://kimbob0604-cmyk.github.io/beoms-consumer/ (CONSUMER_PASS 가 없으면 0 으로 건너뜀, 바뀐 게 없으면 건너뜀)
PUBLISH = ('배포', ['publish.py'], (0,), 'GitHub Pages 배포 실패 — 다음 실행에서 다시 올림')
# 배포 앞: 코드 시험. 하나라도 깨지면 이번 배포를 건너뛴다(사이트는 직전 판 그대로, 뒤의 알림은 그대로 간다)
TESTS = ('코드 시험', ['run_tests.py'], (0,), '코드 시험 실패로 배포를 건너뜀 (logs 의 코드 시험 부분 확인)')
# 배포 뒤: 월간 수출 확정치 알림(차트 사진 + 표). 전월 확정치를 빠짐없이 받은 첫 실행에서 한 번 (꺼져 있으면 4).
# 2026-11-30 빌드·배포 앞에서 뒤로 옮김 — 글의 사이트 링크를 열었을 때 같은 달 표가 이미 올라가 있게
EXPORT_ALERT = ('수출 알림', ['export_watch.py', '--notify'], (0, 4), '월간 수출 확정치 텔레그램 알림 실패 — 다음 실행에서 다시 보냄')
PRELIM_ALERT = ('잠정치 알림', ['collect_motie.py', '--notify'], (0, 4), '월간 수출 잠정치 텔레그램 알림 실패 — 다음 실행에서 다시 보냄')


def run(step: str, args: list, log) -> int:
    log.write(f'\n=== {datetime.now():%H:%M:%S} {step}: {" ".join(args)}\n')
    log.flush()
    start = os.fstat(log.fileno()).st_size
    code = subprocess.run([sys.executable, *args], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT).returncode
    logmask.mask_file(log.name, start)      # 오류 글의 요청 주소에 든 키
    log.write(f'=== {datetime.now():%H:%M:%S} {step} 종료 코드 {code}\n')
    log.flush()
    return code


def main() -> int:
    LOG_DIR.mkdir(exist_ok=True)
    lock = open(LOG_DIR / 'daily.lock', 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('이미 실행 중이라 건너뜀')
        return 0
    steps = [BUILD, RATIOS, BEAUTY, PROOF, PUBLISH] if '--build-only' in sys.argv else STEPS + [BUILD, RATIOS, BEAUTY, PROOF, TREND, BOT, PUBLISH, PRELIM_ALERT, EXPORT_ALERT]
    problems = []
    with open(LOG_DIR / f'daily_{datetime.now():%Y%m%d}.log', 'a', encoding='utf-8') as log:
        for step, args, ok, why in steps:
            if step == PUBLISH[0] and run(TESTS[0], TESTS[1], log) != 0:
                problems.append(TESTS[3])
                continue
            code = run(step, args, log)
            if ok is not None and code not in ok:
                problems.append(why)
        log.write(f'=== {datetime.now():%H:%M:%S} 끝: {"; ".join(problems) or "정상"}\n')
    for f in LOG_DIR.glob('*_20*.log'):        # 60일 지난 로그 정리
        if (datetime.now() - datetime.fromtimestamp(f.stat().st_mtime)).days > 60:
            f.unlink()
    print('; '.join(problems) or '정상')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
