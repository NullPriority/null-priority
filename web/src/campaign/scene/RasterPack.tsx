/** CPU path for software WebGL adapters. The foil still uses the Three mesh and authored
 * camera projection. One alpha canvas avoids driver pipeline specialization during a flip. */
import { useLayoutEffect, useRef, type RefObject } from "react";
import { pitch } from "../../tabletop/scene/boardLayout/projection";
import { meridianCardBack } from "../../tabletop/cardBack";
import type { CampaignPack } from "../presentation";
import type { World } from "../../tabletop/scene/worlds";
import type { StageEvents } from "./SceneSupport";
import { flexPanel, wrapperPanel, type Section } from "./foil";
import { cardPrint, linerPrint, wrapperPrint } from "./packTextures";
import { plate, surround } from "./Halo";
import { clamp, dealPose, landing, landingMs, phases, type Flight } from "./packMotion";

type Paper = ReturnType<typeof wrapperPanel>;
type Props = StageEvents & {
  world: World; pack: CampaignPack; flight?: Flight; pull: RefObject<number>; finished: boolean; adapter: string;
};

function drawFoil(g: CanvasRenderingContext2D, panel: Paper, side: Section, t: ReturnType<typeof phases>,
    cover: HTMLCanvasElement, inside: HTMLCanvasElement, angle: number) {
  flexPanel(panel,side,t.tear,t.peel);
  const { position, uv } = panel.attributes;
  const { widthSegments:n, heightSegments:m } = panel.parameters;
  const rowStep = side==="strip" ? m : 5;
  const colStep = side==="strip" ? 1 : 2;
  const y = (i:number) => -position.getY(i)*Math.cos(angle) + position.getZ(i)*Math.sin(angle);
  for (let r=0; r<m; r+=rowStep) for (let s=0; s<n; s+=colStep) {
    const a = r*(n+1)+s, b = a+colStep, c = a+rowStep*(n+1);
    const x = position.getX(a), top = y(a);
    const w = position.getX(b)-x, h = y(c)-top;
    if (Math.abs(w)<.0001 || Math.abs(h)<.0001) continue;
    const image = w < 0 ? inside : cover;
    g.save();
    g.transform(w,y(b)-top,position.getX(c)-x,h,x,top);
    g.drawImage(image,uv.getX(a)*image.width,(1-uv.getY(a))*image.height,
      (uv.getX(b)-uv.getX(a))*image.width,(uv.getY(a)-uv.getY(c))*image.height,
      -.015,-.006,1.03,1.012);
    g.restore();
  }
}

function materials(pack: CampaignPack, world: World, wake: () => void) {
  const cover = wrapperPrint(world,!!pack.boss);
  const prints = pack.cards.map(cardPrint);
  const stopped = [cover,...prints].map(p=>p.load(wake));
  const liner = linerPrint(), dial = plate(!!pack.boss), shadow = surround(false), light = surround(true);
  const papers = ([-1,1,"strip"] as const).map(wrapperPanel);
  const images = [cover.map,liner,dial,shadow,light,...prints.map(p=>p.map)];
  return {
    cover:cover.map.image, liner:liner.image, dial:dial.image, shadow:shadow.image, light:light.image,
    faces:prints.map(p=>p.map.image), papers, count:images.length,
    dispose() {
      stopped.forEach(stop=>stop());
      images.forEach(image=>image.dispose());
      papers.forEach(sheet=>sheet.dispose());
    },
  };
}

function draw(g: CanvasRenderingContext2D, m: ReturnType<typeof materials>, pack: CampaignPack,
    land: number, time: number, compact: boolean) {
  const {width,height}=g.canvas;
  const widthUnit=Math.min(width*.5,height*.49);
  const printScale=Math.min(width*(compact ? .249 : .174),height*(compact ? .27 : .527))/widthUnit;
  const pose=landing(land), t=phases(time,!!pack.boss);
  const angle=-pitch + pose.tilt + t.peel*.16;
  g.resetTransform();
  g.clearRect(0,0,width,height);
  g.translate(width*.5,height*.438);
  g.scale(widthUnit,widthUnit);
  if (t.time<.49) {
    g.save();
    g.globalAlpha=.61*(1-t.discard);
    const d=1.93+t.seal*.34;
    g.drawImage(m.dial,-d/2,-d/2,d,d);
    g.globalAlpha=.71*(1-t.discard);
    g.drawImage(m.shadow,-.62,-.79,1.29,1.76);
    g.restore();
  }
  g.translate(pose.x,-pose.y);
  g.rotate(-pose.roll*(1-t.peel));
  function foil(front:boolean) {
    if(t.discard>=1) return;
    g.save();
    g.translate(.28*t.discard,2.4*t.discard);
    g.rotate(-.35*t.discard);
    if(!front) {
      const h=1.6*Math.cos(angle);
      g.drawImage(m.liner,-.5,-h*.5,1,h);
    } else if(!t.tear && !t.peel) {
      const h=1.6*Math.cos(angle);
      g.drawImage(m.cover,-.5,-h*.5,1,h);
    } else {
      drawFoil(g,m.papers[0],-1,t,m.cover,m.liner,angle);
      drawFoil(g,m.papers[1],1,t,m.cover,m.liner,angle);
      if(t.peel<.93) {
        g.save();
        g.translate(.69*t.peel,-.74*t.peel);
        g.rotate(.94*t.peel);
        drawFoil(g,m.papers[2],"strip",t,m.cover,m.liner,angle);
        g.restore();
      }
    }
    if(front && t.peel<.92) {
      g.save();
      g.translate(-.82*t.seal,.15-.27*t.seal+1.67*t.peel);
      g.scale((1-.84*t.peel)*Math.cos(t.seal*1.12), 1-.84*t.peel);
      g.rotate(t.seal*2.28);
      g.beginPath(); g.arc(0,0,.136,0,2*Math.PI);
      g.fillStyle=pack.boss ? "#682944" : "#92302d"; g.fill();
      g.lineWidth=.012; g.strokeStyle="#e1ab63"; g.stroke();
      g.beginPath();
      for(let i=0;i<8;i++) {
        const r=i%2 ? .036 : .1;
        g.lineTo(Math.sin(i*Math.PI/4)*r,Math.cos(i*Math.PI/4)*r);
      }
      g.fillStyle="#ffd080"; g.fill();
      g.restore();
    }
    g.restore();
  }
  foil(false);
  const under = t.time>.366;
  if(under) foil(true);
  if(t.time>.15) {
    const special = pack.cards.findIndex(card=>card.signature);
    const highlight = special < 0 && pack.boss ? Math.floor(pack.cards.length/2) : special;
    const cards = m.faces.map((face,i) => ({ face,i,pose:dealPose(t.time,i,m.faces.length,highlight,compact) }));
    cards.sort((a,b) => a.pose.lift+a.pose.stack-b.pose.lift-b.pose.stack);
    for(const {face,i,pose:p} of cards) {
      if(!under && i!==m.faces.length-1) continue;
      const scale=(.88+(printScale-.88)*p.fan)*p.scale;
      g.save();
      g.translate(p.x*printScale,p.y*printScale);
      g.rotate(-p.angle);
      g.scale(scale,scale);
      if (t.time>.4) {
        g.globalAlpha=.54;
        g.drawImage(m.shadow,-.655,-.826,1.34,1.77);
        g.globalAlpha=1;
      }
      g.scale(Math.max(.008,Math.abs(Math.cos(p.flip))),Math.cos(p.tilt));
      if(p.hero) {
        g.globalAlpha=p.hero;
        g.drawImage(m.light,-.69,-.892,1.38,1.784);
        g.globalAlpha=1;
      }
      g.drawImage(p.flip < -Math.PI/2 ? meridianCardBack() : face,-.5,-44/63,1,88/63);
      g.restore();
    }
  }
  if(!under) foil(true);
}

export default function RasterPack(props: Props) {
  const canvas=useRef<HTMLCanvasElement>(null);
  const current=useRef(props);
  const wake=useRef<() => void>(()=>{});
  useLayoutEffect(()=>{ current.current=props; wake.current(); });
  const { pack, world, onReady, onUnavailable, adapter }=props;
  useLayoutEffect(()=>{
    const node=canvas.current!;
    const g=node.getContext("2d",{willReadFrequently:true});
    if(!g) { onUnavailable(); return; }
    let frame=0, count=0, stopped=false, arrived=performance.now();
    function invalidate() {
      if (!stopped && !frame) frame=requestAnimationFrame(tick);
    }
    const m=materials(pack,world,invalidate);
    function tick() {
      frame=0;
      const { flight, finished, pull } = current.current;
      if (stopped || !g) return;
      if (finished) {
        g.resetTransform(); g.clearRect(0,0,node.width,node.height);
        return;
      }
      const now=performance.now();
      if(!count && flight) arrived=now-landingMs;
      const land=clamp((now-arrived)/landingMs+(flight?.start ? (now-flight.start)/310 : 0));
      const time=flight?.start ? clamp((now-flight.start)/flight.duration) : pull.current;
      draw(g,m,pack,land,time,node.clientWidth<620);
      if (!count++) onReady();
      if (import.meta.env.DEV) {
        node.dataset.frame=String(count);
        node.dataset.images=String(m.count);
        node.dataset.adapter=adapter;
      }
      if(land<1 || (flight && time<1)) invalidate();
    }
    const resize=()=>{
      const scale=Math.min(1,Math.sqrt(440000/Math.max(1,node.clientWidth*node.clientHeight)));
      node.width=Math.max(1,Math.round(node.clientWidth*scale));
      node.height=Math.max(1,Math.round(node.clientHeight*scale));
      invalidate();
    };
    const observer=new ResizeObserver(resize);
    observer.observe(node);
    resize();
    const surface=node.parentElement!;
    const move=()=>{ if(current.current.pull.current) invalidate(); };
    surface.addEventListener("pointermove",move);
    surface.addEventListener("pointercancel",invalidate);
    node.addEventListener("contextlost",onUnavailable);
    node.addEventListener("webglcontextlost",onUnavailable);
    wake.current=invalidate;
    return () => {
      stopped=true;
      if (frame) cancelAnimationFrame(frame);
      observer.disconnect();
      surface.removeEventListener("pointermove",move);
      surface.removeEventListener("pointercancel",invalidate);
      node.removeEventListener("contextlost",onUnavailable);
      node.removeEventListener("webglcontextlost",onUnavailable);
      m.dispose();
      wake.current=()=>{};
    };
  },[pack.id,world,onReady,onUnavailable,adapter]);
  return <canvas aria-hidden="true" data-software-rasterizer="true" ref={canvas}
    style={{position:"absolute",inset:0,width:"100%",height:"100%",pointerEvents:"none"}} />;
}
