export const labels = {
  music: "Music",
  ambience: "Ambience",
  voices: "Characters",
  spells: "Spell FX",
  combat: "Combat",
  cards: "Card FX",
};
export type Channel = keyof typeof labels;
export const channels = Object.keys(labels) as Channel[];
export type Mix = Record<Channel | "master", number> & { muted: boolean };
export const defaults: Mix = {
  master: 60, music: 52, ambience: 46, voices: 75, spells: 80, combat: 80, cards: 66, muted: false,
};
const key = "np:meridian-audio:v1";

function read(): Mix {
  const clean = { ...defaults };
  try {
    const input = JSON.parse(localStorage.getItem(key) ?? "{}");
    for (const k of ["master", ...channels] as const) {
      const n = input?.[k];
      if (Number.isFinite(n)) clean[k] = Math.max(0, Math.min(100, Math.round(n)));
    }
    clean.muted = input?.muted === true;
  } catch { /* In-memory controls work in storage-restricted tabs. */ }
  return clean;
}

const listeners = new Set<() => void>();
let mix: Mix;
export const getMix = () => mix ??= read();
function broadcast() { for (const update of listeners) update(); }
function sync(event: StorageEvent) {
  if (event.key === null || event.key === key) {
    mix = read();
    broadcast();
  }
}
export function subscribeMix(update: () => void) {
  if (!listeners.size) window.addEventListener("storage", sync);
  listeners.add(update);
  return () => {
    listeners.delete(update);
    if (!listeners.size) {
      window.removeEventListener("storage", sync);
      mix = read();
    }
  };
}
export function setMix(patch: Partial<Mix>) {
  mix = { ...getMix(), ...patch };
  try { localStorage.setItem(key, JSON.stringify(mix)); } catch { /* session only */ }
  broadcast();
}
export function audible(m: Mix) {
  return !m.muted && m.master > 0 && channels.some(c => m[c] > 0);
}

// A preview stays in the mounted tab. It never enters the emote feed.
export type Preview = Exclude<Channel, "music" | "ambience">;
let audition: ((channel: Preview) => void) | undefined;
export function onPreview(play: (channel: Preview) => void) {
  audition = play;
  return () => { if (audition === play) audition = undefined; };
}
export function preview(channel: Preview) { audition?.(channel); }
