"""
월간 수출 확정치: 관심 품목 × 회사 지역(export_watch.json) → 월·분기 표, 텔레그램 알림

관세청 시군구 × HS6 수출(db/trade.db, collect_trade.py)에서 품목마다 회사 공장·신고 지역의 금액을 더한다.
- 월: 최근 13개월 금액과 전년 동월비(YoY)·전월비(MoM)
- 분기: 진행 중인 분기(QTD, 들어온 달까지)와 지난 8개 분기, 전년 동기비·전분기비.
  QTD 의 전년비는 작년 같은 달들끼리(10월만 있으면 작년 10월과) 비교한다. 전분기비는 완결 분기만.

확정치는 매월 15일 전후에 올라온다. collect_trade.py 가 전월 확정치를 빠짐없이 받아야(실패 없이 끝난 갱신) trade.db meta 의
complete_ym 이 그 달이 되고, 여기서는 그 달까지만 쓴다(중간에 끊긴 수집으로 반쪽짜리 숫자를 보내지 않게).

알림은 새 달(complete_ym)이 처음 생긴 날 한 번만 보낸다(meta watch_notified). 봇은 @beomjun_consumer_bot(bot.py —
이 폴더 .env 의 CONSUMER_TG_TOKEN·CONSUMER_TG_CHAT). CONSUMER_TG_ENABLED=1 이어야 실제로 보낸다 — 아니면 미리보기만 남긴다.
보내는 것: 회사마다 13개월 막대 차트 사진 한 장(chart — 2026-11-30 사용자 '그래프로 그려서 텔레그램으로') +
품목별로 묶은 '이름 금액' / '(YoY, MoM)' 글(2026-12-12, 의료관광 알림과 같은 양식). run_daily.py 가 사이트 빌드·배포 뒤에 부른다.

  python3 export_watch.py                  # 최신 달 메시지 미리보기 (보내지 않음)
  python3 export_watch.py --notify         # 새 달이면 보낸다 (daily.py 가 수출 통계 수집 뒤에 부른다)
  python3 export_watch.py --notify --force # 이미 보낸 달이어도 다시 보낸다
  python3 export_watch.py --mark 2026-10   # 그 달은 보낸 것으로 표시만 (첫 설정 때 지난 달을 다시 보내지 않게)
  python3 export_watch.py --png out.png    # 차트 사진만 그려 본다 (보내지 않음)
"""

import argparse
import html
import json
import sqlite3
import sys
from pathlib import Path

import requests

import consumer as K
from bot import send, send_photo, tg_target  # noqa: F401  (@beomjun_consumer_bot — 테스트가 W.send 를 바꿔 끼운다)

ROOT = Path(__file__).resolve().parent
CFG = ROOT / 'export_watch.json'
TRADE_DB = ROOT / 'db' / 'trade.db'
PNG = ROOT / 'logs' / 'export_watch.png'      # 보낼 때마다 새로 그린다 (logs/ 는 git 밖)
N_MONTHS, N_QUARTERS = 13, 8


# ------------------------------------------------------------
# 계산
# ------------------------------------------------------------

def load_cfg(path: Path = CFG) -> dict:
    return json.loads(path.read_text(encoding='utf-8'))


def ym_add(ym: str, k: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + k
    return f'{y + m // 12:04d}-{m % 12 + 1:02d}'


def complete_ym(tconn) -> str:
    """빠짐없이 받은 마지막 달. meta complete_ym 이 없으면(예전 DB) 시군구 통계의 마지막 달"""
    row = tconn.execute("SELECT v FROM meta WHERE k = 'complete_ym'").fetchone()
    if row and row[0]:
        return row[0]
    return tconn.execute('SELECT MAX(ym) FROM sgg').fetchone()[0]


def region_series(tconn, hs6: list, regions: list, months: list) -> list:
    """그 지역들 × HS6 들의 월 금액(달러). 시군구 통계가 없는 달은 None, 있는데 그 지역 값이 없으면 0"""
    have = {r[0] for r in tconn.execute(
        'SELECT DISTINCT ym FROM sgg WHERE ym BETWEEN ? AND ?', (months[0], months[-1]))}
    out = {m: (0.0 if m in have else None) for m in months}
    q = (f'SELECT ym, sido, sgg, SUM(usd) FROM sgg WHERE hs6 IN ({",".join("?" * len(hs6))}) AND ym BETWEEN ? AND ? '
         'GROUP BY ym, sido, sgg')
    for ym, sido, sgg, usd in tconn.execute(q, (*hs6, months[0], months[-1])):
        if out.get(ym) is not None and usd and K.region_match(sido, sgg, regions):
            out[ym] += usd
    return [out[m] for m in months]


def ratio(a, b):
    return None if a is None or not b else a / b - 1


def quarter_label(ym: str) -> str:
    return f'{(int(ym[5:7]) - 1) // 3 + 1}Q{ym[2:4]}'


def quarters(months: list, v: list, n: int = N_QUARTERS) -> list:
    """[{q, v, yoy, qoq, qtd, nm}] 최근 분기부터. 진행 중인 분기는 qtd=True, nm=들어온 달 수"""
    by = dict(zip(months, v))
    last = months[-1]
    qi = (int(last[5:7]) - 1) // 3
    q_start = f'{last[:4]}-{qi * 3 + 1:02d}'
    out = []
    for k in range(n + 1):
        s = ym_add(q_start, -3 * k)
        ms = [ym_add(s, i) for i in range(3)]
        got = [m for m in ms if m <= last]
        nm = len(got)
        vals = [by.get(m) for m in got]
        if any(x is None for x in vals):
            break
        cur = sum(vals)
        py = [by.get(ym_add(m, -12)) for m in got]
        yoy = ratio(cur, sum(py)) if all(x is not None for x in py) else None
        out.append({'q': quarter_label(s), 'v': round(cur), 'yoy': yoy, 'qtd': nm < 3, 'nm': nm})
    for i, x in enumerate(out):
        nxt = out[i + 1] if i + 1 < len(out) else None
        x['qoq'] = ratio(x['v'], nxt['v']) if nxt and not x['qtd'] else None
    return out[:n + 1]


def build(tconn, cfg: dict = None) -> dict:
    """화면·메시지에 쓰는 표. 월은 최근 13개월, 분기는 QTD + 8개 분기"""
    cfg = cfg or load_cfg()
    last = complete_ym(tconn)
    span = [ym_add(last, -k) for k in range(12 * 3 + 2, -1, -1)]     # 계산용 3년+ (분기 전년비)
    cats = []
    for c in cfg['cats']:
        items = []
        for it in c['items']:
            v = region_series(tconn, it.get('hs6') or c['hs6'], it['regions'], span)
            cur, prev, py = v[-1], v[-2], v[-13]
            items.append({
                'n': it['n'], 'c': it.get('c'), 'label': it['label'], 'hs6': it.get('hs6') or c['hs6'],
                'usd': cur, 'yoy': ratio(cur, py), 'mom': ratio(cur, prev),
                'm': [None if x is None else round(x) for x in v[-N_MONTHS:]],
                'q': quarters(span, v),
            })
        cats.append({'name': c['name'], 'hs6': c['hs6'], 'items': items})
    return {'last_ym': last, 'months': span[-N_MONTHS:], 'cats': cats, 'link': cfg.get('link')}


# ------------------------------------------------------------
# 메시지
# ------------------------------------------------------------

def _musd(v) -> str:
    return '–' if v is None else f'{v / 1e6:,.1f}백만$'


def _pct(r) -> str:
    """+26% · -3.5% · +103% (100% 넘으면 소수점 없이, .0 은 뗌) — 숫자 알림 공통 규칙(medical_alert 도 이걸 쓴다)"""
    if r is None:
        return '–'
    v = round(r * 100, 0 if abs(r) >= 1 else 1)
    return '0%' if v == 0 else f'{v:+.0f}%' if v == int(v) else f'{v:+.1f}%'


def block(it: dict) -> str:
    """회사 한 칸: 이름 <b>금액</b> / (YoY …, MoM …). 비교할 값이 없는 쪽은 뺀다"""
    notes = [f'{k} {_pct(it[f])}' for k, f in (('YoY', 'yoy'), ('MoM', 'mom')) if it[f] is not None]
    return f'{html.escape(it["n"])} <b>{_musd(it["usd"])}</b>' + (f'\n({", ".join(notes)})' if notes else '')


def message(w: dict) -> str:
    """텔레그램 HTML 본문 (2026-12-12 의료관광·수출 알림과 같은 양식). 회사가 많아 품목 이름 아래로 묶는다.
    지역 이름·비상장 표시는 같이 가는 차트 사진에 있어 글에서는 뺀다"""
    y, m = w['last_ym'][:4], int(w['last_ym'][5:7])
    out = [f'<b>{y}.{m}월 수출 확정치 현황</b> (관세청)']
    out += [f'<b>[{html.escape(c["name"])}]</b>\n' + '\n\n'.join(block(it) for it in c['items']) for c in w['cats']]
    nc = nowcast_lines(w['last_ym'])
    if nc:
        out.append('\n'.join(nc))
    return '\n\n'.join(out + ['※ 회사 공장·신고 지역 수출 기준'])


def nowcast_lines(last_ym: str, path: Path = None, top: int = 5) -> list:
    """종목 탭 추정판(build_consumer → consumer.json 'nowcast')의 요약 — 이번 달 수출로 다시 계산한 분기 매출의 상향·하향 (2026-12-07 사용자 '봇에도 붙여').
    consumer.json 이 이번 달 수출로 빌드된 것일 때만 (run_daily 는 빌드 뒤에 알림을 보낸다). 없으면 []"""
    path = path or ROOT / 'public' / 'data' / 'consumer.json'
    try:
        d = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    b = d.get('nowcast')
    if not b or b.get('last_ym') != last_ym:
        return []
    rows = [s for s in d.get('stocks', []) if s.get('nc') and s['nc']['q'] == b['q']]
    shown = [s for s in rows if s['nc']['est'] is not None]
    if not shown:
        return []
    base, est = sum(s['nc']['base'] for s in shown), sum(s['nc']['est'] for s in shown)
    q = f"{b['q'][2:4]}년 {b['q'][5]}분기"
    done = sum(1 for x in b['progress'] if x['done'])
    out = [f'<b>[수출로 본 {q} 매출]</b>',
           f"{len(shown)}곳 중 <b>{sum(1 for s in shown if s['nc']['yoy'] >= 0)}곳 증가</b>",
           f"(합계 YoY {_pct(est / base - 1 if base else None)}, {int(last_ym[5:7])}월까지 {done}/3개월)"]
    revs = [s for s in rows if s['nc'].get('rev') and abs(s['nc']['rev']['chg']) >= b.get('rev_min', 0.02)]
    ups = sorted((s for s in revs if s['nc']['rev']['chg'] > 0), key=lambda s: -s['nc']['rev']['chg'])[:top]
    dns = sorted((s for s in revs if s['nc']['rev']['chg'] < 0), key=lambda s: s['nc']['rev']['chg'])[:top]
    item = lambda s: f"{html.escape(s['n'])} {_pct(s['nc']['rev']['chg'])}"
    out += [f"{k} {', '.join(item(s) for s in v)}" for k, v in (('상향', ups), ('하향', dns)) if v]     # 없으면 줄을 뺀다
    if b.get('mix'):
        out.append('화장품은 직전 분기 흐름과 섞은 값')
    return out


# ------------------------------------------------------------
# 차트 사진
# ------------------------------------------------------------

# dataviz 기본 팔레트: 한 색(파랑)의 단계로 '지난달들 / 작년 같은 달 / 이번 달'만 가른다. 글자는 잉크색만
INK, INK2, MUTED, BASE, SURFACE = '#0b0b0b', '#52514e', '#898781', '#c3c2b7', '#fcfcfb'
BAR, BAR_PY, BAR_NOW = '#b7d3f6', '#6da7ec', '#2a78d6'


def _font():
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    for d in (Path.home() / 'Library/Fonts', Path('/Library/Fonts')):       # Pretendard 는 matplotlib 캐시에 없어 직접 올린다
        for f in d.glob('Pretendard-*.otf') if d.exists() else ():
            if f.stem.split('-')[-1] in ('Regular', 'Medium', 'Bold'):
                font_manager.fontManager.addfont(str(f))
    names = {f.name for f in font_manager.fontManager.ttflist}
    fam = next((n for n in ('Pretendard', 'Apple SD Gothic Neo', 'AppleGothic', 'NanumGothic') if n in names), None)
    if fam:
        plt.rcParams['font.family'] = fam
    plt.rcParams['axes.unicode_minus'] = False


def _delta(label: str, r) -> str:
    return f'{label} –' if r is None else f'{label} {"▲" if r >= 0 else "▼"}{abs(r) * 100:.0f}%'


def chart(w: dict, path: Path = PNG, cols: int = 3) -> Path:
    """회사(품목 × 지역)마다 작은 막대 차트 — 최근 13개월, 진한 막대 = 이번 달, 점선 = 작년 같은 달(첫 막대).
    값 축은 칸마다 따로(회사 크기가 수십 배 차이) — 금액은 칸 제목의 숫자로 읽는다"""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    _font()
    items = [(c['name'], it) for c in w['cats'] for it in c['items']]
    rows = -(-len(items) // cols)
    head, foot, row_h = 1.55, 0.5, 1.7                       # 인치: 머리글, 바닥글, 한 줄(칸 제목 두 줄 + 막대)
    H = head + foot + row_h * rows
    fig, axes = plt.subplots(rows, cols, figsize=(12, H), dpi=140, squeeze=False)
    fig.patch.set_facecolor(SURFACE)
    y, m = w['last_ym'][:4], int(w['last_ym'][5:7])
    fig.subplots_adjust(left=0.03, right=0.97, top=1 - head / H, bottom=foot / H, hspace=0.95, wspace=0.16)
    fig.text(0.03, 1 - 0.38 / H, f'{y}년 {m}월 수출 확정치', fontsize=19, fontweight='bold', color=INK, va='center')
    fig.text(0.03, 1 - 0.74 / H,
             f'관심 품목 × 회사 공장·신고 지역(관세청 시군구 × HS6) · 백만달러 · 진한 막대 = {m}월, 점선 = 작년 {m}월',
             fontsize=10.5, color=INK2, va='center')
    fig.text(0.03, 0.16 / H, "자료: 관세청 수출입 무역통계(공공데이터포털) · Beom's Consumer", fontsize=8.5, color=MUTED)
    months = w['months']
    for k, ax in enumerate(axes.flat):
        if k >= len(items):
            ax.axis('off')
            continue
        cat, it = items[k]
        v = [0 if x is None else x / 1e6 for x in it['m']]
        colors = [BAR_PY] + [BAR] * (len(v) - 2) + [BAR_NOW]
        ax.set_facecolor(SURFACE)
        ax.bar(range(len(v)), v, width=0.74, color=colors, linewidth=0)
        if it['m'][0] is not None:
            ax.axhline(v[0], color=INK2, lw=0.8, ls=(0, (2, 2)), zorder=0)
        ax.set_ylim(0, max(max(v), 0.1) * 1.12)
        ax.set_xlim(-0.6, len(v) - 0.4)
        for side in ('top', 'right', 'left'):
            ax.spines[side].set_visible(False)
        ax.spines['bottom'].set_color(BASE)
        ax.set_yticks([])
        ax.set_xticks([0, len(v) - 1], [f'{months[0][2:4]}.{months[0][5:]}', f'{months[-1][2:4]}.{months[-1][5:]}'])
        ax.tick_params(axis='x', length=0, labelsize=8, colors=MUTED, pad=2)
        name = it['n'] + ('' if it['c'] else ' (비상장)')
        ax.text(0, 1.42, name, transform=ax.transAxes, fontsize=11.5, fontweight='bold', color=INK, va='bottom')
        ax.text(0, 1.08, f'{cat} · {it["label"]}', transform=ax.transAxes, fontsize=8.5, color=MUTED, va='bottom')
        val = '–' if it['usd'] is None else f'{it["usd"] / 1e6:,.1f}'
        ax.text(1, 1.42, val, transform=ax.transAxes, fontsize=12, fontweight='bold', color=INK, va='bottom', ha='right')
        ax.text(1, 1.08, f'{_delta("YoY", it["yoy"])} · {_delta("MoM", it["mom"])}', transform=ax.transAxes,
                fontsize=8.5, color=INK2, va='bottom', ha='right')
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=SURFACE, metadata={'Software': None})     # 그림 파일에 라이브러리 이름을 남기지 않는다
    plt.close(fig)
    return path


# ------------------------------------------------------------
# 보내기
# ------------------------------------------------------------

def get_meta(tconn, k: str):
    row = tconn.execute('SELECT v FROM meta WHERE k = ?', (k,)).fetchone()
    return row[0] if row else None


def set_meta(tconn, k: str, v: str) -> None:
    tconn.execute('INSERT OR REPLACE INTO meta VALUES (?, ?)', (k, v))
    tconn.commit()


def notify(tconn, force: bool = False, log=print) -> int:
    """새 달이면 보내고 0. 보낼 것 없으면 0, 설정이 꺼져 있으면 4, 실패 1"""
    w = build(tconn)
    done = get_meta(tconn, 'watch_notified')
    if not force and done and w['last_ym'] <= done:
        log(f'수출 알림: {w["last_ym"]} 은 이미 보냈다')
        return 0
    text = message(w)
    token, chat, enabled = tg_target()
    if not (enabled and token and chat):
        log(f'수출 알림: 보내기가 꺼져 있다 (.env CONSUMER_TG_ENABLED=1, CONSUMER_TG_TOKEN, CONSUMER_TG_CHAT). 미리보기:\n{text}')
        return 4
    png = None
    try:
        png = chart(w)
    except Exception as e:                                   # 그림이 안 그려져도 표 글은 보낸다
        log(f'수출 알림: 차트를 못 그림 — 글만 보낸다 ({e})')
    y, m = w['last_ym'][:4], int(w['last_ym'][5:7])
    try:
        if png:
            send_photo(png, f'<b>{y}.{m}월 수출 확정치</b> (회사별 13개월)', token, chat)
        send(text, token, chat)
    except (requests.RequestException, RuntimeError, OSError) as e:
        log(f'수출 알림 실패: {e}')
        return 1
    set_meta(tconn, 'watch_notified', w['last_ym'])
    log(f'수출 알림: {w["last_ym"]} 보냄')
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--notify', action='store_true')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--mark')
    ap.add_argument('--png')
    a = ap.parse_args()
    if not TRADE_DB.exists():
        print('수출 통계 DB 가 아직 없습니다 (collect_trade.py 먼저). 건너뜁니다.')
        return 4
    tconn = sqlite3.connect(str(TRADE_DB), timeout=60)
    if a.mark:
        set_meta(tconn, 'watch_notified', a.mark)
        print(f'{a.mark} 을 보낸 것으로 표시했다')
        return 0
    if a.png:
        print(chart(build(tconn), Path(a.png)))
        return 0
    if a.notify:
        return notify(tconn, a.force)
    print(message(build(tconn)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
