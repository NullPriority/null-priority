import type { World } from "./worlds";
import { pigment } from "./baseGrain";

self.onmessage=({data}:{data:{world:World;width:number}})=>{
  const bytes=pigment(data.world,data.width);
  self.postMessage({bytes},{transfer:[bytes]});
};
