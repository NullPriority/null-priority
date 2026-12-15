import { useLayoutEffect, useRef, useState } from "react";
import { SRGBColorSpace, Texture } from "three";
import { sceneArtworkKey, type CardPlacement } from "./boardLayout";
import { planPrintWidths, printWidth, rgbaTextureBytes } from "./cardTextures";

type Source = { art: string; fallbackArt?: string; width: number; required: boolean };
type Lease = {
  texture?: Texture<Pixels>;
  bytes: number;
  width: number;
  sourceWidth: number;
  limit: number;
  failed?: boolean;
  pending?: HTMLImageElement;
};
type Pixels = HTMLImageElement | HTMLCanvasElement | ImageBitmap;

function release(texture?:Texture<Pixels>) {
  if (!texture) return;
  texture.dispose();
  const image: Pixels = texture.image;
  if ("close" in image) image.close();
  else if ("naturalWidth" in image) image.removeAttribute("src");
  else image.width = image.height = 0;
}

function abort(lease:Lease) {
  if (lease.pending) {
    lease.pending.onload = lease.pending.onerror = null;
    lease.pending.removeAttribute("src");
    lease.pending = undefined;
  }
  release(lease.texture);
}

async function preview(image: HTMLImageElement, width: number, height: number):Promise<Pixels> {
  // An image's load event can precede pixel decode. Uploading it directly
  // can make the first airborne frame pay for decoding an entire print.
  const resize = width !== image.naturalWidth;
  if (typeof createImageBitmap === "function") {
    try {
      await image.decode();
      // WebGL ignores UNPACK_FLIP_Y_WEBGL for ImageBitmap uploads.
      const options: ImageBitmapOptions = { imageOrientation: "flipY", premultiplyAlpha: "none" };
      if (resize) Object.assign(options, { resizeWidth: width, resizeHeight: height, resizeQuality: "high" });
      const bitmap = await createImageBitmap(image, options);
      if (bitmap.width === width && bitmap.height === height) return bitmap;
      bitmap.close();
    } catch { /* Older browsers can still upload the image or canvas. */ }
  }
  if (!resize) return image;
  const canvas = image.ownerDocument.createElement("canvas");
  canvas.width=width;
  canvas.height=height;
  const ctx=canvas.getContext("2d");
  if (!ctx) throw new Error("Could not allocate a board preview");
  ctx.imageSmoothingEnabled=true;
  ctx.imageSmoothingQuality="high";
  ctx.drawImage(image,0,0,width,height);
  return canvas;
}

// Requests for different cards finish in arbitrary order. Keep in-flight
// work across ordinary React updates and retire only a removed or changed
// source. A width change replaces a texture only when its pixels are ready.
export function useBoardTextures(
  cards: readonly CardPlacement[], extras: readonly CardPlacement[], anisotropy: number, budget: number,
  maxDimension: number, unavailable: () => void, onArtworkFallbacks: (keys: ReadonlySet<string>) => void,
  eligible?: readonly string[],
) {
  const leases=useRef(new Map<string,Lease>());
  const pending=useRef(new Set<HTMLImageElement>());
  const run=useRef<() => void>(()=>{});
  const retiring=useRef(new Set<Texture<Pixels>>());
  // Three may render once more before React commits a decoded replacement.
  // Close only the resources that were already superseded at render start.
  const detached=[...retiring.current];
  useLayoutEffect(()=>{
    for(const texture of detached) if(retiring.current.delete(texture))release(texture);
  });
  const [, paint]=useState(0);
  const sources=new Map<string,Source>();
  const footprints=new Map<string,number>();
  function add(row: CardPlacement, required: boolean) {
    for (const card of [row.card,row.partner]) {
      const key=sceneArtworkKey(card);
      if (!key || !card?.art) continue;
      if (required) {
        const edge=Math.min(row.width, row.height);
        footprints.set(key,Math.max(footprints.get(key) ?? 0,edge));
      }
      if (!sources.has(key)) sources.set(key,{art:card.art, fallbackArt:card.fallbackArt, width:0, required});
    }
  }
  // Start the visible choices ahead of unrelated art on a newly opened page.
  const priority = eligible?.length ? new Set(eligible) : undefined;
  if (priority) for (const row of cards) if (row.lane && row.card && priority.has(row.card.id)) add(row,true);
  for (const row of cards) add(row,true);
  for (const row of extras) add(row,false);
  const plan=planPrintWidths(footprints,sources.size-footprints.size,budget);
  for (const [key,source] of sources) source.width=plan.widths.get(key) ?? plan.extraWidth;
  // Paging can introduce many new public prints at once. While choosing,
  // keep a named hit target until the exact texture is on the rendered mesh.
  // Never substitute an original printing for a pending alternate.
  const fallbacks = [...sources.keys()].filter(key => {
    const lease = leases.current.get(key);
    return lease?.failed || (priority && footprints.has(key) && !lease?.texture);
  });
  const fallbackSignature = JSON.stringify(fallbacks);
  useLayoutEffect(() => {
    onArtworkFallbacks(new Set(fallbacks));
  }, [fallbackSignature, onArtworkFallbacks]);
  const signature=JSON.stringify([...sources].map(([key,s]) => [key,s.width,s.required]));
  useLayoutEffect(()=>{
    const cache=leases.current;
    const queue=pending.current;
    for (const [key,lease] of cache) {
      const spec=sources.get(key);
      if (!spec?.width) {
        if(lease.pending)queue.delete(lease.pending);
        abort(lease);
        cache.delete(key);
      }
    }
    let stopped=false;
    const next=()=>{
      if (stopped) return;
      const jobs: Array<{key:string;source:Source;lease:Lease;shrink:boolean}>=[];
      let shrinking=false;
      for(const [key,source] of sources){
        if(!source.width)continue;
        let lease=cache.get(key);
        if(!lease){
          lease={bytes:0,sourceWidth:0,width:0,limit:0};
          cache.set(key,lease);
        }
        if(lease.failed||lease.limit===source.width)continue;
        // Don't re-read a 744px printing when raising its cap from
        // 864 to 976. It already uses every available pixel.
        if(lease.width && lease.width===lease.sourceWidth && lease.width<=source.width){
          lease.limit=source.width;
          continue;
        }
        const shrink=lease.width>source.width;
        shrinking ||= shrink;
        if(!lease.pending)jobs.push({key,source,lease,shrink});
      }
      // Retire larger copies before committing upgrades or additional
      // faces, even when the new images happen to decode first.
      for(const {key,source,lease,shrink} of jobs){
        if(stopped||queue.size>=4)break;
        if(shrinking && !shrink)continue;
        const image=new Image();
        lease.pending=image;
        queue.add(image);
        image.decoding="async";
        const current=()=>lease.pending===image&&cache.get(key)===lease;
        const finish=()=>{
          image.onload=image.onerror=null;
          queue.delete(image);
          if(lease.pending===image)lease.pending=undefined;
          run.current();
        };
        const fail=()=>{
          if(!current())return;
          if(lease.texture) {
            if(!stopped && source.required)unavailable();
            else lease.limit=source.width;
          } else {
            lease.failed=true;
          }
          paint(n=>n+1);
          finish();
        };
        image.onload=async()=>{
          if(!current())return;
          const w=image.naturalWidth,h=image.naturalHeight;
          // The ordinary contract is at most 976px wide. Unexpected
          // oversized prints retain the existing full-image fallback.
          const width=source.width===printWidth?w:Math.min(w,source.width);
          const height=Math.round(h*width/w);
          if(!width||!height){fail();return;}
          let pixels:Pixels;
          try { pixels=await preview(image,width,height); }
          catch {fail();return;}
          if(!current()){
            if("close" in pixels)pixels.close();
            return;
          }
          const bytes=rgbaTextureBytes(width,height);
          const others=[...cache.values()].reduce((n,item)=>item===lease?n:n+item.bytes,0);
          if(bytes+others>budget || Math.max(width,height)>maxDimension){
            if("close" in pixels)pixels.close();
            if(!stopped && source.required) {
              stopped=true;
              unavailable();
            } else if(!stopped) lease.limit=source.width;
            finish();
            return;
          }
          const texture=new Texture(pixels);
          if("close" in pixels)texture.flipY=false;
          texture.colorSpace=SRGBColorSpace;
          texture.anisotropy=anisotropy;
          texture.needsUpdate=true;
          const old=lease.texture;
          Object.assign(lease,{width,bytes,sourceWidth:w,limit:source.width,texture});
          if(old)retiring.current.add(old);
          paint(n=>n+1);
          finish();
        };
        let fallback=false;
        let retryToken = source.art.startsWith("/api/v1/cards/token/image?");
        image.onerror=()=>{
          if(!current())return;
          if(!fallback && source.fallbackArt && source.art!==source.fallbackArt){
            fallback=true;
            image.src=source.fallbackArt;
          } else if (retryToken) {
            retryToken = false;
            window.setTimeout(() => { if (current()) image.src = source.art; }, 500);
          } else fail();
        };
        image.src=source.art;
      }
    };
    run.current=next;
    next();
    return ()=>{stopped=true;};
  },[signature,anisotropy,budget,maxDimension,unavailable]);

  useLayoutEffect(()=>()=>{
    run.current=()=>{};
    for(const lease of leases.current.values())abort(lease);
    leases.current.clear();
    for(const texture of retiring.current)release(texture);
    retiring.current.clear();
    pending.current.clear();
  },[]);
  return leases.current;
}
