import type { Cue } from "./effects";

// Only an already validated, budgeted cue can wait here. A renderer event
// supplies its clock, never an effect, identity, position or game action.
export function contactQueue(field: HTMLElement | null, play: (cue: Cue) => void) {
  type Pending = { cue: Cue; probe?: number; timer?: ReturnType<typeof setTimeout> };
  const pending = new Set<Pending>();
  const active = new Set<string>();
  function remove(item: Pending) {
    clearTimeout(item.timer);
    if (item.probe != null) owner?.cancelAnimationFrame(item.probe);
    pending.delete(item);
  }
  function release(key: string, cancel = false) {
    for (const item of pending) {
      if (item.cue.contact !== key) continue;
      remove(item);
      if (!cancel) play({ ...item.cue, delay: item.cue.bus === "voices" ? 49 : 0 });
    }
  }
  const owner = field?.ownerDocument?.defaultView;
  const paints = new Map<string, number>();
  function landed(event: Event) {
    const key = "drop:" + (event as CustomEvent<string>).detail;
    if (!owner || !field || paints.has(key)) return;
    const waiting = [...pending].filter(item => item.cue.contact === key);
    if (!waiting.length) return;
    // The slab reports contact inside useFrame, before the renderer submits
    // that frame. Let the browser present it first. Never block on the GPU.
    for (const item of waiting) {
      clearTimeout(item.timer);
      if (item.probe != null) owner?.cancelAnimationFrame(item.probe);
      item.probe = undefined;
      item.timer = setTimeout(() => remove(item), 600);
    }
    paints.set(key, owner.requestAnimationFrame(() => {
      paints.delete(key);
      for (const item of waiting) if (pending.has(item)) {
        remove(item);
        if (!owner.document.hidden) play({ ...item.cue, delay: 0 });
      }
    }));
  }
  function struck(event: Event) {
    release("strike:" + (event as CustomEvent).detail.key);
  }
  function changed(event: Event) {
    const { key, phase } = (event as CustomEvent).detail;
    const id = "effect:" + key;
    if (phase === "start") active.add(id);
    else {
      active.delete(id);
      release(id, phase !== "impact");
    }
  }
  field?.addEventListener("meridian-touchdown", landed);
  field?.addEventListener("meridian-impact-sparks", struck, true);
  field?.addEventListener("meridian-resolution-marker", changed, true);

  function clear(bus?: Cue["bus"]) {
    for (const item of pending) if (!bus || item.cue.bus === bus) remove(item);
    if (!bus || bus === "cards") {
      for (const frame of paints.values()) owner?.cancelAnimationFrame(frame);
      paints.clear();
    }
  }

  return {
    clear,
    send(cue: Cue) {
      const key = cue.contact;
      if (!field || !key) return play(cue);
      // A custom face can finish loading after this cue was enqueued.
      // Check again at nominal contact before taking the static fallback.
      if (key.startsWith("drop:")) {
        const selector = '[data-landing-destination="' + CSS.escape(key.slice(5)) + '"]';
        const item: Pending = { cue };
        let claimed = Boolean(field.querySelector(selector));
        pending.add(item);
        // An unanimated placement is visible on the next paint. Do not
        // simulate the entire flight delay when there is no flight to wait for.
        if (!claimed && owner && cue.bus === "cards" && cue.action === "land") {
          item.probe = owner.requestAnimationFrame(() => {
            item.probe = undefined;
            if (!pending.has(item)) return;
            claimed = Boolean(field.querySelector(selector));
            if (!claimed && !field.querySelector("[data-waiting-land]")) {
              remove(item);
              if (!owner.document.hidden) play({ ...cue, delay: 0 });
            }
          });
        }
        item.timer = setTimeout(() => {
          if (!claimed && !field.querySelector(selector) && !field.querySelector("[data-waiting-land]")) {
            remove(item);
            play({ ...cue, delay: 0 });
          } else item.timer = setTimeout(() => remove(item), 6400);
        }, cue.delay);
        return;
      }
      if (key.startsWith("strike:") && !field.querySelector('[data-contact-mode="flight"][data-combat-cue="' + CSS.escape(key.slice(7)) + '"]')) {
        return play({ ...cue, delay: cue.bus === "voices" ? 49 : 0 });
      }
      // The R3F tree can commit after the UI. Wait until nominal contact
      // before concluding that no scene claimed this particular effect.
      const item: Pending = { cue };
      pending.add(item);
      const expire = () => remove(item);
      item.timer = key.startsWith("effect:") ? setTimeout(() => {
        if (!active.has(key)) release(key);
        // The scene owns the clock after pickup, including cold frames.
        // Its cancel marker clears stale audio before this fallback.
        else item.timer = setTimeout(expire, 6500);
      }, cue.delay) : setTimeout(expire, 2200);
    },
    dispose() {
      clear();
      active.clear();
      field?.removeEventListener("meridian-touchdown", landed);
      field?.removeEventListener("meridian-impact-sparks", struck, true);
      field?.removeEventListener("meridian-resolution-marker", changed, true);
    },
  };
}
