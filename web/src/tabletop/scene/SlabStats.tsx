import { useEffect, useMemo } from "react";
import { CanvasTexture, SRGBColorSpace } from "three";
import type { SceneCard } from "./boardLayout";

const ignorePicking = () => undefined;

// The plate is a child of the printed face and takes part in the same
// depth test, tap, attachment, flying and combat transforms as the card.
export function SlabStats({ card, width, depth }: { card: SceneCard; width: number; depth: number }) {
  const stats = card.stats!;
  const damage = card.damage ?? 0;
  const split = damage && stats.match(/^(-?\d+)\/(-?\d+)$/);
  const left = split ? split[1] + "/" : stats;
  const right = split ? String(Math.max(0, Number(split[2]) - damage)) : "";
  const aspect = Math.max(1.62, .52 * (left.length + right.length) + .32);
  const texture = useMemo(() => {
    const canvas = document.createElement("canvas");
    canvas.height = 112;
    canvas.width = Math.round(canvas.height * aspect);
    const ctx = canvas.getContext("2d")!;
    const w = canvas.width, h = canvas.height;
    const fill = ctx.createLinearGradient(0, 0, 0, h);
    fill.addColorStop(0, "#233d4b");
    fill.addColorStop(1, "#061219");
    ctx.fillStyle = fill;
    ctx.beginPath();
    ctx.roundRect(3, 3, w - 6, h - 6, 17);
    ctx.fill();
    ctx.lineWidth = 5;
    ctx.strokeStyle = "#c0d9db";
    ctx.stroke();
    ctx.font = '800 86px "Segoe UI", sans-serif';
    ctx.textBaseline = "middle";
    const advance = ctx.measureText(left).width;
    const size = advance + ctx.measureText(right).width;
    ctx.translate(w / 2, h * .47);
    ctx.scale(Math.min(1, (w - 22) / size), 1);
    ctx.fillStyle = "#fffaf0";
    ctx.fillText(left, -size / 2, 0);
    ctx.fillStyle = "#ff8686";
    ctx.fillText(right, advance - size / 2, 0);
    const map = new CanvasTexture(canvas);
    map.colorSpace = SRGBColorSpace;
    map.anisotropy = 4;
    return map;
  }, [left, right, aspect]);
  useEffect(() => () => texture.dispose(), [texture]);
  const short = Math.min(width, depth);
  const h = Math.min(Math.max(16, short * .285), depth * .38, width * .86 / aspect);
  const w = h * aspect;
  const inset = Math.max(2, short * .035);
  return <mesh name="power-toughness" raycast={ignorePicking}
    position={[(width - w) / 2 - inset, .54, (depth - h) / 2 - inset]}
    rotation={[-Math.PI / 2, 0, 0]} scale={[w, h, 1]}>
    <planeGeometry />
    <meshBasicMaterial map={texture} toneMapped={false} alphaTest={.48} />
  </mesh>;
}
