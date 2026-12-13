// 화면 상태 공통: 자리표시(skeleton) · 자료 상태(정상/갱신 중/오류/오래됨)와 경고 띠 · 알림(toast). 2026-12-12
// 본판(public/*.html)과 견본 F(design/f.html — design/ui.js 는 이 파일을 가리키는 링크)가 같이 쓴다. 색은 ui.css 가 각 화면의 변수에 잇는다.
(() => {
  const STALE_HOURS = 48;   // 자료가 이보다 오래되면 '오래됨'. 매일 갱신(월~토)의 가장 긴 공백 토 12:10 → 월 07:10 = 43시간
  const LABEL = { ok: '정상', busy: '갱신 중', error: '오류', stale: '오래됨' };
  const when = at => String(at).replace('T', ' ').slice(5, 16);

  // ---------- 자리표시: 실제 카드·표 모양의 회색 블록 ----------
  const bar = (w, h) => `<i class="sk-b" style="width:${w};height:${h}px"></i>`;
  const many = (n, f) => Array.from({ length: n }, (_, i) => f(i)).join('');
  const grid = (rows, cols) => `<div class="sk-tbl" style="--cols:${cols}">${many(rows * cols, i => bar(i % cols ? '62%' : '84%', 13))}</div>`;
  const SHAPES = {
    chips: (n = 4) => ['sk-chips', many(n, () => bar('78px', 32))],
    lines: (n = 3, h = 13) => ['sk-lines', many(n, i => bar(`${94 - (i % 3) * 13}%`, h))],
    card: (n = 4, min = 0) => ['sk-card', bar('180px', 18) + many(n, i => bar(`${92 - (i % 3) * 14}%`, 12)), min],
    table: (rows = 8, cols = 6, min = 0) => ['sk-card', bar('160px', 18) + grid(rows + 1, cols), min],
    grid: (rows = 6, cols = 5) => ['sk-plain', grid(rows, cols)],
    cards: (n = 4, min = 120) => ['sk-grid', many(n, () => `<span class="sk-card" style="min-height:${min}px">${bar('55%', 15)}${bar('40%', 24)}${bar('80%', 11)}</span>`)],
    chart: (h = 220, min = 0) => ['sk-card', bar('200px', 18) + bar('100%', h), min],
  };
  function skeleton(el, shape, ...args) {
    const [cls, inner, min] = SHAPES[shape](...args);
    const tag = el.tagName === 'UL' ? 'li' : el.tagName === 'P' ? 'span' : 'div';
    el.innerHTML = `<${tag} class="sk ${cls}" aria-hidden="true"${min ? ` style="min-height:${min}px"` : ''}>${inner}</${tag}>`;
    el.setAttribute('aria-busy', 'true');
  }
  // 자료가 온 뒤: 그리지 않은 칸의 자리표시를 치우고 aria-busy 를 뗀다
  function settle(root = document) {
    root.querySelectorAll('[aria-busy="true"]').forEach(el => {
      el.querySelectorAll(':scope > .sk').forEach(x => x.remove());
      el.removeAttribute('aria-busy');
    });
  }

  // ---------- 자료 상태 표시 + 경고 띠 ----------
  // place(badge) 로 표시를 붙이고, bannerIn 맨 앞에 띠를 둔다. 띠는 오류·오래됨일 때만 보인다
  function health({ place, bannerIn, onRetry, staleHours = STALE_HOURS }) {
    const badge = document.createElement('span');
    badge.className = 'ui-status';
    badge.setAttribute('role', 'status');
    place(badge);
    const banner = document.createElement('div');
    banner.className = 'ui-banner';
    banner.setAttribute('role', 'alert');
    banner.hidden = true;
    bannerIn.prepend(banner);
    let state = '', built = null, painted = '';

    function paint(s) {
      state = s;
      if (badge.dataset.state !== s) { badge.dataset.state = s; badge.innerHTML = `<i aria-hidden="true"></i>${LABEL[s]}`; }
      badge.title = built ? `자료 ${when(built)} 기준` : '';
      const btn = banner.querySelector('button');
      if (s === 'busy') { if (btn) btn.disabled = true; return; }
      if (s === 'ok') { banner.hidden = true; banner.innerHTML = ''; painted = ''; return; }
      const text = s === 'stale' ? `마지막 갱신이 ${when(built)} 입니다. ${staleHours}시간 넘게 새 자료가 없습니다.`
        : built ? `새 자료를 받지 못했습니다. 화면의 숫자는 ${when(built)} 것입니다.` : '자료를 불러오지 못했습니다.';
      if (painted !== s + text) {          // 같은 글은 다시 쓰지 않는다 — 화면 낭독기가 1분마다 읽지 않게
        painted = s + text;
        banner.dataset.state = s;
        banner.innerHTML = `<span><b>${LABEL[s]}</b> ${text}</span><button type="button">다시 받기</button>`;
        banner.querySelector('button').onclick = () => onRetry();
      }
      banner.querySelector('button').disabled = false;
      banner.hidden = false;
    }
    return {
      busy: () => paint('busy'),
      ok: at => { built = at || built; paint(built && (Date.now() - new Date(built).getTime()) / 36e5 > staleHours ? 'stale' : 'ok'); },
      fail: () => paint('error'),
      get state() { return state; },
    };
  }

  // ---------- 알림 ----------
  // 같은 key 는 쌓지 않고 바꿔 쓴다. 성공은 3.5초 뒤 사라지고, 실패는 닫을 때까지 남는다. 초점은 옮기지 않는다
  const open = new Map();
  let box = null;
  const mountBox = () => {
    if (box) return;
    box = document.createElement('div');
    box.className = 'ui-toasts';
    box.setAttribute('aria-live', 'polite');
    document.body.appendChild(box);
  };
  function toast(msg, { kind = 'ok', key = msg, ms = kind === 'error' ? 0 : 3500 } = {}) {
    mountBox();
    let t = open.get(key);
    if (t) clearTimeout(t.timer);
    else { t = { el: document.createElement('div'), timer: 0 }; open.set(key, t); box.appendChild(t.el); }
    const close = () => { clearTimeout(t.timer); t.el.remove(); if (open.get(key) === t) open.delete(key); };
    const arm = () => { clearTimeout(t.timer); if (ms) t.timer = setTimeout(close, ms); };
    t.el.className = 'ui-toast';
    t.el.dataset.kind = kind;
    t.el.innerHTML = `<span><b>${kind === 'error' ? '실패' : '완료'}</b> </span><button type="button" aria-label="알림 닫기">×</button>`;
    t.el.firstChild.append(msg);
    t.el.querySelector('button').onclick = close;
    t.el.onmouseenter = t.el.onfocusin = () => clearTimeout(t.timer);      // 읽는 동안에는 남긴다
    t.el.onmouseleave = t.el.onfocusout = arm;
    arm();
    return close;
  }

  // ---------- 풀이(title): 키보드·손가락으로도 보이게 ----------
  // 마우스는 브라우저 기본 풀이를 그대로 쓴다. 머리글·배지는 Tab 으로 닿고, 손가락으로 누르면 같은 글이 뜬다. Esc·다른 곳 누르기면 닫힌다
  const BADGE = '.cs-flag[title], .cs-fit[title], .pill[title], [data-tip][title]';
  const FOCUS = `th[title], ${BADGE}`;                    // 숫자 칸(td)은 Tab 정지점이 너무 많아져 뺀다
  const SORTABLE = 'table.tbl:not([data-nosort]) thead th:not(.nosort)';
  let tip = null, owner = null, touch = false;
  const hideTip = () => { owner?.removeAttribute('aria-describedby'); owner = null; if (tip) tip.hidden = true; };
  function placeTip() {
    if (!owner) return;
    const r = owner.getBoundingClientRect();
    if (!owner.isConnected || r.bottom < 0 || r.top > innerHeight) return hideTip();
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = `${Math.max(8, Math.min(r.left + r.width / 2 - w / 2, document.documentElement.clientWidth - w - 8))}px`;
    tip.style.top = `${r.bottom + h + 10 > innerHeight ? r.top - h - 6 : r.bottom + 6}px`;
  }
  function showTip(el) {
    if (!el.getAttribute('title')) return;
    if (!tip) {
      tip = document.createElement('div');
      tip.className = 'ui-tip';
      tip.id = 'ui-tip';
      tip.setAttribute('role', 'tooltip');
      document.body.appendChild(tip);
    }
    hideTip();
    owner = el;
    tip.textContent = el.getAttribute('title');
    tip.hidden = false;
    el.setAttribute('aria-describedby', 'ui-tip');
    placeTip();
  }
  document.addEventListener('pointerdown', e => {
    touch = e.pointerType !== 'mouse';
    if (owner && !owner.contains(e.target)) hideTip();
  }, true);
  document.addEventListener('click', e => {
    if (!touch) return;
    const el = e.target.closest(`${FOCUS}, td[title]`);
    if (!el || e.target.closest('a, button, summary')) return;
    if (el.matches(BADGE)) { e.stopPropagation(); e.preventDefault(); }        // 배지를 누른 것은 '무슨 뜻'이지 줄 열기가 아니다
    showTip(el);
  }, true);
  document.addEventListener('focusin', e => { if (e.target.matches?.(FOCUS) && e.target.matches(':focus-visible')) showTip(e.target); });
  document.addEventListener('focusout', e => { if (e.target === owner) hideTip(); });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && owner) { e.stopPropagation(); return hideTip(); }  // 풀이만 닫고 서랍은 그대로
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches?.(SORTABLE)) { e.preventDefault(); touch = false; e.target.click(); }
  }, true);
  addEventListener('scroll', placeTip, true);

  // ---------- 다시 그려질 때마다: 버튼 묶음의 눌림 상태, 풀이·정렬 머리글의 Tab 순서 ----------
  function mark() {
    document.querySelectorAll('.seg button').forEach(b => b.setAttribute('aria-pressed', b.classList.contains('on')));
    document.querySelectorAll(`${FOCUS}, ${SORTABLE}`).forEach(el => { if (!el.closest('a, button')) el.tabIndex = 0; });
    document.querySelectorAll(SORTABLE).forEach(th => {
      if (th.classList.contains('sorted')) th.setAttribute('aria-sort', th.dataset.dir === 'asc' ? 'ascending' : 'descending');
      else th.removeAttribute('aria-sort');
    });
    if (owner && !owner.isConnected) hideTip();
  }
  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    setTimeout(() => { queued = false; mark(); }, 0);
  }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
  mark();

  // ---------- 옆 서랍(범스보드 stock.js 의 종목 패널): 열면 초점을 안으로, 닫으면 눌렀던 자리로 ----------
  function drawer(id) {
    let panel = null, opener = null, code = '';
    document.addEventListener('click', e => {
      const a = e.target.closest?.('a[data-code]');
      if (a && !panel?.contains(a)) { opener = a; code = a.dataset.code; }
    }, true);
    const stops = () => [...panel.querySelectorAll('a[href], button:not([disabled]), input, select, textarea, summary, [tabindex]:not([tabindex="-1"])')].filter(x => x.getClientRects().length);
    function watch(el) {
      panel = el;
      panel.tabIndex = -1;
      panel.setAttribute('role', 'dialog');
      panel.setAttribute('aria-modal', 'true');
      let was = panel.hidden;
      const change = () => {
        if (!panel.hidden) { if (!panel.contains(document.activeElement)) panel.focus({ preventScroll: true }); }
        else if (!was) {
          const back = opener?.isConnected ? opener : code && document.querySelector(`main a[data-code="${code}"]`);
          if (back) back.focus({ preventScroll: true });
          opener = null; code = '';
        }
        was = panel.hidden;
      };
      new MutationObserver(change).observe(panel, { attributes: true, attributeFilter: ['hidden'] });
      document.addEventListener('keydown', e => {          // Tab 은 서랍 안에서 돈다
        if (e.key !== 'Tab' || panel.hidden) return;
        const list = stops(), first = list[0], last = list[list.length - 1], at = document.activeElement;
        if (!panel.contains(at)) { e.preventDefault(); (first || panel).focus(); }
        else if (e.shiftKey && (at === first || at === panel)) { e.preventDefault(); last?.focus(); }
        else if (!e.shiftKey && at === last) { e.preventDefault(); first.focus(); }
      });
      change();
    }
    const found = () => { const el = document.getElementById(id); if (el && !panel) watch(el); return !!panel; };
    if (!found()) { const o = new MutationObserver(() => { if (found()) o.disconnect(); }); o.observe(document.body, { childList: true }); }
  }

  mountBox();                              // 알림 영역은 미리 있어야 화면 낭독기가 첫 알림을 읽는다
  window.UI = { skeleton, settle, health, toast, drawer, STALE_HOURS };
})();

// 화장품 탭 전용: 실제품 사진·Amazon 부재·CatchMoments 우선순위 (데이터 오류와 무관하게 표시)
(() => {
  const run = () => {
    if (!document.body.classList.contains('beauty')) return;
    const rank = document.querySelector('.bt-rank');
    if (!rank || document.querySelector('.bt-extras')) return;
    const s = document.createElement('section');
    s.className = 'bt-extras';
    s.innerHTML = `<figure class="bt-photo"><img src="https://images.unsplash.com/photo-1741896135490-4062a3b21abf?fm=jpg&q=80&w=1200&auto=format&fit=crop" alt="조선미녀·SKIN1004 센텔라·Cos De BAHA 실제 스킨케어 제품 사진" loading="lazy"><figcaption><b>실제품 사진</b> · 조선미녀·SKIN1004·Cos De BAHA. 사진 <a href="https://unsplash.com/photos/9PnU-U7V6YE">Maria Lupan / Unsplash</a>(Unsplash 라이선스). 몰 상품 사진은 저작권 때문에 그대로 가져오지 않습니다.</figcaption></figure><article class="bt-note"><span class="tag">왜 Amazon이 없나</span><h3>Amazon 랭킹은 다른 파이프라인입니다</h3><p>위 4개 몰 랭킹은 CatchMoments 국내 채널 수집이라 Amazon이 없습니다. Amazon Top 100은 NH투자증권 리서치 PDF를 수동으로 넣는 amazon_top100.py가 따로 처리해 홈 데이터로 보내며, 새 PDF가 없으면 건너뜁니다.</p><p><a href="./">홈에서 Amazon Top 100 보기</a></p></article><article class="bt-note"><span class="tag">CatchMoments 역분석 우선순위</span><h3>필요한 기능, 순서대로</h3><ul><li><b>P0</b> 순위 변동(▲▼·신규)과 기획·증정 태그</li><li><b>P1</b> 브랜드 언급 모멘텀(30일 vs 직전 30일)과 채널 기여</li><li><b>P2</b> 뜨는 콘텐츠·크리에이터 도달 배수(협찬 라벨)</li><li><b>P3</b> 신규 광고 집행일수·이벤트 캘린더·주간 KPI</li></ul><p>이번 적용: 유리 렌즈, 실제품 사진, Amazon 부재 설명.</p></article>`;
    rank.after(s);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run); else run();
})();
