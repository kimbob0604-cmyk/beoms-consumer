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
  // 막대: 위 두 모서리만 둥글게, 바닥은 축에 붙인다
  const bar = (x, y, w, h, cls) => { const r = Math.min(3, w / 2, h); return `<path class="${cls}" d="M${x},${y + h}V${y + r}q0,-${r} ${r},-${r}h${w - 2 * r}q${r},0 ${r},${r}V${y + h}z"/>`; };

  function drawHero() {
    const el = $('hero-chart'), m = data.demand.monthly;
    if (!el || !m) return;
    const W = el.clientWidth, H = el.clientHeight, L = 46, R = 6, T = 18, B = 22;
    const n = Math.min(24, m.months.length), from = m.months.length - n;
    const cur = m.usd.slice(from), prev = m.months.slice(from).map((_, i) => m.usd[from + i - 12] ?? null);
    const max = niceMax(Math.max(...cur.concat(prev).filter(v => v != null)) / 1e8 * 1.04);
    const x = i => L + (W - L - R) * i / n, bw = Math.max(3, (W - L - R) / n - (W < 500 ? 2 : 4));
    const y = v => T + (H - T - B) * (1 - v / 1e8 / max);
    let g = [0, max / 2, max].map(v => `${v < max ? `<line class="grid" x1="${L}" x2="${W - R}" y1="${y(v * 1e8)}" y2="${y(v * 1e8)}"/>` : ''}<text class="tick" x="${L - 8}" y="${y(v * 1e8) + 4.5}" text-anchor="end">${v ? `${v}억$` : '0'}</text>`).join('');
    g += cur.map((v, i) => (v == null ? '' : bar(x(i) + 1, y(v), bw, H - B - y(v), i >= n - 3 ? 'bar now' : 'bar'))).join('');
    const pts = prev.map((v, i) => (v == null ? null : `${x(i) + 1 + bw / 2},${y(v)}`)).filter(Boolean).join(' ');
    g += `<polyline class="halo" points="${pts}"/><polyline class="ago" points="${pts}"/>`;
    g += `<text class="val" x="${W - R}" y="${Math.min(...cur.slice(-5).filter(v => v != null).map(y)) - 6}" text-anchor="end">${fixed(cur[n - 1] / 1e8)}억$</text>`;
    const step = W < 500 ? 8 : 6;
    for (let i = n - 1; i >= 0; i -= step) g += `<text class="tick" x="${x(i) + 1 + bw / 2}" y="${H - 6}" text-anchor="${i === n - 1 ? 'end' : 'middle'}">${ym(m.months[from + i])}</text>`;
    g += cur.map((v, i) => `<rect class="hit" x="${x(i)}" y="${T}" width="${(W - L - R) / n}" height="${H - T - B}" data-i="${i}"/>`).join('');
    el.innerHTML = svg(W, H, g, `월별 화장품 수출, 최근 ${n}개월. 마지막 달 ${fixed(cur[n - 1] / 1e8)}억 달러`) + '<div class="bt-tip" hidden></div>';
    const tip = el.querySelector('.bt-tip');
    el.querySelectorAll('.hit').forEach(r => {
      const show = () => {
        const i = +r.dataset.i, v = cur[i], a = prev[i];
        tip.innerHTML = `<b>${ym(m.months[from + i])}</b><span>${eokUsd(v)}</span><span>1년 전 ${eokUsd(a)}</span><span>${v != null && a ? pct(v / a - 1) : none}</span>`;
        tip.hidden = false;
        tip.style.left = `${Math.max(0, Math.min(W - tip.offsetWidth, x(i) - tip.offsetWidth / 2))}px`;
      };
      r.addEventListener('pointerenter', show); r.addEventListener('click', show);
    });
    el.onpointerleave = () => { tip.hidden = true; };
  }

  // 가로 막대 한 벌: rows [{name, v, text, cls}], zero 를 기준으로 좌우로 뻗는다
  function hbars(el, rows, { ref, refLabel, labelW, valueW, h, aria }) {
    const W = el.clientWidth, H = h, T = ref == null ? 4 : 22, row = (H - T) / Math.max(rows.length, 1);
    const lo = Math.min(0, ...rows.map(r => r.v), ref ?? 0), hi = Math.max(0, ...rows.map(r => r.v), ref ?? 0);
    const negPad = lo < 0 ? 56 : 0;      // 음수 값 글자가 이름과 겹치지 않게
    const x0 = labelW + negPad, x1 = W - valueW, x = v => x0 + (x1 - x0) * (v - lo) / (hi - lo || 1);
    let g = '';
    rows.forEach((r, i) => {
      const cy = T + row * i + row / 2, bh = Math.min(14, row - 6), a = x(Math.min(0, r.v)), b = x(Math.max(0, r.v));
      g += `<text class="name" x="0" y="${cy + 4.5}">${esc(r.name)}</text>`;
      g += `<rect class="${r.cls}" x="${a}" y="${cy - bh / 2}" width="${Math.max(1, b - a)}" height="${bh}" rx="2"/>`;
      g += r.v < 0 ? `<text class="val ${r.tcls || ''}" x="${a - 6}" y="${cy + 4.5}" text-anchor="end">${r.text}</text>`
        : `<text class="val ${r.tcls || ''}" x="${b + 6}" y="${cy + 4.5}">${r.text}</text>`;
    });
    g += `<line class="axis" x1="${x(0)}" x2="${x(0)}" y1="${T}" y2="${H}"/>`;
    if (ref != null) g += `<line class="ref" x1="${x(ref)}" x2="${x(ref)}" y1="${T - 6}" y2="${H}"/><text class="tick" x="${x(ref)}" y="${T - 10}" text-anchor="middle">${esc(refLabel)}</text>`;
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
    $('hero-cap').innerHTML = `<span class="bt-key"><i class="k-bar"></i>월 수출</span><span class="bt-key"><i class="k-now"></i>최근 3개월</span><span class="bt-key"><i class="k-ago"></i>1년 전 같은 달</span>`
      + `<span class="bt-src">${d.last_ym.slice(0, 4)}년 ${month(d.last_ym)}까지 확정치, 단위 억 달러, 관세청</span>`;
    renderKpis();
  }

  function renderKpis() {
    const d = data.demand, p = d.prelim, s = sel || DEFAULT_STAGE, node = nodeOf(s), st = node?.stat;
    const item = (label, value, delta, note) => `<div class="bt-metric"><dt>${label}</dt><dd><strong>${value}</strong>${delta ? `<span>${delta}</span>` : ''}</dd><dd class="note">${note}</dd></div>`;
    $('kpis').innerHTML = [
      item('최근 3개월 수출', `${fixed(d.final.usd / 1e8)}억$`, pct(d.final.yoy), `${month(d.last_ym)}까지 확정, 전년비`),
      p ? item(`${month(p.ym)} 잠정치`, `${fixed(p.usd / 1e8)}억$`, pct(p.yoy), p.prev == null ? '산업부' : `산업부, 전달 ${pctText(p.prev)}`)
        : item('잠정치', '–', '', '확정치보다 새 잠정치 없음'),
      item(`${esc(SHORT[s] || s)} ${data.q.slice(-1)}분기 매출 전년비`, st ? pct(st.sum) : '–', '', st ? `${st.n}곳 합계, 중앙값 ${pctText(st.med)}` : '합계를 낼 값 없음'),
    ].join('');
  }

  // ---------- 밸류체인: 원료와 용기가 나란히 제조로 들어간다 ----------
  function renderChain() {
    // 막대 눈금은 다섯 단계와 수출이 함께 쓴다 (화면 표시용 비율)
    const top = Math.max(...data.nodes.map(n => Math.abs(n.stat?.sum ?? 0)), Math.abs(data.export_yoy ?? 0)) * 1.08 || 1;
    const at = v => `${(Math.abs(v) / top * 100).toFixed(1)}%`;
    const bar = s => `<span class="bt-bar" aria-hidden="true">${s ? `<i style="width:${at(s.sum)}"></i>` : ''}${data.export_yoy != null ? `<em style="left:${at(data.export_yoy)}"></em>` : ''}</span>`;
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
      ${num(f.mc, f.mc ? comma(f.mc) : none)}
      ${num(f.por, f.por ? fixed(f.por) : none)}
      ${num(f.opm, f.opm == null ? none : `${fixed(f.opm * 100)}%`)}
      ${num(f.nc?.est, f.nc ? comma(f.nc.est) : none)}
      ${num(f.nc?.gap, f.nc?.gap == null ? none : pct(f.nc.gap))}
      <td class="cs-flags">${flags(f)}</td></tr>`).join('');
    $('firms').innerHTML = `<div class="bt-sechead"><h2>주요 기업 비교</h2><p>${sel ? `${esc(sel)} ${list.length}곳${inSum && inSum !== list.length ? `, 단계 합계에는 비교할 수 있는 ${inSum}곳만 들어갑니다` : ''}` : `전체 ${list.length}곳, 시총이 큰 순`}. 열 제목을 누르면 정렬합니다.</p>
        ${sel ? '<button type="button" class="bt-reset" data-stage="">전체 보기</button>' : ''}</div>
      <div class="bt-scroll" tabindex="0" role="region" aria-label="회사 비교표"><table class="tbl bt-tbl bt-firms"><thead><tr>
        <th>회사</th><th>단계</th><th class="num" title="${qLabel()} 매출의 전년비">분기 매출 전년비</th><th class="num">시총(억원)</th><th class="num" title="시총 ÷ 내년 영업이익 컨센서스">내년 POR(배)</th>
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
      { labelW: 98, valueW: 108, h: Math.min(300, dest.length * 36 + 4), aria: '나라별 화장품 수출액과 전년비' });
    let list = data.firms.filter(x => x.yoy != null && (!sel || x.stage === sel)).sort((a, b) => b.yoy - a.yoy);
    if (!sel && list.length > 12) list = list.slice(0, 6).concat(list.slice(-6));
    hbars(f, list.map(x => ({ name: x.n.length > 9 ? `${x.n.slice(0, 8)}…` : x.n, v: x.yoy, cls: x.yoy < 0 ? 'bar-down' : 'bar-up', tcls: U.cls(x.yoy), text: pctText(x.yoy) })),
      { labelW: 118, valueW: 62, ref: data.export_yoy, refLabel: `수출 ${pctText(data.export_yoy)}`, h: Math.min(320, Math.max(280, list.length * 26 + 22)), aria: '회사별 분기 매출 전년비' });
  }

  function renderTables() {
    const d = data.demand, m = data.demand.monthly, last = m.months.length - 1;
    const dest = d.dest.slice().sort((a, b) => (a.n === '그 밖') - (b.n === '그 밖') || b.usd - a.usd);
    const months = m.months.map((x, i) => [x, m.usd[i], m.usd[i - 12] ?? null]).slice(last - 11).reverse();
    const share = d.share.map(s => `<tr><th scope="row">${esc(s.n)}</th><td class="num">${fixed(s.prev * 100)}%</td><td class="num">${fixed(s.share * 100)}%</td><td class="num">${+s.ym.slice(5)}월까지 3개월</td></tr>`).join('');
    $('demand').innerHTML = `<h2 class="bt-h">비교표</h2><div class="bt-two">
      <div><h3>나라별 수출</h3><div class="bt-scroll"><table class="tbl bt-tbl bt-fix"><thead><tr><th>나라</th><th class="num">수출액(억$)</th><th class="num">전년비</th></tr></thead>
        <tbody>${dest.map(x => `<tr><th scope="row">${esc(x.n)}</th>${num(x.usd, fixed(x.usd / 1e8, 2))}${num(x.yoy, pct(x.yoy))}</tr>`).join('')}</tbody></table></div></div>
      <div><h3>품목별 수출</h3><div class="bt-scroll"><table class="tbl bt-tbl bt-fix"><thead><tr><th>품목</th><th class="num">수출액(억$)</th><th class="num">전년비</th><th class="num">물량</th><th class="num">단가</th></tr></thead>
        <tbody>${d.cats.map(c => `<tr><th scope="row">${esc(c.n)}</th>${num(c.usd, fixed(c.usd / 1e8, 2))}${num(c.yoy, pct(c.yoy))}${num(c.kg, pct(c.kg))}${num(c.price, pct(c.price))}</tr>`).join('')}</tbody></table></div></div></div>
      <p class="bt-src">${month(d.last_ym)}까지 3개월 확정치의 전년비. 관세청. <a href="export.html">나라와 품목 전체 표</a> <a href="demand.html">해외 수요</a></p>
      ${share ? `<h3>수입국 통계에서 한국산 점유</h3><div class="bt-scroll"><table class="tbl bt-tbl bt-fix bt-share"><thead><tr><th>나라</th><th class="num">1년 전</th><th class="num">지금</th><th class="num">기간</th></tr></thead><tbody>${share}</tbody></table></div>
      <p class="bt-src">한국산에는 ODM 이 해외 브랜드에 만들어 준 물량도 섞여 있어 한국 브랜드 점유와는 다릅니다. UN Comtrade</p>` : ''}
      <details class="bt-more"><summary>월별 수출 값 (최근 12개월)</summary><div class="bt-scroll"><table class="tbl bt-tbl bt-fix"><thead><tr><th>월</th><th class="num">수출액(억$)</th><th class="num">1년 전(억$)</th><th class="num">전년비</th></tr></thead>
        <tbody>${months.map(([x, v, a]) => `<tr><th scope="row">${ym(x)}</th><td class="num">${v == null ? '–' : fixed(v / 1e8, 2)}</td><td class="num">${a == null ? '–' : fixed(a / 1e8, 2)}</td><td class="num">${v != null && a ? pct(v / a - 1) : none}</td></tr>`).join('')}</tbody></table></div></details>`;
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
    drawHero();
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
  addEventListener('resize', () => { clearTimeout(timer); timer = setTimeout(() => { if (data) { drawHero(); drawCharts(); } }, 120); });

  async function boot() {
    health.busy();
    $('msg').hidden = true;
    try {
      data = await U.json('data/beauty.json');
    } catch (e) {
      health.fail();
      $('msg').hidden = false;
      $('msg').textContent = '화장품 자료를 불러오지 못했습니다. python3 build_beauty.py';
      return;
    }
    render();
    health.ok(data.built_at);
    document.fonts?.ready.then(() => { drawHero(); drawCharts(); });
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
})();

// 실제품 사진(합법 출처)·Amazon 부재 설명·CatchMoments 역분석 우선순위 — 랭킹 섹션 뒤에 삽입
(() => {
  const rank = document.querySelector('.bt-rank');
  if (!rank || document.querySelector('.bt-extras')) return;
  const s = document.createElement('section');
  s.className = 'bt-extras';
  s.setAttribute('aria-label', '제품 사진과 채널 설명');
  s.innerHTML = `<figure class="bt-photo"><img src="https://images.unsplash.com/photo-1741896135490-4062a3b21abf?fm=jpg&q=80&w=1200&auto=format&fit=crop" alt="조선미녀·SKIN1004 센텔라·Cos De BAHA 실제 스킨케어 제품 사진" loading="lazy"><figcaption><b>실제품 사진</b> · 조선미녀·SKIN1004·Cos De BAHA. 사진 <a href="https://unsplash.com/photos/9PnU-U7V6YE">Maria Lupan / Unsplash</a>(Unsplash 라이선스). 몰 상품 사진은 저작권 때문에 그대로 가져오지 않습니다.</figcaption></figure>
  <article class="bt-note"><span class="tag">왜 Amazon이 없나</span><h3>Amazon 랭킹은 다른 파이프라인입니다</h3><p>위 4개 몰 랭킹은 CatchMoments 국내 채널 수집이라 Amazon이 없습니다. Amazon Top 100은 NH투자증권 리서치 PDF를 수동으로 넣는 amazon_top100.py가 따로 처리해 홈 데이터로 보내며, 새 PDF가 없으면 건너뜁니다. 또 아마존 순위 지표는 매출 예측 시험을 통과한 것이 없어 이 화면의 결론에는 쓰지 않습니다.</p><p><a href="./">홈에서 Amazon Top 100 보기</a></p></article>
  <article class="bt-note"><span class="tag">CatchMoments 역분석 우선순위</span><h3>필요한 기능, 순서대로</h3><ul><li><b>P0</b> 순위 변동(▲▼·신규)과 기획·증정 태그</li><li><b>P1</b> 브랜드 언급 모멘텀(30일 vs 직전 30일)과 채널 기여</li><li><b>P2</b> 뜨는 콘텐츠·크리에이터 도달 배수(협찬 라벨)</li><li><b>P3</b> 신규 광고 집행일수·이벤트 캘린더·주간 KPI 스파크라인</li></ul><p>이번 적용: 유리 렌즈 기능 레이어, 실제품 사진, Amazon 부재 설명.</p></article>`;
  rank.after(s);
})();
