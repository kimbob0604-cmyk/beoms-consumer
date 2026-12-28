// 홈. 오늘 가장 크게 움직인 브랜드의 무대(가격표 자리에 주가) → 오늘 달라진 것 → 종목 판정표 → 섹터 순위 → 라인업 → 채널별 순위 → 수출 한 줄 → 소식.
// 자료: data/beauty.json (회사, 단계, 시총, POR, 제품, 5년 주가 자리 px, 다음 분기 컨센서스 cq, 브랜드 연결표 brands), data/consumer.json (컨센서스 변화, 수급, 수출 흐름), data/cuts.json (제품 그림),
//       data/quotes.json (범스보드 공개 시세: 종목 [가격, 등락률%]), data/news.json, data/rankings.json (채널별 순위, ranking_input.py), data/rank_moves.json (지난번 순위와 견준 움직임, rank_history.py),
//       data/signal_check.json (꼬리표 검증, signal_check.py)
// 시세는 30초마다 다시 읽는다. 받는 쪽(범스보드)은 장중 1~2분마다 올린다. 한 화면의 시가총액은 모두 지금 시세로 맞춘 값 하나다.
(() => {
  const EVERY = 30000;
  const SHORT = { '원료/소재': '원료', '용기/부자재': '용기', 'ODM/OEM': 'ODM', '브랜드': '브랜드', '유통/플랫폼': '유통' };
  const $ = id => document.getElementById(id);
  const esc = t => U.esc(String(t));
  const url = u => (/^https?:\/\//i.test(u || '') ? U.esc(u) : '#');   // 바깥 주소는 http, https 만
  const link = f => Stock.link({ c: f.c, n: f.n });
  const comma = v => Math.round(v).toLocaleString('ko-KR');
  const sign = (v, eps) => (v > eps ? '+' : v < -eps ? '−' : '');
  const pct2 = v => (v == null ? '–' : `${sign(v, 0.004)}${Math.abs(v).toFixed(2)}%`);
  const pct1 = v => (v == null ? '–' : `${sign(v, 0.0005)}${(Math.abs(v) * 100).toFixed(1)}%`);
  const tone = v => (v == null || Math.abs(v) <= 0.004 ? '' : v > 0 ? 'up' : 'down');
  const tone1 = v => (v == null || Math.abs(v) <= 0.0005 ? '' : v > 0 ? 'up' : 'down');

  let data = null, cons = null, quotes = null, news = null, ranks = null, rankMoves = null, proof = null, moved = {}, checked = null, failed = false;
  let picked = null, touched = false, sort = 'mc', board = { key: 'mc', dir: -1, stage: '' };
  const open = new Set(), last = {};

  const quote = c => { const q = quotes?.[c]; return q ? { p: q[0], ch: q[1] } : null; };
  // 시총과 POR 도 지금 주가로. 자료의 시총과 주가는 같은 때의 값이라 비율(주식 수)로 맞춘다
  const cap = f => { const q = quote(f.c); return q && f.mc && f.p ? f.mc * q.p / f.p : f.mc; };
  const por = f => (f.op1 ? cap(f) / f.op1 : f.por);
  const firm = c => data.firms.find(f => f.c === c);
  const keyOf = p => `${p.brand} ${p.product}`;
  const chOf = f => quote(f.c)?.ch;
  const byChange = (a, b) => (chOf(b) ?? -1e9) - (chOf(a) ?? -1e9) || (b.mc ?? 0) - (a.mc ?? 0);
  const byMove = (a, b) => Math.abs(chOf(b) ?? 0) - Math.abs(chOf(a) ?? 0) || (b.mc ?? 0) - (a.mc ?? 0);
  const flash = c => (moved[c] ? ` tick-${moved[c]}` : '');

  // ---------- 시세 상태 ----------
  const kst = () => {
    const p = Object.fromEntries(new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', weekday: 'short', hourCycle: 'h23' }).formatToParts(new Date()).map(x => [x.type, x.value]));
    return { day: `${p.year}-${p.month}-${p.day}`, min: +p.hour * 60 + +p.minute, weekend: p.weekday === 'Sat' || p.weekday === 'Sun' };
  };
  const md = d => `${+d.slice(5, 7)}/${+d.slice(8, 10)}(${'일월화수목금토'[new Date(`${d}T00:00:00Z`).getUTCDay()]})`;
  function status() {
    if (!quotes) return { kind: failed ? 'warn' : 'idle', text: failed ? '시세를 받지 못했습니다. 30초 뒤 다시 받습니다' : '시세를 받는 중' };
    const now = kst(), d = quotes._d, at = String(quotes._t || '').match(/(\d{2}):(\d{2})(?::\d{2})?\s*(?:\+.*)?$/);
    let out;
    if (at && d === now.day && !now.weekend && now.min >= 540 && now.min <= 935) {
      const late = now.min - (+at[1] * 60 + +at[2]);
      out = late <= 6 ? { kind: 'live', text: `장중 ${at[1]}:${at[2]} 시세` } : { kind: 'warn', text: `시세가 ${late}분 늦습니다. ${at[1]}:${at[2]} 기준` };
    } else if (at) out = { kind: 'idle', text: `${md(d)} ${at[1]}:${at[2]} 시세` };
    else out = { kind: 'idle', text: `${md(d)} 종가` };
    if (failed) out = { kind: 'warn', text: `${out.text}. 새 시세를 받지 못했습니다` };
    return out;
  }
  const statusHtml = () => { const s = status(); return `<p class="hm-status ${s.kind}" role="status"><i aria-hidden="true"></i>${esc(s.text)}</p>`; };

  // 바뀐 자리의 숫자만 굴린다. 처음 그리거나 다른 제품으로 바꿀 때는 가만히 있는다
  const shown = {};
  function roll(key, text, up) {
    const old = shown[key];
    shown[key] = text;
    if (old == null || old === text) return text;
    const pad = text.length - old.length;
    return `<span class="sr">${text}</span><span class="roll" aria-hidden="true" style="--roll:${up ? '60%' : '-60%'}">${[...text].map((ch, i) => `<i${ch !== old[i - pad] ? ' class="go"' : ''}>${ch}</i>`).join('')}</span>`;
  }

  // ---------- 제품 무대: 처음에는 오늘 가장 크게 움직인 회사의 제품이 선다 ----------
  const ranked = () => data.products.map((p, i) => ({ p, i, f: firm(p.c) })).sort((a, b) => byMove(a.f, b.f) || a.i - b.i);

  function fact(dt, dd) { return `<div><dt>${dt}</dt><dd>${dd}</dd></div>`; }

  function drawStage(swap) {
    const rows = ranked();
    if (!touched || !picked) picked = keyOf((rows.find(r => !Stage.photo(r.p)) || rows[0]).p);
    const { p, f } = rows.find(r => keyOf(r.p) === picked) || rows[0];
    const q = quote(f.c), hero = $('hero'), lead = !touched && keyOf(rows[0].p) === picked;
    document.documentElement.style.setProperty('--field', p.tone);
    hero.dataset.photo = Stage.photo(p) ? '1' : '';
    if (swap !== false || $('hero-art').dataset.key !== picked) {
      $('hero-art').dataset.key = picked;
      $('hero-art').innerHTML = Stage.img(p, 'hm-img', false);
    }
    $('hero-copy').innerHTML = `<p class="hm-eye">${lead ? '오늘 가장 크게 움직인 곳' : esc(SHORT[f.stage] || f.stage)}</p>
      <h1>${esc(p.brand)}</h1>
      <p class="hm-product">${esc(p.product)}</p>
      <div class="hm-tag${flash(f.c)}"><p class="hm-co">${link(f)}<span>주가</span></p>
        <p class="hm-price">${q ? `<span>${roll(`p${f.c}`, comma(q.p), q.p >= (last[f.c] ?? 0))}<small>원</small></span>` : '<small>시세 없음</small>'}<b class="${tone(q?.ch)}">${pct2(q?.ch)}</b></p>
        <dl>${fact('시가총액', U.eok(cap(f)))}${fact('내년 POR', f.por ? `${por(f).toFixed(1)}배` : '–')}${fact(`${(f.q || data.q).slice(-1)}분기 매출`, pct1(f.yoy))}</dl></div>
      <p class="hm-links"><a href="stocks.html?s=${f.c}&v=table">수출과 매출 보기</a>${p.site ? `<a href="${url(p.site)}" target="_blank" rel="noopener noreferrer">공식몰</a>` : ''}</p>`;
    const bar = $('shades'), left = bar.querySelector('ul')?.scrollLeft || 0, focus = bar.contains(document.activeElement);
    bar.innerHTML = `<ul>${rows.map(r => `<li><button type="button" data-shade="${esc(keyOf(r.p))}" aria-pressed="${keyOf(r.p) === picked}" aria-label="${esc(`${keyOf(r.p)}, ${pct2(chOf(r.f))}`)}">
      <i style="--tone:${r.p.tone}"></i><span>${esc(r.p.brand)}</span><b>${pct2(chOf(r.f))}</b></button></li>`).join('')}</ul>`;
    bar.querySelector('ul').scrollLeft = left;
    if (focus) bar.querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });
    $('hero-status').innerHTML = statusHtml();
  }

  // ---------- 오늘 달라진 것: 가장 큰 하락과 상승, 컨센서스 변화, 수출과 다음 발표 ----------
  const today = () => quotes?._d || kst().day;
  function headline(f) {
    if (!news?.items) return null;
    const day = today(), hit = news.items.filter(x => x.cs.includes(f.c) && x.d.slice(0, 10) === day);
    return { n: hit.length, top: hit[0] };
  }
  // 수출 발표: 산업부 잠정치는 매월 1일, 관세청 확정치는 15일 전후 (collect_motie.py, collect_trade.py)
  function nextRelease() {
    const [y, m, d] = kst().day.split('-').map(Number);
    if (d < 15) return `${m}월 15일쯤 확정치`;
    return `${m === 12 ? 1 : m + 1}월 1일 잠정치`;
  }
  function cell(label, main, sub) { return `<li><p class="bf-k">${label}</p><p class="bf-v">${main}</p><p class="bf-s">${sub}</p></li>`; }
  function drawBrief() {
    const fs = data.firms.filter(f => chOf(f) != null), ups = fs.filter(f => chOf(f) > 0.004).length;
    const lo = fs.slice().sort((a, b) => chOf(a) - chOf(b))[0], hi = fs.slice().sort((a, b) => chOf(b) - chOf(a))[0];
    const said = f => { const h = headline(f); return !h ? '기사를 읽는 중' : h.n ? `<a href="${url(h.top.link)}" target="_blank" rel="noopener noreferrer">${esc(h.top.t)}</a>` : '오늘 수집한 기사 없음'; };
    const out = [];
    if (lo && chOf(lo) < -0.004) out.push(cell('가장 크게 내린 곳', `${link(lo)} <b>${pct2(chOf(lo))}</b>`, said(lo)));
    if (hi && chOf(hi) > 0.004) out.push(cell('가장 크게 오른 곳', `${link(hi)} <b>${pct2(chOf(hi))}</b>`, `${fs.length}곳 중 ${ups}곳 상승. ${said(hi)}`));
    const m = cons?.mom;
    if (m?.rows?.length) {
      const t = m.est_t ?? 0.02, rows = m.rows.filter(r => r.em1 != null && data.firms.some(f => f.c === r.c));
      const up = rows.filter(r => r.em1 >= t), dn = rows.filter(r => r.em1 <= -t), names = a => a.slice(0, 3).map(r => esc(r.n)).join(', ');
      out.push(cell('영업이익 컨센서스 1개월', up.length || dn.length ? `상향 ${up.length}곳, 하향 ${dn.length}곳` : `${rows.length}곳 모두 제자리`,
        `${[up.length ? `상향 ${names(up)}` : '', dn.length ? `하향 ${names(dn)}` : ''].filter(Boolean).join('. ') || `±${Math.round(t * 100)}% 안`}. ${+m.date.slice(5, 7)}/${+m.date.slice(8, 10)} 기준`));
    }
    const d = data.demand;
    out.push(cell('화장품 수출', `<a href="export.html">석 달 <b>${pct1(d.final.yoy)}</b></a>`, `${+d.last_ym.slice(5)}월까지 ${(d.final.usd / 1e8).toFixed(1)}억 달러. 다음 발표 ${nextRelease()}`));
    $('today').innerHTML = out.join('');
  }

  // ---------- 종목 판정표: 값(시총, POR), 기대와의 차이(추정 대 컨센서스, 컨센서스 변화), 주가, 수급, 수출 흐름을 한 줄에 ----------
  const momOf = c => cons?.mom?.rows?.find(r => r.c === c);
  function flowOf(c) {
    const s = cons?.stocks?.find(x => x.c === c), fl = s?.flows?.find(x => x.id === s.main);
    if (!fl) return null;
    if (fl.basis === 'national') return { k: 'none', text: '전국 합계', why: '회사 흐름이 없어 전국 품목 합계를 씁니다' };
    const r = fl.r == null ? null : fl.r.toFixed(2);
    if (fl.ok) return { k: 'ok', text: `맞음 ${r}`, why: `지역 수출과 분기 매출의 상관 ${r}` };
    return { k: fl.r >= 0.3 ? 'weak' : 'off', text: `${fl.r >= 0.3 ? '약함' : '안 맞음'}${r == null ? '' : ` ${r}`}`, why: r == null ? '분기가 모자라 상관을 못 냅니다' : `지역 수출과 분기 매출의 상관 ${r}. 0.6 아래는 매출 추정에 쓰지 않는 편이 낫습니다` };
  }
  const READ = { up: '추정 상향, 주가 상승', lead: '추정 상향, 주가 하락', hold: '추정 하향, 주가 상승', down: '추정 하향, 주가 하락' };
  function reads(f, m) {
    const out = [], ch = chOf(f);
    if (ch != null && Math.abs(ch) >= rule('spike')) out.push([ch > 0 ? '오늘 급등' : '오늘 급락', ch > 0 ? 'hot' : 'cold']);
    if (m && READ[m.k]) out.push([READ[m.k], m.k]);
    if (f.nc?.gap != null && f.nc.mae != null && Math.abs(f.nc.gap) > f.nc.mae) out.push([f.nc.gap > 0 ? '추정이 컨센서스보다 높음' : '추정이 컨센서스보다 낮음', 'gap']);
    const sp = spot(f), cq = f.cq;
    if (sp?.pos != null && (sp.pos >= rule('pos_hi') || sp.pos <= rule('pos_lo'))) out.push([`${span(sp)} ${sp.pos >= rule('pos_hi') ? '고점' : '저점'} 근처`, 'pos', `${span(sp)} 최고 대비 ${pct1(sp.dd)}, 최저 대비 ${pct1(sp.up)}`]);
    if (cq?.op_m1 != null && Math.abs(cq.op_m1) >= rule('cq_move')) out.push([`${+cq.q.slice(5)}분기 컨센서스 ${cq.op_m1 > 0 ? '상향' : '하향'}`, cq.op_m1 > 0 ? 'up' : 'down', `${+cq.q.slice(5)}분기 영업이익 컨센서스가 ${when(cq.from)}보다 ${pct1(cq.op_m1)}`]);
    for (const x of f.flags || []) out.push([x.label, 'flag', x.why]);
    return out;
  }
  const eok = v => (v == null ? '–' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${comma(Math.abs(v))}`);
  // 긴 주가에서 본 지금 자리. 자료의 최저, 최고는 계산에 쓴 마지막 종가를 1로 둔 비율이라 지금 시세의 비율로 다시 맞춘다
  function spot(f) {
    const x = f.px; if (!x || x.pos == null) return null;
    const q = quote(f.c), now = q?.p && x.p ? q.p / x.p : 1, hi = Math.max(x.hi, now), lo = Math.min(x.lo, now);
    return { pos: hi > lo ? (now - lo) / (hi - lo) : null, dd: now / hi - 1, up: now / lo - 1, yrs: x.yrs, full: x.yrs >= 4.5, top: now >= x.hi, hi_d: now >= x.hi ? '오늘' : x.hi_d, lo_d: x.lo_d };
  }
  const span = sp => (sp.full ? '5년' : `${sp.yrs}년`);
  const month = t => `${t.slice(2, 4)}년 ${+t.slice(5, 7)}월`;      // 여러 해에 걸친 날짜는 해를 같이 적는다
  // 꼬리표의 기준은 자료(beauty.json rules, signals.py)에서 받는다. 검증(signal_check.py)과 같은 값이다
  const rule = k => data.rules?.[k] ?? ({ pos_lo: 0.1, pos_hi: 0.9, cq_move: 0.03, spike: 5 })[k];
  const COLS = [
    ['n', '회사', f => f.n, null, 1],
    ['ch', '오늘', f => chOf(f), '지금 시세의 전일 대비'],
    ['mc', '시총', f => cap(f), '지금 시세로 맞춘 시가총액'],
    ['por', '내년 POR', f => (f.por ? por(f) : null), '시가총액 ÷ 내년 영업이익 컨센서스'],
    ['yoy', '분기 매출', f => f.yoy, '최근 분기 매출 전년비'],
    ['cq', '다음 분기 컨센', f => f.cq?.sales_yoy, '다음 분기 매출 컨센서스의 전년비. 아래 작은 글씨는 영업이익 컨센서스의 1개월 변화'],
    ['gap', '추정 대 컨센', f => f.nc?.gap, '수출로 본 이번 분기 매출 추정 ÷ 컨센서스 − 1. 회사별 과거 오차 안이면 차이로 보지 않습니다'],
    ['em1', '컨센 1개월', f => momOf(f.c)?.em1, '내년 영업이익 컨센서스의 1개월 변화'],
    ['r1m', '주가 1개월', f => momOf(f.c)?.r1m, '1개월 수익률'],
    ['pos', '5년 자리', f => spot(f)?.pos, '최근 5년 수정주가의 최저(0%)와 최고(100%) 사이에서 지금 주가가 있는 자리. 상장한 지 5년이 안 된 회사는 상장 뒤 기간'],
    ['flow', '수급 20일', f => { const m = momOf(f.c); return m?.f20 == null ? null : m.f20 + (m.o20 ?? 0); }, '외국인과 기관의 20일 순매수 합, 억원. 수량 × 종가 어림'],
    ['fit', '수출 흐름', f => ({ ok: 3, weak: 2, off: 1, none: 0 })[flowOf(f.c)?.k] ?? -1, '이 회사 지역의 수출이 분기 매출과 같이 움직였는지'],
  ];
  const none = '<span class="muted">–</span>';
  function drawBoard() {
    const col = COLS.find(c => c[0] === board.key), val = col[2];
    const rows = data.firms.filter(f => !board.stage || f.stage === board.stage).sort((a, b) => {
      const x = val(a), y = val(b);
      if (x == null || y == null) return (x == null) - (y == null);
      return (typeof x === 'string' ? x.localeCompare(y, 'ko') : x - y) * board.dir;
    });
    const num = (v, text, cls = '') => `<td class="num">${v == null ? none : `<b class="${cls}">${text}</b>`}</td>`;
    const body = rows.map(f => {
      const m = momOf(f.c), fl = flowOf(f.c), ch = chOf(f), rd = reads(f, m), sp = spot(f), cq = f.cq;
      const rev = cq?.op_m1 != null && Math.abs(cq.op_m1) >= 0.005 ? `<small class="${tone1(cq.op_m1)}">영업이익 ${pct1(cq.op_m1)}</small>` : cq?.op_d ? `<small>영업이익 ${eok(cq.op_d)}억</small>` : '';
      const cqCell = cq ? `<td class="num" title="${+cq.q.slice(5)}분기 컨센서스 매출 ${comma(cq.sales)}억, 영업이익 ${cq.op == null ? '없음' : `${comma(cq.op)}억`}${cq.from ? `. 변화는 ${when(cq.from)} 대비` : ''}">${cq.sales_yoy == null ? none : `<b class="${tone1(cq.sales_yoy)}">${pct1(cq.sales_yoy)}</b>`}${rev}</td>` : `<td class="num">${none}</td>`;
      const posCell = sp?.pos == null ? `<td class="num">${none}</td>`
        : `<td class="num bd-pos" title="${span(sp)} 최고(${sp.hi_d === '오늘' ? '오늘' : month(sp.hi_d)}) 대비 ${pct1(sp.dd)}, 최저(${month(sp.lo_d)}) 대비 ${pct1(sp.up)}"><span class="bd-range" aria-hidden="true"><i style="left:${(sp.pos * 100).toFixed(0)}%"></i></span><b>${Math.round(sp.pos * 100)}%</b>${sp.full ? '' : `<small>${sp.yrs}년</small>`}</td>`;
      return `<tr class="${flash(f.c).trim()}"><th scope="row">${link(f)}<small>${esc(SHORT[f.stage] || f.stage)}</small></th>
        ${num(ch, pct2(ch), tone(ch))}${num(cap(f), U.eok(cap(f)))}${num(f.por || null, f.por ? `${por(f).toFixed(1)}배` : '')}${num(f.yoy, pct1(f.yoy), tone1(f.yoy))}${cqCell}
        ${num(f.nc?.gap, pct1(f.nc?.gap), f.nc && Math.abs(f.nc.gap) > f.nc.mae ? tone1(f.nc.gap) : 'in')}${num(m?.em1, pct1(m?.em1), tone1(m?.em1))}${num(m?.r1m, pct1(m?.r1m), tone1(m?.r1m))}${posCell}
        <td class="num">${m?.f20 == null ? none : `${eok(m.f20)} / ${eok(m.o20)}`}</td>
        <td>${fl ? `<span class="bd-fit ${fl.k}" title="${esc(fl.why)}">${esc(fl.text)}</span>` : none}</td>
        <td class="bd-read">${rd.map(([t, k, why]) => `<span class="bd-tag ${k}"${why ? ` title="${esc(why)}"` : ''}>${esc(t)}</span>`).join('') || none}</td></tr>`;
    }).join('');
    const stages = ['', ...data.nodes.map(n => n.stage)], m = cons?.mom;
    const had = $('board').contains(document.activeElement) ? document.activeElement.dataset : null;
    $('board').innerHTML = `<div class="hm-head"><h2>종목 판정표</h2><div class="hm-sorts" role="group" aria-label="밸류체인 단계">${stages.map(s => `<button type="button" data-stage="${esc(s)}" aria-pressed="${s === board.stage}">${s ? esc(SHORT[s] || s) : `전체 ${data.firms.length}`}</button>`).join('')}</div></div>
      <div class="tbl-wrap"><table class="tbl bd"><thead><tr>${COLS.map(([k, l, , tip, left]) => `<th${left ? '' : ' class="num"'}${board.key === k ? ` aria-sort="${board.dir < 0 ? 'descending' : 'ascending'}"` : ''}><button type="button" data-col="${k}"${tip ? ` title="${esc(tip)}"` : ''}>${l}${board.key === k ? `<i aria-hidden="true">${board.dir < 0 ? '↓' : '↑'}</i>` : ''}</button></th>`).join('')}<th>읽기</th></tr></thead><tbody>${body}</tbody></table></div>
      <p class="hm-note">시가총액과 POR 은 지금 시세로 맞춘 값입니다. 다음 분기 컨센은 증권사 추정 평균의 매출 전년비이고 작은 글씨는 영업이익 추정의 1개월 변화입니다. 추정 대 컨센은 수출로 낸 추정이 있는 회사만, 회사별 과거 오차 안이면 흐리게 적습니다. 5년 자리는 분할과 권리락을 반영한 주가로 잰 최근 5년 최저(0%)와 최고(100%) 사이의 자리입니다. 컨센서스, 주가 1개월, 수급은 ${m ? `${+m.date.slice(5, 7)}/${+m.date.slice(8, 10)}` : '최근'} 기준이고 수급은 외국인 / 기관 순서(억원)입니다. 수출 흐름이 '맞음'인 회사만 지역 수출을 매출의 앞선 신호로 읽습니다. 읽기는 숫자를 말로 옮긴 것이고 매수나 매도 의견이 아닙니다.</p>`;
    if (had?.col) $('board').querySelector(`[data-col="${had.col}"]`)?.focus({ preventScroll: true });
    else if (had && 'stage' in had) $('board').querySelector(`[data-stage="${had.stage}"]`)?.focus({ preventScroll: true });
  }

  // ---------- 꼬리표 검증 (data/signal_check.json, signal_check.py): 꼬리표가 새로 붙은 날 뒤의 주가를 같은 표의 다른 회사 평균과 견준 기록 ----------
  const TERM = { 20: '1개월 뒤', 60: '3개월 뒤', 120: '6개월 뒤' };
  const EDGE = 0.05;      // 동종보다 오른 비율이 기준과 이만큼 넘게 다를 때만 다르다고 적는다
  function drawProof() {
    const p = proof, box = $('proof');
    if (!p?.back?.length || !p.base) { box.innerHTML = ''; return; }
    const hs = p.horizons, far = String(hs[hs.length - 1]);
    const cell = (t, base) => {
      if (!t || t.rel == null) return `<td class="num">${none}<small>${t?.n ? `기간 찬 ${t.n}번` : '아직 없음'}</small></td>`;
      const d = base ? t.hit - base.hit : 0;
      const far = base && Math.abs(d) >= EDGE;      // 색은 견줄 기준과 다른 비율에만 넣는다
      return `<td class="num"><b class="${!base || far ? '' : 'in'}">${pct1(t.med)}</b><small class="${far ? (d > 0 ? 'up' : 'down') : ''}">오른 비율 ${Math.round(t.hit * 100)}%</small></td>`;
    };
    const verdict = t => {
      const b = p.base[far];
      if (!t || t.rel == null) return '아직 모자람';
      const d = t.hit - b.hit;
      return Math.abs(d) < EDGE ? '아무 날과 비슷' : d > 0 ? '아무 날보다 나았음' : '아무 날보다 못했음';
    };
    const row = (label, rule, n, by, base, cls = '') => `<tr class="${cls}"><th scope="row">${esc(label)}<small>${esc(rule)}</small></th><td class="num">${comma(n)}번</td>${hs.map(h => cell(by[h], base && p.base[h])).join('')}<td>${base ? esc(verdict(by[far])) : '견줄 기준'}</td></tr>`;
    const ready = (p.log?.kinds || []).filter(k => hs.some(h => k.by[h]?.rel != null));
    const e = p.est, log = p.log;
    const waiting = (log?.kinds || []).filter(k => !ready.includes(k));
    box.innerHTML = `<div class="hm-head"><h2>꼬리표 검증</h2><p class="mall-sum">${p.from.slice(0, 4)}년부터 ${p.firms}곳</p></div>
      <div class="tbl-wrap"><table class="tbl bd pf"><thead><tr><th>꼬리표</th><th class="num">새로 붙은 횟수</th>${hs.map(h => `<th class="num">${TERM[h] || `${h}거래일 뒤`}</th>`).join('')}<th>${TERM[far] || ''} 기준으로 읽기</th></tr></thead><tbody>
        ${row('아무 날', `꼬리표와 상관없이 회사마다 ${hs[0]}거래일 간격으로 고른 날`, p.base[far].n, p.base, false, 'pf-base')}
        ${p.back.map(b => row(b.label, b.rule, b.n, b.by, true)).join('')}
        ${ready.map(k => row(k.label, `${when(log.start)}부터 남긴 기록`, k.n, k.by, true)).join('')}</tbody></table></div>
      ${e?.mae != null ? `<p class="pf-est"><b>수출로 낸 분기 매출 추정</b> 지난 ${e.mae_n}번의 평균 오차는 ${(e.mae * 100).toFixed(1)}%입니다. 직전 분기 증가율을 그대로 쓴 경우 ${(e.mae_prev * 100).toFixed(1)}%, 수출만 쓴 경우 ${(e.mae_flow * 100).toFixed(1)}%.${e.n ? ` ${e.q.slice(0, 4)}년 ${e.q.slice(5)}분기는 ${e.n}곳 중 ${e.hit}곳이 늘고 줄어드는 방향을 맞혔습니다.` : ''}</p>` : ''}
      <p class="hm-note">큰 숫자는 꼬리표가 새로 붙은 날부터 그 기간 동안 그 회사 주가가 같은 표의 다른 회사 평균보다 얼마나 더 올랐는지의 중앙값이고, 작은 글씨는 평균보다 더 오른 경우의 비율입니다. 몇 곳이 크게 올라 평균을 끌어올리기 때문에 아무 날을 골라도 이 비율은 절반에 못 미칩니다. 그래서 '아무 날' 줄과 견줘 읽습니다(${Math.round(EDGE * 100)}%p 넘게 다를 때만 색을 넣습니다). 지금 상장돼 있는 회사만 세어서 실제보다 좋게 보일 수 있습니다. 지난 일을 센 것이고 매수나 매도 의견이 아닙니다.${waiting.length ? ` 컨센서스 변화, 추정 대 컨센서스, 재무 꼬리표는 과거 기록이 없어 ${when(log.start)}부터 날마다 남기고 있습니다(지금 ${waiting.length}종류). ${p.min_events}번 넘게 모이고 기간이 찬 것부터 이 표에 올라옵니다.` : ''}</p>`;
  }

  // ---------- 섹터 순위: 소속 회사 등락의 시총 가중 평균 ----------
  function sectors() {
    return data.nodes.map((n, i) => {
      const firms = data.firms.filter(f => f.stage === n.stage).sort(byChange);
      let w = 0, s = 0, up = 0;
      for (const f of firms) { const q = quote(f.c); if (q?.ch == null) continue; if (q.ch > 0.004) up++; if (f.mc) { w += f.mc; s += f.mc * q.ch; } }
      return { stage: n.stage, i, firms, up, ch: w ? s / w : null };
    }).sort((a, b) => (b.ch ?? -1e9) - (a.ch ?? -1e9));
  }
  function drawSectors() {
    const box = $('sectors'), active = box.contains(document.activeElement) ? document.activeElement.dataset.open : null;
    box.innerHTML = `<div class="hm-head"><h2>섹터 순위</h2></div>
      <ol class="pal">${sectors().map((s, k) => {
        const all = open.has(s.stage);
        return `<li class="pan-col"><div class="pan p${s.i}"><p><span>${k + 1}위</span>${esc(SHORT[s.stage] || s.stage)}</p><strong>${roll(`s${s.i}`, pct2(s.ch), true)}</strong><small>${s.firms.length}곳 중 ${s.up}곳 상승</small></div>
          <ol class="pan-list${all ? ' open' : ''}">${s.firms.map((f, j) => { const q = quote(f.c); return `<li class="${j >= 3 && !all ? 'cut' : ''}${flash(f.c)}"><span>${link(f)}</span><em>${q ? comma(q.p) : '–'}</em><b class="${tone(q?.ch)}">${pct2(q?.ch)}</b></li>`; }).join('')}</ol>
          ${`<button type="button" class="pan-more${s.firms.length > 3 ? '' : ' few'}" data-open="${esc(s.stage)}" aria-expanded="${all}">${all ? '접기' : `${s.firms.length}곳 모두 보기`}</button>`}</li>`;
      }).join('')}</ol>
      <p class="hm-note">오늘 하루 주가 등락을 시가총액으로 가중한 평균입니다. 용기와 유통은 두 곳뿐이라 한 종목이 순위를 정합니다. 동국제약처럼 화장품이 일부인 회사도 회사 전체 주가로 셉니다.</p>`;
    if (active) box.querySelector(`[data-open="${active}"]`)?.focus({ preventScroll: true });
  }

  // ---------- 라인업: 브랜드로 찾아 들어가는 선반. 숫자는 회사의 것이라 회사 이름 옆에만 붙인다 ----------
  const SORTS = { mc: ['시가총액 순', (a, b) => (cap(b.f) ?? 0) - (cap(a.f) ?? 0)], ch: ['오늘 오른 순', (a, b) => byChange(a.f, b.f)],
    yoy: ['매출이 많이 는 순', (a, b) => (b.f.yoy ?? -9) - (a.f.yoy ?? -9)], por: ['POR 낮은 순', (a, b) => (por(a.f) ?? 999) - (por(b.f) ?? 999)] };
  const metric = f => (sort === 'yoy' ? `${(f.q || data.q).slice(-1)}분기 매출 ${pct1(f.yoy)}` : sort === 'por' ? `내년 POR ${f.por ? `${por(f).toFixed(1)}배` : '–'}` : `시총 ${U.eok(cap(f))}`);
  function drawLine() {
    const rows = data.products.map((p, i) => ({ p, i, f: firm(p.c) })).sort((a, b) => SORTS[sort][1](a, b) || a.i - b.i);
    $('lineup').innerHTML = `<div class="hm-head"><h2>라인업</h2><div class="hm-sorts" role="group" aria-label="라인업 순서">${Object.entries(SORTS).map(([k, [l]]) => `<button type="button" data-sort="${k}" aria-pressed="${k === sort}">${l}</button>`).join('')}</div></div>
      <ul class="line">${rows.map(({ p, f, i }) => `<li class="item" data-n="${i}" style="--tone:${p.tone}"><div class="item-art">${Stage.img(p)}</div>
        <p class="item-brand">${esc(p.brand)}</p><p class="item-name">${esc(p.product)}</p>
        <p class="item-firm">${link(f)}<b data-pct="${f.c}"></b></p><p class="item-metric">${metric(f)}</p></li>`).join('')}</ul>
      <p class="hm-note">제품은 각 브랜드 공식몰의 대표 제품이고 판매 순위가 아닙니다. 등락과 시가총액은 그 브랜드를 가진 회사의 것입니다. 원료, 용기, ODM, 유통처럼 자기 상표 제품 사진이 없는 회사는 상표 없는 용기 그림으로 놓았고 실제 제품이 아닙니다.</p>`;
    paint();
  }
  function paint() {
    document.querySelectorAll('#lineup [data-pct], #malls [data-pct]').forEach(el => { const q = quote(el.dataset.pct); el.textContent = pct2(q?.ch); el.className = tone(q?.ch); });
  }

  // ---------- 채널별 순위 (data/rankings.json): 채널마다 받은 때가 다르다. 오래된 채널은 그렇게 적는다 ----------
  // 순위 줄의 브랜드를 회사로 잇는 표는 자료(beauty.json brands, beauty_brands.json)에 있다. 화면에는 적지 않는다
  function owner(it) {
    const text = `${it.brand || ''} ${it.product_name || ''}`.toLowerCase();
    const hit = (data.brands || []).find(b => b.a.some(a => text.includes(a)));
    return hit ? firm(hit.c) : null;
  }
  const when = t => `${+t.slice(5, 7)}월 ${+t.slice(8, 10)}일${t.length > 10 ? ` ${t.slice(11, 16)}` : ''}`;
  const KIND = { oliveyoung: '한국 인기 순위', hwahae: '급상승 순위, 판매 순위 아님', musinsa: '뷰티 순위', kakao_gift: '선물 순위', amazon_us: '뷰티 전체 순위' };
  function drawMalls() {
    const chans = (ranks?.sections || []).filter(s => s.id !== 'tiktok_content').flatMap(s => s.channels || []).filter(c => c.items?.some(x => x.rank != null));
    if (!chans.length) { $('malls').innerHTML = ''; return; }
    const now = Date.parse(`${kst().day}T23:59:59+09:00`);
    let all = 0, hit = 0;
    const cols = chans.map(c => {
      // 지난번 기록과 견준 움직임(rank_history.py). 같은 날 받은 것끼리만 붙인다
      const mv = rankMoves?.channels?.find(x => x.channel === c.channel && x.prev_day && c.last_success_at?.slice(0, 10) === x.day);
      const was = new Map((mv?.items || []).map(x => [`${x.category}|${x.rank}`, x]));
      const old = c.freshness === 'stale' || !c.last_success_at || now - Date.parse(c.last_success_at) > 3 * 864e5;
      const rows = c.items.filter(x => x.rank != null).slice(0, 10).map(x => {
        const f = owner(x), name = x.brand && !String(x.product_name).toLowerCase().includes(String(x.brand).toLowerCase()) ? `${x.brand} ${x.product_name}` : x.product_name;
        all++; if (f) hit++;
        const h = was.get(`${x.category || ''}|${x.rank}`), d = h?.prev == null ? 0 : h.prev - x.rank;
        const step = !h ? '' : h.new ? '<i class="mv new">새로</i>' : d ? `<i class="mv ${d > 0 ? 'up' : 'down'}" title="지난번 ${h.prev}위">${d > 0 ? '▲' : '▼'}${Math.abs(d)}</i>` : '';
        return `<li${f ? ' class="own"' : ''}><em>${x.rank}</em><p><span>${esc(name)}</span>${f ? `<small>${link(f)}<b data-pct="${f.c}"></b></small>` : ''}</p>${step}</li>`;
      }).join('');
      return `<div class="mall${old ? ' late' : ''}"><h3>${esc(c.label)}</h3><p class="mall-at"><i aria-hidden="true"></i>${old ? '오래됨, ' : ''}${c.last_success_at ? when(c.last_success_at) : '받은 적 없음'}<span>${esc(KIND[c.channel] || '')}${mv ? `, ${when(mv.prev_day)}과 견줌` : ''}</span></p><ol>${rows}</ol></div>`;
    }).join('');
    $('malls').innerHTML = `<div class="hm-head"><h2>채널별 순위</h2><p class="mall-sum">${all}줄 중 상장사 브랜드 <b>${hit}줄</b></p></div>
      <div class="malls">${cols}</div>
      <p class="hm-note">채널이 공개한 순위에서 10위까지입니다. 받은 때는 채널마다 다르고, 사흘 넘게 새로 받지 못한 채널은 오래됨으로 적습니다. 화해는 급상승 순위라 판매 순위와 다릅니다. 오른쪽 화살표는 지난번 받은 날의 순위와 견준 움직임이고, 기록이 이틀 넘게 쌓인 채널에만 붙습니다. 회사 이름이 붙은 줄만 상장사 브랜드이고 값은 오늘 주가 등락입니다.</p>`;
    paint();
  }

  // ---------- 수출 한 줄, 소식 ----------
  function drawExport() {
    const d = data.demand, p = d.prelim;
    $('export-line').innerHTML = `<a href="export.html"><p class="xl-k">수출</p><p>${+d.last_ym.slice(5)}월까지 석 달 동안 화장품 <strong>${(d.final.usd / 1e8).toFixed(1)}억 달러</strong>를 수출했습니다. 1년 전보다 <strong>${pct1(d.final.yoy)}</strong>.</p>
      <span>${p ? `${+p.ym.slice(5)}월 잠정치는 ${pct1(p.yoy)}. ` : ''}나라와 품목별로 보기</span></a>`;
  }
  // 오늘 크게 움직인 회사의 기사를 먼저, 그다음 같은 회사, 같은 낱말의 기사는 가장 새 것 하나만
  function drawNews() {
    if (!news?.items?.length) { $('headlines').innerHTML = ''; return; }
    const seen = new Set(), out = [];
    const hot = new Set(data.firms.filter(f => Math.abs(chOf(f) ?? 0) >= 3).map(f => f.c));
    for (const pass of [x => hot.has(x.cs[0]), () => true]) for (const x of news.items) {
      const k = x.cs[0] || x.ks[0];
      if (seen.has(k) || !pass(x) || out.length === 8) continue;
      seen.add(k);
      out.push(x);
    }
    $('headlines').innerHTML = `<div class="hm-head"><h2>소식</h2><a class="hm-go" href="calls.html">기사와 컨콜 모두 보기</a></div>
      <ul class="heads">${out.map(x => { const f = x.cs[0] && data.firms.find(y => y.c === x.cs[0]), ch = f && chOf(f);
        return `<li><span>${x.cs[0] ? esc(news.names[x.cs[0]] || '') : esc(x.ks[0])}${f && Math.abs(ch ?? 0) >= 3 ? `<b class="${tone(ch)}">${pct2(ch)}</b>` : ''}</span><a href="${url(x.link)}" target="_blank" rel="noopener noreferrer">${esc(x.t)}</a><time>${+x.d.slice(5, 7)}/${+x.d.slice(8, 10)} ${x.d.slice(11, 16)}</time></li>`; }).join('')}</ul>`;
  }

  // ---------- 움직임 ----------
  const busy = id => $(id).matches(':hover, :focus-within');
  function tick() { if (!data) return; drawStage(false); drawBrief(); if (!busy('board')) drawBoard(); drawSectors(); if (sort === 'ch' && !busy('lineup')) drawLine(); else paint(); moved = {}; }
  async function poll() {
    try {
      const r = await fetch(`data/quotes.json?t=${Math.floor(Date.now() / EVERY)}`, { cache: 'no-store' });
      if (!r.ok) throw new Error(r.status);
      const next = await r.json();
      if (quotes && data) for (const f of data.firms) { const a = quotes[f.c]?.[0], b = next[f.c]?.[0]; last[f.c] = a; if (a != null && b != null && a !== b) moved[f.c] = b > a ? 'up' : 'down'; }
      quotes = next; failed = false;
    } catch (e) { failed = true; }
    checked = Date.now();
    tick();
  }

  // 브랜드 넘기기: 견본, 이전과 다음 단추, 손가락으로 밀기. 넘긴 쪽에서 새 제품이 들어온다
  function turn(key) {
    const keys = ranked().map(r => keyOf(r.p)), from = keys.indexOf(picked), to = keys.indexOf(key);
    $('hero-art').style.setProperty('--from', to >= from ? '90px' : '-90px');
    picked = key; touched = true;
    drawStage();
    const b = $('shades').querySelector('[aria-pressed="true"]'), ul = $('shades').querySelector('ul');
    ul.scrollTo({ left: b.parentElement.offsetLeft - ul.clientWidth / 2 + 34, behavior: still() ? 'auto' : 'smooth' });
  }
  const step = d => { const keys = ranked().map(r => keyOf(r.p)); turn(keys[(keys.indexOf(picked) + d + keys.length) % keys.length]); };
  const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  $('shades').addEventListener('click', e => { const b = e.target.closest('[data-shade]'); if (b) turn(b.dataset.shade); });
  $('hero').addEventListener('click', e => { const b = e.target.closest('[data-turn]'); if (b && data) step(+b.dataset.turn); });
  let down = null;
  $('hero').addEventListener('pointerdown', e => { down = e.pointerType === 'mouse' || e.target.closest('.shades, .brief') ? null : { x: e.clientX, y: e.clientY }; });
  $('hero').addEventListener('pointerup', e => {
    if (!down || !data) return;
    const dx = e.clientX - down.x, dy = e.clientY - down.y;
    down = null;
    if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.5) step(dx < 0 ? 1 : -1);
  });
  if (matchMedia('(hover: hover) and (pointer: fine)').matches) {
    const art = $('hero-art');
    $('hero').addEventListener('pointermove', e => {
      if (still()) return;
      art.style.setProperty('--ry', `${((e.clientX / innerWidth - 0.5) * 12).toFixed(1)}deg`);
      art.style.setProperty('--rx', `${((0.5 - e.clientY / 640) * 7).toFixed(1)}deg`);
    });
    $('hero').addEventListener('pointerleave', () => { art.style.setProperty('--ry', '0deg'); art.style.setProperty('--rx', '0deg'); });
  }
  $('shades').addEventListener('keydown', e => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    const li = e.target.closest('li'), to = e.key === 'ArrowRight' ? li?.nextElementSibling : li?.previousElementSibling;
    if (to) { e.preventDefault(); to.querySelector('button').click(); }
  });
  $('board').addEventListener('click', e => {
    const c = e.target.closest('[data-col]'), s = e.target.closest('[data-stage]');
    if (c) { const k = c.dataset.col; board = { ...board, key: k, dir: board.key === k ? -board.dir : k === 'n' ? 1 : -1 }; drawBoard(); }
    else if (s) { board = { ...board, stage: s.dataset.stage }; drawBoard(); }
  });
  $('sectors').addEventListener('click', e => { const b = e.target.closest('[data-open]'); if (b) { const s = b.dataset.open; open.has(s) ? open.delete(s) : open.add(s); drawSectors(); } });
  $('lineup').addEventListener('click', e => { const b = e.target.closest('[data-sort]'); if (!b) return;
    sort = b.dataset.sort;
    const draw = () => { drawLine(); document.querySelector(`[data-sort="${sort}"]`).focus({ preventScroll: true }); };
    // 순서를 바꾸면 제품이 새 자리로 움직인다
    if (!document.startViewTransition || still()) return draw();
    const names = on => document.querySelectorAll('.line .item').forEach(el => { el.style.viewTransitionName = on ? `item-${el.dataset.n}` : ''; });
    names(true);
    document.startViewTransition(() => { draw(); names(true); }).finished.finally(() => names(false));
  });

  async function boot() {
    const [b] = await Promise.all([Stage.ready, U.json('data/quotes.json').then(q => { quotes = q; }).catch(() => { failed = true; })]);
    if (!b) { $('hero-copy').innerHTML = '<h1>화장품</h1><p class="hm-product">자료를 불러오지 못했습니다. 새로고침해 주세요.</p>'; return; }
    data = b;
    drawStage(); drawBrief(); drawBoard(); drawSectors(); drawLine(); drawExport();
    $('hero').dataset.ready = '1';
    cons = await U.json('data/consumer.json').catch(() => null);    // 컨센서스 변화, 수급, 수출 흐름. 어느 종목이 화장품인지도 여기서 정해진다
    drawBrief(); drawBoard();
    [ranks, rankMoves, proof] = await Promise.all([U.json('data/rankings.json').catch(() => null), U.json('data/rank_moves.json').catch(() => null), U.json('data/signal_check.json').catch(() => null)]);
    drawMalls(); drawProof();
    news = await U.json('data/news.json').catch(() => null);
    drawBrief(); drawNews();
    setInterval(() => { if (!document.hidden) poll(); }, EVERY);
    document.addEventListener('visibilitychange', () => { if (!document.hidden && Date.now() - (checked || 0) > EVERY) poll(); });
    poll();
  }
  boot();
})();
