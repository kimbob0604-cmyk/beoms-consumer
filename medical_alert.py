"""
월간 외국인 의료관광 소비 알림 — 데이터랩에 새 달이 들어오면 한 번 텔레그램으로 (다올 박종현 '의료관광 소비 금액 현황' 모양)

collect_medical.py 가 받은 db/trade.db 의 med 표(글로벌 = 외국인 전체)에서
- 글: 'YYYY.M월 의료관광 소비 금액 현황' 뒤 칸마다 '이름 금액' / '(YoY …, MoM …)' 두 줄 + 빈 줄
  (전체 의료관광 → 피부과·성형외과·약국 → 국적 위 3개)
- 차트 두 장(다올 색): 진료과별 월 소비 2018~ 쌓은 막대, 피부과 국적별(일본·중국·기타) 2024~ 쌓은 막대. 단위 십억원
묶음 사진 한 통(첫 장 아래 글)으로 보낸다. 그림이 안 그려지면 글만. 처음 돌릴 때는 지금 있는 마지막 달을 보낸 것으로 표시만 한다.

  python3 medical_alert.py            # 미리보기 (글 출력, 차트는 logs/medical_*.png)
  python3 medical_alert.py --notify   # 새 달이면 보낸다 (run_daily.py 가 의료 소비 수집 뒤에 부른다)
"""

import argparse
import html
import sqlite3
import sys
from pathlib import Path

import requests

from bot import send, send_album, tg_target          # @beomjun_consumer_bot

ROOT = Path(__file__).resolve().parent
TRADE_DB = ROOT / 'db' / 'trade.db'
PNG_DEPT = ROOT / 'logs' / 'medical_dept.png'      # 보낼 때마다 새로 그린다 (logs/ 는 git 밖)
PNG_SKIN = ROOT / 'logs' / 'medical_skin.png'
CATS = ('피부과', '성형외과', '약국')
TOP = 3                                            # 국적 위 몇 개
# 차트 1 쌓는 순서(아래→위)와 색 — 다올 그림 범례 순서·색을 따른다. 한약방은 한의학과에 더한다
DEPT = (('대학/종합병원', '#d0cece'), ('성형외과', '#9dc3e6'), ('안과', '#a9805b'), ('약국', '#000000'),
        ('치과', '#d9c8b4'), ('피부과', '#404040'), ('한의학과', '#8c8c8c'))
SKIN = (('일본', '#d9d9d9'), ('중국', '#9dc3e6'), ('기타', '#a67c52'))
SKIN_FROM = '2024-01'
SRC = '자료: 한국관광 데이터랩(외국인 카드 결제)'


def ym_add(ym: str, k: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + k
    return f'{y + m // 12:04d}-{m % 12 + 1:02d}'


def won(x) -> str:
    return f'{round(x / 1e8):,}억원'


def pct(a, b) -> str:
    """+26% · -3.5% · +103% (100% 넘으면 소수점 없이, .0 은 뗌) — 범스 PQC export_bot 과 같은 규칙"""
    if not a or not b:
        return None
    x = a / b - 1
    v = round(x * 100, 0 if abs(x) >= 1 else 1)
    return '0%' if v == 0 else f'{v:+.0f}%' if v == int(v) else f'{v:+.1f}%'


def block(name: str, a, py, prev) -> str:
    notes = [f'{k} {v}' for k, v in (('YoY', pct(a, py)), ('MoM', pct(a, prev))) if v]
    return f'{html.escape(name)} <b>{won(a)}</b>' + (f'\n({", ".join(notes)})' if notes else '')


def build(conn) -> dict:
    last = conn.execute("SELECT MAX(ym) FROM med WHERE nat_cd = '000'").fetchone()[0]
    if not last:
        return None
    g = {}
    for ym, cat, amt in conn.execute("SELECT ym, cat, amt FROM med WHERE nat_cd = '000'"):
        g.setdefault(ym, {})[cat] = amt or 0
    tot = {ym: sum(v.values()) for ym, v in g.items()}
    prev, py = ym_add(last, -1), ym_add(last, -12)
    nat = {}
    for ym, nm, amt in conn.execute("SELECT ym, nat, SUM(amt) FROM med WHERE nat_cd NOT IN ('000', '999') AND ym IN (?, ?, ?) GROUP BY ym, nat",
                                    (last, prev, py)):
        nat.setdefault(nm, {})[ym] = amt
    top = sorted(nat.items(), key=lambda kv: -(kv[1].get(last) or 0))[:TOP]
    skin = {}                                          # 피부과 국적별: 일본·중국·기타(= 글로벌 − 일본 − 중국)
    for ym, nm, amt in conn.execute("SELECT ym, nat, amt FROM med WHERE cat = '피부과' AND ym >= ? AND nat IN ('일본', '중국')", (SKIN_FROM,)):
        skin.setdefault(ym, {})[nm] = amt or 0
    for ym, d in skin.items():
        d['기타'] = max(g.get(ym, {}).get('피부과', 0) - d.get('일본', 0) - d.get('중국', 0), 0)
    return {'last': last, 'prev': prev, 'py': py, 'g': g, 'tot': tot, 'top': top, 'skin': skin}


def message(w: dict) -> str:
    last, prev, py, g, tot = w['last'], w['prev'], w['py'], w['g'], w['tot']
    cur = g.get(last, {})
    out = [f'<b>{last[:4]}.{int(last[5:])}월 의료관광 소비 금액 현황</b>',
           block('전체 의료관광', tot.get(last), tot.get(py), tot.get(prev))]
    out += [block(c, cur[c], g.get(py, {}).get(c), g.get(prev, {}).get(c)) for c in CATS if cur.get(c)]
    out += [block(f'{nm}인', v.get(last), v.get(py), v.get(prev)) for nm, v in w['top'] if v.get(last)]
    return '\n\n'.join(out)


# ------------------------------------------------------------
# 차트 (다올 그림 모양: 흰 바탕, 위 가운데 범례, 왼쪽 위 '(십억원)', 왼쪽·아래 축만)
# ------------------------------------------------------------

def _stack(series: list, months: list, colors: tuple, path: Path, title: str, ticks: list, labels: list) -> Path:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from export_watch import _font
    _font()
    fig, ax = plt.subplots(figsize=(9.6, 3.9), dpi=160)
    fig.patch.set_facecolor('white')
    fig.subplots_adjust(left=0.075, right=0.985, top=0.78, bottom=0.14)
    x = list(range(len(months)))
    base = [0.0] * len(months)
    for (name, color), ys in zip(colors, series):
        ax.bar(x, ys, bottom=base, width=0.72, color=color, label=name, linewidth=0)
        base = [b + y for b, y in zip(base, ys)]
    ax.set_xlim(-0.8, len(months) - 0.2)
    ax.set_ylim(0, None)
    ax.set_xticks(ticks)
    ax.set_xticklabels(labels, fontsize=9.5, color='#222222')
    ax.tick_params(axis='y', labelsize=9.5, colors='#222222', length=3)
    ax.tick_params(axis='x', length=3)
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    for side in ('left', 'bottom'):
        ax.spines[side].set_color('#7f7f7f')
        ax.spines[side].set_linewidth(0.8)
    ax.legend(loc='lower center', bbox_to_anchor=(0.5, 1.0), ncol=len(colors), frameon=False, fontsize=9.5,
              handlelength=0.7, handleheight=0.7, handletextpad=0.35, columnspacing=1.0)
    fig.text(0.075, 0.80, '(십억원)', fontsize=9.5, color='#222222', ha='center', va='bottom')
    fig.text(0.012, 0.955, title, fontsize=12.5, fontweight='bold', color='#111111', va='center')
    fig.text(0.012, 0.03, SRC, fontsize=8, color='#7f7f7f')
    path.parent.mkdir(exist_ok=True)
    fig.savefig(path, facecolor='white', metadata={'Software': None})
    plt.close(fig)
    return path


def chart_dept(w: dict, path: Path = PNG_DEPT) -> Path:
    months = sorted(w['g'])
    cat = lambda ym, c: w['g'][ym].get(c, 0) + (w['g'][ym].get('한약방', 0) if c == '한의학과' else 0)
    series = [[cat(ym, c) / 1e9 for ym in months] for c, _ in DEPT]
    ticks = [i for i, ym in enumerate(months) if ym[5:] == '01' and int(ym[:4]) % 2 == 0]
    last = w['last']
    return _stack(series, months, DEPT, path, f'진료과별 외국인 의료관광 소비 (~{last[:4]}.{int(last[5:])}월)',
                  ticks, [months[i][:4] for i in ticks])


def chart_skin(w: dict, path: Path = PNG_SKIN) -> Path:
    months = sorted(w['skin'])
    series = [[w['skin'][ym].get(n, 0) / 1e9 for ym in months] for n, _ in SKIN]
    ticks = [i for i, ym in enumerate(months) if ym[5:] in ('01', '07')]
    mon = {'01': 'Jan', '07': 'Jul'}
    last = w['last']
    return _stack(series, months, SKIN, path, f'피부과 국적별 외국인 소비 (~{last[:4]}.{int(last[5:])}월)',
                  ticks, [f'{mon[months[i][5:]]}-{months[i][2:4]}' for i in ticks])


def charts(w: dict) -> list:
    return [chart_dept(w), chart_skin(w)]


def get_meta(conn, k):
    row = conn.execute('SELECT v FROM meta WHERE k = ?', (k,)).fetchone()
    return row[0] if row else None


def set_meta(conn, k, v):
    conn.execute('INSERT OR REPLACE INTO meta VALUES (?, ?)', (k, v))
    conn.commit()


def notify(conn, log=print) -> int:
    w = build(conn)
    if not w:
        log('의료관광 알림: 자료 없음')
        return 4
    done = get_meta(conn, 'med_notified')
    if done is None:                                  # 처음: 지금 달은 보낸 것으로
        set_meta(conn, 'med_notified', w['last'])
        log(f"의료관광 알림: 기준 {w['last']} 로 표시만 함")
        return 0
    if w['last'] <= done:
        log(f"의료관광 알림: {w['last']} 은 이미 보냈다")
        return 0
    text = message(w)
    token, chat, enabled = tg_target()
    if not (enabled and token and chat):
        log('의료관광 알림: 보내기 꺼짐. 미리보기:\n' + text)
        return 4
    pngs = []
    try:
        pngs = charts(w)
    except Exception as e:                            # 그림이 안 그려져도 글은 보낸다
        log(f'의료관광 알림: 차트를 못 그림 — 글만 보낸다 ({e})')
    try:
        if pngs and len(text) <= 1020:
            send_album(pngs, text, token, chat)
        else:
            if pngs:
                send_album(pngs, '', token, chat)
            send(text, token, chat)
    except (requests.RequestException, RuntimeError, OSError) as e:
        log(f'의료관광 알림 실패: {e}')
        return 1
    set_meta(conn, 'med_notified', w['last'])
    log(f"의료관광 알림: {w['last']} 보냄")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--notify', action='store_true')
    a = ap.parse_args()
    conn = sqlite3.connect(str(TRADE_DB), timeout=60)
    if a.notify:
        return notify(conn)
    w = build(conn)
    if not w:
        print('자료 없음')
        return 0
    print(message(w))
    print('\n차트:', *charts(w))
    return 0


if __name__ == '__main__':
    sys.exit(main())
