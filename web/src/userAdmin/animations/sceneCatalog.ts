import { allCases, animationFrames, type MotionCase } from "../../tabletop/dev/animationCases.ts";
import { consecutiveMotion, recentPublicEvents } from "../../tabletop/motion/planCues.ts";
import type { ProjectedView } from "../../protocol.ts";
import { boardCases, boardFrames, faceLookup, teachingTable, type Faces } from "./boardCases.ts";

export type Pair = {before: ProjectedView; after: ProjectedView};
export type Capture = { id: string; name: string; variants: Record<string, Pair> };
export type Catalog = {version: 1; cards: Faces; cases: Capture[]};
export type Scene = {
  id: string;
  title: string;
  group: string;
  category: string;
  example?: MotionCase;
  capture?: Capture;
};

export const variants: Record<string,string> = {
  observed: "From the stack", coalesced: "Full action", step1: "First resolution", step2: "Second resolution",
};

export function scenesFor(catalog: Catalog): Scene[] {
  const captured = catalog.cases.map(capture => ({
    id: "engine/" + capture.id, title: capture.name, capture,
    category: "Engine captures", group: context(capture.variants.observed),
  }));
  const examples = [...boardCases, ...allCases].map(example => ({
    id: example.id, example, title: example.title, group: example.group,
    category: example.kind === "Players" ? "Figures" : example.kind === "Entries" ? "Entries" :
      example.kind === "Effects" && example.effects ? "Effect styles" : example.group,
  }));
  return [...captured, ...examples];
}

function context(pair?: Pair) {
  const codes = pair?.after.events.map(event => event.c) ?? [];
  if (codes.includes("effect.damage.fixed_set")) return "Area damage";
  if (codes.includes("effect.damage")) return "Direct damage";
  if (codes.includes("permanent.exile")) return "Exile & life";
  if (codes.includes("permanent.destroyed")) return "Destruction";
  return "Resolution";
}

export function resolveScene(catalog: Catalog, scene: Scene, variant: string): Pair {
  if (scene.capture) {
    const pair = scene.capture.variants[variant];
    if (!pair || [pair.before, pair.after].some(view => view.principal !== "spectator" ||
      view.decision !== null || view.events.some(event => event.pub !== true)) ||
      !consecutiveMotion({scope: scene.id, view: pair.before}, {scope: scene.id, view: pair.after})) {
      throw Error("This public replay is unavailable.");
    }
    return pair;
  }
  const example = scene.example!;
  const base = teachingTable(catalog.cards);
  const lookup = faceLookup(catalog.cards);
  const [before, after] = scene.id.startsWith("table/") ? boardFrames(example, base, lookup) :
    animationFrames(example, base, lookup);
  return {before, after};
}

// Rotate an already public table. Never request a pilot projection or add
// private cards, offers, or live input capabilities to a review.
export function cameraView(pair: Pair, seat: string): Pair {
  if (!seat) return pair;
  if (!/^[A-D]$/.test(seat)) throw Error("Unknown camera seat.");
  const rotate = (view: ProjectedView) => {
    const players = view.state.players;
    if (view.principal !== "spectator" || view.decision !== null || !players ||
        typeof players !== "object" || !Object.hasOwn(players, seat) ||
        Object.values(players).some(row => row && typeof row === "object" && ("hand" in row || "known_hand" in row))) {
      throw Error("Only public captures support changing the camera.");
    }
    return { ...view, principal: "pilot:" + seat };
  };
  return {before: rotate(pair.before), after: rotate(pair.after)};
}

export function publicSummary(pair: Pair) {
  const recent = recentPublicEvents({scope: "", view: pair.before}, {scope: "", view: pair.after});
  const lines = recent.filter(event => typeof event.s === "string" && event.c !== "priority.pass" &&
    event.c !== "stack.resolve" && event.c !== "state.creatures_died").map(event => String(event.s));
  return [...new Set(lines)].map(line => {
    const count = lines.filter(item => item === line).length;
    return count > 1 ? line + " (×" + count + ")" : line;
  });
}

export function sceneId(scene: Scene, variant: string) {
  return scene.capture ? scene.id + "/" + variant : scene.id;
}
