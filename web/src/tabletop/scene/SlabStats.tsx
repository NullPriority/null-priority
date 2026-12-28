import { useEffect, useMemo } from "react";
import { CanvasTexture, SRGBColorSpace } from "three";
import { lethalWash, statInk, statReadout } from "./statReadout";
import { useImpactDamage } from "./useImpactDamage";
import { statPose } from "./slabLabelPose";
import type { SceneCard } from "./boardLayout";

const ignorePicking = () => undefined;

// The plate is a child of the printed face and takes part in the same
// depth test, tap, attachment, flying and combat transforms as the card.
export function SlabStats({ card, width, depth, damage, lethal }: {
  card: SceneCard; width: number; depth: number; damage?: number; lethal?: boolean;
}) {
  const shown = useImpactDamage(card.id, card.damage ?? 0);
  const { left, slash, right, powerTone, toughnessTone, remaining, text } =
    statReadout(card.stats!, card.baseStats, damage ?? shown, lethal);
  const marked = remaining !== undefined;
  const aspect = Math.max(1.62, .52 * text.length + .32);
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
    const middle = ctx.measureText(slash).width;
    const end = ctx.measureText(right).width;
    const size = advance + middle + end;
    ctx.translate(w / 2, h * .47);
    ctx.scale(Math.min(1, (w - 22) / size), 1);
    ctx.fillStyle = statInk[powerTone];
    ctx.fillText(left, -size / 2, 0);
    ctx.fillStyle = statInk.neutral;
    ctx.fillText(slash, -size / 2 + advance, 0);
    if (toughnessTone === "lethal") {
      ctx.fillStyle = lethalWash;
      ctx.beginPath();
      ctx.roundRect(size / 2 - end - 3, -42, end + 6, 90, 10);
      ctx.fill();
    }
    ctx.fillStyle = statInk[toughnessTone];
    ctx.fillText(right, size / 2 - end, 0);
    if (marked && toughnessTone !== "lethal") ctx.fillRect(size / 2 - end, 40, end, 5);
    const map = new CanvasTexture(canvas);
    map.colorSpace = SRGBColorSpace;
    map.anisotropy = 4;
    return map;
  }, [left, slash, right, aspect, powerTone, toughnessTone, marked]);
  useEffect(() => () => texture.dispose(), [texture]);
  const rest = statPose(width, depth, aspect);
  return <mesh name="power-toughness" raycast={ignorePicking}
    userData={{ slabLabel: { rest, opposite: statPose(depth, width, aspect), puck: false } }}
    position={[rest.x, rest.y, rest.z]}
    rotation={[-Math.PI / 2, 0, 0]} scale={[rest.width, rest.height, 1]}>
    <planeGeometry />
    <meshBasicMaterial map={texture} toneMapped={false} alphaTest={.48} />
  </mesh>;
}
