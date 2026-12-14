# 레퍼런스 대조와 적용 후보

2026-12-14. 실제 사이트 16곳을 1280px 화면으로 열어 같은 잣대로 쟀다. Aesop과 Byredo는 봇 확인 화면에 막혀 뺐고 14곳이 남았다.
잰 방법의 한계: 다른 도메인에서 불러온 스타일은 읽을 수 없어 "0"이 "안 쓴다"는 확정은 아니다. 첫 화면만 봤고, 로그인 뒤 화면은 보지 않았다.

## 1. 실측값

| 사이트 | 화면 넘김 전환 | 스크롤 연동 규칙 | 화면에 붙는 요소 | 넘기기 줄 | 영상 | 첫 화면 높이(px) |
|---|---|---|---|---|---|---|
| rhode | 없음 | 3 | 2 | 규칙 2 | 4 | 5,715 |
| Glossier | 없음 | 2 | 0 | 2 | 2 | 4,805 |
| 탬버린즈 | 없음 | 0 | 1 | 규칙 3 | 0 | 1,386 |
| 논픽션 | 없음 | 5 | 2 | 2 | 0 | 4,628 |
| Truekind (Awwwards 수상) | 없음 | 0 | 0 | 4 | 2 | 9,094 |
| 아모레퍼시픽 AP뷰티 | 없음 | 0 | 0 | 규칙 1 | 7 | 8,011 |
| 라네즈 한국 | 없음 | 0 | 0 | 0 | 0 | 3,159 |
| Fenty Beauty | 없음 | 3 | 1 | 117 | 2 | 4,243 |
| MERIT | 없음 | 2 | 3 | 1 | 0 | 5,694 |
| Stripe | 없음 | 0 | 1 | 2 | 0 | 14,881 |
| Linear | 없음 | 5 | 0 | 2 | 0 | 8,731 |
| Robinhood | 없음 | 0 | 1 | 7 | 2 | 8,150 |
| 토스증권 | 없음 | 2 | 99 | 규칙 2 | 0 | 800 |
| Apple AirPods Pro | 없음 | 3 | 12 | 6 | 16 | 28,988 |
| **이 사이트 홈** | **있음** | 2 | 3 | 규칙 2 | 0 | 6,226 |

문서 간 화면 넘김(@view-transition)과 스크롤 연동 애니메이션은 MDN 기준 2026년 하반기에 모든 주요 브라우저가 지원하는 단계가 됐다.

## 2. 사이트별로 무엇이 다른가

| 사이트 | 그쪽의 강점 | 이 사이트 | 판단 |
|---|---|---|---|
| rhode | 첫 화면이 영상, 제품 줄을 옆으로 넘김 | 정지 제품, 모바일 라인업은 옆으로 넘김 | 영상 저작권이 없어 제품 기울임과 색면 전환으로 대신 |
| Glossier | 브랜드 이름을 화면 밖까지 키운 글자, 흐르는 띠 | 브랜드 이름 최대 132px | 큰 글자는 반영. 흐르는 띠는 숫자를 읽기 어려워 제외 |
| 탬버린즈 | Pretendard, 사진 한 장으로 끝내는 절제 | Pretendard, 색면 하나 | 같은 방향 |
| 논픽션 | 스크롤 연동 규칙 5개로 화면 요소를 움직임 | 제품과 라인업 그림만 움직임 | 반영. 글자는 움직이지 않음 |
| Truekind | 들어올 때 막이 열림, 부드러운 스크롤, 유기적인 모양 | 없음 | 매일 여는 시세 화면이라 기다리게 하는 연출은 제외 |
| AP뷰티 | 영상 7개, 제품 확대 사진 | 없음 | 공식 영상 사용 허락이 있어야 가능 |
| Fenty Beauty | 넘기는 제품 줄이 가장 많음, AI에게 묻기 단추 | 모바일만 넘김, AI 없음 | 넘기기는 모바일에 반영. AI는 서버와 비용이 들어 제외 |
| MERIT | 내 색 찾기 메뉴 | 발색 견본으로 브랜드 고르기 | 투자용 고르기(아래 A3)로 확장 가능 |
| Stripe, Linear | 설명 대신 제품 화면 자체를 크게 보여 줌 | 첫 화면이 제품과 실제 시세 | 같은 방향 |
| Robinhood | 아주 큰 제목, 옆으로 넘기는 종목 카드와 작은 차트 | 큰 제목 있음, 카드에 작은 차트 없음 | 작은 주가선(A2) 추천 |
| 토스증권 | 오른쪽 관심종목 줄, 아래 지수 띠, 목록 옆 차트, 왜 올랐는지 요약, 어디서나 / 검색 | / 종목 검색만 있음 | 가장 배울 것이 많은 곳. 통합 검색(A1), 차트(A2), 관심종목(A4) 추천 |
| Apple | 긴 스크롤 이야기, 영상 16개 | 없음 | 밸류체인 탭 하나에만 시도할 만함(B2) |

## 3. 이번에 넣은 것

| 기능 | 어디 | 근거 |
|---|---|---|
| 화면 넘김 | 여섯 탭. 탭 순서에 따라 왼쪽이나 오른쪽에서 밀려 들어옴. 0.42초 | NN/g 권장 0.1~0.5초 |
| 미리 그려 두기 | 탭에 마우스를 올리면 다음 화면을 준비 | Speculation Rules, 지원 브라우저만 |
| 구역 사이드바 | 다섯 탭과 홈 왼쪽. 보는 구역 표시, 맨 위로 | NN/g: 옆 목차는 붙이고 현재 구역을 표시 |
| 모바일 하단 탭과 구역 줄 | 760px 이하 | 엄지가 닿는 위치 |
| 브랜드 넘기기 | 홈. 단추, 견본, 좌우 방향키, 손가락 밀기 | |
| 제품 기울임과 지연 이동 | 홈, 탭 머리. 마우스와 스크롤에 반응 | |
| 정렬 이동 | 라인업 순서를 바꾸면 제품이 새 자리로 이동 | 무엇이 바뀌었는지 보여 줌 |
| 숫자 굴림 | 시세가 바뀐 자리만 | |

넣지 않은 것: 스크롤을 가로채 한 화면씩 넘기기(NN/g는 사용성을 해친다고 봄), 흐르는 띠, 글자가 떠오르는 효과, 유리 효과.

## 4. 실시간 구조

| 자료 | 만드는 주기 | 화면이 다시 읽는 주기 |
|---|---|---|
| 시세 | 장중 1분마다 실행, 실측 간격은 약 1분 40초 | 홈 30초, 나머지 탭 1분 |
| 기사 | 15분마다(06~23시), 바뀌면 배포 | 1분 |
| 컨콜 노트 | 15분마다 | 1분 |
| 수출, 컨센서스, 재무 | 07:10, 12:10, 20:40 | 1분 |

- 실측(12월 14일 15:25~15:27, 갱신 한 번): 15:25:58에 만든 시세가 25~50초 안에 공개 주소에 올라왔다. 화면이 다시 읽는 간격까지 더하면 화면의 시세는 대략 1~3분 전 값이다. 이때는 동시호가라 에이피알 가격 자체는 그대로였다.
- 그래서 시험용으로 값을 바꿔 흘려 보니 홈 가격표, 섹터, 라인업, 밸류체인 표, 종목 표가 새로고침 없이 바뀌었다. 끊기면 경고가 뜨고 돌아오면 풀린다.
- 밸류체인 탭은 처음 열 때만 시총을 맞추던 것을 고쳤다.
- 초 단위 체결은 아니다. 그렇게 하려면 증권사 실시간 접속을 중계하는 서버가 따로 있어야 한다(GitHub Pages 는 파일만 준다).

## 5. 적용 가능한 기능

A = 바로 할 만함, B = 해볼 만하지만 무거움.

| 순위 | 기능 | 무엇이 좋아지나 | 깃허브 | 크기(gzip) | 라이선스 | 손 |
|---|---|---|---|---|---|---|
| A1 | 통합 검색: 지금은 종목만(이름, 코드, 초성) 찾는다. 탭, 품목, 나라, 기사까지 한 칸에서 | 화면이 여섯 탭으로 나뉜 지금 가장 자주 쓰일 기능 | [krisk/Fuse](https://github.com/krisk/Fuse), 오타까지 찾을 때만 | 9.0KB | Apache-2.0 | 하루 |
| A2 | 작은 주가선과 미리보기: 라인업과 표의 종목에 올리면 3개월 차트 | 클릭 없이 흐름 확인 | [tradingview/lightweight-charts](https://github.com/tradingview/lightweight-charts) 또는 [leeoniya/uPlot](https://github.com/leeoniya/uPlot) | 61.4 또는 21.5KB | Apache-2.0(TradingView 출처 표시 필요), MIT | 하루 |
| A3 | 종목 고르기: 시총, POR, 매출 성장 세 물음으로 좁히기 | MERIT의 색 찾기를 투자용으로 | 필요 없음 | 0 | | 반나절 |
| A4 | 관심종목 줄: 끌어서 순서 바꾸기, 이 기기에 저장 | 토스식 오른쪽 줄 | [SortableJS/Sortable](https://github.com/SortableJS/Sortable) | 14.7KB | MIT | 하루 |
| A5 | 화면 이미지로 저장: 가격표나 차트를 텔레그램용 그림으로 | 공유 | [bubkoo/html-to-image](https://github.com/bubkoo/html-to-image) | 6.5KB | MIT | 반나절 |
| A6 | 앱처럼 설치: 홈 화면 아이콘, 끊겨도 마지막 자료 보기 | 모바일에서 매일 열기 쉬움 | [GoogleChrome/workbox](https://github.com/GoogleChrome/workbox) 또는 직접 | 작음 | MIT | 하루 |
| A7 | 숫자 굴림을 전문 부품으로 교체 | 지금 것보다 매끄러움 | [barvian/number-flow](https://github.com/barvian/number-flow) | 5.9KB | MIT | 한두 시간 |
| B1 | 제품 3D로 돌려 보기 | 브랜드 사이트 느낌이 가장 강해짐 | [google/model-viewer](https://github.com/google/model-viewer) | 282.5KB | Apache-2.0 | 3D 모델이 있어야 함 |
| B2 | 밸류체인 스크롤 이야기: 원료에서 유통까지 제품이 완성됨 | Apple식 설명 | [greensock/GSAP](https://github.com/greensock/GSAP) 또는 지금의 CSS | 27.8KB | GSAP 자체 무료 라이선스 | 이틀 이상 |
| B3 | 처음 쓰는 사람 안내 | 기능 위치 소개 | [kamranahmedse/driver.js](https://github.com/kamranahmedse/driver.js) | 14.8KB | MIT | 혼자 쓰면 필요 낮음 |

빼는 편이 나은 것
- [es-hangul](https://github.com/toss/es-hangul): 초성 검색은 이미 공용 검색에 들어 있다.
- [lenis](https://github.com/darkroomengineering/lenis)(부드러운 스크롤): 표를 훑을 때 답답하다.
- [swiper](https://github.com/nolimits4web/swiper), [embla](https://github.com/davidjerleke/embla-carousel), [auto-animate](https://github.com/formkit/auto-animate), [motion](https://github.com/motiondivision/motion), [atropos](https://github.com/nolimits4web/atropos): 지금 CSS와 브라우저 기능으로 이미 된다.
- [cmdk](https://github.com/pacocoursey/cmdk), [vaul](https://github.com/emilkowalski/vaul): React 전용이다.
- [ninja-keys](https://github.com/ssleptsov/ninja-keys), [vanilla-tilt](https://github.com/micku7zu/vanilla-tilt.js): 2024년 뒤로 갱신이 없다.
- [imgly/background-removal-js](https://github.com/imgly/background-removal-js): AGPL이라 공개 사이트에 조건이 붙는다. 지금은 맥의 기본 기능으로 배경을 지운다.

라이선스, 갱신일, 크기는 2026-12-14 에 GitHub 와 jsDelivr 에서 확인했다. 넣을 때는 버전을 고정하고 파일을 저장소에 같이 둔다.

## 출처

- [Chrome: 문서 간 화면 전환](https://developer.chrome.com/docs/web-platform/view-transitions/cross-document), [MDN @view-transition](https://developer.mozilla.org/en-US/docs/Web/CSS/@view-transition), [MDN animation-timeline](https://developer.mozilla.org/en-US/docs/Web/CSS/animation-timeline)
- NN/g: [목차](https://www.nngroup.com/articles/table-of-contents/), [움직임 길이](https://www.nngroup.com/articles/animation-duration/), [스크롤 가로채기](https://www.nngroup.com/articles/scrolljacking-101/), [스크롤 페이드](https://www.nngroup.com/articles/scroll-fading-101/)
