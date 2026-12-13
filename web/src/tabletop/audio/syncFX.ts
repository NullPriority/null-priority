import type { Cue } from "./effects";

// Only an already validated, budgeted cue can wait here. A renderer event
// supplies its clock, never an effect, identity, position or game action.
export function contactQueue(field: HTMLElement | null, play: (cue: Cue) => void) {
  type Pending = { cue: Cue; timer?: ReturnType<typeof setTimeout> };
  const pending = new Set<Pending>();
  const active = new Set<string>();
  function remove(item: Pending) {
    clearTimeout(item.timer);
    pending.delete(item);
  }
  function release(key: string, cancel = false) {
    for (const item of pending) {
      if (item.cue.contact !== key) continue;
      remove(item);
      if (!cancel) play({ ...item.cue, delay: item.cue.bus === "voices" ? 49 : 0 });
    }
  }
  function landed(event: Event) {
    release("drop:" + (event as CustomEvent<string>).detail);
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
  }

  return {
    clear,
    send(cue: Cue) {
      const key = cue.contact;
      if (!field || !key) return play(cue);
      // Zone and combat flights are installed in layout effects. If a
      // renderer falls back to static cards, use its ordinary arrival clock.
      if (key.startsWith("drop:") && !field.querySelector('[data-landing-destination="' + CSS.escape(key.slice(5)) + '"]')) {
        return play(cue);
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
        else item.timer = setTimeout(expire, 1800);
      }, cue.delay) : setTimeout(expire, key.startsWith("drop:") && field.querySelector("[data-waiting-land]") ? 6400 : 2200);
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
