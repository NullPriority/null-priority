import type { Cue } from "../audio/effects";

export type PreviewSound = Cue | {bus: "cards" | "combat"; sample: "mana" | "ability" | "block"};

// Preview controls only observe the isolated table mounted by Administration.
// No document or window listener can address an active match.
const listeners = new WeakMap<Element, (sounds: PreviewSound[]) => void>();
export function observePreview(stage: Element, report: (sounds: PreviewSound[]) => void) {
  listeners.set(stage, report);
  return () => { listeners.delete(stage); };
}

export function previewListener(element: Element | null) {
  const stage = element?.closest("[data-animation-stage]");
  return stage ? listeners.get(stage) : undefined;
}
