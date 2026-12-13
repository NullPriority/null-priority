import { takes, type Take } from "./takes.ts";

// One same-origin recording. Decoding is asynchronous. No late cue is ever
// replayed when the bank arrives. The scene uses the material fallback.
const clips = new Map<Take, AudioBuffer>();
let pending: Promise<void> | undefined;
export function warmTakes(ctx: BaseAudioContext) {
  return pending ??= (async () => {
    const response = await fetch(new URL("./takes.wav", import.meta.url));
    if (!response.ok) throw new Error("Sound bank unavailable");
    const bank = await ctx.decodeAudioData(await response.arrayBuffer());
    const frames = (n: number) => Math.round(n * bank.sampleRate / 32000);
    const source = bank.getChannelData(0);
    const decoded = new Map<Take, AudioBuffer>();
    for (const key of Object.keys(takes) as Take[]) {
      const [start, length] = takes[key];
      if (frames(start + length) > source.length) throw new Error("Incomplete sound bank");
      const clip = ctx.createBuffer(1, frames(length), bank.sampleRate);
      clip.getChannelData(0).set(source.subarray(frames(start), frames(start) + clip.length));
      decoded.set(key, clip);
    }
    for (const [key, buffer] of decoded) clips.set(key, buffer);
  })().catch(() => { pending = undefined; });
}

export function take(key: Take) { return clips.get(key); }
export function leadIn(key: Take) { return takes[key][2] / 1000; }
