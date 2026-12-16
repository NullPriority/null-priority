// Visible table time only. A single canvas lease also protects games where
// a seat joins late, or several delayed appointments become due at once.
const hour=3_600_000;
export const cameoLength=4300;
export type Stage={freeAt:number};
export function appointment(seat:string,stage:Stage){
  const slot=Math.max(0,"ABCD".indexOf(seat));
  let remaining=hour-(4-slot)*90_000;
  let since:number|undefined;
  return {
    visibility(now:number,visible:boolean){
      if(since!==undefined)remaining-=now-since;
      since=visible?now:undefined;
    },
    claim(now:number){
      if(since===undefined||now-since<remaining||now<stage.freeAt)return false;
      stage.freeAt=now+cameoLength+8000;
      remaining=hour;
      since=now;
      return true;
    },
  };
}

// Pick a different routine on every short visit. A fresh salt each round
// prevents the visits from settling into a fixed four-beat loop.
export function nextIdle(previous:number,seed:number){
  return previous<0?seed%4:(previous+1+seed%3)%4;
}
