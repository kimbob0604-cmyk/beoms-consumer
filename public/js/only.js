// 이 사이트는 화장품만 싣는다 (2026-12-14). 자료 파일은 텔레그램 봇도 같이 쓰므로 그대로 두고, 읽어 온 뒤 화장품이 아닌 것을 걷어 낸다.
// util.js 다음, 다른 화면 스크립트보다 먼저 읽는다. 시세는 util.js 가 같은 객체에 덧입히므로 새로 만들지 않고 그 자리에서 거른다.
(() => {
  const SEC = '화장품';
  const BEAUTY = /화장품|뷰티|코스메틱|스킨케어|메이크업|색조|선크림|앰플|마데카|센텔리안|올리브영/;
  // 화장품이 일부인 회사: 기사 제목에 화장품 낱말이 있을 때만 싣는다
  const MIXED = new Set(['086450']);
  const codes = new Set();

  const median = v => { const a = v.slice().sort((x, y) => x - y); return a.length % 2 ? a[(a.length - 1) / 2] : (a[a.length / 2 - 1] + a[a.length / 2]) / 2; };
  // '지난 분기 되맞춤' 성적을 화면에 남은 회사로 다시 센다
  function backtest(d) {
    const b = d.nowcast?.back;
    if (!b) return;
    const rows = d.stocks.filter(s => s.nc?.q === d.nowcast.q).flatMap(s => s.nc.past.filter(h => h.q === b.q));
    if (!rows.length) { d.nowcast.back = null; return; }
    d.nowcast.back = { ...b, n: rows.length, hit: rows.filter(h => (h.yoy >= 0) === (h.act_yoy >= 0)).length, mae: median(rows.map(h => Math.abs((1 + h.yoy) / (1 + h.act_yoy) - 1))) };
  }

  const CLEAN = {
    'consumer.json': d => {
      d.chains = { [SEC]: d.chains[SEC] };
      d.stocks = d.stocks.filter(s => s.sector === SEC);
      d.stocks.forEach(s => codes.add(s.c));
      const groups = new Map(d.groups.map(g => [g.id, g.sector]));
      d.groups = d.groups.filter(g => g.sector === SEC);
      d.surge = d.surge.filter(x => groups.get(x.g) === SEC);
      d.surge.forEach(x => { x.stocks = x.stocks.filter(n => d.stocks.some(s => s.n === n)); });
      d.ir = d.ir.filter(x => codes.has(x.c));
      if (d.prelim?.groups) d.prelim.groups = d.prelim.groups.filter(g => g.sector === SEC);
      if (d.decomp?.panels) d.decomp.panels = d.decomp.panels.filter(p => p.sector === SEC);
      if (d.mom?.rows) d.mom.rows = d.mom.rows.filter(r => r.sec === SEC);
      d.watch = null;
      d.med = null;
      backtest(d);
    },
    'news.json': d => {
      d.items = d.items.filter(x => {
        if (!x.sec.includes(SEC)) return false;
        x.ks = x.ks.filter(k => k !== '의료관광');
        if (codes.size) x.cs = x.cs.filter(c => codes.has(c));
        if (!BEAUTY.test(x.t)) x.cs = x.cs.filter(c => !MIXED.has(c));
        return x.cs.length || x.ks.length;
      });
    },
    'ratios.json': d => { d.rows = d.rows.filter(r => r.sector === SEC); },
    'trends.json': d => { d.groups = d.groups.filter(g => /뷰티|화장품/.test(g.label)); },
    'naver_trends.json': d => { d.groups = d.groups.filter(g => /뷰티|화장품/.test(g.label)); },
  };

  const done = new WeakSet();
  const clean = (url, d) => {
    const f = CLEAN[url.split('?')[0].replace(/^data\//, '')];
    if (f && d && !done.has(d)) { done.add(d); f(d); }
    return d;
  };
  for (const k of ['json', 'fresh']) {
    const read = U[k].bind(U);
    U[k] = async url => clean(url, await read(url));
  }
})();
