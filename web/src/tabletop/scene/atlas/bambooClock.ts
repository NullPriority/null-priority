export const bambooStrike = 5.42;
const offset = 3, period = 6;
export const bambooPhase = (story:number) => (story + offset) % period;

// One sound on the contact frame. Never replay missed strikes after a stall.
export function crossedBambooStop(before:number, now:number) {
  return crossedStop(before,now,bambooStrike-offset,period);
}

export function crossedStop(before:number, now:number, impact:number, interval:number) {
  return now > before && now-before < .2 &&
    Math.floor((before-impact)/interval) < Math.floor((now-impact)/interval);
}
