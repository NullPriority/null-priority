import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import { AdditiveBlending, CanvasTexture, Mesh, MeshBasicMaterial, SRGBColorSpace } from "three";
import { ease } from "./packMotion";

const circle = 2*Math.PI;
export function plate(boss: boolean) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 768;
  const ctx = canvas.getContext("2d")!;
  ctx.translate(384,384);
  const gold = boss ? "#ffeeaa" : "#ffd986";
  const glow = ctx.createRadialGradient(0,0,24,0,0,380);
  glow.addColorStop(0,boss ? "#ff813d8c" : "#fde7a072");
  glow.addColorStop(.47,boss ? "#f2552588" : "#46a2bd73");
  glow.addColorStop(.71,boss ? "#b25d2c42" : "#2b637442");
  glow.addColorStop(1,"#10283900");
  ctx.fillStyle = glow;
  ctx.fillRect(-384,-384,768,768);
  ctx.strokeStyle = ctx.fillStyle = gold;
  for (const r of [245,257,276,281,315]) {
    ctx.beginPath();
    ctx.arc(0,0,r,0,circle);
    ctx.globalAlpha = r === 281 ? .61 : .36;
    ctx.lineWidth = r === 281 ? 2.5 : 1.5;
    ctx.stroke();
  }
  for (let i=0; i<120; i++) {
    ctx.rotate(circle/120);
    ctx.globalAlpha = i%5 ? .31 : .79;
    ctx.fillRect(-1.4,284,2.8,i%5 ? 6 : 17);
    if (i%10) continue;
    ctx.beginPath();
    ctx.moveTo(0,352); ctx.lineTo(-11,313); ctx.lineTo(0,292); ctx.lineTo(11,313); ctx.closePath();
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(0,343); ctx.lineTo(-6,313); ctx.lineTo(0,300); ctx.closePath();
    ctx.fill();
    ctx.globalAlpha = .31;
    ctx.beginPath(); ctx.arc(0,306,49,0,circle); ctx.stroke();
  }
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  return texture;
}

/** The seal picks up the engraved brass circle as it leaves the table. */
export function Halo({ progress, boss }: { progress: MutableRefObject<number>; boss?: boolean }) {
  const image = useMemo(() => plate(!!boss),[boss]);
  const ring = useRef<Mesh>(null);
  const paint = useRef<MeshBasicMaterial>(null);
  useEffect(() => () => image.dispose(),[image]);
  useFrame(() => {
    const t = progress.current;
    if (!ring.current || !paint.current) return;
    const breakSeal = ease(t,.05,.235);
    const scatter = ease(t,.22,.49);
    ring.current.rotation.z = breakSeal * .31 - scatter*.42;
    ring.current.scale.setScalar(1.93 + .24*breakSeal + .29*scatter);
    paint.current.opacity = (.49 + .49*breakSeal)*(1-scatter);
    ring.current.visible = scatter < 1;
  });
  return <mesh ref={ring} position-z={-.19} renderOrder={-4}>
    <planeGeometry />
    <meshBasicMaterial ref={paint} transparent map={image} blending={AdditiveBlending}
      depthWrite={false} toneMapped={false} />
  </mesh>;
}

/** Soft local shadows travel with the prints, including on devices without shadow maps. */
export function surround(light: boolean) {
  const face = document.createElement("canvas");
  face.width = 256;
  face.height = 336;
  const brush = face.getContext("2d")!;
  brush.fillStyle = light ? "#ffcf68" : "#030713";
  brush.shadowColor = light ? "#ff9a28" : "#030713";
  brush.shadowBlur = light ? 29 : 14;
  brush.beginPath();
  brush.roundRect(31,32,194,272,11);
  brush.fill();
  if (light) {
    brush.shadowBlur = 10;
    brush.fillStyle = "#ffe894";
    brush.beginPath();
    brush.roundRect(34,35,188,266,10);
    brush.fill();
  }
  const texture = new CanvasTexture(face);
  texture.colorSpace = SRGBColorSpace;
  return texture;
}
