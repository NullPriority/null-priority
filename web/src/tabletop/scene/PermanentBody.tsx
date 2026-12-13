import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import { CanvasTexture, Color, Float32BufferAttribute, Group, MeshBasicMaterial, SRGBColorSpace, type ShaderMaterial } from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import type { BattlefieldAbilityBadge } from "../../CardConditions";
import type { CardPlacement } from "./boardLayout";
import { hash } from "./atlas/motionMath";

const miss=()=>undefined;
const pearl="#ffedc9";
function enamel(glyph: string) {
  if (/^(flying|reach|vigilance)$/.test(glyph)) return "#ace9ff";
  if (/^(trample|infect|toxic)/.test(glyph)) return "#b7f293";
  if (/^(haste|menace|first-strike|double-strike|battle-cry)/.test(glyph)) return "#ffb282";
  if (/^(shroud|deathtouch|fear|shadow)/.test(glyph)) return "#e5c4ff";
  if (/^(hexproof|ward)/.test(glyph)) return "#77ffe3";
  return pearl;
}

function badgeKey(b:BattlefieldAbilityBadge) { return b.glyph || b.keyword; }
export function visiblePucks(list: readonly BattlefieldAbilityBadge[]) {
  const limit=list.length>12 ? 11 : 12;
  const keys=list.slice(0,limit).map(badgeKey);
  if(list.length>limit)keys.push("+"+Math.min(99,list.length-limit));
  return keys;
}

// Read codepoints from the bundled Mana stylesheet rather than pinning
// a second copy of the icon font or maintaining a separate codepoint table.
function puckMaterial(doc: Document, key: string) {
  const plate=doc.createElement("canvas");
  plate.width=plate.height=128;
  const pen=plate.getContext("2d")!;
  let shape="";
  if(!key.startsWith("+")){
    const probe=doc.createElement("i");
    probe.className="ms ms-ability-"+key;
    probe.setAttribute("aria-hidden","true");
    probe.style.cssText="position:fixed;left:-1000px;top:-1000px;visibility:hidden";
    doc.body.appendChild(probe);
    const content=doc.defaultView!.getComputedStyle(probe,"::before").content;
    probe.remove();
    if(content.match(/^["']/))shape=content.slice(1,-1);
  }
  const icon=shape || (key.startsWith("+") ? key : key==="shadow" ? "Sh" : key.slice(0,1).toUpperCase());
  pen.fillStyle="#1d1815";
  pen.fillRect(0,0,128,128);
  const rim=pen.createLinearGradient(6,4,85,125);
  rim.addColorStop(0,"#ffedb5");rim.addColorStop(.47,"#a5783e");
  rim.addColorStop(.76,"#f4d697");rim.addColorStop(1,"#6b4927");
  pen.fillStyle=rim;
  pen.beginPath();pen.roundRect(5,5,118,118,18);pen.fill();
  const fill=pen.createLinearGradient(10,5,90,119);
  fill.addColorStop(0,"#253541");fill.addColorStop(.63,"#07131c");fill.addColorStop(1,"#12222e");
  pen.fillStyle=fill;pen.beginPath();pen.roundRect(12,12,104,104,13);pen.fill();
  pen.textAlign="left";pen.textBaseline="alphabetic";
  pen.font=shape?'96px "Mana"':"700 66px system-ui";
  const metrics=pen.measureText(icon);
  const w=metrics.actualBoundingBoxLeft+metrics.actualBoundingBoxRight;
  const h=metrics.actualBoundingBoxAscent+metrics.actualBoundingBoxDescent;
  const fit=Math.min(83/Math.max(1,w),84/Math.max(1,h));
  pen.translate(64,64);pen.scale(fit,fit);
  pen.fillStyle=enamel(key);
  pen.fillText(icon,(metrics.actualBoundingBoxLeft-metrics.actualBoundingBoxRight)*.5,
    (metrics.actualBoundingBoxAscent-metrics.actualBoundingBoxDescent)*.5);
  const map=new CanvasTexture(plate);
  map.colorSpace=SRGBColorSpace;map.anisotropy=4;
  return new MeshBasicMaterial({map,toneMapped:false,vertexColors:true});
}

function bevel(){
  const geo=new RoundedBoxGeometry(1,.24,1,2,.112);
  const {position,normal,uv}=geo.attributes;
  const color=new Float32Array(position.count*3);
  for(let i=0;i<position.count;i++){
    uv.setXY(i,.5+position.getX(i),.5-position.getZ(i));
    const value=Math.min(1,Math.max(.17,.44+.65*normal.getY(i)-.12*normal.getZ(i)-.12*normal.getX(i)));
    color.set([value,value,value],3*i);
  }
  geo.setAttribute("color",new Float32BufferAttribute(color,3));
  return geo;
}
export function usePuckKit(rows: readonly CardPlacement[]) {
  const canvas=useThree(s=>s.gl.domElement);
  const invalidate=useThree(s=>s.invalidate);
  const [loaded,setLoaded]=useState(false);
  const [,redraw]=useState(0);
  const kit=useMemo(()=>({geometry:bevel(),materials:new Map<string,MeshBasicMaterial>()}),[]);
  const keys=new Set(rows.flatMap(r=>r.zone||r.relation?[]:visiblePucks(r.card?.abilities??[])));
  const signature=JSON.stringify([...keys].sort());
  useEffect(()=>{
    let live=true;
    const doc=canvas.ownerDocument;
    void doc.fonts.load('96px "Mana"').then(fonts=>{
      if(live&&fonts.length)setLoaded(true);
    }).catch(()=>{ /* The HTML rail remains readable in text mode. */ });
    return ()=>{live=false;};
  },[canvas]);
  useLayoutEffect(()=>{
    if(!loaded)return;
    const retained=new Set<string>(JSON.parse(signature));
    // The keyed meshes have already detached from the previous render.
    for(const [key,mat] of kit.materials) if(!retained.has(key)){
      mat.map?.dispose();mat.dispose();kit.materials.delete(key);
    }
    let changed=false;
    for(const key of retained)if(!kit.materials.has(key)){
      kit.materials.set(key,puckMaterial(canvas.ownerDocument,key));changed=true;
    }
    canvas.dataset.keywordPucks=String(kit.materials.size);
    if(changed){redraw(n=>n+1);invalidate();}
  },[signature,kit,loaded,canvas,invalidate]);
  useLayoutEffect(()=>()=>{
    delete canvas.dataset.keywordPucks;
    for(const material of kit.materials.values()){material.map?.dispose();material.dispose();}
    kit.materials.clear();
    kit.geometry.dispose();
  },[kit,canvas]);
  return kit;
}

export function Pucks({row,kit,width,depth}:{row:CardPlacement;kit:ReturnType<typeof usePuckKit>;width:number;depth:number}) {
  if(!row.card?.abilities?.length||row.zone||row.relation)return null;
  const symbols=visiblePucks(row.card.abilities);
  const split=Math.max(3,Math.ceil(symbols.length/2));
  const side=Math.min(Math.max(14,Math.min(width,depth)*.273),depth*.90/(split*1.046),width*.336);
  const pitch=side*1.046;
  const start=-depth*.5+Math.min(depth*.193,(depth-(split-1)*pitch)*.49);
  return <group dispose={null}>
    {symbols.map((key,i)=>{
      const material=kit.materials.get(key);
      if(!material)return null;
      const x=(i<split?-1:1)*(width*.5-side*.34);
      const z=start+(i%split)*pitch;
      return <mesh key={i+"-"+key} geometry={kit.geometry} material={material}
        position={[x,side*.14,z]} scale={side} raycast={miss} castShadow/>;
    })}
  </group>;
}

// One draw clock for all the airborne cards and protective barriers. No
// animation requests in a hidden document, with reduced motion, or at rest.
export function usePermanentClock(active:boolean){
  const canvas=useThree(s=>s.gl.domElement);
  const invalidate=useThree(s=>s.invalidate);
  const tick=useRef({moving:false,seconds:0});
  useLayoutEffect(()=>{
    const doc=canvas.ownerDocument,owner=doc.defaultView!;
    const media=owner.matchMedia("(prefers-reduced-motion: reduce)");
    let timer=0;
    const refresh=()=>{
      owner.clearInterval(timer);
      tick.current.moving=active&&!doc.hidden&&!media.matches;
      if(tick.current.moving)timer=owner.setInterval(invalidate,42);
      invalidate();
    };
    refresh();
    media.addEventListener("change",refresh);doc.addEventListener("visibilitychange",refresh);
    return ()=>{owner.clearInterval(timer);media.removeEventListener("change",refresh);doc.removeEventListener("visibilitychange",refresh);};
  },[active,canvas,invalidate]);
  useFrame(()=>{
    tick.current.seconds=tick.current.moving?canvas.ownerDocument.defaultView!.performance.now()/1000:0;
  },-2);
  return tick;
}

const front=`
  varying vec2 v;
  void main(){
    v=(uv-.5)*1.56;
    gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
  }`;
const aura=`
  uniform float time;
  uniform float ratio;
  uniform float target;
  uniform float shield;
  uniform vec3 hue;
  varying vec2 v;
  void main(){
    vec2 p=v*vec2(1.,ratio);
    vec2 q=abs(p)-vec2(.46,.5*ratio-.04);
    float d=length(max(q,0.))+min(max(q.x,q.y),0.)-.04;
    float aa=max(.002,fwidth(d));
    if(d<-.062-aa || d>.20)discard;
    float angle=atan(p.y,p.x);
    float current=sin(5.*angle+time*2.3+sin(3.*angle+time));
    float bend=.023*sin(9.*angle-time*1.8)+.014*current;
    float pulse=.63+.33*sin(2.*angle-time*2.);
    float thread=1.-smoothstep(.0,.010+aa,abs(d-.027-bend));
    float echo=1.-smoothstep(.0,.006+aa,abs(d-.06+.015*current));
    float rim=1.-smoothstep(.0,.015+aa,abs(d-.002));
    float halo=exp(-abs(d)*19.);
    float guard=(thread*.64+echo*.29)*pulse+halo*.44+rim*.37;
    float targetBand=1.-smoothstep(.006,.019+aa,abs(d-.013));
    float bright=targetBand*.88+halo*.71;
    float strength=max(guard*shield,bright*target);
    vec3 base=mix(hue,vec3(.025,.61,1.),target);
    vec3 col=mix(base,vec3(.79,1.,1.),min(.95,rim*.43+targetBand*target*.63));
    gl_FragColor=vec4(col,clamp(strength,0.,.98));
    #include <colorspace_fragment>
  }`;

type Clock = ReturnType<typeof usePermanentClock>;
export function PermanentBody({row,width,depth,elevation,enabled,clock,target,children}:{
  row:CardPlacement; width:number;depth:number;elevation:number;enabled:boolean;clock:Clock;target:boolean;children:ReactNode;
}){
  const body=useRef<Group>(null);
  const effect=useRef<ShaderMaterial>(null);
  const keys=row.zone||row.relation?undefined:row.card?.abilities;
  const airborne=keys?.some(k=>k.keyword==="flying");
  const proof=keys?.some(k=>k.keyword==="hexproof");
  const shroud=keys?.some(k=>k.keyword==="shroud");
  const seed=hash(Array.from(row.card?.id??row.key).reduce((n,c)=>Math.imul(n,31)+c.charCodeAt(0),17))*6.283;
  const uniforms=useMemo(()=>({
    time:{value:0},ratio:{value:depth/width},target:{value:target?1:0},
    shield:{value:proof||shroud?1:0},hue:{value:new Color(shroud?"#ca92ff":"#50e5ce")},
  }),[depth,width,target,proof,shroud]);
  useFrame(()=>{
    if(!body.current)return;
    const {moving,seconds}=clock.current;
    if(effect.current)effect.current.uniforms.time.value=seconds+seed;
    if(!airborne || !enabled){
      if(body.current.position.y!==0){
        body.current.position.set(0,0,0);
        body.current.rotation.set(0,0,0);
      }
      return;
    }
    const swing=moving?Math.sin(seconds*1.38+seed):0;
    const bob=moving?Math.cos(seconds*2.14+seed*.81):0;
    const short=Math.min(width,depth);
    const lift=short*(.152+.044*bob);
    body.current.position.set(swing*short*.022,lift,lift*.18);
    body.current.rotation.set(.021*swing,.021*swing,-.031*bob);
  });
  return <group ref={body}>
    {children}
    {(target||proof||shroud)&&enabled&&<mesh rotation={[-Math.PI/2,0,0]} position={[0,elevation+.28,0]} raycast={miss} renderOrder={3}>
      <planeGeometry args={[width*1.56,depth*1.56]}/>
      <shaderMaterial ref={effect} vertexShader={front} fragmentShader={aura} transparent depthWrite={false}
        toneMapped={false} uniforms={uniforms} />
    </mesh>}
  </group>;
}
