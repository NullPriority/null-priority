import {useLayoutEffect, useRef, useState} from "react";
import {projectedChoiceCards} from "./CardChoiceGrid";
import {CardArtworkThumbnail} from "./CardSurface";
import type {ProjectedView} from "./protocol";
import "./destinationPiles.css";

export function DestinationPiles({view, groups, label, move, testId}: {
  view: ProjectedView;
  groups: {key:string; title:string; cards:string[]}[];
  label:(id:string)=>string;
  move:(id:string, key:string)=>void;
  testId?:(id:string)=>string;
}) {
  const visible = projectedChoiceCards(view);
  const root = useRef<HTMLDivElement>(null);
  const dragging = useRef<string | null>(null);
  const focus = useRef<string | null>(null);
  const [target,setTarget] = useState<string | null>(null);
  function finish(key?:string) {
    const id = dragging.current;
    dragging.current = null;
    setTarget(null);
    if (id && key !== undefined && groups.some(g=>g.key===key && !g.cards.includes(id))) {
      focus.current = id;
      move(id,key);
    }
  }
  useLayoutEffect(()=>{
    if (!focus.current) return;
    const row = Array.from(root.current?.querySelectorAll<HTMLElement>("[data-card-ref]") ?? [])
      .find(el=>el.dataset.cardRef===focus.current);
    row?.querySelector<HTMLElement>("button,select")?.focus();
    focus.current = null;
  },[groups]);
  function hit(x:number,y:number) {
    const el = document.elementFromPoint(x,y)?.closest<HTMLElement>("[data-destination]");
    return el && root.current?.contains(el) ? el.dataset.destination : undefined;
  }
  return <div className="destination-piles" ref={root}>
    {groups.map(({key,title,cards})=><section key={key} data-destination={key} data-over={target===key}
      onDragOver={e=>{if(dragging.current){e.preventDefault();setTarget(key)}}}
      onDrop={e=>{if(dragging.current){e.preventDefault();finish(key)}}}>
      <strong aria-live="polite">{title} · {cards.length}</strong>
      {!cards.length && <small>Drop here</small>}
      {cards.map(id=>{
        const art = visible.get(id);
        const other = groups.length===2 && groups.find(g=>g.key!==key);
        return <div key={id} data-card-ref={id} draggable
          onDragStart={e=>{dragging.current=id;e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("application/x-card-move","card")}}
          onDragEnd={()=>finish()}>
          {art && <div className="destination-print"><CardArtworkThumbnail value={art} view={view} size="normal"/></div>}
          <div className="destination-strip">
            <span aria-hidden="true" onPointerDown={e=>{
              e.preventDefault();
              dragging.current=id;
              e.currentTarget.setPointerCapture(e.pointerId);
            }} onPointerMove={e=>{
              if(e.currentTarget.hasPointerCapture(e.pointerId))setTarget(hit(e.clientX,e.clientY)??null)
            }} onPointerUp={e=>finish(hit(e.clientX,e.clientY))} onPointerCancel={()=>finish()}>⠿</span>
            <b>{label(id)}</b>
            {other ? <button type="button" aria-label={"Move "+label(id)+" to "+other.title}
              onClick={()=>{focus.current=id;move(id,other.key)}}>{key===groups[0].key?"→":"←"} {other.title}</button>
              : <select aria-label={label(id)} data-testid={testId?.(id)} value={key}
                onChange={e=>{focus.current=id;move(id,e.target.value)}}>
                {groups.map(g=><option key={g.key} value={g.key}>{g.title}</option>)}
              </select>}
          </div>
        </div>
      })}
    </section>)}
  </div>
}
