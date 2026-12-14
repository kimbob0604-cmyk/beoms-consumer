// 수출 탭 표지: 핵심 숫자 하나, '자료로 바로', 회사별 지역 수출 표.
// Morph 는 필터, 정렬에만 쓰기로 했는데 이 탭에는 보이는 필터와 정렬이 없어 넣지 않았다.
// 숫자는 받은 그대로 적고 움직이지 않는다.
(() => {
  const num = document.getElementById('cover-num');
  const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ---------- 핵심 숫자: 산업부 잠정치가 확정치보다 새로우면 잠정치, 아니면 확정치 ----------
  function pick(d) {
    const g = d.prelim?.groups?.find(x => x.id === '화장품');
    if (g && g.usd != null && d.prelim.ym > (d.decomp?.last || d.last_ym)) {
      const prev = g.prev?.find(p => p.usd);
      return { ym: d.prelim.ym, kind: '잠정', usd: g.usd, yoy: g.yoy, mom: prev && g.usd / prev.usd - 1,
        source: `산업부 수출입 동향, ${d.prelim.released || ''} 발표` };
    }
    const p = d.decomp?.panels?.find(x => x.title.startsWith('화장품') && x.title.includes('품목'));
    if (!p) return null;
    const sum = i => p.names.reduce((a, k) => a + (p.values[k][i] || 0), 0), n = d.decomp.months.length;
    return { ym: d.decomp.last, kind: '확정', usd: sum(n - 1), yoy: p.yoy[n - 1], mom: sum(n - 2) ? sum(n - 1) / sum(n - 2) - 1 : null, source: '관세청 통관 확정치' };
  }
  const pct = v => (v == null ? null : `${v > 0 ? '+' : ''}${(v * 100).toFixed(1)}%`);
  // ---------- 회사별: 대표 흐름이 회사 지역(시군구) 수출인 화장품 종목. 시총 큰 순 ----------
  function firms(d) {
    const rows = d.stocks.map(s => ({ s, f: s.flows.find(f => f.id === s.main) })).filter(x => x.f?.kind === 'sigungu').sort((a, b) => (b.s.mc || 0) - (a.s.mc || 0));
    const line = v => {
      const xs = v.slice(-24).map((y, i) => [i, y]).filter(p => p[1] != null);
      const hi = Math.max(...xs.map(p => p[1]), 1), n = Math.min(v.length, 24);
      return `<svg aria-hidden="true" class="cs-spark" width="96" height="26" viewBox="0 0 96 26"><polyline points="${xs.map(p => `${(1 + p[0] / (n - 1) * 94).toFixed(1)},${(24 - p[1] / hi * 22).toFixed(1)}`).join(' ')}"/></svg>`;
    };
    const tr = ({ s, f }) => {
      let i = f.usd.length - 1;
      while (i >= 0 && f.usd[i] == null) i--;
      const sum = e => (e >= 2 && [0, 1, 2].every(k => f.usd[e - k] != null) ? f.usd[e] + f.usd[e - 1] + f.usd[e - 2] : null);
      const now = sum(i), was = sum(i - 12), y = now != null && was > 0 ? now / was - 1 : null;
      return `<tr><td><button class="linkish cs-pick" data-s="${U.esc(s.c)}">${U.esc(s.n)}</button><small class="muted cs-reg-m">${U.esc(f.label)}</small></td><td class="cs-reg">${U.esc(f.label)}</td>
        <td class="num">${i < 0 ? '–' : `<b>${(f.usd[i] / 1e6).toFixed(1)}</b><br><small class="muted">${d.months[i].slice(2).replace('-', '.')}</small>`}</td>
        <td class="num">${y == null ? '–' : `<b class="${U.cls(y)}">${U.pct(y, 0)}</b>`}</td>
        <td class="num">${f.cover == null ? '–' : `${Math.round(f.cover * 100)}%`}</td><td class="cs-long">${line(f.usd)}</td></tr>`;
    };
    document.getElementById('firms').innerHTML = !rows.length ? '' : `<div class="card cs-chain"><div class="cs-d-head"><h3>회사별 지역 수출 <small class="muted">회사 공장, 본사가 있는 시군구의 수출. 같은 지역의 다른 회사 물량이 섞일 수 있습니다</small></h3></div>
      <div class="tbl-wrap"><table class="tbl cs-watch" data-nosort><thead><tr><th>회사</th><th class="cs-reg">지역 흐름</th><th class="num">최근 월<br><small class="muted">백만$</small></th><th class="num">3개월 전년비</th><th class="num">매출 대비</th><th class="cs-long">24개월</th></tr></thead>
      <tbody>${rows.map(tr).join('')}</tbody></table></div></div>`;
  }
  async function fill() {
    let x = null;
    try { const d = await U.json('data/consumer.json'); x = pick(d); firms(d); } catch (e) { /* 아래 자료 칸이 실패를 알린다 */ }
    if (!x) { num.innerHTML = '<p>수출 숫자를 불러오지 못했습니다</p>'; return; }
    const d = [['전년비', pct(x.yoy)], ['전월비', pct(x.mom)]].filter(a => a[1]).map(a => `${a[0]} ${a[1]}`).join(', ');
    num.innerHTML = `<p>${+x.ym.slice(5)}월 화장품 수출 ${x.kind}치</p><strong>${(x.usd / 1e8).toFixed(1)}억$</strong><span class="d">${d}</span><small>${U.esc(x.source)}</small>`;
  }
  fill();

  // ---------- 자료로 바로: 내려가고 초점도 옮긴다 ----------
  document.querySelector('.cover-go').addEventListener('click', e => {
    e.preventDefault();
    const t = document.getElementById('filters');
    t.tabIndex = -1;
    t.scrollIntoView({ behavior: still() ? 'auto' : 'smooth', block: 'start' });
    t.focus({ preventScroll: true });
  });

  // ---------- 주소에 #구역이 있으면 자료가 그려진 뒤 그 자리로 (표지를 건너뛴다) ----------
  const id = location.hash.slice(1);
  if (id) {
    const seen = new MutationObserver(() => {
      const t = document.getElementById(id);
      if (!t?.childElementCount) return;
      seen.disconnect();
      requestAnimationFrame(() => t.scrollIntoView({ block: 'start' }));
    });
    seen.observe(main, { childList: true, subtree: true });
  }
})();
