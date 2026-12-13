import {memo, useLayoutEffect, useState} from "react";
import type {StoryProps} from "./storyTypes";
import {worlds} from "../worlds";
import f from "./canopyFinale.module.css";

// All effects are decorative and consume only the presentation's event,
// board-space departure anchor, and palette. No card or player metadata.
const steps=(n:number)=>Array.from({length:n},(_,i)=>i);
const sides=[-1,1];
const delay=(seconds:number)=>({animationDelay:seconds+"s"});
const paint=(id:string)=>"url(#"+id+")";
const unit=(i:number)=>((i*67+41)%113)/113;
type Art=Pick<StoryProps,"world"|"id">;
type Exit=Pick<StoryProps,"world"|"serial"|"focal">;

export const CanopyFinale=memo(function CanopyFinale({world,id,event,focal,serial}:StoryProps){
  const [exit,capture]=useState<Exit>();
  useLayoutEffect(()=>{
    if(event==="elimination")capture({world,serial,focal});
    else if(event==="victory"||exit?.world!==world)capture(undefined);
  },[event,world,serial,focal,exit?.world]);
  const win=event==="victory";
  const at=exit?.world===world?exit.focal:undefined;
  if(!win&&!at)return null;
  const hue=worlds[world];
  return <g className={f.ending} data-canopy-ending={win?"victory":"elimination"}>
    <defs>
      <radialGradient id={id+"bloom"}>
        <stop stopColor="#fffde7"/><stop offset=".12" stopColor={hue.glint} stopOpacity=".9"/>
        <stop offset=".32" stopColor={hue.fire} stopOpacity=".68"/>
        <stop offset="1" stopColor={hue.fire} stopOpacity="0"/>
      </radialGradient>
      <linearGradient id={id+"sunrise"} x2="0" y2="1">
        <stop stopColor={hue.deep}/><stop offset=".48" stopColor={hue.dark}/><stop offset="1" stopColor={hue.deep}/>
      </linearGradient>
      <linearGradient id={id+"ray"} x2="0" y2="1">
        <stop stopColor={hue.glint} stopOpacity="0"/><stop offset=".66" stopColor={hue.fire} stopOpacity=".38"/>
        <stop offset="1" stopColor={hue.glint}/>
      </linearGradient>
      <linearGradient id={id+"gilt"} x2=".18" y2="1">
        <stop stopColor="#fbe9b0"/><stop offset=".16" stopColor="#c68942"/>
        <stop offset=".38" stopColor="#643625"/><stop offset=".51" stopColor="#f3bc63"/>
        <stop offset=".72" stopColor="#9d6235"/><stop offset=".95" stopColor="#ffdf96"/>
      </linearGradient>
      {world==="maple"&&<g id={id+"mask"}>
        <ellipse cy="9" rx="101" ry="117" fill={paint(id+"umbra")}/>
        <path d="M0-52Q20-52 34-42Q46-57 67-89Q79-50 58-7Q62 3 74 15L50 20L58 29Q35 30 17 72Q0 86-17 72Q-35 30-58 29L-50 20L-74 15Q-62 3-58-7Q-79-50-67-89Q-46-57-34-42Q-20-52 0-52Z" fill={paint(id+"ivory")} stroke={paint(id+"brass")} strokeWidth="2.2"/>
        {sides.map(side=><g key={side} transform={`scale(${side} 1)`}>
          <path d="M39-30L64-74Q66-38 52-19L49-34L44-19ZM11-41Q42-34 46-9Q21-30 9-10Z M20 30L62 14L32 36Z" fill={paint(id+"cinnabar")}/>
          <path d="M63-69L52-37L56-36L51-27L46-38Z M11-41L39-26L23-27Z M23 21L43 16L29 23Z" fill={paint(id+"gilt")}/>
          <path d="M12 19Q12-7 52-13Q37 16 12 19" fill={paint(id+"obsidian")}/>
          <path d="M15 12L45-8L27 11Z" fill={paint(id+"sunstone")}/>
          <path d="M27-2L32 4L29 16L28 6Z" fill="#38192a"/>
          <path d="M4 49L15 13L21 43L16 58Z" fill={paint(id+"brass")}/>
          <path d="M8 41L15 23L17 43L16 55Z" fill={paint(id+"ivory")}/>
          <path d="M9 1Q16-12 26-17L59-14L52-1M22 40L31 30Q40 39 36 52" fill="none" stroke={paint(id+"gilt")} strokeWidth="1.7"/>
          <path d="M18 42L34 25Q60 43 58 70M48 23Q71 41 50 78" fill="none" stroke={paint(id+"gilt")} strokeWidth="1.3"/>
          <path d="M57 59L63 73L56 88L51 71Z" fill={paint(id+"opal")} stroke={paint(id+"gilt")}/>
        </g>)}
        <path d="M-11 57L0 70L11 57L1 54Z" fill={paint(id+"obsidian")}/>
        <path d="M0-57L11-23L0-1L-11-23Z" fill={paint(id+"gilt")}/>
        <path d="M0-49L7-22L0-8L-7-22Z" fill={paint(id+"opal")}/>
        <path d="M0-43L4-22L0-12Z" fill="#9fddc4"/>
      </g>}
      {world==="sakura"&&<g id={id+"crane"} stroke="#d9a473" strokeLinejoin="round" strokeWidth=".63">
        <ellipse rx="79" ry="11" cy="35" fill={paint(id+"umbra")} opacity=".55"/>
        <path d="M-61 11L-44-32L-30-28L-15 4L29-4L72-32L31 13L4 23L-41-20Z" fill={paint(id+"ivory")}/>
        <path d="M-44-32L-38-12L-63 16ZM-30-28L-16 6L8 20L-10 13Z" fill={paint(id+"moonstone")}/>
        <path d="M-57-11L-49-33L-34-29L-44-26Z" fill={paint(id+"cinnabar")}/>
        <path d="M-21 5L51-73L39-19L14 12Z" fill={paint(id+"moonstone")} className={f.wingBack}/>
        <g className={f.wing}>
          <path d="M-25 11L-2-74L12-60L28 2L13 17Z" fill={paint(id+"ivory")}/>
          <path d="M-1-70L13 15L26 2Z" fill={paint(id+"moonstone")}/>
          <path d="M-17-5L-8-49L-5-21Z" fill={paint(id+"gilt")}/>
          <path d="M-11 8L-1-56L3-19L17-6" stroke="#fff1d1" strokeWidth=".8" fill="none"/>
        </g>
      </g>}
    </defs>
    {win?<g data-canopy-celebration={world} transform="translate(800 500)">
      <rect x="-800" y="-500" width="1600" height="1000" fill={paint(id+"sunrise")} opacity=".31"/>
      <g className={f.parade}>
        {world==="grove"?<SkyLanterns id={id}/>:world==="sakura"?<CherryMoon id={id}/>:
          world==="maple"?<TwinFoxes id={id}/>:world==="fen"?<FairyForest id={id}/>:
          world==="hive"?<HiveCrown id={id}/>:world==="rose"?<RoseWindow id={id}/>:<SolarWings id={id}/>}
      </g>
      <g className={f.finalLight}>
        {steps(24).map(i=><g key={i} transform={`translate(${-738+64*i} ${i%2?354+65*unit(i):-392+72*unit(i)})`}>
          <use href={"#"+id+"star"} color={hue.glint} className={f.glisten} style={delay(-unit(i)*6)}/>
        </g>)}
      </g>
    </g>:at&&<g key={exit!.serial} transform={`translate(${Math.max(88,Math.min(1512,at.x))} ${Math.max(105,Math.min(895,at.y))}) scale(${at.x<800?1:-1} ${at.y<280?1:-1})`}>
      <g className={f.farewell}>
        <circle r="145" fill={paint(id+"bloom")} opacity=".4"/>
        <g transform={at.y<280?undefined:"scale(1 -1)"}>
          <Farewell world={world} id={id}/>
        </g>
      </g>
    </g>}
  </g>;
});

function Farewell({world,id}:Art){
  switch(world){
    case "grove":return <g className={f.douse}>
      <circle className={f.fadeSpark} r="83" fill={paint(id+"aura")}/>
      {steps(6).map(i=><g key={i} transform={`translate(${9*i-20} ${11*i})`}>
        <use href={"#"+id+"firefly"} className={f.escape} style={delay(i*.082)}/>
      </g>)}
    </g>;
    case "sakura":return <g>
      <g className={f.takeoff}><use href={"#"+id+"crane"}/></g>
      {steps(9).map(i=><g key={i} transform={`rotate(${i*38})`}>
        <use href={"#"+id+"drifting"} className={f.scatter} style={delay(i*.049)}/>
      </g>)}
    </g>;
    case "maple":return <g>
      <g className={f.maskFade}><use href={"#"+id+"mask"} transform="scale(.74)"/></g>
      {steps(5).map(i=><g key={i} transform={`translate(${-18-i*21} ${(i%2?7:-7)+i*14}) rotate(-112)`}>
        <use href={"#"+id+"paw"} className={f.tracks} style={delay(.43+.15*i)}/>
      </g>)}
    </g>;
    case "fen":return <g>
      <g className={f.wither}><use href={"#"+id+"fungus"} transform="translate(0 55)"/></g>
      {steps(11).map(i=><g key={i} transform={`translate(${Math.sin(i*8)*41} ${unit(i)*20})`}>
        <g className={f.float} style={delay(.15+i*.061)}>
          <circle r="22" fill={paint(id+"spore")}/><circle r="4" fill="#bdf9ff"/>
        </g>
      </g>)}
    </g>;
    case "hive":return <g>
      <use href={"#"+id+"comb"} fill={paint(id+"obsidian")} stroke={paint(id+"brass")} strokeWidth="2.1" transform="scale(1.45)"/>
      <g className={f.drain}><use href={"#"+id+"comb"} transform="scale(1.31)" fill={paint(id+"amber")}/></g>
      <g className={f.escape}><use href={"#"+id+"bee"} transform="scale(-1.45 1.45)"/></g>
    </g>;
    case "rose":return <g>{steps(12).map(i=><g key={i} transform={`rotate(${30*i})`}>
      <path d="M0 0L-11-24L0-61L11-24Z" fill={["#fa5489","#ffd46e","#73f6ff","#9a7ef0"][i%4]} stroke="#ffdeaa" strokeWidth="1.4" className={f.shard} style={delay(i*.035)}/>
    </g>)}</g>;
    default:return <g>
      <g className={f.bury}>
        <circle r="42" fill={paint(id+"sunstone")} stroke={paint(id+"brass")} strokeWidth="2"/>
        <path d="M-31 0Q0-27 31 0Q0 23-31 0Z" fill={paint(id+"opal")}/><circle r="9" fill="#9dfde7"/>
      </g>
      <path d="M-112 18Q-62-7-20 12T101 1Q42 19-12 27T-112 18" fill={paint(id+"sand")} className={f.fill}/>
    </g>;
  }
}

// The central 440 × 220 belongs to the result and controls. These tableaux
// open into the surrounding negative space and settle to an illuminated frame.
type Light={id:string};
function SkyLanterns({id}:Light){
  return <>
    {sides.map(d=><g key={d} transform={`scale(${d} 1)`}>
      {[157,210,366,412].map((x,i)=><path key={i} d={`M${x} 490L${x-100} -480L${x+49} -510Z`} fill={paint(id+"ray")} className={f.sunbeams} style={delay(i*.19)}/>)}
    </g>)}
    {steps(27).map(i=>{
      const left=i%2===0;
      const x=(left?-1:1)*(242+504*unit(i+3));
      const y=471-813*unit(3*i+2);
      const size=.47+1.08*unit(2*i);
      return <g key={i} transform={`translate(${x} ${y}) scale(${size})`}>
        <g className={f.ascend} style={delay(i*.045)}>
          <circle cy="27" r="98" fill={paint(id+"aura")}/>
          <use href={"#"+id+"firefly"} transform="translate(0 27) scale(1.6)"/>
          <use href={"#"+id+"firefly"} transform="translate(0 101)"/>
          <use href={"#"+id+"firefly"} transform="translate(9 133) scale(.57)"/>
        </g>
      </g>;
    })}
    <g transform="translate(0 -269)"><g className={f.bloom}>
      <circle r="240" fill={paint(id+"aura")}/>
      {steps(14).map(i=><g key={i} transform={`rotate(${i*360/14})`}>
        <path d="M0-42Q-33-93 0-135Q33-93 0-42Z" fill={paint(id+"brass")} opacity=".68" stroke="#fff4bf" strokeWidth="1.4"/>
        <use href={"#"+id+"firefly"} transform="translate(0 -113)"/>
      </g>)}
      <use href={"#"+id+"firefly"} transform="scale(3.4)"/>
    </g></g>
  </>;
}
function CherryMoon({id}:Light){
  return <>
    <g transform="translate(0 -264)">
      <g className={f.moonrise}>
        <circle r="242" fill={paint(id+"bloom")}/>
        <circle r="124" stroke="#fef4cb" strokeWidth="3" fill={paint(id+"moonstone")}/>
        <path d="M-119-28A113 113 0 0 1 98-76Q6-163-119-28" fill="#fff6db73"/>
      </g>
    </g>
    {sides.map(d=><g key={d} transform={`scale(${d} 1)`}>
      <path d="M760 455Q328 379 302 76Q282-264 106-296M402 284Q359 198 413 87Q454 5 415-59M580 390Q432 285 532 147" fill="none" stroke="#fff2bf" strokeWidth="5" pathLength="1" className={f.growBranch}/>
      {steps(15).map(i=><g key={i} transform={`translate(${i<8?196+21*i:350+37*(i-8)} ${i<8?-229+72*i:138+35*(i-8)}) rotate(${i*61})`}>
        <g className={f.bloom} style={delay(1.2+unit(i))}>
          <use href={"#"+id+"blossom"} transform="scale(1.92)"/>
          <use href={"#"+id+"blossom"} transform="translate(26 18) scale(1.14)"/>
        </g>
      </g>)}
      <g transform="translate(350 -171)">
        <g className={f.glide}>
          <use href={"#"+id+"crane"} transform="scale(1.93)"/>
          <use href={"#"+id+"crane"} transform="translate(181 90) scale(1.17)"/>
        </g>
      </g>
    </g>)}
    {steps(21).map(i=><g key={i} transform={`translate(${-721+72*i} -372)`}>
      <use href={"#"+id+"drifting"} className={f.petals} style={delay(unit(i)*1.42)}/>
    </g>)}
  </>;
}
function TwinFoxes({id}:Light){
  return <>
    <g className={f.torii}>
      {sides.map(side=><g key={side} transform={`scale(${side} 1)`}>
        <path d="M414-325H471L527 475H460Z" fill={paint(id+"cinnabar")}/>
        <path d="M395-340H484L481-283L489-251H401L421-286ZM441 340H529L544 463H428Z" fill={paint(id+"obsidian")} stroke={paint(id+"brass")} strokeWidth="4"/>
        <path d="M413-322H474M412-263H483M444 369H526M436 428H533M448 394H528" stroke={paint(id+"gilt")} strokeWidth="6"/>
        <path d="M417-188L518-176L538-193L521-148L425-157Z" fill={paint(id+"brass")}/>
        <path d="M415-176Q330-101 204-158L220-184Q363-145 415-176Z" fill={paint(id+"obsidian")} stroke={paint(id+"brass")} strokeWidth="3"/>
      </g>)}
      <path d="M-558-252H558L543-214H-543Z" fill={paint(id+"obsidian")} stroke={paint(id+"brass")} strokeWidth="4"/>
      <path d="M-610-399 Q0-283 610-399L574-346Q0-239-574-346Z" fill={paint(id+"obsidian")} stroke={paint(id+"brass")} strokeWidth="4"/>
      <path d="M-558-372 Q0-265 558-372M-418-194Q0-90 418-194" stroke={paint(id+"gilt")} strokeWidth="6" fill="none"/>
      {steps(15).map(i=><g key={i} transform={`translate(${i*60-420} ${-143-(i-7)**2*1.05})`}>
        <path d="M0 0V17L7 27L0 42L-7 27L0 17Z" fill={paint(id+"brass")} stroke={paint(id+"gilt")} strokeWidth="2.4"/>
      </g>)}
      <path d="M-51-321H51L47-172H-47Z" fill={paint(id+"obsidian")} stroke={paint(id+"brass")} strokeWidth="6"/>
      <use href={"#"+id+"leaf"} transform="translate(0 -246) scale(2.2)"/>
    </g>
    {sides.map(d=><g key={d} transform={`translate(${444*d} 37) scale(${d} 1)`}>
      <circle r="290" fill={paint(id+"aura")}/>
      {steps(9).map(i=><g key={i} transform={`rotate(${i*40}) scale(${.72+.21*unit(i+2)})`}>
        <g className={f.fan} style={delay(.81+i*.073)}>
          <path d="M0-57Q-92-155 11-205Q26-214 13-279Q92-191 50-139L8-47Z" fill={paint(id+"fur")} stroke={paint(id+"gilt")} strokeWidth="1.62"/>
          <path d="M-2-192L23-202L13-278Q61-219 56-180L34-193L42-162L21-173L12-150Z" fill={paint(id+"ivory")}/>
          <path d="M3-50Q57-165 26-183Q-21-184 11-212 M6-55Q49-132 21-172" stroke="#fde6bf" strokeWidth="1.3" fill="none" opacity=".75"/>
        </g>
      </g>)}
      <g className={f.bloom}><use href={"#"+id+"mask"} transform="scale(1.41)"/></g>
    </g>)}
    {steps(18).map(i=><g key={i} transform={`translate(${i*89-756} -410)`}>
      <use href={"#"+id+"leaf"} className={f.petals} style={delay(i*.075)}/>
    </g>)}
  </>;
}
function FairyForest({id}:Light){
  return <>
    {sides.map(d=><g key={d} transform={`scale(${d} 1)`}>
      {steps(12).map(i=><path key={i} d={`M0 458Q${136+i*37} ${254+i*7} 379 ${167-25*i}T813 ${164-i*56}`} stroke={i%2?"#8ff0ea":"#b68cff"} fill="none" strokeWidth="2" opacity=".37" pathLength="1" className={f.growBranch} style={delay(i*.071)}/>)}
      {[676,508,369,620,266,491].map((x,i)=><g key={i} transform={`translate(${x} ${[57,218,121,319,390,436][i]}) scale(${[2.1,3.7,1.45,1.81,1.92,1.53][i]})`}>
        <g className={f.tall} style={delay(.56+i*.21)}>
          <circle cy="-58" r="71" fill={paint(id+"spore")} opacity=".78"/>
          <use href={"#"+id+"fungus"}/>
        </g>
      </g>)}
      {steps(19).map(i=><g key={i} transform={`translate(${180+unit(i)*520} ${96+unit(i*2)*328})`}>
        <g className={f.fountains} style={delay(1.13+i*.082)}>
          <circle r="38" fill={paint(id+"spore")}/><circle r={3+unit(i+1)*5} fill="#f3ebff"/>
        </g>
      </g>)}
    </g>)}
  </>;
}
function HiveCrown({id}:Light){
  return <>
    <g className={f.starWheel}>
      {steps(24).map(i=><g key={i} transform={`rotate(${i*15})`}>
        <path d="M-6-91L-31-594H31L6-91Z" fill={paint(id+"ray")} opacity=".5"/>
      </g>)}
    </g>
    {sides.map(d=><g key={d} transform={`scale(${d} 1)`}>
      {steps(14).map(i=>{
        const a=i*2.62/13-1.31;
        return <g key={i} transform={`translate(${460*Math.cos(a)} ${353*Math.sin(a)}) rotate(${i*11})`}>
          <g className={f.bloom} style={delay(.26+.095*Math.abs(7-i))}>
            <use href={"#"+id+"comb"} transform="scale(1.26)" fill={paint(id+"gilt")} stroke="#fff3bd" strokeWidth="1.3"/>
            <use href={"#"+id+"comb"} transform="scale(.84)" fill={paint(id+"sunstone")} stroke={paint(id+"brass")} strokeWidth="1.3"/>
          </g>
        </g>
      })}
      {steps(4).map(i=><g key={i} transform={`translate(${550+i*39} ${89*i-162})`}>
        <g className={f.swarm} style={delay(.7+i*.22)}>
          <use href={"#"+id+"bee"} transform={`scale(-${1.3+unit(i)} ${1.3+unit(i)})`}/>
        </g>
      </g>)}
    </g>)}
    <g className={f.crown}>

      <circle cy="-241" r="222" fill={paint(id+"aura")} opacity=".66"/>
      <ellipse cy="-196" rx="126" ry="43" fill={paint(id+"umbra")}/>
      {sides.map(d=><g key={d} transform={`scale(${d} 1)`}>
        <path d="M-1-310L32-259L82-336L72-256L132-311L87-181H-1Z" fill={paint(id+"gilt")}/>
        <path d="M11-221L71-307L52-242L106-272L83-221Z" fill={paint(id+"obsidian")}/>
        <path d="M31-224L65-280L58-230L86-256L76-231Z" fill={paint(id+"brass")}/>
        <path d="M0-200Q60-209 91-221L92-186Q37-170 0-170Z" fill={paint(id+"gilt")}/>
        <path d="M0-188L86-205" fill="none" stroke="#542818" strokeWidth="5"/>
        {[18,48,77].map(x=><g key={x} transform={`translate(${x} ${-189-x*.182})`}>
          <circle r="7" fill={paint(id+"gilt")}/><circle r="4.8" fill={paint(id+"opal")}/>
        </g>)}
        <path d="M86-207 Q145-199 181-244L199-253M89-196 Q163-181 192-228" stroke={paint(id+"gilt")} strokeWidth="3.7" fill="none"/>
        <use href={"#"+id+"bee"} transform="translate(201 -249) scale(-1 1)"/>
      </g>)}
      <path d="M0-365L37-245L0-186L-37-245Z" fill={paint(id+"brass")}/>
      <path d="M0-330L27-245L0-201L-27-245Z" fill={paint(id+"sunstone")}/>
      <path d="M0-302L-18-246H0Z" fill="#ffedb780"/>
      <use href={"#"+id+"star"} color="#fff0bf" transform="translate(-6 -254) scale(.76)"/>
    </g>
  </>;
}
function RoseWindow({id}:Light){
  const panes=["#fb659d","#fb9848","#62e9ef","#9087fe","#af5ecd"];
  return <>
    <g className={f.starWheel}>
      {steps(36).map(i=><g key={i} transform={`rotate(${i*10})`}>
        <path d="M0-41L-51-850H51Z" fill={paint(id+"ray")} opacity=".22"/>
      </g>)}
    </g>
    {steps(20).map(i=><g key={i} transform={`rotate(${i*18})`}>
      <g className={f.fan} style={delay(.17+i*.036)}>
        <path d="M0-101Q-98-244 0-346Q96-244 0-101Z" fill={paint(id+(i%2?"moonstone":"opal"))} fillOpacity=".68" stroke={paint(id+"brass")} strokeWidth="2.3"/>
        <path d="M0-149L-24-239L0-325L25-239Z" fill={panes[i%5]} opacity=".36"/>
        <use href={"#"+id+"star"} color="#fff0b7" transform="translate(0 -255) scale(1.74)"/>
      </g>
    </g>)}
    {sides.map(d=><g key={d} transform={`translate(${d*511} 0) scale(${d} 1)`}>
      <circle r="313" fill={paint(id+"bloom")}/>
      <g className={f.wheel}><use href={"#"+id+"rose"} transform="scale(1.77)"/></g>
      {steps(11).map(i=><g key={i} transform={`rotate(${i*32.73})`}>
        <path className={f.facet} style={delay(.41+i*.09)} d="M0 -176L16 -223L0-291L-16-223Z" fill={paint(id+(i%2?"moonstone":"opal"))} stroke={paint(id+"gilt")} strokeWidth="2"/>
      </g>)}
    </g>)}
  </>;
}
function SolarWings({id}:Light){
  const gold=paint(id+"brass");
  return <>
    <g className={f.sunrise}>
      <circle cy="-207" r="342" fill={paint(id+"bloom")}/>
      <circle cy="-207" r="124" fill={paint(id+"sunstone")} stroke={paint(id+"gilt")} strokeWidth="4"/>
    </g>
    {sides.map(d=><g key={d} transform={`scale(${d} 1)`}>
      <g className={f.tall}>
        <path d="M468 434L502-279L566-404L630-279L664 434Z" fill={paint(id+"obsidian")} stroke={gold} strokeWidth="4"/>
        <path d="M566-404L626-279L664 434L566 361Z" fill={paint(id+"gilt")} opacity=".63"/>
        <path d="M503-277L566-404L626-279Z" fill={gold}/>
        {steps(7).map(i=><path key={i} d="M566-236L585-207L566-177L547-207Z" transform={`translate(0 ${i*90})`} fill={paint(id+"opal")} stroke={gold} strokeWidth="2.2"/>)}
      </g>
      {steps(10).map(i=><g key={i} transform={`translate(52 ${i*8-239}) rotate(${i*3.8-22})`}>
        <g className={f.feather} style={delay(.47+i*.081)}>
          <path d="M0 0Q241-5 416-93Q391-29 254-2L74 14Z" fill={paint(id+"opal")} stroke={paint(id+"brass")} strokeWidth="3"/>
          <path d="M121 0L389-74L238-5Z" fill={paint(id+"gilt")}/>
        </g>
      </g>)}
    </g>)}
    <g transform="translate(0 -219)"><g className={f.bloom}><use href={"#"+id+"scarab"} transform="scale(1.27)"/></g></g>
    <g className={f.solarDust}>{steps(5).map(i=><path d={`M-810 ${320+43*i}Q-480 156-113 307T805 ${178+i*40}V535H-810Z`} fill={paint(id+"sand")} key={i}/>)}</g>
  </>;
}
