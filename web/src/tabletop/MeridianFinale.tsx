import {useEffect,useRef,useState} from "react";
import type {BoardLayout} from "./scene/boardLayout";
import type {World} from "./scene/worlds";
import {LivingRim} from "./LivingRim";
import styles from "./finale.module.css";

const empty:BoardLayout={seats:[],lanes:[],guides:[],cards:[]};

// This is a clean, seat-free stage. The authoritative terminal actions
// stay in SessionBanners and remain available even without artwork.
export default function MeridianFinale({world,motion}:{world?:World;motion:boolean}){
  const backdrop=useRef<HTMLCanvasElement>(null);
  const [ready,show]=useState(false);
  useEffect(()=>{
    if(!world||typeof Worker==="undefined"||typeof OffscreenCanvas==="undefined")return;
    const canvas=backdrop.current;
    const ctx=canvas?.getContext("2d");
    if(!ctx||!canvas)return;
    const width=window.innerWidth<800?960:window.innerWidth>1920?2304:1536;
    const height=Math.round(width/1.6);
    let painter:Worker;
    try{painter=new Worker(new URL("./scene/environment.worker.ts",import.meta.url),{type:"module"});}catch{return;}
    painter.onmessage=({data}:{data:{bytes:ArrayBuffer;illustrated:boolean}})=>{
      canvas.width=width;canvas.height=height;
      ctx.putImageData(new ImageData(new Uint8ClampedArray(data.bytes),width,height),0,0);
      show(true);painter.terminate();
    };
    painter.onerror=()=>painter.terminate();
    painter.postMessage({world,width,aspect:1});
    return ()=>{painter.onmessage=null;painter.terminate();};
  },[world]);
  return <div data-meridian-final={world??"felt"} className={styles.stage} id="meridian-battlefield" tabIndex={-1} aria-label="Match result">
    <canvas ref={backdrop} aria-hidden="true" data-painted={ready||undefined}/>
    {motion&&world&&<LivingRim world={world} layout={empty} size={{width:1600,height:1000}} perspective={false} victory/>}
  </div>;
}
