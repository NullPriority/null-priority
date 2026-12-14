import {useLayoutEffect, useState} from "react";
import type {ProjectedView} from "../protocol";
import type {JsonValue, LegalAction} from "../generated/protocol";
import {responseIntent, responseWindow, type ResponseIntent} from "./responseIntent";
import "./queuedResponse.css";

export function useQueuedResponse(view:ProjectedView|null, table:string, enabled:boolean){
  const [armed, arm]=useState<ResponseIntent>();
  const [stopped, stop]=useState<string>();
  const point = enabled && view?.decision?.kind === "priority"
    ? JSON.stringify([table,view.decision.id,view.decision.cap]) : undefined;
  const [preview, previewIntent]=useState<ResponseIntent>();
  const waiting=enabled && view && armed ? responseWindow(view,table,armed) : undefined;
  const pending=enabled && view && preview ? responseWindow(view,table,preview) : undefined;
  const intent=pending ? preview : waiting ? armed : undefined;
  const status=pending ?? waiting;
  useLayoutEffect(()=>{
    if(stopped && point!==stopped) stop(undefined);
    if(armed && !waiting) arm(undefined);
    if(preview && !pending) previewIntent(undefined);
  },[armed,preview,!!waiting,!!pending,point,stopped]);
  function propose(card:JsonValue, ability?:string, label?:string){
    const item=enabled && view ? responseIntent(view,table,card,ability,label) : undefined;
    if(!item || !responseWindow(view!,table,item))return false;
    previewIntent(item);
    return true;
  }
  return {intent,status,propose,preview:!!pending,queued:!!waiting,hold:Boolean(waiting?.offers.length || pending?.offers.length || stopped && stopped===point),
    confirm(){if(pending){arm(preview);previewIntent(undefined);}},
    cancel(){
      if(status?.offers.length) stop(point);
      if(pending) previewIntent(undefined);else arm(undefined);
    },
    clear(){previewIntent(undefined);arm(undefined);stop(undefined);}};
}

export function QueuedResponse({queue,synced,error,disabled,onReview,onQueue}:{
  queue:ReturnType<typeof useQueuedResponse>; synced:boolean; error:boolean; disabled:boolean;
  onReview:(offer:LegalAction)=>void;onQueue:()=>void;
}){
  const {intent,status,preview,queued}=queue;
  if(!intent || !status)return null;
  const ready=status.offers.length>0;
  const title=ready ? "Your priority" : preview ? "Plan a response" : error ? "Stop not confirmed" :
    synced ? "Queued until turn end" : "Requesting priority stop…";
  return <aside className="queued-response" aria-label="Planned response" data-ready={ready || undefined}>
    <small role="status">{title}</small>
    <strong>{intent.name}</strong>
    {intent.ability && <span>{intent.label}</span>}
    {ready && status.changed && <span>The stack changed. Check your targets.</span>}
    {!ready && preview && <span>Stop the next time this is legal this turn. You’ll still choose costs and targets.</span>}
    {!ready && !preview && error && <span>Check your priority settings or cancel.</span>}
    <div>
      {ready ? status.offers.map(action=><button key={action.id} disabled={disabled}
        onClick={()=>onReview(action)}>{status.offers.length>1 ? String(action.label ?? action.id) :
          action.form?.fields.length ? "Review choices" : intent.ability ? "Activate" : "Cast spell"}</button>)
      : preview && <button disabled={disabled} onClick={onQueue}>{queued ? "Replace queued response" : "Queue for next priority"}</button>}
      <button className="secondary-button" onClick={queue.cancel}>Cancel</button>
    </div>
  </aside>;
}
