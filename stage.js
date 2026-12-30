/* 首屏共用的鏡頭（2026-12-30 改版）：three.js 場景、捲動換鏡、標籤、減少動態。造型在各站的 scene.js */
"use strict";
const KB=(()=>{
const $s=i=>document.getElementById(i),esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const cnum=n=>n>=0&&n<=10?'零一二三四五六七八九十'[n]:String(n),cnq=n=>n===2?'兩':cnum(n),mdz=s=>`${+s.slice(5,7)} 月 ${+s.slice(8,10)} 日`,plain=s=>String(s==null?'':s).replace(/<[^>]*>/g,'');
const sgn=t=>{t=String(t).replace(/^-/,'−');return/^[+−]/.test(t)?`<i class="s-sg">${t[0]}</i>${esc(t.slice(1))}`:esc(t)};
/* 標題拆行：兩句各一行；太長就縮小 */
const headline=(el,t)=>{t=plain(t).replace(/[。]$/,'');const c=t.split(/(?<=[，；：、])/).filter(Boolean),L=t.length;el.innerHTML=(c.length===2?c:[t]).map((x,i,a)=>`<span>${esc(x)}${i===a.length-1&&!/[。！？]$/.test(x)?'。':''}</span>`).join('');const mx=c.length===2?Math.max(...c.map(x=>x.length)):L;el.classList.add(mx<=9?'s':mx<=15&&L<=30?'m':'l')};
const jget=async u=>{const r=await fetch(u+(u.includes('?')?'&':'?')+'t='+Date.now(),{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);return r.json()};
function Stage(o){
const view=$s('sview'),cv=view.querySelector('canvas'),calm=matchMedia('(prefers-reduced-motion:reduce)').matches,st=[...document.querySelectorAll('.s-step')],K=st.map(e=>e.dataset.k);let api=null,k0='';
const fail=e=>{document.documentElement.classList.add('s-nogl');console.warn('沒有 3D：',e&&e.message||e)};
function scroll(){const y=scrollY-view.parentNode.offsetTop,vh=view.clientHeight,c=st.map(e=>e.offsetTop+e.offsetHeight-vh);let i=0;while(i<c.length-1&&y>=c[i+1])i++;const j=Math.min(i+1,c.length-1),u=j===i?0:Math.min(1,Math.max(0,((y-c[i])/(c[j]-c[i])-.14)/.72)),k=K[u<.5?i:j];api&&api.go(K[i],K[j],u);if(k!==k0){k0=k;view.className='s-view k-'+k;o.onStep&&o.onStep(k);api&&api.step(k)}}
addEventListener('scroll',scroll,{passive:true});addEventListener('resize',scroll);
try{if(!window.THREE)throw Error('three.js 沒有載入');api=make()}catch(e){fail(e)}setTimeout(scroll,0);return api||{ctx:null,dirty(){}};
function make(){
const T=THREE,rd=new T.WebGLRenderer({canvas:cv,antialias:true,powerPreference:'high-performance'}),sc=new T.Scene(),cam=new T.PerspectiveCamera(30,1,.1,400),V=new T.Vector3();
{const c=document.createElement('canvas');c.width=8;c.height=512;const x=c.getContext('2d'),g=x.createLinearGradient(0,0,0,512);o.bg.forEach(a=>g.addColorStop(...a));x.fillStyle=g;x.fillRect(0,0,8,512);sc.background=new T.CanvasTexture(c)}
const cx={T,sc,cam,rd,calm,W:1,H:1,mob:false,t:0,k:'',labels:[],
 scr(v){V.copy(v).project(cam);return[(V.x+1)/2*cx.W,(1-V.y)/2*cx.H,V.z<1]},
 /* label(html, 位置函式, 出現在哪些步驟, {dx,dy,al}) */
 label(h,pos,ks,p){const e=document.createElement('span');e.className='s-l';e.setAttribute('aria-hidden','true');e.innerHTML=h;view.append(e);const l={e,pos,ks,dx:0,dy:0,al:0,...p};cx.labels.push(l);return l},
 glow:(()=>{let t;return()=>{if(t)return t;const c=document.createElement('canvas');c.width=c.height=128;const x=c.getContext('2d'),g=x.createRadialGradient(64,64,0,64,64,64);[[0,1],[.18,.5],[.45,.12],[1,0]].forEach(a=>g.addColorStop(a[0],`rgba(255,255,255,${a[1]})`));x.fillStyle=g;x.fillRect(0,0,128,128);return t=new T.CanvasTexture(c)}})(),
 rnd:(s=>()=>(s=s*16807%2147483647)/2147483647)(o.seed||7)};
const sz=()=>{cx.W=view.clientWidth;cx.H=view.clientHeight;cx.mob=cx.W<900;const p=o.pr||[1.9,1.75];rd.setPixelRatio(cx.pr=Math.min(devicePixelRatio||1,cx.mob?p[0]:p[1]));rd.setSize(cx.W,cx.H,false);cam.aspect=cx.W/cx.H;dirty=true};
let dirty=true,tgt=null,cur=null,vis=true,t0=performance.now(),ptr=[0,0],pp=[0,0],born=0;sz();const S=o.build(cx);
const mix=(a,b,u)=>Array.isArray(a)?a.map((v,i)=>v+(b[i]-v)*u):a+(b-a)*u;
if(matchMedia('(hover:hover)').matches)addEventListener('pointermove',e=>{ptr=[e.clientX/innerWidth-.5,e.clientY/innerHeight-.5]},{passive:true});
function lay(){const done=[];cx.labels.filter(l=>{const on=!l.ks||l.ks.includes(cx.k);l.e.classList.toggle('v',on);return on}).map(l=>{const p=cx.scr(l.pos()),w=l.e.offsetWidth;let x=p[0]+l.dx-(l.al===1?w:l.al===.5?w/2:0);if(!l.al&&x+w>cx.W-8)x=p[0]-l.dx-w;return{l,w,x,y:p[1]+l.dy}}).sort((a,b)=>a.y-b.y).forEach(q=>{q.x=Math.max(8,Math.min(cx.W-q.w-8,q.x));q.y=Math.max(cx.mob?66:88,q.y);for(const d of done)if(q.y-d.y<27&&q.x<d.x+d.w&&d.x<q.x+q.w)q.y=d.y+27;done.push(q);q.l.e.style.transform=`translate(${q.x}px,${q.y}px) translateY(-50%)`})}
function frame(now){requestAnimationFrame(frame);if(!vis||!tgt)return;const dt=Math.min(.05,(now-t0)/1000);t0=now;if(calm&&!dirty)return;dirty=false;born=born||now;const e=calm||!cur?1:1-Math.exp(-dt*4.6);if(!cur)cur={...tgt};for(const k in tgt)cur[k]=mix(cur[k],tgt[k],e);
 pp[0]+=(ptr[0]-pp[0])*.05;pp[1]+=(ptr[1]-pp[1])*.05;cx.t=calm?0:now/1000;cx.g=calm?1:Math.min(1,(now-born)/(o.intro||2200));cx.e=e;
 const w=cx.mob?1:Math.max(1,1.5/(cx.W/cx.H)),q=o.par==null?1:o.par;cam.fov=cur.f*Math.min(1.35,w);cam.position.set(cur.p[0]+(calm?0:pp[0]*1.1*q),cur.p[1]-(calm?0:pp[1]*.8*q),cur.p[2]);V.set(...cur.t);cam.lookAt(V);cam.setViewOffset(cx.W,cx.H,(.5-cur.s[0])*cx.W,(.5-cur.s[1])*cx.H,cx.W,cx.H);cam.updateMatrixWorld();S.frame&&S.frame(cur,dt,e);sc.updateMatrixWorld();rd.render(sc,cam);lay()}
new IntersectionObserver(e=>{vis=e[0].isIntersecting;t0=performance.now()}).observe(view);addEventListener('resize',sz);requestAnimationFrame(frame);
return{ctx:cx,S,dirty(){dirty=true},step(k){cx.k=k;dirty=true;S.step&&S.step(k)},go(a,b,u){a=o.poses[a](cx.mob);b=o.poses[b](cx.mob);u=u*u*(3-2*u);tgt={};for(const k in a)tgt[k]=mix(a[k],b[k],u);dirty=true}}}
}
/* 拖曳條與播放鈕：range('id', 最大值, 每格毫秒, 變更時) */
function Range(id,max,ms,fn){const b=$s(id),r=b.querySelector('input'),p=b.querySelector('button');let tm=0;r.max=max;const ic=d=>p.querySelector('svg').innerHTML=`<path d="${d}"/>`,stop=()=>{clearInterval(tm);tm=0;p.setAttribute('aria-label','播放');ic('M5 3l12 7-12 7z')},set=v=>{r.value=v;fn(v)};
 p.addEventListener('click',()=>{if(tm)return stop();if(+r.value>=max)set(0);p.setAttribute('aria-label','暫停');ic('M4 3h4v14H4zM12 3h4v14h-4z');tm=setInterval(()=>{+r.value<max?set(+r.value+1):stop()},ms)});r.addEventListener('input',()=>{stop();fn(+r.value)});return{set,stop}}
return{$s,esc,cnum,cnq,mdz,plain,sgn,headline,jget,Stage,Range}})();
