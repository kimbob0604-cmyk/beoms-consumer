// 화장품 탭. data/beauty.json (build_beauty.py) 을 그대로 그린다. 문장과 숫자는 빌더가 만들고, 여기서는 배치와 선택만 맡는다.
// 첫 화면: 대표 차트와 핵심 지표 → 밸류체인 → 회사 비교표. 아래: 결론, 차트, 비교표, 근거와 출처.
(() => {
  const $ = id => document.getElementById(id);
  const esc = t => U.esc(String(t));
  const comma = v => Math.round(v).toLocaleString('ko-KR');
  const eokUsd = (v, nd = 2) => (v == null ? '–' : `${(v / 1e8).toLocaleString('ko-KR', { minimumFractionDigits: nd, maximumFractionDigits: nd })}억$`);
  const fixed = (v, nd = 1) => v.toLocaleString('ko-KR', { minimumFractionDigits: nd, maximumFractionDigits: nd }).replace('-', '−');
  // 부호를 늘 적고 소수 한 자리로 맞춘다. 상승 빨강, 하락 파랑
  const pctText = v => (v == null ? '–' : `${v > 0.0005 ? '+' : v < -0.0005 ? '−' : ''}${fixed(Math.abs(v) * 100)}%`);
  const pct = v => (v == null ? '<span class="muted">–</span>' : `<b class="${Math.abs(v) < 0.0005 ? '' : U.cls(v)}">${pctText(v)}</b>`);
  const none = '<span class="muted">–</span>';
  const num = (v, html, extra = '') => `<td class="num${extra}" data-v="${v ?? ''}">${html}</td>`;
  const TAG = { up: '호조', warn: '주의', info: '참고' };
  const SHORT = { '원료/소재': '원료', '용기/부자재': '용기', 'ODM/OEM': 'ODM', '브랜드': '브랜드', '유통/플랫폼': '유통' };
  const DEFAULT_STAGE = 'ODM/OEM';      // 아무 단계도 고르지 않았을 때 셋째 지표가 가리키는 곳 (제조)

  let data = null;
  let sel = null;                       // 고른 밸류체인 단계 (없으면 전체)

  const nodeOf = s => data.nodes.find(n => n.stage === s);
  const shade = s => `s${data.nodes.findIndex(n => n.stage === s)}`;
  const qLabel = () => `${data.q.slice(2, 4)}년 ${data.q.slice(-1)}분기`;
  const month = ym => `${+ym.slice(5)}월`;
  const ym = x => `${x.slice(2, 4)}.${+x.slice(5)}`;

  // ---------- SVG ----------
  const svg = (w, h, body, label) => `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(label)}">${body}</svg>`;
  const niceMax = v => { const p = 10 ** Math.floor(Math.log10(v)); return [1, 1.2, 1.6, 2, 2.4, 3, 4, 5, 6, 8, 10].map(k => k * p).find(k => k >= v); };
  // 눈금: 1, 2, 5 (왼쪽은 3, 4도) 배수 step 중 눈금이 maxN 개 이하인 가장 촘촘한 것. lo, hi 를 step 배수로 넓힌다
  const niceTicks = (lo, hi, minN, maxN, steps = [1, 2, 5]) => {
    const span = Math.max(hi - lo, 1e-9);
    const p0 = Math.floor(Math.log10(span)) - 2;
    let best = null;
    for (let p = p0; p <= p0 + 6 && !best; p++) {
      for (const k of steps) {
        const step = k * 10 ** p, a = Math.floor(lo / step + 1e-9) * step, z = Math.ceil(hi / step - 1e-9) * step, n = Math.round((z - a) / step) + 1;
        if (n <= maxN) { best = { step, lo: a, hi: z, n, ticks: Array.from({ length: n }, (_, i) => +(a + step * i).toFixed(6)) }; break; }
      }
    }
    return best;
  };
  const tickNum = v => String(+v.toFixed(2)).replace('-', '−');
  // 막대는 직각이고 슬롯의 0.72 를 쓴다
  const BAR_RATIO = 0.72;
  const rect = (x, y, w, h, cls) => `<rect class="${cls}" x="${x}" y="${y}" width="${w}" height="${h}"/>`;
  const ymp = x => `${x.slice(2, 4)}.${x.slice(5, 7)}`;

  function drawHero() {
    const el = $('hero-chart'), m = data.demand.monthly;
    if (!el || !m) return;
    const small = el.clientWidth < 500;
    const W = el.clientWidth, H = el.clientHeight, L = 46, R = small ? 42 : 48, T = 20, B = 27;
    const n = Math.min(36, m.months.length), from = m.months.length - n;           // 가진 달 전부, 최대 36개월
    const cur = m.usd.slice(from);
    const ago = cur.map((_, i) => m.usd[from + i - 12] ?? null);                    // 1년 전 같은 달
    const yoy = cur.map((v, i) => (v != null && ago[i] ? (v / ago[i] - 1) * 100 : null));   // 같은 월간 값으로 계산, 앞 12개월은 없음
    const sy = niceTicks(0, Math.max(...cur.filter(v => v != null)) / 1e8, small ? 4 : 5, small ? 5 : 7, [1, 2, 3, 4, 5]);
    const yv = yoy.filter(v => v != null);
    const ry = yv.length ? niceTicks(Math.min(0, ...yv), Math.max(0, ...yv), 4, small ? 5 : 6) : null;
    const slot = (W - L - R) / n, bw = slot * BAR_RATIO, x = i => L + slot * i + (slot - bw) / 2;
    const y = v => T + (H - T - B) * (1 - v / 1e8 / sy.hi);
    const yr = p => T + (H - T - B) * (1 - (p - ry.lo) / (ry.hi - ry.lo));
    let g = '';
    g += sy.ticks.map(v => `<line class="tk" x1="${L - 4}" x2="${L}" y1="${y(v * 1e8)}" y2="${y(v * 1e8)}"/><text class="tick" x="${L - 8}" y="${y(v * 1e8) + 4.5}" text-anchor="end">${v ? `${tickNum(v)}억$` : '0'}</text>`).join('');
    g += cur.map((v, i) => (v == null ? '' : rect(x(i), y(v), bw, H - B - y(v), i >= n - 3 ? 'bar now' : 'bar'))).join('');
    g += `<line class="axis" x1="${L}" x2="${L}" y1="${T}" y2="${H - B}"/><line class="axis" x1="${L}" x2="${W - R}" y1="${H - B}" y2="${H - B}"/>`;
    if (ry) {
      g += `<line class="axis" x1="${W - R}" x2="${W - R}" y1="${T}" y2="${H - B}"/>`;
      g += ry.ticks.map(p => `${p === 0 ? `<line class="zero" x1="${L}" x2="${W - R}" y1="${yr(0)}" y2="${yr(0)}"/>` : ''}<line class="tk" x1="${W - R}" x2="${W - R + 4}" y1="${yr(p)}" y2="${yr(p)}"/><text class="tick yoy-tick" x="${W - R + 8}" y="${yr(p) + 4.5}">${tickNum(p)}%</text>`).join('');
      // 앞 12개월처럼 값이 없는 구간에서는 선을 끊는다
      let d = '', pen = false;
      yoy.forEach((v, i) => { if (v == null) { pen = false; return; } d += `${pen ? 'L' : 'M'}${(x(i) + bw / 2).toFixed(1)},${yr(v).toFixed(1)}`; pen = true; });
      if (d) g += `<path class="halo" d="${d}"/><path class="yoy" d="${d}"/>`;
    }
    g += `<text class="val" x="${W - R}" y="${Math.min(...cur.slice(-5).filter(v => v != null).map(y)) - 6}" text-anchor="end">${fixed(cur[n - 1] / 1e8)}억$</text>`;
    for (let i = n - 1; i >= 0; i -= 6) g += `<text class="tick" x="${x(i) + bw / 2}" y="${H - 6}" text-anchor="middle">${ymp(m.months[from + i])}</text>`;
    g += cur.map((v, i) => `<rect class="hit" x="${L + slot * i}" y="${T}" width="${slot}" height="${H - T - B}" data-i="${i}"/>`).join('');
    el.innerHTML = svg(W, H, g, `월별 화장품 수출과 전년비, 최근 ${n}개월. 마지막 달 ${fixed(cur[n - 1] / 1e8)}억 달러`) + '<div class="bt-tip" hidden></div>';
    const tip = el.querySelector('.bt-tip');
    el.querySelectorAll('.hit').forEach(r => {
      const show = () => {
        const i = +r.dataset.i, v = cur[i], a = ago[i];
        tip.innerHTML = `<b>${ym(m.months[from + i])}</b><span>${eokUsd(v)}</span><span>1년 전 ${eokUsd(a)}</span><span>${v != null && a ? pct(v / a - 1) : none}</span>`;
        tip.hidden = false;
        tip.style.left = `${Math.max(0, Math.min(W - tip.offsetWidth, x(i) + bw / 2 - tip.offsetWidth / 2))}px`;
      };
      r.addEventListener('pointerenter', show); r.addEventListener('click', show);
    });
    el.onpointerleave = () => { tip.hidden = true; };
  }

  // 가로 막대 한 벌: rows [{name, v, text, cls}], zero 를 기준으로 좌우로 뻗는다. tick: {mult, fmt} 로 아래 눈금 라벨 4개에서 6개
  function hbars(el, rows, { ref, refLabel, labelW, valueW, h, aria, tick }) {
    const W = el.clientWidth, H = h, T = ref == null ? 4 : 22, B = tick ? 20 : 0, row = (H - T - B) / Math.max(rows.length, 1);
    let lo = Math.min(0, ...rows.map(r => r.v), ref ?? 0), hi = Math.max(0, ...rows.map(r => r.v), ref ?? 0);
    let tk = null;
    if (tick) {
      const room = Math.floor((W - labelW - valueW) / 44) + 1;          // 좁으면 눈금을 줄여 라벨이 겹치지 않게
      tk = niceTicks(lo * tick.mult, hi * tick.mult, Math.min(4, room), Math.max(3, Math.min(6, room)));
      lo = tk.lo / tick.mult; hi = tk.hi / tick.mult;
    }
    const negPad = lo < 0 ? 56 : 0;      // 음수 값 글자가 이름과 겹치지 않게
    const x0 = labelW + negPad, x1 = W - valueW, x = v => x0 + (x1 - x0) * (v - lo) / (hi - lo || 1);
    let g = '';
    if (tk) g += tk.ticks.map(t => `<line class="vgrid" x1="${x(t / tick.mult)}" x2="${x(t / tick.mult)}" y1="${T}" y2="${H - B}"/><text class="tick" x="${x(t / tick.mult)}" y="${H - 4}" text-anchor="middle">${tick.fmt(t)}</text>`).join('');
    rows.forEach((r, i) => {
      const cy = T + row * i + row / 2, bh = Math.min(14, row - 6), a = x(Math.min(0, r.v)), b = x(Math.max(0, r.v));
      g += `<text class="name" x="0" y="${cy + 4.5}">${esc(r.name)}</text>`;
      g += `<rect class="${r.cls}" x="${a}" y="${cy - bh / 2}" width="${Math.max(1, b - a)}" height="${bh}" rx="2"/>`;
      g += r.v < 0 ? `<text class="val ${r.tcls || ''}" x="${a - 6}" y="${cy + 4.5}" text-anchor="end">${r.text}</text>`
        : `<text class="val ${r.tcls || ''}" x="${b + 6}" y="${cy + 4.5}">${r.text}</text>`;
    });
    g += `<line class="axis" x1="${x(0)}" x2="${x(0)}" y1="${T}" y2="${H - B}"/>`;
    if (ref != null) g += `<line class="ref" x1="${x(ref)}" x2="${x(ref)}" y1="${T - 6}" y2="${H - B}"/><text class="tick" x="${x(ref)}" y="${T - 10}" text-anchor="middle">${esc(refLabel)}</text>`;
    el.innerHTML = svg(W, H, g, aria);
  }

  // ---------- 첫 화면 ----------
  function title() {
    const a = data.answers[0].a;
    if (a.startsWith('줄고')) return '화장품 수출이 줄고 있습니다';
    if (a.includes('빨라지는')) return '화장품 수출 증가가 빨라지고 있습니다';
    if (a.includes('느려지는')) return '화장품 수출은 늘지만 속도가 느려집니다';
    if (a.includes('비슷')) return '화장품 수출은 늘고 있고, 속도는 전달과 비슷합니다';
    return a.startsWith('늘고') ? '화장품 수출이 늘고 있습니다' : '화장품 수출';
  }

  function renderHero() {
    const d = data.demand;
    $('hero-title').textContent = title();
    $('interp').innerHTML = `<span>${esc(data.answers[0].why[1] || data.answers[0].why[0] || '')}</span><span>매출로는 ${esc(data.answers[1].a)}</span>`;
    $('hero-cap').innerHTML = `<span class="bt-key"><i class="k-bar"></i>월 수출</span><span class="bt-key"><i class="k-now"></i>최근 3개월</span><span class="bt-key"><i class="k-yoy"></i>YoY(우)</span>`
      + `<span class="bt-src">${d.last_ym.slice(0, 4)}년 ${month(d.last_ym)}까지 확정치, 단위 억 달러, 관세청</span>`;
    renderKpis();
  }

  function renderKpis() {
    const d = data.demand, p = d.prelim, s = sel || DEFAULT_STAGE, node = nodeOf(s), st = node?.stat;
    const item = (label, value, delta, note) => `<div class="bt-metric"><dt>${label}</dt><dd><strong>${value}</strong>${delta ? `<span>${delta}</span>` : ''}</dd><dd class="note">${note}</dd></div>`;
    $('kpis').innerHTML = [
      item('최근 3개월 수출', `${fixed(d.final.usd / 1e8)}억$`, pct(d.final.yoy), `${month(d.last_ym)}까지 확정, 전년비${d.final.pace?.q3 != null ? `. 직전 3개월 대비 ${pctText(d.final.pace.q3)}, 전월 대비 ${pctText(d.final.pace.mom)}` : ''}`),
      p ? item(`${month(p.ym)} 잠정치`, `${fixed(p.usd / 1e8)}억$`, pct(p.yoy), p.prev == null ? '산업부' : `산업부, 전달 ${pctText(p.prev)}`)
        : item('잠정치', '–', '', '확정치보다 새 잠정치 없음'),
      item(`${esc(SHORT[s] || s)} ${data.q.slice(-1)}분기 매출 전년비`, st ? pct(st.sum) : '–', '', st ? `${st.n}곳 합계, 중앙값 ${pctText(st.med)}` : '합계를 낼 값 없음'),
    ].join('');
  }

  // ---------- 품목별, 국가별 누적 막대 (tg_chart 문법) ----------
  // data.demand.stacked = {cats, dest}, 각각 {months, top, series: [{id|n, label, usd}]}. 없으면 아무것도 그리지 않고 위의 대표 차트만 남는다.
  const stackedOf = () => { const t = data.demand.stacked; return t?.cats?.series?.length && t?.dest?.series?.length ? t : null; };
  // 한 시리즈라도 None 이면 그 달 합계는 None (반쪽 합을 만들지 않는다)
  const stackTotal = (S, i) => (S.some(s => s.usd[i] == null) ? null : S.reduce((a, s) => a + s.usd[i], 0));

  function renderStacked() {
    $('stacked')?.remove();
    const t = stackedOf();
    if (!t) return;
    const d = data.demand, cap = `<span class="bt-src">${d.last_ym.slice(0, 4)}년 ${month(d.last_ym)}까지 확정치, 단위 억 달러, 관세청</span>`;
    const fig = (id, title, blk) => `<figure><h3>${title} <small>${ymp(blk.months[0])} ~ ${ymp(blk.months[blk.months.length - 1])}, ${blk.months.length}개월</small></h3>
      <div class="bt-stk-legend" id="${id}-lg"></div><div class="bt-plot" id="${id}"></div><figcaption>${cap}</figcaption></figure>`;
    $('hero').insertAdjacentHTML('beforeend', `<div class="bt-two bt-stacked" id="stacked">${fig('c-stk-cat', '품목별 월 수출', t.cats)}${fig('c-stk-dest', '국가별 월 수출', t.dest)}</div>`);
  }

  function drawStack(id, blk) {
    const el = $(id), lg = $(`${id}-lg`);
    if (!el || !lg || !blk) return;
    const small = el.clientWidth < 500, W = el.clientWidth, H = el.clientHeight, L = 46, R = small ? 40 : 46, T = 14, B = 27;
    const months = blk.months, n = months.length, S = blk.series, key = s => s.id ?? s.n;
    const topS = S.find(s => key(s) === blk.top) || S[0];
    const order = S.filter(s => s !== topS).concat(topS);                         // 아래부터 쌓는 순서, 대표 시리즈가 맨 위(갈색)
    const cls = s => (s === topS ? 'k-top' : `k${order.indexOf(s)}`);
    const tot = months.map((_, i) => stackTotal(S, i));
    const yoy = tot.map((v, i) => (v != null && i >= 12 && tot[i - 12] ? (v / tot[i - 12] - 1) * 100 : null));
    const sy = niceTicks(0, Math.max(...tot.filter(v => v != null)) / 1e8, small ? 4 : 5, small ? 5 : 7, [1, 2, 3, 4, 5]);
    const yv = yoy.filter(v => v != null);
    const ry = yv.length ? niceTicks(Math.min(0, ...yv), Math.max(0, ...yv), 4, small ? 5 : 6) : null;
    const slot = (W - L - R) / n, bw = slot * BAR_RATIO, x = i => L + slot * i + (slot - bw) / 2;
    const y = v => T + (H - T - B) * (1 - v / 1e8 / sy.hi);
    const yr = p => T + (H - T - B) * (1 - (p - ry.lo) / (ry.hi - ry.lo));
    lg.innerHTML = order.slice().reverse().map(s => `<span class="bt-key"><i class="stk-sw ${cls(s)}"></i>${esc(s.label)}</span>`).join('') + '<span class="bt-key"><i class="k-yoy"></i>합계 YoY(우)</span>';
    let g = sy.ticks.map(v => `<line class="tk" x1="${L - 4}" x2="${L}" y1="${y(v * 1e8)}" y2="${y(v * 1e8)}"/><text class="tick" x="${L - 8}" y="${y(v * 1e8) + 4.5}" text-anchor="end">${v ? `${tickNum(v)}억$` : '0'}</text>`).join('');
    months.forEach((_, i) => {
      if (tot[i] == null) return;                                                 // 결측 달은 막대를 그리지 않는다
      let acc = 0;
      order.forEach(s => { const v = s.usd[i]; g += rect(x(i), y(acc + v), bw, y(acc) - y(acc + v), `stk ${cls(s)}`); acc += v; });
    });
    g += `<line class="axis" x1="${L}" x2="${L}" y1="${T}" y2="${H - B}"/><line class="axis" x1="${L}" x2="${W - R}" y1="${H - B}" y2="${H - B}"/>`;
    if (ry) {
      g += `<line class="axis" x1="${W - R}" x2="${W - R}" y1="${T}" y2="${H - B}"/>`;
      g += ry.ticks.map(p => `${p === 0 ? `<line class="zero" x1="${L}" x2="${W - R}" y1="${yr(0)}" y2="${yr(0)}"/>` : ''}<line class="tk" x1="${W - R}" x2="${W - R + 4}" y1="${yr(p)}" y2="${yr(p)}"/><text class="tick yoy-tick" x="${W - R + 8}" y="${yr(p) + 4.5}">${tickNum(p)}%</text>`).join('');
      let d = '', pen = false;
      yoy.forEach((v, i) => { if (v == null) { pen = false; return; } d += `${pen ? 'L' : 'M'}${(x(i) + bw / 2).toFixed(1)},${yr(v).toFixed(1)}`; pen = true; });
      if (d) g += `<path class="halo" d="${d}"/><path class="yoy" d="${d}"/>`;
    }
    const step = slot * 6 >= 38 ? 6 : 12;                                         // 반년 라벨, 좁으면 연도 라벨
    for (let i = n - 1; i >= 0; i -= step) g += `<text class="tick" x="${x(i) + bw / 2}" y="${H - 6}" text-anchor="middle">${ymp(months[i])}</text>`;
    g += months.map((_, i) => `<rect class="hit" x="${L + slot * i}" y="${T}" width="${slot}" height="${H - T - B}" data-i="${i}"/>`).join('');
    el.innerHTML = svg(W, H, g, `${S.map(s => s.label).join(', ')} 누적 월 수출과 합계 전년비, ${n}개월`) + '<div class="bt-tip col" hidden></div>';
    const tip = el.querySelector('.bt-tip');
    el.querySelectorAll('.hit').forEach(r => {
      const show = () => {
        const i = +r.dataset.i;
        tip.innerHTML = `<b>20${ymp(months[i])}</b>` + order.slice().reverse().map(s => `<span><i class="stk-sw ${cls(s)}"></i>${esc(s.label)} ${eokUsd(s.usd[i])}</span>`).join('')
          + `<span class="tot">합계 ${eokUsd(tot[i])}</span><span>YoY ${yoy[i] == null ? none : pct(yoy[i] / 100)}</span>`;
        tip.hidden = false;
        tip.style.left = `${Math.max(0, Math.min(W - tip.offsetWidth, x(i) + bw / 2 - tip.offsetWidth / 2))}px`;
      };
      r.addEventListener('pointerenter', show); r.addEventListener('click', show);
    });
    el.onpointerleave = () => { tip.hidden = true; };
  }

  function drawStacked() {
    const t = stackedOf();
    if (!t) return;
    drawStack('c-stk-cat', t.cats); drawStack('c-stk-dest', t.dest);
  }

  // ---------- 밸류체인: 원료와 용기가 나란히 제조로 들어간다 ----------
  function renderChain() {
    // 막대 눈금은 다섯 단계와 수출이 함께 쓴다 (화면 표시용 비율)
    const top = Math.max(...data.nodes.map(n => Math.abs(n.stat?.sum ?? 0)), Math.abs(data.export_yoy ?? 0)) * 1.08 || 1;
    const at = v => `${(Math.abs(v) / top * 100).toFixed(1)}%`;
    const scale = `<b class="bt-scale"><u>0%</u><u>${tickNum(Math.round(top * 50))}%</u><u>${tickNum(Math.round(top * 100))}%</u></b>`;   // 공통 눈금: 0, 중간값, 최대값
    const bar = s => `<span class="bt-bar" aria-hidden="true">${s ? `<i style="width:${at(s.sum)}"></i>` : ''}${data.export_yoy != null ? `<em style="left:${at(data.export_yoy)}"></em>` : ''}${scale}</span>`;
    const node = (n, i) => {
      const s = n.stat;
      const tone = !s ? '' : s.sum < 0 ? ' neg' : s.sum >= data.export_yoy ? ' over' : '';
      return `<button type="button" class="bt-stage s${i}${tone}" data-stage="${esc(n.stage)}" aria-pressed="${sel === n.stage}">
        <span class="bt-stage-name"><i aria-hidden="true"></i>${esc(n.stage)}</span>
        <span class="bt-stage-big">${s ? pct(s.sum) : none}</span>
        ${bar(s)}
        <span class="bt-stage-sub">${s ? `${s.n}곳, 중앙값 ${pctText(s.med)}` : '합계를 낼 값 없음'}</span>
        <span class="bt-stage-sub">${n.opm != null ? `영업이익률 ${fixed(n.opm * 100)}%` : '영업이익률 –'}</span>
      </button>`;
    };
    const [a, b, c, d, e] = data.nodes.map(node);
    const arrow = '<span class="bt-arrow" aria-hidden="true"></span>';
    $('chain').innerHTML = `<div class="bt-sechead"><h2>밸류체인</h2><p>${qLabel()} 매출 전년비. 세로 눈금은 같은 분기 화장품 수출 ${pctText(data.export_yoy)}, 넘은 단계는 진한 막대. 단계를 누르면 아래가 바뀝니다.</p></div>
      <div class="bt-rail">
        <div class="bt-supply"><div class="bt-pair">${a}<span class="bt-plus" aria-hidden="true">+</span>${b}</div><p>원료와 용기는 나란히 제조로 들어갑니다</p></div>
        ${arrow}${c}${arrow}${d}${arrow}${e}
      </div>`;
  }

  // ---------- 회사 비교표 ----------
  const flags = f => f.flags.map(x => `<span class="cs-flag ${x.k}" title="${esc(x.why)}">${x.label}</span>`).join('') || none;
  function renderFirms() {
    const list = data.firms.filter(f => !sel || f.stage === sel).slice().sort((a, b) => (b.mc ?? -1) - (a.mc ?? -1));
    const inSum = sel ? nodeOf(sel)?.stat?.n : null;
    const scale = Math.max(0.3, ...data.firms.map(f => Math.abs(f.yoy ?? 0)));
    const mini = v => (v == null ? '' : `<span class="bt-mini" aria-hidden="true"><i class="${v < 0 ? 'down' : 'up'}" style="width:${Math.min(50, Math.abs(v) / Math.min(scale, 1) * 50).toFixed(1)}%"></i></span>`);
    const rows = list.map(f => `<tr>
      <th scope="row" class="name-cell">${Stock.link({ c: f.c, n: f.n })}</th>
      <td class="bt-stagecell ${shade(f.stage)}"><i aria-hidden="true"></i>${esc(SHORT[f.stage] || f.stage)}</td>
      ${num(f.yoy, `${f.basis ? `<span class="cs-fit" title="${esc(f.basis)}">부문</span>` : ''}${f.q && f.q !== data.q ? `<span class="cs-fit">${f.q}</span>` : ''}${mini(f.yoy)}${pct(f.yoy)}`, ' bt-yoy')}
      <td class="num bt-one"${f.qoq_ly != null ? ` title="작년 같은 분기의 전분기 대비 ${pctText(f.qoq_ly)}. 최근 네 분기 전년비 ${(f.run || []).filter(r => r[1] != null).map(([q, v]) => `${q.slice(2, 4)}Q${q.slice(5)} ${pctText(v)}`).join(' → ')}"` : ''}>${f.qoq == null ? none : `${pct(f.qoq)}${f.qoq_ly != null ? ` <small class="muted">작년 ${f.qoq_ly > 0.005 ? '+' : f.qoq_ly < -0.005 ? '−' : ''}${Math.round(Math.abs(f.qoq_ly) * 100)}%</small>` : ''}`}</td>
      ${num(f.mc, f.mc ? comma(f.mc) : none)}
      ${num(f.por, f.por ? fixed(f.op1 && f.mc ? f.mc / f.op1 : f.por) : none)}
      ${num(f.opm, f.opm == null ? none : `${fixed(f.opm * 100)}%`)}
      ${num(f.nc?.est, f.nc ? comma(f.nc.est) : none)}
      ${num(f.nc?.gap, f.nc?.gap == null ? none : pct(f.nc.gap))}
      <td class="cs-flags">${flags(f)}</td></tr>`).join('');
    $('firms').innerHTML = `<div class="bt-sechead"><h2>주요 기업 비교</h2><p>${sel ? `${esc(sel)} ${list.length}곳${inSum && inSum !== list.length ? `, 단계 합계에는 비교할 수 있는 ${inSum}곳만 들어갑니다` : ''}` : `전체 ${list.length}곳, 시총이 큰 순`}. 열 제목을 누르면 정렬합니다.</p>
        ${sel ? '<button type="button" class="bt-reset" data-stage="">전체 보기</button>' : ''}</div>
      <div class="bt-scroll" tabindex="0" role="region" aria-label="회사 비교표"><table class="tbl bt-tbl bt-firms"><thead><tr>
        <th>회사</th><th>단계</th><th class="num" title="${qLabel()} 매출의 전년비">분기 매출 전년비</th><th class="num" title="QoQ. ${qLabel()} 매출을 바로 앞 분기와 견준 값. 계절이 섞여 있어 작년 같은 분기의 값을 옆에 적습니다">전분기 대비</th><th class="num">시총(억원)</th><th class="num" title="시총 ÷ 내년 영업이익 컨센서스">내년 POR(배)</th>
        <th class="num" title="최근 4개 분기 합, 연결">영업이익률</th><th class="num">4분기 매출 추정(억원)</th><th class="num">컨센 대비</th><th>주의</th></tr></thead><tbody>${rows}</tbody></table></div>
      <p class="bt-src">${qLabel()} 보고서와 최신 시세 기준. DART, FnGuide</p>
      <details class="bt-note"><summary>표 읽는 법</summary><p>'부문' 표시가 있는 전년비는 화장품 부문 매출만 본 값입니다. 그 회사의 나머지 값은 회사 전체입니다.
        '주의' 기준은 <a href="stocks.html?v=ratios">종목의 재무비율</a>에 있습니다.</p></details>`;
  }

  // ---------- 아래 화면: 결론 → 차트 → 비교표 → 근거와 출처 ----------
  function renderAnswers() {
    $('answers').innerHTML = `<h2 class="bt-h">결론</h2><ol class="bt-answers">${data.answers.map(a => `<li>
      <p class="bt-q">${esc(a.q)}</p><h3>${esc(a.a)}</h3><p>${esc(a.why[0] || '')}</p>
      <a href="#${a.to}">${a.to === 'demand' ? '수요 비교표' : a.to === 'chain' ? '밸류체인' : '기업 비교표'} 보기</a></li>`).join('')}</ol>`;
  }

  function renderCharts() {
    $('charts').innerHTML = `<h2 class="bt-h">차트</h2><div class="bt-two">
      <figure><h3>어디로 나가나</h3><div class="bt-plot" id="c-dest"></div>
        <figcaption>${month(data.demand.last_ym)}까지 3개월 확정치, 막대는 수출액(억 달러), 괄호는 전년비. 관세청</figcaption></figure>
      <figure><h3>${sel ? `${esc(sel)} 회사의 매출 전년비` : '매출 전년비 상위 6곳과 하위 6곳'}</h3><div class="bt-plot" id="c-firm"></div>
        <figcaption>${qLabel()} 매출, 점선은 같은 분기 화장품 수출 전년비. DART, 관세청</figcaption></figure></div>`;
    drawCharts();
  }

  function drawCharts() {
    const d = $('c-dest'), f = $('c-firm');
    if (!d || !f) return;
    const dest = data.demand.dest.slice().sort((a, b) => (a.n === '그 밖') - (b.n === '그 밖') || b.usd - a.usd);
    hbars(d, dest.map(x => ({ name: x.n, v: x.usd / 1e8, cls: 'bar now', text: `${fixed(x.usd / 1e8)} <tspan class="${U.cls(x.yoy)}">(${pctText(x.yoy)})</tspan>` })),
      { labelW: 98, valueW: 108, h: Math.min(300, dest.length * 36 + 4) + 20, aria: '나라별 화장품 수출액과 전년비', tick: { mult: 1, fmt: t => `${tickNum(t)}억$` } });
    let list = data.firms.filter(x => x.yoy != null && (!sel || x.stage === sel)).sort((a, b) => b.yoy - a.yoy);
    if (!sel && list.length > 12) list = list.slice(0, 6).concat(list.slice(-6));
    hbars(f, list.map(x => ({ name: x.n.length > 9 ? `${x.n.slice(0, 8)}…` : x.n, v: x.yoy, cls: x.yoy < 0 ? 'bar-down' : 'bar-up', tcls: U.cls(x.yoy), text: pctText(x.yoy) })),
      { labelW: 118, valueW: 62, ref: data.export_yoy, refLabel: `수출 ${pctText(data.export_yoy)}`, h: Math.min(320, Math.max(280, list.length * 26 + 22)) + 20, aria: '회사별 분기 매출 전년비', tick: { mult: 100, fmt: t => `${tickNum(t)}%` } });
  }

  function renderTables() {
    const d = data.demand, m = data.demand.monthly, last = m.months.length - 1;
    const dest = d.dest.slice().sort((a, b) => (a.n === '그 밖') - (b.n === '그 밖') || b.usd - a.usd);
    const months = m.months.map((x, i) => [x, m.usd[i], m.usd[i - 12] ?? null, m.usd[i - 1] ?? null]).slice(last - 11).reverse();
    const since = p => (!p || p.streak == null ? '' : p.open === 'zero' ? '1년 전에는 거의 없음' : !p.since ? '' : p.open === 'short' ? `${p.streak}개월 넘게` : `${p.since.slice(0, 4) === d.last_ym.slice(0, 4) ? '' : `${p.since.slice(2, 4)}년 `}${+p.since.slice(5)}월부터 ${p.streak}개월째`);
    const share = d.share.map(s => `<tr><th scope="row">${esc(s.n)}</th><td class="num">${fixed(s.prev * 100)}%</td><td class="num">${fixed(s.share * 100)}%</td><td class="num">${+s.ym.slice(5)}월까지 3개월</td></tr>`).join('');
    $('demand').innerHTML = `<h2 class="bt-h">비교표</h2><div class="bt-two">
      <div><h3>나라별 수출</h3><div class="bt-scroll"><table class="tbl bt-tbl bt-fix"><thead><tr><th>나라</th><th class="num">수출액(억$)</th><th class="num">전년비</th><th class="num" title="최근 3개월 합을 그 앞 3개월 합과 견준 값. 분기로 치면 전분기 대비(QoQ)">직전 3개월 대비</th><th class="num" title="MoM. 마지막 달을 그 앞 달과 견준 값">전월 대비</th><th title="3개월 합 전년비가 지금의 절반을 넘은 채 이어진 첫 달">이어진 때</th></tr></thead>
        <tbody>${dest.map(x => `<tr><th scope="row">${esc(x.n)}</th>${num(x.usd, fixed(x.usd / 1e8, 2))}${num(x.yoy, pct(x.yoy))}${num(x.pace?.q3, pct(x.pace?.q3))}${num(x.pace?.mom, pct(x.pace?.mom))}<td class="muted">${since(x.pace) || '–'}</td></tr>`).join('')}</tbody></table></div></div>
      <div><h3>품목별 수출</h3><div class="bt-scroll"><table class="tbl bt-tbl bt-fix"><thead><tr><th>품목</th><th class="num">수출액(억$)</th><th class="num">전년비</th><th class="num" title="최근 3개월 합을 그 앞 3개월 합과 견준 값(분기로 치면 QoQ). 올려 두면 지난 해들 같은 때의 중앙값(평소)">직전 3개월 대비</th><th class="num" title="MoM. 마지막 달을 그 앞 달과 견준 값. 올려 두면 평소 같은 달의 값">전월 대비</th><th class="num">물량</th><th class="num">단가</th></tr></thead>
        <tbody>${d.cats.map(c => `<tr><th scope="row">${esc(c.n)}</th>${num(c.usd, fixed(c.usd / 1e8, 2))}${num(c.yoy, pct(c.yoy))}<td class="num"${c.pace?.q3_norm != null ? ` title="평소 이맘때 ${pctText(c.pace.q3_norm)}"` : ''}>${pct(c.pace?.q3)}</td><td class="num"${c.pace?.mom_norm != null ? ` title="평소 같은 달 ${pctText(c.pace.mom_norm)}"` : ''}>${pct(c.pace?.mom)}</td>${num(c.kg, pct(c.kg))}${num(c.price, pct(c.price))}</tr>`).join('')}</tbody></table></div></div></div>
      <p class="bt-src">${month(d.last_ym)}까지 3개월 확정치의 전년비. 전년비는 한 번 뛴 수준이 열두 달 동안 같은 숫자로 남으므로, 직전 3개월 대비(분기로 치면 QoQ)와 전월 대비(MoM)로 지금도 늘고 있는지를 같이 봅니다. 이 두 값에는 계절이 섞여 있습니다. 관세청. <a href="export.html">나라와 품목 전체 표</a> <a href="demand.html">해외 수요</a></p>
      ${share ? `<h3>수입국 통계에서 한국산 점유</h3><div class="bt-scroll"><table class="tbl bt-tbl bt-fix bt-share"><thead><tr><th>나라</th><th class="num">1년 전</th><th class="num">지금</th><th class="num">기간</th></tr></thead><tbody>${share}</tbody></table></div>
      <p class="bt-src">한국산에는 ODM 이 해외 브랜드에 만들어 준 물량도 섞여 있어 한국 브랜드 점유와는 다릅니다. UN Comtrade</p>` : ''}
      <details class="bt-more"><summary>월별 수출 값 (최근 12개월)</summary><div class="bt-scroll"><table class="tbl bt-tbl bt-fix"><thead><tr><th>월</th><th class="num">수출액(억$)</th><th class="num">1년 전(억$)</th><th class="num">전년비</th><th class="num">전월 대비</th></tr></thead>
        <tbody>${months.map(([x, v, a, b]) => `<tr><th scope="row">${ym(x)}</th><td class="num">${v == null ? '–' : fixed(v / 1e8, 2)}</td><td class="num">${a == null ? '–' : fixed(a / 1e8, 2)}</td><td class="num">${v != null && a ? pct(v / a - 1) : none}</td><td class="num">${v != null && b ? pct(v / b - 1) : none}</td></tr>`).join('')}</tbody></table></div></details>`;
  }

  function renderSources() {
    const stage = n => `<details class="bt-more"${sel === n.stage ? ' open' : ''}><summary><i class="bt-dot ${shade(n.stage)}" aria-hidden="true"></i>${esc(n.stage)} 해석</summary>
      <ul class="bt-lines">${n.lines.map(l => `<li><i class="bt-tag ${l.k}">${TAG[l.k]}</i><span>${esc(l.t)}</span></li>`).join('') || '<li><span class="muted">이 단계에서 말할 수 있는 신호가 없습니다</span></li>'}</ul>
      <dl><dt>하는 일</dt><dd>${esc(n.role)}</dd><dt>핵심 동인</dt><dd>${esc(n.driver)}</dd>
        <dt>반응 구조</dt><dd>${esc(n.react)} <span class="muted">(업종 구조 설명이며 숫자로 검증한 것이 아님)</span></dd>
        <dt>다음에 볼 것</dt><dd>${esc(n.next)}</dd><dt>없는 자료</dt><dd>${esc(n.missing)}</dd>
        <dt>회사</dt><dd>${n.firms.map(esc).join(', ')}${n.notes.length ? `<br><span class="muted">${n.notes.map(esc).join('. ')}</span>` : ''}</dd></dl></details>`;
    const why = data.answers.map(a => `<details class="bt-more"><summary>${esc(a.q)}</summary><ul class="bt-why">${a.why.map(w => `<li>${esc(w)}</li>`).join('')}</ul></details>`).join('');
    $('sources').innerHTML = `<h2 class="bt-h">근거와 출처</h2><div class="bt-two">
      <div><h3>단계별 해석</h3>${(sel ? data.nodes.filter(n => n.stage === sel) : data.nodes).map(stage).join('')}</div>
      <div><h3>결론의 근거</h3>${why}${data.lead ? `<details class="bt-more"><summary>수출이 매출보다 먼저 움직이나</summary><p>${esc(data.lead)}</p></details>` : ''}
        <details class="bt-more"><summary>이 화면에 없는 것</summary><p>올리브영 등 국내 매장 판매, 해외 소매점 재고와 입점 수, 규제(미국 MoCRA, 관세)와 환율의 영향, 중국 현지 브랜드와의 경쟁, 증설과 수주잔고는 담지 않았습니다.
          검색량과 아마존 순위 지표는 매출 예측 시험을 통과한 것이 없어 쓰지 않았습니다.</p></details></div></div>`;
  }

  function render() {
    renderHero(); renderChain(); renderFirms(); renderAnswers(); renderCharts(); renderTables(); renderSources();
    renderStacked(); drawHero(); drawStacked();
    $('asof').textContent = `${U.timeLabel(data.built_at)} 정리`;
    $('foot').innerHTML = `<p>출처: 관세청, 산업부, UN Comtrade, KOSIS, DART, FnGuide 컨센서스. 투자 판단의 참고용이며 정확성을 보장하지 않습니다.</p>`;
  }

  // 단계를 고르면 지표, 표, 차트, 해석이 함께 바뀐다. 같은 단계를 다시 누르면 전체로
  function choose(stage) {
    sel = stage && stage !== sel ? stage : null;
    document.querySelectorAll('.bt-stage').forEach(b => b.setAttribute('aria-pressed', b.dataset.stage === sel));
    renderKpis(); renderFirms(); renderCharts(); renderSources();
  }
  $('chain').addEventListener('click', e => { const b = e.target.closest('.bt-stage'); if (b) choose(b.dataset.stage); });
  $('firms').addEventListener('click', e => { if (e.target.closest('.bt-reset')) choose(null); });

  U.initTheme($('theme'));
  UI.drawer('stock');
  const health = UI.health({ place: el => $('asof').before(el), bannerIn: document.querySelector('main'), onRetry: () => (data ? refresh() : boot()) });
  let timer;
  addEventListener('resize', () => { clearTimeout(timer); timer = setTimeout(() => { if (data) { drawHero(); drawStacked(); drawCharts(); } }, 120); });

  async function boot() {
    health.busy();
    $('msg').hidden = true;
    try {
      data = await U.json('data/beauty.json');
    } catch (e) {
      health.fail();
      $('msg').hidden = false;
      $('msg').textContent = '화장품 자료를 불러오지 못했습니다. 위의 \'다시 받기\'를 눌러 주세요.';
      console.error('beauty.json 받기 실패:', e);
      return;
    }
    render();
    health.ok(data.built_at);
    document.fonts?.ready.then(() => { drawHero(); drawStacked(); drawCharts(); });
    if (location.hash) document.querySelector(location.hash)?.scrollIntoView();    // 주소의 #chain 등으로 들어오면 그 칸으로
  }
  async function refresh() {
    try {
      const next = await U.fresh('data/beauty.json');
      if (next) { data = next; render(); }
      health.ok(data.built_at);
    } catch (e) { health.fail(); }
  }
  boot();
  setInterval(() => { if (!document.hidden && data) refresh(); }, 60000);
  U.live([], () => { if (data) render(); });                                       // 시세가 바뀌면 시총과 POR 을 다시 그린다 (1분마다, 탭으로 돌아올 때)
})();
