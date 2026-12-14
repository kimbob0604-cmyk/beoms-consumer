"""
텔레그램에 붙이는 월별 누적 막대 (다올 그림 모양, 2026-12-13 사용자 "첨부한 이미지 느낌처럼")

흰 바탕, 위 가운데 범례, 왼쪽 위 단위, 왼쪽과 아래 축만, 격자 없음. 색은 다올 그림의 회색, 하늘색, 갈색, 검정 계열.
월간 의료관광(medical_alert.py)은 한 칸씩 두 장(stack), 월간 수출 확정치(export_watch.py)는 품목별과 국가별 한 장(stack), 회사마다 한 칸씩 한 장(grid).
"""

from pathlib import Path

GRAY, BLUE, BLACK, TAN, DARK, BROWN = '#d0cece', '#9dc3e6', '#000000', '#d9c8b4', '#595959', '#a67c52'
LINE = '#c00000'                                         # 전년비 선
TEXT, AXIS, NOTE = '#222222', '#7f7f7f', '#7f7f7f'
LEGEND = {'frameon': False, 'fontsize': 9.5, 'handlelength': 0.7, 'handleheight': 0.7, 'handletextpad': 0.35, 'columnspacing': 1.0}
WIDTH, PANEL, FOOT = 9.6, 3.65, 0.25                    # 인치: 그림 너비, 칸 하나 높이, 맨 아래 자료 줄
LIFT = 0.3                                               # 전년비 선 아래로 비워 두는 높이 (칸 높이의 비율)


def font():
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


def ticks(months: list) -> tuple:
    """4년까지는 반년마다 24.01, 6년까지는 해마다 2024, 더 길면 짝수 해만"""
    if len(months) <= 48:
        at = [i for i, ym in enumerate(months) if ym[5:] in ('01', '07')]
        return at, [f'{months[i][2:4]}.{months[i][5:]}' for i in at]
    step = 1 if len(months) <= 72 else 2
    at = [i for i, ym in enumerate(months) if ym[5:] == '01' and int(ym[:4]) % step == 0]
    return at, [months[i][:4] for i in at]


def _rate_axis(line: list) -> tuple:
    """오른쪽 축 (아래 끝, 위 끝, 눈금), 단위 %. 선이 칸의 위쪽 70%에 놓이게 아래를 비워, 막대 아래쪽 품목이 선에 가리지 않게 한다"""
    from matplotlib.ticker import MaxNLocator
    v = [x * 100 for x in line if x is not None] or [0]
    at = [float(t) for t in MaxNLocator(4).tick_values(min(*v, 0), max(*v, 0))]
    at = [t for t in at if t >= -100]                                       # 증가율은 -100% 아래로 내려갈 수 없다
    lo, hi = min(at[0], *v), at[-1]
    return lo - (hi - lo) * LIFT / (1 - LIFT), hi, at


def _axes(ax, p: dict, legend: bool) -> None:
    """한 칸: 누적 막대(왼쪽 눈금) + line 이 있으면 그 위에 겹친 전년비 선(오른쪽 눈금). 한 이름이라도 값이 없는 달(None)은 막대를 비워 둔다"""
    from matplotlib import patheffects
    from matplotlib.ticker import FuncFormatter, MaxNLocator
    months = p.get('months') or p['weeks']
    x = list(range(len(months)))
    hole = [any(ys[i] is None for _, _, ys in p['series']) for i in x]       # 반쪽 합을 그리지 않는다
    base = [0.0] * len(months)
    for name, color, ys in p['series']:
        ys = [0.0 if h else y for y, h in zip(ys, hole)]
        ax.bar(x, ys, bottom=base, width=0.72, color=color, label=name, linewidth=0)
        base = [b + y for b, y in zip(base, ys)]
    ax.set_xlim(-0.8, len(months) - 0.2)
    ax.set_ylim(0, None)
    at, labels = p.get('ticks') or ticks(months)
    ax.set_xticks(at)
    ax.set_xticklabels(labels, fontsize=9.5, color=TEXT)
    if max(base, default=0) >= 1000:
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f'{v:,.0f}'))
    ax.tick_params(axis='y', labelsize=9.5, colors=TEXT, length=3)
    ax.tick_params(axis='x', length=3)
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    for side in ('left', 'bottom'):
        ax.spines[side].set_color(AXIS)
        ax.spines[side].set_linewidth(0.8)
    keys = ax.get_legend_handles_labels()
    if p.get('line'):
        ax.yaxis.set_major_locator(MaxNLocator(7, steps=[1, 2, 5, 10]))     # 12.5 같은 눈금이 나오지 않게
        rx = ax.twinx()
        lo, hi, rates = _rate_axis(p['line'])
        rx.axhline(0, color=AXIS, lw=0.8, ls=(0, (2, 2)))
        rx.plot(x, [float('nan') if v is None else v * 100 for v in p['line']], color=LINE, lw=1.5, label='합계 YoY(우)',
                solid_capstyle='round', solid_joinstyle='round',
                path_effects=[patheffects.Stroke(linewidth=2.7, foreground='white'), patheffects.Normal()])   # 막대 위에서도 읽히게 흰 테
        rx.set_ylim(lo, hi)
        rx.set_yticks(rates)
        rx.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f'{v:,.0f}%'))
        rx.tick_params(axis='y', labelsize=9.5, colors=TEXT, length=3)
        for side in ('top', 'left', 'bottom'):
            rx.spines[side].set_visible(False)
        rx.spines['right'].set_color(AXIS)
        rx.spines['right'].set_linewidth(0.8)
        keys = tuple(a + b for a, b in zip(keys, rx.get_legend_handles_labels()))
    if legend:
        ax.legend(*keys, loc='lower center', bbox_to_anchor=(0.5, 1.0), ncol=len(keys[0]), **LEGEND)


def _save(fig, path: Path) -> Path:
    import matplotlib.pyplot as plt
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor='white', metadata={'Software': None})       # 그림 파일에 라이브러리 이름을 남기지 않는다
    plt.close(fig)
    return path


def _figure(height: float):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    font()
    fig = plt.figure(figsize=(WIDTH, height), dpi=160)
    fig.patch.set_facecolor('white')
    return fig


def stack(panels: list, path: Path, src: str) -> Path:
    """넓은 칸을 세로로. panels = [{title, unit, months, series: [(이름, 색, 값 목록)], line: 전년비 목록(없어도 됨)}], 아래부터 쌓는다"""
    H = PANEL * len(panels) + FOOT
    fig = _figure(H)
    for k, p in enumerate(panels):
        y0 = FOOT + PANEL * (len(panels) - 1 - k)                           # 이 칸의 바닥 (인치)
        _axes(fig.add_axes([0.075, (y0 + 0.296) / H, 0.865 if p.get('line') else 0.91, 2.496 / H]), p, legend=True)
        fig.text(0.075, (y0 + 2.87) / H, f'({p["unit"]})', fontsize=9.5, color=TEXT, ha='center', va='bottom')
        fig.text(0.012, (y0 + 3.4745) / H, p['title'], fontsize=12.5, fontweight='bold', color='#111111', va='center')
    fig.text(0.012, 0.117 / H, src, fontsize=8, color=NOTE)
    return _save(fig, path)


def grid(head: str, unit: str, panels: list, path: Path, src: str) -> Path:
    """이름 하나에 한 칸씩 두 줄로 나란히. panels = [{title, note, months, series, line}]. 범례와 단위는 맨 위에 한 번만.
    내용이 다른 칸은 note 대신 keys(막대 이름, 선 이름)를 주면 그 칸에 범례가 붙는다. None 은 빈칸"""
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    rows = -(-len(panels) // 2)
    top, cell = 0.5, 2.7                                                  # 인치: 머리글, 칸 하나 높이
    H = top + cell * rows + FOOT
    fig = _figure(H)
    fig.text(0.012, 1 - 0.2 / H, head, fontsize=12.5, fontweight='bold', color='#111111', va='center')
    fig.legend([Patch(color=panels[0]['series'][0][1]), Line2D([], [], color=LINE, lw=1.8)], [f'수출액({unit})', 'YoY(우)'],
               loc='center right', bbox_to_anchor=(0.985, 1 - 0.2 / H), ncol=2, **{**LEGEND, 'handlelength': 1.0})
    for k, p in enumerate(panels):
        if p is None:
            continue
        x0, y0 = 0.5 * (k % 2), FOOT + cell * (rows - 1 - k // 2)
        _axes(fig.add_axes([x0 + 0.05, (y0 + 0.36) / H, 0.385, 1.9 / H]), p, legend=False)
        fig.text(x0 + 0.012, (y0 + 2.46) / H, p['title'], fontsize=11, fontweight='bold', color='#111111', va='center')
        if p.get('keys'):
            fig.legend([Patch(color=p['series'][0][1]), Line2D([], [], color=LINE, lw=1.8)], p['keys'], loc='center right',
                       bbox_to_anchor=(x0 + 0.447, (y0 + 2.46) / H), ncol=2, **{**LEGEND, 'fontsize': 9, 'handlelength': 1.0})
        else:
            fig.text(x0 + 0.435, (y0 + 2.46) / H, p['note'], fontsize=9.5, color=TEXT, va='center', ha='right')
    fig.text(0.012, 0.117 / H, src, fontsize=8, color=NOTE)
    return _save(fig, path)
