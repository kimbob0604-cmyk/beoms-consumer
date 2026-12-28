(() => {
const bpRoot=document.getElementById('bp');
if(!bpRoot) return;
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
// 화면의 숫자와 회사 이름은 여기 적지 않는다. 모두 잠긴 data/beauty.json 에서 만든다 (배포본의 HTML, JS 는 암호 없이 읽힌다)
// <pure> 아래 두 함수는 화면 객체를 쓰지 않는다. tests/test_pilot_public_code.py 가 노드로 돌린다
function buildInsights(d){
  const nodes=Object.fromEntries((d?.nodes||[]).map(n=>[n.stage,n.stat]));
  const pct=v=>(v>0?'+':'')+(v*100).toFixed(1)+'%';
  const q=d?.q?`${d.q.slice(0,4)}년 ${d.q.slice(-1)}분기`:'';
  const exp=d?.export_yoy;
  const stat=name=>nodes[name]||null;
  const line=(name,word)=>{const s=stat(name); return s?`${q} ${word} 합계는 ${pct(s.sum)}, 중앙값은 ${pct(s.med)}입니다.`:'합계를 낼 값이 없습니다.';};
  const heavy=name=>{const s=stat(name); return s&&s.top_share>=0.5?s.top:null;};
  const odm=stat('ODM/OEM'), raw=stat('원료/소재');
  // 수출 속도에 가장 가까운 단계는 중앙값으로 가른다. 합계는 큰 회사 한 곳에 좌우된다
  let closest=null;
  if(exp!=null) Object.entries(nodes).forEach(([k,v])=>{ if(v&&(closest===null||Math.abs(v.med-exp)<Math.abs(nodes[closest].med-exp))) closest=k; });
  const sumTail=name=>heavy(name)?`${heavy(name)} 비중이 큽니다`:'매출 흐름입니다';
  const region=(d?.demand?.dest||[]).filter(x=>['미국','유럽','아세안'].includes(x.n)&&x.yoy!=null).map(x=>`${x.n} ${pct(x.yoy)}`);
  const part='부품 단위 공급 경계는 실제 회사 자료로 추가 확인이 필요합니다.';
  return {
    serum:['BRAND',heavy('브랜드')?`브랜드 매출은 ${heavy('브랜드')} 쏠림이 큽니다`:'브랜드 매출 흐름입니다',`${line('브랜드','브랜드')} 핵심 수출 숫자는 고정됩니다.`],
    jar:['ODM',closest==='ODM/OEM'?'ODM 중앙값이 수출 속도에 가장 가깝습니다':'ODM 매출과 수출 속도를 견줍니다',
      odm&&exp!=null?`${q} ODM 중앙값은 ${pct(odm.med)}, 합계는 ${pct(odm.sum)}, 같은 분기 화장품 완제품 수출은 ${pct(exp)}입니다.`:'합계를 낼 값이 없습니다.'],
    tube:['DISTRIBUTION',`유통은 ${sumTail('유통/플랫폼')}`,line('유통/플랫폼','유통')],
    gel:['INGREDIENT',raw&&odm?(raw.sum<odm.sum?'원료는 ODM보다 느리게 늘었습니다':'원료는 ODM만큼 늘었습니다'):'원료 매출 흐름입니다',line('원료/소재','원료')],
    sphere:['GLOBAL','해외 수요는 지역별로 갈립니다',region.length?`최근 3개월 수출 전년비는 ${region.join(', ')}입니다.`:'지역별 값이 없습니다.'],
    leaves:['SUPPLY','원료 조달은 다음 분기 확인이 필요합니다','원료 단계는 ODM 생산량과 새 원료 채택이 동인입니다. 단가와 고객 비중 자료는 부족합니다.'],
    actuator:['CONTAINER','액추에이터는 토출 구조의 핵심 부품입니다',line('용기/부자재','용기')],
    collar:['CONTAINER','칼라는 체결부와 마감 단가를 바꿉니다',heavy('용기/부자재')?`용기 단계는 ${heavy('용기/부자재')} 비중이 큽니다.`:part],
    dip:['CONTAINER','딥튜브는 점도와 잔량 설계에 닿습니다',part],
    spring:['CONTAINER','스프링은 반복 사용 내구성을 좌우합니다',part],
    neck:['CONTAINER','병목은 체결 정밀도가 중요합니다',part]
  };
}
// 채널마다 지금 시각으로 낡음을 다시 잰다. 파일에 적힌 freshness 는 변환한 순간의 값이라 쓰지 않는다
function channelState(ch,now){
  const items=ch.items||[];
  const manual=items.some(i=>String(i.source_name||'').includes('화면 읽기'));
  const observed=items.map(i=>/관찰일 (\d{4}-\d{2}-\d{2})/.exec(i.note||'')?.[1]).filter(Boolean).sort();
  const at=Date.parse(ch.last_success_at||''), limit=ch.schedule?.stale_after_hours||72;
  const oldSource=observed.length>0&&(now-Date.parse(`${observed[observed.length-1]}T00:00:00+09:00`))/36e5>96;
  const stale=items.length>0&&(Number.isNaN(at)||(now-at)/36e5>limit||oldSource);
  return {manual,observed,stale};
}
// 가격은 원천의 통화 그대로 적는다 (올리브영 글로벌은 USD 정가). 값이 없으면 적지 않는다
function priceText(it){
  if(it.price===null||it.price===undefined||it.price==='') return '';
  const n=Number(it.price); if(!Number.isFinite(n)) return '';
  if(it.currency==='USD') return '정가 US$'+n.toFixed(2);
  if(it.currency==='KRW') return n.toLocaleString('ko-KR')+'원';
  return it.currency?n+' '+it.currency:'';
}
// </pure>
let insights=null, picked='jar';
const loading=['ODM','단계 해석을 불러오는 중입니다',''];
function paintInsight(){
  const data=insights?(insights[picked]||insights.jar):loading;
  document.getElementById('insightKicker').textContent = data[0];
  document.getElementById('insightTitle').textContent = data[1];
  document.getElementById('insightCopy').textContent = data[2];
}
function selectAsset(key,stageId="heroStage"){
  picked=key; if(insights) paintInsight();
  document.querySelectorAll('.bp .asset').forEach(el=>el.classList.toggle('selected', el.closest('.bp-stage')?.id===stageId && el.dataset.key===key));
}

class Draggable{
  constructor(el){
    this.el=el; this.stage=el.closest('.bp-stage'); this.key=el.dataset.key;
    this.x=0; this.y=0; this.vx=0; this.vy=0; this.rot=0; this.scale=1;
    this.homeX=0; this.homeY=0; this.dragging=false; this.moved=0; this.lastX=0; this.lastY=0; this.lastT=0;
    this.target=null; this.raf=null; this.floatPhase=Math.random()*Math.PI*2;
    this.layout(); this.bind(); this.render();
  }
  layout(){
    const rect=this.stage.getBoundingClientRect();
    const w=parseFloat(this.el.dataset.width||this.el.offsetWidth);
    const scaleW = rect.width < 560 ? 0.72 : rect.width < 900 ? 0.86 : 1;
    this.el.style.width = (w*scaleW)+'px';
    this.homeX = rect.width * parseFloat(this.el.dataset.homeX);
    this.homeY = rect.height * parseFloat(this.el.dataset.homeY);
    if(!this.initialized){ this.x=this.homeX; this.y=this.homeY; this.initialized=true; }
    this.clamp(false);
  }
  bounds(){
    const rect=this.stage.getBoundingClientRect();
    return {maxX:Math.max(0,rect.width-this.el.offsetWidth), maxY:Math.max(0,rect.height-this.el.offsetHeight)};
  }
  clamp(bounce=true){
    const b=this.bounds();
    if(this.x<0){this.x=0; if(bounce)this.vx=Math.abs(this.vx)*0.55;}
    if(this.y<0){this.y=0; if(bounce)this.vy=Math.abs(this.vy)*0.55;}
    if(this.x>b.maxX){this.x=b.maxX; if(bounce)this.vx=-Math.abs(this.vx)*0.55;}
    if(this.y>b.maxY){this.y=b.maxY; if(bounce)this.vy=-Math.abs(this.vy)*0.55;}
  }
  render(){
    const floatY = reduced || this.dragging ? 0 : Math.sin(performance.now()/1400 + this.floatPhase)*4;
    this.el.style.transform=`translate3d(${this.x}px,${this.y+floatY}px,0) rotate(${this.rot}deg) scale(${this.scale})`;
  }
  animate(){
    if(this.raf) return;
    const step=()=>{
      this.raf=null;
      if(!this.dragging){
        if(this.target){
          const dx=this.target.x-this.x, dy=this.target.y-this.y;
          this.vx += dx*0.045; this.vy += dy*0.045;
          this.vx*=0.82; this.vy*=0.82;
          if(Math.abs(dx)<0.6 && Math.abs(dy)<0.6 && Math.abs(this.vx)<0.25 && Math.abs(this.vy)<0.25){
            this.x=this.target.x; this.y=this.target.y; this.vx=0; this.vy=0; this.target=null; this.rot*=0.8;
          }
        }else{
          this.vx*=0.92; this.vy*=0.92;
          if(Math.hypot(this.vx,this.vy)<1.1){ this.snap(); }
        }
        this.x+=this.vx; this.y+=this.vy; this.clamp(true);
        this.rot += ((Math.max(-7,Math.min(7,this.vx*0.35))) - this.rot)*0.12;
        this.scale += (1-this.scale)*0.14;
      }
      this.render();
      if(this.dragging || this.target || Math.hypot(this.vx,this.vy)>0.08 || !reduced){
        this.raf=requestAnimationFrame(step);
      }
    };
    this.raf=requestAnimationFrame(step);
  }
  snap(){
    const rect=this.stage.getBoundingClientRect();
    const anchors=[
      {x:this.homeX,y:this.homeY},
      {x:rect.width*0.08,y:rect.height*0.12},
      {x:rect.width*0.42,y:rect.height*0.10},
      {x:rect.width*0.68,y:rect.height*0.48},
      {x:rect.width*0.18,y:rect.height*0.58}
    ].map(p=>({x:Math.min(p.x,this.bounds().maxX),y:Math.min(p.y,this.bounds().maxY)}));
    anchors.sort((a,b)=>Math.hypot(a.x-this.x,a.y-this.y)-Math.hypot(b.x-this.x,b.y-this.y));
    this.target=anchors[0];
  }
  reset(){ this.target={x:this.homeX,y:this.homeY}; this.vx=0; this.vy=0; this.animate(); }
  bind(){
    this.el.addEventListener('pointerdown',e=>{
      e.preventDefault(); this.el.setPointerCapture(e.pointerId);
      this.dragging=true; this.moved=0; this.target=null; this.scale=1.05;
      this.startX=e.clientX-this.x; this.startY=e.clientY-this.y;
      this.lastX=e.clientX; this.lastY=e.clientY; this.lastT=performance.now(); this.vx=0; this.vy=0;
      this.el.classList.add('dragging'); this.el.style.zIndex=30; selectAsset(this.key,this.stage.id); this.animate();
    });
    this.el.addEventListener('pointermove',e=>{
      if(!this.dragging) return;
      const now=performance.now(), dt=Math.max(8,now-this.lastT);
      const nx=e.clientX-this.startX, ny=e.clientY-this.startY;
      this.moved += Math.hypot(e.clientX-this.lastX,e.clientY-this.lastY);
      this.vx=(e.clientX-this.lastX)/dt*16; this.vy=(e.clientY-this.lastY)/dt*16;
      this.x=nx; this.y=ny; this.clamp(false);
      this.rot=Math.max(-8,Math.min(8,this.vx*0.45));
      this.lastX=e.clientX; this.lastY=e.clientY; this.lastT=now; this.render();
    });
    const end=e=>{
      if(!this.dragging) return;
      this.dragging=false; this.el.classList.remove('dragging'); this.el.style.zIndex='';
      if(this.moved<6){
        selectAsset(this.key,this.stage.id);
        if(this.key==='serum' && this.stage.id==='heroStage') toggleExploded();
      }
      if(reduced){ this.vx=0; this.vy=0; this.snap(); }
      this.animate();
    };
    this.el.addEventListener('pointerup',end);
    this.el.addEventListener('pointercancel',end);
    this.el.addEventListener('dblclick',e=>{e.preventDefault(); this.reset();});
    this.el.addEventListener('keydown',e=>{
      const step=e.shiftKey?28:12;
      if(e.key.startsWith('Arrow')){e.preventDefault(); this.target=null;
        if(e.key==='ArrowLeft')this.x-=step; if(e.key==='ArrowRight')this.x+=step;
        if(e.key==='ArrowUp')this.y-=step; if(e.key==='ArrowDown')this.y+=step;
        this.clamp(false); this.render();}
      if(e.key==='Enter'||e.key===' '){e.preventDefault(); selectAsset(this.key,this.stage.id); if(this.key==='serum'&&this.stage.id==='heroStage')toggleExploded();}
      if(e.key.toLowerCase()==='r')this.reset();
    });
    this.el.addEventListener('pointerenter',e=>{
      if(reduced || this.dragging) return;
      this.scale=1.025; this.animate();
    });
    this.el.addEventListener('pointerleave',()=>{ if(!this.dragging){this.scale=1; this.animate();} });
  }
}
const draggables=[...document.querySelectorAll('.bp .draggable')].map(el=>new Draggable(el));
draggables.forEach(d=>d.animate());
addEventListener('resize',()=>draggables.forEach(d=>{d.layout(); d.render();}));

const heroStage=document.getElementById('heroStage');
function toggleExploded(force){
  const on = typeof force==='boolean' ? force : !heroStage.classList.contains('exploded');
  heroStage.classList.toggle('exploded',on); heroStage.querySelectorAll('.pump-part').forEach(el=>{el.tabIndex=on?0:-1; el.setAttribute('aria-hidden', on?'false':'true');});
  document.getElementById('explodeBtn').textContent = on ? '펌프 다시 조립하기' : '펌프 분해 보기';
  if(on){loadDeferred(heroStage); selectAsset('actuator');}
}
document.getElementById('explodeBtn').addEventListener('click',()=>toggleExploded());
document.getElementById('resetBtn').addEventListener('click',()=>draggables.filter(d=>d.stage.id==='heroStage').forEach(d=>d.reset()));
document.getElementById('shuffleBtn').addEventListener('click',()=>{
  draggables.filter(d=>d.stage.id==='heroStage'&&!d.el.classList.contains('pump-part')).forEach(d=>{
    const b=d.bounds(); d.target={x:Math.random()*b.maxX,y:Math.random()*b.maxY}; d.vx=(Math.random()-0.5)*10; d.vy=(Math.random()-0.5)*8; d.animate();
  });
});
document.getElementById('pumpReset').addEventListener('click',()=>draggables.filter(d=>d.stage.id==='pumpStage').forEach(d=>d.reset()));
let pumpExploded=true;
document.getElementById('pumpToggle').addEventListener('click',()=>{
  pumpExploded=!pumpExploded;
  document.getElementById('pumpToggle').textContent=pumpExploded?'부품 모으기':'부품 펼치기';
  draggables.filter(d=>d.stage.id==='pumpStage').forEach((d,i)=>{
    if(pumpExploded){ d.reset(); }
    else{
      const rect=d.stage.getBoundingClientRect();
      d.target={x:rect.width*(0.36+ (i%3)*0.12), y:rect.height*(0.18+Math.floor(i/3)*0.28)};
      d.animate();
    }
  });
});
document.querySelectorAll('.bp [data-part]').forEach(btn=>btn.addEventListener('click',()=>{
  selectAsset(btn.dataset.part,'pumpStage');
  const d=draggables.find(x=>x.stage.id==='pumpStage'&&x.key===btn.dataset.part);
  if(d){ d.scale=1.12; d.animate(); setTimeout(()=>{d.scale=1; d.animate();},420); d.el.focus(); }
}));

// Carousel drag with inertia and snap
const viewport=document.getElementById('carouselViewport'), track=document.getElementById('carouselTrack');
let cx=0,cvx=0,cdrag=false,cstart=0,clast=0,clastT=0,ctarget=null;
function carouselBounds(){ return {min:Math.min(0,viewport.clientWidth-track.scrollWidth),max:0}; }
function renderCarousel(){ track.style.transform=`translate3d(${cx}px,0,0)`; }
function animateCarousel(){
  if(!cdrag){
    if(ctarget!==null){
      cx += (ctarget-cx)*0.14;
      if(Math.abs(ctarget-cx)<0.5){cx=ctarget;ctarget=null;}
    }else{
      cx+=cvx; cvx*=0.92;
      const b=carouselBounds();
      if(cx>b.max){cx=b.max;cvx=0;} if(cx<b.min){cx=b.min;cvx=0;}
      if(Math.abs(cvx)<0.8){
        const card=306; ctarget=Math.round(cx/card)*card;
        const bb=carouselBounds(); ctarget=Math.max(bb.min,Math.min(bb.max,ctarget));
      }
    }
    renderCarousel();
  }
  if(cdrag||ctarget!==null||Math.abs(cvx)>0.08) requestAnimationFrame(animateCarousel);
}
viewport.addEventListener('pointerdown',e=>{cdrag=true;ctarget=null;cstart=e.clientX-cx;clast=e.clientX;clastT=performance.now();cvx=0;viewport.setPointerCapture(e.pointerId);animateCarousel();});
viewport.addEventListener('pointermove',e=>{if(!cdrag)return; const now=performance.now(),dt=Math.max(8,now-clastT); cvx=(e.clientX-clast)/dt*16; cx=e.clientX-cstart; const b=carouselBounds(); cx=Math.max(b.min-60,Math.min(b.max+60,cx)); clast=e.clientX;clastT=now;renderCarousel();});
const cend=()=>{if(!cdrag)return;cdrag=false;if(reduced)cvx=0;animateCarousel();};
viewport.addEventListener('pointerup',cend); viewport.addEventListener('pointercancel',cend);
viewport.addEventListener('keydown',e=>{if(e.key==='ArrowRight'){ctarget=Math.max(carouselBounds().min,cx-306);animateCarousel();} if(e.key==='ArrowLeft'){ctarget=Math.min(0,cx+306);animateCarousel();}});
renderCarousel();

// Magnetic buttons and parallax
document.querySelectorAll('.bp .magnetic').forEach(btn=>{
  btn.addEventListener('pointermove',e=>{
    if(reduced)return; const r=btn.getBoundingClientRect();
    btn.style.transform=`translate(${(e.clientX-r.left-r.width/2)*0.08}px,${(e.clientY-r.top-r.height/2)*0.12}px)`;
  });
  btn.addEventListener('pointerleave',()=>btn.style.transform='');
});
const parallax=[...document.querySelectorAll('.bp [data-parallax]')];
function onScroll(){
  if(reduced)return;
  const vh=innerHeight;
  parallax.forEach(el=>{
    const r=el.parentElement.getBoundingClientRect();
    const progress=(r.top+r.height/2-vh/2)/vh;
    const speed=parseFloat(el.dataset.parallax);
    el.style.transform=`translate3d(0,${progress*speed*-180}px,0) scale(${el.classList.contains('hero-bg')?1.04:1})`;
  });
}
addEventListener('scroll',()=>requestAnimationFrame(onScroll),{passive:true}); onScroll();

// Screenshot states for verification
const params=new URLSearchParams(location.search);
const state=params.get('state');
if(state==='dragging'){
  const d=draggables.find(x=>x.stage.id==='heroStage'&&x.key==='serum');
  d.x=d.homeX+150; d.y=d.homeY+70; d.rot=7; d.scale=1.06; d.el.classList.add('dragging'); selectAsset('serum'); d.render();
}
if(state==='released'){
  const d=draggables.find(x=>x.stage.id==='heroStage'&&x.key==='jar');
  d.x=d.homeX-170; d.y=d.homeY-90; d.rot=-3; selectAsset('jar'); d.render();
}
if(state==='exploded'){ toggleExploded(true); }
if(params.get('section')==='pump'){ document.documentElement.style.scrollBehavior='auto'; setTimeout(()=>window.scrollTo(0,document.getElementById('pump').offsetTop),50); }
window.__sampleReady=true;

const themeBtn=document.getElementById('themeBtn');
function curTheme(){return document.documentElement.dataset.theme||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');}
function syncThemeLabel(){themeBtn.textContent=curTheme()==='dark'?'라이트':'다크';}
function setTheme(t){document.documentElement.dataset.theme=t;try{localStorage.setItem('theme',t)}catch(e){} syncThemeLabel();}
syncThemeLabel();
new MutationObserver(syncThemeLabel).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
themeBtn.addEventListener('click',()=>{
  const before=curTheme(), main=document.getElementById('theme');
  if(main) main.click();
  if(curTheme()===before) setTheme(before==='dark'?'light':'dark');
});
function paintHero(d){
  const {final,last_ym}=d.demand, y=final.yoy;
  const word=y>=0.03?'늘고':y<=-0.03?'줄고':'버티고';
  const tail=y>=0.2?'전년보다 크게 늘었습니다':y>=0.03?'전년보다 늘었습니다':y<=-0.03?'전년보다 줄었습니다':'전년과 비슷합니다';
  document.getElementById('heroEyebrow').textContent=`밸류체인 / ${last_ym.slice(0,4)}년 ${+last_ym.slice(5,7)}월까지 확정`;
  document.querySelector('.bp .bp-title').innerHTML=`화장품 수출이<br><em id="heroWord">${word}</em> 있습니다`;
  document.getElementById('heroLede').textContent=`최근 3개월 확정 수출은 ${tail}. 병과 용기를 잡아 움직이면 단계별 해석이 바뀝니다. 숫자는 그대로입니다.`;
  document.getElementById('metricValue').textContent=(final.usd/1e8).toFixed(1)+'억 달러';
  document.getElementById('metricLabel').textContent=`${last_ym}까지 최근 3개월 확정 수출, 전년비 ${y>0?'+':''}${(y*100).toFixed(1)}%. 관세청 기준입니다.`;
}
fetch('data/beauty.json').then(r=>r.json()).then(d=>{paintHero(d); insights=buildInsights(d); paintInsight();})
  .catch(()=>{document.getElementById('metricValue').textContent='자료 없음'; document.getElementById('insightTitle').textContent='자료를 불러오지 못했습니다';});
const rankAssets=['serum-bottle.webp','cream-jar.webp','squeeze-tube.webp','gel-drop.webp','amber-sphere.webp','camellia-leaves.webp'];
function fmtKST(v){if(!v)return '미확인';const d=new Date(v);if(isNaN(d))return '미확인';const p=new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',year:'numeric',month:'long',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}).formatToParts(d);const g=t=>p.find(x=>x.type===t)?.value||'';return `${g('year')}년 ${g('month')} ${g('day')}일 ${g('hour')}:${g('minute')} KST`;}
function esc(t){return String(t??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
fetch('data/rankings.json').then(r=>r.json()).then(d=>{
  const track=document.getElementById('carouselTrack');
  const now=Date.now(), cards=[], chips=[], old=[];
  const short=v=>fmtKST(v).replace(/^\d{4}년 /,'');
  const md=v=>`${+v.slice(5,7)}/${+v.slice(8,10)}`;
  let i=0;
  (d.sections||[]).forEach(sec=>(sec.channels||[]).forEach(ch=>{
    const items=ch.items||[], st=channelState(ch,now), trend=sec.id==='tiktok_content';
    if(st.stale) old.push(`${ch.label} (마지막 성공 ${short(ch.last_success_at)})`);
    const sub=(trend?'판매 순위 아님':ch.channel==='hwahae'?'급상승 순위, 판매 순위 아님':ch.channel==='oliveyoung'?'Top in Korea':ch.channel==='oliveyoung_global'?'글로벌몰 주문 순위':sec.id==='tiktok_shop'?'최근 30일 판매수량, 제3자 추정':sec.id==='amazon'?'아마존 카테고리 순위':'수집 항목 처음 3개 중 하나')+', 실제 제품 사진 없음'+(st.stale?', 오래됨':'');
    items.slice(0,3).forEach(it=>{
      const price=ch.channel==='oliveyoung'?priceText(it):'';
      const head=trend?`콘텐츠 트렌드 / ${esc(ch.label)}`:`${String(it.rank).padStart(2,'0')} / ${esc(ch.label)}`;
      const value=it.rank?`<div class="rank-value">${esc(it.rank)}위</div>`:'';          // 순위가 없는 해시태그에 '위'만 남기지 않는다
      cards.push(`<article class="rank-card" tabindex="0"><img src="assets/beauty-pilot/${rankAssets[i++%rankAssets.length]}" alt="" loading="lazy" decoding="async"><div><div class="rank-num">${head}</div><div class="rank-name">${esc(it.product_name)}</div><div class="rank-sub">${esc(price?`${price}, ${sub}`:sub)}</div></div>${value}</article>`);
    });
    // 다음 수집 시각은 적지 않는다. 예약 작업의 실제 시각과 다르고, 수동 수집 채널은 자동으로 돌지 않는다
    const bits=[ch.label, trend?sec.badge:ch.channel==='hwahae'?'급상승 순위':ch.channel==='oliveyoung'?'Top in Korea':null, items.length?`수집 ${items.length}개`:'준비 중',
      items.length?`마지막 성공 ${short(ch.last_success_at)}`:null,
      st.manual?'수동 수집':null,
      st.observed.length?`원천 관찰일 ${[...new Set([st.observed[0],st.observed[st.observed.length-1]])].map(md).join('~')}`:null,
      st.stale?'오래됨':null];
    chips.push(`<span class="channel-chip">${esc(bits.filter(Boolean).join(' / '))}</span>`);
  }));
  track.innerHTML=cards.join('')||'<article class="rank-card"><div><div class="rank-name">순위 데이터 준비 중</div><div class="rank-sub">자동 수집기 연결 전입니다</div></div></article>';
  const meta=document.getElementById('rankingMeta');
  if(meta)meta.textContent='몰별 순위, 채널마다 처음 3개 표시. 채널별 받은 시각은 아래에 있습니다.';
  const banner=document.getElementById('rankingBanner');
  if(banner){
    const notes=[];
    if(old.length) notes.push(`오래됨: ${old.join(', ')}. 지금 순위와 다를 수 있습니다.`);
    if(d.status?.banner||d.is_fixture) notes.push((d.status?.banner?.message||'시험용 자료입니다.'));
    banner.hidden=!notes.length; banner.textContent=notes.join(' ');
  }
  const strip=document.getElementById('channelStrip');
  if(strip) strip.innerHTML=chips.join('');
  renderCarousel();
}).catch(()=>{const b=document.getElementById('rankingBanner'); if(b)b.textContent='순위를 불러오지 못했습니다.';});

function loadDeferred(scope=document){scope.querySelectorAll('img[data-src]').forEach(img=>{img.src=img.dataset.src;img.removeAttribute('data-src')})}
document.getElementById('explodeBtn').addEventListener('click',()=>loadDeferred(document.getElementById('heroStage')));
const deferredObserver=new IntersectionObserver(entries=>{entries.forEach(e=>{if(e.isIntersecting){loadDeferred(e.target);deferredObserver.unobserve(e.target)}})},{rootMargin:'0px'});
document.querySelectorAll('#pump').forEach(el=>deferredObserver.observe(el));
if(new URLSearchParams(location.search).get('state')==='light')setTheme('light');
const demoState=new URLSearchParams(location.search).get('state');
if(demoState==='dark')setTheme('dark');
if(demoState==='exploded'){loadDeferred(document.getElementById('heroStage'));toggleExploded(true);}
if(demoState==='dragging'){const d=draggables.find(x=>x.key==='serum'&&x.stage.id==='heroStage');if(d){d.x+=120;d.y+=54;d.rot=6;d.scale=1.04;d.el.classList.add('dragging');d.render();}}

})();
