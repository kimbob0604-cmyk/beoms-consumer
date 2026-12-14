// 화면 넘김. 탭을 옮기면 새 화면이 책장처럼 밀려 들어온다 (@view-transition, theme.css). 머리에서 바로 읽어야 첫 그림 전에 방향을 정할 수 있다.
// 지원하지 않는 브라우저와 '동작 줄이기'에서는 그냥 바뀐다.
(() => {
  const ORDER = ['index.html', 'beauty.html', 'export.html', 'demand.html', 'stocks.html', 'calls.html'];
  const at = url => { const f = new URL(url, location.href).pathname.split('/').pop() || 'index.html'; return ORDER.indexOf(f); };
  addEventListener('pagereveal', e => {
    const from = window.navigation?.activation?.from?.url;
    if (!e.viewTransition || !from) return;
    e.viewTransition.types?.add(at(from) > at(location.href) ? 'back' : 'forward');
  });
  // 마우스를 올린 탭은 미리 그려 둔다. 넘길 때 빈 화면이 보이지 않는다 (지원 브라우저만)
  if (HTMLScriptElement.supports?.('speculationrules')) {
    const s = document.createElement('script');
    s.type = 'speculationrules';
    s.textContent = JSON.stringify({ prerender: [{ where: { selector_matches: '.top .tab:not([aria-current])' }, eagerness: 'moderate' }] });
    document.head.append(s);
  }
})();
