// 화장품 섹터 순위, 대표 제품 사진, 실시간 시세. 화장품 탭과 오늘 탭의 맨 앞에서 같이 쓴다.
// 자료: data/beauty.json (회사, 단계, 시총, 제품 사진 주소), data/quotes.json (범스보드 공개 시세, 종목: [가격, 등락률%])
// 시세는 30초마다 다시 읽는다. 받는 쪽(범스보드)은 장중 1분마다 올린다.
window.Rank = (() => {
  const EVERY = 30000;
  const SHORT = { '원료/소재': '원료', '용기/부자재': '용기', 'ODM/OEM': 'ODM', '브랜드': '브랜드', '유통/플랫폼': '유통' };
  const box = document.getElementById('rank');
  const shelf = document.getElementById('shelf');
  if (!box) return { set() {} };

  const esc = t => U.esc(String(t));
  const link = f => (typeof Stock === 'undefined' ? esc(f.n) : Stock.link({ c: f.c, n: f.n }));
  const comma = v => Math.round(v).toLocaleString('ko-KR');
  const pctText = v => (v == null ? '–' : `${v > 0.004 ? '+' : v < -0.004 ? '−' : ''}${Math.abs(v).toFixed(2)}%`);
  const tone = v => (v == null || Math.abs(v) <= 0.004 ? '' : v > 0 ? 'up' : 'down');

  let data = null, quotes = null, moved = {}, checked = null, failed = false, shelfDone = false;
  const open = new Set();                                  // 펼쳐 둔 섹터

  const quote = c => { const q = quotes && quotes[c]; return q ? { p: q[0], ch: q[1] } : null; };
  const productsOf = c => (data.products || []).filter(p => p.c === c);
  const byChange = (a, b) => (quote(b.c)?.ch ?? -1e9) - (quote(a.c)?.ch ?? -1e9) || (b.mc ?? 0) - (a.mc ?? 0);

  // 섹터 등락: 시세가 있는 회사의 시총 가중 평균
  function sectors() {
    return data.nodes.map((n, i) => {
      const firms = data.firms.filter(f => f.stage === n.stage).sort(byChange);
      let w = 0, s = 0, up = 0, down = 0, flat = 0;
      for (const f of firms) {
        const q = quote(f.c);
        if (!q || q.ch == null) continue;
        if (q.ch > 0.004) up++; else if (q.ch < -0.004) down++; else flat++;
        if (f.mc) { w += f.mc; s += f.mc * q.ch; }
      }
      return { stage: n.stage, i, firms, ch: w ? s / w : null, up, down, flat };
    }).sort((a, b) => (b.ch ?? -1e9) - (a.ch ?? -1e9));
  }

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

  const statusHtml = () => {
    const s = status();
    return `<p class="br-status ${s.kind}" role="status"><i aria-hidden="true"></i><b>${esc(s.text)}</b>${checked ? `<span>${esc(checked)} 확인, 30초마다 갱신</span>` : ''}</p>`;
  };

  // ---------- 그리기 ----------
  const flash = c => (moved[c] ? ` tick-${moved[c]}` : '');
  const thumb = f => {
    const p = productsOf(f.c)[0];
    return p ? `<img class="br-thumb" src="${esc(p.img)}" alt="" title="${esc(`${p.brand} ${p.product}`)}" loading="lazy" referrerpolicy="no-referrer">` : '';
  };

  const compact = box.dataset.self !== undefined;

  function drawCompact(rows) {
    const cols = rows.map((s, k) => `<li class="br-col s${s.i}">
        <p class="br-head"><span class="br-rank">${k + 1}위</span><span class="br-name">${esc(SHORT[s.stage] || s.stage)}</span></p>
        <p class="br-chg ${tone(s.ch)}">${pctText(s.ch)}</p>
        <p class="br-sub">${s.firms.length}곳 중 상승 ${s.up}, 하락 ${s.down}${s.flat ? `, 보합 ${s.flat}` : ''}</p></li>`).join('');
    box.innerHTML = `<div class="br-top"><h2>화장품 섹터 순위</h2>${statusHtml()}</div>
      <ol class="br-board br-compact">${cols}</ol>
      <p class="br-note">오늘 주가 등락의 시총 가중 평균 순. <a class="br-go" href="beauty.html#rank">회사별 순위와 제품 보기</a></p>`;
  }

  function drawBoard() {
    const rows = sectors();
    if (compact) return drawCompact(rows);
    const cols = rows.map((s, k) => {
      const all = open.has(s.stage);
      const list = s.firms.map((f, j) => {
        const q = quote(f.c);
        return `<li class="${j >= 5 && !all ? 'br-hide' : j >= 3 && !all ? 'br-hide-s' : ''}${flash(f.c)}">
          <span class="br-n">${j + 1}</span>${thumb(f)}<span class="br-firm">${link(f)}<span class="br-px">${q ? `${comma(q.p)}원` : '시세 없음'}</span></span>
          <b class="br-pct ${tone(q?.ch)}">${pctText(q?.ch)}</b></li>`;
      }).join('');
      return `<li class="br-col s${s.i}${s.firms.some(f => productsOf(f.c).length) ? ' br-pics' : ''}">
        <p class="br-head"><span class="br-rank">${k + 1}위</span><button type="button" class="br-name" data-stage="${esc(s.stage)}">${esc(SHORT[s.stage] || s.stage)}</button></p>
        <p class="br-chg ${tone(s.ch)}">${pctText(s.ch)}</p>
        <p class="br-sub">${s.firms.length}곳 중 상승 ${s.up}, 하락 ${s.down}${s.flat ? `, 보합 ${s.flat}` : ''}</p>
        <ol class="br-list">${list}</ol>
        ${s.firms.length > 3 ? `<button type="button" class="br-more${s.firms.length <= 5 ? ' br-more-s' : ''}" data-open="${esc(s.stage)}" aria-expanded="${all}">${all ? '접기' : `${s.firms.length}곳 모두 보기`}</button>` : ''}
      </li>`;
    }).join('');
    const active = document.activeElement, key = box.contains(active) ? (active.dataset.open ? `[data-open="${active.dataset.open}"]` : active.dataset.stage ? `.br-name[data-stage="${active.dataset.stage}"]` : null) : null;
    box.innerHTML = `<div class="br-top"><h2>화장품 섹터 순위</h2>${statusHtml()}</div>
      <ol class="br-board">${cols}</ol>
      <p class="br-note">순위는 오늘 주가 등락 순. 섹터 값은 소속 회사의 시총 가중 평균이며, 주가는 화장품 외 사업까지 담은 회사 전체의 값입니다.</p>`;
    if (key) box.querySelector(key)?.focus({ preventScroll: true });
  }

  function drawShelf() {
    if (!shelf || shelfDone || !(data.products || []).length) return;
    const firms = data.firms.filter(f => productsOf(f.c).length).sort(byChange);
    const cards = firms.flatMap(f => productsOf(f.c).map(p => `<li class="ps-card">
      <a class="ps-img" href="${esc(p.site)}" target="_blank" rel="noopener noreferrer" aria-label="${esc(`${p.brand} 공식몰 새 창`)}"><img src="${esc(p.img)}" alt="${esc(`${p.brand} ${p.product}`)}" loading="lazy" referrerpolicy="no-referrer"></a>
      <p class="ps-brand">${esc(p.brand)}</p><p class="ps-name">${esc(p.product)}</p>
      <p class="ps-firm">${link(f)}<b data-pct="${f.c}"></b></p></li>`)).join('');
    shelf.innerHTML = `<div class="br-top"><h2>대표 제품</h2><p class="br-hint">옆으로 넘겨 보세요. 사진을 누르면 공식몰이 열립니다.</p></div>
      <ul class="ps-rail" tabindex="0" aria-label="회사별 대표 제품">${cards}</ul>
      <p class="br-note">사진은 각 브랜드 공식몰의 것을 주소로 불러옵니다. 판매 순위가 아닙니다. 원료, 용기, ODM, 유통 회사는 자체 소비자 제품이 없어 싣지 않았습니다.</p>`;
    shelfDone = !!quotes;            // 시세가 오면 그때 오른 순서로 한 번 더 그리고, 그 뒤로는 자리를 바꾸지 않는다
  }

  // 제품 카드의 등락 칸
  function paint() {
    document.querySelectorAll('[data-pct]').forEach(el => {
      const q = quote(el.dataset.pct);
      el.textContent = pctText(q?.ch);
      el.className = tone(q?.ch);
    });
  }

  function render() {
    if (!data) return;
    drawBoard();
    drawShelf();
    paint();
    moved = {};
  }

  async function poll() {
    try {
      const r = await fetch(`data/quotes.json?t=${Math.floor(Date.now() / EVERY)}`, { cache: 'no-store' });
      if (!r.ok) throw new Error(r.status);
      const next = await r.json();
      if (quotes && data) {
        for (const f of data.firms) {
          const a = quotes[f.c]?.[0], b = next[f.c]?.[0];
          if (a != null && b != null && a !== b) moved[f.c] = b > a ? 'up' : 'down';
        }
      }
      quotes = next;
      failed = false;
    } catch (e) { failed = true; }
    checked = new Date().toLocaleTimeString('en-GB', { timeZone: 'Asia/Seoul' });
    render();
  }

  box.addEventListener('click', e => {
    const b = e.target.closest('[data-open]');
    if (b) { const s = b.dataset.open; open.has(s) ? open.delete(s) : open.add(s); drawBoard(); return; }
    const n = e.target.closest('.br-name');
    if (n) box.dispatchEvent(new CustomEvent('rank:stage', { bubbles: true, detail: n.dataset.stage }));
  });
  // 사진을 못 받으면 빈 자리로
  for (const el of [box, shelf]) el?.addEventListener('error', e => { if (e.target.tagName === 'IMG') e.target.classList.add('br-broken'); }, true);

  let started = false;
  function set(next) {
    if (data !== next) shelfDone = false;
    data = next;
    if (!started) {
      started = true;
      poll();
      setInterval(() => { if (!document.hidden) poll(); }, EVERY);
      document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
    } else render();
  }

  // 화장품 탭이 아니면(beauty.js 가 없으면) 자료를 스스로 읽는다
  if (box.dataset.self !== undefined) {
    U.json('data/beauty.json').then(set).catch(() => { box.innerHTML = '<p class="br-note">화장품 순위 자료를 불러오지 못했습니다. 새로고침해 주세요.</p>'; });
  }

  return { set };
})();
