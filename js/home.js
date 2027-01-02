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
  // 부호는 반올림한 뒤의 값으로 정한다 (−0.05%가 부호 없이 0.1%로 적히지 않게)
  const pct0 = v => { if (v == null) return '–'; const r = Math.round(v * 100); return `${r > 0 ? '+' : r < 0 ? '−' : ''}${Math.abs(r)}%`; };
  const pct1 = v => { if (v == null) return '–'; const r = Math.round(v * 1000) / 10; return `${r > 0 ? '+' : r < 0 ? '−' : ''}${Math.abs(r).toFixed(1)}%`; };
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
    const day = today(), mine = news.items.filter(x => x.cs.includes(f.c)).sort((a, b) => (a.d < b.d ? 1 : -1));
    const hit = mine.filter(x => x.d.slice(0, 10) === day), old = mine[0];
    const near = old && (new Date(day) - new Date(old.d.slice(0, 10))) / 864e5 <= 3;
    return { n: hit.length, top: hit[0] || (near ? old : null), past: !hit.length && near ? old.d.slice(5, 10).replace('-', '/') : null };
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
    const said = f => { const h = headline(f); return !h ? '기사를 읽는 중' : h.top ? `${h.past ? `${h.past.replace(/^0/, '')} ` : ''}<a href="${url(h.top.link)}" target="_blank" rel="noopener noreferrer">${esc(h.top.t)}</a>` : '이 회사 기사는 최근 사흘 동안 없음'; };
    const out = [];
    if (lo && chOf(lo) < -0.004) out.push(cell('가장 크게 내린 곳', `${link(lo)} <b>${pct2(chOf(lo))}</b>`, said(lo)));
    if (hi && chOf(hi) > 0.004) out.push(cell('가장 크게 오른 곳', `${link(hi)} <b>${pct2(chOf(hi))}</b>`, `${fs.length}곳 중 ${ups}곳 상승. ${said(hi)}`));
    const m = cons?.mom;
    if (m?.rows?.length) {
      const t = m.est_t ?? 0.02, rows = m.rows.filter(r => r.em1 != null && data.firms.some(f => f.c === r.c));
      const up = rows.filter(r => r.em1 >= t), dn = rows.filter(r => r.em1 <= -t), names = a => a.slice(0, 3).map(r => esc(r.n)).join(', ');
      // 분기 컨센서스(cq)와 연간 컨센서스(mom)는 따로 움직인다. 분기 하향이 연간 요약에 묻히지 않게 둘 다 적는다
      const cqs = data.firms.filter(f => f.cq?.op_m1 != null), mv = rule('cq_move');
      const qUp = cqs.filter(f => f.cq.op_m1 >= mv).sort((a, b) => b.cq.op_m1 - a.cq.op_m1), qDn = cqs.filter(f => f.cq.op_m1 <= -mv).sort((a, b) => a.cq.op_m1 - b.cq.op_m1);
      const qn = cqs.length ? `${+cqs[0].cq.q.slice(5)}분기` : '', withPct = a => a.slice(0, 3).map(f => `${esc(f.n)} ${pct1(f.cq.op_m1)}`).join(', ');
      const yr = a => a.slice(0, 3).map(r => `${esc(r.n)}${r.fy ? ` ${String(r.fy).slice(2)}E` : ''}`).join(', ');
      const quarter = cqs.length ? `${qn} ${[qUp.length ? `상향 ${withPct(qUp)}` : '', qDn.length ? `하향 ${withPct(qDn)}` : ''].filter(Boolean).join('. ') || '움직인 곳 없음'}` : '';
      const annual = `연간 ${[up.length ? `상향 ${yr(up)}` : '', dn.length ? `하향 ${yr(dn)}` : ''].filter(Boolean).join('. ') || `±${Math.round(t * 100)}% 안`}`;
      out.push(cell('영업이익 컨센서스 1개월', cqs.length ? `${qn} 상향 ${qUp.length}곳, 하향 ${qDn.length}곳` : `연간 상향 ${up.length}곳, 하향 ${dn.length}곳`,
        `${[quarter, annual].filter(Boolean).join('. ')}. ${+m.date.slice(5, 7)}/${+m.date.slice(8, 10)} 기준`));
    }
    // 수출로 낸 매출 추정이 지난달 기록에서 얼마나 바뀌었나 (nowcast.db 에 달마다 남긴 값)
    const moved = (cons?.stocks || []).filter(x => x.sector === '화장품' && x.nc?.rev && Math.abs(x.nc.rev.chg) >= (cons.nowcast?.rev_min ?? 0.02)).sort((a, b) => Math.abs(b.nc.rev.chg) - Math.abs(a.nc.rev.chg));
    if (moved.length) {
      const say = a => a.slice(0, 3).map(x => `${esc(x.n)} ${pct1(x.nc.rev.chg)}`).join(', ');
      const upM = moved.filter(x => x.nc.rev.chg > 0), dnM = moved.filter(x => x.nc.rev.chg < 0);
      out.push(cell('수출로 본 매출 추정, 지난달 대비', `<a href="stocks.html">상향 ${upM.length}곳, 하향 ${dnM.length}곳</a>`,
        `${[upM.length ? `상향 ${say(upM)}` : '', dnM.length ? `하향 ${say(dnM)}` : ''].filter(Boolean).join('. ')}. ${+cons.nowcast.last_ym.slice(5)}월 수출 반영`));
    }
    const d = data.demand;
    out.push(cell('화장품 수출', `<a href="export.html">석 달 <b>${pct1(d.final.yoy)}</b></a>`, `${d.final.krw_yoy != null ? `원화로는 ${pct1(d.final.krw_yoy)}. ` : ''}${d.final.pace?.q3 != null ? `직전 석 달보다 ${pct1(d.final.pace.q3)}, 전월보다 ${pct1(d.final.pace.mom)}. ` : ''}${+d.last_ym.slice(5)}월까지 ${(d.final.usd / 1e8).toFixed(1)}억 달러. 다음 발표 ${nextRelease()}`));
    $('today').innerHTML = out.join('');
  }

  // ---------- 종목 판정표: 값(시총, POR), 기대와의 차이(추정 대 컨센서스, 컨센서스 변화), 주가, 수급, 수출 흐름을 한 줄에 ----------
  const momOf = c => cons?.mom?.rows?.find(r => r.c === c);
  // 수출 연동 판정은 종목 탭(consumer.js FIT)과 같은 이름을 쓴다. 판정과 이유는 build_consumer.py 가 낸 fit 그대로
  const FIT = { ok: ['수출 연동', 'ok'], loose: ['따로 논다', 'off'], mixed: ['지역 혼합', 'off'], short: ['판정 보류', 'weak'], small: ['수출 작음', 'weak'], none: ['업황만', 'none'] };
  function flowOf(c) {
    const fit = cons?.stocks?.find(x => x.c === c)?.fit, t = fit && FIT[fit.k];
    return t ? { k: t[1], text: t[0], why: fit.why || '', rank: ({ ok: 3, weak: 2, off: 1, none: 0 })[t[1]] } : null;
  }
  const READ = { up: '추정 상향, 주가 상승', lead: '추정 상향, 주가 하락', hold: '추정 하향, 주가 상승', down: '추정 하향, 주가 하락' };
  function reads(f, m) {
    const out = [], ch = chOf(f);
    if (ch != null && Math.abs(ch) >= rule('spike')) out.push([ch > 0 ? '오늘 급등' : '오늘 급락', ch > 0 ? 'hot' : 'cold']);
    if (m && READ[m.k]) out.push([READ[m.k], m.k]);
    if (f.nc?.gap != null && f.nc.mae != null && Math.abs(f.nc.gap) > f.nc.mae) out.push([f.nc.gap > 0 ? '추정이 컨센서스보다 높음' : '추정이 컨센서스보다 낮음', 'gap']);
    const sp = spot(f), cq = f.cq;
    if (sp?.pos != null && (sp.pos >= rule('pos_hi') || sp.pos <= rule('pos_lo'))) out.push([`${span(sp)} ${sp.pos >= rule('pos_hi') ? '고점' : '저점'} 근처`, 'pos', `${span(sp)} 최고 대비 ${pct1(sp.dd)}, 최저 대비 ${pct1(sp.up)}`]);
    const bd = f.band;
    if (bd?.pos != null && !(bd.loss >= 0.5) && (bd.pos >= rule('band_hi') || bd.pos <= rule('band_lo'))) out.push([`POR ${bd.yrs >= 4.5 ? '5년' : `${bd.yrs}년`} ${bd.pos >= rule('band_hi') ? '높은 쪽' : '낮은 쪽'}`, 'pos', `최근 네 분기 영업이익 기준 ${bd.now}배. ${bd.yrs >= 4.5 ? '5년' : `${bd.yrs}년`} 동안 이보다 낮았던 날이 ${Math.round(bd.pos * 100)}%, 중앙값 ${bd.med}배`]);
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
  const rule = k => data?.rules?.[k] ?? ({ pos_lo: 0.1, pos_hi: 0.9, cq_move: 0.03, spike: 5, band_lo: 0.1, band_hi: 0.9, beat: 0.05, cool: 0.05 })[k];
  const COLS = [
    ['n', '회사', f => f.n, null, 1],
    ['ch', '오늘', f => chOf(f), '지금 시세의 전일 대비'],
    ['mc', '시총', f => cap(f), '지금 시세로 맞춘 시가총액'],
    ['por', 'POR<small>컨센 이익 증가</small>', f => (f.por ? por(f) : null), '시가총액 ÷ 영업이익 컨센서스. 작은 글씨는 그 이익의 회계연도와, 그 컨센서스가 이미 나온 최근 네 분기 실적보다 얼마나 큰지(컨센서스가 전제한 이익 증가)'],
    ['band', 'POR 5년 범위<small>지금 / 중앙</small>', f => f.band?.pos, '이미 나온 최근 네 분기 영업이익으로 잰 POR 이 자기 5년 범위에서 어디쯤인지(그보다 낮았던 날의 비율). 줄의 양 끝은 범위의 아래 10%와 위 10%. 작은 글씨는 지금 배수와 5년 중앙값'],
    ['pos', '주가 5년 자리<small>1개월</small>', f => spot(f)?.pos, '최근 5년 수정주가의 최저(0%)와 최고(100%) 사이에서 지금 주가가 있는 자리. 상장한 지 5년이 안 된 회사는 상장 뒤 기간. 작은 글씨는 1개월 수익률'],
    ['yoy', '분기 매출<small>전년 / 전분기</small>', f => f.yoy, `최근 분기 매출의 전년비. 작은 글씨는 전분기 대비이고, 작년 같은 분기의 전분기 대비보다 ${Math.round(rule('cool') * 100)}%p 넘게 낮으면 주황으로 적습니다(전년비는 높아도 분기 사이에는 식는 중). 올려 두면 최근 네 분기의 전년비 흐름과, 회사 지역 수출이 있으면 그 전월 대비(MoM)와 직전 석 달 대비`],
    ['cq', '다음 분기 컨센<small>매출 / 영업이익</small>', f => f.cq?.sales_yoy, '다음 분기 매출 컨센서스의 전년비. 작은 글씨는 영업이익 컨센서스의 전년비'],
    ['rev', '컨센 1개월<small>분기 / 연간</small>', f => f.cq?.op_m1 ?? momOf(f.c)?.em1, '다음 분기 영업이익 컨센서스의 1개월 변화. 작은 글씨는 연간 영업이익 컨센서스의 1개월 변화와 그 회계연도'],
    ['gap', '추정 대 컨센<small>수출 무게</small>', f => f.nc?.gap, '수출로 본 이번 분기 매출 추정 ÷ 컨센서스 − 1. 회사별 과거 오차 안이면 차이로 보지 않습니다. 작은 글씨는 수출 연동 판정과, 수출이 추정에 실제로 들어간 무게'],
    ['sp', '상회 / 하회<small>센 기간</small>', f => (f.sp ? (f.sp.beat - f.sp.miss) / f.sp.n : null), `컨센서스가 있던 최근 발표(많아야 8번)에서 영업이익이 그때 컨센서스를 ${Math.round(rule('beat') * 100)}% 넘게 웃돈 횟수와 밑돈 횟수. 공시된 연결 실적과 맞는 발표만 셉니다. 작은 글씨는 센 분기의 처음과 끝`],
    ['flow', '수급 20일<small>외국인 / 기관</small>', f => { const m = momOf(f.c); return m?.f20 == null ? null : m.f20 + (m.o20 ?? 0); }, '외국인과 기관의 20일 순매수 합, 억원. 수량 × 종가 어림'],
  ];
  const none = '<span class="muted">–</span>';
  // 월별 값의 걸음(consumer.py pace): 전년비가 지금의 절반을 넘은 채 이어진 첫 달
  const sinceText = (p, last) => {
    if (!p || p.streak == null) return '';
    if (p.open === 'zero') return '1년 전에는 거의 없던 흐름';
    if (!p.since) return '';
    if (p.open === 'short') return `${p.streak}개월 넘게`;
    if (p.streak > 36) return '3년 넘게';
    return `${p.since.slice(0, 4) === last.slice(0, 4) ? '' : `${p.since.slice(2, 4)}년 `}${+p.since.slice(5)}월부터 ${p.streak}개월째`;
  };
  function drawBoard() {
    const col = COLS.find(c => c[0] === board.key), val = col[2];
    const rows = data.firms.filter(f => !board.stage || f.stage === board.stage).sort((a, b) => {
      const x = val(a), y = val(b);
      if (x == null || y == null) return (x == null) - (y == null);
      return (typeof x === 'string' ? x.localeCompare(y, 'ko') : x - y) * board.dir;
    });
    const num = (v, text, cls = '') => `<td class="num">${v == null ? none : `<b class="${cls}">${text}</b>`}</td>`;
    const sub = (t, cls = '', tip = '') => (t ? `<small${cls ? ` class="${cls}"` : ''}${tip ? ` title="${esc(tip)}"` : ''}>${t}</small>` : '');
    const qq = q => `${q.slice(2, 4)}Q${q.slice(5)}`, newest = data.firms.reduce((a, f) => (f.sp?.to > a ? f.sp.to : a), '');
    const bar = x => `<span class="bd-range" aria-hidden="true"><i style="left:${(Math.max(0, Math.min(1, x)) * 100).toFixed(0)}%"></i></span>`;
    const body = rows.map(f => {
      const m = momOf(f.c), fl = flowOf(f.c), ch = chOf(f), rd = reads(f, m), sp = spot(f), cq = f.cq, bd = f.band, nc = f.nc, rec = f.sp;
      const fy = f.fy1 ? `${String(f.fy1).slice(2)}E` : '';
      const porCell = f.por ? `<td class="num" title="${f.fy1 || '내년'}년 영업이익 컨센서스 ${comma(Math.round(f.op1))}억 기준${f.g1 != null ? `. 최근 네 분기 실적 ${comma(Math.round(bd.op))}억보다 ${pct1(f.g1)}` : ''}"><b>${por(f).toFixed(1)}배</b>${sub([fy, f.g1 != null ? pct0(f.g1) : ''].filter(Boolean).join(' '))}</td>` : `<td class="num">${none}</td>`;
      const bandCell = !bd ? `<td class="num">${none}${sub('기록 짧음')}</td>`
        : bd.now == null ? `<td class="num"><b class="in">영업손실</b>${sub(`– / ${bd.med.toFixed(1)}배`)}</td>`
        : `<td class="num bd-pos" title="${bd.q.slice(2, 4)}년 ${bd.q.slice(5)}분기까지 네 분기 영업이익 ${comma(Math.round(bd.op))}억 기준. ${bd.yrs >= 4.5 ? '5년' : `${bd.yrs}년`} 범위 ${bd.lo.toFixed(1)}~${bd.hi.toFixed(1)}배(아래 10%~위 10%)${bd.loss ? `, 영업손실이라 뺀 날 ${Math.round(bd.loss * 100)}%` : ''}">${bar(bd.pos)}<b>${Math.round(bd.pos * 100)}%</b>${sub(`${bd.now.toFixed(1)} / ${bd.med.toFixed(1)}배`)}</td>`;
      const posCell = sp?.pos == null ? `<td class="num">${none}</td>`
        : `<td class="num bd-pos" title="${span(sp)} 최고(${sp.hi_d === '오늘' ? '오늘' : month(sp.hi_d)}) 대비 ${pct1(sp.dd)}, 최저(${month(sp.lo_d)}) 대비 ${pct1(sp.up)}">${bar(sp.pos)}<b>${Math.round(sp.pos * 100)}%</b>${sub([sp.full ? '' : `${sp.yrs}년`, m?.r1m != null ? pct0(m.r1m) : ''].filter(Boolean).join(', '), m?.r1m != null ? tone1(m.r1m) : '')}</td>`;
      const opY = cq?.op_yoy != null ? (Math.abs(cq.op_yoy) > 3 ? `${comma(Math.round(cq.op_ly))}억→${comma(Math.round(cq.op))}억` : pct0(cq.op_yoy)) :      // 작년 값이 아주 작으면 %가 뜻이 없어 값을 그대로 적는다
        cq?.op != null && cq.op_ly != null ? (cq.op > 0 && cq.op_ly <= 0 ? '흑자 전환' : cq.op <= 0 ? '영업손실' : '') : '';
      const cqCell = cq ? `<td class="num" title="${+cq.q.slice(5)}분기 컨센서스 매출 ${comma(cq.sales)}억, 영업이익 ${cq.op == null ? '없음' : `${comma(cq.op)}억`}${cq.op_ly != null ? `(작년 같은 분기 ${comma(cq.op_ly)}억)` : ''}">${cq.sales_yoy == null ? none : `<b class="${tone1(cq.sales_yoy)}">${pct1(cq.sales_yoy)}</b>`}${sub(opY)}</td>` : `<td class="num">${none}</td>`;
      const runTxt = (f.run || []).filter(r => r[1] != null).map(([q, v]) => `${qq(q)} ${pct0(v)}`).join(' → ');
      const cooling = f.qoq != null && f.qoq_ly != null && f.qoq - f.qoq_ly <= -rule('cool');
      const st = cons?.stocks?.find(x => x.c === f.c), mf = st?.flows?.find(x => x.id === st.main), fp = mf?.kind === 'sigungu' ? mf.pace : null;      // 회사 지역 수출 흐름(월별)의 걸음
      const flowTxt = fp ? ` 회사 지역 수출(${+cons.last_ym.slice(5)}월까지): 전월 대비 ${pct1(fp.mom)}, 직전 석 달 대비 ${pct1(fp.q3)}, 석 달 전년비 ${pct1(mf.yoy3)}.` : '';
      const yoyCell = f.yoy == null ? `<td class="num">${none}</td>`
        : `<td class="num" title="${runTxt ? `전년비 흐름 ${runTxt}. ` : ''}${f.qoq != null ? `전분기 대비 ${pct1(f.qoq)}${f.qoq_ly != null ? `, 작년 같은 분기에는 ${pct1(f.qoq_ly)}` : ''}.` : ''}${flowTxt}"><b class="${tone1(f.yoy)}">${pct1(f.yoy)}</b>${sub(f.qoq != null ? pct0(f.qoq) : '', cooling ? 'warn' : '')}</td>`;
      const yearRev = m?.em1 != null ? `${m.fy ? `${String(m.fy).slice(2)}E ` : ''}${pct1(m.em1)}` : '';
      const revCell = `<td class="num"${cq?.from ? ` title="${+cq.q.slice(5)}분기 영업이익 컨센서스, ${when(cq.from)} 대비${Math.abs(cq.op_m1 ?? 1) < 0.0005 ? '. 값이 같습니다(의견을 유지한 것인지 새 추정이 없었던 것인지는 이 자료로 가릴 수 없음)' : ''}"` : ''}>${cq?.op_m1 != null ? `<b class="${Math.abs(cq.op_m1) >= 0.005 ? tone1(cq.op_m1) : 'in'}">${Math.abs(cq.op_m1) < 0.0005 ? '그대로' : pct1(cq.op_m1)}</b>` : cq?.op_d ? `<b>${eok(cq.op_d)}억</b>` : none}${sub(yearRev)}</td>`;
      const how = nc ? [nc.w_exp != null ? `${Math.round(nc.w_exp * 100)}%` : fl?.text, nc.out ? '외삽' : ''].filter(Boolean).join(', ') : fl?.text || '';
      const gapCell = `<td class="num"${fl?.why ? ` title="${esc(`${fl.text}. ${fl.why}${nc?.out ? '. 이번 분기 수출 증가율이 직선을 맞춘 기간의 범위 밖(외삽)' : ''}`)}"` : ''}>${nc?.gap != null ? `<b class="${Math.abs(nc.gap) > nc.mae ? tone1(nc.gap) : 'in'}">${pct1(nc.gap)}</b>` : none}${sub(how, nc?.out || (nc && nc.w_exp < 0.2) ? 'warn' : '')}</td>`;
      const spCell = rec ? `<td class="num" title="${rec.n}번 발표${(rec.to || '') < newest ? `, ${qq(rec.to)} 뒤로는 컨센서스가 없어 세지 못함` : ''}${rec.skip ? `, 공시된 연결 실적과 맞지 않아 뺀 발표 ${rec.skip}번` : ''}. 최근: ${rec.last.map(([q, g]) => `${q.slice(2, 4)}년 ${q.slice(5)}분기 ${g == null ? '컨센서스가 적자' : pct1(g)}`).join(', ')}"><b>${rec.beat} / ${rec.miss}</b>${sub(`${qq(rec.from)}~${qq(rec.to || rec.last.at(-1)[0])}`, (rec.to || '') < newest ? 'warn' : '')}</td>` : `<td class="num">${none}</td>`;
      return `<tr class="${flash(f.c).trim()}"><th scope="row">${link(f)}<small>${esc(SHORT[f.stage] || f.stage)}</small></th>
        ${num(ch, pct2(ch), tone(ch))}${num(cap(f), U.eok(cap(f)))}${porCell}${bandCell}${posCell}${yoyCell}${cqCell}${revCell}${gapCell}${spCell}
        <td class="num">${m?.f20 == null ? none : `${eok(m.f20)} / ${eok(m.o20)}`}</td>
        <td class="bd-read">${rd.map(([t, k, why]) => `<span class="bd-tag ${k}"${why ? ` title="${esc(why)}"` : ''}>${esc(t)}</span>`).join('') || none}</td></tr>`;
    }).join('');
    const stages = ['', ...data.nodes.map(n => n.stage)], m = cons?.mom;
    const had = $('board').contains(document.activeElement) ? document.activeElement.dataset : null;
    $('board').innerHTML = `<div class="hm-head"><h2>종목 판정표</h2><div class="hm-sorts" role="group" aria-label="밸류체인 단계">${stages.map(s => `<button type="button" data-stage="${esc(s)}" aria-pressed="${s === board.stage}">${s ? esc(SHORT[s] || s) : `전체 ${data.firms.length}`}</button>`).join('')}</div></div>
      <div class="tbl-wrap"><table class="tbl bd"><thead><tr>${COLS.map(([k, l, , tip, left]) => `<th${left ? '' : ' class="num"'}${board.key === k ? ` aria-sort="${board.dir < 0 ? 'descending' : 'ascending'}"` : ''}><button type="button" data-col="${k}"${tip ? ` title="${esc(tip)}"` : ''}>${l}${board.key === k ? `<i aria-hidden="true">${board.dir < 0 ? '↓' : '↑'}</i>` : ''}</button></th>`).join('')}<th>읽기</th></tr></thead><tbody>${body}</tbody></table></div>
      <p class="hm-note">읽기는 숫자를 말로 옮긴 것이고 매수나 매도 의견이 아닙니다. 컨센서스와 수급은 ${m ? `${+m.date.slice(5, 7)}/${+m.date.slice(8, 10)}` : '최근'} 기준, 수급은 외국인 / 기관 순서(억원)입니다.</p>
      <details class="hm-more"><summary>표 읽는 법</summary>
        <p>POR 은 시가총액을 영업이익 컨센서스로 나눈 배수이고 작은 글씨(27E +N%)는 그 컨센서스가 이미 나온 최근 네 분기 실적보다 얼마나 큰지입니다. 배수가 낮아 보여도 이 숫자가 크면 컨센서스가 큰 이익 증가를 전제하고 있다는 뜻입니다. 시장이 그 추정을 덜 믿어 배수가 낮은 것일 수도 있습니다.</p>
        <p>POR 5년 범위는 컨센서스 대신 이미 나온 실적으로 잰 배수가 그 회사의 지난 5년 가운데 어디쯤인지입니다(그보다 낮았던 날의 비율). 주가 5년 자리는 분할과 권리락을 반영한 주가의 최저(0%)와 최고(100%) 사이 자리입니다.</p>
        <p>컨센 1개월은 다음 분기 영업이익 컨센서스의 변화이고 작은 글씨는 연간 컨센서스의 변화입니다. 둘은 따로 움직이며 어긋나면 '연간, 분기 컨센 어긋남' 꼬리표가 붙습니다.</p>
        <p>추정 대 컨센은 수출로 낸 매출 추정이 있는 회사만 적고, 회사별 과거 오차 안이면 흐리게 적습니다. 작은 글씨의 수출 무게가 20% 아래면 사실상 직전 추세를 이은 추정이고, '외삽'은 이번 수출 증가율이 과거에 본 범위 밖이라는 뜻입니다. 수출 연동인 회사만 지역 수출을 실적 발표보다 먼저 나오는 동행 지표로 읽습니다.</p>
        <p>상회 / 하회는 최근 발표에서 영업이익이 그때의 컨센서스를 ${Math.round(rule('beat') * 100)}% 넘게 웃돈 횟수와 밑돈 횟수입니다. 공시된 연결 실적과 맞는 발표만 세고 컨센서스가 없던 분기는 빠집니다. 그래서 작은 글씨에 센 기간을 적고, 마지막 분기가 다른 회사보다 오래된 곳은 색을 달리했습니다.</p></details>`;
    if (had?.col) $('board').querySelector(`[data-col="${had.col}"]`)?.focus({ preventScroll: true });
    else if (had && 'stage' in had) $('board').querySelector(`[data-stage="${had.stage}"]`)?.focus({ preventScroll: true });
  }

  // ---------- 꼬리표 검증 (data/signal_check.json, signal_check.py): 꼬리표가 새로 붙은 날 뒤의 주가를 같은 표의 다른 회사 평균과 견준 기록 ----------
  const TERM = { 20: '1개월 뒤', 60: '3개월 뒤', 120: '6개월 뒤' };
  // 다르다고 적는 기준은 자료(signal_check.py judge)가 정한다: 겹치는 기간을 한 묶음으로 세고, 여러 칸을 한꺼번에 보는 만큼 높게 잡은 z
  // 판단 지도: 실적 기준 POR 의 5년 자리(가로)와 영업이익 컨센서스 1개월 방향(세로)으로 지금 자리를 나눈다 (build_beauty.py stance).
  // 값을 매기는 표가 아니라 어디부터 확인할지 정하는 표다. 네 모서리에만 '확인할 것'을 적는다.
  const CHECKS = {
    'up|lo': ['기대는 오르는데 배수는 낮은 쪽', '상향이 한 분기에 그치는지, 연간과 분기 컨센서스가 어긋나지 않는지'],
    'down|lo': ['기대가 내려가며 배수도 낮아진 쪽', '하향이 멈췄는지, 다음 분기 영업이익이 작년보다 느는지'],
    'up|hi': ['기대가 오르고 배수도 높은 쪽', '컨센서스가 전제한 이익 증가를 실적이 따라가는지'],
    'down|hi': ['기대는 내려가는데 배수는 높은 쪽', '배수가 높은 까닭이 이익이 줄어서(분모)인지'],
    'flat|lo': ['기대는 그대로인데 배수는 낮은 쪽', '컨센서스가 갱신되고 있는지(추정 기관 수), 최근 이익이 한때 커진 것(분모)인지'],
    'flat|hi': ['기대는 그대로인데 배수는 높은 쪽', '높은 배수를 받칠 이익 증가가 컨센서스에 들어 있는지'],
  };
  function drawMap() {
    const box = $('map');
    if (!box || !data?.firms?.some(f => f.stance)) { if (box) box.innerHTML = ''; return; }
    const cols = [['lo', '낮은 쪽'], ['mid', '가운데'], ['hi', '높은 쪽']], lines = [['up', '상향'], ['flat', '그대로'], ['down', '하향']];
    const at = f => (f.stance.exp === 'mixed' ? 'flat' : f.stance.exp);
    const name = f => `<span class="mp-f"><a href="stocks.html?q=${f.c}"${f.band?.pos != null ? ` title="실적 기준 POR ${f.band.now}배, ${f.band.yrs >= 4.5 ? '5년' : `${f.band.yrs}년`} 범위의 ${Math.round(f.band.pos * 100)}% 자리"` : ''}>${esc(f.n)}</a>${f.stance.exp === 'mixed' ? '<small>분기와 연간이 엇갈림</small>' : ''}</span>`;
    const grid = lines.map(([e, el]) => `<tr><th scope="row">${el}</th>${cols.map(([v]) => {
      const here = data.firms.filter(f => f.stance?.val === v && at(f) === e).sort((a, b) => cap(b) - cap(a)), note = CHECKS[`${e}|${v}`];
      return `<td${note ? ' class="edge"' : ''}>${note ? `<p class="mp-say">${note[0]}</p>` : ''}<p class="mp-firms">${here.map(name).join('') || none}</p>${note && here.length ? `<p class="mp-ask">확인할 것: ${note[1]}</p>` : ''}</td>`;
    }).join('')}</tr>`).join('');
    const off = data.firms.filter(f => f.stance && (!f.stance.val || !f.stance.exp));
    const why = {};
    for (const f of off) (why[f.stance.val ? '컨센서스 없음' : f.stance.why] ||= []).push(f.n);
    const cv = data.coverage, r = data.rules || {};
    box.innerHTML = `<div class="hm-head"><h2>판단 지도</h2><p class="mall-sum">${data.firms.length}곳 가운데 자리를 잴 수 있는 ${data.firms.length - off.length}곳</p></div>
      <ol class="mp-three">${(data.answers || []).map(a => `<li><a href="beauty.html#${esc(a.to)}"><span>${esc(a.q)}</span><b>${esc(a.a)}</b></a></li>`).join('')}</ol>
      <div class="tbl-wrap"><table class="mp"><thead><tr><th>영업이익 컨센서스 1개월</th>${cols.map(([, l]) => `<th>POR 5년 범위의 ${l}</th>`).join('')}</tr></thead><tbody>${grid}</tbody></table></div>
      ${off.length ? `<p class="hm-note">자리를 잴 수 없는 곳: ${Object.entries(why).map(([k, ns]) => `${esc(k)} ${ns.length}곳(${ns.map(esc).join(', ')})`).join(', ')}.</p>` : ''}
      <p class="hm-note">지금 자리를 나눈 것이고 매수나 매도 의견이 아닙니다. 아래 꼬리표 검증에서 보듯 배수의 자리만으로 그 뒤 주가가 달랐다는 기록은 없습니다. 그래서 결론 대신 그 자리에서 먼저 확인할 것을 적었습니다.</p>
      <details class="hm-more"><summary>지도 읽는 법과 회사 범위</summary>
        <p>읽는 순서는 위 세 줄(업황), 이 지도(그 회사가 놓인 자리), 판정표(그 회사의 숫자), 종목 탭(실적 추정과 공시)입니다. 가로는 이미 나온 최근 네 분기 영업이익으로 잰 POR 이 그 회사의 5년 범위에서 아래 셋째(${Math.round((r.val_lo ?? 1 / 3) * 100)}% 아래), 위 셋째(${Math.round((r.val_hi ?? 2 / 3) * 100)}% 위) 가운데 어디인지, 세로는 다음 분기와 연간 영업이익 컨센서스가 한 달 동안 ${Math.round((r.exp_move ?? 0.02) * 100)}% 넘게 움직였는지입니다. 둘이 반대로 움직이면 '그대로' 줄에 엇갈림으로 적습니다.</p>
        ${cv ? `<p>회사 범위: ${esc(cv.source)} ${cv.n}종목 가운데 ${cv.hit}곳이 표에 있고 시가총액으로는 ${Math.round(cv.cap_in / cv.cap * 100)}%입니다(${when(cv.asof)} 기준). 업종 분류 밖에서 ${cv.extra.length}곳(${cv.extra.map(esc).join(', ')})을 밸류체인 때문에 더했습니다. 넣는 기준은 공시 업종이 화장품 제조이거나 밸류체인에서 따로 더한 보통주, 시가총액 ${cv.min_cap}억 이상입니다. 우선주와 지주사는 넣지 않습니다.</p>
        <p>표에 없는 업종 종목 ${cv.out.length}곳 가운데 시가총액 ${cv.min_cap}억 이상: ${cv.out.filter(o => o.mc >= cv.min_cap).map(o => `${esc(o.n)} ${U.eok(o.mc)} <span class="muted">${esc(o.why)}</span>`).join(', ')}. 나머지는 시가총액 ${cv.min_cap}억 아래 ${cv.out.filter(o => o.mc && o.mc < cv.min_cap).length}곳, 시세 없음 ${cv.out.filter(o => !o.mc).length}곳입니다.</p>` : ''}</details>`;
  }
  function drawProof() {
    const p = proof, box = $('proof');
    if (!p?.back?.length || !p.base) { box.innerHTML = ''; return; }
    const hs = p.horizons, far = String(hs[hs.length - 1]);
    const cell = (t, base) => {
      if (!t || t.rel == null) return `<td class="num">${none}<small>${t?.n ? `기간 찬 ${t.n}번` : '아직 없음'}</small></td>`;
      const tip = base ? ` title="기간이 찬 ${comma(t.n)}번, 겹치지 않는 묶음 ${comma(t.eff)}개. 아무 날의 오른 비율 ${Math.round(base.hit * 100)}%와 견준 z ${t.z}"` : ` title="기간이 찬 ${comma(t.n)}번"`;
      return `<td class="num"${tip}><b class="${!base || t.sig ? '' : 'in'}">${pct1(t.med)}</b><small class="${t.sig && t.firm !== false ? (t.z > 0 ? 'up' : 'down') : ''}">오른 비율 ${Math.round(t.hit * 100)}%, ${comma(t.n)}번</small></td>`;
    };
    const verdict = by => {
      if (!hs.some(h => by[h]?.rel != null)) return '아직 모자람';
      const seen = hs.filter(h => by[h]?.sig);
      if (!seen.length) return '아무 날과 뚜렷이 다르지 않음';
      return seen.map(h => `${(TERM[h] || `${h}거래일 뒤`).replace(' 뒤', '')}만 ${by[h].z > 0 ? '높았' : '낮았'}${by[h].firm === false ? '지만 경계선' : '음'}`).join(', ');
    };
    const row = (label, rule, n, by, base, cls = '') => `<tr class="${cls}"><th scope="row">${esc(label)}<small>${esc(rule)}</small></th><td class="num">${comma(n)}번</td>${hs.map(h => cell(by[h], base && p.base[h])).join('')}<td>${base ? esc(verdict(by)) : '견줄 기준'}</td></tr>`;
    const ready = (p.log?.kinds || []).filter(k => hs.some(h => k.by[h]?.rel != null));
    const e = p.est, log = p.log;
    const waiting = (log?.kinds || []).filter(k => !ready.includes(k));
    box.innerHTML = `<div class="hm-head"><h2>꼬리표 검증</h2><p class="mall-sum">${p.from.slice(0, 4)}년부터 ${p.firms}곳</p></div>
      <div class="tbl-wrap"><table class="tbl bd pf"><thead><tr><th>꼬리표</th><th class="num">새로 붙은 횟수</th>${hs.map(h => `<th class="num">${TERM[h] || `${h}거래일 뒤`}</th>`).join('')}<th>아무 날과 견주면</th></tr></thead><tbody>
        ${row('아무 날', `꼬리표와 상관없이 회사마다 ${hs[0]}거래일 간격으로 고른 날`, p.base[far].n, p.base, false, 'pf-base')}
        ${p.back.map(b => row(b.label, b.rule, b.n, b.by, true)).join('')}
        ${ready.map(k => row(k.label, `${when(log.start)}부터 남긴 기록`, k.n, k.by, true)).join('')}</tbody></table></div>
      ${e?.mae != null ? `<p class="pf-est"><b>수출로 낸 분기 매출 추정(화장품 ${e.firms}곳)</b> 지난 ${e.mae_n}번의 평균 오차는 ${(e.mae * 100).toFixed(1)}%, 직전 분기 증가율을 그대로 쓴 단순 기준은 ${(e.mae_prev * 100).toFixed(1)}%, 수출만 쓰면 ${(e.mae_flow * 100).toFixed(1)}%입니다. 분기 석 달 수출이 다 들어온 뒤의 오차라 달이 덜 찬 지금은 더 큽니다.${e.n ? ` ${e.q.slice(0, 4)}년 ${e.q.slice(5)}분기에 늘고 줄어드는 방향은 ${e.n}곳 중 ${e.hit}곳을 맞혔고, 직전 분기 방향을 그대로 쓴 단순 기준도 ${e.naive_n}곳 중 ${e.naive}곳을 맞혔습니다.` : ''} 수출이 단순 기준보다 더해 주는 것은 아직 크지 않습니다.</p>` : ''}
      <p class="hm-note">큰 숫자는 꼬리표가 새로 붙은 날부터 그 회사 주가가 같은 표의 다른 회사 평균보다 얼마나 더 올랐는지의 중앙값, 작은 글씨는 평균보다 더 오른 비율과 센 횟수입니다. 지난 일을 센 것이고 매수나 매도 의견이 아닙니다.</p>
      <details class="hm-more"><summary>검증 읽는 법</summary>
        <p>몇 곳이 크게 올라 평균을 끌어올리기 때문에 아무 날을 골라도 '오른 비율'은 절반에 못 미칩니다. 그래서 50%가 아니라 '아무 날' 줄과 견줍니다.</p>
        <p>다르다고 적는 기준은 z ${(p.z_min ?? 3).toFixed(1)} 이상입니다. 한 회사에서 기간이 겹치는 것은 한 묶음으로 세고, 꼬리표 여섯에 기간 셋을 한꺼번에 보기 때문에 한 번 볼 때의 기준(1.96)보다 높게 잡았습니다. 회사들이 같은 때 같이 움직이는 것은 빼지 못해 그래도 실제보다 후한 쪽입니다.</p>
        <p>POR 자리는 그날까지 공시된 실적만 썼습니다(분기 끝 뒤 45일, 사업보고서 90일과 접수일 다음 날 가운데 늦은 날부터). 값 자체는 나중에 정정된 것이 섞여 있을 수 있습니다. 자리 기준을 8%, 12%로 바꾸거나 실적을 쓰는 날을 7일 늦춰도 같은 쪽으로 z ${(p.z_soft ?? 2).toFixed(1)} 을 넘을 때만 '높았음, 낮았음'으로 적고 아니면 '경계선'으로 적습니다. 지금 상장돼 있는 회사만 세어서 실제보다 좋게 보일 수 있습니다.</p>
        ${waiting.length ? `<p>컨센서스 변화, 추정 대 컨센서스, 재무 꼬리표는 과거 기록이 없어 ${when(log.start)}부터 날마다 남기고 있습니다(지금 ${waiting.length}종류). ${p.min_events}번 넘게 모이고 기간이 찬 것부터 이 표에 올라옵니다.</p>` : ''}</details>`;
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
    const rows = data.products.map((p, i) => ({ p, i, f: firm(p.c) })).sort((a, b) => !!a.p.generic - !!b.p.generic || SORTS[sort][1](a, b) || a.i - b.i);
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
    const text = `${it.brand || ''} ${it.product_name || ''}`.toLowerCase().replace(/[’‘`]/g, "'");      // 굽은 따옴표는 곧은 따옴표로 (brands.py clean)
    // '=' 로 시작하는 표기는 낱말로 떨어져 있을 때만 맞는다 (brands.py matches 와 같은 규칙)
    const word = /[\p{L}\p{N}]/u;
    const has = a => {
      if (a[0] !== '=') return text.includes(a);
      const w = a.slice(1);
      for (let at = text.indexOf(w); at >= 0; at = text.indexOf(w, at + 1)) if (!word.test(text[at - 1] || ' ') && !word.test(text[at + w.length] || ' ')) return true;
      return false;
    };
    const hit = (data.brands || []).find(b => b.a.some(has));
    return !hit ? null : hit.c ? firm(hit.c) : { n: hit.n, out: hit.k || '표 밖 상장사' };      // 코드가 없는 줄은 회사 목록 밖의 상장사: 이름만 적는다
  }
  const when = t => `${+t.slice(5, 7)}월 ${+t.slice(8, 10)}일${t.length > 10 ? ` ${t.slice(11, 16)}` : ''}`;
  const KIND = { oliveyoung_global: '글로벌몰 주문 순위', oliveyoung: '국내 판매 순위', hwahae: '급상승 순위, 판매 순위 아님', musinsa: '뷰티 순위', kakao_gift: '뷰티 선물 순위', amazon_us: '뷰티 전체 순위', tiktok_shop_us: '30일 판매수량, 추정' };
  function drawMalls() {
    const chans = (ranks?.sections || []).filter(s => s.id !== 'tiktok_content').flatMap(s => s.channels || []).filter(c => c.items?.some(x => x.rank != null));
    if (!chans.length) { $('malls').innerHTML = ''; return; }
    const now = Date.parse(`${kst().day}T23:59:59+09:00`);
    let all = 0, hit = 0; const outs = {};
    const cols = chans.map(c => {
      // 지난번 기록과 견준 움직임(rank_history.py). 같은 날 받은 것끼리만 붙인다
      const mv = rankMoves?.channels?.find(x => x.channel === c.channel && x.prev_day && c.last_success_at?.slice(0, 10) === x.day);
      const was = new Map((mv?.items || []).map(x => [`${x.category}|${x.rank}`, x]));
      const old = c.freshness === 'stale' || !c.last_success_at || now - Date.parse(c.last_success_at) > 3 * 864e5;
      const rows = c.items.filter(x => x.rank != null).slice(0, 10).map(x => {
        const f = owner(x), name = x.brand && !String(x.product_name).toLowerCase().includes(String(x.brand).toLowerCase()) ? `${x.brand} ${x.product_name}` : x.product_name;
        all++; if (f?.out) outs[f.out] = (outs[f.out] || 0) + 1; else if (f) hit++;
        const h = was.get(`${x.category || ''}|${x.rank}`), d = h?.prev == null ? 0 : h.prev - x.rank;
        const step = !h ? '' : h.new ? '<i class="mv new">새로</i>' : d ? `<i class="mv ${d > 0 ? 'up' : 'down'}" title="지난번 ${h.prev}위">${d > 0 ? '▲' : '▼'}${Math.abs(d)}</i>` : '';
        return `<li${f && (!f.out || f.out === '표 밖 상장사') ? ' class="own"' : ''}><em>${x.rank}</em><p><span>${esc(name)}</span>${f?.out ? `<small>${f.out === '화장품 아님' ? '' : `${esc(f.n)} `}<span class="muted">${esc(f.out)}</span></small>` : f ? `<small>${link(f)}<b data-pct="${f.c}"></b></small>` : ''}</p>${step}</li>`;
      }).join('');
      return `<div class="mall${old ? ' late' : ''}"><h3>${esc(c.label)}</h3><p class="mall-at"><i aria-hidden="true"></i>${old ? '오래됨, ' : ''}${c.last_success_at ? when(c.last_success_at) : '받은 적 없음'}<span>${esc(KIND[c.channel] || '')}${mv ? `, ${when(mv.prev_day)}과 견줌` : ''}</span></p><ol>${rows}</ol></div>`;
    }).join('');
    $('malls').innerHTML = `<div class="hm-head"><h2>채널별 순위</h2><p class="mall-sum">${all}줄 중 판정표 회사 <b>${hit}줄</b>${['표 밖 상장사', '국내 비상장', '해외 기업', '화장품 아님'].filter(k => outs[k]).map(k => `, ${k} ${outs[k]}줄`).join('')}${all - hit - Object.values(outs).reduce((a, b) => a + b, 0) ? `, 회사 확인 못 함 ${all - hit - Object.values(outs).reduce((a, b) => a + b, 0)}줄` : ''}</p></div>
      <div class="malls">${cols}</div>
      <p class="hm-note">채널이 공개한 순위에서 10위까지입니다. 받은 때는 채널마다 다르고, 사흘 넘게 새로 받지 못한 채널은 오래됨으로 적습니다. 화해는 급상승 순위라 판매 순위와 다릅니다. 올리브영은 글로벌몰 주문 순위와 국내 판매 순위를 따로 싣고, 틱톡샵은 제3자가 추정한 최근 30일 판매수량 순위입니다. 오른쪽 화살표는 지난번 받은 날의 순위와 견준 움직임이고, 기록이 이틀 넘게 쌓인 채널에만 붙습니다. 회사 이름 옆에 오늘 주가 등락이 붙은 줄이 판정표 회사입니다. 그 밖의 줄은 표 밖 상장사, 국내 비상장, 해외 기업, 화장품 아님 가운데 무엇인지만 적고, 운영 회사를 확인하지 못한 줄은 비워 둡니다. 채널의 뷰티 순위를 그대로 옮긴 것이라 헤어 기기나 음료처럼 화장품이 아닌 줄도 섞여 있습니다.</p>`;
    paint();
  }

  // ---------- 수출 한 줄, 소식 ----------
  function drawExport() {
    const d = data.demand, p = d.prelim, pc = d.final.pace;
    const parts = !pc ? [] : [
      pc.q3 != null ? `직전 석 달보다는 <b>${pct1(pc.q3)}</b>${pc.q3_norm != null ? `(평소 이맘때 ${pct1(pc.q3_norm)})` : ''}` : '',
      pc.mom != null ? `${+d.last_ym.slice(5)}월 한 달은 전월보다 <b>${pct1(pc.mom)}</b>${pc.mom_norm != null ? `(평소 ${pct1(pc.mom_norm)})` : ''}` : '',
    ].filter(Boolean);
    const trail = !pc ? [] : [
      pc.acc != null ? `전년 대비 증가율은 석 달 전 ${pct1(pc.run[2])}에서 ${pct1(pc.run[5])}로 ${pc.acc > 0.01 ? '높아졌고' : pc.acc < -0.01 ? '낮아졌고' : '비슷하고'}` : '',
      sinceText(pc, d.last_ym) ? `지금의 절반을 넘어선 것은 ${sinceText(pc, d.last_ym)}입니다` : '',
    ].filter(Boolean);
    const paceLine = parts.length ? `<p class="xl-pace">${parts.join(', ')}.${trail.length ? ` ${trail.join(', ')}.` : ''}</p>` : '';
    $('export-line').innerHTML = `<a href="export.html"><p class="xl-k">수출</p><p>${+d.last_ym.slice(5)}월까지 석 달 동안 화장품 <strong>${(d.final.usd / 1e8).toFixed(1)}억 달러</strong>를 수출했습니다. 1년 전보다 <strong>${pct1(d.final.yoy)}</strong>${d.final.krw_yoy != null ? `, 원화로 바꾸면 ${pct1(d.final.krw_yoy)}` : ''}.</p>${paceLine}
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
    drawStage(); drawBrief(); drawMap(); drawBoard(); drawSectors(); drawLine(); drawExport();
    $('hero').dataset.ready = '1';
    cons = await U.json('data/consumer.json').catch(() => null);    // 컨센서스 변화, 수급, 수출 흐름. 어느 종목이 화장품인지도 여기서 정해진다
    drawBrief(); drawMap(); drawBoard();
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
