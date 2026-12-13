import { memo, useLayoutEffect, useRef, useState, type CSSProperties, type ComponentType } from "react";
import type { StoryEvent, StoryProps } from "./storyTypes";
import s from "./canopyStories.module.css";
import {CanopyFinale} from "./CanopyFinale";

// All coordinates are local to the board art, never to objects in the hand.
// The parent clips these decorations against the current gameplay geometry.
const indices = (count: number) => Array.from({ length: count }, (_, i) => i);
// The same illustration lives on both banks. Start facing into the
// playfield and mirror about x=1600, never away from the visible edge.
const flip = [1, -1];
const noise = (n: number) => {
  const q = Math.sin(67.73 * n + 4.12) * 16943.53;
  return q - Math.floor(q);
};
const vars = (values: Record<string, string | number>) => values as CSSProperties;
const lag = (delay: number) => ({ animationDelay: delay + "s" });
const url = (id: string) => "url(#" + id + ")";
type Scene = { id: string; pulse: number };

const trigger: Partial<Record<StoryProps["world"], StoryEvent>> = {
  grove: "resolve", sakura: "resolve", dune: "resolve",
  maple: "land", fen: "land", hive: "cast", rose: "cast",
};

// Capture the beginning of a gesture, then let it finish independently of
// passes and other short-lived stack changes. No polling or animation timers.
export const CanopyStories = memo(function CanopyStories({world, serial, event, id, focal}: StoryProps) {
  const [start, setStart] = useState<{world: StoryProps["world"]; serial:number}>();
  const last = useRef({world, time:-Infinity});
  useLayoutEffect(() => {
    if (last.current.world !== world) {
      last.current = {world, time:-Infinity};
      setStart(undefined);
    }
    if(event==="idle"||event==="victory" || event==="elimination"){
      setStart(undefined);
      return;
    }
    if (event !== "edge" && event !== trigger[world]) return;
    const time = performance.now();
    if (time - last.current.time < (event === "edge" ? 3700 : 10900)) return;
    last.current = {world, time};
    setStart({world, serial:serial + 1});
  }, [world, serial, event]);
  const pulse = start?.world === world ? start.serial : 0;
  const Scene = scenes[world];
  return <g className={s.story} data-canopy={world} data-canopy-pulse={pulse || undefined}>
    <defs>
      <radialGradient id={id+"aura"}>
        <stop stopColor="#fffbee" stopOpacity=".90"/>
        <stop offset=".14" stopColor="#fff8a4" stopOpacity=".62"/>
        <stop offset=".44" stopColor="#ffd047" stopOpacity=".21"/>
        <stop offset="1" stopColor="#ff8e28" stopOpacity="0"/>
      </radialGradient>
      <linearGradient id={id+"brass"} x2=".9" y2=".3">
        <stop stopColor="#93472a"/><stop offset=".23" stopColor="#f8c86c"/>
        <stop offset=".39" stopColor="#fff2b9"/><stop offset=".65" stopColor="#b16b28"/>
        <stop offset=".93" stopColor="#efb250"/><stop offset="1" stopColor="#fdda88"/>
      </linearGradient>
      <linearGradient id={id+"ivory"} x2=".42" y2="1">
        <stop stopColor="#fef8de"/><stop offset=".34" stopColor="#d3bcac"/><stop offset=".53" stopColor="#fff0da"/><stop offset=".76" stopColor="#ba8d85"/><stop offset="1" stopColor="#603549"/>
      </linearGradient>
      <linearGradient id={id+"obsidian"} x2=".67" y2=".93">
        <stop stopColor="#071122"/><stop offset=".21" stopColor="#453548"/><stop offset=".31" stopColor="#232639"/><stop offset=".62" stopColor="#0d1426"/><stop offset=".86" stopColor="#535269"/><stop offset="1" stopColor="#251d31"/>
      </linearGradient>
      <linearGradient id={id+"cinnabar"} x2="1" y2=".06">
        <stop stopColor="#48151f"/><stop offset=".18" stopColor="#94421c"/><stop offset=".27" stopColor="#c97a45"/><stop offset=".35" stopColor="#a65431"/><stop offset=".88" stopColor="#5a181f"/><stop offset="1" stopColor="#290e1c"/>
      </linearGradient>
      <linearGradient id={id+"opal"} x2=".18" y2=".94">
        <stop stopColor="#246f83"/><stop offset=".23" stopColor="#3aa2ac"/><stop offset=".31" stopColor="#abded0"/><stop offset=".56" stopColor="#145675"/><stop offset=".78" stopColor="#16314e"/><stop offset="1" stopColor="#102234"/>
      </linearGradient>
      <linearGradient id={id+"silkveil"} x2=".45" y2="1">
        <stop stopColor="#dbeaf14f"/><stop offset=".46" stopColor="#ffebbece"/><stop offset=".73" stopColor="#b986a2cd"/><stop offset="1" stopColor="#765b7b64"/>
      </linearGradient>
      <radialGradient id={id+"sunstone"} cx=".32" cy=".26" r=".78">
        <stop stopColor="#fff3ce"/><stop offset=".34" stopColor="#f2b35b"/><stop offset=".58" stopColor="#be5e29"/><stop offset=".83" stopColor="#7e2d2c"/><stop offset="1" stopColor="#461b28"/>
      </radialGradient>
      <radialGradient id={id+"umbra"} cx=".51" cy=".5" r=".5">
        <stop stopColor="#0d0717" stopOpacity=".84"/><stop offset=".65" stopColor="#10091c" stopOpacity=".43"/><stop offset="1" stopColor="#100818" stopOpacity="0"/>
      </radialGradient>
      <radialGradient id={id+"moonstone"} cx=".31" cy=".22" r=".84">
        <stop stopColor="#fff3da"/><stop offset=".29" stopColor="#f3d1bc"/><stop offset=".69" stopColor="#c77c8e"/><stop offset="1" stopColor="#663852"/>
      </radialGradient>
      <path id={id+"star"} d="M0-12Q1-1 9 0Q1 1 0 12Q-1 1-9 0Q-1-1 0-12" fill="currentColor"/>
    </defs>
    {Scene && <Scene id={id} pulse={pulse}/>}
    <CanopyFinale world={world} serial={serial} event={event} id={id} focal={focal}/>
  </g>;
});

// Preserve the animated layer across unrelated stack and pointer updates.
const scenes: Partial<Record<StoryProps["world"], ComponentType<Scene>>> = {
  grove:memo(Lanterns), sakura:memo(Cherry), maple:memo(MapleEdges), hive:memo(Apiary),
  fen:memo(Mushrooms), rose:memo(Chapel), dune:memo(SunGate),
};

function Aura({id,x=0,y=0,r=60}:{id:string;x?:number;y?:number;r?:number}){
  return <circle cx={x} cy={y} r={r} fill={url(id+"aura")}/>;
}

function SoftLight({id,color,edge}:{id:string;color:string;edge:string}){
  return <radialGradient id={id}>
    <stop stopColor={color}/><stop offset=".19" stopColor={color} stopOpacity=".61"/>
    <stop offset=".54" stopColor={edge} stopOpacity=".28"/><stop offset="1" stopColor={edge} stopOpacity="0"/>
  </radialGradient>;
}

// The same pair of articulated wings forms a closed pink bud and an airborne
// butterfly. The dark eye spots appear only once the petal opens.
function Cherry({id,pulse}:Scene){
  const tips=[[26,115],[66,133],[87,83],[108,143],[121,119],[151,113],
    [37,211],[61,197],[72,242],[116,233],[147,196],[171,187]];
  return <>
    <defs>
      <linearGradient id={id+"blush"} x2=".4" y2="1">
        <stop stopColor="#fff1d8"/><stop offset=".36" stopColor="#fa98bd"/><stop offset="1" stopColor="#85254c"/>
      </linearGradient>
      <g id={id+"blossom"}>
        {indices(5).map(i=><path key={i} transform={"rotate("+i*72+")"} d="M0 1 Q-8 -4 -6 -10 Q-4 -16 0 -11 Q5 -16 6 -10 Q8 -4 0 1" fill={url(id+"blush")}/>)}
        <circle r="3" fill="#ffca67"/>
      </g>
      <g id={id+"blush-wing"}>
        <path d="M0 5Q8 16 14 9Q18 6 12 1Q24-6 21-22Q7-20 0-3Z" fill={url(id+"blush")} stroke="#984060" strokeWidth=".86"/>
        <path d="M1 0L20-21Q11-6 1 2M1 2Q11-2 13 7Q6 9 1 4" fill={url(id+"brass")} opacity=".79"/>
      </g>
      <g id={id+"two-wings"}>
        <use href={"#"+id+"blush-wing"}/><use href={"#"+id+"blush-wing"} transform="scale(-1 1)"/>
      </g>
      <g id={id+"eyes"}>
        {flip.map(f=><g key={f} transform={"scale("+f+" 1)"}>
          <path d="M19-20Q23-13 16-6Q11-9 11-13Z M4 4Q9 0 12 7L8 9Z" fill="#48233f"/>
          <circle cx="16" cy="-13" r="1.5" fill="#fff0df"/>
        </g>)}
        <path d="M0-6Q-3-1 0 12Q3 0 0-6 M0-5L-4-12 M0-5L4-12" stroke="#854257" fill="#47233e"/>
      </g>
      <path id={id+"drifting"} d="M-5 -4Q-2-9 5-6Q7 0-1 6Q-7 4-5-4" fill="#feb8cb"/>
    </defs>
    {pulse>0&&[[-15,-11,1],[1614,23,-1],[1610,356,-1],[1616,706,-1],[-4,488,1]].map(([x,y,side],n)=>
      <g key={n} transform={`translate(${x} ${y}) scale(${side} 1)`}>
        <g key={pulse} className={s.flight}>
          {tips.map(([a,b],i)=>{
            const seed=i+n*24,r=noise(seed);
            if((i+n)%2===0||(n===0&&a<103))return null;
            return <g key={i} transform={`translate(${a} ${b})`}>
              <g className={s.fly} style={vars({
                "--delay":(.2+noise(seed+1)*.82+n*.06)+"s",
                "--x":(n<2?244+r*195:136+r*263)+"px","--drop":(n<2?22+noise(seed+4)*50:-44+noise(seed+4)*108)+"px",
                "--climb":(n<2?10+r*37:-54-r*67)+"px","--loft":(n<2?-26-r*39:-170-r*45)+"px",
                "--tilt":(-6+r*113)+"deg","--frequency":(.24+noise(seed+2)*.12)+"s"
              })}>
                <g className={s.bud}>
                  <g className={s.fold}>
                    <use href={"#"+id+"two-wings"}/>
                    <use href={"#"+id+"eyes"} className={s.eye}/>
                  </g>
                </g>
              </g>
            </g>
          })}
        </g>
      </g>)}
    {pulse>0&&<g key={pulse}>
      {indices(13).map(i=><g key={i} transform={`translate(${23*noise(i+9)} ${28*Math.sin(i*5.17)})`}>
        <g className={s.petalGust} style={lag(.81+i*.089)}>
          <use href={"#"+id+(i%5?"drifting":"blossom")} className={s.tumble} style={lag(-i*.684)}/>
        </g>
      </g>)}
    </g>}
    {indices(12).map(i=><g key={i} transform={`translate(${55+1480*noise(i+2)} ${-90+220*noise(i+3)})`}>
      <g className={s.drift} style={vars({"--trail":(-95-200*noise(i+65))+"px",animationDelay:-i*2.13+"s",animationDuration:17+noise(i+3)*9+"s"})}>
        <use href={"#"+id+"drifting"} className={s.tumble} style={lag(-.6*i)}/>
      </g>
    </g>)}
  </>;
}

function Lanterns({id,pulse}:Scene){
  return <>
    <defs>
      <SoftLight id={id+"glow"} color="#fffadc" edge="#b2ff49"/>
      <g id={id+"firefly"}>
        <circle r="14" fill={url(id+"glow")}/><ellipse rx="2.5" ry="3.5" fill="#f5ff99"/>
      </g>
    </defs>
    {indices(18).map(i=><g key={i} transform={`translate(${(i%2?1340:40)+220*noise(6+i)} ${80+785*noise(28+i)})`}>
      <g className={s.firefly} style={vars({animationDuration:9+6*noise(i+1)+"s",animationDelay:-i*2.56+"s"})}>
        <use href={"#"+id+"firefly"}/>
      </g></g>)}
    {pulse>0&&<g key={pulse}>
      {indices(20).map(i=><g key={i} transform={`translate(1390 ${696+(i%4)*5})`}>
        <g className={s.spiral} style={vars({"--y":-78-i*7.8+"px","--x":-620+i*6+"px",animationDelay:.37+i*.066+"s"})}>
          <use href={"#"+id+"firefly"}/>
          <use href={"#"+id+"firefly"} opacity=".63" transform="translate(13 1) scale(.67)"/>
          <use href={"#"+id+"firefly"} opacity=".36" transform="translate(23 -2) scale(.4)"/>
        </g></g>)}
    </g>}
  </>;
}

function MapleEdges({id}:Scene){
  return <>
    <defs>
      <linearGradient id={id+"fur"} x2=".26" y2=".93">
        <stop stopColor="#ffe3a2"/><stop offset=".14" stopColor="#ed9a49"/><stop offset=".41" stopColor="#ba4e26"/>
        <stop offset=".7" stopColor="#7e2925"/><stop offset="1" stopColor="#502735"/>
      </linearGradient>
      <g id={id+"leaf"}>
        <path d="M0-18L5-8L10-9L7-3L17-8L13 0L17 2L6 7L7 12L0 9L-7 12L-6 7L-17-8L-7-3L-10-9L-5-8Z" fill={url(id+"fur")}/>
        <path d="M0 17V-9M0 5L11-2M0 5L-11-2M0 0L5-8M0 0L-5-8" fill="none" stroke="#ffe193" strokeWidth=".72"/>
      </g>
    </defs>
    {indices(9).map(i=><g key={i} transform={`translate(${(i%2?1498:43)+56*noise(i+4)} ${-60+i*10})`}>
      <g className={s.drift} style={vars({"--trail":(i%2?-1:1)*34*noise(8*i)+"px",animationDuration:15+8*noise(i+35)+"s",animationDelay:-2.17*i+"s"})}>
        <use href={"#"+id+"leaf"} className={s.tumble} style={lag(-i*.34)}/>
      </g>
    </g>)}
  </>;
}

function Apiary({id,pulse}:Scene){
  return <>
    <defs>
      <linearGradient id={id+"amber"}>
        <stop stopColor="#993612"/><stop offset=".34" stopColor="#ff9b12"/>
        <stop offset=".69" stopColor="#ffe85e"/><stop offset="1" stopColor="#ca5810"/>
      </linearGradient>
      <g id={id+"bee"}>
        <ellipse rx="29" ry="12" cy="7" fill={url(id+"umbra")}/>
        <path d="M-31 0Q-17-15-3-7L1 0L-3 7Q-17 15-31 0" fill={url(id+"sunstone")}/>
        <path d="M-24-5Q-21 0-25 5M-17-8Q-12 0-17 8M-8-8Q-4 0-8 8" stroke="#2c1c26" strokeWidth="3.2" fill="none"/>
        <path d="M-29-1Q-21-8-9-6" stroke="#fff7d1" strokeWidth=".92" fill="none"/>
        <ellipse cx="5" rx="10" ry="9.5" fill={url(id+"obsidian")} stroke={url(id+"brass")} strokeWidth="1.8"/>
        <path d="M3-6L12 0L3 6L-2 0Z" fill={url(id+"opal")}/>
        <circle cx="17" r="6.5" fill={url(id+"obsidian")}/><circle cx="18.5" cy="-3.5" r="1.2" fill="#ffd598"/>
        {flip.map(f=><g key={f} transform={"scale(1 "+f+")"}>
          <path d="M17-2L24-10L29-12M7-4L10-14L18-19M-3-5L-8-12L-15-12" stroke="#ac6b35" strokeWidth="1.17" fill="none"/>
          <g className={s.veilWing}>
            <path d="M9-6C5-31-19-37-18-24Q-15-12 7-4Q-13-9-24-17Q-18-28 9-6" fill={url(id+"silkveil")} stroke="#f9da9e" strokeWidth="1.12"/>
            <path d="M8-6L-12-27M-3-19L-14-20M0-18L0-23M-8-22L-6-27" stroke="#895c3b" strokeWidth=".83" fill="none"/>
          </g>
        </g>)}
      </g>
      <path id={id+"comb"} d="M-18-31H18L36 0L18 31H-18L-36 0Z"/>
    </defs>
    {flip.map((f,k)=><g key={f} data-bank={k} transform={`translate(${k*1600} 0) scale(${f} 1)`}>
      {[132,439,745].map((y,n)=><g key={n} transform={`translate(${6+12*(n%2)} ${y+f*23}) scale(.86)`}>
        <g transform="translate(1 -12) scale(.63)" opacity=".86">
          <ellipse rx="23" ry="31" fill={url(id+"umbra")}/>
          <path d="M-26 -9L1 -24L29 -9L26 13L1 28L-28 13Z" fill="#4d1d0e" stroke={url(id+"brass")} strokeWidth="3.2"/>
          <path d="M-20 2Q12 11 25 -6Q14 20 13 52Q7 68 4 27Q0 15-9 21Z" fill={url(id+"amber")}/>
          <g className={s.drop} style={lag(-n*2.7-3*k)}>
            <path d="M8 44C14 62 23 72 9 75Q-4 73 8 44" fill={url(id+"amber")}/>
            <ellipse cx="11" cy="68" rx="1.6" ry="3.6" fill="#fff4bb"/>
          </g>
        </g>
        <g className={s.forager} style={{...lag(-n*3.45-k*1.4),animationDuration:9.3+n*1.47+k*.71+"s"}}><use href={"#"+id+"bee"} transform="scale(.74)"/></g>
      </g>)}
    </g>)}
    {pulse>0&&<g key={pulse}>
      {indices(20).map(i=><g key={i} transform={`translate(${1325-55*i} ${562+32*(i%2)+63*Math.sin(i*.7)})`}>
        <use href={"#"+id+"comb"} fill={url(id+"amber")} fillOpacity=".38" stroke={url(id+"brass")} strokeWidth="1.3" className={s.honey} style={lag(.135*i+.43)}/>
      </g>)}
    </g>}
  </>;
}

function Chapel({id,pulse}:Scene){
  const panes=["#f278be","#fca045","#45e4ff","#aeb0ff"];
  return <>
    <defs>
      <linearGradient id={id+"shaft"} x2="1" y2=".3">
        <stop stopColor="#ffe6b7"/><stop offset=".43" stopColor="#ff9dca" stopOpacity=".52"/>
        <stop offset="1" stopColor="#caa6ff" stopOpacity="0"/>
      </linearGradient>
      <g id={id+"rose"}>
        <circle r="89" fill={url(id+"obsidian")} stroke={url(id+"brass")} strokeWidth="5"/>
        {indices(12).map(i=><g key={i} transform={`rotate(${30*i})`}>
          <path d="M0 0Q-8-23-15-47Q-7-69 0-77Q11-67 15-47Q6-17 0 0" fill={url(id+(i%2?"opal":"moonstone"))} stroke={url(id+"brass")} strokeWidth="1.5"/>
          <path d="M0-31L-7-51L0-64L7-51Z" fill={panes[i%4]} fillOpacity=".73"/>
          <path d="M0-31L-7-51L0-64Z" fill="#fff6bc82"/>
          <path d="M0-17V-72M-14-52L-9-47H9L15-54" stroke="#e5bc83" fill="none" opacity=".7"/>
          <path d="M8-72L19-82L22-74L19-67Z" fill={url(id+"brass")}/>
        </g>)}
        <circle r="19" fill={url(id+"sunstone")} stroke={url(id+"brass")} strokeWidth="3"/>
        <use href={"#"+id+"star"} color="#fffbe4"/>
      </g>
    </defs>
    {flip.map((f,i)=><g key={f} data-bank={i} transform={`translate(${i*1600} ${i?274:678}) scale(${f} 1)`}>
      <g opacity=".64"><path d="M0-38L619 107L503 283L0 54Z" fill={url(id+"shaft")} className={s.beam} style={lag(-5*i)}/></g>
      <g transform="translate(38 0) scale(.68)">
        <use href={"#"+id+"rose"}/>
        <g className={s.flame}><Aura id={id} r={164}/></g>
      </g>
      {pulse>0&&<g key={pulse} className={s.rainbow} style={lag(.26+.47*i)}>
        {panes.map((p,k)=><path key={p} d={`M33 0 L950 ${60+k*82} l-31 84Z`} fill={p}/>)}
      </g>}
    </g>)}
    {indices(12).map(i=><g key={i} transform={`translate(${110+1380*noise(i+14)} ${120+660*noise(8+i)})`}>
      <use href={"#"+id+"star"} className={s.star} color={panes[i%4]} style={lag(-i*1.29)}/>
    </g>)}
    {pulse>0&&<g key={pulse}>{indices(5).map(i=>
      <g key={i} transform={`translate(${1480-i*14} ${320+i*40})`}>
        <g className={s.dove} style={lag(.15+i*.24)}>
          <g transform={`scale(${.92+i*.089})`}>
            <ellipse cy="16" rx="29" ry="15" fill={url(id+"umbra")} opacity=".7"/>
            <path d="M-27-4Q-24-13-16-9L-9-4Q-2-8 15-3L36-9L32 3L26 6L29 12L12 5Q0 13 -13 7L-25-1Z" fill={url(id+"ivory")}/>
            <path d="M-22-4L-34-1L-21-1Z" fill="#e59d47"/>
            <circle cx="-21" cy="-6" r="1.2" fill="#23162e"/>
            {flip.map(side=><g key={side} transform={`scale(1 ${side})`}>
              <g className={s.soar}>
                <path d="M-12 0Q-14-19-3-23Q9-29 23-46Q30-37 20-30L28-33Q27-25 20-22L24-19L13-13L14-10L5-3Z" fill={url(id+"ivory")}/>
                <path d="M-7-5L-3-20L19-39L2-18L20-25L4-15L16-17L2-11Z" fill="#fff6df" opacity=".72"/>
                <path d="M4-15L21-33M-7-12Q-2-18 9-20" stroke={url(id+"brass")} fill="none" strokeWidth="1.1"/>
              </g>
            </g>)}
          </g>
        </g>
      </g>)}</g>}
  </>;
}

function Mushrooms({id,pulse}:Scene){
  const palette=["#55f4d5","#9eadff","#ef93ff"];
  return <>
    <defs>
      <SoftLight id={id+"spore"} color="#cffcfb" edge="#5cafff"/>
      <radialGradient id={id+"cap"} cx=".32" cy=".14" r=".88">
        <stop stopColor="#fdd9ff"/><stop offset=".41" stopColor="#ac44e3"/><stop offset=".82" stopColor="#4d2996"/><stop offset="1" stopColor="#4ef7e2"/>
      </radialGradient>
      <linearGradient id={id+"gills"} x2=".24" y2="1">
        <stop stopColor="#422a70"/><stop offset=".4" stopColor="#4a98ad"/><stop offset=".76" stopColor="#8be8db"/><stop offset="1" stopColor="#315781"/>
      </linearGradient>
      <g id={id+"fungus"}>
        <ellipse cy="5" rx="42" ry="14" fill={url(id+"umbra")}/>
        <path d="M-46-56Q-27-35-23-48Q14-17 48-66Q11-83-46-56Z" fill={url(id+"gills")}/>
        <path d="M-37-56Q-26-32-34-22M-26-62Q-10-41-19-26M36-65Q22-54 27-38Q29-35 21-30" stroke="#76cecd" strokeWidth="1.1" fill="none"/>
        <path d="M-15 4C-7-14 12-36-12-61Q-6-67 18-61C27-25-3-11 16 8L-3 5L-18 12Z" fill={url(id+"gills")}/>
        <path d="M1 3Q10-11 8-29C12-48 5-59 3-63L21-63C30-37-5-8 16 9L8 4Z" fill="#282552" opacity=".73"/>
        <path d="M-9 2C6-24 7-46 0-53M-11 6C-6-7 20-45 12-57" fill="none" stroke="#89e4cd" strokeWidth=".82"/>
        {indices(11).map(i=><path key={i} d={`M${7+i} -43Q${i*7-28} -34 ${i*8-39} -56`} stroke="#b1ecf0" opacity=".58" strokeWidth="1.1" fill="none"/>)}
        <path d="M-49-55C-24-87-28-106-6-112Q12-118 28-87Q38-68 52-64Q17-37-49-55Z" fill={url(id+"cap")}/>
        <path d="M-46-57Q-30-58-18-87 M-45-55Q-13-38 49-62 M39-59Q29-58 14-88 M29-55Q18-51 11-86" fill="none" stroke="#d1d7ea" strokeWidth="1.2" opacity=".67"/>
        {indices(12).map(i=><ellipse key={i} cx={noise(i+1)*42-21} cy={-66-noise(i+10)*28} rx={1+noise(i+3)*2.8} ry={.8+noise(i+3)} fill="#f4cced" opacity=".67"/>)}
        <ellipse cy="-52" rx="58" ry="22" fill={url(id+"spore")} className={s.flame}/>
      </g>
    </defs>
    {flip.map((f,n)=><g key={f} data-bank={n} transform={`translate(${n*1600} 0) scale(${f} 1)`}>
      {[207,547,858].map((y,i)=><g key={i} transform={`translate(${28+12*i} ${y+f*37}) scale(${[.68,.82,.56][i]})`}>
        <use href={"#"+id+"fungus"} transform="translate(43 26) scale(.56)"/>
        <g className={s.wind} style={lag(-4*i)}><use href={"#"+id+"fungus"}/></g>
        {pulse>0&&<g key={pulse} className={s.ignite} style={lag(1.23+.2*i)}>
          <circle cy="-49" r="136" fill={url(id+"spore")}/>
        </g>}
        {indices(4).map(k=><g key={k} transform={`translate(${noise(k+2)*84} -77)`}>
          <g className={s.spore} style={lag(-k*2-i-n*2.35)}>
            <circle r="15" fill={url(id+"spore")}/><circle r="3.5" fill={palette[k%3]}/>
          </g>
        </g>)}
      </g>)}
      {pulse>0&&<g key={pulse}>
        {indices(8).map(i=>{
          // Branch towards each cap in a loose fan below the labels.
          const tip=[207,547,858][i%3]+f*37-38;
          const spread=39*Math.sin(1.68*i+n*.63),v=tip+spread;
          const y=460+spread;
          const path=`M749 ${y} C649 ${y+91} 614 ${y-76} 503 ${y+spread}
            S327 ${v-73} 245 ${v-42} Q146 ${v+17} 56 ${tip}`;
          const delay=(i*.113+noise(i+2*n)*.14);
          return <g key={i} strokeLinecap="round">
            <path d={path} className={s.hypha} fill="none" stroke={palette[i%3]} strokeWidth={i%3?1.18:2.16} pathLength="100" style={lag(delay)}/>
            <path d={path} className={s.hypha} fill="none" stroke={palette[i%3]} strokeWidth="6.4" strokeOpacity=".12" pathLength="100" style={lag(delay+.04)}/>
          </g>
        })}
      </g>}
    </g>)}
  </>;
}

function SunGate({id,pulse}:Scene){
  const gold=url(id+"brass");
  return <>
    <defs>
      <SoftLight id={id+"turquoise"} color="#8cfff4" edge="#37d8e7"/>
      <linearGradient id={id+"sand"}>
        <stop stopColor="#ce6b2b" stopOpacity="0"/><stop offset=".42" stopColor="#edbf7b" stopOpacity=".56"/>
        <stop offset="1" stopColor="#d39968" stopOpacity="0"/>
      </linearGradient>
      <g id={id+"scarab"}>
        <ellipse cy="12" rx="64" ry="84" fill={url(id+"umbra")}/>
        <path d="M-32-2Q-29-39 0-38Q29-39 32-2L27 33L0 58L-27 33Z" fill={url(id+"obsidian")} stroke={gold} strokeWidth="2"/>
        {flip.map(d=><g key={d} transform={`scale(${d} 1)`}>
          <g className={s.feathers}>
            {indices(9).map(i=><g key={i} transform={`translate(${13+i*2} ${-14+i*4.6}) rotate(${i*8.2-25})`}>
              <g className={s.pinions} style={lag(.34+i*.063)}>
                <path d={`M0 2Q${43-i*2} -10 ${121-i*5} -41Q${108-i*5} -5 13 12Z`} fill={url(id+"opal")} stroke={gold} strokeWidth="1.27"/>
                <path d={`M20 3Q${91-i*4} -19 ${106-i*5} -31L60 0Z`} fill={gold}/>
              </g>
            </g>)}
          </g>
          <path d="M2-1Q28-28 32 5Q38 32 1 55Z" fill={url(id+"opal")} stroke={gold} strokeWidth="2"/>
          <path d="M4 40L8-4L24-4Q15 1 4 40" fill="#72dfd8" opacity=".56"/>
          <path d="M9 33L21 11L13 19L16 2L26 0Q31 20 9 33" fill={url(id+"obsidian")}/>
          <path d="M8-23Q45-45 14-63M5-26Q18-37 19-43" stroke={gold} strokeWidth="4" fill="none"/>
        </g>)}
        <path d="M0-41Q24-39 22-16L0 1L-22-16Q-24-39 0-41Z" fill={gold}/>
        <path d="M0-38L16-21L0-8L-16-21Z" fill={url(id+"opal")}/>
        <ellipse cy="-58" rx="21" ry="21" fill={gold}/>
        <circle cy="-58" r="18" fill={url(id+"sunstone")}/>
        <Aura id={id} y={-58} r={69}/>
      </g>
    </defs>
    {[164,465,779].map((y,i)=><g key={y} transform={`translate(${i===1?80:1210} ${y}) rotate(-9)`}>
      <path d="M-300 0Q-117-71 0-28T494-43Q187 15 12-12T-300 0" fill={url(id+"sand")} className={s.sand} style={lag(-5*i)}/>
      <path d="M-216 13Q0-15 135-5T456-27" stroke={url(id+"sand")} strokeWidth="3" fill="none" className={s.sand} style={lag(-5*i-1.3)}/>
    </g>)}
    {flip.map((f,i)=><g key={f} data-bank={i} transform={`translate(${i*1600} 0) scale(${f} 1)`}>
      {[42,264,518,778].map((y,k)=><g key={k} transform={`translate(${37-4*k} ${y}) scale(.72)`}>
        <path d="M0 -36L18 0L0 36L-18 0Z" fill={url(id+"opal")} stroke={gold} strokeWidth="1.6"/>
        <path d="M0-21L11 0L0 21L-11 0Z" fill={url(id+"opal")}/>
        <path d="M0-18L9 0L0 14Z" fill="#baffef"/>
        <circle r="46" fill={url(id+"turquoise")} className={s.flame} style={lag(-k*.86)}/>
        {pulse>0&&<g key={pulse} className={s.ignite} style={lag(.12*k)}>
          <circle r="150" fill={url(id+"turquoise")}/>
        </g>}
      </g>)}
    </g>)}
    {pulse>0&&<g key={"signal"+pulse}>
      {flip.map(k=><g key={k} transform={`translate(${k===1?0:1600} 0) scale(${k} 1)`}>
        {indices(3).map(i=><path key={i} d={`M49 413Q231 644 440 533T800 ${468+i*17}`}
          pathLength="100" className={s.sunThread} style={lag(.095*i)}
          stroke={i===1?"#ffd98f":"#70f9dc"} strokeWidth={i===1?4:1.6} fill="none"/>)}
      </g>)}
      <g transform="translate(800 492)">
        <g className={s.sunburst}>
          <circle r="125" fill={url(id+"turquoise")}/>
          {indices(12).map(i=><path key={i} transform={`rotate(${i*30})`} d="M0-35L4-52L0-143L-4-52Z" fill="#ffe8a8" opacity=".68"/>)}
        </g>
      </g>
    </g>}
  </>;
}
