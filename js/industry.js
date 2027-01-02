// 업계 화면 (industry.html). collect_industry.py 가 만든 data/industry.json 을 읽어 여섯 구역을 그린다.
// 요즘 화장법(단계와 신호), 새로 잡힌 신호(후보 낱말, 순위 낱말, 급상승 검색어, 유튜브), 틱톡 흐름, 인스타 매거진, 매체 새 글, 산업 읽는 법.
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

  // 단계와 신호. 단계는 collect_industry.py 의 stage() 가 매긴 낱말을 그대로 쓴다
  const ORDER = ['뜨는 중', '다시 오름', '정점 부근', '꾸준', '식는 중', '식음'];
  const TONE = { '뜨는 중': 'up', '다시 오름': 'up', '지금 몰림': 'up', '식는 중': 'down', '식음': 'down', '지나감': 'down' };
  const rankOf = x => { const i = ORDER.indexOf(x.trend?.stage); return i < 0 ? ORDER.length : i; };
  const chip = (label, lead = '') => (label ? `<span class="in-stage ${TONE[label] || ''}">${lead ? `<span class="muted">${esc(lead)}</span> ` : ''}${esc(label)}</span>` : '');
  const pct = n => (n == null ? '' : `<b class="${n >= 0 ? 'up' : 'down'}">${n >= 0 ? '+' : ''}${Math.round(n * 100)}%</b>`);
  const views = n => (n >= 1e9 ? `${(n / 1e9).toFixed(1)}B` : n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}K` : String(n ?? ''));
  // 직접 읽어 적은 기록(틱톡 태그, 인스타)은 자동으로 바뀌지 않는다. 읽은 지 이레가 넘으면 며칠 지났는지 적는다
  const OLD_DAYS = 7;
  const old = read => { const n = read ? Math.floor((Date.now() - Date.parse(`${read}T00:00:00+09:00`)) / 864e5) : 0; return n > OLD_DAYS ? ` <span class="in-old">읽은 지 ${n}일 지남</span>` : ''; };
  const stageOf = t => (!t ? '' : t.quiet ? '검색 적음' : t.stage || '');

  // 틱톡 기록: 읽은 달까지 12개월 동안 태그 상위 영상이 올라온 달별 개수를 막대로
  function bars(tk, w = 96, h = 26) {
    if (!tk?.months || !tk.read) return '';
    const y = +tk.read.slice(0, 4), m = +tk.read.slice(5, 7);
    const keys = Array.from({ length: 12 }, (_, i) => { const d = new Date(y, m - 12 + i, 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`; });
    const v = keys.map(k => tk.months[k] || 0), top = Math.max(...v, 1), bw = w / 12;
    return `<svg class="in-bars" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="최근 12개월 달별 영상 수 ${v.join(', ')}">${v.map((n, i) => `<rect x="${(i * bw + 1).toFixed(1)}" y="${(h - 1 - n / top * (h - 3)).toFixed(1)}" width="${(bw - 2).toFixed(1)}" height="${Math.max(n / top * (h - 3), n ? 1.5 : 0.6).toFixed(1)}" fill="currentColor"/>`).join('')}</svg>`;
  }

  // 화장법 한 줄에 붙는 신호 설명 (한국 검색, 쇼핑, 해외, 틱톡, 순위 상품, 영상, 기사)
  function signalRows(x) {
    const t = x.trend, sh = x.shop, ab = x.abroad, tk = x.tiktok, out = [];
    if (t) {
      out.push(['한국 검색', t.quiet ? '검색량이 적어 흐름을 읽기 어렵습니다'
        : `${chip(t.stage)}${t.m1 == null ? '' : ` 최근 4주가 앞 4주보다 ${pct(t.m1)}`}${t.base?.m1 != null ? `, 품목 전체(${t.base.words.map(esc).join(', ')})는 ${pct(t.base.m1)}` : ''}${t.peak ? `. 12개월 최고점은 ${day(t.peak)} 주` : ''}`,
      `네이버에서 ${t.words.map(w => `"${esc(w)}"`).join(', ')} 검색을 더한 값. ${day(t.at)} 받음`]);
    }
    if (sh) out.push(['쇼핑 클릭', sh.quiet ? '클릭이 적어 흐름을 읽기 어렵습니다' : `${chip(sh.stage)}${sh.m1 == null ? '' : ` 최근 4주가 앞 4주보다 ${pct(sh.m1)}`}`, '네이버쇼핑 화장품 분류 안에서 같은 낱말을 누른 흐름']);
    if (ab) out.push(['해외 검색', ab.quiet ? `구글 ${esc(GEO[ab.geo] || ab.geo)} "${esc(ab.kw)}" 검색량이 적습니다` : `${chip(ab.stage)}${ab.m1 == null ? '' : ` 최근 4주가 앞 4주보다 ${pct(ab.m1)}`}`, ab.quiet ? '' : `구글 ${esc(GEO[ab.geo] || ab.geo)} "${esc(ab.kw)}". ${day(ab.at)} 받음`]);
    if (tk) out.push(['틱톡', `${chip(tk.state)} ${bars(tk)} <span class="muted">${esc(tk.tag)} 상위 영상 ${tk.n}개 가운데 ${Math.round(tk.recent * 100)}%가 최근 두 달에 올라옴</span>`, `${day(tk.read)} 읽음`]);
    if (x.goods_n) {
      out.push(['순위에 든 상품', `<b>${x.goods_n}</b>개${x.cos?.length ? ` <span class="muted">이어지는 회사</span> ${x.cos.map(esc).join(', ')}` : ''}
        <ul class="in-hits">${x.goods_hit.map(g => `<li><span class="muted">${esc(g.ch)} ${g.rank}위</span> ${g.brand ? `<b>${esc(g.brand)}</b> ` : ''}${esc(g.name)}${g.co ? ` <b class="in-co">${esc(g.co)}</b>` : g.own ? ` <span class="muted">${esc(g.own)}, ${esc(g.kind)}</span>` : ''}</li>`).join('')}</ul>`,
      '판매 순위 상품 이름에 이 낱말이 든 줄. 굵은 이름은 판정표에 있는 상장사이고, 그 밖의 회사는 종류(비상장, 해외 기업)를 같이 적습니다']);
    }
    if (x.video_n) out.push(['영상', `<b>${x.video_n}</b>건 <ul class="in-hits">${x.video_hit.map(v => `<li><span class="muted">${esc(v.ch)} ${day(v.d)}${v.views != null ? `, 조회 ${views(v.views)}` : ''}</span> <a href="${safe(v.u)}" target="_blank" rel="noopener">${esc(v.t)}</a></li>`).join('')}</ul>`, '']);
    if (x.press_n) out.push(['기사', `<b>${x.press_n}</b>건 <ul class="in-hits">${x.press_hit.map(p => `<li><span class="muted">${esc(p.src)} ${day(p.d)}</span> <a href="${safe(p.u)}" target="_blank" rel="noopener">${esc(p.t)}</a></li>`).join('')}</ul>`, '']);
    return out.length ? `<dl class="in-kv">${out.map(([k, v, note]) => `<div><dt>${k}</dt><dd>${v}${note ? `<small class="muted">${note}</small>` : ''}</dd></div>`).join('')}</dl>` : '';
  }
  // 줄 머리에 짧게 보이는 다른 신호들
  // 오르는 낱말인데 품목 전체가 그만큼 또는 더 올랐으면 철 탓일 수 있어 줄 머리에 같이 적는다
  const season = t => (t && !t.quiet && t.m1 > 0 && t.base?.m1 != null && t.base.m1 >= t.m1 ? `<span class="in-stage"><span class="muted">품목 전체</span> ${pct(t.base.m1)}</span>` : '');
  const marks = x => [season(x.trend), x.tiktok ? chip(x.tiktok.state, '틱톡') : '', x.shop && !x.shop.quiet ? chip(x.shop.stage, '쇼핑') : '', x.goods_n ? `<span class="in-stage"><span class="muted">순위 상품</span> ${x.goods_n}</span>` : ''].filter(Boolean).join('');
  const trendCell = t => (!t ? '<span class="muted small">검색 흐름 아직 받지 않음</span>' : t.quiet ? '<span class="muted small">검색 적음</span>'
    : `${spark(t.v)}<span class="in-now">${chip(t.stage)}${t.m1 == null ? '' : ` ${pct(t.m1)}`}</span>`);

  function renderLooks() {
    const all = data.looks?.items || [];
    if (!all.length) { $('looks').innerHTML = ''; return; }
    const kinds = [...new Set(all.map(x => x.kind).filter(Boolean))];
    const rows = all.filter(x => st.kind === 'all' || x.kind === st.kind).map((x, i) => [x, i]).sort((a, b) => rankOf(a[0]) - rankOf(b[0]) || a[1] - b[1]).map(a => a[0]);
    const one = x => `<details class="in-one"><summary>
          <span class="in-name"><b>${esc(x.name)}</b>${x.en ? ` <small class="muted">${esc(x.en)}</small>` : ''}</span>
          <span class="in-tags">${marks(x) || `<span class="muted small">${[x.kind, (x.where || []).map(g => GEO[g] || g).join(', ')].filter(Boolean).map(esc).join(', ')}</span>`}</span>
          <span class="in-trend">${trendCell(x.trend)}</span></summary>
        <div class="in-body">
          <p>${esc(x.what)}</p>
          ${signalRows(x)}
          <p class="muted small">${[[x.kind, (x.where || []).map(g => GEO[g] || g).join(', ')].filter(Boolean).map(esc).join(', '), x.since ? `기사로 확인되는 때 ${esc(x.since)}부터` : '', (x.goods || []).length ? `이어지는 제품군 ${x.goods.map(esc).join(', ')}` : ''].filter(Boolean).join('. ')}</p>
          <p class="small">${links(x.src)}</p>
        </div></details>`;
    const live = rows.filter(x => rankOf(x) < ORDER.indexOf('식음')), gone = rows.filter(x => rankOf(x) >= ORDER.indexOf('식음'));
    $('looks').innerHTML = `<div class="card cs-chain"><div class="cs-d-head"><h3>요즘 화장법 <small class="muted">${all.length}가지, ${day(data.looks.checked)} 정리. 한국 검색이 뜨는 것부터 놓았습니다. 이름을 누르면 신호와 출처가 열립니다</small></h3>
        ${kinds.length > 1 ? seg('kind', [['all', '전체'], ...kinds.map(k => [k, k])]) : ''}</div>
      ${live.map(one).join('')}
      ${gone.length ? `<p class="in-sub muted small">한국 검색이 식었거나 거의 없는 것 ${gone.length}가지. 해외나 틱톡에서는 아직 움직일 수 있어 줄마다 따로 적습니다</p>${gone.map(one).join('')}` : ''}
      <p class="muted small in-foot">단계는 네이버 검색의 4주 평균으로 매깁니다. 12개월 최고점의 85% 이상이면서 늘고 있으면 뜨는 중, 최고점에는 못 미치지만 앞 4주보다 15% 넘게 늘었으면 다시 오름, 70% 이상이면 정점 부근, 그 밑은 식는 중과 식음입니다. 12개월 내내 비슷하면 꾸준으로 적습니다. 검색은 소비자가 치는 비슷한 말을 묶어 더한 값이고, 낱말마다 자기 최고점과 견준 값이라 화장법끼리 크기를 견줄 수 없습니다. 판매량이 아닙니다.</p></div>`;
  }

  // 순위 줄이 어떤 회사 것인지: 판정표 상장사, 표 밖 상장사, 비상장, 해외 기업, 화장품 아님, 확인 못 함
  const mix = o => (!o?.rows ? '' : `<p class="in-mix small"><span class="muted">순위 ${o.rows}줄의 운영사</span> ${[['판정표 상장사', o.listed], ['표 밖 상장사', o['표 밖 상장사']], ['국내 비상장', o['국내 비상장']],
    ['해외 기업', o['해외 기업']], ['화장품 아님', o['화장품 아님']], ['확인 못 함', o.unknown]].filter(([, n]) => n).map(([k, n]) => `<span><b>${n}</b> ${k}</span>`).join('')}</p>`);

  // 아래에서 올라온 신호: 후보 낱말, 순위 상품 이름의 낱말, 구글 급상승 검색어, 유튜브 새 영상
  function renderSignals() {
    const watch = data.watch?.items || [], sg = data.signals || {}, terms = sg.terms?.items || [], seeds = (sg.rising?.seeds || []).filter(s => s.items?.length);
    const since = Date.now() - 14 * 864e5;
    const vids = (sg.video?.items || []).filter(v => v.b && Date.parse(v.d) >= since).sort((a, b) => (b.views || 0) - (a.views || 0)).slice(0, 8);
    if (!watch.length && !terms.length && !seeds.length && !vids.length) { $('signals').innerHTML = ''; return; }
    const cand = watch.map((x, i) => [x, i]).sort((a, b) => rankOf(a[0]) - rankOf(b[0]) || a[1] - b[1]).map(([x]) => `<details class="in-one"><summary>
        <span class="in-name"><b>${esc(x.name)}</b></span><span class="in-tags">${marks(x) || `<span class="muted small">${esc(x.from || '')}</span>`}</span><span class="in-trend">${trendCell(x.trend)}</span></summary>
        <div class="in-body">${signalRows(x)}<p class="muted small">먼저 눈에 띈 곳: ${esc(x.from || '')}</p></div></details>`).join('');
    const word = t => `<li><b>${esc(t.w)}</b> <span class="in-n">${t.n}개 상품${t.was != null && t.was !== t.n ? `, 이레 전 ${t.was}개` : ''}</span> <span class="muted">${t.ch.map(esc).join(', ')}</span><small class="muted">${t.brands.map(esc).join(', ')}</small></li>`;
    $('signals').innerHTML = `<div class="card cs-chain"><div class="cs-d-head"><h3>새로 잡힌 신호 <small class="muted">이름이 붙기 전에 판매, 검색, 영상에서 먼저 보이는 것</small></h3></div>
      ${cand ? `<h4 class="in-h">후보 낱말 <small class="muted">${watch.length}개. 인스타 매거진 표지와 순위에서 먼저 눈에 띈 낱말에 한국 검색 흐름을 붙였습니다</small></h4>${cand}` : ''}
      ${terms.length ? `<h4 class="in-h">순위 상품 이름에 많이 나온 낱말 <small class="muted">판매 순위 ${sg.terms.rows}줄 가운데, 세 브랜드 이상이 두 채널 이상에서 쓴 낱말. ${day(sg.terms.at)} 기준</small></h4><ul class="in-words">${terms.map(word).join('')}</ul>` : ''}
      ${mix(sg.owners)}
      ${seeds.length ? `<h4 class="in-h">미국 구글 급상승 검색어 <small class="muted">품목 낱말과 함께 찾는 말 가운데 최근 3개월에 가장 늘어난 것</small></h4>
        <dl class="in-kv">${seeds.map(s => `<div><dt>${esc(s.ko || s.seed)} <small class="muted">${esc(s.seed)}</small></dt><dd><span class="in-chips">${s.items.map(i => `<span><b>${esc(i.q)}</b> <span class="${i.v === '급등' ? 'up' : 'muted'}">${esc(i.v)}</span></span>`).join('')}</span><small class="muted">${day(s.at)} 받음</small></dd></div>`).join('')}</dl>` : ''}
      ${vids.length ? `<h4 class="in-h">유튜브 뷰티 채널 새 영상 <small class="muted">최근 14일, 조회수 많은 순. 채널 ${(sg.video.sources || []).length}곳, ${day(sg.video.at)} 받음</small></h4>
        <ul class="in-press">${vids.map(v => `<li><span class="in-d muted">${day(v.d)}</span><span class="in-src">${esc(v.ch)}</span><a href="${safe(v.u)}" target="_blank" rel="noopener">${esc(v.t)}</a><span class="in-views muted">${views(v.views)}</span></li>`).join('')}</ul>` : ''}
      <p class="muted small in-foot">후보 낱말은 표지 글귀에서 옮긴 것이라 기사로 확인하지 않았습니다. 순위 낱말은 품목 이름(크림, 세럼)과 판매 문구, 브랜드 이름을 빼고 셉니다. 급상승 검색어는 구글이 주는 그대로라 화장품과 무관한 말이 섞일 수 있고, 하루에 품목 두 개씩만 새로 받습니다. 영상은 제목에 뷰티 낱말이 있는 것만 싣습니다. 조회수와 검색은 판매량이 아닙니다.</p></div>`;
  }

  // 틱톡 광고주 화면의 뷰티 분류 순위. 갈래(구강, 네일, 헤어, 메이크업)별로 몇 개인지와 조회수 합, 그리고 메이크업과 스킨케어 태그를 따로 적는다
  function topBlock(top) {
    const rows = top?.items || [];
    if (!rows.length) return '';
    const by = {};
    rows.forEach(x => { (by[x.kind] ||= { n: 0, v: 0 }); by[x.kind].n += 1; by[x.kind].v += x.views || 0; });
    const kinds = Object.entries(by).sort((a, b) => b[1].n - a[1].n);
    const face = rows.filter(x => x.kind === '메이크업' || x.kind === '스킨케어');
    const tag = x => `<span><b>${esc(x.tag)}</b> <span class="muted">${x.rank}위, 조회 ${views(x.views)}, 글 ${views(x.posts)}</span></span>`;
    return `<h4 class="in-h">미국 뷰티 분류 상위 해시태그 <small class="muted">최근 ${top.days}일, ${top.upto}위까지 가운데 ${rows.length}개. ${day(top.read)} 읽음${old(top.read)}</small></h4>
      <dl class="in-kv"><div><dt>갈래별</dt><dd><span class="in-chips">${kinds.map(([k, o]) => `<span><b>${esc(k)}</b> ${o.n}개 <span class="muted">조회 ${views(o.v)}</span></span>`).join('')}</span>
          <small class="muted">뷰티 분류라도 구강, 헤어, 네일, 연말 쇼핑 태그가 대부분이고 한국 화장품 태그는 ${top.upto}위 안에 없습니다</small></dd></div>
        ${face.length ? `<div><dt>메이크업과 스킨케어</dt><dd><span class="in-chips">${face.map(tag).join('')}</span></dd></div>` : ''}
        <div><dt>상위 10개</dt><dd><span class="in-chips">${rows.slice(0, 10).map(tag).join('')}</span></dd></div></dl>`;
  }

  function renderTiktok() {
    const t = data.tiktok || {}, live = t.live?.items || [], rank = ['지금 몰림', '꾸준', '지나감'];
    const items = (t.items || []).map((x, i) => [x, i]).sort((a, b) => (rank.indexOf(a[0].state) + 1 || 9) - (rank.indexOf(b[0].state) + 1 || 9) || a[1] - b[1]).map(a => a[0]);
    if (!live.length && !items.length) { $('tiktok').innerHTML = ''; return; }
    const read = items.find(x => x.read)?.read;
    $('tiktok').innerHTML = `<div class="card cs-chain"><div class="cs-d-head"><h3>틱톡 흐름 <small class="muted">${items.length ? `태그 ${items.length}개${read ? `, ${day(read)} 읽음` : ''}. 막대는 최근 12개월에 상위 영상이 올라온 달입니다` : ''}${old(read)}</small></h3></div>
      ${items.map(x => `<details class="in-one"><summary><span class="in-name"><b>${esc(x.tag)}</b></span><span class="in-tags muted small">${(x.goods || []).map(esc).join(', ')}</span>
          <span class="in-trend">${x.state ? `${bars(x)}<span class="in-now">${chip(x.state)}</span>` : '<span class="muted small">읽은 기록 없음</span>'}</span></summary>
        <div class="in-body"><p>${esc(x.what)}</p>${x.state ? `<p class="muted small">상위 영상 ${x.n}개 가운데 ${Math.round(x.recent * 100)}%가 최근 두 달에 올라왔고, 가장 많이 올라온 달은 ${+x.top.slice(5, 7)}월(${x.top.slice(0, 4)})입니다</p>` : ''}<p class="small">${links(x.src)}</p></div></details>`).join('')}
      ${topBlock(t.top)}
      ${live.length ? `<p class="in-live in-more"><span class="muted small">미국 뷰티 분류 상위 해시태그, 최근 7일 조회수 (${day(t.live.at)} 받음)</span> ${live.map(x => `<span class="in-tag"><b>${esc(x.tag)}</b> <span class="muted">${views(x.views)}</span></span>`).join(' ')}</p>` : ''}
      <p class="muted small in-foot">태그 기록은 태그 화면을 직접 열어 상위 영상 30개가 올라온 달을 센 것입니다. 절반 넘게 최근 두 달에 몰려 있으면 지금 몰림, 가장 몰린 석 달이 두 달 넘게 전에 끝났으면 지나감으로 적습니다. 조회수가 아니고, 계정에 따라 순서가 조금 달라질 수 있으며, 자동으로 받지 못해 읽은 날 이후는 반영되지 않습니다. 분류 순위는 틱톡 광고주 화면에서 직접 읽은 것이고, 맨 아래 7일 조회수 줄만 공개 집계 표에서 날마다 받습니다.</p></div>`;
  }

  function renderInsta() {
    const n = data.insta || {}, acc = n.accounts || [], ads = n.ads || [], big = n.big || [];
    if (!acc.length && !ads.length) { $('insta').innerHTML = ''; return; }
    const at = h => `<a href="https://www.instagram.com/${encodeURIComponent(h)}/" target="_blank" rel="noopener">@${esc(h)} ↗</a>`;
    $('insta').innerHTML = `<div class="card cs-chain"><div class="cs-d-head"><h3>인스타 매거진 <small class="muted">${day(n.read)} 읽음. 계정마다 최근 글의 표지에서 다룬 주제입니다${old(n.read)}</small></h3></div>
      ${acc.map((a, i) => `<details class="in-one"${i === 0 ? ' open' : ''}><summary><span class="in-name"><b>${esc(a.name)}</b></span><span class="in-tags muted small">팔로워 ${esc(a.fol)}</span><span class="in-trend muted small">주제 ${a.topics.length}개</span></summary>
        <div class="in-body"><ul class="in-topics">${a.topics.map(t => `<li>${esc(t)}</li>`).join('')}</ul><p class="small">${at(a.handle)}</p></div></details>`).join('')}
      ${ads.length ? `<h4 class="in-h">대형 매거진 계정의 광고와 협찬 <small class="muted">${big.map(b => esc(b.name)).join(', ')}의 최근 글 12개씩</small></h4>
        <dl class="in-kv">${ads.map(a => `<div><dt>${esc(a.brand)}</dt><dd>${esc(a.item)}<small class="muted">${a.where.map(esc).join(', ')}</small></dd></div>`).join('')}</dl>` : ''}
      <p class="muted small in-foot">계정 화면을 직접 열어 표지에 적힌 주제를 옮겨 적은 기록입니다. 자동으로 받지 못해 읽은 날 이후는 반영되지 않습니다. 대형 매거진 계정은 화보와 협찬 글이 대부분이라, 유행보다는 어느 브랜드가 지금 광고를 싣는지 보는 데 씁니다.</p></div>`;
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
      <p class="muted small in-foot">매체가 공개한 새 글 목록(RSS)에서 제목과 링크만 받습니다. 뷰티 전문이 아닌 매체는 제목이나 분류에 뷰티 낱말이 있는 글만 싣습니다. 인스타그램에서 읽은 것은 위 인스타 매거진 구역에 따로 적습니다.</p></div>`;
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
    renderLooks(); renderSignals(); renderTiktok(); renderInsta(); renderPress(); renderPrimer();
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
