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

  mountBox();                              // 알림 영역은 미리 있어야 화면 낭독기가 첫 알림을 읽는다
  window.UI = { skeleton, settle, health, toast, STALE_HOURS };
})();
