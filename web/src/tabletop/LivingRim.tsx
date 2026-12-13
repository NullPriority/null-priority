import { Weather } from "./scene/atlas/Weather";
import {memo,useId,useLayoutEffect,useMemo,useRef,useState} from "react";
import {type BoardLayout,type Size,rectCenter,perspectivePoint} from "./scene/boardLayout";
import {perspectiveBounds,placementFace} from "./scene/boardLayout";

import {type World} from "./scene/worlds";
import {captions} from "./scene/atlas/visitPath";
import {CanopyStories} from "./scene/atlas/CanopyStories";
import {WaterStories} from "./scene/atlas/WaterStories";
import {SkyStories} from "./scene/atlas/SkyStories";
import type {StoryProps,StoryEvent} from "./scene/atlas/storyTypes";
import styles from "./livingRim.module.css";

const worldsOfWater=new Set(["tide","reef","jade","lido","paper","glacier","voyage"]);
const woods=new Set(["grove","maple","sakura","hive","rose","fen","dune"]);
const Story=memo(function Story(props:StoryProps){
  return worldsOfWater.has(props.world)?<WaterStories {...props}/>:woods.has(props.world)?<CanopyStories {...props}/>:<SkyStories {...props}/>;
});
export const LivingRim=memo(function LivingRim({world,layout,size,perspective,victory=false}:{
 world:World;layout:BoardLayout;size:Size;perspective:boolean;victory?:boolean;
}){
 const id="rim"+useId().replace(/[^a-zA-Z0-9]/g,"");
 const root=useRef<HTMLDivElement>(null);
 const [latest,pulse]=useState<Pick<StoryProps,"event"|"serial"|"focal">>({serial:0,event:"idle"});
 const [hide,setHide]=useState(false);
 const [scenery,setScenery]=useState<number[][]>([]);
 const bounds=useRef({size,perspective,layout});
 const visible=size.width>=620&&size.height>=395||victory;
 useLayoutEffect(()=>{bounds.current={size,perspective,layout};},[size,perspective,layout]);
 useLayoutEffect(()=>{
   const surface=root.current?.closest("#meridian-battlefield");
   if(!surface||victory)return;
   const owner=surface.ownerDocument.defaultView!;
   let prior="";
   const protectModels=()=>{
     const canvas=surface!.querySelector("canvas");
     const footprints=[canvas?.dataset.relicBox,canvas?.dataset.stagBox,canvas?.dataset.residentBox].filter((q):q is string=>Boolean(q));
     const fittings=canvas?.dataset.fittings??"[]";
     const signature=footprints.join("/") + fittings;
     if(prior===signature)return;
     prior=signature;
     setScenery(footprints.map(s=>JSON.parse(s)).concat(JSON.parse(fittings)));
   };
   const observer=new MutationObserver(protectModels);
   observer.observe(surface,{attributes:true,subtree:true,attributeFilter:["data-relic-box","data-stag-box","data-resident-box","data-fittings"]});
   protectModels();
   const reduce=owner.matchMedia("(prefers-reduced-motion: reduce)");
   const reset=()=>{setHide(owner.document.hidden||reduce.matches);pulse({serial:0,event:"idle"});};
   reset();
   const last:Partial<Record<StoryEvent,number>>={};
   function act(e:Event){
     const name=(e as CustomEvent<string>).detail;
     const [event,seat]=name.split("/") as [StoryEvent,string];
     if(!["land","cast","resolve","edge","elimination"].includes(event)||reduce.matches||owner.document.hidden)return;
     const now=owner.performance.now();
     if(event!=="elimination"&&now-(last[event]??-Infinity)<(event==="edge"?4000:12000))return;
     last[event]=now;
     const {size,perspective,layout}=bounds.current;
     const place=layout.seats.find(s=>s.seat.id===seat);
     const anchor=place&&rectCenter(place.avatar);
     const projected=anchor&&perspective?perspectivePoint(anchor,size,0):anchor;
     const focal=projected?{x:1600*projected.x/size.width,y:1000*projected.y/size.height}:undefined;
     pulse(state=>({event,serial:state.serial+1,focal}));
   }
   surface.addEventListener("meridian-clear-stage",reset);
   surface.addEventListener("meridian-rim",act);
   reduce.addEventListener("change",reset);owner.document.addEventListener("visibilitychange",reset);
   return ()=>{observer.disconnect();surface.removeEventListener("meridian-clear-stage",reset);surface.removeEventListener("meridian-rim",act);reduce.removeEventListener("change",reset);owner.document.removeEventListener("visibilitychange",reset);};
 },[world,visible,victory]);
 // Hard silhouettes for cards, feathered falloff at labels and faces.
 const labels=useMemo(()=>captions(layout,size,perspective),[layout,size,perspective]);
 const holes=useMemo(()=>layout.cards.filter(c=>!c.zone||c.count).map(row=>{
   const p=(x:number,y:number)=>perspective?perspectivePoint({x,y},size,placementFace(row)):{x,y};
   return [p(row.x,row.y),p(row.x+row.width,row.y),p(row.x+row.width,row.y+row.height),p(row.x,row.y+row.height)];
 }),[layout,size,perspective]);
 if(!visible||!size.width||!size.height)return null;
 const sx=1600/size.width,sy=1000/size.height;
 const event=victory?"victory":latest.event;
 return <div ref={root} aria-hidden="true" data-living-rim={world}
   data-surge={event==="idle"?undefined:event} className={styles.rim}>
   <svg width="100%" height="100%" viewBox="0 0 1600 1000" preserveAspectRatio="none" aria-hidden="true">
    {!victory&&<defs>
      <radialGradient id={id+"soft"}><stop offset=".47" stopColor="#000"/><stop offset="1" stopColor="#000" stopOpacity="0"/></radialGradient>
      <mask id={id+"safe"} maskUnits="userSpaceOnUse" x={0} y={0} width={1600} height={1000}>
      <rect width="1600" height="1000" fill="white"/>
      {scenery.map(([x,y,r],i)=><ellipse key={i} cx={x*sx} cy={(y-.25*r)*sy} rx={r*sx*1.28} ry={r*sy*1.34} fill={"url(#"+id+"soft)"}/>)}
      {labels.map(({x,y,width,height},i)=><ellipse key={i} cx={(x+width*.5)*sx} cy={(y+height*.5)*sy}
        rx={width*sx*.82} ry={height*sy*1.18} fill={"url(#"+id+"soft)"}/>)}
      {layout.seats.map(s=>{
        const p=perspective?perspectiveBounds(s.avatar,size,3):s.avatar;
        return <ellipse key={s.seat.id} cx={(p.x+p.width*.5)*sx} cy={(p.y+p.height*.67)*sy}
          rx={p.width*sx*.83} ry={p.height*sy*1.01} fill={"url(#"+id+"soft)"}/>;
      })}
      {holes.map((points,i)=><polygon key={i} points={points.map(p=>p.x*sx+","+p.y*sy).join(" ")} fill="black"/> )}
    </mask></defs>}
    <g visibility={hide&&!victory?"hidden":undefined} mask={victory?undefined:"url(#"+id+"safe)"}>
      {!victory&&!hide&&<Weather world={world}/>}
      <Story key={world} world={world} id={id} event={event} serial={victory?1:latest.serial} focal={latest.focal}/>
    </g>
   </svg>
 </div>
});
