// 수출 탭 표지, 이어지는 자료 안내, 지역 수출 지표 표.
// 자료를 따로 받지 않는다. consumer.js 가 그릴 때마다 보내는 cs:data 를 받아 같이 갱신한다(실패는 cs:fail).
// Morph 는 필터, 정렬에만 쓰기로 했는데 이 탭에는 보이는 필터와 정렬이 없어 넣지 않았다.
window.Cover = (() => {
  const COSMETIC = new Set(['skin', 'color', 'mask', 'hair', 'cleanse']);    // 산업부 '화장품' 범위
  const prevYm = ym => { const [y, m] = ym.split('-').map(Number); return m === 1 ? `${y - 1}-12` : `${y}-${String(m - 1).padStart(2, '0')}`; };
  const month = ym => `${+ym.slice(5)}월`;
  // 하나라도 비면 합계를 내지 않는다
  const total = v => (v.length && v.every(x => x != null) ? v.reduce((a, b) => a + b, 0) : null);
  const panel = (d, word) => d.decomp?.panels?.find(p => p.title.startsWith('화장품') && p.title.includes(word));
  const column = (p, i) => {
    const required = p.required ?? p.names;
    if (i < 0 || required.some(k => !p.names.includes(k) || p.values[k]?.[i] == null)) return null;
    return total(p.names.map(k => p.values[k]?.[i]).filter(v => v != null));
  };

  // 핵심 숫자: 잠정치가 확정치보다 새 달이면 잠정치, 아니면 확정치. 전월비는 바로 앞 달이 있을 때만
  function latest(d) {
    const done = d.decomp?.last;
    const g = d.prelim?.groups?.find(x => x.id === '화장품');
    if (g && g.usd != null && (!done || d.prelim.ym > done)) {
      const before = g.prev?.find(p => p.ym === prevYm(d.prelim.ym)
        && p.released && p.released === d.prelim.released && p.url && p.url === d.prelim.url)?.usd ?? null;
      return { ym: d.prelim.ym, kind: '잠정치', usd: g.usd, yoy: g.yoy, before, mom: before ? g.usd / before - 1 : null,
        source: `산업부 수출입 동향, ${d.prelim.released || '발표일 자료 없음'} 발표`, final: done || null };
    }
    const p = panel(d, '품목');
    if (!p || !done) return null;
    const i = d.decomp.months.indexOf(done), usd = column(p, i), before = i > 0 && d.decomp.months[i - 1] === prevYm(done) ? column(p, i - 1) : null;
    return { ym: done, kind: '확정치', usd, yoy: usd == null || (i >= 12 && column(p, i - 12) == null) ? null : p.yoy[i], before, mom: usd != null && before ? usd / before - 1 : null,
      source: `관세청 통관 확정치, ${d.decomp.collected ? `${d.decomp.collected.slice(0, 10)} 수집` : '수집일 자료 없음'} (발표일은 자료에 없음)`, final: done };
  }

  // 어느 나라(또는 지역)가 많이 샀나: 잠정치는 산업부 품목 설명의 나라별, 확정치는 분해 표의 마지막 달
  function places(d) {
    const x = latest(d);
    if (!x) return null;
    if (x.kind === '잠정치') {
      const g = d.prelim.groups.find(v => v.id === '화장품');
      const top = (g.countries || []).filter(c => c.usd != null).slice().sort((a, b) => b.usd - a.usd).slice(0, 3).map(c => ({ n: c.n, usd: c.usd, yoy: c.yoy }));
      return top.length ? { top, period: `${month(x.ym)} ${g.span || '집계 기간 자료 없음'}` } : null;
    }
    const p = panel(d, '나라'), i = d.decomp.months.indexOf(x.ym);
    if (!p || column(p, i) == null) return null;
    const top = p.names.filter(k => k !== '그 밖' && p.values[k]?.[i] != null).map(k => ({ n: k, usd: p.values[k][i], yoy: i >= 12 && p.values[k][i - 12] ? p.values[k][i] / p.values[k][i - 12] - 1 : null }))
      .sort((a, b) => b.usd - a.usd).slice(0, 3);
    return { top, period: `${month(x.ym)} 1일~말일` };
  }

  function last(v) { for (let i = v.length - 1; i >= 0; i--) if (v[i] != null) return i; return -1; }
  // 최근 3개월의 전년비. 여섯 달 중 하나라도 비면 내지 않는다
  function yoy3(v, i) {
    const sum = e => (e >= 2 ? total([v[e], v[e - 1], v[e - 2]]) : null);
    const now = sum(i), was = sum(i - 12);
    return now != null && was > 0 ? now / was - 1 : null;
  }

  // 지역 수출 지표. 화장품이 아닌 품목이 섞인 흐름은 화장품만 다시 더한 값을 쓰고, 다시 더할 수 없으면 따로 뺀다
  function firms(d) {
    const rows = [], mixed = [];
    for (const s of d.stocks) {
      const f = s.flows.find(x => x.id === s.main);
      if (!f || f.kind !== 'sigungu') continue;
      let v = null, note = null;
      if (f.cosmetic) { v = f.cosmetic; note = `화장품 품목만 (${f.excluded.join(', ')} 제외)`; }
      else if (f.id === 'c-all') v = f.excluded && !f.excluded.length ? f : null;
      else v = COSMETIC.has(f.group) ? f : null;
      if (!v) { mixed.push({ c: s.c, n: s.n, label: f.label }); continue; }
      const i = last(v.usd), regions = v.regions || f.regions || [];
      const first = regions[0]?.split(':').pop() ?? (f.label.split('— ')[1] || '');
      const basis = ({ factory: '공장', hq: '본사', channel: '신고 경로' })[f.basis] || '관련 지역';
      const label = f.cosmetic ? `회사 흐름 화장품 합: ${(v.parts || []).join(' + ')}` : f.label;     // 뺀 품목이 이름에 남지 않게
      rows.push({ c: s.c, n: s.n, mc: s.mc, label, basis, note, regions, usd: v.usd, i, value: i < 0 ? null : v.usd[i], yoy: i < 0 ? null : yoy3(v.usd, i),
        cover: v.cover ?? null, coverQ: v.cover_q || null, short: regions.length > 1 ? `${first} 외 ${regions.length - 1}곳` : first });
    }
    for (const r of rows) r.shared = rows.filter(o => o !== r && o.regions.some(x => r.regions.includes(x))).map(o => o.n);
    rows.sort((a, b) => (b.mc || 0) - (a.mc || 0));
    return { rows, mixed };
  }
  return { latest, places, column, firms, prevYm, total, yoy3 };
})();

(() => {
  const C = window.Cover, $ = id => document.getElementById(id);
  const cover = document.querySelector('.cover');
  if (!cover) return;
  const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  const esc = t => U.esc(String(t ?? ''));
  const pct = (v, n = 1) => (v == null ? '–' : `${v > 0 ? '+' : ''}${(v * 100).toFixed(n)}%`);
  const eok = v => (v == null ? '–' : `${(v / 1e8).toFixed(1)}억$`);
  const month = ym => `${+ym.slice(5)}월`;
  const q = x => `${x.slice(2, 4)}년 ${x.slice(5)}분기`;

  // ---------- 제품 사진: 공개 사용 근거를 확보하지 못해 이 컴퓨터에서만 그린다 ----------
  const shot = cover.querySelector('.cover-shot');
  // ?cover=text 는 이 컴퓨터에서 공개 화면과 같은 '사진 없는 표지'를 미리 보는 스위치
  if (['localhost', '127.0.0.1', '[::1]'].includes(location.hostname) && new URLSearchParams(location.search).get('cover') !== 'text') {
    shot.dataset.cut = shot.dataset.cutHold;
    // 사진의 실제 픽셀보다 크게 그리지 않는다 (고해상도 화면에서 흐려지지 않게)
    const fit = () => { const i = shot.querySelector('img'); if (i?.naturalHeight) i.style.maxHeight = `${i.naturalHeight / devicePixelRatio}px`; };
    new MutationObserver(() => { const i = shot.querySelector('img'); if (i) { i.addEventListener('load', fit); fit(); } }).observe(shot, { childList: true });
    addEventListener('resize', fit);
  } else cover.classList.add('no-shot');

  // ---------- 그리기 ----------
  const part = (el, what, f) => {                       // 한 칸이 실패해도 나머지는 그린다
    try { f(); } catch (e) { console.error(e); el.innerHTML = `<p class="cs-err" role="alert">${what}을 그리지 못했습니다. 새로고침해 주세요.</p>`; }
  };

  const target = x => x?.kind === '잠정치' ? 'prelim' : 'decomp';
  // 사진 없는 표지의 주인공: 국가와 지역 순위. 막대 길이는 1위 대비 금액이고 움직이지 않는다
  const rank = at => {
    const max = Math.max(...at.top.map(r => r.usd));
    return `<div class="cover-rank"><p>${esc(at.period)} 집계, 공개된 국가와 지역 수출액 순</p><ol>${at.top.map(r =>
      `<li><span class="n">${esc(r.n)}</span><b>${eok(r.usd)}</b><span class="y">전년비 ${pct(r.yoy, 0)}</span><i style="width:${max > 0 ? (r.usd / max * 100).toFixed(1) : 0}%"></i></li>`).join('')}</ol></div>`;
  };
  function head(d) {
    const x = C.latest(d);
    const go = cover.querySelector('.cover-go');
    go.dataset.go = target(x);
    go.href = '#' + go.dataset.go;
    if (!x) { $('cover-num').innerHTML = '<p class="cs-err" role="alert">수출 숫자가 자료에 없습니다</p>'; return; }
    const at = C.places(d), [a, ...rest] = at?.top || [];
    const who = a ? `<p class="cover-ans"><span>${esc(at.period)} 집계, 공개된 국가와 지역 중 수출액 최대</span> <b>${esc(a.n)}</b> ${eok(a.usd)}, 전년비 ${pct(a.yoy, 0)}<span>${rest.map(r => `${esc(r.n)} ${eok(r.usd)} ${pct(r.yoy, 0)}`).join(', ')}</span></p>`
      : '<p class="cover-ans">나라별 값이 자료에 없습니다</p>';
    const mom = x.mom == null ? '전월 비교 불가' : `전월비 ${pct(x.mom)}`;
    $('cover-num').innerHTML = `${who}${a ? rank(at) : ''}<div class="cover-total"><p>${x.ym.slice(0, 4)}년 ${month(x.ym)} 화장품 전체 수출, ${x.kind}</p><strong>${eok(x.usd)}</strong><span class="d">전년비 ${pct(x.yoy)}, ${mom}</span>
      <small>${esc(x.source)}. ${x.before != null ? `전월비는 ${x.kind === '잠정치' ? '이번 발표에 실린 ' : ''}${month(C.prevYm(x.ym))} ${eok(x.before)} 대비. ` : ''}${x.kind === '잠정치' && x.final ? `확정치는 ${month(x.final)}까지.` : ''}</small></div>`;
  }

  function next(d) {
    const x = C.latest(d), at = C.places(d), p = d.decomp?.panels?.find(v => v.title.startsWith('화장품') && v.title.includes('품목'));
    const i = p ? d.decomp.months.indexOf(d.decomp.last) : -1;
    const big = p && C.column(p, i) != null ? p.names.map(k => [k, p.values[k]?.[i]]).filter(v => v[1] != null).sort((a, b) => b[1] - a[1])[0] : null;
    const n = C.firms(d).rows.length;
    const li = (id, name, text) => `<li><a href="#${id}" data-go="${id}"><span>${name}</span><b>${text}</b></a></li>`;
    $('cover-next').innerHTML = `<h2>이어서 볼 자료</h2><ul>${[
      x && li(target(x), '전체', `${month(x.ym)} ${eok(x.usd)}`),
      big && li('decomp', '품목', `${esc(big[0])} ${eok(big[1])} (${month(d.decomp.last)} 확정)`),
      at?.top[0] && li(target(x), '국가와 지역', `${esc(at.top[0].n)} ${eok(at.top[0].usd)}`),
      n && li('firms', '회사 지역', `지표 ${n}곳`),
    ].filter(Boolean).join('')}</ul>`;
  }

  function table(d) {
    const { rows, mixed } = C.firms(d);
    const spark = (v, i) => {                          // 빈 달에서 선을 끊는다
      const xs = v.slice(Math.max(0, i - 23), i + 1), hi = Math.max(...xs.filter(y => y != null), 1);
      let path = '', pen = 'M';
      xs.forEach((y, k) => { if (y == null) pen = 'M'; else { path += `${pen}${(1 + k / Math.max(xs.length - 1, 1) * 94).toFixed(1)},${(24 - y / hi * 22).toFixed(1)}`; pen = 'L'; } });
      return `<svg aria-hidden="true" class="cs-spark" width="96" height="26" viewBox="0 0 96 26"><path fill="none" stroke="currentColor" stroke-width="1.5" d="${path}"/></svg>`;
    };
    const flags = r => [r.note && `<small class="muted">${esc(r.note)}</small>`,
      r.cover > 1 ? '<small class="cs-warn">100% 초과, 해석 주의</small>' : '',
      r.shared.length ? `<small class="muted cs-long">지역 겹침: ${esc(r.shared.slice(0, 3).join(', '))}${r.shared.length > 3 ? ` 외 ${r.shared.length - 3}곳` : ''}</small><small class="muted cs-short">지역 겹침 ${r.shared.length}곳</small>` : ''].filter(Boolean).join('');
    const tr = r => `<tr><th scope="row"><button class="linkish cs-pick" data-s="${esc(r.c)}">${esc(r.n)}</button><small class="muted cs-short">${esc(r.basis)} 기준 ${esc(r.short)}</small>${flags(r)}</th>
      <td class="cs-long">${esc(r.basis)} 기준<br>${esc(r.label)}</td>
      <td class="num">${r.value == null ? '–' : `<b>${(r.value / 1e6).toFixed(1)}</b><small class="muted">${d.months[r.i].slice(2).replace('-', '.')}</small>`}</td>
      <td class="num">${r.yoy == null ? '–' : `<b class="${U.cls(r.yoy)}">${pct(r.yoy, 0)}</b>`}</td>
      <td class="num">${r.cover == null ? '–' : `${Math.round(r.cover * 100)}%${r.coverQ ? `<small class="muted cs-long">${q(r.coverQ[0])}~${q(r.coverQ[1])}</small>` : ''}`}</td>
      <td class="cs-long">${r.i < 0 ? '' : spark(r.usd, r.i)}</td></tr>`;
    $('firms').innerHTML = !rows.length ? '<p class="cs-err">회사 지역 수출 지표가 자료에 없습니다</p>' : `<div class="card cs-chain"><div class="cs-d-head"><h3>회사 지역 수출 지표 <small class="muted">회사의 실제 수출액이 아닙니다</small></h3></div>
      <p class="muted small cs-scope">본사, 공장 또는 신고 경로로 선정한 시군구의 화장품 수출액입니다(관세청 HS 6단위, 시가총액 순). 같은 지역의 다른 회사 물량이 섞이고, 해외 공장 생산분과 다른 지역 신고분은 빠집니다.</p>
      <div class="tbl-wrap"><table class="tbl cs-firms" data-nosort><thead><tr><th scope="col">회사</th><th scope="col" class="cs-long">지역 흐름</th><th scope="col" class="num">지역 수출<small class="muted">백만$</small></th><th scope="col" class="num">3개월<small class="muted">전년비</small></th><th scope="col" class="num">지역 수출<small class="muted">÷ 매출</small></th><th scope="col" class="cs-long">24개월</th></tr></thead>
      <tbody>${rows.map(tr).join('')}</tbody></table></div>
      <p class="muted small">지역 수출 ÷ 매출은 두 값이 모두 있는 최근 4개 분기의 합끼리 나눈 것입니다. 지역이 겹치면 같은 물량이 중복될 수 있어 합산하지 마세요. 100%를 넘으면 지역 수출이 회사 매출보다 크다는 뜻이며 회사의 수출 비중으로 해석할 수 없습니다.</p>
      ${mixed.length ? `<p class="muted small">화장품만 따로 더할 수 없어 뺀 혼합 지표: ${mixed.map(m => `${esc(m.n)} (${esc(m.label)})`).join(', ')}</p>` : ''}</div>`;
  }

  document.addEventListener('cs:data', e => {
    part($('cover-num'), '핵심 숫자', () => head(e.detail));
    part($('cover-next'), '자료 안내', () => next(e.detail));
    part($('firms'), '지역 지표 표', () => table(e.detail));
  });
  document.addEventListener('cs:fail', () => {
    $('cover-num').innerHTML = '<p class="cs-err" role="alert">수출 자료를 불러오지 못했습니다. 아래 다시 시도를 눌러 주세요.</p>';
  });

  // ---------- 자료로 바로: 내려가고 초점을 그 구역의 제목으로 옮긴다 ----------
  cover.addEventListener('click', e => {
    const a = e.target.closest('[data-go]');
    if (!a) return;
    e.preventDefault();
    const s = [a.dataset.go, 'decomp', 'prelim', 'heat', 'firms', 'filters']
      .map($).find(el => el && !el.hidden && el.childElementCount);
    if (!s) return;
    const h = s.querySelector('h3') || s;
    if (location.hash !== '#' + s.id) history.pushState(null, '', '#' + s.id);
    s.scrollIntoView({ behavior: still() ? 'auto' : 'smooth', block: 'start' });
    h.tabIndex = -1;
    h.focus({ preventScroll: true });
  });
})();
