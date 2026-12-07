"""
Beomjun Consumer 봇(@beomjun_consumer_bot) — 다올 @alexppark 채널처럼 소비재 글을 정해진 때에 보낸다 (2026-11-26).

채널의 글 유형을 이 사이트 데이터로 다시 만든 것이다(숫자·문장은 그 채널에서 가져오지 않는다):
  데일리 브리프   평일 아침 1회  섹터 시총 변화, 화장품은 브랜드·ODM·용기·유통/원료 묶음별 전 종목, 식음료·미용 의료는 오른·내린 종목,
                                 IR 공시, 새 컨콜 노트 제목, 최근 수출 요점   ← consumer.json·범스보드 quotes.json
  뉴스 모음       매일 아침 1회  전날 화장품·식음료·미용 의료 기사 제목·링크                             ← news.json (collect_news.py)
  주간 모멘텀     토요일 아침    추정치 1개월 × 주가 1개월로 나눈 관심 종목                              ← consumer.json mom (momentum.py)
  매시 시세       평일 10~15시 매시 한 번  섹터·화장품 묶음 전 종목·식음료/미용 의료 오른·내린 종목(장중 시세, 시총은 현재가로 환산)
                 ← 범스보드 live.py 가 매분 장중 시세를 받은 뒤 그 시각 첫 10분 안에 'hourly' 로 부른다 (2026-12-02 사용자 요청)
  (이미 있는 것)  월간 수출 확정치 export_watch.py · 월간 의료관광 medical_alert.py · 실적 공시 속보(범스보드 earn_alert.py)
보내기는 bot.py(설정 CONSUMER_TG_*). 같은 글은 db/bot.db 의 sent 표로 한 번만 보낸다. 꺼져 있으면 미리보기만 찍고 4.

  python3 consumer_bot.py setup [--test]   # 토큰 확인 → 봇에게 /start 보낸 대화를 찾아 CONSUMER_TG_CHAT 에 적음 (--test: 확인 글 1통)
  python3 consumer_bot.py daily            # run_daily.py 가 부른다: 때가 된 글만 (평일 아침 브리프·매일 아침 뉴스·토요일 모멘텀)
  python3 consumer_bot.py brief|news|weekly [--dry] [--force]   # 하나만 (dry = 미리보기, force = 이미 보냈어도)
  python3 consumer_bot.py hourly [--dry] [--force]              # 매시 시세 (평일 10~15시, 오늘 시세가 15분 안일 때만)
"""
import html
import json
import re
import sqlite3
import sys
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path

import requests

import bot
import dash

ROOT = dash.ROOT
DATA = ROOT / 'public' / 'data'
DB = ROOT / 'db' / 'bot.db'
SITE = 'https://kimbob0604-cmyk.github.io/beoms-consumer/'
MORNING_END = 13                 # 이 시각 전까지만 '아침 글'을 보낸다 (맥이 자서 늦게 돌면 그날 것은 건너뜀)
WD = '월화수목금토일'
SECTORS = ['화장품', '식음료', '미용 의료·의료기기']
# 뉴스 모음에서 뺄 제목 — 종목 이름만 걸린 잡음(채용·브랜드평판 순위·지수 인버스 ETF·항암 신약 등 소비재와 먼 기사). 사이트 뉴스 칸에는 그대로 둔다
NEWS_NOISE = ('브랜드평판', '채용', '인버스', '부고', '[인사]', '[포토]', '항암', '코스피 마감', '코스닥 마감')
esc = html.escape


# ---------- 공통 ----------
def load(name: str, folder: Path = DATA):
    p = folder / name
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else None


def connect(path: Path = DB):
    path.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(str(path), timeout=30)
    c.execute('CREATE TABLE IF NOT EXISTS sent (k TEXT PRIMARY KEY, at TEXT)')
    return c


def was_sent(c, k: str) -> bool:
    return c.execute('SELECT 1 FROM sent WHERE k=?', (k,)).fetchone() is not None


def mark(c, k: str) -> None:
    c.execute('INSERT OR REPLACE INTO sent VALUES (?, ?)', (k, datetime.now().isoformat(timespec='seconds')))
    c.commit()


def md(d: str) -> str:
    """2026-11-26 → 11/26(목)"""
    x = date.fromisoformat(d[:10])
    return f'{x.month}/{x.day}({WD[x.weekday()]})'


def eok(v) -> str:
    if v is None:
        return '–'
    return f'{v / 10000:.1f}조' if abs(v) >= 10000 else f'{v:,.0f}억'


def pct(v, nd: int = 1, scale: float = 100) -> str:
    return '–' if v is None else f'{v * scale:+.{nd}f}%'


# ---------- 데일리 브리프 ----------
# 2026-11-26 사용자 '메시지가 난잡하다' → 섹션 제목만 굵게, 한 줄에 하나, 항목 수를 줄였다
SHORT = {'미용 의료·의료기기': '미용의료'}
HOURS = range(10, 16)            # 매시 시세 글: 평일 10·11·12·13·14·15시 (2026-12-02 사용자)
FRESH = timedelta(minutes=15)    # 시세가 이보다 오래됐으면 매시 글을 보내지 않는다 (휴장일·수집이 멈춘 때 옛 숫자를 보내지 않게)
CLOSE = '15:30'                  # 이 시각 전 시세는 '장중', 뒤는 '종가'
TOP = 3                          # 식음료·미용 의료의 오른·내린 종목 수
# 2026-12-02 사용자: 화장품은 섹터 전체 상승·하락 대신 브랜드(에이피알·달바·아모레·아로마티카·동국제약 …)·ODM(콜마·코스맥스·코스메카·
# 한국화장품제조·제닉 …)·용기(펌텍코리아 …)로 묶어서. 묶음은 consumer_assets.json 의 stage(밸류체인 단계)
COSMETIC_GROUPS = [('브랜드', ('브랜드',)), ('ODM', ('ODM·OEM',)), ('용기', ('용기·부자재',)), ('유통·원료', ('유통·플랫폼', '원료·소재'))]


def quotes() -> dict:
    """범스보드 quotes.json {코드: [가격, 등락률%]} 과 시세 날짜"""
    q = load('quotes.json', dash.DASH_DATA) or {}
    return {k: v for k, v in q.items() if not k.startswith('_')}, q.get('_d')


def quote_time():
    """quotes.json 을 받은 시각 'YYYY-MM-DDTHH:MM:SS' (없으면 None)"""
    return (load('quotes.json', dash.DASH_DATA) or {}).get('_t')


def asof(qd: str, qt) -> str:
    """시세 기준 — 그날 15:30 전에 받은 것이면 '12/2(수) 11:22 기준(장중)', 아니면 '12/2(수) 종가'
    (2026-12-02 사용자: 장중에 보낸 브리프가 '종가'로 나왔다)"""
    if qt and qt[:10] == qd and qt[11:16] < CLOSE:
        return f'{md(qd)} {qt[11:16]} 기준(장중)'
    return f'{md(qd)} 종가'


def live_stocks(data: dict, q: dict) -> list:
    """시총 있는 종목 + 최신 시세: 등락률은 quotes 것, 시총은 빌드 때 시총 × 현재가 ÷ 빌드 때 가격"""
    out = []
    for s in data['stocks']:
        if not s.get('mc'):
            continue
        s = dict(s)
        if s['c'] in q and q[s['c']][1] is not None:
            s['ch'] = q[s['c']][1]
            if q[s['c']][0] and s.get('p'):
                s['mc'] = s['mc'] * q[s['c']][0] / s['p']
        out.append(s)
    return out


def price_rows(stocks: list) -> list:
    """섹터 시총 가중 한 줄 + 화장품 묶음별 전 종목 + 식음료·미용 의료 오른·내린 종목 (브리프·매시 시세가 같이 쓴다)"""
    out = []
    sec = []
    for name in SECTORS:
        ss = [s for s in stocks if s['sector'] == name and s.get('ch') is not None]
        tot = sum(s['mc'] for s in ss)
        if tot:
            sec.append(f'{SHORT.get(name, name)} {sum(s["mc"] * s["ch"] for s in ss) / tot:+.1f}%')
    if sec:
        out += ['', '<b>섹터 (시총 가중)</b>', ' · '.join(sec)]
    row = lambda s: f'{esc(s["n"])} {s["ch"]:+.1f}%  <i>{eok(s["mc"])}</i>'  # noqa: E731
    for label, stages in COSMETIC_GROUPS:              # 화장품: 묶음마다 전 종목(시총 큰 순), 제목 옆은 묶음 시총 가중 등락률
        ss = sorted([s for s in stocks if s['sector'] == '화장품' and s.get('stage') in stages and s.get('ch') is not None],
                    key=lambda s: -s['mc'])
        if ss:
            w = sum(s['mc'] * s['ch'] for s in ss) / sum(s['mc'] for s in ss)
            out += ['', f'<b>화장품 · {label}</b> {w:+.1f}%', *[row(s) for s in ss]]
    for name in SECTORS[1:]:                           # 식음료·미용 의료: 시총 1,000억 이상에서 오른·내린 종목
        big = [s for s in stocks if s['sector'] == name and s.get('ch') is not None and s['mc'] >= 1000]
        up = sorted([s for s in big if s['ch'] > 0], key=lambda s: -s['ch'])[:TOP]
        dn = sorted([s for s in big if s['ch'] < 0], key=lambda s: s['ch'])[:TOP]
        rows = [row(s) for s in up] + (['─'] if up and dn else []) + [row(s) for s in dn]
        if rows:
            out += ['', f'<b>{SHORT.get(name, name)} 상승·하락</b>', *rows]
    return out


def hourly_text(data: dict, q: dict, qd: str, qt, now: datetime) -> str:
    """매시 시세 글 — 브리프의 시세 칸만(공시·컨콜·수출 요점은 아침 브리프에)"""
    out = [f'📈 <b>소비재 시세</b> {md(now.date().isoformat())} {now.hour}시', f'<i>시세 {asof(qd, qt)} · 시총은 현재가로 환산</i>']
    out += price_rows(live_stocks(data, q))
    out += ['', f'🔗 <a href="{SITE}stocks.html">종목 탭</a>']
    return '\n'.join(out)


def ym_short(ym: str) -> str:
    return f'{ym[2:4]}.{ym[5:]}'


def brief_text(data: dict, q: dict, qd: str | None, calls: dict | None, today: date, qt=None) -> str:
    stocks = live_stocks(data, q)                      # quotes 가 더 새로우면 그 등락률·시총
    out = [f'📊 <b>소비재 데일리</b> {md(today.isoformat())}',
           f'<i>시세 {asof(qd or data["date"], qt)} · 수출 {ym_short(data["last_ym"])}월</i>']

    def section(title: str, rows: list):
        if rows:
            out.extend(['', f'<b>{title}</b>', *rows])

    out += price_rows(stocks)
    since = (today - timedelta(days=3 if today.weekday() == 0 else 1)).isoformat()
    irs = {}                                           # 회사당 한 줄, 이름에 가장 최근 공시 링크
    for x in data.get('ir', []):
        if x['d'] >= since:
            irs.setdefault(x['c'], []).append(x)
    ir_rows = []
    for xs in sorted(irs.values(), key=lambda v: max(x['d'] for x in v), reverse=True)[:6]:
        x = max(xs, key=lambda x: (x['d'], x['no']))
        ir_rows.append(f'<a href="https://dart.fss.or.kr/dsaf001/main.do?rcpNo={x["no"]}">{esc(x["n"])}</a> {x["d"][5:].replace("-", "/")}'
                       + (f' <i>({len(xs)}건)</i>' if len(xs) > 1 else ''))
    section('IR 공시', ir_rows)
    if calls:                                          # 새 컨콜 노트 — 공개용 사본(1:1 제외)의 제목만
        names = {s['c']: s['n'] for s in data['stocks']}
        new = sorted(((c, n) for c, ns in calls.get('calls', {}).items() for n in ns if n.get('d', '') >= since),
                     key=lambda x: x[1]['d'], reverse=True)[:4]
        section('새 컨콜 노트', [f'{esc(names.get(c, c))} — {esc(n["t"][:40])}' for c, n in new])
    gs = sorted([g for g in data['groups'] if not g.get('mixed') and (g.get('usd12') or 0) >= 5e7 and g.get('yoy3') is not None],
                key=lambda g: -g['yoy3'])
    if gs:                                             # 최근 확정 수출: 3개월 전년비 상·하위
        rows = ['▲ ' + ' · '.join(f'{esc(g["label"])} {pct(g["yoy3"], 0)}' for g in gs[:3])]
        if len(gs) > 5:
            rows.append('▼ ' + ' · '.join(f'{esc(g["label"])} {pct(g["yoy3"], 0)}' for g in gs[-2:][::-1]))
        section(f'수출 {ym_short(data["last_ym"])}월 · 3개월 전년비', rows)
    out += ['', f'🔗 <a href="{SITE}">Beom\'s Consumer</a>']
    return '\n'.join(out)


# ---------- 뉴스 모음 ----------
def short_title(t: str, n: int = 46) -> str:
    t = re.sub(r'\s*(\.\.\.|…)\s*$', '', t.strip())
    return t if len(t) <= n else t[:n - 1].rstrip() + '…'


def news_text(news: dict, day: str, per_sector: int = 6) -> str | None:
    items = [x for x in news.get('items', []) if x['d'][:10] == day and not any(w in x['t'] for w in NEWS_NOISE)]
    if not items:
        return None
    seen, out = set(), [f'📰 <b>소비재 뉴스</b> {md(day)}', f'<i>{len(items)}건 중 분야별 {per_sector}건 · 관심 종목 기사 먼저</i>']
    for sec in SECTORS:
        xs = [x for x in items if sec in x.get('sec', []) and x['t'] not in seen]
        xs.sort(key=lambda x: (-len(x.get('cs', [])), x['d']))
        if not xs:
            continue
        out += ['', f'<b>{SHORT.get(sec, sec)}</b>']
        for x in xs[:per_sector]:
            seen.add(x['t'])
            out.append(f'· <a href="{esc(x.get("nv") or x["link"])}">{esc(short_title(x["t"]))}</a>')
    out += ['', f'🔗 <a href="{SITE}">전체 뉴스는 사이트 오늘 탭</a>']
    return '\n'.join(out)


# ---------- 주간 모멘텀 ----------
def weekly_text(data: dict, per_class: int = 5) -> str | None:
    m = data.get('mom')
    if not m or not m.get('rows'):
        return None
    cls = dict(m['classes'])
    hint = {'up': '추정↑ 주가↑', 'lead': '추정↑ 주가↓', 'hold': '추정↓ 주가↑', 'down': '추정↓ 주가↓'}
    out = [f'📈 <b>주간 모멘텀</b> {md(m["date"])} 기준', '<i>내년 영업이익 컨센 1개월 변화 × 주가 1개월</i>']
    for k in ('up', 'lead', 'hold', 'down'):
        rs = sorted([r for r in m['rows'] if r.get('k') == k], key=lambda r: -(r.get('mc') or 0))
        if not rs:
            continue
        out += ['', f'<b>{cls[k]} {len(rs)}</b> <i>{hint[k]}</i>']
        out += [f'{esc(r["n"])}  추정 {pct(r.get("em1"))} · 주가 {pct(r.get("r1m"), 0)}' for r in rs[:per_class]]
        if len(rs) > per_class:
            out.append(f'<i>외 {len(rs) - per_class}종목</i>')
    lo = [r for r in m['rows'] if (r.get('rsi') or 50) <= 30]
    hi = [r for r in m['rows'] if (r.get('rsi') or 50) >= 70]
    rsi = []
    if lo:
        rsi.append('과매도(30↓) ' + ' · '.join(f'{esc(r["n"])} {r["rsi"]:.0f}' for r in lo))
    if hi:
        rsi.append('과열(70↑) ' + ' · '.join(f'{esc(r["n"])} {r["rsi"]:.0f}' for r in hi))
    if rsi:
        out += ['', '<b>RSI</b>', *rsi]
    if m.get('cns_date') and m.get('date') and (date.fromisoformat(m['date']) - date.fromisoformat(m['cns_date'])).days > 7:
        out += ['', f'⚠ 컨센서스가 {m["cns_date"]} 에 멈춰 있어 추정 변화가 0 으로 보일 수 있습니다.']
    out += ['', f'🔗 <a href="{SITE}stocks.html">종목 탭</a>']
    return '\n'.join(out)


# ---------- 보내기 ----------
def deliver(c, key: str, text: str | None, dry: bool, force: bool, log=print) -> int:
    """0 보냄·보낼 것 없음 · 4 꺼짐(미리보기) · 1 실패"""
    if not text:
        log(f'{key}: 보낼 내용 없음')
        return 0
    if not force and not dry and was_sent(c, key):
        log(f'{key}: 이미 보냄')
        return 0
    token, chat, enabled = bot.tg_target()
    if dry or not (enabled and token and chat):
        log(f'--- {key} 미리보기' + ('' if dry else ' (보내기 꺼짐 — .env CONSUMER_TG_ENABLED=1·TOKEN·CHAT)') + f'\n{text}\n')
        return 0 if dry else 4
    try:
        bot.send(text, token, chat)
    except (requests.RequestException, RuntimeError) as e:
        log(f'{key}: 실패 {e}')
        return 1
    mark(c, key)
    log(f'{key}: 보냄')
    return 0


def jobs(now: datetime) -> list:
    """지금 때가 된 글 [(종류, 열쇠)]"""
    if now.hour >= MORNING_END:
        return []
    d = now.date()
    out = []
    if d.weekday() < 5:
        out.append(('brief', f'brief:{d}'))
    out.append(('news', f'news:{d - timedelta(days=1)}'))           # 전날 기사
    if d.weekday() == 5:
        y, w, _ = d.isocalendar()
        out.append(('weekly', f'weekly:{y}-W{w:02d}'))
    return out


def text_for(kind: str, today: date):
    data = load('consumer.json')
    if kind == 'brief':
        q, qd = quotes()
        return brief_text(data, q, qd, load('consumer_calls_pub.json'), today, quote_time()) if data else None
    if kind == 'news':
        n = load('news.json')
        return news_text(n, (today - timedelta(days=1)).isoformat()) if n else None
    if kind == 'weekly':
        return weekly_text(data) if data else None
    raise SystemExit(f'모르는 글 종류: {kind}')


def hourly(c, now: datetime, dry: bool = False, force: bool = False, log=print) -> int:
    """평일 10~15시 그 시각 한 번. 오늘 시세가 15분 안에 받은 것이 아니면(휴장일·수집 멈춤) 보내지 않는다"""
    if not force and (now.weekday() >= 5 or now.hour not in HOURS):
        log('매시 시세: 보낼 시각이 아님 (평일 10~15시)')
        return 0
    data = load('consumer.json')
    q, qd = quotes()
    qt = quote_time()
    if not force and (not data or qd != now.date().isoformat() or not qt or now - datetime.fromisoformat(qt) > FRESH):
        log(f'매시 시세: 오늘 장중 시세가 없거나 오래됨 (시세 {qt}) — 휴장일이거나 수집이 멈춤, 건너뜀')
        return 0
    return deliver(c, f'hourly:{now.date()}:{now.hour:02d}', hourly_text(data, q, qd, qt, now), dry, force, log)


def setup(test: bool) -> int:
    token = bot.setting('CONSUMER_TG_TOKEN')
    if not token:
        print(f'CONSUMER_TG_TOKEN 이 비어 있다 — {bot.ENV} 에 BotFather 토큰을 넣는다')
        return 2
    me = bot.api(token, 'getMe')
    print(f'봇 확인: @{me["username"]} ({me["first_name"]})')
    chat = bot.setting('CONSUMER_TG_CHAT')
    if not chat:
        ups = bot.api(token, 'getUpdates')
        chats = [u.get('message', u.get('channel_post', u.get('my_chat_member', {}))).get('chat') for u in ups]
        chats = [x for x in chats if x]
        if not chats:
            print('대화를 못 찾았다 — 텔레그램에서 봇에게 /start 를 보내거나(1:1), 채널에 봇을 관리자로 넣고 글을 하나 올린 뒤 다시 실행')
            return 3
        x = chats[-1]
        bot.set_env('CONSUMER_TG_CHAT', str(x['id']))
        chat = str(x['id'])
        print(f'보낼 방: {x.get("type")} · {x.get("title") or x.get("first_name") or x.get("username") or ""} → .env CONSUMER_TG_CHAT 에 적음')
    else:
        print('보낼 방: .env 의 CONSUMER_TG_CHAT 그대로')
    if test:
        bot.send(f'<b>[Beomjun Consumer]</b> 연결 확인 — {datetime.now():%m/%d %H:%M}\n이 방으로 데일리 브리프·뉴스 모음·주간 모멘텀·월간 수출 확정치·의료관광·실적 속보가 옵니다.\n🔗 {SITE}',
                 token, chat)
        print('확인 글을 보냈다')
    return 0


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2
    cmd, dry, force = args[0], '--dry' in args, '--force' in args
    if cmd == 'setup':
        return setup('--test' in args)
    c = connect()
    now = datetime.now()
    if cmd == 'hourly':
        return hourly(c, now, dry, force)
    todo = jobs(now) if cmd == 'daily' else [(cmd, f'{cmd}:{now.date() if cmd != "news" else now.date() - timedelta(days=1)}')]
    if cmd == 'daily' and not todo:
        print(f'아침 글 시간({MORNING_END}시 전)이 아니라 건너뜀')
        return 0
    codes = [deliver(c, key, text_for(kind, now.date()), dry, force) for kind, key in todo]
    return 1 if 1 in codes else 4 if 4 in codes else 0


if __name__ == '__main__':
    sys.exit(main())
