import { memo, useEffect, useRef, useState } from "react";
import type { StoryEvent, StoryProps } from "./storyTypes";
import s from "./skyStories.module.css";

// The sky scenes share the camera's exposed 1600 × 1000 surface. The centre
// of the worker-painted seal at v=.538 projects to y=475 on this surface.
const trigger: Partial<Record<StoryProps["world"], StoryEvent>> = {
  storm: "resolve", forge: "land", orrery: "cast", eclipse: "resolve",
  transit: "land", clock: "cast", crypt: "resolve", library: "cast",
};
const indices = (n:number) => Array.from({length:n}, (_,i)=>i);
const sides = [0, 1] as const;
const mirror = (i:number) => i ? "translate(1600 0) scale(-1 1)" : undefined;
const jitter = (k:number) => {
  const r = Math.sin(k*71.091+27.37)*6297.167;
  return r-Math.floor(r);
};
const offset = (delay:number,duration?:number) => ({
  animationDelay:delay+"s", ...(duration ? {animationDuration:duration+"s"} : {})
});
const pin = (x:number,y:number) => "translate("+x+" "+y+")";
const paint = (id:string) => "url(#"+id+")";
const flare = "M0 -25 Q1 -3 4 -2 L17 0 L4 2 Q1 3 0 25 Q-1 3 -4 2 L-17 0 L-4 -2 Q-1 -3 0 -25 Z";
type Layer = { id:string; pulse:number };

function Lantern({id,color}:{id:string;color:string}) {
  return <radialGradient id={id}>
    <stop stopColor={color} stopOpacity=".92"/>
    <stop offset=".26" stopColor={color} stopOpacity=".56"/>
    <stop offset=".65" stopColor={color} stopOpacity=".14"/>
    <stop offset="1" stopColor={color} stopOpacity="0"/>
  </radialGradient>;
}


// Reflect a single cool sky and warm ground plane across the assembly.
// The narrow paired stops model a polished bevel on oxidised metal.
function Materials({id}:{id:string}){
  return <defs>
    <linearGradient id={id+"gilt"} x1=".14" x2=".57" y1="0" y2="1">
      <stop stopColor="#562b1f"/><stop offset=".13" stopColor="#d2944e"/>
      <stop offset=".24" stopColor="#ffe5ac"/><stop offset=".33" stopColor="#8e613d"/>
      <stop offset=".46" stopColor="#553322"/><stop offset=".61" stopColor="#ad6839"/>
      <stop offset=".74" stopColor="#f4b961"/><stop offset=".815" stopColor="#462215"/>
      <stop offset=".91" stopColor="#784832"/><stop offset="1" stopColor="#edd692"/>
    </linearGradient>
    <linearGradient id={id+"steel"} x1=".12" x2=".6" y1="0" y2="1">
      <stop stopColor="#1b222f"/><stop offset=".22" stopColor="#8898ac"/>
      <stop offset=".247" stopColor="#c9ebfb"/><stop offset=".38" stopColor="#4b6679"/>
      <stop offset=".52" stopColor="#243446"/><stop offset=".57" stopColor="#111723"/>
      <stop offset=".78" stopColor="#8ca7b8"/><stop offset=".8" stopColor="#496076"/>
      <stop offset=".97" stopColor="#273548"/><stop offset="1" stopColor="#94b1cb"/>
    </linearGradient>
    <linearGradient id={id+"plasma"} x1="0" y1="1" x2=".55" y2="0">
      <stop stopColor="#68162a" stopOpacity=".38"/><stop offset=".42" stopColor="#e84419"/>
      <stop offset=".76" stopColor="#ff9933"/><stop offset="1" stopColor="#ffe987"/>
    </linearGradient>
    <radialGradient id={id+"crystal"} cx=".34" cy=".21" r=".81">
      <stop stopColor="#f4fff5"/><stop offset=".28" stopColor="#8cefff"/><stop offset=".67" stopColor="#3e86c0"/><stop offset=".87" stopColor="#222d67"/><stop offset="1" stopColor="#070e27"/>
    </radialGradient>
    <radialGradient id={id+"black"}>
      <stop stopColor="#00000b"/><stop offset=".47" stopColor="#050617" stopOpacity=".65"/>
      <stop offset="1" stopColor="#0a0b13" stopOpacity="0"/>
    </radialGradient>
    <radialGradient id={id+"opal"} cx=".42" cy=".22" r=".83">
      <stop stopColor="#ffffff"/><stop offset=".36" stopColor="#fff1a3"/>
      <stop offset=".76" stopColor="#eca853"/><stop offset="1" stopColor="#6d3427"/>
    </radialGradient>
  </defs>
}

// Etched branching channels. Vary only intermediate points so each end
// stays anchored to its matching terminal or crack in the bedrock.
function rift(path:string,seed:number) {
  let result="",last=[0,0];
  for(const section of path.matchAll(/([ML])([^ML]*)/g)){
    const coords=section[2].trim().split(/\s+/).map(Number);
    for(let k=0;k<coords.length;k+=2){
      const x=coords[k],y=coords[k+1];
      if(section[1]==="M" && !k)result+="M"+x+" "+y;
      else{
        const dx=x-last[0],dy=y-last[1];
        const n=Math.ceil(Math.hypot(dx,dy)/12);
        for(let j=1;j<n;j++){
          const depth=(jitter(seed++)-.5)/n;
          result+="L"+Math.round(last[0]+dx*j/n-depth*dy)+" "+Math.round(last[1]+dy*j/n+depth*dx);
        }
        result+="L"+x+" "+y;
      }
      last=[x,y];
    }
  }
  return result;
}

// The same points cut the stone and carry both traversals of the discharge.
// The bolt starts at a connector on one rail and splits along cooled seams.
const fractures = [
  "M56 387 L149 386 179 415 229 398 224 411 284 405 310 387 359 391 423 438 460 432 491 455 552 443 597 464 634 450 663 463 698 452 712 471 798 475",
  "M56 613 L93 586 106 596 193 571 189 561 280 582 307 564 327 575 366 556 389 562 433 516 471 519 501 506 578 509 616 484 650 493 712 471",
  "M359 391 L388 358 415 366 444 334 472 341 471 318 518 270 570 260 M491 455 L519 409 574 398 636 362",
  "M280 582 L323 631 307 646 377 678 417 658 431 693 504 712 M501 506 L533 554 551 550 579 581 575 619 652 660",
].map(rift);
const wires = [
  "M9 -10 L9 148 41 180 41 318 17 348 17 635 42 676 42 775 13 819 13 1010",
  "M25 -10 L25 126 56 171 56 329 37 355 37 631 58 670 58 796 28 836 28 1010",
];
function Storm({id,pulse}:Layer){
  return <>
    <defs>
      <Lantern id={id+"blue"} color="#4f9eff"/>
      <Lantern id={id+"white"} color="#e6fdff"/>
      <linearGradient id={id+"rail"}><stop stopColor="#325076"/><stop offset=".45" stopColor="#9eceed"/><stop offset="1" stopColor="#192944"/></linearGradient>
      <g id={id+"spark"}>
        <circle r="82" fill={paint(id+"blue")}/>
        <circle r="26" fill={paint(id+"white")}/>
        <path d={flare} fill="#f5fbff"/>
      </g>
    </defs>
    {sides.map(side=><g key={side} transform={mirror(side)}>
      {wires.map((d,i)=><g key={d} opacity=".52" fill="none">
        <path d={d} stroke="#070e1f" strokeWidth="12"/>
        <path d={d} stroke={paint(id+"steel")} strokeWidth="8"/>
        <path d={d} stroke="#121a42" strokeWidth="5"/>
        <path d={d} stroke="#8cbbff" strokeWidth="1.7" strokeOpacity=".76"/>
        <path className={s.travel} d={d} stroke="#e5feff" pathLength={100} strokeDasharray="4 46"
          strokeLinecap="round" strokeWidth="3.6" style={offset(-side*3.6-i*2.5,7+i*3)}/>
      </g>)}
      {indices(4).map(i=><g key={i} transform={pin(15,202+i*176)} className={s.edgeArc} style={offset(i*-2.8-side*.65)}>
        <path d="M0 2 L23 -15 13 6 42 -5 31 2 48 10 20 15 30 5 0 12" fill="none" stroke="#89ccff" strokeWidth="1.9"/>
      </g>)}
      <g transform={side?"translate(0 950) scale(1 -1)":undefined}>
        {fractures.map((d,i)=><g key={d} fill="none" strokeLinejoin="bevel">
          <path d={d} transform="translate(0 1.7)" stroke="#6482b0" strokeOpacity=".31" strokeWidth={i<2?4:1.8}/>
          <path d={d} stroke="#050d24" strokeOpacity=".77" strokeWidth={i<2?4:1.8}/>
        </g>)}
        <path className={s.distant} d={fractures[0]} stroke="#74caff" strokeWidth="2" fill="none" pathLength={100} strokeDasharray="18 117"/>
      </g>
    </g>)}
    {pulse>0&&<g key={pulse} className={s.tempest}>
      {sides.map(side=><g key={side} transform={mirror(side)}>
        <g transform={side?"translate(0 950) scale(1 -1)":undefined}>
          {[387,613].map(y=><g key={y} transform={pin(56,y)}>
            <use href={"#"+id+"spark"} className={s.charge}/>
          </g>)}
          {fractures.map((d,i)=><g key={d} className={s.discharge} strokeLinejoin="bevel" fill="none"
            strokeDasharray="100 101" style={offset((i>1?.36:.08)+side*.05)}>
            <path d={d} pathLength={100} stroke="#5c68ff" strokeWidth={i<2?28:12} opacity=".21"/>
            <path d={d} pathLength={100} stroke="#4bbaff" strokeWidth={i<2?11:5} opacity=".52"/>
            <path d={d} pathLength={100} stroke="#e6feff" strokeWidth={i<2?3.2:1.8}/>
          </g>)}
          {[[229,398],[433,516],[552,443],[712,471]].map(([x,y],i)=><g key={x} transform={pin(x,y)}>
            <use href={"#"+id+"spark"} className={s.snap} style={offset(.34+i*.185)}/>
          </g>)}
        </g>
      </g>)}
      <g transform="translate(800 475)">
        <circle r="227" fill={paint(id+"blue")} className={s.snap} style={offset(.85)}/>
        <g transform="scale(2.1)"><use href={"#"+id+"spark"} className={s.snap} style={offset(.95)}/></g>
      </g>
    </g>}
  </>;
}

const magma=[
  "M31 -50 Q 7 12 25 100 T48 190 T21 296 T54 435 T18 585 T41 741 T25 903 T51 1069",
  "M66 -38 Q 16 101 69 189 T43 308 T39 427 T51 592 T65 702 T35 817 T63 1024",
];
const vein=rift("M28 573 L113 537 134 549 196 542 212 516 268 529 294 497 318 504 379 472 434 477 451 453 540 470 568 508 605 485 637 496 712 461",97);
function Furnace({id,pulse}:Layer){
  return <>
    <defs><Lantern id={id+"lava"} color="#f54c09"/>
      <linearGradient id={id+"flow"} x2=".15" y2=".93">
        <stop stopColor="#8e1614"/><stop offset=".26" stopColor="#ff7a1d"/>
        <stop offset=".42" stopColor="#ba2814"/><stop offset=".65" stopColor="#ff6f20"/>
        <stop offset=".84" stopColor="#9a1d12"/><stop offset="1" stopColor="#ff5f12"/>
      </linearGradient>
    </defs>
    {sides.map(side=><g key={side} transform={mirror(side)}>
      {magma.map((d,i)=><g key={i} fill="none" opacity={i ? .31 : .44}>
        <path d={d} stroke="#350e10" strokeWidth={i?31:43}/>
        <path d={d} stroke="#b8290f" strokeWidth={i?16:32}/>
        <path d={d} stroke={paint(id+"flow")} strokeWidth={i?11:23} opacity=".94"/>
        <path className={s.travel} stroke="#ff9b39" d={d} pathLength={100} strokeWidth={i?7:14} strokeLinecap="round"
          strokeDasharray="6 2 2 9 4 2" style={offset(i*-2.4-side*4,29+i*9)}/>
        <path className={s.travel} stroke="#fff5a1" strokeOpacity=".84" strokeLinecap="round" d={d} pathLength={100} strokeWidth={i?2.5:5.1}
          strokeDasharray="2 4 3 6 1 4 3 2" style={offset(i*-8-side*3,23+i*8)}/>
      </g>)}
      <path d={vein} stroke="#180d18" strokeWidth="6" fill="none"/>
      <path d={vein} stroke="#e97528" strokeWidth="1.7" strokeOpacity=".52" fill="none"/>
      {[125,373,569,798].map((y,i)=><g key={y} transform={pin(33,y)}>
        <ellipse rx="94" ry="178" fill={paint(id+"lava")} className={s.heat} style={offset(-i*2.6-side,5.5+i*.6)}/>
        {indices(3).map(n=><path key={n} d={flare} transform="scale(.22)" fill="#ffe690" className={s.ember} style={offset(-i*1.22-n*1.3-side,5.5+n)}/>)}
      </g>)}
    </g>)}
    {pulse>0&&<g key={pulse}>
      {sides.map(side=><g key={side} transform={mirror(side)}>
        <g className={s.weld} fill="none" strokeLinejoin="round" strokeLinecap="round" strokeDasharray="100 102" style={offset(side*.22)}>
          <path d={vein} pathLength={100} stroke="#ff5b14" strokeWidth="26" strokeOpacity=".34"/>
          <path d={vein} pathLength={100} stroke="#ff7e22" strokeWidth="8"/>
          <path d={vein} pathLength={100} stroke="#ffe987" strokeWidth="2.3"/>
        </g>
        {[112,276,441,623].map((x,i)=><g key={x} transform={pin(x,[538,512,469,485][i])}>
          <circle r="127" fill={paint(id+"lava")} className={s.snap} style={offset(i*.25+.14+side*.22,1.8)}/>
          {indices(7).map(j=><g key={j} transform={"rotate("+(-59+j*19)+")"}>
            <path className={s.eject} d="M-5 2 Q-3 -17 0 -31 Q6 -5 4 2 T-5 2" fill={j%2?"#fff3a0":"#ff8423"}
              style={offset(.31+i*.25+side*.22+jitter(j+i)*.22,1+jitter(j)*.8)}/>
          </g>)}
        </g>)}
      </g>)}
    </g>}
  </>;
}


// The telescope follows the ecliptic. When charged the chart joins the
// unconnected stars, from the long tail to the horn above the eye.
const dragon = [
  [[262,670],[335,706],[432,679],[492,594],[547,566],[664,584],[786,560],[863,488],[979,467],[1072,382],[1182,386],[1259,349],[1222,413],[1314,448],[1227,471],[1158,449],[1106,486],[1064,554],[985,590],[962,660],[871,725]],
  [[663,584],[605,523],[511,473],[365,295],[523,375],[665,397],[831,516],[728,388],[589,313],[512,211],[703,278],[863,325],[979,467]],
  [[664,584],[700,665],[774,707],[962,660],[939,582],[1061,554]],
  [[786,560],[836,616],[786,631],[700,665],[590,689],[642,627],[546,566]],
];
function CelestialDust({id}:{id:string}){
  return <g opacity=".78">
    <defs><g id={id+"stardust"}><circle r="3.4" fill="#ccedff"/><path d={flare} fill="#edfbff"/></g></defs>
    {indices(24).map(i=><g key={i} transform={pin(30+jitter(i+4)*1540,jitter(i+56)*960)+" scale("+(.15+jitter(i+31)*.57)+")"}>
      <use href={"#"+id+"stardust"} className={s.wink} style={offset(-i*2.35,3.4+jitter(i)*7.7)}/>
    </g>)}
  </g>;
}
function Observatory({id,pulse}:Layer){
  return <>
    <defs>
      <Lantern id={id+"ice"} color="#58cdff"/>
      <radialGradient id={id+"moon"} cx=".3" cy=".21" r=".8">
        <stop stopColor="#ffffdb"/><stop offset=".29" stopColor="#f4ae49"/><stop offset=".79" stopColor="#834853"/><stop offset="1" stopColor="#251933"/>
      </radialGradient>
    </defs>
    <CelestialDust id={id}/>
    <g transform="translate(800 475) scale(1 .89)">
      <g className={s.spin} style={offset(-6,81)}>
        <path d="M 54 0 H358" stroke="#dec58f" strokeWidth="2.2" opacity=".62"/>
        <path d="M268 0 L301 7 344 0 301 -7Z" fill="#221a1a" stroke="#e6c277" strokeWidth="2"/>
        <path d="M 282 0 L302 4 331 0 302 -4Z" fill="#88dbff"/>
        <circle cx="356" r="21" fill={paint(id+"moon")}/>
        <ellipse cx="356" rx="34" ry="8" fill="none" stroke="#ffebcc" strokeWidth="2" transform="rotate(-22 356 0)"/>
      </g>
      <g className={s.spin} style={{...offset(-28,51),animationDirection:"reverse"}}>
        <circle r="225" fill="none" stroke="#e4bd6b" strokeWidth="1.4" strokeOpacity=".6" strokeDasharray="2.8 8.98"/>
        <circle cx="225" r="29" fill={paint(id+"ice")}/>
        <path d="M225 -14 L235 0 225 14 215 0Z" fill="#8fd7f8" stroke="#e2eddd" strokeWidth="1.5"/>
      </g>
    </g>
    <g>
      {dragon.map((path,i)=><g key={i}>
        {path.map(([x,y],j)=><circle key={j} cx={x} cy={y} r={j%3?1.65:2.7} fill="#cee8f4" opacity=".51"/>)}
      </g>)}
    </g>
    {pulse>0&&<g key={pulse} className={s.afterimage}>
      <g className={s.constellate}>
        <path d="M285 687 Q400 762 514 581 Q581 643 669 596 L663 584 365 295 Q545 387 665 397 L831 516 589 313 512 211 Q692 295 863 325 L979 467 1072 382 1182 386 1259 349 1222 413 1314 448 1227 471 1158 449 1106 486 1064 554 985 590 962 660 Q752 689 666 602 Q600 605 515 604 Q330 751 285 687"
          opacity=".29" fill={paint(id+"crystal")}/>
        <path d="M365 295 Q565 511 865 530 Q758 426 665 397 Q726 473 768 509 Q595 428 365 295 M512 211 Q711 332 902 456 Q805 321 512 211 M609 598 Q478 696 355 697 Q519 711 630 600" fill={paint(id+"ice")} opacity=".47"/>
        <path d="M1254 431 L1197 417 1143 391 1121 431 998 505 1093 420 1063 426 1084 392 1146 405 1163 398 1189 417Z" fill="#d1efff" opacity=".49"/>
      </g>
      {dragon.map((path,i)=>{
        const d="M"+path.map(([x,y])=>x+" "+y).join("L");
        return <g key={i}>
          <g className={s.chart} strokeDasharray="100 102" fill="none" style={offset(i*.29)}>
            <path d={d} pathLength={100} stroke="#5895ef" strokeWidth="10" opacity=".26"/>
            <path d={d} pathLength={100} stroke="#cdfaff" strokeWidth="1.85" opacity=".8"/>
          </g>
          {path.map(([x,y],j)=><g key={j} transform={pin(x,y)}>
            <g className={s.appear} style={offset(i*.29+1.52*j/path.length)}>
              <circle r={j%3?23:44} fill={paint(id+"ice")}/>
              <path d={flare} transform={j%3?"scale(.46)":"scale(.83)"} fill="#fff7d6"/>
            </g>
          </g>)}
        </g>;
      })}
      <g transform="translate(1213 432)"><path d={flare} fill="#ffbe68" className={s.snap} style={offset(1.6,1.7)}/></g>
    </g>}
  </>;
}

function Eventide({id,pulse}:Layer) {
  return <>
    <defs>
      <Lantern id={id+"sun"} color="#ff7846"/>
      <radialGradient id={id+"photosphere"} cx=".42" cy=".46" r=".57">
        <stop stopColor="#883141"/><stop offset=".66" stopColor="#ef6732"/>
        <stop offset=".91" stopColor="#ffa643"/><stop offset="1" stopColor="#fff2b4"/>
      </radialGradient>
      <linearGradient id={id+"fire"} x2="0" y2="1">
        <stop stopColor="#f88855" stopOpacity="0"/><stop offset=".42" stopColor="#f97534" stopOpacity=".35"/>
        <stop offset="1" stopColor="#ffdf80"/>
      </linearGradient>
      <linearGradient id={id+"flare"}>
        <stop stopColor="#f39059" stopOpacity="0"/><stop offset=".35" stopColor="#ff7046"/>
        <stop offset=".54" stopColor="#ffdfad"/><stop offset=".82" stopColor="#cd7aff"/>
        <stop offset="1" stopColor="#dc93f1" stopOpacity="0"/>
      </linearGradient>
    </defs>
    <CelestialDust id={id}/>
    <g transform="translate(800 475) scale(1 .9)">
      <g className={s.spin} style={offset(-21,89)}>
        {indices(12).map(i=><path key={i} d="M-172 -80 Q-186 -102 -146 -142 Q-163 -105 -162 -92Z"
          opacity={.23+jitter(i)*.26} fill={i%2?"#ff8442":"#fcab69"} transform={"rotate("+i*30+")"}/>)}
      </g>
    </g>
    {pulse>0&&<g key={pulse} transform="translate(800 475)">
      <g className={s.umbra}>
        <circle r="384" fill={paint(id+"sun")} opacity=".33"/>
        <circle r="198" fill="none" stroke="#ff6229" strokeWidth="22" opacity=".36"/>
        <circle r="187" fill="none" stroke="#ffcb7b" strokeWidth="4.4"/>
      </g>
      <g transform="rotate(-11)">
        <g className={s.flare}>
          <path d="M-782 0 L-200 -27 Q-3 -37 251 -21 L791 0 301 14 Q-48 14 -218 24Z" fill={paint(id+"flare")} opacity=".46"/>
          <path d="M-772 0 L-262 -3 200 -7 811 0 211 4 -192 5Z" fill={paint(id+"flare")}/>
          <circle cx="185" r="139" fill={paint(id+"sun")}/>
          <path transform="translate(185 0) scale(2.6)" d={flare} fill="#fff9c9"/>
        </g>
      </g>
      {indices(28).map(i=><g key={i} transform={"rotate("+(i*360/28)+")"}>
        <path d="M0 -2 Q-8 -33 0 -94 Q4 -33 0 -2" fill={i%2?"#f7b256":"#f6e4a6"} className={s.shard}
          style={offset(.48+jitter(i)*.59,1.3+jitter(i+4)*1.08)}/>
      </g>)}
    </g>}
  </>;
}

function Transit({id,pulse}:Layer){
  return <>
    <defs>
      <Lantern id={id+"aurora"} color="#7478c5"/>
      <linearGradient id={id+"ray"} x2=".17" y2="1">
        <stop stopColor="#d1c2d6"/><stop offset=".19" stopColor="#b184d3"/><stop offset=".55" stopColor="#504783"/><stop offset=".93" stopColor="#192253"/>
      </linearGradient>
      <g id={id+"fin"}>
        <path d="M58 -4 Q12 -19 -26 -114 C-26 -64 -103 -41 -37 -1 L21 6Z" fill={paint(id+"ray")} stroke="#b3b6dd" strokeOpacity=".41" strokeWidth="1.7"/>
        <path d="M40 -2 Q-9 -35 -24 -98 C-26 -62 -77 -41 -27 -5 Q-2 2 40 -2" fill={paint(id+"aurora")} opacity=".63"/>
        {indices(7).map(i=><path key={i} d={"M"+(24-i*8)+" -3 Q"+(-11-i*8)+" -29 "+(-25-i*3)+" "+(-88+i*9)} stroke={i%2?"#274479":"#bdd7ec"} strokeOpacity=".47" strokeWidth="1.1" fill="none"/>)}
        {indices(8).map(i=><circle key={i} cy={-24-i*8} cx={-49+i*3.7} r={2.1-i*.14} fill="#9cd9db"/>)}
        <path d="M5 -2 Q51 -33 74 -16 L48 -13 39 0Z" fill={paint(id+"ray")}/>
      </g>
    </defs>
    <CelestialDust id={id}/>
    {indices(3).map(i=><g key={i} transform={pin(910+i*223,116+i*278)+" rotate(-33)"}>
      <g className={s.shooting} style={offset(i*-5.1,16+i*1.5)}>
        <path d="M0 0 L182 -2 L209 0 L172 2Z" fill="#bacaff" opacity=".57"/>
        <path d={flare} transform="translate(192 0)" fill={paint(id+"crystal")}/>
      </g>
    </g>)}
    {pulse>0&&<g key={pulse}>
      {[1.18,.59,.46].map((size,i)=><g key={i} transform={pin(i*-29,[695,567,784][i])+" rotate(-11)"}>
        <g className={s.migrate} style={offset(i*.43,4.6+i*.31)}>
          <g transform={"scale("+size+")"}>
            <ellipse cx="-57" rx="200" ry="134" fill={paint(id+"aurora")} opacity=".37"/>
            <g className={s.glide} style={offset(i*-.29)}>
              <path d="M-36 2 C-97 27 -137 -39 -225 -7 Q-153 -22 -102 6 Q-78 15 -36 10Z" fill="#88c6dc" opacity=".79"/>
              <path d="M-39 9 C-102 58 -176 -35 -312 15" stroke="#759ccf" opacity=".71" fill="none" strokeWidth="2" strokeDasharray="3 9"/>
              {sides.map(side=><g key={side} transform={side?"scale(1 -1)":undefined}>
                <g className={s.beat}><use href={"#"+id+"fin"}/></g>
              </g>)}
              <path d="M-75 0 Q-14 -13 37 -17 Q78 -4 36 15 Q11 16 -75 0" fill={paint(id+"ray")} stroke="#9eb9d6" strokeWidth="1.8"/>
              <path d="M-47 0 Q29 -8 50 0 Q30 2 -47 0" fill="#b5b1d2"/>
              {[-1,1].map(sign=><circle key={sign} cx="40" cy={sign*9} r="3.5" fill="#a8e3f3"/>)}
            </g>
          </g>
        </g>
      </g>)}
    </g>}
  </>;
}


// Equal pitch tooth profiles and inverse angular velocities keep the wheels
// in mesh. Two counterweights move opposite the escape arm.
function teeth(count:number){
  return indices(count*4).map(i=>{
    const angle=i*Math.PI/(count*2),r=(i%4<2?52:46);
    return (r*Math.cos(angle)).toFixed(2)+","+(r*Math.sin(angle)).toFixed(2);
  }).join(" ");
}
function Wheel({name,alloy,count}:{name:string;alloy:string;count:number}){
  return <g id={name}>
    <circle r="48" cy="6" fill="#100915" opacity=".76"/>
    <polygon points={teeth(count)} fill={paint(alloy)} stroke="#311b17" strokeWidth="1.75"/>
    <circle r="43" fill="#311e1b" stroke="#ffe5a1" strokeWidth=".9"/>
    <circle r="39" fill="#0c1018" stroke={paint(alloy)} strokeWidth="4"/>
    <circle r="32" fill="none" stroke="#51372d" strokeWidth="1.3"/>
    {indices(6).map(i=><g key={i} transform={"rotate("+i*60+")"}>
      <path d="M0 -6Q16 -2 38 -8V-2Q18 1 0 6Z" fill={paint(alloy)} stroke="#a57135"/>
      <path d="M18 0L32 -3" stroke="#472327" strokeWidth="1.4"/>
      <circle cx="41" r="1.55" fill="#f9d783"/>
    </g>)}
    <circle r="13" fill={paint(alloy)} stroke="#502d23" strokeWidth="2"/>
    <circle r="7.5" fill={count===24?"#135153":"#642526"} stroke="#fdd08c" strokeWidth="1.4"/>
    <circle r="2.4" cx="-1.8" cy="-2.4" fill="#fff9c2"/>
  </g>;
}
function Clock({id,pulse}:Layer){
  return <>
    <defs>
      <linearGradient id={id+"bronze"} x1="0" y1="0" x2="1" y2="1">
        <stop stopColor="#68402a"/><stop offset=".21" stopColor="#bd7e48"/>
        <stop offset=".36" stopColor="#ffdc97"/><stop offset=".52" stopColor="#73371e"/>
        <stop offset=".74" stopColor="#dfa45d"/><stop offset=".88" stopColor="#ffe3ae"/><stop offset="1" stopColor="#ac7148"/>
      </linearGradient>
      <Lantern id={id+"spark"} color="#ffb95b"/>
      <Wheel name={id+"large"} alloy={id+"bronze"} count={24}/>
      <Wheel name={id+"little"} alloy={id+"bronze"} count={16}/>
    </defs>
    {sides.map(side=><g key={side} transform={mirror(side)}>
      <path d="M-8 0 H110 V1000 H-8Z" fill="#261624" opacity=".44"/>
      <path d="M103 0 V1000 M110 0 V1000" stroke="#b78354" strokeOpacity=".62" strokeWidth="1.75"/>
      {indices(6).map(i=><g key={i} transform={pin(46,12+i*177)} opacity=".8">
        <g transform="scale(1.08)">
          <use href={"#"+id+"large"} className={s.spin} style={offset(0,39)}/>
        </g>
        <g transform="translate(0 88.5) scale(.72) rotate(4)">
          <use href={"#"+id+"little"} className={s.spin} style={{...offset(0,26),animationDirection:"reverse"}}/>
        </g>
      </g>)}
      {side===0 && <g transform={pin(125,409)}>
        <g className={s.pendulum} style={offset(-1.9*side)}>
          <path d="M0 0 V179" stroke="#312016" strokeWidth="11"/>
          <path d="M0 0 V179" stroke="#eabd7c" strokeWidth="5"/>
          <circle cy="178" r="26" fill={paint(id+"bronze")} stroke="#2d1516" strokeWidth="5"/>
          <circle cy="178" r="17" stroke="#dcd1b7" strokeWidth="1.4" fill={paint(id+"black")}/>
          <path d="M0 164 L10 178 0 192 -10 178Z" fill={paint(id+"opal")}/>
        </g>
        <circle r="12" fill={paint(id+"bronze")} stroke="#2f1914" strokeWidth="4"/>
      </g>}
    </g>)}
    <g transform="translate(800 475) scale(1 .89)" opacity=".85">
      <g className={s.spin} style={offset(-131,155)}>
        <path d="M86 -5 L139 -10 189 0 139 10 86 5Z" fill={paint(id+"gilt")} stroke="#ffce8d" strokeWidth="1.8"/>
      </g>
      <g className={s.step}>
        <path d="M89 -3 L208 -5 235 0 208 5 89 3Z" fill={paint(id+"gilt")} stroke="#d6995f" strokeWidth="1.7"/>
      </g>
    </g>
    {pulse>0&&<g key={pulse} className={s.afterimage} transform="translate(800 475)">
      <g className={s.clockwork}>
        {indices(13).map(i=><g key={i} transform={"rotate("+i*360/13+") translate(0 -242)"}>
          <g className={s.appear} style={offset(i*.113)}>
            <circle r="38" fill={paint(id+"spark")}/>
            <path d="M0 -27 L8 -4 0 14 -8 -4Z" fill={paint(id+"opal")} stroke="#ab7341" strokeWidth="1.4"/>
          </g>
        </g>)}
      </g>
      <g transform="translate(0 -283)">
        <g className={s.medal}>
          <circle r="100" fill={paint(id+"spark")}/>
          <circle r="47" fill={paint(id+"steel")} stroke={paint(id+"gilt")} strokeWidth="6"/>
          <path d="M-33 -14 L-15 14 M-15 -14 L-33 14 M-6 -14 V14 M9 -14 V14 M24 -14 V14"
            stroke="#ffdaa5" strokeWidth="5"/>
        </g>
      </g>
    </g>}
  </>;
}

function Sepulchre({id,pulse}:Layer){
  return <>
    <defs>
      <Lantern id={id+"mist"} color="#29dcb3"/>
      <linearGradient id={id+"veil"} x2="0" y2="1">
        <stop stopColor="#e2fff0"/><stop offset=".3" stopColor="#72edce"/><stop offset=".92" stopColor="#45bcec" stopOpacity=".09"/>
      </linearGradient>
      <g id={id+"ghost"}>
        <ellipse rx="103" ry="154" fill={paint(id+"mist")} opacity=".58"/>
        <path d="M-9 -62 C-23 -43 -26 -22 -41 -12 L-78 -27 Q-55 -2 -46 16 C-37 36 -29 83 -71 133 Q-15 97 -11 50 Q-26 104 -27 151 L16 68 38 92 C34 68 32 40 49 13 L93 -36 Q58 -6 18 -14 Q17 -53 -9 -62" fill={paint(id+"veil")} opacity=".65"/>
        <path d="M-9 -62 L-37 -16 Q-29 1 -20 0 L-51 26 Q-23 21 -8 1 Q15 15 40 14 L20 -16 Q8 -60 -9 -62" fill="#18515b"/>
        <path d="M-9 -62 Q-38 -37 -33 -4 Q-15 -43 8 -20 L19 -4 Q12 -43 -9 -62" fill={paint(id+"veil")}/>
        <path d="M-24 -8 Q-21 -27 -9 -31 Q-2 -31 6 -14 L-5 0Z" fill="#091e2b"/>
        <path d="M-59 -37 Q-42 -12 -13 -5 C-35 1 -51 42 -56 77 Q-53 36 -78 42 Q-57 14 -89 -36 L-63 -21 L-85 -69Z" fill={paint(id+"veil")} opacity=".71"/>
        <path d="M16 -12 Q59 -6 85 -65 L73 -27 108 -49 Q69 -6 55 37 L53 8 6 56 Q27 15 9 2Z" fill={paint(id+"veil")} opacity=".82"/>
        <path d="M-22 -14 L-18 -31 -8 -38 -9 -51 4 -31 5 -8 -5 -26Z M-21 -21 L-36 -47 -23 -41 -18 -66 -8 -51 -2 -78 1 -52 15 -59 8 -42 16 -43 9 -29 -8 -48Z" fill={paint(id+"steel")} stroke="#aeffd8" strokeWidth="1.3"/>
        <path d="M-24 85 Q34 8 -8 -5 Q7 31 -38 71 Q-28 37 -43 18 C-3 11 -31 116 -62 120 Q-38 121 -24 85 M12 12 Q27 55 6 81 Q28 72 33 42Z" opacity=".62" fill={paint(id+"veil")}/>
        <path d="M-9 -26 L-14 -14 -9 -7 -6 -15Z" fill="#dbfff2"/>
        <path d="M-54 42 Q-17 72 -48 119 M36 28 Q10 75 31 93 M-86 -36 Q-36 10 -69 47" stroke="#bcfff2" fill="none" opacity=".75" strokeWidth="1.3"/>
        <circle cx="-9" cy="-16" r="32" fill={paint(id+"mist")} opacity=".62"/>
      </g>
    </defs>
    {sides.map(side=><g key={side} transform={mirror(side)}>
      {indices(5).map(i=><g key={i} transform={pin(59+7*Math.sin(i*2),76+i*223)}>
        <g className={s.breathe} style={offset(-i*1.9-side,4.6+i*.7)}>
          <ellipse rx="81" ry="119" fill={paint(id+"mist")}/>
          <path d="M-4 -5 Q-37 -28 8 -70 Q-9 -43 9 -32 Q32 -21 7 7 Q13 -19 -4 -5" fill={paint(id+"veil")} opacity=".66"/>
          <path d="M-6 1 Q-17 -11 -5 -27 Q18 -2 3 0" fill="#c7fff4"/>
        </g>
        {indices(3).map(n=><g key={n} transform={pin(n*13-16,12)}>
          <path className={s.wisp} style={offset(-i*2-n*1.7-side,6+n)} d="M0 3 Q-3 1 0 -9 Q3 1 0 3" fill="#a7ffed"/>
        </g>)}
      </g>)}
      <path d="M18 608 Q201 536 419 632 Q149 544 33 685 M18 303 Q257 201 473 257 Q230 217 42 331" fill={paint(id+"mist")} opacity=".23" className={s.haze} style={offset(-side*3.74)}/>
    </g>)}
    {pulse>0&&<g key={pulse}>
      {sides.map(side=><g key={side} transform={mirror(side)}>
        <path d="M39 758 Q115 551 217 592 Q380 647 530 322 T762 191" fill="none" stroke="#6bffdc" strokeOpacity=".5" strokeWidth="2" pathLength={100}
          strokeDasharray="8 101" className={s.phantomTrace}/>
        {[.83,.49,.36].map((scale,i)=><g key={i} transform={pin(48+i*65,740+i*50)}>
          <g className={s.pilgrimage} style={offset(side*.19+i*.42,4.1+i*.18)}>
            <g transform={"scale("+scale+")"}><use href={"#"+id+"ghost"}/></g>
          </g>
        </g>)}
      </g>)}
    </g>}
  </>;
}

function Archive({id,pulse}:Layer){
  return <>
    <defs>
      <Lantern id={id+"lamp"} color="#ff9c29"/>
      <linearGradient id={id+"vellum"}>
        <stop stopColor="#b76a37"/><stop offset=".21" stopColor="#ffce85"/><stop offset="1" stopColor="#fff4bd"/>
      </linearGradient>
      <g id={id+"folio"}>
        <path d="M0 10 Q-28 -27 -79 -19 L-88 56 Q-43 47 0 71Z" fill="#562938" stroke={paint(id+"gilt")} strokeWidth="3"/>
        <path d="M0 11 Q-28 -24 -78 -14 L-81 54 Q-37 50 0 70Z" fill={paint(id+"gilt")}/>
        {indices(4).map(i=><path key={i} d="M0 8 Q-21 -25 -76 -23 L-78 49 Q-35 40 0 66Z" transform={"translate("+(-4+i)+" "+(-i*1.9)+")"}
          fill="#e0ae72" stroke="#905837" strokeWidth=".9"/>)}
        <path d="M0 3 Q-17 -35 -74 -32 L-77 45 Q-38 33 0 63Z" fill={paint(id+"vellum")} stroke="#9f6639" strokeWidth="1.5"/>
        <path d="M-67 -25 Q-39 -26 -8 -3 L-7 49 Q-29 32 -69 36Z" stroke="#9d6b45" fill="none" strokeWidth="1.38"/>
        <path d="M-60 -14 Q-30 -18 -14 2 M-61 -5 Q-30 -7 -14 13 M-61 8 Q-30 5 -14 25 M-62 21 Q-30 18 -14 37 M-61 26 Q-25 23 -22 36 M-61 2 Q-33 -1 -19 14" stroke="#794429" fill="none" strokeWidth="1.6" strokeDasharray="6 3 2 1 11 4"/>
        <path d="M-73 -31 L-41 -28 -69 -22 -74 -7 Z M-76 43 L-52 43 -65 38 -75 18Z M-4 7 L-8 56 -2 60Z" fill={paint(id+"gilt")}/>
        <path d="M-48 -17 C-67 -23 -62 2 -52 0 Q-46 -6 -58 -7" fill="none" stroke="#9c4029" strokeWidth="1.9"/>
      </g>
      <g id={id+"feather"}>
        <path d="M-2 24 Q-33 -2 0 -51 Q26 -11 8 14 L4 10 3 21Z" fill={paint(id+"vellum")}/>
        <path d="M0 -41 L0 42 M0 9 L-12 -5 M0 -4 L9 -15" stroke="#c78340" strokeWidth="2.5" fill="none"/>
      </g>
    </defs>
    {sides.map(side=><g key={side} transform={mirror(side)}>
      {indices(6).map(i=><g key={i} transform={pin(24+jitter(i)*111,80+i*157)}>
        <circle className={s.wisp} style={offset(-i*2.18-side,6+i*.47)} r="2.6" fill="#ffdc82"/>
      </g>)}
    </g>)}
    {pulse>0&&<g key={pulse} transform="translate(198 726) rotate(-16)">
      <g className={s.bookFlight}>
        <circle r="158" fill={paint(id+"lamp")} opacity=".42"/>
        {sides.map(side=><g key={side} transform={side?"scale(-1 1)":undefined}>
          <use className={s.pageBeat} href={"#"+id+"folio"}/>
        </g>)}
        <path d="M-5 5 V64 L0 83 5 64 V5Z" fill={paint(id+"plasma")}/>
      </g>
      {indices(7).map(i=><g key={i} transform={pin(i*137,0)}>
        <g className={s.unbound} style={offset(i*.37+.17)}>
          <g transform={"scale("+(i%2?.46:.66)+")"}><use href={"#"+id+"feather"}/></g>
        </g>
      </g>)}
    </g>}
  </>;
}


// A small exit plays around the last visible seat location. Its exact centre
// and the active cards are protected by the caller's live cutout mask.
type Tableau={world:SkyWorld;id:string};
function Departure({world,id,focal}:Tableau & Pick<StoryProps,"focal">){
  const x=Math.max(120,Math.min(1480,focal?.x??800));
  const y=Math.max(124,Math.min(844,focal?.y??460));
  const direction=x>800?-1:1;
  return <g transform={pin(x,y)+" scale("+direction+" 1)"}>
    <g className={s.exit}>
      {world==="storm"&&<>
        <path d="M-136 27 L-87 35 -47 -23 -52 -13 -13 -1 -11 15 42 -25 73 7 106 -43 99 -31 216 -22"
          fill="none" stroke="#cdfaff" strokeWidth="4" strokeLinejoin="bevel" pathLength={100}
          strokeDasharray="44 102" className={s.drain}/>
        <use href={"#"+id+"spark"} className={s.shortOut}/>
        <path d="M-18 -61 L-26 -28 -12 -18 -58 48 0 21 36 60 24 5 33 -16 63 -38" fill="none" stroke="#77d6ff" strokeWidth="2.5"/>
        <g className={s.collapse}>
          <path d="M-57 -50 L-30 -77 29 -75 63 -40 45 34 -11 69 -64 25Z" fill="none" stroke="#88d6ff" strokeWidth="4" strokeDasharray="52 8"/>
          <path d="M15 -68 L-31 8 1 3 -10 54 37 -12 2 -2Z" fill={paint(id+"crystal")}/>
        </g>
      </>}
      {world==="forge"&&<>
        <circle r="130" fill={paint(id+"lava")} className={s.shortOut}/>
        <g className={s.collapse}>
          <circle r="67" fill="none" stroke="#fe843b" strokeWidth="5" strokeDasharray="26 12"/>
          <path d="M-71 -13 L-33 -15 6 20 30 18 69 39 M-37 53 L-11 19 4 20 22 -16 11 -49" stroke="#ffe47f" strokeWidth="4" fill="none"/>
        </g>
        {indices(13).map(i=><g key={i} transform={"rotate("+(i*360/13)+")"}>
          <g className={s.cinder} style={offset(i*.024)}>
            <path d="M-4 0 L3 53 7 0" fill="#ff902e"/>
            <path d="M-12 0L-7-12 5-9 13 5 1 16Z" fill="#56291d" stroke="#ff9450"/>
            <circle cx="4" cy="4" r="3.8" fill="#ffcb60"/>
          </g>
        </g>)}
      </>}
      {world==="orrery"&&<g className={s.shortOut}>
        {indices(10).map(i=><g key={i} transform={"rotate("+(i*36)+") translate(95 0)"}>
          <use className={s.noon} href={"#"+id+"stardust"} style={offset(i*.075)}/>
        </g>)}
        <path d="M-92 -45 Q-22 -125 56 -76 L90 -43 M38 74 Q-62 96 -82 33 M-62 38 L-30 -54 41 9 37 -41" fill="none" stroke={paint(id+"gilt")} strokeWidth="2.35"/>
        <circle r="73" fill={paint(id+"ice")}/>
      </g>}
      {world==="eclipse"&&<>
        <g className={s.shortOut}>
          <circle r="122" fill={paint(id+"sun")}/>
          <circle r="56" fill="#14122d" stroke="#ffc166" strokeWidth="4"/>
        </g>
        {indices(7).map(i=><g key={i} transform={"rotate("+(i*360/7)+")"}>
          <path d="M-7 36 Q-2 7 14 -16 Q-3 21 -7 36" fill={paint(id+"flare")} className={s.infall} style={offset(i*.063)}/>
        </g>)}
      </>}
      {world==="transit"&&<g className={s.lastStar}>
        <ellipse rx="83" ry="51" fill={paint(id+"aurora")}/>
        <path d="M-176 15 L-16 -8 4 0 -26 5Z" fill="#f4bef6"/>
        <use href={"#"+id+"stardust"} transform="scale(2)"/>
      </g>}
      {world==="clock"&&<>
        <g className={s.shortOut}><circle r="112" fill={paint(id+"spark")}/></g>
        <use href={"#"+id+"large"} className={s.unwind}/>
        <g transform="translate(90 -16) scale(.68 -.68)">
          <use href={"#"+id+"little"} className={s.release} style={offset(.12)}/>
        </g>
      </>}
      {world==="crypt"&&<g className={s.farewell}>
        <use href={"#"+id+"ghost"}/>
        <path d="M-22 11 Q4 70 -37 127 M27 18 Q0 54 42 112" stroke="#7afbe7" fill="none" strokeWidth="2"/>
      </g>}
      {world==="library"&&<>
        {sides.map(side=><g key={side} transform={side?"scale(-1 1)":undefined}>
          <use href={"#"+id+"folio"} className={s.bind}/>
        </g>)}
        <g transform="rotate(12)"><use href={"#"+id+"feather"} className={s.farewell}/></g>
        {[0,1,2].map(i=><g key={i} transform={"rotate("+(-55+i*44)+")"}>
          <path d="M-22 -19 Q-8 -28 15 -22 L19 15 L-19 22Z" fill={paint(id+"vellum")} className={s.cinder} style={offset(.28+i*.071)}/>
        </g>)}
      </>}
    </g>
  </g>;
}

function Finale({world,id}:Tableau) {
  return <g className={s.victory}>
    {world==="storm"&&<>
      {sides.map(side=><g key={side} transform={mirror(side)}>
        <g className={s.discharge} stroke="#d6fbff" strokeWidth="5" strokeDasharray="100 101" fill="none">
          <path pathLength={100} d="M30 384 L212 277 291 301 399 183 440 194 566 145 625 232 736 212 800 111"/>
          <path pathLength={100} d="M45 739 L320 677 410 712 594 646 639 685 777 689 800 769"/>
        </g>
        {[[212,277],[399,183],[566,145],[410,712],[639,685]].map(([x,y],i)=><g key={x} transform={pin(x,y)}>
          <use href={"#"+id+"spark"} className={s.appear} style={offset(.25+i*.18)}/>
        </g>)}
      </g>)}
      {sides.map(side=><g key={side} transform={mirror(side)}>
        <path d="M30 384 L212 277 291 301 399 183 440 194 566 145 625 232 736 212 800 111 M45 739 L320 677 410 712 594 646 639 685 777 689 800 769" fill="none" stroke="#b9e5ff" opacity=".61" strokeWidth="1.8"/>
      </g>)}
      <g transform="translate(800 229)"><g className={s.rise}>
        <ellipse rx="413" ry="262" fill={paint(id+"blue")} opacity=".77"/>
        <ellipse rx="245" ry="84" cy="62" fill={paint(id+"black")}/>
        <path d="M-150 -64 Q0 -8 150 -64 L118 50 Q0 3 -118 50Z" fill="#14273e" stroke={paint(id+"steel")} strokeWidth="8"/>
        {sides.map(side=><g key={side} transform={side?"scale(-1 1)":undefined}>
          <path d="M-211 -97 Q-173 -18 -108 -31 L-108 -117 Q-71 -50 -25 -44 L-4 9 -13 83 -152 104 Q-136 22 -211 -97Z" fill={paint(id+"steel")} stroke="#183348" strokeWidth="3"/>
          <path d="M-186 -52 Q-116 10 -81 -33 Q-79 -3 -26 -7 L-43 60 Q-70 78 -128 66 Q-140 -9 -186 -52Z" fill="#122746" stroke="#c5b17e" strokeWidth="2"/>
          <path d="M-134 -5 L-86 56 -103 -92 -77 2 -28 31 -104 63Z" fill={paint(id+"gilt")}/>
          <path d="M-152 53 L-4 42 -7 102 -157 96Z" fill={paint(id+"steel")} stroke={paint(id+"gilt")} strokeWidth="5"/>
          {[-124,-86,-48].map(x=><path key={x} transform={pin(x,74)} d="M0 -20 L16 0 0 17 -16 0Z" stroke="#eabf65" strokeWidth="2" fill={paint(id+"crystal")}/>)}
          <use href={"#"+id+"spark"} transform="translate(-108 -98) scale(.74)"/>
          <use href={"#"+id+"spark"} transform="translate(-201 -79)"/>
        </g>)}
        <path d="M0 -165 Q18 -65 69 -12 L0 123 -69 -12 Q-18 -65 0 -165Z" fill={paint(id+"steel")} stroke={paint(id+"gilt")} strokeWidth="6"/>
        <path d="M0 -101 L43 -12 0 76 -43 -12Z" fill={paint(id+"crystal")} stroke="#e3bf7d" strokeWidth="3"/>
        <path d="M0 -98 L-39 -12 0 73 -13 -8 37 -12Z" fill="#befffe" opacity=".72"/>
        <use href={"#"+id+"spark"} transform="translate(0 -143) scale(1.35)"/>
      </g></g>
    </>}
    {world==="forge"&&<>
      <g transform="translate(800 276)">
        <ellipse rx="571" ry="182" fill={paint(id+"lava")} className={s.lustre}/>
        {sides.map(side=><g key={side} transform={side?"scale(-1 1)":undefined}>
          <g className={s.rise}>
            <path d="M-8 23 Q-183 -72 -248 -16 Q-374 25 -518 -102 Q-390 63 -300 74 Q-117 141 -43 53Z" fill={paint(id+"lava")}/>
            {indices(15).map(i=>{
              const u=i/14,w=514-221*u-65*u*u;
              const x=-26-u*35,y=39+14*u;
              const d="M"+x+" "+y+" C-159 "+(-203+258*u)+" -290 "+(99*u-65)+" "+(-w)+" "+(-203+321*u)+
                " Q"+(45-w)+" "+(-100+309*u)+" -184 "+(22+112*u)+" Q-127 "+(26+63*u)+" "+x+" "+(y+16);
              return <g key={i} className={s.plume} style={offset(.14+i*.055)}>
                <path d={d} fill={i%2?paint(id+"plasma"):"#e66b356e"} stroke={i%2?"#fff59b7b":"#fff2ad99"} strokeWidth="2"/>
                <path d={d} transform="translate(0 13) scale(.89 .8)" fill={paint(id+"lava")} opacity=".62"/>
              </g>;
            })}
            <path d="M-7 33 C-162 -124 -309 16 -511 -186 Q-429 -24 -250 -30 C-116 -26 -154 69 -19 66Z" fill={paint(id+"gilt")}/>
            <path d="M-16 41 C-183 -95 -278 -13 -476 -149 Q-397 -54 -219 -42 Q-113 -40 -16 41" fill="#ffbc50"/>
            <path d="M-13 84 Q-131 175 -171 327 Q-91 194 -27 182 L-8 109Z" fill={paint(id+"plasma")}/>
            {indices(9).map(i=><g key={i} transform={pin(-188-i*46,32+jitter(i)*115)}>
              <path d={flare} fill="#ffde8f" className={s.ember} style={offset(-i*.27,3.7)}/>
            </g>)}
          </g>
        </g>)}
        <g className={s.rise}>
          {sides.map(side=><g key={side} transform={side?"scale(-1 1)":undefined}>
            <path d="M-14 100 Q-49 15 -124 43 Q-58 9 -22 24 Q-43 -16 -62 -28 Q-24 -21 -8 0 L-4 22Z" fill={paint(id+"plasma")}/>
            <path d="M-24 67 C-40 18 -106 29 -163 36 Q-101 21 -48 19 L-12 35" fill={paint(id+"gilt")} stroke="#fbcd7b" strokeWidth="2"/>
          </g>)}
          <path d="M0 124 C-110 23 43 -18 -76 -157 Q-2 -123 -7 -76 L-15 -184 Q33 -146 30 -76 Q70 -79 96 -25 Q66 -40 46 -31 Q6 -14 37 34 Q37 84 0 124" fill={paint(id+"plasma")} stroke="#ffdf93" strokeWidth="3"/>
          <path d="M0 109 Q-29 35 8 -41 Q16 37 22 61Z M38 -68 L88 -31 45 -47Z" fill="#ffe6a1"/><path d="M-14 70 Q-65 -7 -23 -82 Q-38 -16 -14 16 L12 -22 -5 71Z" fill={paint(id+"gilt")} opacity=".72"/>
          <path d="M17 -63 L43 -55 31 -43Z" fill="#672126"/>
          <circle cx="31" cy="-53" r="4.4" fill="#fffceb"/>
        </g>
      </g>
    </>}
    {world==="orrery"&&<g transform="translate(800 475)">
      <g className={s.coronation}>
        {[298,345,392].map((r,i)=><circle key={r} r={r} fill="none" stroke="#f9e195" strokeWidth={i===1?6:1.7}
          strokeDasharray={i===1?"3 12":"65 8"}/>)}
        {indices(16).map(i=><g key={i} transform={"rotate("+(i*22.5)+") translate(343 0)"}>
          <g className={s.appear} style={offset(.2+i*.08)}>
            <circle r="58" fill={paint(id+"ice")}/>
            <circle r={i%2?8:22} fill={paint(id+"moon")}/>
            <use href={"#"+id+"stardust"} transform="translate(-9 -9)"/>
          </g>
        </g>)}
      </g>
      {sides.map(side=><g key={side} transform={side?"rotate(180)":undefined}>
        <path d="M-214 -302 Q-530 -226 -592 0 Q-519 -206 -214 -302" fill="#8adfff" opacity=".63"/>
        <path d="M-294 -261 Q-438 -227 -590 0" stroke="#ffd984" fill="none" strokeWidth="3" strokeDasharray="9 6"/>
        <g transform="translate(-592 0) scale(1.8)">
          <circle r="47" fill={paint(id+"ice")}/>
          <use href={"#"+id+"stardust"}/>
        </g>
      </g>)}
    </g>}
    {world==="eclipse"&&<g transform="translate(800 475)">
      <g className={s.sunrise}>
        <circle r="455" fill={paint(id+"sun")}/>
        {indices(87).map(i=>{
          const radius=241+103*jitter(i)+51*Math.sin(i*.22)*Math.sin(i*.69);
          const d="M-18 -215 C-28 -261 -63 "+(-radius)+" -177 "+(-radius)+" Q-52 "+(-radius+11)+" -6 -206Z";
          return <g key={i} transform={"rotate("+i*360/87+")"}>
            <path d={d} fill={paint(id+"fire")} opacity={.34+.31*jitter(i+7)}/>
            <path d={d} fill="none" stroke={i%4?"#ffd681":"#e84f2b"} strokeWidth="1.25" strokeOpacity=".28"/>
          </g>;
        })}
        <circle r="228" fill="#ff8456" stroke="#fff8db" strokeWidth="3"/>
        <circle r="224" fill={paint(id+"photosphere")}/>
        {indices(22).map(i=><path key={i} d="M-133 -170 Q-48 -240 46 -203 T129 -136"
          stroke="#ffd578" transform={"rotate("+i*34+") scale("+(.52+.4*jitter(i))+")"}
          fill="none" strokeOpacity=".19" strokeWidth="1.5"/>)}
        <circle r="209" className={s.shadow} fill="#140c28"/>
      </g>
      <ellipse rx="797" ry="27" transform="rotate(-17)" fill={paint(id+"flare")} className={s.flare}/>
    </g>}

    {world==="transit"&&<>
      {sides.map(side=><g key={side} transform={side?"translate(1600 1000) rotate(180)":undefined}>
        <g transform="translate(0 246)">
          <ellipse cx="800" rx="800" ry="161" fill={paint(id+"aurora")} opacity=".45"/>
          {indices(4).map(i=><g key={i} transform={pin(-148,90*Math.sin(2*i))}>
            <g className={s.fleet} opacity=".78" style={offset(.38*i,4.2+i*.23)}>
              <g transform={"scale("+(i===0?1.62:.9)+")"}>
                <path d="M-180 0 Q-39 6 -7 -12 L63 0 -26 17Z" fill="#9cd6ef" opacity=".74"/>
                {sides.map(wing=><g key={wing} transform={wing?"scale(1 -1)":undefined}>
                  <g className={s.beat}><use href={"#"+id+"fin"}/></g>
                </g>)}
                <use href={"#"+id+"stardust"} transform="translate(26 0)"/>
              </g>
            </g>
          </g>)}
        </g>
      </g>)}
    </>}
    {world==="clock"&&<g transform="translate(800 500)">
      {indices(13).map(i=><g key={i} transform={"rotate("+(i*360/13)+") translate(0 -313)"}>
        <g className={s.appear} style={offset(i*.12)}>
          <circle r="97" fill={paint(id+"spark")}/>
          <g transform="scale(1.34)"><use href={"#"+id+"large"} className={s.spin} style={offset(0,10)}/></g>
        </g>
      </g>)}
      <g className={s.clockwork}>
        <circle r="395" strokeWidth="11" strokeDasharray="4 11" stroke={paint(id+"gilt")} fill="none"/>
        <path d="M0 -425 L42 -378 0 -341 -42 -378Z" fill={paint(id+"opal")} stroke={paint(id+"gilt")} strokeWidth="4"/>
      </g>
      <g transform="translate(0 -195) scale(2.22)">
        <path d="M-33 -14 L-15 14 M-15 -14 L-33 14 M-6 -14 V14 M9 -14 V14 M24 -14 V14" stroke="#ffe4af" strokeWidth="4.5"/>
      </g>
    </g>}
    {world==="crypt"&&<>
      {sides.map(side=><g key={side} transform={mirror(side)}>
        <g transform="translate(346 450)">
          <g className={s.rise}>
            <ellipse rx="299" ry="492" fill={paint(id+"mist")} opacity=".5"/>
            <path d="M-156 302 V-110 Q-142 -254 0 -310 Q142 -254 156 -110 V302Z" fill="#0b1625" stroke={paint(id+"steel")} strokeWidth="22"/>
            <path d="M-121 302 V-84 Q-93 -206 0 -248 Q93 -206 121 -84 V302Z" fill={paint(id+"mist")} stroke="#7d9c88" strokeWidth="7"/>
            {sides.map(sid=><g key={sid} transform={sid?"scale(-1 1)":undefined}>
              <path d="M-178 256 V-125 Q-145 -269 0 -324 L-68 -246 Q-118 -204 -126 -117 V279Z" fill={paint(id+"steel")} stroke="#182a3c" strokeWidth="3"/>
              <path d="M-158 249 V-134 Q-110 -264 -9 -307 L-115 -209 -145 -142 -139 249Z" fill={paint(id+"gilt")}/>
              <path d="M-198 244 L-180 174 -158 173 -149 136 -134 173 -108 194 -101 248 -81 253 -64 292 -212 292Z M-188 -111 L-159 -194 -128 -130 -89 -102 -152 -80Z" fill={paint(id+"steel")}/>
              <path d="M-127 -119 Q-21 -183 0 -289 Q-94 -204 -114 -90" fill={paint(id+"gilt")}/>
            </g>)}
            <path d="M0 -393 L33 -315 0 -254 -33 -315Z" fill={paint(id+"crystal")} stroke={paint(id+"gilt")} strokeWidth="7"/>
            <path d="M0 -246 L-32 259 78 259Z M-29 -179 L-114 256 -29 256Z" fill={paint(id+"veil")} opacity=".31"/>
            <ellipse rx="210" ry="36" cy="296" fill={paint(id+"mist")} opacity=".83"/>
          </g>
          {indices(5).map(i=><g key={i} transform={pin((i-2)*53,293)}>
            <g className={s.ascend} style={offset(1.36+.22*i,3.2+i*.2)}>
              <use href={"#"+id+"ghost"}/>
            </g>
          </g>)}
        </g>
      </g>)}
    </>}
    {world==="library"&&<>
      {sides.map(side=><g key={side} transform={mirror(side)}>
        <g transform="translate(324 529) rotate(-14) scale(2.55)">
          <g className={s.rise}>
            <circle r="137" fill={paint(id+"lamp")} opacity=".56"/>
            {sides.map(leaf=><g key={leaf} transform={leaf?"scale(-1 1)":undefined}>
              <use href={"#"+id+"folio"} className={s.open}/>
            </g>)}
          </g>
        </g>
        {indices(7).map(i=><g key={i} transform={pin(247+i*37,561-i*13)}>
          <use href={"#"+id+"feather"} className={s.quill} style={offset(.88+i*.25,2.87+i*.11)}/>
        </g>)}
        <g fill="none" stroke={paint(id+"gilt")} className={s.chart} strokeDasharray="100 101">
          <path d="M114 330 Q404 40 799 194 M182 666 Q451 958 799 776" strokeWidth="6" pathLength={100}/>
          <path d="M158 302 Q241 209 447 167 Q609 138 732 191 Q667 122 569 171 M214 690 Q481 952 769 806 Q653 867 525 814" strokeWidth="3" pathLength={100}/>
        </g>
        {indices(7).map(i=><g key={i} transform={pin(180+i*89,171+Math.pow(5-i,2)*5.1)+" rotate("+(-65+i*9)+")"}>
          <g className={s.appear} style={offset(.84+i*.17)}>
            <ellipse rx="66" ry="53" fill={paint(id+"lamp")} opacity=".63"/>
            <path d="M0 0 C-47 -4 -27 -38 -2 -12 C25 -53 55 -33 32 -2 C42 -22 16 -27 0 0 M-6 -1 C-27 -23 -10 -69 7 -77 C-2 -59 27 -36 -6 -1" fill={paint(id+"gilt")}/>
          </g>
        </g>)}
      </g>)}
    </>}
  </g>;
}


const landscape = {
  storm:Storm, forge:Furnace, orrery:Observatory, eclipse:Eventide,
  transit:Transit, clock:Clock, crypt:Sepulchre, library:Archive,
};
type SkyWorld = keyof typeof landscape;
const Ground=memo(function Ground({world,id,pulse}:Layer & {world:SkyWorld}) {
  const Scene=landscape[world];
  return <Scene id={id} pulse={pulse}/>;
});

type Cue = Pick<StoryProps,"event"|"serial"|"focal">;
function LiveStory({world,event,serial,id,focal}:StoryProps) {
  const [cue,play]=useState<Cue>();
  const seen=useRef<string|undefined>(undefined);
  const release=useRef(0);
  useEffect(()=>{
    if(event==="idle"){
      // A visibility change resets the parent's serial. Drop the old
      // encounter so it cannot reappear when the board returns.
      seen.current=undefined;
      release.current=0;
      play(undefined);
      return;
    }
    const signal=serial+"/"+event;
    if(seen.current===signal)return;
    seen.current=signal;
    const finale=event==="victory"||event==="elimination";
    if(!finale && event!==trigger[world] && event!=="edge")return;
    const now=performance.now();
    if(!finale && now<release.current)return;
    release.current=now+(event==="elimination"?2200:event==="victory"?7500:6200);
    play({serial,event,focal});
  },[serial,event,focal,world]);
  useEffect(()=>{
    if(!cue)return;
    const done=window.setTimeout(()=>play(undefined),cue.event==="elimination"?2410:6790);
    return ()=>clearTimeout(done);
  },[cue]);
  if(!Object.hasOwn(landscape,world))return null;
  const sky=world as SkyWorld;
  const exit=cue?.event==="elimination",win=cue?.event==="victory";
  return <g className={s.sky} data-sky-world={sky} data-sky-cue={cue?.event}>
    <Materials id={id}/>
    <Ground world={sky} id={id} pulse={cue&&!exit&&!win?cue.serial+1:0}/>
    {exit&&<Departure key={"out"+cue!.serial} world={sky} id={id} focal={cue!.focal}/>}
    {win&&<Finale key={"win"+cue!.serial} world={sky} id={id}/>}
  </g>;
}
export function SkyStories(props:StoryProps){
  return <LiveStory key={props.world} {...props}/>;
}
