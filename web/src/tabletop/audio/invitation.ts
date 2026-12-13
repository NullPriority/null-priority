import type { PlayerInvitation } from "../../api";
import { audible, getMix, subscribeMix } from "./mix.ts";

// The presence response contains only invitations addressed to this guest.
// Treat the first successful poll (also after a disconnect) as a baseline.
// Missing rows can return, so keep their IDs until their original expiry.
export function invitationArrivals() {
  const seen = new Map<string, number>();
  let ready = false;
  return {
    reset() { ready = false; },
    update(inbox: readonly PlayerInvitation[], available: boolean, now: number) {
      let fresh = false;
      for (const [id, expiry] of seen) if (expiry <= now) seen.delete(id);
      for (const row of inbox) {
        const expiry = Date.parse(row.expires_at);
        if (!row.id || !(expiry > now) || (row.kind !== "seat" && row.kind !== "watch")) continue;
        if (!seen.has(row.id)) fresh = true;
        seen.set(row.id, expiry);
      }
      const notify = ready && available && fresh;
      ready = available;
      return notify;
    },
  };
}

// Two soft electric tines, rising from B to G sharp over a low E.
export function playInvitation(ctx: BaseAudioContext, master: number) {
  const at = ctx.currentTime + .009;
  if (master <= 0) return;
  const level = (master / 100) ** 1.35;
  const tine = (offset: number, hz: number, seconds: number, strength: number) => {
    const start = at + offset;
    for (const [ratio, amplitude, duration] of [[1, 1, 1], [2.002, .23, .54], [5.01, .13, .18]]) {
      const tone = ctx.createOscillator(), envelope = ctx.createGain();
      const end = start + seconds * duration;
      tone.frequency.value = hz * ratio;
      envelope.gain.setValueAtTime(0, start);
      envelope.gain.linearRampToValueAtTime(level * strength * amplitude, start + .006);
      envelope.gain.exponentialRampToValueAtTime(level * strength * amplitude * .009, end - .012);
      envelope.gain.linearRampToValueAtTime(0, end);
      tone.connect(envelope).connect(ctx.destination);
      tone.start(start);
      tone.stop(end);
    }
  };
  tine(0, 329.63, .54, .065);
  tine(.012, 493.88, .52, .107);
  tine(.154, 830.61, .61, .082);
}

export function invitationChime() {
  const arrivals = invitationArrivals();
  let context: AudioContext | undefined;
  let timer: number | undefined;
  let interacted = false;
  function activate(event: Event) {
    if (!event.isTrusted || (event instanceof KeyboardEvent && (event.repeat || event.altKey || event.ctrlKey || event.metaKey))) return;
    interacted = true;
  }
  function stop() {
    window.clearTimeout(timer);
    if (context && context.state !== "closed") void context.close().catch(() => {});
    context = undefined;
  }
  function reset() {
    arrivals.reset();
    stop();
  }
  const permitted = () => document.visibilityState === "visible" && document.hasFocus()
    && interacted && audible(getMix());

  return {
    reset,
    listen() {
      const unsubscribe = subscribeMix(stop);
      window.addEventListener("click", activate, true);
      window.addEventListener("keydown", activate, true);
      document.addEventListener("visibilitychange", reset);
      window.addEventListener("blur", reset);
      return () => {
        reset();
        unsubscribe();
        window.removeEventListener("click", activate, true);
        window.removeEventListener("keydown", activate, true);
        document.removeEventListener("visibilitychange", reset);
        window.removeEventListener("blur", reset);
      };
    },
    receive(inbox: PlayerInvitation[], available: boolean, now: number) {
      // Observe even silent arrivals. They must not queue for a future click.
      if (!arrivals.update(inbox, available, now) || context || !permitted()) return;
      try {
        const ctx = context = new AudioContext();
        // A blocked resume may never settle. Retire it before a later gesture.
        timer = window.setTimeout(stop, 950);
        void ctx.resume().then(() => {
          if (context === ctx && ctx.state === "running" && permitted() && Date.now() - now < 160) {
            playInvitation(ctx, getMix().master);
          }
        }).catch(() => { if (context === ctx) stop(); });
      } catch {
        stop();
      }
    },
  };
}
