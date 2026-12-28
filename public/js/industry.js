// 업계 화면 (industry.html). collect_industry.py 가 만든 data/industry.json 을 읽어 네 구역을 그린다.
// 요즘 화장법(정리한 목록 + 구글 검색 관심도), 틱톡 흐름, 매체 새 글, 산업 읽는 법.
// 머리(기준 시각, 테마, 종목 패널)는 consumer.js 가 맡고, 이 파일은 이 화면의 구역만 그린다.
(() => {
  const $ = id => document.getElementById(id);
  if (!$('primer')) return;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const day = d => (d ? `${+d.slice(5, 7)}/${+d.slice(8, 10)}` : '');
  const GEO = { KR: '한국', US: '미국', JP: '일본', CN: '중국', EU: '유럽', GLOBAL: '여러 나라' };
  const host = u => { try { return new URL(u).hostname.replace(/^www\./, ''); } catch (e) { return ''; } };
  const safe = u => (/^https?:\/\//.test(u || '') ? esc(u) : '#');
  const st = { kind: 'all', press: 'all' };
  let data = null;

  // 작은 추세선. 값은 0~100 상대 지수
  function spark(v, w = 132, h = 30) {
    if (!v || v.length < 2) return '';
    const top = Math.max(...v, 1), x = i => (i / (v.length - 1) * (w - 2) + 1).toFixed(1), y = n => (h - 2 - n / top * (h - 4)).toFixed(1);
    return `<svg class="in-spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline fill="none" stroke="currentColor" stroke-width="1.3" points="${v.map((n, i) => `${x(i)},${y(n)}`).join(' ')}"/><circle cx="${x(v.length - 1)}" cy="${y(v.at(-1))}" r="2" fill="currentColor"/></svg>`;
  }
  const seg = (key, opts) => `<span class="seg" role="group">${opts.map(([k, l]) => `<button type="button" data-in="${key}" data-v="${esc(k)}" class="${st[key] === k ? 'on' : ''}" aria-pressed="${st[key] === k}">${esc(l)}</button>`).join('')}</span>`;
  const links = src => (src || []).map(u => `<a href="${safe(u)}" target="_blank" rel="noopener">${esc(host(u))} ↗</a>`).join(' ');

  function trendLine(t) {
    if (!t) return '<span class="muted small">검색 관심도 아직 받지 않음</span>';
    if (t.quiet) return `<span class="muted small">검색량이 적어 흐름을 읽기 어려움</span>`;
    const m1 = t.m1 == null ? '' : `, 앞 4주보다 <b class="${t.m1 >= 0 ? 'up' : 'down'}">${t.m1 >= 0 ? '+' : ''}${Math.round(t.m1 * 100)}%</b>`;
    return `<span class="in-now">최근 4주 <b>${t.now}</b><span class="muted">/100</span>${m1}</span>`;
  }

  function renderLooks() {
    const all = data.looks?.items || [];
    if (!all.length) { $('looks').innerHTML = ''; return; }
    const kinds = [...new Set(all.map(x => x.kind).filter(Boolean))];
    const rows = all.filter(x => st.kind === 'all' || x.kind === st.kind);
    const one = x => {
      const t = x.trend;
      return `<details class="in-one"><summary>
          <span class="in-name"><b>${esc(x.name)}</b>${x.en ? ` <small class="muted">${esc(x.en)}</small>` : ''}</span>
          <span class="in-tags muted small">${[x.kind, (x.where || []).map(g => GEO[g] || g).join(', ')].filter(Boolean).map(esc).join(', ')}</span>
          <span class="in-trend">${t && !t.quiet ? spark(t.v) : ''}${trendLine(t)}</span></summary>
        <div class="in-body">
          <p>${esc(x.what)}</p>
          <p class="muted small">${[x.since ? `기사로 확인되는 때 ${esc(x.since)}부터` : '', (x.goods || []).length ? `이어지는 제품군 ${x.goods.map(esc).join(', ')}` : ''].filter(Boolean).join('. ')}</p>
          ${t ? `<p class="muted small">검색 관심도는 ${t.by === 'naver' ? '네이버' : `구글 ${esc(GEO[t.geo] || t.geo)}`}에서 "${esc(t.kw)}" 검색을 최근 12개월 최고점 100 으로 본 값입니다${t.peak ? `. 최고점은 ${day(t.peak)} 주` : ''}${t.start ? `, 관심이 붙기 시작한 때는 ${day(t.start)} 주` : ''}. ${day(t.at)} 받음</p>` : ''}
          <p class="small">${links(x.src)}</p>
        </div></details>`;
    };
    $('looks').innerHTML = `<div class="card cs-chain"><div class="cs-d-head"><h3>요즘 화장법 <small class="muted">${all.length}가지, ${day(data.looks.checked)} 정리. 이름을 누르면 설명과 출처가 열립니다</small></h3>
        ${kinds.length > 1 ? seg('kind', [['all', '전체'], ...kinds.map(k => [k, k])]) : ''}</div>
      ${rows.map(one).join('')}
      <p class="muted small in-foot">목록은 매거진과 업계지 기사로 확인한 것을 사람이 정리했고, 검색 관심도만 매주 새로 받습니다(한국 낱말은 네이버, 그 밖에는 구글). 관심도는 낱말마다 자기 최고점과 견준 값이라 화장법끼리 크기를 견줄 수 없고, 판매량도 아닙니다.</p></div>`;
  }

  function renderTiktok() {
    const t = data.tiktok || {}, live = t.live?.items || [], items = t.items || [];
    if (!live.length && !items.length) { $('tiktok').innerHTML = ''; return; }
    const views = n => (n >= 1e9 ? `${(n / 1e9).toFixed(1)}B` : n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}K` : String(n ?? ''));
    $('tiktok').innerHTML = `<div class="card cs-chain"><div class="cs-d-head"><h3>틱톡 흐름 <small class="muted">${items.length ? `정리한 흐름 ${items.length}가지, ${day(t.checked)} 정리` : ''}</small></h3></div>
      ${live.length ? `<p class="in-live"><span class="muted small">미국 뷰티 상위 해시태그, 최근 7일 조회수 (${day(t.live.at)} 받음)</span> ${live.map(x => `<span class="in-tag"><b>${esc(x.tag)}</b> <span class="muted">${views(x.views)}</span></span>`).join(' ')}</p>` : ''}
      ${items.map(x => `<details class="in-one"><summary><span class="in-name"><b>${esc(x.tag)}</b></span><span class="in-tags muted small">${(x.goods || []).map(esc).join(', ')}</span></summary>
        <div class="in-body"><p>${esc(x.what)}</p>${x.loose ? '<p class="muted small">기사에 나온 이름을 옮긴 것이라 틱톡의 실제 태그 표기와 다를 수 있습니다</p>' : ''}<p class="small">${links(x.src)}</p></div></details>`).join('')}
      <p class="muted small in-foot">틱톡 앱 화면은 로그인이 필요해 직접 읽지 않습니다. 해시태그 조회수는 공개 집계 표를 날마다 받고, 흐름 설명은 기사로 확인해 정리한 것입니다. 조회수는 판매량이 아닙니다.</p></div>`;
  }

  function renderPress() {
    const p = data.press || {}, items = p.items || [], sources = p.sources || [];
    if (!items.length && !sources.length) { $('press').innerHTML = ''; return; }
    const kinds = [...new Set(items.map(x => x.kind).filter(Boolean))];
    const rows = items.filter(x => st.press === 'all' || x.kind === st.press);
    const quiet = sources.filter(s => !s.feed), bad = sources.filter(s => s.feed && s.ok === false);
    $('press').innerHTML = `<div class="card cs-chain"><div class="cs-d-head"><h3>매체 새 글 <small class="muted">최근 ${p.days || 14}일 ${items.length}건, ${day(p.at)} 받음</small></h3>
        ${kinds.length > 1 ? seg('press', [['all', '전체'], ...kinds.map(k => [k, k])]) : ''}</div>
      <ul class="in-press">${rows.map(x => `<li><span class="in-d muted">${day(x.d)}</span><span class="in-src">${esc(x.src)}</span><a href="${safe(x.u)}" target="_blank" rel="noopener">${esc(x.t)}</a></li>`).join('')}</ul>
      ${quiet.length ? `<p class="small in-more"><span class="muted">새 글을 자동으로 받지 못하는 매체</span> ${quiet.map(s => `<a href="${safe(s.url)}" target="_blank" rel="noopener">${esc(s.name)} ↗</a>${s.insta ? `<span class="muted">@${esc(s.insta.replace(/^@/, ''))}</span>` : ''}`).join(' ')}</p>` : ''}
      ${bad.length ? `<p class="muted small">이번에 받지 못한 매체: ${bad.map(s => esc(s.name)).join(', ')}. 지난 글은 그대로 둡니다.</p>` : ''}
      <p class="muted small in-foot">매체가 공개한 새 글 목록(RSS)에서 제목과 링크만 받습니다. 뷰티 전문이 아닌 매체는 제목이나 분류에 뷰티 낱말이 있는 글만 싣습니다. 인스타그램은 로그인이 필요해 읽지 않고 매거진 누리집으로 대신합니다.</p></div>`;
  }

  function renderPrimer() {
    const p = data.primer || {}, chapters = p.chapters || [], sources = p.sources || [];
    if (!chapters.length) { $('primer').innerHTML = ''; return; }
    const cite = n => `<a class="in-cite" href="#in-src-${+n}" data-cite="${+n}">${+n}</a>`;
    $('primer').innerHTML = `<div class="card cs-chain"><div class="cs-d-head"><h3>산업 읽는 법 <small class="muted">${chapters.length}장 ${chapters.reduce((a, c) => a + (c.points || []).length, 0)}요점, ${day(p.checked)} 정리. 장 제목을 누르면 열립니다</small></h3></div>
      ${chapters.map((c, i) => `<details class="in-one in-chapter" id="in-${esc(c.id)}"${i === 0 ? ' open' : ''}><summary><span class="in-no muted">${i + 1}</span><span class="in-name"><b>${esc(c.title)}</b></span><span class="in-lead muted">${esc(c.lead)}</span></summary>
        <div class="in-body">
          <dl class="in-points">${(c.points || []).map(x => `<div><dt>${esc(x.h)}</dt><dd>${esc(x.t)} <span class="in-cites">${(x.src || []).map(cite).join('')}</span></dd></div>`).join('')}</dl>
          ${(c.terms || []).length ? `<dl class="in-terms" aria-label="용어">${c.terms.map(t => `<div><dt>${esc(t.w)}</dt><dd>${esc(t.d)}</dd></div>`).join('')}</dl>` : ''}
        </div></details>`).join('')}
      <details class="in-one in-sources" id="in-sources"><summary><span class="in-name"><b>출처</b></span><span class="in-lead muted">${sources.length}건. 요점 끝의 번호가 이 목록의 번호입니다</span></summary>
        <ol class="in-srclist">${sources.map(s => `<li id="in-src-${+s.n}" value="${+s.n}"><a href="${safe(s.url)}" target="_blank" rel="noopener">${esc(s.name)} ↗</a> <span class="muted">${esc(s.date || '')}</span></li>`).join('')}</ol></details>
      <p class="muted small in-foot">공시와 기관 자료, 업계지 기사를 읽고 구조를 풀어 쓴 글입니다. 시황이 아니라 배경 설명이라 자주 바뀌지 않고, 제도나 채널이 바뀌면 정리한 날을 고쳐 적습니다. 특정 종목에 대한 의견이 아닙니다.</p></div>`;
  }

  function render() {
    if (!data) return;
    renderLooks(); renderTiktok(); renderPress(); renderPrimer();
  }

  document.addEventListener('click', e => {
    const b = e.target.closest('[data-in]');
    if (b) { st[b.dataset.in] = b.dataset.v; render(); return; }
    const c = e.target.closest('[data-cite]');                       // 출처 번호를 누르면 출처 목록을 열고 그 줄로 간다
    if (c) {
      e.preventDefault();
      const box = $('in-sources'), li = $(`in-src-${c.dataset.cite}`);
      if (box) box.open = true;
      if (li) { li.scrollIntoView({ block: 'center' }); li.classList.add('hit'); setTimeout(() => li.classList.remove('hit'), 1600); }
    }
  });

  // U.json, U.fresh 는 배포본의 잠금(암호화)까지 풀어 준다. 파일이 없으면 구역을 비워 둔다
  async function load() {
    try {
      const next = data ? await U.fresh('data/industry.json') : await U.json('data/industry.json');
      if (next) { data = next; render(); }
    } catch (e) {
      if (!data) $('primer').innerHTML = '<p class="muted">업계 자료를 아직 만들지 않았습니다.</p>';
    }
  }
  load();
  setInterval(() => { if (!document.hidden) load(); }, 600000);
})();
