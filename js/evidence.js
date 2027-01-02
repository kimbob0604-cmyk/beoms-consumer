// 탭 머리의 핵심 숫자(.stage)와 화면 맨 아래 자료 기준표(#evidence).
// 숫자는 아래 본문과 같은 자료, 같은 식으로 센다. 값이 하나라도 비면 숫자를 내지 않고 HTML 의 설명 문장을 그대로 둔다.
// 기준일은 자료 파일에 적힌 값만 쓴다. 파일에 없는 날짜는 짐작하지 않고 '자료에 없음'으로 적는다.
window.Evidence = (() => {
  const sum3 = (v, end) => { const x = (v || []).slice(end - 3, end); return end >= 3 && x.length === 3 && x.every(n => n != null) ? x[0] + x[1] + x[2] : null; };
  const share = (e, end) => { const a = sum3(e.kr, end), b = sum3(e.ext, end); return a != null && b ? a / b : null; };
  const pc = v => `${(v * 100).toFixed(1)}%`;
  const ym = v => (/^\d{4}-\d{2}/.test(v || '') ? `${v.slice(0, 4)}년 ${+v.slice(5, 7)}월` : null);
  const day = v => (/^\d{4}-\d{2}-\d{2}/.test(v || '') ? `${+v.slice(5, 7)}/${+v.slice(8, 10)}` : null);
  const qtr = v => (/^\d{4}-?Q\d$/.test(v || '') ? `${v.slice(0, 4)}년 ${v.slice(-1)}분기` : null);
  const max = v => v.filter(Boolean).sort().at(-1) || null;

  // ---------- 탭 머리 숫자. { big, what, sub, basis } 또는 null ----------
  const HEAD = {
    demand({ c }) {
      const e = c?.eu, n = e?.months?.length || 0, now = e ? share(e, n) : null, was = e ? share(e, n - 12) : null;
      return now == null ? null : { big: pc(now), what: 'EU 화장품 수입 가운데 한국산', sub: was == null ? '작년과 비교할 값 없음' : `작년 같은 석 달 ${pc(was)}`, basis: `${e.src || '출처 자료에 없음'}, ${ym(e.last_ym)}까지 최근 3개월` };
    },
    stocks({ c }) {
      const b = c?.nowcast;
      if (!b) return null;
      const on = c.stocks.filter(s => s.nc && s.nc.q === b.q && s.nc.est != null), up = on.filter(s => s.nc.yoy >= 0).length;
      return on.length ? { big: `${up}곳`, what: `추정한 ${on.length}곳 가운데 ${qtr(b.q)} 매출이 늘어나는 회사`, sub: `줄어드는 회사 ${on.length - up}곳. 실적이 아니라 수출로 어림한 값`, basis: `관세청 ${ym(b.last_ym)} 수출까지 반영` } : null;
    },
    calls({ c }) {
      const v = c?.ir || [];
      return v.length ? { big: `${new Set(v.map(x => x.c)).size}곳`, what: '최근 60일에 기업설명회를 공시한 화장품 회사', sub: `공시 ${v.length}건`, basis: `DART, 마지막 공시 ${day(max(v.map(x => x.d)))}` } : null;
    },
    industry({ i }) {
      const v = i?.looks?.items || [], on = v.filter(x => x.trend && !x.trend.quiet && ['뜨는 중', '다시 오름'].includes(x.trend.stage));
      const at = max(v.map(x => x.trend?.at));
      return v.length && at ? { big: `${on.length}가지`, what: `화장법 ${v.length}가지 가운데 한국 검색이 오르는 것`, sub: on.map(x => x.name).join(', ') || '지금은 없음', basis: `네이버 검색, ${day(at)} 받음` } : null;
    },
  };

  const SAME = '기준과 같음';
  // ---------- 자료 기준표. [원천, 자료 기준, 받은 때, 이 화면에서 쓰는 곳] ----------
  const at = (v, word) => (v ? `${U.timeLabel(v)} ${word}` : null);
  const customs = c => c && ['관세청 수출입무역통계', ym(c.last_ym) && `${ym(c.last_ym)} 확정치`, at(c.decomp?.collected, '받음'), '수출액, 전년비'];
  const quotes = (q, c) => (q?._d ? ['주가와 시가총액', q._t ? U.timeLabel(q._t) : day(q._d), SAME, '시가총액, 등락률'] : c && ['주가와 시가총액', day(c.date), SAME, '시가총액, 등락률']);
  const news = n => n && ['뉴스 검색', `최근 ${n.days}일`, at(n.built_at, '받음'), '기사 목록'];
  const cns = c => c?.mom?.cns_date && ['FnGuide 컨센서스', day(c.mom.cns_date), at(c.built_at, '정리'), '영업이익 전망'];
  const ROWS = {
    home: d => [quotes(d.q, d.c), customs(d.c), cns(d.c),
      d.r && ['채널별 판매 순위', `${d.r.channels.length}개 채널, 가장 오래된 것 ${U.timeLabel(d.r.channels.map(x => x.last_success_at).filter(Boolean).sort((a, b) => Date.parse(a) - Date.parse(b))[0])}`, at(d.r.generated_at, '정리'), '채널별 순위'], news(d.n)],
    beauty: d => d.b && [['관세청 수출입무역통계', ym(d.b.demand.last_ym) && `${ym(d.b.demand.last_ym)} 확정치`, at(d.b.built_at, '정리'), '수출액, 품목과 나라별 비중'],
      ['DART 분기보고서', qtr(d.b.q), at(d.b.built_at, '정리'), '매출, 이익률, 재고일수'],
      ['각국 수입 통계', (d.b.demand.share || []).map(x => `${x.n} ${+x.ym.slice(5)}월`).join(', ') || null, at(d.b.built_at, '정리'), '나라별 한국산 비중'],
      ['KOSIS 온라인쇼핑', ym(d.b.demand.online?.prd), at(d.b.built_at, '정리'), '국내 온라인 화장품 거래액'],
      ['KOSIS 해외 직접판매', qtr(d.b.demand.xborder?.prd), at(d.b.built_at, '정리'), '온라인 역직구']],
    export: d => [customs(d.c), d.c?.prelim && ['산업부 수출입 동향', `${ym(d.c.prelim.ym)} 잠정치`, d.c.prelim.released ? `${day(d.c.prelim.released)} 발표` : null, '확정치보다 새 달의 수출']],
    demand: d => [d.c?.eu && ['Eurostat Comext', ym(d.c.eu.last_ym), at(d.c.built_at, '정리'), 'EU 수입, 한국산 비중'],
      d.c?.us && [d.c.us.src, ym(d.c.us.last_ym), at(d.c.built_at, '정리'), '미국 수입, 한국산 비중'],
      d.c?.tour && ['방한 외래객 통계', ym(d.c.tour.last_ym), at(d.c.built_at, '정리'), '나라별 방한 관광객'],
      d.t?.groups?.length && ['구글 트렌드', `${day(max(d.t.groups.map(g => g.labels.at(-1))))} 주까지`, at(max(d.t.groups.map(g => g.at)), '받음'), '해외 검색량']],
    stocks: d => [customs(d.c), quotes(d.q, d.c), cns(d.c), d.s?.rows?.length && ['DART 정기보고서', `${qtr(max(d.s.rows.map(x => x.q)))}까지, 회사마다 다를 수 있음`, at(d.s.built_at, '정리'), '분기 매출, 재무비율']],
    calls: d => [d.c?.ir?.length && ['DART 공시', `최근 60일, 마지막 ${day(max(d.c.ir.map(x => x.d)))}`, at(d.c.built_at, '정리'), '기업설명회 목록'],
      d.w?.reports?.length && ['증권사 산업 리포트', `마지막 ${day(max(d.w.reports.map(x => x.date)))} 발간`, at(d.w.built_at, '정리'), '증권사 위클리'], news(d.n)],
    industry: d => d.i && [['네이버 검색 추이', `${day(max(d.i.looks.items.map(x => x.trend?.labels?.at(-1))))} 주까지`, at(max(d.i.looks.items.map(x => x.trend?.at)), '받음'), '화장법 단계'],
      ['틱톡 태그', `${day(d.i.tiktok?.checked)} 직접 읽음`, SAME, '틱톡 흐름'], ['인스타그램 매거진', `${day(d.i.insta?.read)} 직접 읽음`, SAME, '인스타 매거진'],
      ['매체 새 글(RSS)', `최근 ${d.i.press?.days}일`, at(d.i.press?.at, '받음'), '매체 새 글'], ['공시와 기관 자료', `${day(d.i.primer?.checked)} 확인`, SAME, '산업 읽는 법']],
  };
  // 탭마다 그 화면이 이미 받는 파일만 쓴다 (U.json 은 같은 파일을 다시 받지 않는다)
  const FILES = { home: { c: 'consumer', q: 'quotes', r: 'rankings', n: 'news' }, beauty: { b: 'beauty' }, export: { c: 'consumer' }, demand: { c: 'consumer', t: 'trends' },
    stocks: { c: 'consumer', q: 'quotes', s: 'ratios' }, calls: { c: 'consumer', w: 'weekly', n: 'news' }, industry: { i: 'industry' } };
  return { HEAD, ROWS, FILES };
})();

(() => {
  const box = document.getElementById('evidence');
  if (!box) return;
  const E = window.Evidence, page = box.dataset.page, esc = t => U.esc(String(t));
  const none = '<span class="muted">자료에 없음</span>';
  function head(d) {
    const copy = document.querySelector('.stage-copy'), x = copy && E.HEAD[page]?.(d);
    if (!x) return;
    copy.querySelector('.stage-num')?.remove();
    copy.classList.add('has-num');
    copy.insertAdjacentHTML('beforeend', `<div class="stage-num"><strong>${esc(x.big)}</strong><div><b>${esc(x.what)}</b><span>${esc(x.sub)}</span><small>${esc(x.basis)}</small></div></div>`);
  }
  function table(d) {
    const rows = (E.ROWS[page]?.(d) || []).filter(Boolean);
    box.innerHTML = rows.length ? `<h2>이 화면의 자료</h2><table><thead><tr><th scope="col">원천</th><th scope="col">자료 기준</th><th scope="col">받은 때, 정리한 때</th><th scope="col">쓰는 곳</th></tr></thead>
      <tbody>${rows.map(([s, b, t, u]) => `<tr><th scope="row">${esc(s)}</th><td data-l="기준"><b>${b ? esc(b) : none}</b></td><td>${t ? esc(t) : none}</td><td data-l="쓰는 곳">${esc(u)}</td></tr>`).join('')}</tbody></table>` : '';
  }
  async function draw() {
    const d = {};
    await Promise.all(Object.entries(E.FILES[page]).map(async ([k, f]) => { d[k] = await U.json(`data/${f}.json`).catch(() => null); }));
    for (const f of [head, table]) { try { f(d); } catch (e) { console.error(e); } }      // 한쪽이 실패해도 나머지는 그린다
  }
  // consumer.js 가 있는 탭은 자료를 다 그린 뒤에(화장품만 거른 뒤), 없는 탭은 바로
  document.addEventListener('cs:data', draw);
  if (!Object.values(E.FILES[page]).includes('consumer')) draw();
})();
