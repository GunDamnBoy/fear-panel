/* 首屏「深海」：水面是一年高點，光點是市場，沉得愈深跌得愈多。只讀 data/latest.json，不影響模型與數字 */
"use strict";
{const{$s,esc,cnq,sgn,headline,jget,Stage,Range}=KB;jget('data/latest.json').then(D=>{
const M=(D.markets||[]).filter(m=>!m.missing&&m.dd!=null&&(m.spark||[]).length>1),by=Object.fromEntries(M.map(m=>[m.m,m])),tw=by.TW,us=by.US,ns=D.nStress,cty=M.filter(m=>!m.sector),n=Math.min(...M.map(m=>m.spark.length));
const pp=(v,d=1)=>(v>0?'+':v<0?'−':'')+Math.abs(v).toFixed(d)+'%';
headline($s('h1'),ns?`${cnq(ns)}個市場，在壓力區`:'沒有市場在壓力區');$s('h1').className='s-h1';
const deep=[...M].sort((a,b)=>a.dd-b.dd);$s('lead').textContent=`沉得最深的是${deep.slice(0,3).map(m=>`${m.name} ${pp(m.dd)}`).join('、')}。距一年高點跌超過 10%，就算進入壓力區。`;$s('cnt').textContent=`${cty.length} 個市場${M.length>cty.length?`和 ${M.length-cty.length} 個科技指數`:''}`;$s('date').textContent=`資料日 ${(D.meta||{}).dataDate||'—'}`;
if(tw){$s('big').innerHTML=sgn(pp(tw.dd));$s('bigt').textContent='台股距一年高點'+(tw.stress?`，壓力區第 ${tw.streak} 天`:'')}
const one=(id,m)=>{if(!m)return;$s(id+'h').innerHTML=m.dd<=-1?`${m.name}，<br>沉了 ${Math.abs(m.dd).toFixed(1)}%。`:`${m.name}，<br>貼近水面。`;$s(id+'r').innerHTML=[['一半機率',m.q50],['一成機率',m.q10]].map(a=>`<li><b class="s-n">${sgn(pp(a[1]))}</b><span>${a[0]}跌得更深</span></li>`).join('');$s(id+'t').textContent=`這是 20 個交易日內，從現在再跌的最深幅度。60 個交易日後，八成機率落在 ${pp(m.u10,0)} 到 ${pp(m.u90,0)}，中位數 ${pp(m.u50)}。`+(m.stress?'':'它目前不在壓力區，模型只在壓力日驗證過，數字僅供參考。')};one('tw',tw);one('us',us);
let day=n-1;const at=(m,i)=>m.spark[m.spark.length-n+i];
const y=v=>3.4+Math.max(-60,v)*.172;
const S=Stage({bg:[[0,'#170207'],[1,'#0b0004']],pr:[2,1.75],poses:{
 hero:m=>m?{p:[0,1.2,26],t:[0,.6,0],s:[.5,.31],f:33,sel:0,lit:1}:{p:[0,2,25],t:[0,1.2,0],s:[.53,.335],f:30,sel:0,lit:1},
 time:m=>m?{p:[-6,4.6,24],t:[.6,.4,0],s:[.5,.3],f:33,sel:0,lit:1}:{p:[-9,5.2,18.5],t:[1.4,.4,0],s:[.66,.47],f:31,sel:0,lit:1},
 tw:m=>po('TW',m),us:m=>po('US',m)},
 onStep(k){if(k!=='time'&&rg){rg.stop();rg.set(n-1)}},
 build(c){const {T,sc}=c;
 /* 背景：世界座標的海水，鏡頭往下潛就變暗 */
 {const m=new T.Mesh(new T.PlaneGeometry(260,120),new T.ShaderMaterial({depthWrite:false,vertexShader:'varying vec3 w;void main(){w=(modelMatrix*vec4(position,1.)).xyz;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',fragmentShader:'varying vec3 w;void main(){float d=(3.4-w.y);vec3 a=vec3(1.,.42,.38),b=vec3(.93,.20,.23),e=vec3(.36,.03,.09),f=vec3(.045,.0,.015);vec3 c=d<0.?mix(b,a,clamp(-d/9.,0.,1.)):mix(mix(b,e,smoothstep(0.,9.,d)),f,smoothstep(6.,24.,d));gl_FragColor=vec4(c,1.);}'}));m.position.z=-46;m.renderOrder=-10;sc.add(m)}
 /* 水面與 −10% 門檻 */
 const wave=[];const sheet=(yy,col,op,amp,rows,span)=>{for(let r=0;r<rows;r++){const g=new T.BufferGeometry(),a=new Float32Array(161*3);g.setAttribute('position',new T.BufferAttribute(a,3));const z=9-r*(rows>30?1.15:1.9),l=new T.Line(g,new T.LineBasicMaterial({color:col,transparent:true,opacity:op*(1-.55*r/rows),depthWrite:false}));l.frustumCulled=false;for(let j=0;j<161;j++){a[j*3]=(j/160-.5)*span;a[j*3+1]=yy;a[j*3+2]=z}sc.add(l);wave.push({a,g,yy,amp,r})}};sheet(3.42,'#ffd8cf',.62,.11,44,90);sheet(y(-10),'#ff8a80',.16,.0,9,34);
 /* 市場 */
 const rank=[0,3,1,5,2,7,4,9,11,13,6,15,17,8,16,10,14,12],sh=[...M].sort((a,b)=>b.dd-a.dd),gl=c.glow(),rn=c.rnd;
 M.forEach(m=>{const k=rank.indexOf(sh.indexOf(m));m.x=-7.7+(k<0?M.length:k)*15.4/Math.max(17,M.length-1);if(c.mob)m.x*=.56;m.z=(rn()-.5)*4.4;const hot=m.dd<=-10;
  const g=new T.PlaneGeometry(1,1,1,1);g.translate(0,.5,0);m.th=new T.Mesh(g,new T.ShaderMaterial({transparent:true,depthWrite:false,side:2,uniforms:{o:{value:1}},vertexShader:'varying float u;void main(){u=uv.y;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',fragmentShader:'varying float u;uniform float o;void main(){gl_FragColor=vec4(mix(vec3(1.,.93,.88),vec3(1.,.42,.38),u),(.95-.6*u)*o);}'}));sc.add(m.th);
  m.b=new T.Mesh(new T.SphereGeometry(1,32,24),new T.MeshBasicMaterial({color:'#fff5ef',transparent:true}));m.s=new T.Sprite(new T.SpriteMaterial({map:gl,color:'#ff7a6e',transparent:true,depthWrite:false,blending:T.AdditiveBlending}));sc.add(m.b,m.s);m.y=y(m.dd)});
 /* 再跌的深度：兩圈 */
 const ring=[tw,us].filter(Boolean).flatMap(m=>[['q50',.62,'一半機率'],['q10',1.0,'一成機率']].map(([q,r,t])=>{const v=((1+m.dd/100)*(1+m[q]/100)-1)*100,g=new T.RingGeometry(r-.018,r,96),o=new T.Mesh(g,new T.MeshBasicMaterial({color:'#ffd3a8',transparent:true,opacity:0,side:2,depthWrite:false}));o.rotation.x=-Math.PI/2;o.position.set(m.x,y(v),m.z);sc.add(o);const l=new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(m.x,y(m.dd),m.z),new T.Vector3(m.x,y(v),m.z)]),new T.LineBasicMaterial({color:'#ffd3a8',transparent:true,opacity:0}));sc.add(l);const p=new T.Vector3(m.x+r,y(v),m.z);c.label(`${t}<b>${sgn(pp(m[q]))}</b>`,()=>p,[m===tw?'tw':'us'],{dx:12});return{o,l,k:m===tw?'tw':'us'}}));
 const P=M.map(m=>new T.Vector3());M.forEach((m,i)=>{const big=deep.indexOf(m)<(c.mob?4:7)||m===tw;m.lb=c.label('',()=>P[i].set(m.x,m.y,m.z),big?['hero','time']:['time'],{dx:14});m.big=big});
 let last=-1;
 return{at:id=>{const m=by[id];return m?[m.x,y(m.dd),m.z]:[0,0,0]},frame(cur,dt,e){const t=c.t,gr=1-Math.pow(1-c.g,3);
  wave.forEach(w=>{if(!w.amp||(c.calm&&w.done))return;w.done=1;for(let j=0;j<161;j++){const X=w.a[j*3];w.a[j*3+1]=w.yy+w.amp*Math.sin(X*.8+w.r+t*.8)*Math.cos(w.r*.7+X*.21-t*.5)}w.g.attributes.position.needsUpdate=true});
  M.forEach(m=>{const v=at(m,day),Y=y(v)*gr+3.4*(1-gr);m.y+=(Y-m.y)*(c.calm?1:c.g<1?1:1-Math.exp(-dt*9));const hot=v<=-10,foc=c.k==='tw'?m===tw:c.k==='us'?m===us:1,o=foc?1:.28;m.o=(m.o==null?o:m.o+(o-m.o)*e);const r=hot?.15:.085;m.b.position.set(m.x,m.y,m.z);m.b.scale.setScalar(r);m.b.material.opacity=m.o;m.s.position.copy(m.b.position);m.s.scale.setScalar((hot?1.7:.8)*(1+(c.calm?0:.06*Math.sin(t*1.7+m.x))));m.s.material.opacity=(hot?.95:.45)*m.o;m.th.position.set(m.x,m.y,m.z);m.th.scale.set(hot?.05:.028,Math.max(.01,3.4-m.y),1);m.th.material.uniforms.o.value=m.o;m.th.quaternion.copy(c.cam.quaternion);m.th.rotation.x=0;m.th.rotation.z=0});
  if(last!==day){last=day;M.forEach(m=>{const v=at(m,day);m.lb.e.innerHTML=`${esc(m.name)}<b>${sgn(pp(v))}</b>`;m.lb.ks=c.k==='time'?(v<=-10&&(!c.mob||v<=-18)?['time','hero']:m.big?['hero']:[]):m.big?['hero','time']:[]})}
  ring.forEach(r=>{const o=c.k===r.k?1:0;r.o.material.opacity+=(o*.95-r.o.material.opacity)*e;r.l.material.opacity+=(o*.8-r.l.material.opacity)*e})},
  step(){last=-1}}}});
function po(id,m){const a=(S&&S.S?S.S.at(id):[0,0,0]);return m?{p:[a[0]+2.6,a[1]+1.5,a[2]+11],t:[a[0],a[1]-.4,a[2]],s:[.42,.28],f:33,sel:1,lit:.3}:{p:[a[0]+3,a[1]+1.6,a[2]+8.6],t:[a[0],a[1]-.5,a[2]],s:[.64,.46],f:31,sel:1,lit:.3}}
const rg=Range('rg',n-1,70,i=>{day=+i;const k=n-1-day,c=cty.filter(m=>at(m,day)<=-10).length;$s('rd').textContent=k?k:'今天';$s('rds').textContent=k?'個交易日前':'最新收盤';$s('rc').textContent=c+'／'+cty.length;S&&S.dirty()});rg.set(n-1);
}).catch(e=>{$s('h1').innerHTML='<span>資料讀取失敗，</span><span>請重新整理。</span>';document.documentElement.classList.add('s-nogl');console.error(e)});
}
