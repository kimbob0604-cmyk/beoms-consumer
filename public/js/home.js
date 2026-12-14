// 홈. 제품 무대(고른 브랜드의 색과 제품, 가격표 자리에 주가) → 섹터 순위 → 라인업 → 수출 한 줄 → 소식.
// 자료: data/beauty.json (회사, 단계, 시총, POR, 제품), data/cuts.json (제품 그림), data/quotes.json (범스보드 공개 시세: 종목 [가격, 등락률%]), data/news.json, data/product_rankings.json (몰별 제품 순위)
// 시세는 30초마다 다시 읽는다. 받는 쪽(범스보드)은 장중 1~2분마다 올린다. 컨센서스 표(#mom)는 consumer.js 가 그린다.
(() => {
  const EVERY = 30000;
  const SHORT = { '원료/소재': '원료', '용기/부자재': '용기', 'ODM/OEM': 'ODM', '브랜드': '브랜드', '유통/플랫폼': '유통' };
  const $ = id => document.getElementById(id);
  const esc = t => U.esc(String(t));
  const url = u => (/^https?:\/\//i.test(u || '') ? U.esc(u) : '#');   // 바깥 주소는 http, https 만
  const link = f => Stock.link({ c: f.c, n: f.n });
  const comma = v => Math.round(v).toLocaleString('ko-KR');
  const pct2 = v => (v == null ? '–' : `${v > 0.004 ? '+' : v < -0.004 ? '−' : ''}${Math.abs(v).toFixed(2)}%`);
  const pct1 = v => (v == null ? '–' : `${v > 0.0005 ? '+' : v < -0.0005 ? '−' : ''}${(Math.abs(v) * 100).toFixed(1)}%`);
  const tone = v => (v == null || Math.abs(v) <= 0.004 ? '' : v > 0 ? 'up' : 'down');

  let data = null, quotes = null, news = null, ranks = null, moved = {}, checked = null, failed = false;
  let picked = null, touched = false, sort = 'mc';
  const open = new Set(), last = {};

  const quote = c => { const q = quotes?.[c]; return q ? { p: q[0], ch: q[1] } : null; };
  // 시총과 POR 도 지금 주가로. 자료의 시총과 주가는 같은 때의 값이라 비율(주식 수)로 맞춘다
  const cap = f => { const q = quote(f.c); return q && f.mc && f.p ? f.mc * q.p / f.p : f.mc; };
  const por = f => (f.op1 ? cap(f) / f.op1 : f.por);
  const firm = c => data.firms.find(f => f.c === c);
  const keyOf = p => `${p.brand} ${p.product}`;
  const byChange = (a, b) => (quote(b.c)?.ch ?? -1e9) - (quote(a.c)?.ch ?? -1e9) || (b.mc ?? 0) - (a.mc ?? 0);
  const flash = c => (moved[c] ? ` tick-${moved[c]}` : '');

  // ---------- 시세 상태 ----------
  const kst = () => {
    const p = Object.fromEntries(new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', weekday: 'short', hourCycle: 'h23' }).formatToParts(new Date()).map(x => [x.type, x.value]));
    return { day: `${p.year}-${p.month}-${p.day}`, min: +p.hour * 60 + +p.minute, weekend: p.weekday === 'Sat' || p.weekday === 'Sun' };
  };
  const md = d => `${+d.slice(5, 7)}/${+d.slice(8, 10)}(${'일월화수목금토'[new Date(`${d}T00:00:00Z`).getUTCDay()]})`;
  function status() {
    if (!quotes) return { kind: failed ? 'warn' : 'idle', text: failed ? '시세를 받지 못했습니다. 30초 뒤 다시 받습니다' : '시세를 받는 중' };
    const now = kst(), d = quotes._d, at = String(quotes._t || '').match(/(\d{2}):(\d{2})(?::\d{2})?\s*(?:\+.*)?$/);
    let out;
    if (at && d === now.day && !now.weekend && now.min >= 540 && now.min <= 935) {
      const late = now.min - (+at[1] * 60 + +at[2]);
      out = late <= 6 ? { kind: 'live', text: `장중 ${at[1]}:${at[2]} 시세` } : { kind: 'warn', text: `시세가 ${late}분 늦습니다. ${at[1]}:${at[2]} 기준` };
    } else if (at) out = { kind: 'idle', text: `${md(d)} ${at[1]}:${at[2]} 시세` };
    else out = { kind: 'idle', text: `${md(d)} 종가` };
    if (failed) out = { kind: 'warn', text: `${out.text}. 새 시세를 받지 못했습니다` };
    return out;
  }
  const statusHtml = () => { const s = status(); return `<p class="hm-status ${s.kind}" role="status"><i aria-hidden="true"></i>${esc(s.text)}</p>`; };

  // 바뀐 자리의 숫자만 굴린다. 처음 그리거나 다른 제품으로 바꿀 때는 가만히 있는다
  const shown = {};
  function roll(key, text, up) {
    const old = shown[key];
    shown[key] = text;
    if (old == null || old === text) return text;
    const pad = text.length - old.length;
    return `<span class="sr">${text}</span><span class="roll" aria-hidden="true" style="--roll:${up ? '60%' : '-60%'}">${[...text].map((ch, i) => `<i${ch !== old[i - pad] ? ' class="go"' : ''}>${ch}</i>`).join('')}</span>`;
  }

  // ---------- 제품 무대 ----------
  const ranked = () => data.products.map((p, i) => ({ p, i, f: firm(p.c) })).sort((a, b) => byChange(a.f, b.f) || a.i - b.i);

  function fact(dt, dd) { return `<div><dt>${dt}</dt><dd>${dd}</dd></div>`; }

  function drawStage(swap) {
    const rows = ranked();
    if (!touched || !picked) picked = keyOf((rows.find(r => !Stage.photo(r.p)) || rows[0]).p);
    const { p, f } = rows.find(r => keyOf(r.p) === picked) || rows[0];
    const q = quote(f.c), hero = $('hero');
    document.documentElement.style.setProperty('--field', p.tone);
    hero.dataset.photo = Stage.photo(p) ? '1' : '';
    if (swap !== false || $('hero-art').dataset.key !== picked) {
      $('hero-art').dataset.key = picked;
      $('hero-art').innerHTML = Stage.img(p, 'hm-img', false);
    }
    $('hero-copy').innerHTML = `<h1>${esc(p.brand)}</h1>
      <p class="hm-product">${esc(p.product)}</p>
      <div class="hm-tag${flash(f.c)}"><p class="hm-co">${link(f)}</p>
        <p class="hm-price">${q ? `<span>${roll(`p${f.c}`, comma(q.p), q.p >= (last[f.c] ?? 0))}<small>원</small></span>` : '<small>시세 없음</small>'}<b class="${tone(q?.ch)}">${pct2(q?.ch)}</b></p>
        <dl>${fact('시가총액', U.eok(cap(f)))}${fact('내년 POR', f.por ? `${por(f).toFixed(1)}배` : '–')}${fact(`${(f.q || data.q).slice(-1)}분기 매출`, pct1(f.yoy))}</dl></div>
      <p class="hm-links"><a href="stocks.html?s=${f.c}&v=table">수출과 매출 보기</a><a href="${esc(p.site)}" target="_blank" rel="noopener noreferrer">공식몰</a></p>`;
    const bar = $('shades'), left = bar.querySelector('ul')?.scrollLeft || 0, focus = bar.contains(document.activeElement);
    bar.innerHTML = `<ul>${rows.map(r => `<li><button type="button" data-shade="${esc(keyOf(r.p))}" aria-pressed="${keyOf(r.p) === picked}" aria-label="${esc(`${keyOf(r.p)}, ${pct2(quote(r.f.c)?.ch)}`)}">
      <i style="background:${r.p.tone}"></i><span>${esc(r.p.brand)}</span><b>${pct2(quote(r.f.c)?.ch)}</b></button></li>`).join('')}</ul>`;
    bar.querySelector('ul').scrollLeft = left;
    if (focus) bar.querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });
    $('hero-status').innerHTML = statusHtml();
  }

  // ---------- 섹터 순위: 소속 회사 등락의 시총 가중 평균 ----------
  function sectors() {
    return data.nodes.map((n, i) => {
      const firms = data.firms.filter(f => f.stage === n.stage).sort(byChange);
      let w = 0, s = 0, up = 0;
      for (const f of firms) { const q = quote(f.c); if (q?.ch == null) continue; if (q.ch > 0.004) up++; if (f.mc) { w += f.mc; s += f.mc * q.ch; } }
      return { stage: n.stage, i, firms, up, ch: w ? s / w : null };
    }).sort((a, b) => (b.ch ?? -1e9) - (a.ch ?? -1e9));
  }
  function drawSectors() {
    const box = $('sectors'), active = box.contains(document.activeElement) ? document.activeElement.dataset.open : null;
    box.innerHTML = `<div class="hm-head"><h2>섹터 순위</h2></div>
      <ol class="pal">${sectors().map((s, k) => {
        const all = open.has(s.stage);
        return `<li class="pan-col"><div class="pan p${s.i}"><p><span>${k + 1}위</span>${esc(SHORT[s.stage] || s.stage)}</p><strong>${roll(`s${s.i}`, pct2(s.ch), true)}</strong><small>${s.firms.length}곳 중 ${s.up}곳 상승</small></div>
          <ol class="pan-list${all ? ' open' : ''}">${s.firms.map((f, j) => { const q = quote(f.c); return `<li class="${j >= 3 && !all ? 'cut' : ''}${flash(f.c)}"><span>${link(f)}</span><em>${q ? comma(q.p) : '–'}</em><b class="${tone(q?.ch)}">${pct2(q?.ch)}</b></li>`; }).join('')}</ol>
          ${`<button type="button" class="pan-more${s.firms.length > 3 ? '' : ' few'}" data-open="${esc(s.stage)}" aria-expanded="${all}">${all ? '접기' : `${s.firms.length}곳 모두 보기`}</button>`}</li>`;
      }).join('')}</ol>
      <p class="hm-note">오늘 주가 등락을 시가총액으로 가중한 평균입니다. 동국제약처럼 화장품이 일부인 회사도 회사 전체 주가로 셉니다.</p>`;
    if (active) box.querySelector(`[data-open="${active}"]`)?.focus({ preventScroll: true });
  }

  // ---------- 라인업 ----------
  const SORTS = { mc: ['시가총액 순', (a, b) => (cap(b.f) ?? 0) - (cap(a.f) ?? 0)], ch: ['오늘 오른 순', (a, b) => byChange(a.f, b.f)],
    yoy: ['매출이 많이 는 순', (a, b) => (b.f.yoy ?? -9) - (a.f.yoy ?? -9)], por: ['POR 낮은 순', (a, b) => (por(a.f) ?? 999) - (por(b.f) ?? 999)] };
  const metric = f => (sort === 'yoy' ? `${(f.q || data.q).slice(-1)}분기 매출 ${pct1(f.yoy)}` : sort === 'por' ? `내년 POR ${f.por ? `${por(f).toFixed(1)}배` : '–'}` : `시총 ${U.eok(cap(f))}`);
  function drawLine() {
    const rows = data.products.map((p, i) => ({ p, i, f: firm(p.c) })).sort((a, b) => SORTS[sort][1](a, b) || a.i - b.i);
    $('lineup').innerHTML = `<div class="hm-head"><h2>라인업</h2><div class="hm-sorts" role="group" aria-label="라인업 순서">${Object.entries(SORTS).map(([k, [l]]) => `<button type="button" data-sort="${k}" aria-pressed="${k === sort}">${l}</button>`).join('')}</div></div>
      <ul class="line">${rows.map(({ p, f, i }) => `<li class="item" data-n="${i}" style="--tone:${p.tone}"><div class="item-art">${Stage.img(p)}</div>
        <p class="item-brand">${esc(p.brand)}</p><p class="item-name">${esc(p.product)}</p>
        <p class="item-price"><span data-px="${f.c}"></span><b data-pct="${f.c}"></b></p>
        <p class="item-firm">${link(f)}<span>${metric(f)}</span></p></li>`).join('')}</ul>
      <p class="hm-note">제품은 각 브랜드 공식몰의 대표 제품이고 판매 순위가 아닙니다. 값은 제품 가격이 아니라 회사 주가입니다.</p>`;
    paint();
  }
  function paint() {
    document.querySelectorAll('#lineup [data-px]').forEach(el => { const q = quote(el.dataset.px); el.textContent = q ? `${comma(q.p)}원` : '시세 없음'; });
    document.querySelectorAll('#lineup [data-pct], #malls [data-pct]').forEach(el => { const q = quote(el.dataset.pct); el.textContent = pct2(q?.ch); el.className = tone(q?.ch); });
  }

  // ---------- 몰별 제품 순위: 못 받은 날은 이전 값을 두고 마지막 성공 날짜를 적는다 (collect_product_rankings.py) ----------
  const SUB = { 에스트라: '아모레퍼시픽', 아토베리어365: '아모레퍼시픽' };       // 대표 제품 목록에 없는 상장사 브랜드
  function owner(name) {
    const p = data.products.find(x => name.includes(x.brand)), co = Object.keys(SUB).find(k => name.includes(k));
    return p ? firm(p.c) : co ? data.firms.find(f => f.n === SUB[co]) : null;
  }
  const when = t => `${+t.slice(5, 7)}월 ${+t.slice(8, 10)}일${t.length > 10 ? ` ${t.slice(11, 16)}` : ''}`;
  function drawMalls() {
    if (!ranks?.malls?.length) { $('malls').innerHTML = ''; return; }
    const days = Math.round((Date.parse(kst().day) - Date.parse(ranks.ok_at.slice(0, 10))) / 864e5), late = !ranks.ok || days > 1;
    $('malls').innerHTML = `<div class="hm-head"><h2>몰별 제품 순위</h2></div>
      <p class="mall-state${late ? ' late' : ''}"><i aria-hidden="true"></i><b>마지막 성공 ${when(ranks.ok_at)}${days > 0 ? `, ${days}일 전 순위` : ''}</b>${ranks.ok ? '' : `<span>${when(ranks.tried_at)}에 다시 확인했지만 ${esc(ranks.why)}. 이전 순위를 그대로 보여 줍니다.</span>`}</p>
      <div class="malls">${ranks.malls.map(m => `<div class="mall"><h3>${esc(m.name)}</h3><ol>${m.items.map(x => { const f = owner(x.name); return `<li><em>${x.rank}</em><p>${esc(x.name)}${f ? `<small>${link(f)}<b data-pct="${f.c}"></b></small>` : ''}</p></li>`; }).join('')}</ol></div>`).join('')}</div>
      <p class="hm-note">각 몰 10위 안에서 화장품만 남겼고 번호는 몰의 원래 순위입니다. 회사 이름이 있는 줄은 상장사 제품이고 값은 오늘 주가 등락입니다. 카카오선물하기는 선물용이라 수요와 다를 수 있습니다. 출처 <a href="${esc(ranks.source_url)}" target="_blank" rel="noopener noreferrer">${esc(ranks.source)}</a></p>`;
    paint();
  }

  // ---------- 수출 한 줄, 소식 ----------
  function drawExport() {
    const d = data.demand, p = d.prelim;
    $('export-line').innerHTML = `<a href="export.html"><p>${+d.last_ym.slice(5)}월까지 석 달 동안 화장품 <strong>${(d.final.usd / 1e8).toFixed(1)}억 달러</strong>를 수출했습니다. 1년 전보다 <strong>${pct1(d.final.yoy)}</strong>.</p>
      <span>${p ? `${+p.ym.slice(5)}월 잠정치는 ${pct1(p.yoy)}. ` : ''}나라와 품목별로 보기</span></a>`;
  }
  // 같은 회사, 같은 낱말의 기사는 가장 새 것 하나만
  function drawNews() {
    if (!news?.items?.length) { $('headlines').innerHTML = ''; return; }
    const seen = new Set(), out = [];
    for (const x of news.items) {
      const k = x.cs[0] || x.ks[0];
      if (seen.has(k)) continue;
      seen.add(k);
      out.push(x);
      if (out.length === 8) break;
    }
    $('headlines').innerHTML = `<div class="hm-head"><h2>소식</h2><a class="hm-go" href="calls.html">기사와 컨콜 모두 보기</a></div>
      <ul class="heads">${out.map(x => `<li><span>${x.cs[0] ? esc(news.names[x.cs[0]] || '') : esc(x.ks[0])}</span><a href="${url(x.link)}" target="_blank" rel="noopener noreferrer">${esc(x.t)}</a><time>${+x.d.slice(5, 7)}/${+x.d.slice(8, 10)} ${x.d.slice(11, 16)}</time></li>`).join('')}</ul>`;
  }

  // ---------- 움직임 ----------
  function tick() { if (!data) return; drawStage(false); drawSectors(); if (sort === 'ch' && !$('lineup').matches(':hover, :focus-within')) drawLine(); else paint(); moved = {}; }
  async function poll() {
    try {
      const r = await fetch(`data/quotes.json?t=${Math.floor(Date.now() / EVERY)}`, { cache: 'no-store' });
      if (!r.ok) throw new Error(r.status);
      const next = await r.json();
      if (quotes && data) for (const f of data.firms) { const a = quotes[f.c]?.[0], b = next[f.c]?.[0]; last[f.c] = a; if (a != null && b != null && a !== b) moved[f.c] = b > a ? 'up' : 'down'; }
      quotes = next; failed = false;
    } catch (e) { failed = true; }
    checked = Date.now();
    tick();
  }

  // 브랜드 넘기기: 견본, 이전과 다음 단추, 손가락으로 밀기. 넘긴 쪽에서 새 제품이 들어온다
  function turn(key) {
    const keys = ranked().map(r => keyOf(r.p)), from = keys.indexOf(picked), to = keys.indexOf(key);
    $('hero-art').style.setProperty('--from', to >= from ? '90px' : '-90px');
    picked = key; touched = true;
    drawStage();
    const b = $('shades').querySelector('[aria-pressed="true"]'), ul = $('shades').querySelector('ul');
    ul.scrollTo({ left: b.parentElement.offsetLeft - ul.clientWidth / 2 + 34, behavior: still() ? 'auto' : 'smooth' });
  }
  const step = d => { const keys = ranked().map(r => keyOf(r.p)); turn(keys[(keys.indexOf(picked) + d + keys.length) % keys.length]); };
  const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  $('shades').addEventListener('click', e => { const b = e.target.closest('[data-shade]'); if (b) turn(b.dataset.shade); });
  $('hero').addEventListener('click', e => { const b = e.target.closest('[data-turn]'); if (b && data) step(+b.dataset.turn); });
  let down = null;
  $('hero').addEventListener('pointerdown', e => { down = e.pointerType === 'mouse' || e.target.closest('.shades') ? null : { x: e.clientX, y: e.clientY }; });
  $('hero').addEventListener('pointerup', e => {
    if (!down || !data) return;
    const dx = e.clientX - down.x, dy = e.clientY - down.y;
    down = null;
    if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.5) step(dx < 0 ? 1 : -1);
  });
  if (matchMedia('(hover: hover) and (pointer: fine)').matches) {
    const art = $('hero-art');
    $('hero').addEventListener('pointermove', e => {
      if (still()) return;
      art.style.setProperty('--ry', `${((e.clientX / innerWidth - 0.5) * 12).toFixed(1)}deg`);
      art.style.setProperty('--rx', `${((0.5 - e.clientY / 640) * 7).toFixed(1)}deg`);
    });
    $('hero').addEventListener('pointerleave', () => { art.style.setProperty('--ry', '0deg'); art.style.setProperty('--rx', '0deg'); });
  }
  $('shades').addEventListener('keydown', e => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    const li = e.target.closest('li'), to = e.key === 'ArrowRight' ? li?.nextElementSibling : li?.previousElementSibling;
    if (to) { e.preventDefault(); to.querySelector('button').click(); }
  });
  $('sectors').addEventListener('click', e => { const b = e.target.closest('[data-open]'); if (b) { const s = b.dataset.open; open.has(s) ? open.delete(s) : open.add(s); drawSectors(); } });
  $('lineup').addEventListener('click', e => { const b = e.target.closest('[data-sort]'); if (!b) return;
    sort = b.dataset.sort;
    const draw = () => { drawLine(); document.querySelector(`[data-sort="${sort}"]`).focus({ preventScroll: true }); };
    // 순서를 바꾸면 제품이 새 자리로 움직인다
    if (!document.startViewTransition || still()) return draw();
    const names = on => document.querySelectorAll('.line .item').forEach(el => { el.style.viewTransitionName = on ? `item-${el.dataset.n}` : ''; });
    names(true);
    document.startViewTransition(() => { draw(); names(true); }).finished.finally(() => names(false));
  });

  async function boot() {
    const [b] = await Promise.all([Stage.ready, U.json('data/quotes.json').then(q => { quotes = q; }).catch(() => { failed = true; })]);
    if (!b) { $('hero-copy').innerHTML = '<h1>화장품</h1><p class="hm-product">자료를 불러오지 못했습니다. 새로고침해 주세요.</p>'; return; }
    data = b;
    drawStage(); drawSectors(); drawLine(); drawExport();
    $('hero').dataset.ready = '1';
    ranks = await U.json('data/product_rankings.json').catch(() => null);
    drawMalls();
    await U.json('data/consumer.json').catch(() => null);           // 어느 종목이 화장품인지 알고 나서 기사를 거른다
    news = await U.json('data/news.json').catch(() => null);
    drawNews();
    setInterval(() => { if (!document.hidden) poll(); }, EVERY);
    document.addEventListener('visibilitychange', () => { if (!document.hidden && Date.now() - (checked || 0) > EVERY) poll(); });
    poll();
  }
  boot();
})();
