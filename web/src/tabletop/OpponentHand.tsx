import { memo, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { JsonValue } from "../generated/protocol";
import { record } from "../choices";
import { CardArtworkThumbnail, cardName } from "../CardSurface";
import { reducedMotionQuery } from "../reducedMotion";
import { closeSleeves, sleeveCount, sleevePose } from "./motion/fanTravel";
import styles from "./sleeves.module.css";

// Counts are public. Render a bounded illustration without making an element
// for a particular card, a remembered slot, or a private change of hand order.
export const OpponentHand = memo(function OpponentHand({ count, image, motion, seat, known = [], onKnown, aiming }: {
  count: number; image: string; motion: boolean; seat: string; known?: readonly JsonValue[]; aiming?:boolean; onKnown?: (seat:string) => void;
}) {
  const button=useRef<HTMLButtonElement>(null);
  const row = useRef<HTMLSpanElement>(null);
  const prior = useRef({ seat, count });
  useLayoutEffect(() => {
    const before = prior.current;
    prior.current = { seat, count };
    const spread = row.current;
    const owner = spread?.ownerDocument.defaultView;
    if (!motion || !spread || !owner || before.seat !== seat || before.count <= count) return;
    const reduced = reducedMotionQuery(owner);
    if (reduced.matches) return;
    const animations = closeSleeves(spread, before.count, count);
    if (!animations.length) return;
    const cancel = () => animations.forEach(animation => animation.cancel());
    reduced.addEventListener("change", cancel);
    return () => {
      reduced.removeEventListener("change", cancel);
      cancel();
    };
  }, [seat, count, motion]);
  const [peek,show]=useState<{field:HTMLElement; x:number;y:number;wide:number}|null>(null);
  const visible=Math.min(count,known.length);
  const canRead=Boolean(visible && onKnown);
  useLayoutEffect(()=>{
    const node=button.current;
    const field=node?.closest<HTMLElement>("#meridian-battlefield");
    if (!node || !field || aiming || !canRead) {show(null);return;}
    const doc=field.ownerDocument,win=doc.defaultView!;
    const reduced=reducedMotionQuery(win);
    let timeout=0,frame=0,x=-1,y=-1,open=false,near=false;
    const close=()=>{
      win.clearTimeout(timeout);
      win.cancelAnimationFrame(frame);
      timeout=frame=0;
      if(near){node.style.removeProperty("--fan-proximity");near=false;}
      if(open){show(null);open=false;}
    };
    function reveal(){
      timeout=0;
      if(!field||!node||!node.isConnected||doc.hidden||!node.matches(":hover, :focus-visible") || doc.querySelector("dialog:modal"))return;
      const fan=node.getBoundingClientRect(),board=field.getBoundingClientRect();
      if(board.width<680)return;
      const w=Math.min(board.width*.34, Math.max(222, Math.min(visible,3)*board.height*.139));
      const left=Math.max(8,Math.min(board.width-w-8,fan.x+fan.width/2-board.left-w*.23));
      show({field,x:left,y:fan.bottom-board.top+8,wide:w});open=true;
    }
    const check=()=>{
      frame=0;
      const b=node.getBoundingClientRect();
      const dx=(x-b.left-b.width/2)/b.width,dy=(y-b.top-b.height/2)/b.width;
      const d=Math.hypot(dx,dy);
      if(d>1.22){close();return;}
      near=true;
      if(motion&&!reduced.matches)node.style.setProperty("--fan-proximity",String(Math.max(0,Math.min(1,(1.22-d)/.91))));
      const entered=x>=b.left-4&&x<=b.right+4&&y>=b.top-5&&y<=b.bottom+5;
      if(!entered){win.clearTimeout(timeout);timeout=0;if(open){show(null);open=false;}}
      else if(!open&&!timeout)timeout=win.setTimeout(reveal,125);
    };
    const move=(e:PointerEvent)=>{
      if(e.buttons||e.pointerType==="touch"){close();return;}
      x=e.clientX;y=e.clientY;
      if(!frame)frame=win.requestAnimationFrame(check);
    };
    const key=(e:KeyboardEvent)=>{if(e.key==="Escape")close();};
    const focus=()=>{if(node.matches(":focus-visible"))reveal();};
    doc.addEventListener("pointermove",move,{passive:true});
    doc.addEventListener("pointerdown",close,true);
    doc.addEventListener("visibilitychange",close);
    doc.addEventListener("keydown",key);
    win.addEventListener("blur",close);win.addEventListener("resize",close);
    node.addEventListener("focus",focus);node.addEventListener("blur",close);
    return ()=>{
      close();
      doc.removeEventListener("pointermove",move);doc.removeEventListener("pointerdown",close,true);
      doc.removeEventListener("visibilitychange",close);doc.removeEventListener("keydown",key);
      win.removeEventListener("blur",close);win.removeEventListener("resize",close);
      node.removeEventListener("focus",focus);node.removeEventListener("blur",close);
    };
  },[motion,seat,canRead,aiming,visible]);
  if (!count) return <small aria-label="0 cards in hand">0 in hand</small>;
  const shown = sleeveCount(count);
  const fan=<small className={styles.hand} data-opponent-hand={count} aria-label={count + " cards in hand"}>
    <span className={styles.spoken}>{count} in hand</span>
    <span ref={row} aria-hidden="true" className={styles.spread} data-animated={motion || undefined}>
      {Array.from({ length: shown }, (_, i) => {
        const index = i - (shown - 1) / 2;
        return <img key={i} alt="" draggable={false} src={image} style={sleevePose(index)} />;
      })}
    </span>
    <span aria-hidden="true" className={styles.total} data-hand-total>
      {canRead && <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M2 12Q12 -2 22 12Q12 26 2 12Z"/><circle cx="12" cy="12" r="3.4"/>
      </svg>}{count}
    </span>
  </small>;
  if (!canRead || !onKnown) return fan;
  return <><button ref={button} type="button" className={styles.read} data-known-hand={seat} data-fan-occluder
    aria-haspopup="dialog" aria-label={`View revealed cards in Seat ${seat}'s hand, ${visible} known of ${count}`}
    onClick={()=>{show(null);onKnown(seat)}}>{fan}</button>
    {peek && !aiming && createPortal(<aside aria-hidden="true" data-hand-peek={seat} className={styles.peek}
      style={{left:peek.x,top:peek.y,width:peek.wide}}>
        <header><strong>Seat {seat} · {visible} known</strong><span>{count-visible} hidden</span></header>
        <div>{known.slice(0,3).map((card,i)=><figure key={String(record(card).id??i)}>
          <CardArtworkThumbnail value={card} previewWidth={976} size="png"/>
          <figcaption>{cardName(card)}</figcaption>
        </figure>)}</div>
        <small>{visible>3 ? "+"+(visible-3)+" more · " : ""}Click the fan to inspect</small>
      </aside>,peek.field)}
    </>;
});
