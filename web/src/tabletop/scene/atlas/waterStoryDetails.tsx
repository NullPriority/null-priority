import type { CSSProperties } from "react";
import s from "./waterStories.module.css";

export const range = (n: number) => Array.from({ length: n }, (_, i) => i);
export const timing = (delay: number, period?: number): CSSProperties => ({
  animationDelay: delay + "s",
  ...(period ? { animationDuration: period + "s" } : {}),
});

export type SceneId = { id: string };
export function Shimmer({ x, y, scale = 1, delay = 0 }: { x: number; y: number; scale?: number; delay?: number }) {
  return (
    <g transform={`translate(${x} ${y}) scale(${scale})`}>
      <path className={s.twinkle} style={timing(delay)} d="M0-14Q1-1 12 0Q1 1 0 14Q-1 1-12 0Q-1-1 0-14" fill="#fff6c7" />
    </g>
  );
}

export function Ripple({
  x,
  y,
  delay = 0,
  r = 92,
  color = "#bafae8",
}: {
  x: number;
  y: number;
  delay?: number;
  r?: number;
  color?: string;
}) {
  return (
    <g transform={`translate(${x} ${y}) scale(${r / 100} ${r / 206})`}>
      {[0, 0.34, 0.74].map((d) => (
        <circle key={d} r="100" className={s.wake} fill="none" stroke={color} strokeWidth="2.7" style={timing(d + delay)} />
      ))}
    </g>
  );
}

export function Spray({ x, y, delay = 0 }: { x: number; y: number; delay?: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      {range(13).map((i) => (
        <g key={i} transform={`rotate(${i * 14 - 84}) scale(${i % 2 ? 0.75 : 1})`}>
          <path
            className={s.droplet}
            style={timing(delay + (i % 3) * 0.06)}
            fill={i % 2 ? "#dcffff" : "#7eeaff"}
            d="M-5-7Q-5-23 0-34Q5-23 6-7Q0 8-5-7"
          />
        </g>
      ))}
    </g>
  );
}


export const metal = (id: string, name: string) => "url(#" + id + "-" + name + ")";
