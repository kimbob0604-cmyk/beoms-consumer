// 제품 그림. data/cuts.json (make_cuts.py 가 배경을 걷어 낸 그림)을 읽어 그린다. 없으면 공식몰 사진 주소를 그대로 쓴다.
// 각 탭 머리의 <img data-cut="브랜드 제품"> 도 여기서 채운다.
window.Stage = (() => {
  let cuts = {};
  const esc = t => U.esc(String(t));
  function img(p, cls = '', lazy = true) {
    const c = cuts[p.img];
    const kind = c ? (c.photo ? ' is-photo' : ' is-cut') : ' is-raw';
    return `<img class="${cls}${kind}" src="${esc(c ? c.src : p.img)}"${c ? ` width="${c.w}" height="${c.h}"` : ''} alt="${esc(`${p.brand} ${p.product}`)}"${lazy ? ' loading="lazy"' : ''} decoding="async" referrerpolicy="no-referrer">`;
  }
  const ready = (async () => {
    const [c, b] = await Promise.all([U.json('data/cuts.json').catch(() => ({})), U.json('data/beauty.json').catch(() => null)]);
    cuts = c || {};
    document.querySelectorAll('[data-cut]').forEach(el => {
      const p = b?.products?.find(x => `${x.brand} ${x.product}` === el.dataset.cut);
      if (p) el.innerHTML = img(p, 'st-img', false);
    });
    return b;
  })();
  return { img, ready, has: p => !!cuts[p.img], photo: p => !!cuts[p.img]?.photo };
})();
