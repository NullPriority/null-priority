import type {World} from "../scene/worlds";
import type {Instruments} from "./instruments";

const clips:Partial<Record<World,URL>>={
  jade:new URL("./bamboo-stop.wav",import.meta.url),
  hive:new URL("./hive-stop.wav",import.meta.url),
  forge:new URL("./forge-stop.wav",import.meta.url),
  clock:new URL("./clock-stop.wav",import.meta.url),
  glacier:new URL("./glacier-stop.wav",import.meta.url),
};

// Fetch only the selected environment, before the first audio gesture.
export class MapFoley {
  private selected?:World;
  private bytes?:Promise<ArrayBuffer>;
  private sample?:AudioBuffer;
  private decoding?:Promise<void>;

  select(world?:World,ctx?:AudioContext){
    if(world!==this.selected){
      this.selected=world;
      this.bytes=undefined;
      this.sample=undefined;
      this.decoding=undefined;
    }
    const url=world && clips[world];
    if(!url || this.sample || this.decoding)return;
    const job=this.bytes??=fetch(url).then(r=>{
      if(!r.ok)throw Error("Map audio unavailable");
      return r.arrayBuffer();
    });
    void job.catch(()=>{if(this.bytes===job)this.bytes=undefined;});
    if(!ctx)return;
    const decoding=job.then(data=>ctx.decodeAudioData(data.slice(0))).then(buffer=>{
      if(this.bytes===job)this.sample=buffer;
    }).catch(()=>{}).finally(()=>{if(this.decoding===decoding)this.decoding=undefined;});
    this.decoding=decoding;
  }

  play(rack:Instruments){
    if(!this.sample)return;
    const level=this.selected==="jade"?.42:this.selected==="glacier"?.15:.21;
    rack.ambientHit(rack.ctx.currentTime+.003,this.sample,level,.32);
  }
}
