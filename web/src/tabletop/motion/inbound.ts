export type Inbound = {
  ref:string;
  start:DOMRect;
  angle?:number;
  finish:DOMRect;
  contact:number;
  rebound:number;
  land:boolean;
  commander?:boolean;
  present:(time:number,center:DOMRect,painted:boolean,matrix?:string)=>void;
  fallback:()=>void;
};
type Handler=(next:Inbound)=>()=>void;
const receivers=new WeakMap<HTMLElement,Handler>();
export function registerInbound(field:HTMLElement,send:Handler){
  receivers.set(field,send);
  return ()=>{if(receivers.get(field)===send)receivers.delete(field);};
}
export function sendInbound(field:HTMLElement,request:Inbound){
  return receivers.get(field)?.(request);
}
