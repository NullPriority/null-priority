import { acquireAudio, releaseAudio, output } from "./output.ts";
import { audible, getMix, subscribeMix } from "./mix.ts";
import { take, warmTakes } from "./takeBank.ts";
import type { Take } from "./takes.ts";

// Menus, the lobby and the result screen outlive the 3D renderer. The
// listener is owned by the signed-in application and never sends input.
type InterfaceKey = Extract<Take, "seat" | "ready" | "select" | "accept" | "back" | "invalid" | "turn" |
  "stop" | "chat" | "shuffle" | "reorder" | "victory" | "defeat" | "deal">;
let notify: ((key: InterfaceKey) => void) | undefined;
export function interfaceSound(key: InterfaceKey) { notify?.(key); }

export function listenForControls() {
  let context: AudioContext | undefined;
  const playing = new Set<AudioBufferSourceNode>();
  let last = -Infinity;
  let allowed = false;
  const enabled = () => audible(getMix()) && getMix().cards > 0;
  function open() {
    if (!allowed || !enabled()) return;
    try {
      if (!context) {
        context = acquireAudio();
        void warmTakes(context);
      }
      if (context.state === "suspended") void context.resume().catch(() => {});
    } catch { /* Silent when Web Audio is unavailable. */ }
  }
  function play(key: InterfaceKey) {
    if (!enabled() || !allowed) return;
    const now = performance.now();
    const result = key === "victory" || key === "defeat";
    if (!result && key !== "turn" && now - last < 86) return;
    const clip = take(key);
    if (!clip || context?.state !== "running") return;
    last = now;
    const source = context.createBufferSource(), gain = context.createGain();
    source.buffer = clip;
    const mix = getMix();
    const scale = result ? .72 : key === "turn" ? .82 : key === "chat" ? .5 : .31;
    gain.gain.value = scale * ((mix.master * mix.cards) / 10000) ** 1.35;
    source.connect(gain).connect(output(context));
    source.start();
    playing.add(source);
    source.onended = () => { playing.delete(source); gain.disconnect(); };
  }
  function control(event: Event) {
    if (!event.isTrusted || !(event.target instanceof Element)) return;
    if (!allowed || context?.state !== "running") { allowed = true; open(); }
    if (event.type !== "click") return;
    const node = event.target.closest("button, summary, [role=button]");
    if (!node || node.matches(":disabled") || node.closest("[data-fan-entry], [data-card-ref], [data-zone-well]")) return;
    if (node.matches('[aria-disabled="true"]')) play("invalid");
    else if (node.matches("[data-priority-stops], [data-turn-pass], [data-testid=turn-action-stops]")) play("stop");
    else if (node.matches('[data-testid=submit-choice], [type="submit"]')) play("accept");
    else if (node.matches('[aria-expanded=true], [data-testid*="cancel"], [data-testid*="close"]')) play("back");
    else if (!node.matches('[data-testid^="action-"]')) play("select");
  }
  function close() {
    for (const s of playing) s.stop();
    playing.clear();
    if (context) releaseAudio(context);
    context = undefined;
  }
  const off = subscribeMix(() => { if (!enabled()) close(); else open(); });
  notify = play;
  const events = ["pointerdown", "keydown", "click"] as const;
  for (const event of events) window.addEventListener(event, control, true);
  window.addEventListener("pagehide", close);
  return () => {
    if (notify === play) notify = undefined;
    off();
    close();
    for (const event of events) window.removeEventListener(event, control, true);
    window.removeEventListener("pagehide", close);
  };
}
