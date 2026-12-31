import { createContext, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import type { GameLifecycle } from "../api";
import type { ProjectedView } from "../protocol";
import { reducedMotionQuery } from "../reducedMotion";
import { finalStrike, finishCursor } from "./motion/finalCombat";

type Phase = "strike" | "impact" | "defeat" | "celebrate" | "done";
type Finale = NonNullable<ReturnType<typeof finalStrike>> & { phase: Phase; skip: () => void };
export const FinalCombat = createContext<Finale | undefined>(undefined);

export function useFinalCombat(host: RefObject<HTMLElement | null>, scope: string, view: ProjectedView | null,
  game: GameLifecycle | null, enabled: boolean) {
  const prior = useRef<ReturnType<typeof finishCursor>>(undefined);
  const [step, setStep] = useState<{ id: string; phase: Phase }>();
  const winner = game?.status === "complete" && !game.draw ? game.winner : null;
  const finale = useMemo(() => enabled && view && winner && !document.hidden && !reducedMotionQuery(window).matches
    ? finalStrike(prior.current, scope, view, winner) : undefined, [scope, view, enabled, winner]);
  useLayoutEffect(() => {
    prior.current = enabled && game?.status === "active" && view ? finishCursor(scope, view) : undefined;
  }, [scope, view, enabled, game?.status]);
  const phase = step && step.id === finale?.id ? step.phase : "strike";
  const live = phase !== "done" && finale;
  useLayoutEffect(() => {
    if (!live) return;
    const root = host.current;
    const owner = root?.ownerDocument.defaultView;
    const advance = (phase: Phase) => setStep({ id: live.id, phase });
    const finish = () => advance("done");
    // Only wait for flights the renderer actually launched. An unavailable
    // scene, an off-page attacker or an amount-only table goes straight on.
    const waiting = new Set(live.keys.filter(key => root?.querySelector(
      '[data-contact-mode="flight"][data-combat-cue="' + CSS.escape(key) + '"]')));
    if (!root || !owner || !waiting.size) { finish(); return; }
    const reduced = reducedMotionQuery(owner);
    const timers: number[] = [];
    const fallback = owner.setTimeout(finish, 3400);
    // A canceled flight releases its damage readout without a same-frame
    // impact event. Settle the result promptly when its final flight aborts.
    const readout = (event: Event) => {
      const key = (event as CustomEvent<string>).detail;
      owner.queueMicrotask(() => { if (waiting.delete(key) && !waiting.size) finish(); });
    };
    const impact = (event: Event) => {
      const key = (event as CustomEvent).detail?.key;
      if (!waiting.delete(key) || waiting.size) return;
      owner.clearTimeout(fallback);
      advance("impact");
      // Start the poses from the contact frame, allowing the recoil to peak.
      timers.push(owner.setTimeout(() => advance("defeat"), 310),
        owner.setTimeout(() => advance("celebrate"), 720), owner.setTimeout(finish, 2270));
    };
    root.addEventListener("meridian-combat-readout", readout, true);
    root.addEventListener("meridian-impact-sparks", impact, true);
    root.addEventListener("webglcontextlost", finish, true);
    owner.document.addEventListener("visibilitychange", finish);
    owner.addEventListener("resize", finish);
    reduced.addEventListener("change", finish);
    return () => {
      waiting.clear();
      owner.clearTimeout(fallback);
      for (const timer of timers) owner.clearTimeout(timer);
      root.removeEventListener("meridian-combat-readout", readout, true);
      root.removeEventListener("meridian-impact-sparks", impact, true);
      root.removeEventListener("webglcontextlost", finish, true);
      owner.document.removeEventListener("visibilitychange", finish);
      owner.removeEventListener("resize", finish);
      reduced.removeEventListener("change", finish);
    };
  }, [host, live]);
  return live ? { ...live, phase, skip: () => setStep({ id: live.id, phase: "done" }) } : undefined;
}
