import { memo } from "react";
import { worlds, type World } from "../worlds";
import { hash } from "./motionMath";
import s from "./weather.module.css";

// Keep the passing weather independent of the lifetime of an individual
// cast. This sits inside the shared gameplay mask and never ticks WebGL.
export const Weather=memo(function Weather({world}:{world:World}){
  const {drift,glint,fire}=worlds[world];
  const rain=drift==="rain";
  const water=drift==="water";
  const heat=drift==="heat";
  const flecks=rain?7:water?3:4;
  const speed=rain?1.1:heat?3:water?4.8:drift==="stars"?6.4:8;
  return <g data-weather={drift}>
    {[0,1].map(side=><g key={side} transform={side?"translate(1600 0) scale(-1 1)":undefined}>
      {Array.from({length:flecks},(_,i)=>{
        const seed=side*17+i;
        const x=21+hash(8+seed)*156,y=(i+hash(seed+46))*1000/flecks;
        const span=speed*(.8+hash(seed)*.58);
        return <g key={i} opacity={rain?.57:water?.54:.68} transform={`translate(${x} ${y})`}>
          <g className={s[drift]} style={{animationDuration:span+"s",animationDelay:-(hash(seed+3)*span)+"s"}}>
            {rain?<path d="M0 -36 L-8 21 L-6 12Z M18 17 L15 43 L17 39Z M-24 -65 L-31 -19 L-29 -22Z" fill={glint}/>:
             water?<g fill="none" stroke={fire}>
               <path d="M-28 0Q-20-12 22-6 M32-4Q46 6 6 8" strokeWidth="2"/>
               <path d="M-33 4Q-30 14 10 12 M-26-8Q-3-14 23-9"/>
             </g>:<g fill={glint}>
               <ellipse rx="1.6" ry={heat?3.8:1.55}/>
               <circle r="1" cx="-23" cy="12"/>
               <circle r="1.2" cx="26" cy="-38"/>
               <circle r="5" opacity=".21" fill={fire}/>
             </g>}
          </g>
        </g>;
      })}
    </g>)}
  </g>;
});
