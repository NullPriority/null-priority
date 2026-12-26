import { fetchAudioBytes } from "./fetchAudioBytes.ts";
import { stepSeededLcg } from "../../seededRng.ts";

// One local mono recording, packed without inter-clip silence. The cue
// offsets are in 32 kHz source frames, independent of the device rate.
// Derivation and CC0 source credits are in public/foley-notice.txt.
const regions = {
  slide: [0, 10880],
  turn: [10880, 11520],
  table: [22400, 10880],
  hide: [33280, 16000],
  fracture: [49280, 16640],
  seal: [65920, 9600],
  leather: [75520, 9600],
  tension: [85120, 15040],
  rift: [100160, 19840],
  tear: [120000, 16640],
  ember: [136640, 15360],
  shard: [152000, 15680],
  spark: [167680, 5120],
  vault: [172800, 22720],
  current: [195520, 17600],
  cinder: [213120, 20800],
  iron: [233920, 20160],
  fold: [254080, 23040],
  wake: [277120, 19520],
  thunder: [296640, 24320],
  burn: [320960, 21760],
  crystal: [342720, 26880],
  script: [369600, 25920],
  retire: [395520, 24640],
  crag: [420160, 18880],
  dust: [439040, 28160],
  flame: [467200, 23040],
} as const;
export type Surface = keyof typeof regions;
const clips = new Map<Surface, AudioBuffer>();
const fallback = new Map<Surface, AudioBuffer>();
let warming: Promise<void> | undefined;

// Decode off the input path. No sound is queued while a download is in
// progress, so a late response can never play a missed action.
export function warmMaterials(ctx: BaseAudioContext, url = new URL("./surfaces.wav", import.meta.url)) {
  if (warming) return warming;
  warming = fetchAudioBytes(url, "Table sounds unavailable", { credentials: "omit" }).then(async bytes => {
    const audio = await ctx.decodeAudioData(bytes);
    if (audio.numberOfChannels !== 1 || Math.abs(audio.duration - 15.32) > .002) throw Error("Incomplete table sounds");
    const ratio = audio.sampleRate / 32000;
    const ready = new Map<Surface, AudioBuffer>();
    for (const name of Object.keys(regions) as Surface[]) {
      const [start, length] = regions[name];
      const clip = ctx.createBuffer(1, Math.round(length * ratio), audio.sampleRate);
      audio.copyFromChannel(clip.getChannelData(0), 0, Math.round(start * ratio));
      ready.set(name, clip);
    }
    ready.forEach((clip, name) => clips.set(name, clip));
    fallback.clear();
  }).catch(() => {
    // The next audio session can retry. Do not retry on every interaction.
    warming = undefined;
  });
  return warming;
}

// A quiet, non-tonal contact is available even on the first gesture with
// a cold cache or if a browser blocks the optional sound file.
export function foley(ctx: BaseAudioContext, body: Surface) {
  const cached = clips.get(body) ?? fallback.get(body);
  if (cached) return cached;
  const [offset, length] = regions[body];
  const buffer = ctx.createBuffer(1, length, 32000);
  const data = buffer.getChannelData(0);
  let state = 32569 + offset, low = 0, mid = 0;
  const heavy = body === "vault" || body === "hide" || body === "table";
  const drag = body === "turn" || body === "slide" || body === "tension";
  const end = Math.floor(length * .72);
  for (let i = 0; i < length; i++) {
    state = stepSeededLcg(state);
    const x = i / length;
    mid += (state / 2147483648 - mid) * (heavy ? .096 : .52);
    low += (mid - low) * (heavy ? .016 : .063);
    const edge = i >= end ? Math.exp(-(i - end) / 380) : 0;
    const envelope = Math.exp(-i / (heavy ? 1210 : 610))
      + (drag ? .14 * Math.sin(x * Math.PI) ** 2 + .53 * edge : 0);
    data[i] = (mid - low) * envelope * (heavy ? 2.3 : .47) * Math.min(1, i / 24, (length - i) / 96);
  }
  fallback.set(body, buffer);
  return buffer;
}
