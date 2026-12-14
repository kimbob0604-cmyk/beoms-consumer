// 구역 사이드바. 본문의 제목을 읽어 목록을 만들고, 보고 있는 구역을 표시한다. 보기 고르기(#views)가 있는 탭은 사이드바 안으로 옮긴다.
// 넓은 화면은 왼쪽에 붙고, 좁은 화면은 위에 붙는 한 줄이 된다 (theme.css .rail).
(() => {
  const main = document.querySelector('main');
  const rail = document.createElement('nav');
  rail.className = 'rail';
  rail.setAttribute('aria-label', '이 화면의 구역');
  rail.innerHTML = '<p class="rail-t">이 화면</p><ul></ul><button type="button" class="rail-top">맨 위로</button>';
  const list = rail.querySelector('ul'), views = document.getElementById('views');
  main.prepend(rail);
  if (views) rail.insertBefore(views, list);

  const smooth = () => (matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth');
  const name = h => { const n = [...h.childNodes].find(x => x.nodeType === 3 && x.nodeValue.trim()); return (n ? n.nodeValue : h.textContent).trim(); };
  let items = [], sig = '';
  function read() {
    items = [...main.children].filter(s => s.nodeName === 'SECTION' && !s.hidden && s.offsetHeight > 0)
      .map(s => ({ s, t: s.dataset.rail || (h => h && name(h))(s.querySelector('h2, h3')) })).filter(x => x.t && x.s.id);
    const next = items.map(x => x.s.id + x.t).join('|');
    if (next !== sig) {
      sig = next;
      list.innerHTML = items.map(x => `<li><a href="#${x.s.id}" data-jump="${x.s.id}">${x.t.replace(/[&<]/g, c => (c === '&' ? '&amp;' : '&lt;'))}</a></li>`).join('');
      list.hidden = items.length < 2;
    }
    mark();
  }
  let now = null;
  function mark() {
    const line = innerHeight * 0.35, end = scrollY + innerHeight >= document.documentElement.scrollHeight - 4;
    const cur = end ? items.at(-1) : items.filter(x => x.s.getBoundingClientRect().top <= line).at(-1) || items[0];
    for (const a of list.querySelectorAll('a')) a.dataset.jump === cur?.s.id ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current');
    if (cur && cur.s.id !== now) {
      now = cur.s.id;
      const a = list.querySelector('[aria-current]');                     // 좁은 화면의 한 줄에서 지금 구역이 보이게
      if (a && rail.scrollWidth > rail.clientWidth) rail.scrollTo({ left: a.offsetLeft - 60, behavior: smooth() });
    }
  }
  let t = 0;
  const later = () => { clearTimeout(t); t = setTimeout(read, 120); };
  new MutationObserver(m => { if (m.some(x => !rail.contains(x.target))) later(); }).observe(main, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden'] });
  let raf = 0;
  addEventListener('scroll', () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; mark(); }); }, { passive: true });
  addEventListener('resize', later);
  rail.addEventListener('click', e => {
    const a = e.target.closest('[data-jump]');
    if (a) {
      e.preventDefault();
      const s = document.getElementById(a.dataset.jump);
      s.scrollIntoView({ behavior: smooth(), block: 'start' });
      s.tabIndex = -1;
      s.focus({ preventScroll: true });
    } else if (e.target.closest('.rail-top')) scrollTo({ top: 0, behavior: smooth() });
  });
  // 지금 탭을 다시 누르면 맨 위로
  document.querySelector('.top .tab[aria-current]')?.addEventListener('click', e => { if (!e.metaKey && !e.ctrlKey && scrollY > 0) { e.preventDefault(); scrollTo({ top: 0, behavior: smooth() }); } });
  read();
})();
