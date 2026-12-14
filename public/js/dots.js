// 화면 글에 가운뎃점을 쓰지 않는다. 자료와 다른 스크립트는 그대로 두고, 그려진 글만 쉼표로 바꾼다.
(() => {
  const DOT = /\s*[\u00B7\u318D\u30FB\u2027]\s*/g;
  const HAS = /[\u00B7\u318D\u30FB\u2027]/;
  const ATTRS = ['title', 'aria-label', 'placeholder', 'alt'];
  const fix = s => s.replace(/원[\u00B7\u318D]달러/g, '원/달러').replace(DOT, ', ').replace(/^, $/, ' ');
  const text = n => { if (HAS.test(n.nodeValue) && !/^(SCRIPT|STYLE|TEXTAREA)$/.test(n.parentNode?.nodeName || '')) n.nodeValue = fix(n.nodeValue); };
  const attrs = el => { for (const a of ATTRS) { const v = el.getAttribute(a); if (v && HAS.test(v)) el.setAttribute(a, fix(v)); } };
  const walk = root => {
    if (root.nodeType === 3) return text(root);
    if (root.nodeType !== 1) return;
    attrs(root);
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let n = w.nextNode(); n; n = w.nextNode()) n.nodeType === 3 ? text(n) : attrs(n);
  };
  walk(document.documentElement);
  new MutationObserver(list => {
    for (const m of list) {
      if (m.type === 'childList') m.addedNodes.forEach(walk);
      else if (m.type === 'characterData') text(m.target);
      else attrs(m.target);
    }
  }).observe(document.documentElement, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
})();
