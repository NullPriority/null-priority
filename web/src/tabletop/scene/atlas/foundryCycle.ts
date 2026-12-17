// One rail delivery supplies three castings. The metal left below the
// outlet is a permanent heel, never available for a fourth bar.
export const deliverySeconds=48;
export const pourInterval=deliverySeconds/3;
export const firstPour=8;
function smooth(t:number){
  const f=Math.min(1,Math.max(0,t));
  return f*f*(3-2*f);
}
export function crucibleCharge(time:number){
  const t=time%deliverySeconds;
  const refill=smooth((t-5.6)/1.56);
  let spent=0;
  for(let i=0;i<3;i++)spent+=smooth((t-firstPour-i*pourInterval)/2.4);
  return refill-spent/3;
}
export function castingAge(time:number){
  return ((time+deliverySeconds-firstPour)%pourInterval)*8/pourInterval;
}
