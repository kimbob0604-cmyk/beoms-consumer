// 화장품 탭 — data/beauty.json (build_beauty.py). 세 물음(수요·어디의 매출·다음 분기)과 그 근거만 그린다.
// 문장은 빌더의 규칙이 만든다. 여기서는 모양만 낸다.
(() => {
  const $ = id => document.getElementById(id);
  const esc = t => U.esc(String(t));
  const usd = v => (v == null ? '–' : `${(v / 1e8).toLocaleString('ko-KR', { maximumFractionDigits: v >= 1e9 ? 1 : 2 })}억$`);
  const pct = (v, nd = 0) => (v == null ? '<span class="muted">–</span>' : Math.abs(v) < 0.005 && !nd ? '<b>0%</b>' : `<b class="${U.cls(v)}">${U.pct(v, nd)}</b>`);
  const num = (v, html) => `<td class="num" data-v="${v ?? ''}">${html}</td>`;
  const TAG = { up: '호조', warn: '주의', info: '참고' };
  let data = null;

  const opened = new Set();                        // 펼친 근거는 자료가 갱신돼도 열린 채로
  const items = xs => xs.map(w => `<li>${esc(w)}</li>`).join('');
  function renderAnswers() {
    $('answers').innerHTML = `<div class="card bt-answers">${data.answers.map((a, i) => `<div class="bt-a">
      <h2>${esc(a.q)}</h2>
      <div><p class="bt-head">${esc(a.a)}</p><ul>${items(a.why.slice(0, 2))}</ul>
      ${a.why.length > 2 ? `<details data-a="${i}"${opened.has(String(i)) ? ' open' : ''}><summary>근거 ${a.why.length - 2}개 더</summary><ul>${items(a.why.slice(2))}</ul></details>` : ''}
      <a class="bt-go" href="#${a.to}">${a.to === 'demand' ? '수요 표' : a.to === 'chain' ? '밸류체인' : '회사 표'} 보기</a></div></div>`).join('')}</div>`;
    $('answers').querySelectorAll('details').forEach(d => d.addEventListener('toggle', () => opened[d.open ? 'add' : 'delete'](d.dataset.a)));
  }

  function renderDemand() {
    const d = data.demand, m = +d.last_ym.slice(5);
    const share = d.share.map(s => `<li><b>${esc(s.n)}</b> ${(s.prev * 100).toFixed(1)}% → ${(s.share * 100).toFixed(1)}% <span class="muted">(${+s.ym.slice(5)}월까지 3개월)</span></li>`).join('');
    $('demand').innerHTML = `<div class="card bt-card"><h2>수요 <span>${m}월까지 3개월 · 전년비</span></h2>
      <div class="bt-two">
        <div class="tbl-wrap"><table class="tbl bt-tbl"><thead><tr><th>나라</th><th class="num">수출액</th><th class="num">YoY</th></tr></thead>
          <tbody>${d.dest.slice().sort((a, b) => (a.n === '그 밖') - (b.n === '그 밖') || b.usd - a.usd).map(x => `<tr><td>${esc(x.n)}</td>${num(x.usd, usd(x.usd))}${num(x.yoy, pct(x.yoy))}</tr>`).join('')}</tbody></table></div>
        <div class="tbl-wrap"><table class="tbl bt-tbl"><thead><tr><th>품목</th><th class="num">수출액</th><th class="num">YoY</th><th class="num">물량</th><th class="num">단가</th></tr></thead>
          <tbody>${d.cats.map(c => `<tr><td>${esc(c.n)}</td>${num(c.usd, usd(c.usd))}${num(c.yoy, pct(c.yoy))}${num(c.kg, pct(c.kg))}${num(c.price, pct(c.price))}</tr>`).join('')}</tbody></table></div>
      </div>
      ${share ? `<h3>수입국 통계에서 한국산 점유 <span>1년 전 → 지금</span></h3><ul class="bt-share">${share}</ul>` : ''}
      <p class="bt-note">한국산에는 ODM 이 해외 브랜드에 만들어 준 물량도 섞여 있어, 한국 '브랜드' 점유와는 다릅니다. <a href="export.html">나라×품목 표 ›</a> <a href="demand.html">해외 수요 ›</a></p></div>`;
  }

  function renderChain() {
    const node = n => {
      const s = n.stat;
      const sub = s ? [`${s.n}곳`, `중앙값 ${U.pct(s.med, 0)}`, n.opm != null ? `영업이익률 ${(n.opm * 100).toFixed(0)}%` : '', n.dio != null ? `재고 ${n.dio.toFixed(0)}일` : ''].filter(Boolean).join(' · ') : '합계를 낼 값 없음';
      return `<article class="bt-node">
        <header><h3>${esc(n.stage)}</h3><p class="bt-big">${s ? pct(s.sum) : '<span class="muted">–</span>'}</p><p>${sub}</p></header>
        <div>
          <ul class="bt-lines">${n.lines.map(l => `<li><i class="bt-tag ${l.k}">${TAG[l.k]}</i><span>${esc(l.t)}</span></li>`).join('') || '<li><span class="muted">이 노드에서 말할 수 있는 신호가 없습니다</span></li>'}</ul>
          <details><summary>하는 일 · 무엇에 반응하나 · 회사</summary><dl>
            <dt>하는 일</dt><dd>${esc(n.role)}</dd>
            <dt>핵심 동인</dt><dd>${esc(n.driver)}</dd>
            <dt>반응 구조</dt><dd>${esc(n.react)} <span class="muted">(업종 구조 설명 — 숫자로 검증한 것 아님)</span></dd>
            <dt>다음에 볼 것</dt><dd>${esc(n.next)}</dd>
            <dt>없는 자료</dt><dd>${esc(n.missing)}</dd>
            <dt>회사</dt><dd>${n.firms.map(esc).join(', ')}${n.notes.length ? `<br><span class="muted">${n.notes.map(esc).join(' · ')}</span>` : ''}</dd>
          </dl></details>
        </div></article>`;
    };
    $('chain').innerHTML = `<div class="card bt-card"><h2>밸류체인 <span>${data.q.slice(2, 4)}년 ${data.q.slice(-1)}분기 매출 전년비 · 화장품 수출 ${data.export_yoy == null ? '–' : U.pct(data.export_yoy, 0)}</span></h2>
      <p class="bt-note">위에서 아래는 만드는 순서입니다. 먼저 움직인다는 뜻이 아닙니다. 영업이익률·재고일수는 회사 전체의 최근 4개 분기 값입니다.</p>
      ${data.nodes.map(node).join('')}
      ${data.lead ? `<p class="bt-note">${esc(data.lead)}</p>` : ''}</div>`;
  }

  function renderFirms() {
    const flags = f => f.flags.map(x => `<span class="cs-flag ${x.k}" title="${esc(x.why)}">${x.label}</span>`).join('') || '<span class="muted">–</span>';
    const nc = f => (f.nc ? num(f.nc.gap, `${U.eok(f.nc.est)}<small class="cs-sub">컨센 ${f.nc.gap == null ? '없음' : `대비 ${U.pct(f.nc.gap, 1)}`}</small>`) : num(null, '<span class="muted">–</span>'));
    $('firms').innerHTML = `<div class="card bt-card"><h2>회사 <span>${data.firms.length}곳 · 열 제목을 누르면 정렬 · 이름을 누르면 상세</span></h2>
      <div class="tbl-wrap"><table class="tbl cs-tbl bt-tbl bt-firms"><thead><tr><th>회사</th><th>노드</th><th class="num">시총</th><th class="num" title="시총 ÷ 내년 영업이익 컨센서스">내년 POR</th>
        <th class="num">분기 매출 YoY</th><th class="num" title="최근 4개 분기 합, 연결">영업이익률</th><th class="num">4분기 매출 추정</th><th>주의</th></tr></thead>
        <tbody>${data.firms.map(f => `<tr><td class="name-cell">${Stock.link({ c: f.c, n: f.n })}${f.basis ? ' <span class="cs-fit" title="' + esc(f.basis) + '">부문</span>' : ''}${f.q && f.q !== data.q ? ` <span class="cs-fit">${f.q}</span>` : ''}</td>
          <td>${esc(f.stage.split('·')[0])}</td>${num(f.mc, f.mc ? U.eok(f.mc) : '<span class="muted">–</span>')}${num(f.por, f.por ? `${f.por.toFixed(1)}배` : '<span class="muted">–</span>')}
          ${num(f.yoy, pct(f.yoy))}${num(f.opm, f.opm == null ? '<span class="muted">–</span>' : `${(f.opm * 100).toFixed(1)}%`)}${nc(f)}<td class="cs-flags">${flags(f)}</td></tr>`).join('')}</tbody></table></div>
      <p class="bt-note">'주의' 배지의 기준은 <a href="stocks.html?v=ratios">종목 › 재무비율</a> 아래에 적혀 있습니다. '부문' 회사는 매출 전년비만 화장품 부문이고, 영업이익률·4분기 추정·배지는 회사 전체입니다.</p></div>`;
  }

  function render() {
    renderAnswers(); renderDemand(); renderChain(); renderFirms();
    $('asof').textContent = `${U.timeLabel(data.built_at)} 정리`;
    $('basis').textContent = `수출은 ${+data.demand.last_ym.slice(5)}월까지, 회사 실적은 ${data.q.slice(2, 4)}년 ${data.q.slice(-1)}분기까지 반영했습니다.`;
    $('foot').innerHTML = `<p><b>이 탭에 없는 것</b> · 올리브영 등 국내 매장 판매, 해외 소매점 재고·입점 수, 규제(미국 MoCRA·관세)와 환율의 영향, 중국 현지 브랜드와의 경쟁, 증설·수주잔고.
      검색량·아마존 순위 지표는 매출 예측 시험을 통과한 것이 없어 쓰지 않았습니다.</p>
      <p class="muted">출처: 관세청, 산업부, UN Comtrade, KOSIS, DART, FnGuide 컨센서스. 투자 판단의 참고용이며 정확성을 보장하지 않습니다.</p>`;
    // 주소의 #chain 등으로 들어오면 그 칸으로
    if (location.hash) document.querySelector(location.hash)?.scrollIntoView();
  }

  U.initTheme($('theme'));
  UI.drawer('stock');
  const health = UI.health({ place: el => $('asof').before(el), bannerIn: document.querySelector('main'), onRetry: () => (data ? refresh() : boot()) });

  async function boot() {
    health.busy();
    UI.skeleton($('answers'), 'card', 6, 360);
    $('msg').hidden = true;
    try {
      data = await U.json('data/beauty.json');
    } catch (e) {
      UI.settle();
      health.fail();
      $('msg').hidden = false;
      $('msg').textContent = '화장품 자료를 불러오지 못했습니다. python3 build_beauty.py';
      return;
    }
    render();
    UI.settle();
    health.ok(data.built_at);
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
