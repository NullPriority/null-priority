import { CanvasTexture, SRGBColorSpace } from "three";
import { worlds, type World } from "../../tabletop/scene/worlds";
import { meridianCardBack } from "../../tabletop/cardBack";
import type { CampaignCard } from "../presentation";
import { campaignPrint, printUrl } from "../campaignPrint";
import artwork from "../frontier.svg";

function texture(canvas: HTMLCanvasElement) {
  const map = new CanvasTexture(canvas);
  map.colorSpace = SRGBColorSpace;
  // The card is only oblique while in flight. Native-size inspection is a separate print.
  map.anisotropy = 1;
  return map;
}

export function sleeve() {
  return texture(meridianCardBack());
}

export function linerPrint() {
  const { map, ctx } = surface(256,416);
  const foil = ctx.createLinearGradient(0,170,256,220);
  for (const [at,color] of [[0,"#dcd7ce"],[.13,"#aaa8a2"],[.25,"#fffffa"],
    [.66,"#d1cbc1"],[.83,"#e1ded6"],[1,"#fffefa"]] as const) foil.addColorStop(at,color);
  ctx.fillStyle = foil;
  ctx.fillRect(0,0,256,416);
  for (let x=0; x<256; x+=3) {
    ctx.fillStyle = "#1c243126";
    ctx.fillRect(x,0,1,29);
    ctx.fillRect(x,386,1,30);
  }
  ctx.strokeStyle = "#1c24311d";
  ctx.lineWidth = 1;
  for (let i=-400; i<250; i+=18) {
    ctx.beginPath();
    ctx.moveTo(i,0); ctx.lineTo(i+416,416);
    ctx.stroke();
  }
  return map;
}

function surface(w: number, h: number) {
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d",{willReadFrequently:true})!;
  return { map: texture(canvas), ctx };
}

/** The same fixed-size print stays active while artwork loads. Detach callbacks on replacement. */
export function paintWhenReady(
  url: string | undefined, update: (image: HTMLImageElement) => void, invalidate: () => void,
  fallback?: () => string,
) {
  let live = true;
  const load = async (src: string | undefined) => {
    if (!src || !live) return false;
    const image = new Image();
    image.decoding = "async";
    image.src = src;
    try { await image.decode(); }
    catch { return false; }
    if (!live) return false;
    update(image);
    invalidate();
    return true;
  };
  void load(url).then(loaded => {
    // Rasterizing five alternate SVGs alongside the five real prints blocked the first flip.
    if (!loaded && live && fallback) void load(fallback());
  });
  return () => { live = false; };
}

function star(ctx: CanvasRenderingContext2D, x: number, y: number, size: number) {
  ctx.beginPath();
  for (let i = 0; i < 16; i++) {
    const a = i * Math.PI / 8;
    const r = size * (i % 2 === 1 ? .198 : i % 4 === 0 ? 1 : .56);
    ctx.lineTo(x + Math.cos(a) * r, y + Math.sin(a) * r);
  }
  ctx.closePath();
  ctx.fill();
}

export function wrapperPrint(world: World, boss: boolean) {
  const { ctx, map } = surface(640,1024);
  const palette = worlds[world];
  const paint = (image?: HTMLImageElement) => {
    const metal = ctx.createLinearGradient(0,0,640,360);
    for (const [stop, color] of [[0,"#73391e"],[.17,"#e3a55b"],[.31,"#fff4c6"],
      [.56,"#be8539"],[.87,"#f9d497"],[1,"#a15d26"]] as const) metal.addColorStop(stop,color);
    const base = ctx.createLinearGradient(0,0,0,1024);
    base.addColorStop(0,palette.tile);
    base.addColorStop(.23,palette.dark);
    base.addColorStop(.62,palette.deep);
    base.addColorStop(1,palette.dark);
    ctx.fillStyle = base;
    ctx.fillRect(0,0,640,1024);
    ctx.strokeStyle = metal;
    ctx.fillStyle = metal;
    for (let i=0; i<3; i++) {
      const d = 22 + 9*i;
      ctx.lineWidth = i === 1 ? 6 : 2;
      ctx.strokeRect(d,64+d,640-2*d,880-2*d);
    }
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(320,154);
    ctx.lineTo(579,297);
    ctx.lineTo(579,577);
    ctx.lineTo(320,724);
    ctx.lineTo(61,577);
    ctx.lineTo(61,297);
    ctx.closePath();
    ctx.clip();
    if (image) {
      const width = 570 * image.naturalWidth / image.naturalHeight;
      ctx.drawImage(image,320 - width/2,154,width,570);
    }
    ctx.restore();
    ctx.lineWidth = 6;
    ctx.stroke();
    for (let i=0; i<16; i++) {
      for (const x of [52 + 33*i, 588 - 33*i]) {
        if (x > 222 && x < 418) continue;
        ctx.beginPath();
        ctx.moveTo(x,161);
        ctx.lineTo(x - (x-320)*.24,188+Math.abs(x-320)*.218);
        ctx.strokeStyle = "#f6d89877";
        ctx.lineWidth = 2;
        ctx.stroke();
      }
    }
    ctx.fillStyle = "#fee4ac";
    ctx.textAlign = "center";
    ctx.font = "bold 30px Georgia, serif";
    ctx.fillText("N U L L    P R I O R I T Y",320,145,380);
    ctx.font = "bold 27px Georgia, serif";
    ctx.fillText(boss ? "S I E G E   S P O I L S" : "T H E",320,761,484);
    ctx.fillStyle = metal;
    ctx.font = "bold 76px Georgia, serif";
    ctx.fillText("EMBER MARCH",320,833,516);
    ctx.font = "bold 24px Georgia, serif";
    ctx.fillText("F I V E    C A R D S",320,886);
    for (const x of [98,542]) {
      star(ctx,x,131,16);
      star(ctx,x,877,18);
    }
    ctx.fillStyle = metal;
    for (const y of [0,949]) {
      ctx.fillRect(0,y,640,75);
      for (let x=0; x<640; x+=8) {
        ctx.fillStyle = "#3a1a1099"; ctx.fillRect(x,y,3,75);
        ctx.fillStyle = "#fff9c871"; ctx.fillRect(x+3,y,2,75);
      }
      ctx.fillStyle = metal;
    }
    ctx.fillStyle = "#280b132d";
    ctx.fillRect(317,96,5,824);
    ctx.fillStyle = "#fff9d521";
    ctx.fillRect(322,96,3,824);
    const gloss = ctx.createLinearGradient(0,400,640,330);
    gloss.addColorStop(0,"#030a19a0");
    gloss.addColorStop(.08,"#fff1c441");
    gloss.addColorStop(.26,"#05192916");
    gloss.addColorStop(.7,"#1a304600");
    gloss.addColorStop(.91,"#ffefd632");
    gloss.addColorStop(1,"#04142770");
    ctx.fillStyle = gloss;
    ctx.fillRect(0,0,640,1024);
    map.needsUpdate = true;
  };
  paint();
  return { map, load: (invalidate: () => void) => paintWhenReady(artwork, paint, invalidate) };
}

export function cardPrint(card: CampaignCard) {
  const { map, ctx } = surface(432,604);
  const gradient = ctx.createLinearGradient(0,0,0,604);
  gradient.addColorStop(0,"#143d4d");
  gradient.addColorStop(1,"#0b1e32");
  ctx.fillStyle = gradient;
  ctx.fillRect(0,0,432,604);
  ctx.fillStyle = ctx.strokeStyle = "#e9c580";
  ctx.lineWidth = 4;
  ctx.strokeRect(17,17,398,570);
  star(ctx,216,289,114);
  ctx.textAlign = "center";
  ctx.font = "bold 32px Georgia,serif";
  ctx.fillText(card.name,216,80,366);
  ctx.font = "24px Georgia,serif";
  ctx.fillText(card.typeLine ?? card.role ?? "",216,512,366);
  const paint = (image: HTMLImageElement) => {
    ctx.drawImage(image,0,0,432,604);
    map.needsUpdate = true;
  };
  return { map, load: (invalidate: () => void) =>
    paintWhenReady(printUrl(card),paint,invalidate,() => campaignPrint(card)) };
}
