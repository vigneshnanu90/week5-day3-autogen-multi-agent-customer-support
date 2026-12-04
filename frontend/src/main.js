import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js';
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js';
import {EffectComposer} from 'three/addons/postprocessing/EffectComposer.js';
import {RenderPass} from 'three/addons/postprocessing/RenderPass.js';
import {SSAOPass} from 'three/addons/postprocessing/SSAOPass.js';
import {OutputPass} from 'three/addons/postprocessing/OutputPass.js';
import * as SkeletonUtils from 'three/addons/utils/SkeletonUtils.js';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import './styles/main.css';
import {chatStream,health} from './api/client.js';

const $=s=>document.querySelector(s);
/* ================= data ================= */
const ZN={orders:['#2f6fb0','Orders'],returns:['#7a4fc0','Returns'],money:['#c98410','Money'],product:['#1a9a8a','Product'],trust:['#d0423a','Trust and safety'],shared:['#7d8a93','Human support']};
const AG=[
{id:'track',name:'Order Tracking',short:'Tracking',z:'orders',at:[-7,-7],f:'back',scope:'Live shipment status, AWBs, hub scans and ETA lookup.',kw:['where','track','status','eta','awb','shipped','when will']},
{id:'deliv',name:'Order Delivery',short:'Delivery',z:'orders',at:[-3.5,-7],f:'back',scope:'Rescheduling, address changes before dispatch, missed deliveries and courier escalations.',kw:['reschedul','address','deliver','missed','courier','hold']},
{id:'cancel',name:'Cancellation and Modification',short:'Cancel',z:'orders',at:[0,-7],f:'back',scope:'Pre-shipment cancellations, item and quantity edits, split orders.',kw:['cancel','modify','quantity','edit order','split']},
{id:'cat',name:'Product Catalog and Sizing',short:'Catalog',z:'product',at:[6,-7],f:'back',scope:'Specs, stock, compatibility and size or fit advice.',kw:['size','fit','spec','stock','available','compatib']},
{id:'refund',name:'Refund Policy',short:'Refund',z:'returns',at:[-9,-2],f:'left',scope:'Return windows, refund timelines, original payment or store credit, pickup status.',kw:['refund','return','money back']},
{id:'exch',name:'Exchange and Damaged Items',short:'Exchange',z:'returns',at:[-9,1.5],f:'left',scope:'Size and variant swaps; damaged, defective or wrong-item replacements.',kw:['damaged','broken','wrong item','exchange','replace','defective','torn']},
{id:'pay',name:'Payment, Invoice and Billing',short:'Payment',z:'money',at:[9,-2],f:'right',scope:'Failed payments, double charges, GST invoices, gift cards and wallet.',kw:['charged','payment','invoice','gst','bill','wallet','gift card','failed','twice']},
{id:'promo',name:'Promo, Coupon and Loyalty',short:'Promo',z:'money',at:[9,1.5],f:'right',scope:'Coupon validation, cart discount rules and loyalty points.',kw:['coupon','promo','discount','points','loyalty','save20']},
{id:'esc',name:'Negative Review and Escalation',short:'Escalation',z:'trust',at:[-7,6],f:'front',scope:'Calms upset customers, offers goodwill within policy, routes legal, safety and churn risks to humans.',kw:['ridiculous','worst','terrible','angry','unacceptable','disgusting','pathetic','furious','legal','lawyer','complaint','!!']},
{id:'sec',name:'Account, Security and Fraud',short:'Security',z:'trust',at:[-3.5,6],f:'front',scope:'Login and OTP issues, profile and saved addresses, suspicious order alerts.',kw:['login','log in','logged','otp','password','hacked','fraud','suspicious','account']}];
const PRE=['Where is my order #4821, and can I still use coupon SAVE20?','I was charged twice for order #4790. This is ridiculous!','My shoes arrived damaged. I want a replacement in size 9.','Please cancel order #4833 before it ships.','Someone hacked my account and placed an order I didn\'t make. Unacceptable!','Can I return these jeans and get the refund on my card?'];
/* backend agent ids (app/agents/registry.py) -> office desks */
const BID={order_tracking:'track',order_delivery:'deliv',negative_review_escalation:'esc',order_cancellation:'cancel',refund_policy:'refund',
  exchange_damaged:'exch',payment_billing:'pay',product_catalog:'cat',promo_loyalty:'promo',account_security:'sec'};
/* demo questions that match the backend's seeded customer CUST-1001 */
const PRE_LIVE=['Where is my order ORD-100202?','My headphones are late and where is my refund for ORD-100205?','The delivery for ORD-100206 failed, can you send it tomorrow?',
  'Cancel ORD-100201 please','I was charged twice for ORD-100207','Why doesn\'t coupon SUMMER25 work on my 3000 rupee cart?','I didn\'t place order ORD-100207, someone hacked me',"I'm going to consumer court over this"];
let LIVE=false;const liveP=health().then(()=>true,()=>false);let readyRes;const ready=new Promise(r=>readyRes=r);
const REPLY={
track:id=>({h:`Order #${id} is on its way`,b:`<div class="steps"><span class="d">Packed</span><span class="d">Shipped</span><span class="d">Pune hub</span><span>Out for delivery</span></div><p>ETA Sat 5 Dec · AWB 7781 2290 4410 · last scan Pune hub, 06:40</p>`,a:['Reschedule my delivery']}),
deliv:id=>({h:`Delivery options for #${id}`,b:`<p>It has already shipped, so the address can't change now. You can move delivery to Monday or hold it at the Pune hub for pickup.</p>`,a:['Hold my order at the hub']}),
cancel:id=>({h:`Order #${id} cancelled`,b:`<p>It hadn't shipped yet. ₹1,499 goes back to your original payment method in 3–5 business days.</p>`}),
cat:()=>({h:'Size 9 is in stock',b:`<p>This style runs half a size small, so if you're between sizes go one up. Size 9 ships from Bengaluru within a day.</p>`}),
refund:()=>({h:'Eligible for a refund',b:`<p>Delivered 3 days ago, inside the 7-day return window.</p><dl class="opt"><dt>Original card</dt><dd>5–7 business days</dd><dt>Store credit</dt><dd>Instant, plus ₹50</dd></dl>`,a:['Book my return pickup for tomorrow']}),
exch:()=>({h:'Replacement booked',b:`<p>A new pair goes out today at no charge. The courier collects the damaged pair at the door, so there's nothing to pack.</p>`}),
pay:id=>({h:`Duplicate charge found on #${id}`,b:`<p>Two charges of ₹2,349 on 2 Dec. The duplicate is reversed and reaches your account in 2–4 business days. Reference RVS-55120.</p>`,a:['Send my GST invoice']}),
promo:()=>({h:'SAVE20 works on this order',b:`<p>20% off up to ₹300 on carts over ₹999. Your cart is ₹1,860, so you save ₹300. You also hold 1,240 loyalty points, worth ₹124.</p>`}),
esc:()=>({h:'We’re sorry about this',b:`<p>That isn't the experience we want for you. We've added ₹150 goodwill credit to your wallet, within our policy for this issue.</p>`}),
sec:id=>({h:'Your account is locked down',b:`<p>All devices are signed out and order #${id} is on hold for fraud review. A password reset link went to your registered email.</p>`})};

/* ================= renderer ================= */
const box=$('#office'),labs=$('#labels'),ld=$('#loading');
const R=new THREE.WebGLRenderer({antialias:true,powerPreference:'high-performance'});
/* hardware profile: integrated GPUs (e.g. AMD Radeon(TM) Graphics on Ryzen U-series, Intel UHD/Iris) start in Fast mode */
const GPU=(()=>{try{const gl=R.getContext(),x=gl.getExtension('WEBGL_debug_renderer_info');return x?gl.getParameter(x.UNMASKED_RENDERER_WEBGL):''}catch(e){return ''}})();
const IGPU=/Radeon\(TM\) Graphics|Radeon Graphics|Vega \d|Intel|UHD|Iris|Mali|Adreno|PowerVR|SwiftShader|llvmpipe|Microsoft Basic/i.test(GPU)||(navigator.deviceMemory||8)<=4;
const Q=new URLSearchParams(location.search);
let HIGH=Q.has('high')?true:Q.has('fast')?false:!IGPU&&!matchMedia('(max-width:640px)').matches;
const dprCap=()=>Math.min(devicePixelRatio,HIGH?2:1.25);let DPR=HIGH?dprCap():Math.min(1,dprCap());
R.setPixelRatio(DPR);
R.shadowMap.enabled=true;R.shadowMap.type=HIGH?THREE.PCFSoftShadowMap:THREE.PCFShadowMap;R.shadowMap.autoUpdate=false;
R.outputColorSpace=THREE.SRGBColorSpace;R.toneMapping=THREE.ACESFilmicToneMapping;R.toneMappingExposure=.62;
box.prepend(R.domElement);
const S=new THREE.Scene();
/* light or dark: the page colours come from CSS (light-dark()), the 3D scene follows: background, sky outside the
   windows (day or night city), exposure */
const isDark=()=>{const t=document.documentElement.dataset.theme;return t?t==='dark':matchMedia('(prefers-color-scheme: dark)').matches};
const bg=()=>{S.background=new THREE.Color(getComputedStyle(box).backgroundColor);const d=isDark();if(skyDraw)skyDraw(d);R.toneMappingExposure=d?.56:.62;
  const b=$('#theme');if(b){b.querySelector('b').textContent=d?'Light':'Dark';b.setAttribute('aria-label',d?'Switch to light mode':'Switch to dark mode')}};let skyDraw=null;bg();
matchMedia('(prefers-color-scheme: dark)').addEventListener('change',bg);
new MutationObserver(bg).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
const cam=new THREE.PerspectiveCamera(32,1,.1,200);
const HOME=new THREE.Vector3(0,21,22),HT=new THREE.Vector3(0,0,.5);cam.position.copy(HOME);
const ctl=new OrbitControls(cam,R.domElement);ctl.target.copy(HT);ctl.enableDamping=true;ctl.maxPolarAngle=1.3;ctl.minDistance=3;ctl.maxDistance=45;
S.add(new THREE.HemisphereLight(0xffffff,0x9aa7ad,.15));
const sun=new THREE.DirectionalLight(0xfff3e4,3.2);sun.position.set(10,20,9);sun.castShadow=true;
sun.shadow.mapSize.set(HIGH?4096:2048,HIGH?4096:2048);sun.shadow.bias=-.0003;sun.shadow.normalBias=.03;sun.shadow.radius=3;
Object.assign(sun.shadow.camera,{left:-15,right:15,top:15,bottom:-15,near:1,far:60});S.add(sun);
let comp=null;
function post(){const w=box.clientWidth,h=box.clientHeight;comp=new EffectComposer(R);comp.addPass(new RenderPass(S,cam));
  const ao=new SSAOPass(S,cam,w,h);ao.kernelRadius=.45;ao.minDistance=.0006;ao.maxDistance=.025;comp.addPass(ao);comp.addPass(new OutputPass());comp.setSize(w,h)}

/* ================= helpers ================= */
const LM=new THREE.LoadingManager();
LM.onProgress=(u,l,t)=>{ld.querySelector('b').textContent=`${l} of ${t}`;ld.querySelector('i').style.width=(l/t*100).toFixed(0)+'%'};
const GL=new GLTFLoader(LM),TL=new THREE.TextureLoader(LM);
const P='assets/polyhaven/';
const M=(c,o)=>new THREE.MeshStandardMaterial(Object.assign({color:c,roughness:.8},o||{}));
const B=(w,h,d)=>new THREE.BoxGeometry(w,h,d);
const RB=(w,h,d,r)=>new RoundedBoxGeometry(w,h,d,3,r||.03);
const CY=(a,b,h,n)=>new THREE.CylinderGeometry(a,b,h,n||20);
const SPH=(r,w,h)=>new THREE.SphereGeometry(r,w||20,h||14);
const mk=(g,m,x,y,z,par,sh)=>{const e=new THREE.Mesh(g,m);e.position.set(x,y,z);e.castShadow=sh!==false;e.receiveShadow=true;(par||S).add(e);return e};
const tint=(c,k)=>new THREE.Color(c).lerp(new THREE.Color('#ffffff'),k);
const INK='#13242e';
function pbr(n,rep,diff){const o={};[[diff||'diff','map'],['nor','normalMap'],['rough','roughnessMap']].forEach(([k,slot])=>{const t=TL.load(`${P}textures/${n}_${k==='diff'||k===diff?'diff':k}.jpg`);t.wrapS=t.wrapT=THREE.RepeatWrapping;t.repeat.set(rep[0],rep[1]);t.anisotropy=8;if(slot==='map')t.colorSpace=THREE.SRGBColorSpace;o[slot]=t});return o}
const mdl={};
async function model(n){try{const g=await GL.loadAsync(`${P}models/${n}/${n}.json`);g.scene.traverse(o=>{if(o.isMesh){o.castShadow=o.receiveShadow=true}});mdl[n]=g.scene}catch(e){console.warn('model failed',n);mdl[n]=new THREE.Group()}}
const put=(n,x,y,z,ry,s,par)=>{const o=mdl[n].clone();o.position.set(x,y,z);o.rotation.y=ry||0;if(Array.isArray(s))o.scale.set(...s);else o.scale.setScalar(s||1);(par||S).add(o);return o};
const canvasTex=(w,h)=>{const c=document.createElement('canvas');c.width=w;c.height=h;const t=new THREE.CanvasTexture(c);t.colorSpace=THREE.SRGBColorSpace;return [c,t]};
const rot={back:0,front:Math.PI,left:Math.PI/2,right:-Math.PI/2};
const loc=(x,z,th,lx,lz)=>[x+lx*Math.cos(th)+lz*Math.sin(th),z-lx*Math.sin(th)+lz*Math.cos(th)];
const V=(x,y,z)=>new THREE.Vector3(x,y,z);

/* ================= people ================= */
const SKIN=['#f1c7a3','#c98f65','#8d5a3b','#e8b48f','#a8714c'],HAIR=['#2b211c','#5a3a22','#111','#7a5230','#3b2b20'],PANTS=['#2c3a44','#3d4a5c','#4a4038','#2f3b33','#38404a'];
let RIG=null;
const SEATED=s=>s.startsWith('sit');
class ProcPerson{
  constructor(shirt,skin,hair,o){o=o||{};const g=this.g=new THREE.Group(),b=this.b=new THREE.Group();g.add(b);this.legs=[];this.arms=[];this.state='idle';this.ph=0;
    const fab=c=>M(c,{roughness:.92}),skinM=M(skin,{roughness:.55});
    [-.1,.1].forEach(x=>{const p=new THREE.Group();p.position.set(x,.74,0);mk(RB(.15,.68,.17,.05),fab(o.pants||'#2c3a44'),0,-.34,0,p);mk(RB(.16,.08,.28,.03),M('#1b2228',{roughness:.4}),0,-.7,.05,p);b.add(p);this.legs.push(p)});
    mk(RB(.38,.18,.23,.07),fab(o.pants||'#2c3a44'),0,.78,0,b);
    mk(CY(.2,.23,.56),fab(shirt),0,1.04,0,b);const sm=mk(SPH(.2),fab(shirt),0,1.3,0,b);sm.scale.set(1.28,.5,1);
    [-1,1].forEach(s=>{const p=new THREE.Group();p.position.set(s*.29,1.28,0);mk(CY(.07,.06,.5,12),fab(shirt),0,-.24,0,p);mk(SPH(.068,12,10),skinM,0,-.52,0,p);b.add(p);this.arms.push(p)});
    mk(CY(.07,.07,.12,12),skinM,0,1.4,0,b);
    const h=this.head=new THREE.Group();h.position.set(0,1.6,0);b.add(h);
    mk(SPH(.19),skinM,0,0,0,h);[-.065,.065].forEach(x=>mk(SPH(.024,8,6),M('#1b2228',{roughness:.2}),x,.02,.17,h,false));
    mk(new THREE.SphereGeometry(.202,20,10,0,Math.PI*2,0,Math.PI/2.1),M(hair,{roughness:.7}),0,.04,-.01,h);
    if(o.long)mk(RB(.34,.3,.12,.05),M(hair,{roughness:.7}),0,-.12,-.13,h);
    if(o.badge)mk(B(.1,.13,.02),M(o.badge,{emissive:new THREE.Color(o.badge),emissiveIntensity:.25}),.09,1.12,.22,b,false);
    if(o.tie){mk(B(.13,.32,.02),M('#ffffff'),0,1.12,.212,b,false);mk(B(.06,.28,.02),M('#d6127e'),0,1.1,.225,b,false)}
  }
  set(s){this.state=s;const on=SEATED(s);this.legs.forEach(l=>l.rotation.x=on?-Math.PI/2:0);this.arms.forEach(a=>{a.rotation.x=on?-1.15:0});this.b.position.y=on?-.25:0;if(s==='give')this.arms[1].rotation.x=-1.3}
  once(s){this.set(s);return Promise.resolve()}
  update(dt,now,sp,i){const s=this.state;
    if(s==='walk'){this.ph+=dt*11*sp;this.legs.forEach((l,j)=>l.rotation.x=Math.sin(this.ph+j*Math.PI)*.55);this.arms.forEach((l,j)=>l.rotation.x=-Math.sin(this.ph+j*Math.PI)*.5);this.b.position.y=Math.abs(Math.sin(this.ph))*.05}
    else if(s==='sit_typing')this.arms.forEach((l,j)=>l.rotation.x=-1.15+Math.sin(now*22+j*1.7)*.12);
    if(s==='sit_talk'||s==='talk'||s==='give')this.head.rotation.x=Math.sin(now*6)*.08;else this.head.rotation.x=0;
    if(s==='sit_idle'||s==='idle')this.head.rotation.y=Math.sin(now*.45+i*1.7)*.35;else this.head.rotation.y*=.9}
}
/* Mixamo names bones mixamorig, mixamorig1, mixamorig7...: retarget clip track names to each character's prefix */
const clipCache={};
function clipsFor(pre){if(clipCache[pre])return clipCache[pre];const out={};
  for(const [k,c] of Object.entries(RIG.clips)){const d=c.clone();d.tracks.forEach(t=>t.name=t.name.replace(/^mixamorig\d*/,pre));out[k]=d}
  return clipCache[pre]=out}
class RigPerson{
  constructor(name){const src=RIG.chars[name]||Object.values(RIG.chars)[0];this.g=new THREE.Group();const o=SkeletonUtils.clone(src);
    o.traverse(m=>{if(m.isMesh){m.castShadow=true;m.receiveShadow=true;if(m.isSkinnedMesh){m.geometry.boundingSphere=new THREE.Sphere(new THREE.Vector3(0,.9,0),1.25);m.boundingSphere=m.geometry.boundingSphere}}});
    o.scale.setScalar(RIG.scale[name]||1);this.g.add(o);this.inner=o;this.lift=0;this.mix=new THREE.AnimationMixer(o);this.act={};
    let pre='mixamorig';o.traverse(b=>{const m=/^(mixamorig\d*)Hips$/.exec(b.name);if(m)pre=m[1]});
    for(const [k,c] of Object.entries(clipsFor(pre)))this.act[k]=this.mix.clipAction(c);
    o.traverse(b=>{if(!this.head&&/Head$/.test(b.name))this.head=b;if(!this.hand&&/RightHand$/.test(b.name))this.hand=b;
      if(/LeftArm$/.test(b.name))this.lArm=b;if(/LeftForeArm$/.test(b.name))this.lFore=b;if(/LeftHand$/.test(b.name))this.lHand=b;if(/LeftHandMiddle1$/.test(b.name))this.lMid=b;if(/RightHandMiddle1$/.test(b.name))this.rMid=b});
    this.cur=null;this.state='';this.set('idle')}
  /* a sip from the mug in the left hand: there is no drinking clip, so the arm is bent on top of whatever plays */
  sip(){if(this.lFore&&!this._sip)this._sip={t:0}}
  settle(){const f=this._once;this._once=null;f&&f()}
  set(s){if(!this.act[s])s=SEATED(s)?(this.act.sit_idle?'sit_idle':'idle'):'idle';if(this.state===s&&this.cur)return;this.settle();this.state=s;const a=this.act[s];a.reset();a.setLoop(THREE.LoopRepeat);a.clampWhenFinished=false;a.enabled=true;a.setEffectiveWeight(1);a.timeScale=1;
    if(this.cur&&this.cur!==a)a.crossFadeFrom(this.cur,.35,false);a.play();this.cur=a}
  once(s,rate=1){const a=this.act[s];if(!a)return Promise.resolve();this.settle();this.state=s;a.reset();a.setLoop(THREE.LoopOnce,1);a.clampWhenFinished=true;a.timeScale=rate;if(this.cur&&this.cur!==a)a.crossFadeFrom(this.cur,.25,false);a.play();this.cur=a;
    return new Promise(r=>{const f=e=>{if(e.action===a)done()},done=()=>{this.mix.removeEventListener('finished',f);if(this._once===done)this._once=null;r()};this._once=done;this.mix.addEventListener('finished',f)})}
  setRate(k){if(this.cur)this.cur.timeScale=k}
  update(dt,now,sp){this.mix.update(dt*sp);
    /* seated, the whole body sits `lift` higher (on a raised chair) so typing fingers land on the keys, not in the desk */
    const s0=this.state,tg=((s0.startsWith('sit')&&s0!=='sit_to_stand')||s0==='stand_to_sit')?this.lift:0,iy=this.inner.position.y;if(iy!==tg)this.inner.position.y=Math.abs(tg-iy)<.001?tg:iy+(tg-iy)*Math.min(1,dt*sp*4);
    const s=this._sip;if(!s)return;s.t+=dt*sp/2.6;if(s.t>=1){this._sip=null;return}
    if(!this.sipQ)this.sipQ=sipSolve(this);let w=s.t<.3?s.t/.3:s.t>.72?(1-s.t)/.28:1;w=w*w*(3-2*w);
    this.lArm.quaternion.multiply(_sq.identity().slerp(this.sipQ[0],w));this.lFore.quaternion.multiply(_sq.identity().slerp(this.sipQ[1],w))}
}
/* find, once per person, the shoulder and elbow bend that brings the left hand to the mouth. Searched rather than
   hard-coded because each Mixamo rig orients its arm bones a little differently */
const _sq=new THREE.Quaternion(),_sv=new THREE.Vector3();
function sipSolve(p){const A=p.lArm,F=p.lFore,tip=p.lMid||p.lHand,qa0=A.quaternion.clone(),qf0=F.quaternion.clone();
  p.g.updateWorldMatrix(true,true);const r=p.g.rotation.y,mouth=p.head.getWorldPosition(new THREE.Vector3()).add(V(Math.sin(r)*.14,-.08,Math.cos(r)*.14));
  const ax=[V(1,0,0),V(-1,0,0),V(0,1,0),V(0,-1,0),V(0,0,1),V(0,0,-1)],qs=an=>ax.flatMap(a=>an.map(t=>new THREE.Quaternion().setFromAxisAngle(a,t)));
  const QA=[new THREE.Quaternion(),...qs([.3,.6,.9])],QF=qs([1.4,1.9,2.4]);let best=[1e9,QA[0],QF[0]];
  for(const a of QA){A.quaternion.copy(qa0).multiply(a);for(const f of QF){F.quaternion.copy(qf0).multiply(f);tip.updateWorldMatrix(true,false);
    const d=tip.getWorldPosition(_sv).distanceTo(mouth);if(d<best[0])best=[d,a,f]}}
  A.quaternion.copy(qa0);F.quaternion.copy(qf0);p.g.updateWorldMatrix(true,true);return [best[1],best[2]]}
/* how far this character must sit higher so the typing clip's fingertips stay on the keyboard (keyboard top kb):
   play Sitting Typing, take the fingertip height that only the lowest tenth of frames go below. It also records
   where the fingertips land on average (p.typeAt: sideways x, forward z, from where the person sits), so the
   keyboard or laptop can be put right under the hands */
function typingLift(p,kb){if(!p.act||!p.act.sit_typing)return 0;const tips=[];p.g.traverse(b=>{if(/Hand(Index|Middle|Ring|Pinky)4$/.test(b.name))tips.push(b)});if(!tips.length)return 0;
  const prev=p.state;p.mix.stopAllAction();const a=p.act.sit_typing;a.reset();a.setEffectiveWeight(1);a.play();const v=new THREE.Vector3(),ys=[];
  const r=p.g.rotation.y,c=Math.cos(r),sn=Math.sin(r);let sx=0,sz=0,n=0;
  for(let k=0;k<60;k++){p.mix.update(.27);p.g.updateWorldMatrix(true,true);let m=9;for(const b of tips){b.getWorldPosition(v);m=Math.min(m,v.y-p.g.position.y);
      const dx=v.x-p.g.position.x,dz=v.z-p.g.position.z;sx+=dx*c-dz*sn;sz+=dx*sn+dz*c;n++}ys.push(m)}
  p.typeAt={x:sx/n,z:sz/n};
  p.mix.stopAllAction();p.cur=null;p.state='';p.set(prev||'idle');ys.sort((x,y)=>x-y);return Math.max(0,Math.min(.07,kb+.006-ys[6]))}
function makePerson(role,i,col){
  if(RIG){const names=Object.keys(RIG.chars),ag=AGENTS.filter(n=>RIG.chars[n]),n=ROLE[role]&&RIG.chars[ROLE[role]]?ROLE[role]:(ag.length?ag:names)[i%(ag.length||names.length)];return new RigPerson(n)}
  if(role==='manager')return new ProcPerson(INK,'#e2ac85','#2b211c',{pants:INK,tie:true});
  if(role==='rec')return new ProcPerson('#7d8a93','#e8b48f','#5a3a22',{long:true});
  return new ProcPerson(col,SKIN[i%5],HAIR[(i+2)%5],{badge:col,long:i%3===1,pants:PANTS[i%5]});
}
/* role -> Mixamo character (falls back to whatever loaded) */
const ROLE={manager:'remy',human:'ch41',rec:'ch12'},AGENTS=['ch07','ch23','ch31','ch12','ch41'];
function loopRange(c){/* pick the frame pair whose poses match best: turns a start-walking clip into a clean loop */
  const qs=c.tracks.filter(t=>t.name.endsWith('.quaternion')),T=qs[0].times,N=T.length;let best=[1e9,0,N-1];
  for(let i=0;i<N;i++)for(let j=i+1;j<N;j++){if(T[j]-T[i]<.8)continue;let d=0;for(const t of qs){const v=t.values;d+=1-Math.abs(v[i*4]*v[j*4]+v[i*4+1]*v[j*4+1]+v[i*4+2]*v[j*4+2]+v[i*4+3]*v[j*4+3])}if(d<best[0])best=[d,i,j]}
  return best}
/* the best loop a clip offers still jumps a little where it wraps (4 to 13 times a normal frame-to-frame change):
   spread that jump over the whole loop, so the last frame flows into the first and the stride has no hitch */
function seamless(c){const q=new THREE.Quaternion(),d=new THREE.Quaternion(),I=new THREE.Quaternion(),e=new THREE.Quaternion();
  for(const t of c.tracks){const v=t.values,N=t.times.length,n=v.length/N;if(N<3)continue;const L=(N-1)*n;
    if(n===4){d.fromArray(v,0).multiply(e.fromArray(v,L).invert());
      for(let k=1;k<N;k++){q.fromArray(v,k*4).premultiply(e.copy(I).slerp(d,k/(N-1))).toArray(v,k*4)}}
    else for(let k=1;k<N;k++)for(let m=0;m<n;m++)v[k*n+m]+=(v[m]-v[L+m])*k/(N-1)}
  return c}
async function loadRig(){
  let man=null;try{const r=await fetch('assets/people/manifest.json');if(r.ok)man=await r.json()}catch(e){}
  if(!man)return null;
  const chars={},clips={},scale={},speed={};
  /* clips the page moves people with: take a straight stretch (Phone Pacing turns around on its own; from 15 s he
     walks straight with the phone at his ear), loop its cleanest stride, and measure its speed so feet don't slide */
  const MOVE={walk:null,text_walk:0,walk_text:0,phone_pace:15};
  await Promise.all(man.chars.map(async n=>{const g=await GL.loadAsync(`assets/people/${n}.json`);chars[n]=g.scene;
    g.scene.updateMatrixWorld(true);let h=0;const v=new THREE.Vector3();g.scene.traverse(b=>{if(/HeadTop_End$/.test(b.name))h=b.getWorldPosition(v).y});
    if(!(h>1.3&&h<2.2)){const bx=new THREE.Box3().setFromObject(g.scene);h=bx.max.y-bx.min.y}
    scale[n]=Math.min(1.15,Math.max(.85,h>0?(man.height||1.72)/h:1))}));
  await Promise.all(man.anims.map(async n=>{const g=await GL.loadAsync(`assets/anims/${n}.json`);let c=g.animations[0];if(!c)return;
    if(n in MOVE){const T0=c.tracks[0].times,fps=Math.round((T0.length-1)/(T0[T0.length-1]-T0[0]));
      if(MOVE[n]!==null){const hq=c.tracks.find(t=>/Hips\.quaternion$/.test(t.name));if(hq){const q=hq.values,N=hq.times.length,s0=Math.min(Math.round(MOVE[n]*fps),N-3);let cut=N-1;
        for(let k=s0;k<N;k++)if(Math.abs(2*Math.atan2(q[k*4+1],q[k*4+3]))>.44){cut=k;break}
        c=THREE.AnimationUtils.subclip(c,n,s0,Math.max(cut-2,s0+2),fps)}}
      const [,i,j]=loopRange(c),T=c.tracks[0].times;
      const hp=c.tracks.find(t=>/Hips\.position$/.test(t.name));speed[n]=hp?Math.abs(hp.values[j*3+2]-hp.values[i*3+2])/(T[j]-T[i]):1.3;
      c=seamless(THREE.AnimationUtils.subclip(c,n,i,j,fps))}
    /* Sitting Drinking starts standing and sits down first (~4 s): keep only the seated part */
    if(n==='sit_drink'&&c.duration>10)c=THREE.AnimationUtils.subclip(c,n,120,Math.round(c.duration*30),30);
    c.name=n;
    c.tracks.forEach(t=>{if(/Hips\.position$/.test(t.name)){const v=t.values,x0=v[0],z0=v[2];for(let k=0;k<v.length;k+=3){v[k]=x0;v[k+2]=z0}}});clips[n]=c}));
  /* Sitting Drinking / Laughing were recorded at another spot and seat height: put their hips where Sitting Pose has
     them, so the person stays in the chair */
  const hipT=k=>clips[k]&&clips[k].tracks.find(t=>/Hips\.position$/.test(t.name)),ref=hipT('sit_idle');
  if(ref)for(const k of ['sit_drink','sit_laugh']){const t=hipT(k);if(!t)continue;const v=t.values,r=ref.values,dy=r[1]-v[1];for(let i=0;i<v.length;i+=3){v[i]=r[0];v[i+2]=r[2];v[i+1]+=dy}
    /* and turn them to face the same way (Sitting Drinking faces 90 degrees off): a turn about the vertical only */
    const qr=k2=>clips[k2].tracks.find(t=>/Hips\.quaternion$/.test(t.name)),A=qr('sit_idle'),Bq=qr(k);if(!A||!Bq)continue;
    const yaw=(arr)=>{const f=new THREE.Vector3(0,0,1).applyQuaternion(new THREE.Quaternion().fromArray(arr,0));return Math.atan2(f.x,f.z)};
    const d=new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),yaw(A.values)-yaw(Bq.values)),q=new THREE.Quaternion(),w=Bq.values;
    for(let i=0;i<w.length;i+=4){q.fromArray(w,i).premultiply(d).toArray(w,i)}}
  const h0=Object.values(scale)[0]||1;
  for(const k in speed)speed[k]*=h0;
  /* seated phone call: hips and legs from Sitting Talking, spine, arms and head from Talking On A Cell Phone */
  /* Talking On A Cell Phone looks at the phone for ~4 s before raising it: start at 2.5 s, end before it lowers at 33.5 s */
  if(clips.phone&&clips.phone.duration>34){clips.phone=THREE.AnimationUtils.subclip(clips.phone,'phone',75,990,30)}
  if(clips.phone&&clips.sit_talk){const low=/(Hips|UpLeg|Leg|Foot|Toe)/;
    clips.sit_phone=new THREE.AnimationClip('sit_phone',-1,[...clips.sit_talk.tracks.filter(t=>low.test(t.name)).map(t=>t.clone()),...clips.phone.tracks.filter(t=>!low.test(t.name)).map(t=>t.clone())])}
  return {chars,clips,scale,speed,walkSpeed:speed.walk||1.3};
}

/* ================= build the office ================= */
const pick=[],ppl=[];
let door,ring,mgr,rec,HUM,qc,qt,glassM;
const screenDraw=(o,t)=>{const g=o.sx.getContext('2d');g.fillStyle='#0d1a22';g.fillRect(0,0,256,150);g.fillStyle=o.col;g.fillRect(0,0,256,16);g.fillStyle='rgba(255,255,255,.85)';g.font='bold 11px sans-serif';g.fillText(o.title||'',8,12);
  if(o.mail&&!o.working){g.fillStyle='#16303c';for(let i=0;i<4;i++)g.fillRect(8,24+i*30,240,24);g.fillStyle=o.col;g.fillRect(8,24,240,24);g.fillStyle='#fff';g.font='bold 11px sans-serif';g.fillText('✉  New: '+o.mail,16,40);
    g.fillStyle='#9fb3bd';g.font='10px sans-serif';['Re: weekly numbers','Team lunch on Friday','Shift roster'].forEach((t2,i)=>g.fillText(t2,16,70+i*30))}
  else if(o.working){for(let i=0;i<12;i++){const y=26+(((i*11-t*36)%120)+120)%120;g.fillStyle=i%4?'#9fb3bd':o.col;g.fillRect(12,y,30+((i*37+Math.floor(t*5))%170),4)}}
  else{g.fillStyle='#2b4250';for(let i=0;i<5;i++)g.fillRect(12,30+i*18,70+(i*41)%110,5);g.fillStyle=o.col;g.beginPath();g.arc(222,118,14,0,7);g.fill()}
  o.st.needsUpdate=true};
const drawQueue=(n,j)=>{const g=qc.getContext('2d');g.fillStyle='#0f2029';g.fillRect(0,0,512,288);g.fillStyle='#d6127e';g.fillRect(0,0,512,44);g.fillStyle='#fff';g.font='bold 28px sans-serif';g.fillText('Live queue',20,32);g.font='bold 76px sans-serif';g.fillText(String(n),28,150);g.fillText(String(j),270,150);g.font='24px sans-serif';g.fillStyle='#9db1b9';g.fillText('chats done',28,190);g.fillText('desk jobs',270,190);Object.values(ZN).forEach(([c],i)=>{g.fillStyle=c;g.fillRect(28+i*76,230,60,18)});qt.needsUpdate=true};

function chair(par){const ch=new THREE.Group();par.add(ch);const fabric=M('#2a3138',{roughness:.95}),chrome=M('#c7ccd0',{metalness:1,roughness:.25});
  for(let k=0;k<5;k++){const a=k/5*Math.PI*2,leg=mk(RB(.32,.03,.05,.012),chrome,Math.cos(a)*.16,.07,Math.sin(a)*.16,ch);leg.rotation.y=-a;mk(SPH(.03,8,6),M('#111',{roughness:.4}),Math.cos(a)*.31,.03,Math.sin(a)*.31,ch)}
  mk(CY(.025,.03,.33,10),chrome,0,.25,0,ch);mk(RB(.54,.09,.52,.04),fabric,0,.45,0,ch);
  const back=mk(RB(.5,.6,.07,.035),M('#1e2429',{roughness:.6}),0,.84,-.27,ch);back.rotation.x=-.08;
  [-1,1].forEach(s=>{mk(B(.04,.2,.04),chrome,s*.27,.56,-.02,ch);mk(RB(.07,.03,.3,.012),M('#1e2429'),s*.27,.66,-.02,ch)});return ch}

/* desk phone: base + handset that lifts off to the agent's ear */
/* a mobile phone: dark body, lit screen on both faces. Desks keep one lying on the desk; agents pick it up to call */
let MOBG,MOBM,SCRG;
function mkMobile(col=0x2ec4b6){MOBG=MOBG||RB(.075,.15,.012,.008);MOBM=MOBM||M('#0f1215',{roughness:.3,metalness:.4});SCRG=SCRG||new THREE.PlaneGeometry(.062,.128);
  const m=new THREE.Mesh(MOBG,MOBM);m.castShadow=true;const scr=new THREE.Mesh(SCRG,new THREE.MeshBasicMaterial({color:col}));scr.position.z=.0065;m.add(scr);
  const sb=scr.clone();sb.rotation.y=Math.PI;sb.position.z=-.0065;m.add(sb);return m}
function mkPhone(par,x,y,z,col){const g=new THREE.Group();g.position.set(x,y,z);g.rotation.y=-.35;par.add(g);
  const cradle=new THREE.Group();cradle.position.y=.007;cradle.rotation.x=-Math.PI/2;g.add(cradle);const hs=mkMobile(col);cradle.add(hs);return {g,cradle,hs}}
const DESK_TOP=.67,DESKY=.95*DESK_TOP/.752;
function desk(x,z,f,col,who,role,title){const th=rot[f],g=new THREE.Group();g.position.set(x,0,z);g.rotation.y=th;S.add(g);
  put('metal_office_desk',0,0,0,0,[.85,DESKY,.9],g);
  const top=DESK_TOP;
  mk(RB(.26,.016,.2,.006),M('#b8bec3',{metalness:.9,roughness:.3}),0,top+.008,.16,g);mk(RB(.045,.3,.03,.01),M('#b8bec3',{metalness:.9,roughness:.3}),0,top+.16,.18,g);
  mk(RB(.64,.4,.035,.012),M('#111418',{roughness:.35,metalness:.3}),0,top+.43,.15,g);
  const [sx,st]=canvasTex(256,150);
  const scr=new THREE.Mesh(new THREE.PlaneGeometry(.6,.35),new THREE.MeshStandardMaterial({color:'#000',emissive:'#ffffff',emissiveMap:st,emissiveIntensity:1.5,roughness:.22,metalness:0}));scr.position.set(0,top+.43,.131);scr.rotation.y=Math.PI;g.add(scr);
  const kb=[mk(RB(.44,.018,.14,.006),M('#d8dcdf',{metalness:.7,roughness:.35}),0,top+.01,-.2,g,false),mk(RB(.4,.006,.11,.002),M('#2a2f33',{roughness:.6}),0,top+.021,-.2,g,false)];
  const mouse=mk(RB(.065,.03,.11,.014),M('#e6e8ea',{roughness:.3}),-.33,top+.016,-.2,g,false);
  const mug=mk(CY(.045,.04,.1,20),M(['#d6127e','#f4f4f2','#f2b134',col][who%4],{roughness:.25}),-.62,top+.05,.12,g);
  if(who%3!==1)put('binder_notebook',-.5,top,-.08,.4+who*.3,.9,g);
  if(who%2===0)put('potted_plant_04',.68,top,.28,who,1.1,g);else put('desk_lamp_arm_01',-.74,top,.26,Math.PI*.8,.7,g);
  if(who%3===2)put('office_notepads',.42,top,.0,.2,.32,g);
  const ch=chair(g);ch.position.set(0,0,-1.04);
  const phone=mkPhone(g,.5,top,-.22,col);
  const p=makePerson(role,who,col);const [px,pz]=loc(x,z,th,0,-.85);p.g.position.set(px,0,pz);p.g.rotation.y=th;
  p.lift=typingLift(p,top+.024);if(p.inner)p.inner.position.y=p.lift;ch.scale.y=1+p.lift/.5;p.set('sit_typing');S.add(p.g);ppl.push(p);
  /* keyboard under the typing hands (fingertips on the middle rows), mouse by the right hand */
  if(p.typeAt){const kx=p.typeAt.x,kz=Math.min(.02,-.85+p.typeAt.z+.02);kb.forEach(k=>{k.position.x=kx;k.position.z=kz});mouse.position.set(kx-.34,mouse.position.y,kz+.01)}
  g.traverse(o=>pick.push(o));p.g.traverse(o=>pick.push(o));
  {const c=[[-.85,-1.3],[.85,-1.3],[-.85,.45],[.85,.45]].map(([u,w])=>loc(x,z,th,u,w)),xs=c.map(q=>q[0]),zs=c.map(q=>q[1]);obstacle(Math.min(...xs),Math.max(...xs),Math.min(...zs),Math.max(...zs))}
  const o={g,p,sx,st,col,title,phone,mug,mugAt:mug.position.clone(),working:false,stand:loc(x,z,th,0,1.4),seatAt:[px,pz],th,ox:x,oz:z,
    seated:true,away:false,busy:false,gen:0,next:0,relax:0};screenDraw(o,0);return o}

function wall(axis,fixed,from,to,wins,mat,frame,glass){const H=2.8,sill=.8,wt=2.3,W=2.3,T=.2;
  const seg=(a0,a1,y0,y1)=>{const len=a1-a0;if(len<=.001)return;const c=(a0+a1)/2,h=y1-y0;axis==='x'?mk(B(len,h,T),mat,c,y0+h/2,fixed):mk(B(T,h,len),mat,fixed,y0+h/2,c)};
  seg(from,to,0,sill);seg(from,to,wt,H);let a=from;
  wins.forEach(w=>{seg(a,w-W/2,sill,wt);a=w+W/2;
    const fr=(l,h,ox,oy)=>axis==='x'?mk(B(l,h,.08),frame,w+ox,oy,fixed+.02,S,false):mk(B(.08,h,l),frame,fixed+.02,oy,w+ox,S,false);
    fr(W,.06,0,sill+.03);fr(W,.06,0,wt-.03);fr(.06,wt-sill,-W/2+.03,(sill+wt)/2);fr(.06,wt-sill,W/2-.03,(sill+wt)/2);fr(.05,wt-sill,0,(sill+wt)/2);
    axis==='x'?mk(B(W,wt-sill,.02),glass,w,(sill+wt)/2,fixed,S,false):mk(B(.02,wt-sill,W),glass,fixed,(sill+wt)/2,w,S,false)});
  seg(a,to,sill,wt)}

function sky(){const [c,t]=canvasTex(1024,256),g=c.getContext('2d');
  skyDraw=night=>{const gr=g.createLinearGradient(0,0,0,256);(night?[['#0b1630',0],['#1c2c4c',.7],['#2a3550',1]]:[['#8fc1e3',0],['#dcecf4',.7],['#eef4f2',1]]).forEach(([k,o])=>gr.addColorStop(o,k));g.fillStyle=gr;g.fillRect(0,0,1024,256);
    let s=7;const r=()=>(s=s*16807%2147483647)/2147483647;for(let i=0;i<60;i++){const w=20+r()*50,h=40+r()*120,x=r()*1024;g.fillStyle=night?`rgba(20,28,44,${.8+r()*.2})`:`rgba(150,175,195,${.35+r()*.3})`;g.fillRect(x,256-h,w,h);
      if(night)for(let y=256-h+6;y<250;y+=9)for(let xx=x+4;xx<x+w-4;xx+=8)if(r()<.35){g.fillStyle=r()<.8?'#f6d58a':'#9fd3ff';g.fillRect(xx,y,4,4)}}
    t.needsUpdate=true};skyDraw(isDark());
  const m=new THREE.MeshBasicMaterial({map:t,toneMapped:false});const a=new THREE.Mesh(new THREE.PlaneGeometry(26,2.6),m);a.position.set(0,1.5,-10.2);S.add(a);const b=new THREE.Mesh(new THREE.PlaneGeometry(21,2.6),m);b.position.set(-12.2,1.5,.25);b.rotation.y=Math.PI/2;S.add(b)}

function plant(x,z,s,ry){put('potted_plant_01',x,0,z,ry||0,s||1);obstacle(x-.3,x+.3,z-.3,z+.3)}

/* pantry nook in the gap behind the back row: counter with coffee machine and kettle, fridge, water cooler, a
   standing table. Agents walk here on their breaks */
const PANTRY={counter:[[2.6,-8.45],[3.35,-8.45],[4.1,-8.45]],table:[[2.55,-7.4],[4.05,-7.4],[3.3,-6.66],[3.3,-8.14]],tc:[3.3,-7.4],cooler:[2.0,-8.5],cool:[1.95,-9.2]};
function pantry(){const white=M('#eeece6',{roughness:.5}),wood=M('#8a6a4a',{roughness:.45}),steel=M('#c7ccd0',{metalness:.9,roughness:.28}),dark=M('#1d2226',{roughness:.35,metalness:.3});
  mk(RB(2.3,.86,.6,.02),white,3.35,.43,-9.25);mk(RB(2.38,.04,.66,.01),wood,3.35,.88,-9.24);
  [2.75,3.35,3.95].forEach(x=>mk(B(.012,.6,.01),M('#9aa3a8'),x,.5,-8.94,S,false));
  /* coffee machine: body, drip tray, glowing buttons, a cup under the spout */
  mk(RB(.34,.42,.32,.03),dark,2.6,1.11,-9.33);mk(RB(.24,.03,.14,.01),steel,2.6,.915,-9.2,S,false);
  mk(B(.03,.03,.01),M('#2ec4b6',{emissive:new THREE.Color('#2ec4b6'),emissiveIntensity:2}),2.53,1.24,-9.165,S,false);mk(B(.03,.03,.01),M('#f2b134',{emissive:new THREE.Color('#f2b134'),emissiveIntensity:2}),2.6,1.24,-9.165,S,false);
  mk(CY(.035,.03,.07,14),M('#f4f4f2',{roughness:.25}),2.6,.965,-9.2,S,false);
  /* kettle, tea and sugar jars, fruit bowl */
  mk(CY(.08,.1,.2,18),steel,3.3,1.0,-9.3);mk(CY(.05,.05,.13,14),M('#d6127e',{roughness:.4}),3.6,.965,-9.38,S,false);mk(CY(.05,.05,.11,14),M('#1a9a8a',{roughness:.4}),3.73,.955,-9.38,S,false);
  mk(CY(.16,.09,.08,18),M('#f4f3ef',{roughness:.3}),4.15,.94,-9.3,S,false);[[-.05,0],[.05,.02],[0,-.05]].forEach(([dx,dz],i)=>mk(SPH(.045,10,8),M(['#f29a2e','#d0423a','#e8c547'][i],{roughness:.5}),4.15+dx,1.0,-9.3+dz,S,false));
  /* fridge */
  mk(RB(.6,1.75,.6,.03),M('#dfe3e6',{metalness:.5,roughness:.3}),4.85,.875,-9.25);mk(B(.02,.5,.03),steel,4.62,1.25,-8.94,S,false);mk(B(.6,.008,.01),M('#9aa3a8'),4.85,1.15,-8.945,S,false);
  /* water cooler with a blue bottle */
  mk(RB(.34,1.0,.34,.03),M('#f4f4f2',{roughness:.4}),PANTRY.cool[0],.5,PANTRY.cool[1]);
  mk(CY(.14,.14,.42,20),new THREE.MeshPhysicalMaterial({color:'#7fc4ee',roughness:.05,transparent:true,opacity:.55}),PANTRY.cool[0],1.23,PANTRY.cool[1],S,false);
  mk(B(.05,.04,.04),M('#2f6fb0'),PANTRY.cool[0]-.05,.86,PANTRY.cool[1]+.18,S,false);mk(B(.05,.04,.04),M('#d0423a'),PANTRY.cool[0]+.05,.86,PANTRY.cool[1]+.18,S,false);
  /* standing table */
  const [tx,tz]=PANTRY.tc;mk(CY(.38,.38,.04,28),wood,tx,1.05,tz);mk(CY(.035,.035,1.02,12),steel,tx,.52,tz);mk(CY(.24,.27,.03,24),steel,tx,.015,tz);
  obstacle(2.2,5.15,-9.6,-8.95);obstacle(1.78,2.12,-9.37,-9.03);obstacle(tx-.38,tx+.38,tz-.38,tz+.38)}

function build(){
  const parq=pbr('herringbone_parquet',[1,1]);['map','normalMap','roughnessMap'].forEach(k=>parq[k].repeat.set(11,9.5));
  const floorM=M('#efe6da',Object.assign({roughness:1,normalScale:new THREE.Vector2(.6,.6)},parq));
  const edge=M('#3a3f43',{roughness:.7});
  mk(B(23,.25,20),[edge,edge,floorM,edge,edge,edge],0,-.125,.25,S,false);
  const pl=pbr('white_plaster_02',[2,1]);const wallM=M('#f3f1ec',Object.assign({roughness:1},pl));
  const frame=M('#2c3135',{metalness:.8,roughness:.4});
  const glass=new THREE.MeshPhysicalMaterial({color:'#dfeff5',roughness:.04,metalness:0,transparent:true,opacity:.18,envMapIntensity:1.5});
  wall('x',-9.65,-11.5,11.5,[-8.5,-4.5,-.5,3.5,7.5],wallM,frame,glass);
  wall('z',-11.6,-9.75,10.25,[-5.5,-1,3.5],wallM,frame,glass);
  mk(B(23,.1,.24),M('#e9e6df',{roughness:.6}),0,.05,-9.53,S,false);mk(B(.24,.1,20),M('#e9e6df',{roughness:.6}),-11.48,.05,.25,S,false);
  sky();
  const fab=pbr('fabric_pattern_07',[3,3]);delete fab.map;
  const rug=(x1,x2,z1,z2,c,k)=>mk(B(x2-x1,.02,z2-z1),M(tint(c,k??.38),Object.assign({roughness:1},fab)),(x1+x2)/2,.01,(z1+z2)/2,S,false);
  rug(-9,1.5,-9.2,-4.6,ZN.orders[0]);rug(4.2,7.8,-9.2,-4.6,ZN.product[0]);rug(-11.3,-7.4,-3.6,3.2,ZN.returns[0]);rug(7.4,11.3,-3.6,3.2,ZN.money[0]);rug(-9,-1.5,4.2,8.3,ZN.trust[0]);rug(6,10,4.2,8.3,ZN.shared[0]);
  rug(1.6,4.15,-9.5,-6.3,'#c9a27a',.45);pantry();
  const panel=(x1,x2,z1,z2,h,c)=>{const w=Math.max(x2-x1,.08),d=Math.max(z2-z1,.08),x=(x1+x2)/2,z=(z1+z2)/2;mk(RB(w,h,d,.035),M(tint(c,.3),Object.assign({roughness:1},fab)),x,h/2,z);mk(B(w+.01,.025,d+.01),M('#b8bec3',{metalness:.9,roughness:.3}),x,h+.01,z,S,false);obstacle(x-w/2,x+w/2,z-d/2,z+d/2)};
  panel(-8.6,1.6,-8.6,-8.5,1.15,ZN.orders[0]);panel(4.8,7.2,-8.6,-8.5,1.15,ZN.product[0]);panel(-10.8,-10.7,-3.2,2.9,1.15,ZN.returns[0]);panel(10.7,10.8,-3.2,2.9,1.15,ZN.money[0]);panel(-8.6,-1.9,7.7,7.8,.75,ZN.trust[0]);panel(6.6,9.4,7.7,7.8,.75,ZN.shared[0]);
  /* cabin */
  glassM=new THREE.MeshPhysicalMaterial({color:'#ffffff',roughness:.06,metalness:0,transmission:HIGH?1:0,thickness:.02,ior:1.5,transparent:!HIGH,opacity:HIGH?1:.22});
  const alu=M('#b8bec3',{metalness:.9,roughness:.3});
  [[4,.05,0,-2],[.05,4,-2,0],[.05,4,2,0],[1.4,.05,-1.3,2],[1.4,.05,1.3,2]].forEach(([w,d,x,z])=>{mk(B(w,2.1,d),glassM,x,1.05,z,S,false);mk(B(w+.03,.05,d+.04),alu,x,2.1,z,S,false);mk(B(w+.03,.06,d+.04),alu,x,.03,z,S,false)});
  [[-2,-2],[2,-2],[-2,2],[2,2],[-.6,2],[.6,2]].forEach(([x,z])=>mk(B(.06,2.12,.06),alu,x,1.06,z,S,false));
  door=mk(B(1.2,2.02,.03),glassM,0,1.04,2.06,S,false);mk(CY(.012,.012,.5,8),alu,-.48,0,.03,door,false);
  obstacle(-2.05,2.05,-2.05,2.05);obstacle(-1.5,1.5,8.25,9.6);obstacle(2.5,6.0,5.25,7.4);
  mk(B(3.9,.01,3.9),M('#c9cfd2',Object.assign({roughness:1},fab)),0,.025,0,S,false);
  put('metal_office_desk',0,0,-1.15,0,[.9,DESKY,.85]);const lap=put('classic_laptop',.25,DESK_TOP,-1.25,Math.PI,.55);put('potted_plant_04',-.7,DESK_TOP,-1.35,0,1.2);
  const mc=chair(S);mc.position.set(0,0,-1.85);
  put('modern_arm_chair_01',-1.4,0,1.1,Math.PI*.75,.95);
  mk(RB(1.7,.95,.04,.01),M('#0c0f12',{roughness:.3}),0,1.55,-1.94,S,false);
  qc=document.createElement('canvas');qc.width=512;qc.height=288;qt=new THREE.CanvasTexture(qc);qt.colorSpace=THREE.SRGBColorSpace;
  const qm=new THREE.Mesh(new THREE.PlaneGeometry(1.6,.88),new THREE.MeshStandardMaterial({color:'#000',emissive:'#fff',emissiveMap:qt,emissiveIntensity:1.3,roughness:.25}));qm.position.set(0,1.55,-1.915);S.add(qm);drawQueue(0,0);
  /* desks */
  AG.forEach((a,i)=>{Object.assign(a,desk(a.at[0],a.at[1],a.f,ZN[a.z][0],i,'agent',a.short),{c:ZN[a.z][0],n:0,t:0,state:'At desk'});a.g.userData.a=a;a.p.g.userData.a=a});
  HUM=Object.assign(desk(8,6,'front',ZN.shared[0],7,'human','Human support'),{id:'human',name:'Human support desk',short:'Human desk',c:ZN.shared[0],z:'shared',scope:'People who take over legal, safety, fraud and churn-risk cases with the full history.',n:0,t:0,state:'Idle'});HUM.g.userData.a=HUM;HUM.p.g.userData.a=HUM;
  /* reception */
  mk(RB(2.8,1.05,.7,.06),M('#f4f3ef',{roughness:.35}),0,.525,8.6);mk(RB(3,.05,.9,.02),M('#8a6a4a',{roughness:.45}),0,1.07,8.62);mk(B(2.82,.06,.01),M('#d6127e',{emissive:new THREE.Color('#d6127e'),emissiveIntensity:.6}),0,.8,8.245,S,false);
  put('classic_laptop',.6,1.095,8.75,0,.45);
  rec=makePerson('rec',3);rec.g.position.set(0,0,9.3);rec.g.rotation.y=Math.PI;rec.set('idle');S.add(rec.g);ppl.push(rec);
  /* lounge, shelves, wall decor, plants */
  put('sofa_03',3.4,0,6.95,Math.PI,.75);put('modern_coffee_table_01',3.4,0,5.9,Math.PI/2,1);put('modern_arm_chair_01',5.35,0,5.8,-Math.PI/2,.95);
  put('steel_frame_shelves_02',-11.2,0,-3.25,Math.PI/2,.9);put('steel_frame_shelves_02',-11.2,0,1.25,Math.PI/2,.9);
  put('wall_clock',-2.5,1.95,-9.54,0,1.2);put('hanging_picture_frame_01',-6.5,1.6,-9.54,0,1);put('hanging_picture_frame_01',5.5,1.6,-9.54,0,1);
  [[-10.5,-8.7,1.1],[10.4,-8.7,1.1],[-10.5,9,1],[10.4,9,1],[2.2,8.8,.85],[-2.2,8.8,.85],[5.4,-4.2,.8],[-5.6,-4.2,.8],[1.4,6.9,.8]].forEach(([x,z,s],i)=>plant(x,z,s,i));
  /* manager */
  mgr=makePerson('manager',0);mgr.g.position.set(MSEAT[0],0,MSEAT[1]);S.add(mgr.g);mgr.set('sit_idle');ppl.push(mgr);
  mgr.lift=typingLift(mgr,DESK_TOP+.05);if(mgr.inner)mgr.inner.position.y=mgr.lift;mc.scale.y=1+mgr.lift/.5;
  /* the laptop goes where his hands type: its keys sit 4 cm toward the screen from the laptop's middle */
  if(mgr.typeAt){lap.position.x=MSEAT[0]+mgr.typeAt.x;lap.position.z=MSEAT[1]+mgr.typeAt.z-.02;LAPTOP.set(lap.position.x,.95,lap.position.z)}
  MPH=mkPhone(S,-.36,DESK_TOP,-1.42);MOB=MPH.hs;
  ring=new THREE.Mesh(new THREE.TorusGeometry(.42,.025,8,48),new THREE.MeshBasicMaterial({color:0xd6127e,transparent:true,opacity:.85}));ring.rotation.x=-Math.PI/2;ring.position.y=.04;mgr.g.add(ring);
}

/* merge everything that never moves into one mesh per material: ~1500 draw calls -> ~150.
   People, phones (handsets lift), the sliding door and see-through materials stay separate. */
function bake(){S.updateMatrixWorld(true);const skip=new Set(),mark=o=>o&&o.traverse(x=>skip.add(x));
  ppl.forEach(p=>mark(p.g));mark(door);mark(MPH.g);[...AG,HUM].forEach(a=>{mark(a.phone.g);mark(a.mug)});
  const groups=new Map();
  S.traverse(o=>{if(!o.isMesh||skip.has(o)||o.isSkinnedMesh||Array.isArray(o.material)||o.material.transparent||o.material===glassM||o.matrixWorld.determinant()<0)return;
    const g=o.geometry,key=[o.material.uuid,o.castShadow,o.receiveShadow,!!g.index,Object.keys(g.attributes).sort().join()].join('|');
    (groups.get(key)||groups.set(key,[]).get(key)).push(o)});
  for(const list of groups.values()){if(list.length<2)continue;
    const geo=mergeGeometries(list.map(o=>{const c=o.geometry.clone();c.applyMatrix4(o.matrixWorld);return c}));if(!geo)continue;
    const m=new THREE.Mesh(geo,list[0].material);m.castShadow=list[0].castShadow;m.receiveShadow=list[0].receiveShadow;S.add(m);
    list.forEach(o=>o.parent.remove(o))}
  pick.length=0;S.traverse(o=>{if(o.isMesh)pick.push(o)})}

/* ================= labels ================= */
const L=[];const label=(html,obj,y,cls,col)=>{const e=document.createElement('div');e.className='lbl '+(cls||'');e.innerHTML=html;if(col)e.style.setProperty('--z',col);labs.append(e);const l={e,obj,y};L.push(l);return l};
const fixedPt=(x,y,z)=>{const o=new THREE.Object3D();o.position.set(x,y,z);S.add(o);return o};
let say;const setSay=t=>{say.e.textContent=t};
const unlabel=l=>{const i=L.indexOf(l);if(i>=0)L.splice(i,1);l.e.remove()};
function makeLabels(){[...AG,HUM].forEach(a=>{a.lbl=label('<em></em><i><s></s></i>',a.p.g,a.id==='deliv'?2.9:a.id==='sec'?2.5:2.05,'',a.c);a.lbl.e.firstChild.textContent=a.short});
  label('Manager cabin',fixedPt(0,2.5,-2),'room');label('Pantry',fixedPt(3.3,2.2,-8.9),'room');label('Reception',fixedPt(0,1.6,8.6),'room');say=label('',mgr.g,2.3,'say');say2=label('',mgr.g,1.75,'say');
  $('#legend').innerHTML=Object.values(ZN).map(([c,n])=>`<span><i style="background:${c}"></i>${n}</span>`).join('')}

/* ================= motion ================= */
let SP=1,SKIP=matchMedia('(prefers-reduced-motion: reduce)').matches,CINE=!SKIP,camBusy=false,atHome=true;const anims=[];
const sleep=ms=>new Promise(r=>setTimeout(r,SKIP?Math.min(ms,250)/SP:ms/SP));
/* round each corner of a route into a gentle arc, so people curve instead of pivoting on the spot */
function smooth(p,pts,r=.95){const a=[[p.g.position.x,p.g.position.z],...pts],out=[];
  for(let i=1;i<a.length;i++){const P=a[i];if(i===a.length-1){out.push(P);break}
    const A=a[i-1],B=a[i+1],da=Math.hypot(P[0]-A[0],P[1]-A[1]),db=Math.hypot(B[0]-P[0],B[1]-P[1]);if(da<1e-3||db<1e-3)continue;
    const rr=Math.min(r,da*.45,db*.45),p1=[P[0]+(A[0]-P[0])/da*rr,P[1]+(A[1]-P[1])/da*rr],p2=[P[0]+(B[0]-P[0])/db*rr,P[1]+(B[1]-P[1])/db*rr];
    for(let k=0;k<=8;k++){const t=k/8,u=1-t;out.push([u*u*p1[0]+2*u*t*P[0]+t*t*p2[0],u*u*p1[1]+2*u*t*P[1]+t*t*p2[1]])}}
  return out}
const pathLen=(p,pts)=>{let L=0,[x,z]=[p.g.position.x,p.g.position.z];pts.forEach(q=>{L+=Math.hypot(q[0]-x,q[1]-z);[x,z]=q});return L};
/* turn on the spot toward a point (smooth, not a snap) */
function turnTo(p,x,z){const ty=Math.atan2(x-p.g.position.x,z-p.g.position.z);if(SKIP){p.g.rotation.y=ty;return Promise.resolve()}
  return new Promise(res=>anims.push({k:'turn',p,ty,res,left:2}))}
const endOf=e=>typeof e==='function'?e():e||'idle';
/* vk scales the pace: below 1 for a stroll to the pantry, 1 for a brisk walk back to the desk */
async function walk(p,pts,end,st='walk',vk=1){if(!pts.length)return;
  if(SKIP){const q=pts[pts.length-1];p.g.position.set(q[0],0,q[1]);p.set(endOf(end));return}
  const q=pts[0],ty=Math.atan2(q[0]-p.g.position.x,q[1]-p.g.position.z);let df=ty-p.g.rotation.y;df=Math.atan2(Math.sin(df),Math.cos(df));
  const tk=p._wk|0;if(Math.abs(df)>1.1)await turnTo(p,q[0],q[1]);
  if((p._wk|0)!==tk)return; /* stopped while turning: a newer move owns this person now */
  p.set(st);await new Promise(res=>anims.push({k:'walk',p,pts:pts.slice(),v:0,vk,left:pathLen(p,pts),res}));if((p._wk|0)!==tk)return;p.setRate&&p.setRate(1);p.set(endOf(end))}
/* turn to an absolute heading (a seated agent swivelling a little toward a visitor) */
const turnY=(p,ty)=>SKIP?(p.g.rotation.y=ty,Promise.resolve()):new Promise(res=>anims.push({k:'turn',p,ty,res,left:2}));
/* cancel whatever walk or turn a person is doing, and any one-shot clip they are waiting on */
function stopMoves(p){p._wk=(p._wk|0)+1;for(let i=anims.length-1;i>=0;i--){const n=anims[i];if(n.p===p&&(n.k==='walk'||n.k==='turn')){anims.splice(i,1);n.res()}}p.setRate&&p.setRate(1);p.settle&&p.settle()}

/* ----- routes: furniture is a list of boxes on the floor plan. A route goes straight when the line is clear,
   otherwise through the aisle waypoints (shortest path over the ones that can see each other) */
const OBS=[];function obstacle(x1,x2,z1,z2){OBS.push([x1,x2,z1,z2])}
const NODES=[[-6.2,-3.3],[-3.5,-3.3],[0,-3.3],[3.2,-3.3],[6.2,-3.3],[6.2,-.2],[6.2,3.4],[3.2,3.4],[0,3.4],[-3.5,3.4],[-6.2,3.4],[-6.2,-.2],
  [3.2,-5.6],[2.3,-6.7],[4.3,-6.7],[2.3,-8.15],[4.3,-8.15],[0,2.9]];
function clear(a,b,m=.26){const dx=b[0]-a[0],dz=b[1]-a[1];
  for(const [x1,x2,z1,z2] of OBS){let t0=0,t1=1,hit=true;const ps=[-dx,dx,-dz,dz],qs=[a[0]-(x1-m),(x2+m)-a[0],a[1]-(z1-m),(z2+m)-a[1]];
    for(let k=0;k<4&&hit;k++){if(ps[k]===0){if(qs[k]<0)hit=false}else{const t=qs[k]/ps[k];if(ps[k]<0){if(t>t1)hit=false;else if(t>t0)t0=t}else{if(t<t0)hit=false;else if(t<t1)t1=t}}}
    if(hit&&t1-t0>1e-6)return false}
  return true}
function route(a,b){if(clear(a,b))return [b];const P=[a,...NODES,b],N=P.length,d=Array(N).fill(1e9),pr=Array(N).fill(-1),done=Array(N).fill(false);d[0]=0;
  for(;;){let u=-1;for(let i=0;i<N;i++)if(!done[i]&&d[i]<1e9&&(u<0||d[i]<d[u]))u=i;if(u<0||u===N-1)break;done[u]=true;
    for(let w=1;w<N;w++)if(!done[w]){const c=d[u]+Math.hypot(P[w][0]-P[u][0],P[w][1]-P[u][1]);if(c<d[w]&&clear(P[u],P[w])){d[w]=c;pr[w]=u}}}
  if(pr[N-1]<0)return [b];const out=[];for(let w=N-1;w>0;w=pr[w])out.unshift(P[w]);return out}
let PG;
function fly(a,b,col,ms){return new Promise(res=>{const e=mk(PG,M(col,{side:THREE.DoubleSide,roughness:.6}),a.x,a.y,a.z,S,false);anims.push({k:'fly',e,a:a.clone(),b:b.clone(),t:0,d:(SKIP?250:ms)/1000,res})})}
/* rel: pos/tgt are offsets from that object, and the camera stays locked on it after the move (the pacing manager) */
let camLock=null;const _c1=new THREE.Vector3(),_c2=new THREE.Vector3();
function camTo(pos,tgt,ms,home=false,rel=null){if(!CINE||SKIP)return Promise.resolve();intro=0;atHome=home;camLock=null;
  for(let i=anims.length-1;i>=0;i--)if(anims[i].k==='cam'||anims[i].k==='chase'){const o=anims.splice(i,1)[0];o.res()}
  return new Promise(res=>anims.push({k:'cam',p0:cam.position.clone(),t0:ctl.target.clone(),p1:pos.clone(),t1:tgt.clone(),rel,t:0,d:ms/1000,res}))}
const camHome=()=>camTo(HOME.clone().add(HT).sub(V(0,0,.5)),HT,1400,true);

const CAB=V(0,1.8,0),REC=V(0,1.4,8.6);

/* ================= ui ================= */
const tasks=[];let stat={chats:0,ms:0,jobs:0,hum:0},sel=null;
function renderTasks(){$('#noTasks').style.display=tasks.length?'none':'';$('#tasks').innerHTML=tasks.slice(0,9).map(t=>`<li class="${t.s==='Done'?'done':''}"><i style="background:${t.a.c}"></i><span>${t.u?'<b class="urg">Urgent</b> ':''}${t.a.short}${t.id?' · '+t.id:''}</span><small>${t.s}</small></li>`).join('')}
function setTask(t,s){t.s=s;t.a.state=s==='Done'?'At desk':s;renderTasks();if(sel===t.a)insp(sel)}
function insp(a){sel=a;const avg=a.n?(a.t/a.n/1000).toFixed(1)+'s':'–';$('#insp').innerHTML=`<span class="tag" style="color:${a.c};background:${'#'+tint(a.c,.85).getHexString()}"><i></i>${ZN[a.z][1]}</span><h3></h3><p></p><dl><div><dt>Jobs today</dt><dd>${a.n}</dd></div><div><dt>Avg time</dt><dd>${avg}</dd></div><div style="grid-column:1/-1"><dt>Status</dt><dd style="font-size:16px">${a.state}</dd></div></dl>`;$('#insp h3').textContent=a.name;$('#insp p').textContent=a.scope}
function stats(){$('#sChats').textContent=stat.chats;$('#sAvg').textContent=stat.chats?(stat.ms/stat.chats/1000).toFixed(1)+'s':'–';$('#sJobs').textContent=stat.jobs;$('#sHum').textContent=stat.hum;drawQueue(stat.chats,stat.jobs)}
function step(i){[...$('#tl').children].forEach((li,j)=>{li.className=j<i?'past':j===i?'on':''})}
const msgs=$('#msgs');
function msg(cls,text){const d=document.createElement('div');d.className='m '+cls;d.textContent=text;msgs.append(d);msgs.scrollTop=msgs.scrollHeight;return d}
function card(a,r){const d=document.createElement('div');d.className='m card';d.innerHTML=`<span class="tag" style="color:${a.c};background:${'#'+tint(a.c,.85).getHexString()}"><i></i>${a.short} desk</span><h3>${r.h}</h3>${r.b}`+(r.a?`<div class="acts">${r.a.map(x=>`<button type="button">${x}</button>`).join('')}</div>`:'');msgs.append(d);msgs.scrollTop=msgs.scrollHeight;return d}
msgs.addEventListener('click',e=>{const b=e.target.closest('.acts button');if(!b)return;if(b._act){b.closest('.acts').querySelectorAll('button').forEach(x=>x.disabled=true);submit(b.textContent,b._act)}else submit(b.textContent)});
function classify(text){const t=text.toLowerCase();let hits=AG.map(a=>{let i=1e9;a.kw.forEach(k=>{const j=t.indexOf(k);if(j>=0&&j<i)i=j});return {a,i}}).filter(h=>h.i<1e9);
  hits.sort((x,y)=>(x.a.id==='esc')-(y.a.id==='esc')||x.i-y.i);
  return {list:hits.map(h=>h.a),hand:hits.some(h=>h.a.id==='esc')&&/legal|lawyer|hacked|unauthori|stolen|fraud|unsafe/.test(t)}}

/* ===== live mode: the AutoGen backend decides the routing and writes the answer ===== */
function liveCard(r,a){const d=document.createElement('div');d.className='m card live';const col=a?a.c:r.escalated?ZN.shared[0]:INK;
  const tag=document.createElement('span');tag.className='tag';tag.style.color=col;tag.style.background='#'+tint(col,.85).getHexString();tag.innerHTML='<i></i>';
  tag.append(a?a.short+' desk':r.active_agent.label);d.append(tag);
  const p=document.createElement('p');p.className='reply';p.textContent=r.reply;d.append(p);
  if(r.handoff){const h=document.createElement('dl');h.className='opt';[['Ticket',r.handoff.ticket_id],['Team',r.handoff.queue.replace(/_/g,' ')],['Reply in','~'+r.handoff.eta_minutes+' min']].forEach(([k,v])=>{const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=k;dd.textContent=v;h.append(dt,dd)});d.append(h)}
  if(r.suggested_actions&&r.suggested_actions.length){const box=document.createElement('div');box.className='acts';
    const cnt={};r.suggested_actions.forEach(s=>cnt[s.label]=(cnt[s.label]||0)+1);
    r.suggested_actions.forEach(s=>{const b=document.createElement('button');b.type='button';const ref=s.payload&&(s.payload.order_id||s.payload.sku);
      b.textContent=cnt[s.label]>1&&ref?`${s.label} ${ref}`:s.label;b._act=s;box.append(b)});d.append(box)}
  msgs.append(d);msgs.scrollTop=msgs.scrollHeight;return d}
/* desk close-up from the agent's front-side, high enough to look past the monitor, on the side with more room */
function closeUp(a,ms=1300){const [cx,cz]=a.seatAt,dx=a.stand[0]-cx,dz=a.stand[1]-cz,l=Math.hypot(dx,dz),ux=dx/l,uz=dz/l,px=-uz,pz=ux,sd=(cx*px+cz*pz)>0?-1:1;
  return camTo(V(cx+ux*1.9+px*sd*1.9,1.85,cz+uz*1.9+pz*sd*1.9),V(cx+ux*.3,.95,cz+uz*.3),ms)}
/* the seated manager, from his left-front so the laptop on his right doesn't hide him */
const camMgr=(ms=900)=>camTo(V(-1.15,1.8,2.05),V(.1,1.12,0),ms,false,mgr.g);
/* close-up of someone away from their desk, from their front-side; stays with them as they walk back */
/* a camera that stays in front of someone (standing, or walking toward it), a little to one side. It turns with
   them gently, and never ends up outside the room or inside furniture: angles around their heading are tested
   against the walls and the floor plan, and the first clear one wins (keeping the current one while it stays clear) */
const CAMROOM=[-11.2,11.3,-9.3,10],TALL=[[4.5,5.2,-9.6,-8.9]];
function camSpot(x,z,from){if(x<CAMROOM[0]||x>CAMROOM[1]||z<CAMROOM[2]||z>CAMROOM[3])return false;
  for(const [x1,x2,z1,z2] of OBS)if(x>x1-.15&&x<x2+.15&&z>z1-.15&&z<z2+.15)return false;
  for(const [x1,x2,z1,z2] of TALL){for(let k=1;k<8;k++){const u=from[0]+(x-from[0])*k/8,w=from[1]+(z-from[1])*k/8;if(u>x1&&u<x2&&w>z1&&w<z2)return false}}return true}
const CHASE_A=[.45,-.45,.2,-.2,.8,-.8,0,1.2,-1.2,1.7,-1.7],CHASE_D=[2.4,1.9,1.5];
function chasePick(n){const g=n.p.g,x=g.position.x,z=g.position.z,ok=(a,d)=>camSpot(x+Math.sin(n.h+a)*d,z+Math.cos(n.h+a)*d,[x,z]);
  if(n.a!==undefined&&ok(n.a,n.d))return;for(const d of CHASE_D)for(const a of CHASE_A)if(ok(a,d)){n.a=a;n.d=d;return}n.a=0;n.d=1.2}
function chaseStep(n,dt){const g=n.p.g;let df=g.rotation.y-n.h;df=Math.atan2(Math.sin(df),Math.cos(df));n.h+=df*Math.min(1,dt*1.6);
  if((n.pk-=dt)<=0){n.pk=.2;chasePick(n)}
  const sit=n.p.state&&n.p.state.startsWith('sit');n.ty+=((sit?1.0:1.32)-n.ty)*Math.min(1,dt*3);
  const D=_c1.set(g.position.x+Math.sin(n.h+n.a)*n.d,sit?1.55:1.72,g.position.z+Math.cos(n.h+n.a)*n.d),T=_c2.set(g.position.x,n.ty,g.position.z);
  if(n.t<1){const k=ease(n.t);cam.position.lerpVectors(n.p0,D,k);ctl.target.lerpVectors(n.t0,T,k)}
  else{cam.position.lerp(D,Math.min(1,dt*2.5));ctl.target.lerp(T,Math.min(1,dt*4))}}
function closePerson(p,ms=1300){if(!CINE||SKIP)return Promise.resolve();intro=0;atHome=false;camLock=null;
  for(let i=anims.length-1;i>=0;i--)if(anims[i].k==='cam'||anims[i].k==='chase'){const o=anims.splice(i,1)[0];o.res()}
  return new Promise(res=>{const n={k:'chase',p,p0:cam.position.clone(),t0:ctl.target.clone(),h:p.g.rotation.y,ty:1.32,pk:0,t:0,d:ms/1000,res};chasePick(n);anims.push(n)})}

/* ================= phone calls =================
   The manager stays in his chair and phones each routed desk. The agent answers wherever they are: at the desk, or
   on a break, and then walks straight back. When an agent finishes, they ring the manager back. The camera follows
   whoever is talking. High-priority cases are briefed in person: the manager gets up and walks over. */
let MOB=null,MPH=null;
const LAPTOP=V(.25,.95,-1.25),MSEAT=[0,-1.66],CAB_OUT=[[1.25,-1.66],[1.25,1.1],[0,1.55],[0,2.9]];
let mgrSeated=true,mgrBack=Promise.resolve();
function holdPhone(p=mgr,m=MOB){const h=p.hand;if(!h||!m)return false;h.add(m);m.position.set(.02,.085,.035);m.rotation.set(-.2,0,Math.PI/2);
  h.getWorldScale(m.scale);m.scale.set(1/m.scale.x,1/m.scale.y,1/m.scale.z);return true}
const mobDesk=()=>{MPH.cradle.add(MOB);MOB.position.set(0,0,0);MOB.rotation.set(0,0,0);MOB.scale.set(1,1,1)};
const phoneHome=a=>{const h=a.phone.hs;a.phone.cradle.add(h);h.position.set(0,0,0);h.rotation.set(0,0,0);h.scale.set(1,1,1)};
const atSeat=a=>Math.hypot(a.p.g.position.x-a.seatAt[0],a.p.g.position.z-a.seatAt[1])<.35;
/* high priority: stand up, walk to each desk, brief the agent face to face, then walk back and sit down.
   Resolves once the last briefing is done; mgrBack resolves when he is back in his chair (call-backs wait for it) */
async function mgrVisit(list,brief){let seated;mgrBack=new Promise(r=>seated=r);let last=[0,2.9];
  try{mgrSeated=false;holdPhone();await mgr.once('sit_to_stand',1.8);
    camTo(V(2.4,3.4,4.6),V(0,1.1,0),1100,false,mgr.g);
    await walk(mgr,smooth(mgr,CAB_OUT,.45),'walk','walk');
    for(const a of list){const sx=sideOf(a,last),aisle=lp(a,sx*1.15,1.3),spot=lp(a,sx*1.05,-.4);
      await walk(mgr,smooth(mgr,route(here(mgr),aisle),.5),'idle','walk');
      await a.ready;                                   /* an agent coming back from a break gets there first */
      await walk(mgr,[spot],'idle','walk',.6);await turnTo(mgr,a.seatAt[0],a.seatAt[1]);
      const want=Math.atan2(spot[0]-a.seatAt[0],spot[1]-a.seatAt[1]);let df=want-a.th;df=Math.atan2(Math.sin(df),Math.cos(df));
      turnY(a.p,a.th+Math.max(-.6,Math.min(.6,df)));await closeUp(a,1000);
      mgr.set('talk');setSay(brief(a));await sleep(2000);mgr.set('idle');setSay('');
      a.p.set('sit_talk');bubble(who(a),'Understood, on it right now.');await sleep(1600);hush();
      turnY(a.p,a.th);startWork(a);last=aisle;await walk(mgr,[aisle],'idle','walk',.7)}
  }catch(e){console.warn('manager visit',e)}
  (async()=>{try{await walk(mgr,smooth(mgr,[...route(last,[0,2.9]),[0,1.55],[1.25,1.1],[1.25,-1.66],MSEAT],.45),'text_walk','text_walk');
    await turnY(mgr,0);mobDesk();await mgr.once('stand_to_sit',1.6)}finally{mgr.g.position.set(MSEAT[0],0,MSEAT[1]);mgr.set('sit_idle');mgrSeated=true;seated()}})()}
/* who's on each end of a call: the manager (mobile from his desk), or an agent (at the desk, or wherever they are) */
const who=x=>x==='mgr'?{p:mgr,hs:MOB,cam:camMgr,lbl:null,name:'Manager',
    dial:()=>{if(!holdPhone())toEar(who('mgr'));mgr.set(mgr.act&&mgr.act.sit_phone?'sit_phone':'sit_talk')},
    pick:()=>who('mgr').dial(),
    end:()=>{mobDesk();mgr.set('sit_typing')}}
  :{p:x.p,hs:x.phone.hs,cam:ms=>atSeat(x)?closeUp(x,ms):closePerson(x.p,ms),lbl:x.lbl,a:x,name:x.short,
    dial:()=>deskPick(x),pick:()=>deskPick(x),
    end:()=>{if(atSeat(x)){phoneHome(x);x.p.set('sit_typing');x.ready=Promise.resolve()}else{pocket(x);x.ready=bringBack(x)}}};
function deskPick(x){if(atSeat(x)){if(!holdPhone(x.p,x.phone.hs))toEar(who(x));x.p.set(x.p.act&&x.p.act.sit_phone?'sit_phone':'sit_talk')}
  else{stopMoves(x.p);holdPhone(x.p,x.phone.hs);x.p.set('phone')}}
/* phone at the ear on the camera side. Placed in world space from the person's facing, then converted to the head
   bone's frame: every Mixamo rig orients its head bone differently, so bone-local offsets don't carry over */
const _q=new THREE.Quaternion(),_e=new THREE.Euler();
function toEar(E){const h=E.p.head;if(!h)return;const th=E.p.g.rotation.y,fx=Math.sin(th),fz=Math.cos(th),lx=Math.cos(th),lz=-Math.sin(th);
  h.updateWorldMatrix(true,false);const hp=new THREE.Vector3().setFromMatrixPosition(h.matrixWorld);
  const sd=((cam.position.x-hp.x)*lx+(cam.position.z-hp.z)*lz)>=0?1:-1,mob=E.hs===MOB,up=RIG?(mob?.1:.07):0,side=mob?.1:.105,fwd=mob?.03:.06;
  const wp=V(hp.x+lx*sd*side+fx*fwd,hp.y+up,hp.z+lz*sd*side+fz*fwd);
  const wq=new THREE.Quaternion().setFromEuler(mob?_e.set(-.15,th+sd*(Math.PI/2-.55),0,'YXZ'):_e.set(.8,th,0,'YXZ'));
  h.add(E.hs);E.hs.position.copy(h.worldToLocal(wp));h.getWorldQuaternion(_q);E.hs.quaternion.copy(_q.invert().multiply(wq));
  h.getWorldScale(E.hs.scale);E.hs.scale.set(1/E.hs.scale.x,1/E.hs.scale.y,1/E.hs.scale.z)}
function hangUp(E){E.hs===MOB?mobDesk():phoneHome(E.a)}
const talk=(E,on)=>{const st=E.p.state||'';E.p.set(SEATED(st)?(on?'sit_talk':'sit_idle'):(on?'talk':'idle'))};
const RINGG=new THREE.RingGeometry(.09,.115,40);
function ringAt(E,col,quiet){const at=new THREE.Vector3(),inHand=E.a&&E.hs.parent;if(inHand)E.hs.getWorldPosition(at);else at.copy(E.p.g.position).setY(1.05);
  const ms=[0,1,2].map(i=>{const m=new THREE.Mesh(RINGG,new THREE.MeshBasicMaterial({color:col,transparent:true,depthWrite:false,side:THREE.DoubleSide}));m.rotation.x=-Math.PI/2;m.position.copy(at).add(V(0,.05,0));S.add(m);return m});
  !quiet&&E.lbl&&E.lbl.e.classList.add('ring');const n={k:'ring',ms,t:0,hs:inHand?E.hs:null,obj:inHand?null:E.p.g};anims.push(n);
  return ()=>{const i=anims.indexOf(n);if(i>=0)anims.splice(i,1);ms.forEach(m=>{S.remove(m);m.material.dispose()});if(n.hs)n.hs.rotation.z=0;E.lbl&&E.lbl.e.classList.remove('ring')}}
const PULSE=new THREE.SphereGeometry(.07,12,8);
function callLine(F,T,col){const a=F.p.g.position.clone().setY(1.7),b=T.p.g.position.clone().setY(1.45),m=a.clone().lerp(b,.5);m.y+=1.2+a.distanceTo(b)*.12;
  const c=new THREE.QuadraticBezierCurve3(a,m,b),ln=new THREE.Line(new THREE.BufferGeometry().setFromPoints(c.getPoints(48)),new THREE.LineDashedMaterial({color:col,dashSize:.16,gapSize:.1,transparent:true,opacity:.85}));
  ln.computeLineDistances();S.add(ln);const ps=[0,1].map(()=>{const e=new THREE.Mesh(PULSE,new THREE.MeshBasicMaterial({color:col}));S.add(e);return e});
  const n={k:'line',c,ps,t:0};anims.push(n);
  return ()=>{const i=anims.indexOf(n);if(i>=0)anims.splice(i,1);[ln,...ps].forEach(o=>{S.remove(o);o.geometry!==PULSE&&o.geometry.dispose();o.material.dispose()})}}
let say2;const bubble=(E,t)=>{if(E.p===mgr){setSay(t);return}say2.obj=E.p.g;say2.e.textContent=t};
const hush=()=>{setSay('');say2.e.textContent=''};
async function call(from,to,lineFrom,lineTo,col){const F=who(from),T=who(to);col=col||(to.c||from.c||'#d6127e');
  await Promise.all([F.cam(650),F.ready&&F.ready()]);F.dial?F.dial():(toEar(F),talk(F,true));bubble(F,'Calling '+T.name+'…');
  const stopLine=callLine(F,T,col),stopRing=ringAt(T,col);
  await sleep(350);T.cam(850);await sleep(1100);stopRing();
  T.pick?T.pick():(toEar(T),talk(T,true));bubble(F,lineFrom);await sleep(1300);bubble(T,lineTo);await sleep(1300);
  hush();stopLine();for(const E of [F,T])E.end?E.end():(hangUp(E),talk(E,false))}

/* ================= email =================
   The normal way work moves: the manager writes an email at his laptop, it flies to the desk and opens on the
   agent's monitor (or pings their mobile if they're on a break, and they head back). The agent replies the same way.
   Phone calls are kept for urgent cases. */
const envM={};let ENVG,ENVF;
function envelope(col){ENVG=ENVG||RB(.26,.012,.17,.004);ENVF=ENVF||B(.15,.004,.014);envM.w=envM.w||M('#fbfaf5',{roughness:.6});envM[col]=envM[col]||M(col,{roughness:.5});
  const g=new THREE.Group();g.add(new THREE.Mesh(ENVG,envM.w));[-1,1].forEach(s=>{const f=new THREE.Mesh(ENVF,envM[col]);f.position.set(s*.062,.008,-.03);f.rotation.y=s*.6;g.add(f)});
  g.scale.setScalar(1.6);S.add(g);return g}
const sendMail=(a,b,col,ms)=>new Promise(res=>{const e=envelope(col);e.position.copy(a);anims.push({k:'fly',e,a:a.clone(),b:b.clone(),t:0,d:(SKIP?250:ms)/1000,res})});
const deskScreen=a=>{const [x,z]=lp(a,0,-.05);return V(x,1.08,z)};
async function emailTo(a,subj){const E=who(a);mgr.set('sit_typing');setSay('Emailing '+a.short+'…');await camMgr(650);await sleep(1100);setSay('');
  const atDesk=atSeat(a),to=atDesk?deskScreen(a):a.p.g.position.clone().setY(1.3);
  E.cam(1100);await sendMail(LAPTOP,to,a.c,1100);a.mail=subj;screenDraw(a,0);a.lbl.e.classList.add('mail');
  if(atDesk){a.p.set('sit_typing');bubble(E,'New email from the manager');await sleep(1400);hush()}
  else{stopMoves(a.p);a.p.set('idle');const stop=ringAt(E,a.c,true);await sleep(500);stop();holdPhone(a.p,a.phone.hs);   /* the mobile buzzes: they read it */
    a.p.set(a.p.act.text_stand?'text_stand':'idle');bubble(E,'Email from the manager. Heading back.');await sleep(1800);hush()}
  a.lbl.e.classList.remove('mail');a.ready=atDesk?Promise.resolve():bringBack(a,'walk_text')}   /* reads it on the way, pockets the phone at the desk */
async function emailBack(a){const E=who(a);await E.cam(800);a.p.set('sit_typing');bubble(E,'Replying to the manager');await sleep(1200);hush();
  camMgr(1100);await sendMail(deskScreen(a),LAPTOP,a.c,1100);mgr.set('sit_typing');setSay('Reply from '+a.short);await sleep(1100);setSay('')}

/* a job is assigned by email (urgent: by phone and in person); work starts once the agent is in their chair */
function assign(a,id,urgent){a._t={a,id,s:atSeat(a)?'Assigned':'Heading back',u:urgent};tasks.unshift(a._t);renderTasks();a._t0=performance.now()}
function startWork(a){step(3);a.mail=null;a.lbl.e.classList.add('work');a.working=true;a.p.set('sit_typing');setTask(a._t,'Working');
  if(anims.indexOf(a._busy)<0){a._busy={k:'busy',a,t:0};anims.push(a._busy)}}
function finishWork(a){const i=anims.indexOf(a._busy);if(i>=0)anims.splice(i,1);a.lbl.e.querySelector('s').style.width='100%';
  a.lbl.e.classList.remove('work');a.working=false;a.p.set('sit_typing');screenDraw(a,0);a.lbl.e.classList.add('ok');setTimeout(()=>a.lbl.e.classList.remove('ok'),1600);
  const ms=performance.now()-a._t0;a.n++;a.t+=ms;stat.jobs++;setTask(a._t,'Done');stats()}
/* emails out (urgent: phone the ones away from their desk, then brief everyone in person), work, report back.
   waitDone(a) resolves when that agent's job is finished */
async function dispatch(list,id,waitDone,urgent){
  list.forEach(a=>{claim(a);assign(a,id,urgent)});
  if(urgent){
    for(const a of list)if(!atSeat(a))await call('mgr',a,`${a.short}, urgent case. Please come back to your desk.`,'Coming right now.',a.c);
    for(const a of list)a.ready=a.ready||Promise.resolve();
    await mgrVisit(list,a=>`${a.short}, priority case. Please take it first.`)}
  else{const subj=id?'Case '+id:'New customer case';
    for(const a of list){await emailTo(a,list.length>1&&a!==list[0]?subj+' (your part)':subj);a.ready.then(()=>startWork(a))}}
  for(const a of list){await a.ready;await Promise.all([waitDone(a),sleep(1500)]);finishWork(a);await mgrBack;
    if(urgent)await call(a,'mgr','Done, here is what I found.','Thanks!',a.c);else await emailBack(a);release(a)}}
async function toHuman(from){const F=from||'mgr';step(3);msg('sys','This needs a person. '+(from?'The escalation desk':'The manager')+' is calling human support.');
  await call(F,HUM,'Can you take this case? It needs a person.','Yes, I have it.',ZN.shared[0]);
  HUM.n++;stat.hum++;HUM.lbl.e.classList.add('ok');setTimeout(()=>HUM.lbl.e.classList.remove('ok'),1600);HUM.p.set('sit_typing');stats()}
/* answer lands: camera on the manager, then the chat card is brought into view */
async function deliver(show){step(4);await camMgr(700);bubble(who('mgr'),'Sending the answer');const d=show();await sleep(900);hush();
  if(d){d.classList.add('flash');const r=d.getBoundingClientRect();if(r.top<0||r.bottom>innerHeight)d.scrollIntoView({behavior:'smooth',block:'nearest'});setTimeout(()=>d.classList.remove('flash'),2200)}
  camHome();if(mgrSeated)mgr.set('sit_idle')}
/* a new question: the receptionist passes it on, the manager reads it at his laptop (after sitting back down, if
   he was out on a visit) */
async function mgrRead(){rec.once&&rec.once(rec.act&&rec.act.wave2&&Math.random()<.5?'wave2':'give',1.4).then(()=>{if(rec.state==='give'||rec.state==='wave2')rec.set('idle')});await mgrBack;mgr.set('sit_typing')}

/* ================= office life =================
   Between jobs the specialists type at their desks, lean back for a breather, fetch water, go for chai in a small
   group, or wander over to a neighbour's desk for a chat. A call from the manager cuts any of it short: they answer
   wherever they are and walk back to their desk. Bumping an agent's gen counter cancels whatever script was running. */
const nowS=()=>performance.now()/1000;
const lp=(a,u,w)=>loc(a.ox,a.oz,a.th,u,w);
const sideOf=(a,pt)=>((pt[0]-a.ox)*Math.cos(a.th)-(pt[1]-a.oz)*Math.sin(a.th))>=0?1:-1;
const here=p=>[p.g.position.x,p.g.position.z];
const setAct=(a,s)=>{if(a.busy)return;a.state=s;if(sel===a)insp(a)};
const URGENT=/urgent|asap|immediately|hacked|fraud|unauthori|stolen|legal|lawyer|court|police|ridiculous|unacceptable|furious|worst|!!/i;
const SMALL=[['Chai?','Yes please, I need one.'],['Busy morning?','Three refunds before ten!'],['Cricket tonight?','Wouldn’t miss it.'],['Lunch at one?','Sure, the biryani place.'],
  ['Seen the new dashboard?','Yes, much faster.'],['Weekend plans?','A trip to Ooty.'],['Strong coffee today.','Just how I like it.'],['That last customer was lovely.','Nice change!'],['Ready for the sale rush?','As ready as I’ll be.']];
const _wq=new THREE.Quaternion();
/* the agent's own desk mug goes in the left hand, upright, and comes back to the desk afterwards */
function holdMug(a,right){const p=a.p,h=right?p.hand:p.lHand,mid=right?p.rMid:p.lMid;if(!h)return;p.g.updateWorldMatrix(true,true);const wp=h.getWorldPosition(new THREE.Vector3());if(mid)wp.lerp(mid.getWorldPosition(_sv),.9);
  h.add(a.mug);a.mug.position.copy(h.worldToLocal(wp));h.getWorldQuaternion(_wq);a.mug.quaternion.copy(_wq.invert().multiply(_q.setFromEuler(_e.set(0,p.g.rotation.y,0))));
  h.getWorldScale(a.mug.scale);a.mug.scale.set(1/a.mug.scale.x,1/a.mug.scale.y,1/a.mug.scale.z)}
const mugHome=a=>{if(a.mug.parent===a.g)return;a.g.add(a.mug);a.mug.position.copy(a.mugAt);a.mug.quaternion.identity();a.mug.scale.set(1,1,1)};
const hasMug=a=>a.mug.parent!==a.g;
const pocket=a=>{const h=a.phone.hs;h.parent&&h.parent.remove(h)};
/* the manager's call: drop whatever they were doing. At (or half out of) the chair they stay seated */
function claim(a){a.busy=true;a.gen++;a.state='New job';if(sel===a)insp(a);stopMoves(a.p);a.relax=0;a.chat=false;a.ready=null;
  if(atSeat(a)){a.p.g.position.set(a.seatAt[0],0,a.seatAt[1]);a.seated=true;a.away=false;mugHome(a);phoneHome(a);a.p.set('sit_typing');turnY(a.p,a.th)}
  else a.p.set('idle')}
function release(a){a.busy=false;a.state='At desk';a.next=nowS()+8+Math.random()*14;if(sel===a)insp(a)}
async function standUp(a,g){if(a.seated){a.seated=false;a.relax=0;await a.p.once('sit_to_stand',1.7);if(g!==a.gen)return false}pocket(a);return true}
/* out from behind the desk on the side facing the destination, then along the aisles */
async function leaveDesk(a,dest,g,mug){if(!await standUp(a,g))return false;
  if(Math.random()<.25&&a.p.act.stretch){setAct(a,'Stretching');await a.p.once('stretch',1.25);if(g!==a.gen)return false}if(mug)holdMug(a);
  const sx=sideOf(a,dest),side=lp(a,sx*1.15,-.62),aisle=lp(a,sx*1.15,1.3);
  await walk(a.p,smooth(a.p,[side,aisle,...route(aisle,dest)],.5),'idle','walk',.72);return g===a.gen}
/* from wherever they are back into the chair: mug and phone go back on the desk */
async function goBack(a,g,vk=.72,st='walk'){if(!atSeat(a)){const from=a.exit||here(a.p),sx=sideOf(a,from),side=lp(a,sx*1.15,-.62),aisle=lp(a,sx*1.15,1.3);
    const pts=[...(a.exit?[a.exit]:[]),...route(from,aisle),side,a.seatAt];a.exit=null;
    await walk(a.p,smooth(a.p,pts,.5),'idle',st,vk);if(g!==a.gen)return false}
  pocket(a);await turnY(a.p,a.th);if(g!==a.gen)return false;mugHome(a);phoneHome(a);
  await a.p.once('stand_to_sit',1.6);if(g!==a.gen)return false;a.seated=true;a.away=false;a.p.set('sit_typing');return true}
async function bringBack(a,st){const g=++a.gen;a.state='Heading back';if(sel===a)insp(a);if(st!=='walk_text')a.p.set('idle');await goBack(a,g,1,st&&a.p.act[st]?st:'walk');a.away=false}
const pose=(a,t)=>a.p.set(a.seated?(t?'sit_talk':'sit_idle'):(t?'talk':'idle'));
/* small talk: alternate who speaks, with a bubble over the speaker; mugs come up between lines */
async function chatter(conv){const b=label('',mgr.g,2.5,'chat');let k=Math.floor(Math.random()*SMALL.length),turn=0;
  const live=()=>[...conv.m].filter(([a,g])=>a.gen===g).map(([a])=>a),say=(a,t)=>{b.obj=a.p.g;b.y=(a.lbl?a.lbl.y:2.05)+.45;b.e.textContent=t};
  try{while(nowS()<conv.end){const m=live();if(conv.min&&m.length<conv.min)break;
      if(m.length<2){m.forEach(a=>{if(hasMug(a)&&Math.random()<.4)drink(a)});await sleep(1500);continue}
      const A=m[turn%m.length],Bp=m[(turn+1)%m.length],pr=SMALL[k++%SMALL.length];turn++;
      pose(A,1);say(A,pr[0]);await sleep(2400);if(live().includes(A))pose(A,0);b.e.textContent='';
      if(!live().includes(Bp))continue;await sleep(300);
      pose(Bp,1);say(Bp,pr[1]);await sleep(2400);if(live().includes(Bp))pose(Bp,0);b.e.textContent='';
      if(A.seated&&live().includes(A)&&Math.random()<.45){playOnce(A,'sit_laugh',1.1,'sit_idle');await sleep(2600)}
      for(const a of live())if(hasMug(a)&&!a.seated&&Math.random()<.5)drink(a);
      await sleep(1800+Math.random()*1600)}}
  finally{unlabel(b);conv.end=Math.min(conv.end,nowS())}}
/* the new Mixamo clips. Drinking: standing, the left hand (holding the mug) comes up to the mouth.
   Sitting Drinking: the right hand picks the mug up off the desk, drinks, puts it back. Sitting Laughing: a listener
   cracks up at a neighbour's line. Each is played once and hands back to the pose that was running */
const playOnce=(a,clip,rate,after)=>{if(!a.p.act[clip])return Promise.resolve(false);const g=a.gen;
  return a.p.once(clip,rate).then(()=>{if(a.p.state===clip&&a.gen===g)a.p.set(after);return a.gen===g})};
const drink=a=>a.p.act.drink?playOnce(a,'drink',1.15,'idle'):(a.p.sip(),sleep(2600));
async function deskDrink(a){const p=a.p,t0=nowS();a.relax=t0+12;setAct(a,'Coffee at the desk');
  const done=playOnce(a,'sit_drink',1,'sit_typing');let got=false;
  while(p.state==='sit_drink'){const t=p.cur.time;if(!got&&t>3){holdMug(a,true);got=true}if(got&&t>7.9){mugHome(a);break}await sleep(100)}
  mugHome(a);await done;if(a.relax&&!a.busy){a.relax=nowS()+.5}}
let pantryOn=false,coolerOn=false;
/* chai run: two or three colleagues, each to a spot at the counter, then to the standing table to talk */
function coffeeRun(group){pantryOn=true;let left=group.length;const conv={m:new Map(),end:0};
  group.forEach((a,i)=>pantryTrip(a,PANTRY.counter[i],PANTRY.table[i],conv,i).finally(()=>{if(--left===0)pantryOn=false}))}
async function pantryTrip(a,c,t,conv,i){const g=++a.gen,ok=()=>g===a.gen;a.away=true;setAct(a,'Chai break');
  await sleep(300+i*900);if(!ok())return;
  if(!await leaveDesk(a,c,g,true))return;
  await turnY(a.p,Math.PI);if(!ok())return;
  await a.p.once('give',1.5);if(!ok())return;a.p.set('idle');
  await walk(a.p,smooth(a.p,route(c,t),.35),'idle','walk',.6);if(!ok())return;
  await turnTo(a.p,PANTRY.tc[0],PANTRY.tc[1]);if(!ok())return;
  if(conv.m.size&&a.p.act.wave2&&!hasMug(a))await playOnce(a,'wave2',1,'idle');
  conv.m.set(a,g);if(!conv.end){conv.end=nowS()+18+Math.random()*12;chatter(conv)}
  while(ok()&&nowS()<conv.end)await sleep(400);conv.m.delete(a);if(!ok())return;
  a.p.set('idle');await sleep(250+i*700);if(!ok())return;setAct(a,'Heading back');if(await goBack(a,g))setAct(a,'At desk')}
async function waterTrip(a){const g=++a.gen,ok=()=>g===a.gen;a.away=true;coolerOn=true;setAct(a,'Getting water');
  try{if(!await leaveDesk(a,PANTRY.cooler,g,true))return;await turnTo(a.p,PANTRY.cool[0],PANTRY.cool[1]);if(!ok())return;
    await a.p.once('give',1.5);if(!ok())return;a.p.set('idle');
    for(let k=0;k<2;k++){await drink(a);if(!ok())return;a.p.set('idle');await sleep(1200);if(!ok())return}}
  finally{coolerOn=false}
  setAct(a,'Heading back');if(await goBack(a,g))setAct(a,'At desk')}
/* walk over to a neighbour's desk; the neighbour swivels toward them and they chat */
async function deskVisit(a,n){const g=++a.gen,gn=++n.gen,ok=()=>g===a.gen&&n.gen===gn;a.away=true;n.chat=true;
  setAct(a,'Chatting with '+n.short);setAct(n,'Chatting with '+a.short);
  const sx=sideOf(n,a.seatAt),nA=lp(n,sx*1.15,1.3),spot=lp(n,sx*1.05,-.45);
  try{if(await leaveDesk(a,nA,g,false)&&ok()){await walk(a.p,[spot],'idle','walk',.6);a.exit=nA;
      if(ok()){await turnTo(a.p,n.seatAt[0],n.seatAt[1]);if(ok()&&a.p.act.wave2)await playOnce(a,'wave2',1,'idle');
        const want=Math.atan2(spot[0]-n.seatAt[0],spot[1]-n.seatAt[1]);let df=want-n.th;df=Math.atan2(Math.sin(df),Math.cos(df));turnY(n.p,n.th+Math.max(-.6,Math.min(.6,df)));
        const conv={m:new Map([[a,g],[n,gn]]),end:nowS()+12+Math.random()*8,min:2};chatter(conv);
        while(ok()&&nowS()<conv.end)await sleep(400);conv.end=0}}}
  finally{if(n.gen===gn){n.chat=false;turnY(n.p,n.th);n.p.set('sit_typing');setAct(n,'At desk');n.next=nowS()+20+Math.random()*30}}
  if(g!==a.gen)return;a.p.set('idle');setAct(a,'Heading back');if(await goBack(a,g))setAct(a,'At desk')}
/* every second or so: maybe start one new activity. At most 4 of the 10 desks are away at once */
let LIFE=true,mgrNext=0,recNext=0;
function lifeTick(){if(!LIFE||SKIP||!RIG||document.hidden)return;const t=nowS();
  for(const a of AG)if(a.relax&&t>a.relax&&!a.busy&&a.seated&&!a.chat){a.relax=0;a.p.set('sit_typing');setAct(a,'At desk')}
  if(!busy&&mgrSeated&&t>mgrNext){mgrNext=t+10+Math.random()*14;mgr.set(mgr.state==='sit_typing'?'sit_idle':'sit_typing')}
  if(t>recNext&&rec.state!=='give'){recNext=t+6+Math.random()*10;rec.set(rec.state==='talk'?'idle':Math.random()<.4?'talk':'idle')}
  const free=AG.filter(a=>!a.busy&&!a.away&&!a.chat&&a.seated&&!a.relax),away=AG.filter(a=>a.away).length;
  const a=free.find(x=>t>=x.next);if(!a)return;a.next=t+25+Math.random()*40;
  const dist=(x,y)=>Math.hypot(x.ox-y.ox,x.oz-y.oz),near=k=>free.filter(b=>b!==a&&dist(a,b)<9).sort((b,c)=>dist(a,b)-dist(a,c)).slice(0,k);
  const r=Math.random();
  if(r<.12&&a.p.act.sit_drink&&!hasMug(a)){deskDrink(a);return}
  if(away>=4||r<.24){a.p.set('sit_idle');a.relax=t+5+Math.random()*5;setAct(a,'Taking a breather');return}
  if(r<.5&&!pantryOn){const mates=near(Math.random()<.5?2:1);mates.forEach(b=>b.next=t+40+Math.random()*40);coffeeRun([a,...mates]);return}
  if(r<.7&&!coolerOn){waterTrip(a);return}
  const n=near(1)[0];if(n&&dist(a,n)<5){deskVisit(a,n);return}
  a.p.set('sit_idle');a.relax=t+5+Math.random()*4;setAct(a,'Taking a breather')}

/* demo mode: local keyword routing and sample answers */
async function run(text){const t0=performance.now();msg('you',text);
  const {list,hand}=classify(text),num=(text.match(/#?(\d{4,6})/)||[0,'4821'])[1];
  step(0);const up=mgrRead();await fly(REC,CAB,'#d6127e',700);
  step(1);camMgr();setSay('Reading…');const note=msg('sys','The manager is reading your question…');await up;await sleep(900);setSay('');
  if(!list.length){note.textContent='The manager answered this one directly.';await deliver(()=>msg('bot',"I can help with orders, deliveries, returns, payments, sizing, coupons and account security. Tell me a little more, like your order number."));step(5);stat.chats++;stat.ms+=performance.now()-t0;stats();return}
  const urgent=hand||list.some(a=>a.id==='esc')||URGENT.test(text);
  note.textContent='Routed to: '+list.map(a=>a.name).join(', ')+'.'+(urgent?' High priority: the manager is going over in person.':'');step(2);
  await dispatch(list,'#'+num,()=>sleep(1400+Math.random()*900),urgent);
  if(hand)await toHuman(AG.find(a=>a.id==='esc'));
  await deliver(()=>{let last;list.forEach(a=>{card(a,REPLY[a.id](num));last=msgs.lastElementChild});
    if(hand)msg('bot','Priya from our human support team has your case, with this chat and the order history attached. Expect a reply in under 5 minutes.');
    return msg('bot',list.length>1?`That's everything: ${list.map(a=>a.short).join(', ')} worked on this together. Anything else?`:'Anything else I can help with?')});
  stat.chats++;stat.ms+=performance.now()-t0;stats();step(5)}

/* live mode: routing and progress stream from POST /chat/stream */
async function runLive(text,action){const t0=performance.now();msg('you',text);
  const defer=()=>{let r;const p=new Promise(x=>r=x);p.res=r;return p};
  const routed=defer(),done={},doneP=id=>done[id]||(done[id]=defer());let handoff=false;
  const req=chatStream(action?'':text,action,ev=>{
    if(ev.type==='routed')routed.res(ev.agents.map(x=>x.id));
    else if(ev.type==='agent_done')doneP(ev.agent).res();
    else if(ev.type==='handoff'){handoff=true;routed.res([])}});
  req.then(()=>{routed.res(null);Object.values(done).forEach(p=>p.res())},()=>routed.res(null));
  step(0);const up=mgrRead();await fly(REC,CAB,'#d6127e',700);
  step(1);camMgr();setSay('Reading…');const note=msg('sys','The manager is reading your question…');
  const tw=Date.now(),tk=setInterval(()=>{const sec=Math.round((Date.now()-tw)/1000);if(sec>=4)note.textContent=`The manager is reading your question… ${sec}s`},1000);
  const ids=await routed;await up;clearInterval(tk);setSay('');
  const num=(text.match(/ORD-\d+/i)||[''])[0].toUpperCase();
  const list=[...new Set(ids||[])].map(id=>AG.find(a=>a.id===BID[id])).filter(Boolean);
  if(list.length){const urgent=list.some(a=>a.id==='esc')||URGENT.test(text);
    note.textContent='Routed to: '+list.map(a=>a.name).join(', ')+'.'+(urgent?' High priority: the manager is going over in person.':'');step(2);
    const back=Object.fromEntries(list.map(a=>[a.id,Object.keys(BID).find(k=>BID[k]===a.id)]));
    // the final answer resolves every pending desk too, so a missed event can never stall the office
    await dispatch(list,num,a=>Promise.race([doneP(back[a.id]),req.catch(()=>{})]),urgent)}
  let r;try{r=await req}catch(e){hush();note.textContent='Could not reach the support service ('+e.message+'). Is the backend running on port 8000?';list.forEach(a=>{if(a.working)finishWork(a);if(a.busy)release(a)});camHome();if(mgrSeated)mgr.set('sit_idle');step(5);return}
  if(!list.length)note.textContent=r.escalated||handoff?'The manager sent this straight to a person.':'The manager answered this one directly.';
  if(r.escalated){const esc=list.find(a=>a.id==='esc');await toHuman(esc||null)}
  await deliver(()=>liveCard(r,r.escalated?null:list.find(a=>a.id===BID[r.active_agent.id])||list[0]));
  stat.chats++;stat.ms+=performance.now()-t0;stats();step(5)}

const queue=[];let busy=false;
async function submit(text,action){text=(text||'').trim();if(!text&&!action)return;queue.push([text,action||null]);if(busy)return;busy=true;
  await ready;LIVE=await liveP;
  while(queue.length){const [t,a]=queue.shift();await (LIVE?runLive(t,a):run(t))}busy=false}

/* ================= loop ================= */
const clock=new THREE.Clock(),v=new THREE.Vector3();let fr=0,intro=0,follow=false;const IN=V(-14,30,36);
const size=()=>{const w=box.clientWidth,h=box.clientHeight;if(!w||!h)return;R.setSize(w,h,false);if(comp)comp.setSize(w,h);cam.aspect=w/h;cam.updateProjectionMatrix();
  const tn=Math.tan(cam.fov*Math.PI/360),dist=Math.max(13.2/(tn*cam.aspect),11.5/tn);HOME.set(0,21,22).normalize().multiplyScalar(dist);ctl.maxDistance=dist*1.6;
  /* only re-frame the overview: a resize during a close-up (chat growing, scrollbar) must not yank the camera away */
  if(!follow&&!intro&&!camBusy&&atHome){cam.position.copy(HOME).add(ctl.target).sub(V(0,0,.5))}};
const ease=k=>k<.5?4*k*k*k:1-Math.pow(-2*k+2,3)/2;
let skipOdd=false;
function tick(){requestAnimationFrame(tick);
  /* nothing moving but idle breathing: draw every other frame (30 fps) to spare integrated GPUs and battery */
  const idle=!HIGH&&!anims.length&&!intro&&!follow&&!ctlActive;if(idle&&(skipOdd=!skipOdd))return;
  const tS=performance.now();const dt=Math.min(clock.getDelta(),.05),now=clock.elapsedTime;camBusy=false;
  for(let i=anims.length-1;i>=0;i--){const n=anims[i];
    if(n.k==='walk'){const g=n.p.g,ws=n.p.state,base=RIG?(RIG.speed[ws]||RIG.walkSpeed):3.2,vmax=base*(RIG?(ws==='walk'?1.3:1.1):1)*(n.vk||1);
      /* look a little ahead on the path for heading, ease in at the start, ease out on arrival, slow down in turns */
      let ah=n.pts[Math.min(2,n.pts.length-1)];const hx=ah[0]-g.position.x,hz=ah[1]-g.position.z;let df=Math.atan2(hx,hz)-g.rotation.y;df=Math.atan2(Math.sin(df),Math.cos(df));
      const arrive=Math.min(1,Math.max(.22,Math.sqrt(n.left/1.1))),turn=1-Math.min(.45,Math.abs(df)*.5),vt=vmax*Math.min(arrive,turn);
      n.v+=(vt-n.v)*Math.min(1,dt*SP*(vt>n.v?2.6:5));let st=n.v*SP*dt;
      if(Math.hypot(hx,hz)>.02)g.rotation.y+=df*Math.min(1,dt*SP*4);
      n.p.setRate&&n.p.setRate(Math.max(.45,n.v/base));
      while(st>0&&n.pts.length){const tg=n.pts[0],dx=tg[0]-g.position.x,dz=tg[1]-g.position.z,d=Math.hypot(dx,dz);
        if(d<=st){g.position.x=tg[0];g.position.z=tg[1];n.pts.shift();st-=d;n.left-=d}else{g.position.x+=dx/d*st;g.position.z+=dz/d*st;n.left-=st;st=0}}
      if(!n.pts.length){anims.splice(i,1);n.res()}}
    else if(n.k==='turn'){const g=n.p.g;let df=n.ty-g.rotation.y;df=Math.atan2(Math.sin(df),Math.cos(df));const m=Math.min(Math.abs(df),dt*SP*(1.2+Math.abs(df)*3));g.rotation.y+=Math.sign(df)*m;
      n.left-=dt;if(Math.abs(df)<.02||n.left<0){g.rotation.y=n.ty;anims.splice(i,1);n.res()}}
    else if(n.k==='fly'){n.t+=dt*SP/n.d;const k=Math.min(n.t,1);v.lerpVectors(n.a,n.b,k);v.y+=Math.sin(k*Math.PI)*2;if(v.distanceToSquared(n.e.position)>1e-6)n.e.lookAt(v);n.e.position.copy(v);if(k>=1){S.remove(n.e);anims.splice(i,1);n.res()}}
    else if(n.k==='ring'){n.t+=dt;if(n.obj)n.ms.forEach(m=>{m.position.x=n.obj.position.x;m.position.z=n.obj.position.z});n.ms.forEach((m,j)=>{const k=((n.t*1.4+j/3)%1);m.scale.setScalar(1+k*3.2);m.material.opacity=(1-k)*.9});if(n.hs)n.hs.rotation.z=Math.sin(n.t*55)*.12}
    else if(n.k==='line'){n.t+=dt*SP;n.ps.forEach((e,j)=>e.position.copy(n.c.getPoint((n.t*.9+j*.5)%1)))}
    else if(n.k==='busy'){n.t+=dt*SP;n.a.lbl.e.querySelector('s').style.width=(18+((n.t*38)%82)).toFixed(0)+'%'}
    else if(n.k==='chase'){camBusy=true;if(ctlActive)continue;const was=n.t<1;n.t+=dt/n.d;chaseStep(n,dt);if(was&&n.t>=1)n.res()}
    else if(n.k==='cam'){camBusy=true;n.t+=dt/n.d;const k=ease(Math.min(n.t,1));const P1=n.rel?_c1.copy(n.rel.position).add(n.p1):n.p1,T1=n.rel?_c2.copy(n.rel.position).add(n.t1):n.t1;
      cam.position.lerpVectors(n.p0,P1,k);ctl.target.lerpVectors(n.t0,T1,k);if(n.t>=1){anims.splice(i,1);if(n.rel)camLock={rel:n.rel,p:n.p1,t:n.t1};n.res()}}}
  if(camLock&&!camBusy&&!ctlActive){cam.position.copy(camLock.rel.position).add(camLock.p);ctl.target.copy(camLock.rel.position).add(camLock.t)}
  fr++;ppl.forEach((p,i)=>p.update(dt,now,SP,i));
  if(HIGH||fr%3===0)R.shadowMap.needsUpdate=true;
  if(fr%3===0)[...AG,HUM].forEach(a=>{if(a.working)screenDraw(a,now)});
  ring.scale.setScalar(1+Math.sin(now*3)*.07);
  const near=Math.hypot(mgr.g.position.x,mgr.g.position.z-2)<2;door.position.x+=((near?1.25:0)-door.position.x)*Math.min(1,dt*6);
  if(intro){intro+=dt/2.6;const k=ease(Math.min(intro,1));cam.position.lerpVectors(IN,HOME,k);if(intro>=1)intro=0}
  if(follow){v.set(mgr.g.position.x,1,mgr.g.position.z);const d=v.clone().sub(ctl.target).multiplyScalar(.08);ctl.target.add(d);cam.position.add(d)}
  ctl.update();const tR=performance.now();comp&&HIGH?comp.render():R.render(S,cam);pf.rms+=performance.now()-tR;
  const tL=performance.now();
  const W=box.clientWidth,H=box.clientHeight;
  for(const l of L){l.obj.getWorldPosition(v);v.y+=l.y;v.project(cam);const vis=v.z<1&&Math.abs(v.x)<1.1&&Math.abs(v.y)<1.1;
    if(vis!==l.vis){l.vis=vis;l.e.style.visibility=vis?'':'hidden'}
    if(vis){const tf=`translate(-50%,-100%) translate(${Math.round((v.x+1)/2*W)}px,${Math.round((1-v.y)/2*H)}px)`;if(tf!==l.tf){l.tf=tf;l.e.style.transform=tf}}}
  pf.lms+=performance.now()-tL;pf.ms+=performance.now()-tS;perf(dt,idle)}
/* keep it smooth: measure real frame rate and trade resolution (then effects) for speed, and back */
let pf={t:0,n:0,good:0,bad:0,ms:0,rms:0,lms:0};const fpsEl=Q.has('fps')?Object.assign(document.createElement('div'),{className:'fps'}):null;if(fpsEl)box.append(fpsEl);
function perf(dt,idle){if(document.hidden)return;pf.t+=dt;pf.n+=idle?2:1;if(pf.t<1.5)return;const fps=pf.n/pf.t,cpu=pf.ms/pf.n,rcpu=pf.rms/pf.n,lcpu=pf.lms/pf.n;pf.t=0;pf.n=0;pf.ms=0;pf.rms=0;pf.lms=0;
  if(fpsEl)fpsEl.textContent=`${fps.toFixed(0)} fps · ${(DPR*100).toFixed(0)}% res · ${HIGH?'high':'fast'}${IGPU?' · iGPU':''} · ${cpu.toFixed(1)}ms js (render ${rcpu.toFixed(1)}, labels ${lcpu.toFixed(1)}) · ${R.info.render.calls} calls · ${(R.info.render.triangles/1000).toFixed(0)}k tris`;
  if(fps<48){pf.good=0;if(++pf.bad>=2){pf.bad=0;if(DPR>.8){DPR=Math.max(.75,DPR-.15);R.setPixelRatio(DPR);size()}else if(HIGH)setQ(false,true)}}
  else if(fps>57){pf.bad=0;if(++pf.good>=4&&DPR<dprCap()){pf.good=0;DPR=Math.min(dprCap(),DPR+.1);R.setPixelRatio(DPR);size()}}
  else{pf.bad=0;pf.good=0}}

/* ================= controls ================= */
const spd=(v2,s,btn)=>{SP=v2;SKIP=s;['#sp1','#sp2','#spS'].forEach(x=>$(x).setAttribute('aria-pressed',x===btn))};
$('#sp1').onclick=()=>spd(1,false,'#sp1');$('#sp2').onclick=()=>spd(2,false,'#sp2');$('#spS').onclick=()=>spd(1,true,'#spS');
if(SKIP)spd(1,true,'#spS');
$('#follow').onclick=()=>{follow=!follow;$('#follow').setAttribute('aria-pressed',follow)};
$('#cine').setAttribute('aria-pressed',CINE);$('#cine').onclick=()=>{CINE=!CINE;$('#cine').setAttribute('aria-pressed',CINE)};
const setQ=(h,auto)=>{HIGH=h;$('#qual').setAttribute('aria-pressed',h);$('#qual').textContent=h?'High quality':'Fast mode';DPR=dprCap();R.setPixelRatio(DPR);
  const sz=h?4096:2048;if(sun.shadow.mapSize.x!==sz){sun.shadow.map&&sun.shadow.map.dispose();sun.shadow.map=null;sun.shadow.mapSize.set(sz,sz)}
  if(auto)msg('sys','Switched to Fast mode to keep the animation smooth on this device.');
  if(glassM){glassM.transmission=h?1:0;glassM.transparent=!h;glassM.opacity=h?1:.22;glassM.needsUpdate=true}if(h&&!comp)post();size()};
$('#qual').onclick=()=>setQ(!HIGH);
$('#theme').onclick=()=>{const d=!isDark();document.documentElement.dataset.theme=d?'dark':'light';try{localStorage.setItem('hq-theme',d?'dark':'light')}catch(e){}};bg();
$('#reset').onclick=()=>{follow=false;$('#follow').setAttribute('aria-pressed',false);for(let i=anims.length-1;i>=0;i--)if(anims[i].k==='chase')anims.splice(i,1)[0].res();anims.filter(n=>n.k==='cam').forEach(n=>{n.t=1});cam.position.copy(HOME).add(HT).sub(V(0,0,.5));ctl.target.copy(HT);atHome=true;camLock=null};
let ctlActive=false;ctl.addEventListener('end',()=>{ctlActive=false});ctl.addEventListener('start',()=>{ctlActive=true;intro=0;atHome=false;camLock=null;for(let i=anims.length-1;i>=0;i--)if(anims[i].k==='cam'||anims[i].k==='chase'){const n=anims.splice(i,1)[0];n.res()}});
$('#f').addEventListener('submit',e=>{e.preventDefault();submit($('#q').value);$('#q').value=''});
const setPresets=l=>{const box=$('#presets');box.textContent='';l.forEach(p=>{const b=document.createElement('button');b.type='button';b.textContent=p;box.append(b)})};setPresets(PRE);
$('#presets').addEventListener('click',e=>{const b=e.target.closest('button');if(b)submit(b.textContent)});
const ray=new THREE.Raycaster(),pt=new THREE.Vector2();let down=null;
R.domElement.addEventListener('pointerdown',e=>{down=[e.clientX,e.clientY]});
R.domElement.addEventListener('pointerup',e=>{if(!down||Math.hypot(e.clientX-down[0],e.clientY-down[1])>5)return;const r=R.domElement.getBoundingClientRect();pt.set((e.clientX-r.left)/r.width*2-1,-(e.clientY-r.top)/r.height*2+1);ray.setFromCamera(pt,cam);
  const h=ray.intersectObjects(pick,false)[0];if(!h)return;let o=h.object,a=null;while(o&&!a){a=o.userData.a;o=o.parent}
  if(!a)a=[...AG,HUM].sort((x,y)=>x.p.g.position.distanceTo(h.point)-y.p.g.position.distanceTo(h.point))[0];insp(a)});

/* ================= start ================= */
(async()=>{
  PG=new THREE.BufferGeometry();PG.setAttribute('position',new THREE.Float32BufferAttribute([0,0,.3,-.22,0,-.2,0,-.07,-.2,0,0,.3,0,-.07,-.2,.22,0,-.2],3));PG.computeVertexNormals();
  const pm=new THREE.PMREMGenerator(R);S.environment=pm.fromScene(new RoomEnvironment(R),.04).texture;pm.dispose();const envP=Promise.resolve();
  await Promise.all(['metal_office_desk','desk_lamp_arm_01','potted_plant_01','potted_plant_04','sofa_03','modern_coffee_table_01','steel_frame_shelves_02','office_notepads','binder_notebook','wall_clock','classic_laptop','hanging_picture_frame_01','modern_arm_chair_01'].map(model));
  try{RIG=await loadRig()}catch(e){console.warn('rigged people failed, using simple figures',e);RIG=null}
  build();makeLabels();await envP;
  /* only things big enough to matter cast shadows: halves the shadow pass on integrated GPUs */
  {const ws=new THREE.Vector3();S.updateMatrixWorld(true);let off=0;S.traverse(o=>{if(!o.isMesh||!o.castShadow||o.isSkinnedMesh)return;const g=o.geometry;g.boundingSphere||g.computeBoundingSphere();
    if(g.boundingSphere.radius*o.getWorldScale(ws).x<.3){o.castShadow=false;off++}})}
  bake();
  if(HIGH)post();
  $('#qual').setAttribute('aria-pressed',HIGH);$('#qual').textContent=HIGH?'High quality':'Fast mode';
  const ro=new ResizeObserver(size);ro.observe(box);size();
  intro=SKIP?0:.0001;tick();insp(AG[0]);stats();
  AG.forEach((a,i)=>{a.state='At desk';a.next=nowS()+3+i*2.2+Math.random()*5});setInterval(lifeTick,1100);
  ld.classList.add('gone');
  LIVE=await liveP;readyRes();
    msg('bot','Hi! Ask about an order, a refund, a payment or your account. The manager will send your question to the right desk.');
  if(!RIG)msg('sys','Showing simple figures. Realistic people load once their model files are added.');
  if(LIVE){setPresets(PRE_LIVE);msg('sys','Connected to the support agents. Answers come from the live backend.')}
  else{msg('sys','Demo mode: the support backend is not running, so answers are samples. Start it on port 8000 and reload.');setTimeout(()=>submit(PRE[0]),2800)}
})();
