// 그려진 글을 다듬는다: 가운뎃점은 쉼표로, 화장품 사이트에 맞지 않는 말은 화장품 말로. 자료와 다른 스크립트는 그대로 둔다.
(() => {
  const DOT = /\s*[\u00B7\u318D\u30FB\u2027]\s*/g;
  const HAS = /[\u00B7\u318D\u30FB\u2027]/;
  const ATTRS = ['title', 'aria-label', 'placeholder', 'alt'];
  // 가운뎃점을 바꾼 뒤의 글에 맞춘다
  const WORDS = [
    [/^방한, 의료 소비$/, '방한 관광객'], [/^작년 (\d) 매출$/, '작년 $1분기 매출'], [/^(\d) 추정$/, '$1분기 추정'],
    [/ ?식음료, 의료기기는 섞으면[^.]*\. ?/, ' '], [/, 농수산식품 = [^)]*\)/, ')'], [/ 위 검색창\(종목명, 코드\)과 분야 필터가 여기에도 걸립니다\./, ''],
    [/^\+\d{1,3}(,\d{3})+%$/, '10배 넘게'],
    [/, 피부과, 성형외과 의료관광의 수요/, '의 수요'],
    [/음식료\/화장품/, '화장품'],
    [/^섹터 데일리 뉴스 ?$/, '화장품 뉴스 '], [/^주간 모멘텀 체크 ?$/, '컨센서스와 주가 '],
  ];
  // 화장품이 아닌 줄: 이름 칸과 값 칸을 같이 감춘다
  const DROP = /^톡신\(/;
  const fix = s => s.replace(/원[\u00B7\u318D]달러/g, '원/달러').replace(DOT, ', ').replace(/^, $/, ' ');
  const text = n => {
    const p = n.parentNode, old = n.nodeValue;
    if (!p || /^(SCRIPT|STYLE|TEXTAREA)$/.test(p.nodeName) || !old.trim()) return;
    let v = HAS.test(old) ? fix(old) : old;
    for (const [a, b] of WORDS) v = v.replace(a, b);
    if (v !== old) n.nodeValue = v;
    if (DROP.test(v.trim()) && p.nodeName === 'DT') { p.hidden = true; if (p.nextElementSibling) p.nextElementSibling.hidden = true; }
  };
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
