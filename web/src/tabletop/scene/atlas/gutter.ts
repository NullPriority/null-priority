import type {World} from "../worlds";

// Design space follows the near and far limits of the card plane. The
// narrow shelf is cut downward so even a crowded edge can occlude it.
export const limit=(z:number,pitched:boolean)=>pitched?708-.163*z:800;
export function gutter(x:number,z:number,pitched:boolean,world:World){
  if(world==="voyage")return 0;
  const d=limit(z,pitched)-Math.abs(x);
  const q=Math.min(1,Math.max(0,(121-d)/68));
  return -44*q*q*(3-2*q);
}
