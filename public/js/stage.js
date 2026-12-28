// 제품 그림. data/cuts.json (make_cuts.py 가 배경을 걷어 낸 그림)을 읽어 그린다. 수출 표지는 로컬에서만 저장된 누끼를 쓴다.
// 각 탭 머리의 <img data-cut="브랜드 제품"> 도 여기서 채운다.
window.Stage = (() => {
  const held = document.querySelector('.cover-shot[data-cut-hold]');
  let cuts = {};
  const esc = t => U.esc(String(t));
  function img(p, cls = '', lazy = true) {
    // 제품 사진이 없는 회사는 상표 없는 용기 그림(assets/containers, make_containers.py)을 쓴다
    if (p.generic) return held ? '' : `<img class="${cls} is-cut is-generic" src="${esc(p.img)}" width="640" height="800" alt="${esc(`${p.brand}, 상표 없는 용기 그림`)}"${lazy ? ' loading="lazy"' : ''} decoding="async">`;
    const c = cuts[p.img];
    if (held && (!held.dataset.cut || !/^data:image\/(?:webp|png|jpeg);base64,/i.test(c?.src))) return '';
    const kind = c ? (c.photo ? ' is-photo' : ' is-cut') : ' is-raw';
    return `<img class="${cls}${kind}" src="${esc(c ? c.src : p.img)}"${c ? ` width="${c.w}" height="${c.h}"` : ''} alt="${esc(`${p.brand} ${p.product}`)}"${lazy ? ' loading="lazy"' : ''} decoding="async" referrerpolicy="no-referrer">`;
  }
  const ready = (async () => {
    // cover.js는 로컬에서만 data-cut을 활성화한다. 그 외에는 사진 묶음도 요청하지 않는다.
    if (held && !held.dataset.cut) return null;
    const [c, b] = await Promise.all([U.json('data/cuts.json').catch(() => ({})), U.json('data/beauty.json').catch(() => null)]);
    cuts = c || {};
    document.querySelectorAll('[data-cut]').forEach(el => {
      const p = b?.products?.find(x => `${x.brand} ${x.product}` === el.dataset.cut);
      if (p) el.innerHTML = img(p, 'st-img', false);
      if (el === held) {
        const hide = () => el.closest('.cover').classList.add('no-shot');
        const image = el.querySelector('img');
        if (!image) hide();
        else image.addEventListener('error', hide, { once: true });
      }
    });
    return b;
  })();
  return { img, ready, has: p => !!cuts[p.img], photo: p => !!cuts[p.img]?.photo };
})();
