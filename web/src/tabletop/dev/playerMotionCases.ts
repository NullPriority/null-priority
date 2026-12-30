import { figures, gestures, presets, roster, type Figure } from "../motion/figureCatalog.ts";
import { glintLength, nodLength } from "../motion/seatAvatarMotion.ts";
import { cameoLength } from "../scene/characters/cameoClock.ts";
import { figureDurations } from "../scene/characters/motion.ts";

const signature: Record<Figure, string> = {
  keeper: "Turning mark", rook: "Nodding off", golem: "Vault orbit", goblin: "Sneeze",
  elf: "Spell in hand", hart: "Antler bloom", moth: "Chrysalis", drake: "Fire cough",
  ram: "Horn spirals", owl: "Look behind", lynx: "Knead", fox: "Chase tail",
  sprout: "Flower", orrery: "Solar shutter",
};

export const playerMotionCases = figures.flatMap(figure => {
  const entry = (name: string, title: string, durationMs: number) => ({
    id: "player/" + figure + "/" + name, title, group: roster[figure].name, durationMs, figure, name,
  });
  const heavy = ["keeper", "golem", "rook", "orrery"].includes(figure);
  return [
    ...presets.map(name => entry(name, gestures[name], figureDurations[name])),
    entry("hit_left", "Hit from left", figureDurations.hit),
    entry("hit_right", "Hit from right", figureDurations.hit),
    entry("nod", "Turn nod", nodLength), entry("priority", "Priority glint", glintLength),
    entry("watch", "Survey table", heavy ? 3200 : figure === "fox" ? 2400 : 2770),
    entry("breathe", "Breathe", 2500), entry("settle", "Settle", 2500),
    entry("listen", "Listen", 2500), entry("stretch", "Stretch", 2500),
    entry("visitor", "Follow visitor", 2600),
    entry("cameo", signature[figure], cameoLength),
  ];
});

export function playerMotionCue(id: string, seat: string, canvas: HTMLCanvasElement) {
  const item = playerMotionCases.find(row => row.id === id);
  if (!item) throw new Error("Unknown player motion " + id);
  const controller = new AbortController();
  canvas.dispatchEvent(new CustomEvent("meridian-figure-review", {
    detail: { ...item, seat, signal: controller.signal },
  }));
  return () => controller.abort();
}
