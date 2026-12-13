// One clock and one ceiling per tab. A lobby, tutorial and battle may be
// mounted together, and the result cue outlives the battle renderer.
let active: AudioContext | undefined;
let users = 0;
const outputs = new WeakMap<BaseAudioContext, { input: GainNode; ceiling: WaveShaperNode }>();
export function output(ctx: BaseAudioContext) {
  const ready = outputs.get(ctx);
  if (ready) return ready.input;
  const input = ctx.createGain();
  const bus = ctx.createWaveShaper();
  // Preserve quiet transients. Gently round only the top of the summed
  // signal. There is no compensating gain after this last stage.
  bus.curve = Float32Array.from({ length: 4097 }, (_, i) => {
    const sample = i / 2048 - 1, x = Math.abs(sample);
    return x <= .26 ? sample : Math.sign(sample) * (.26 + .10 * Math.tanh((x - .26) / .10));
  });
  bus.oversample = "2x";
  input.connect(bus).connect(ctx.destination);
  outputs.set(ctx, { input, ceiling: bus });
  return input;
}

export function acquireAudio() {
  active ??= new AudioContext({ latencyHint: "interactive" });
  users++;
  return active;
}

export function releaseAudio(ctx: AudioContext) {
  if (ctx !== active || --users > 0) return;
  active = undefined;
  if (ctx.state !== "closed") void ctx.close().catch(() => {});
}

// Let the narrator speak over a quieter table. Never raise a fader the
// player lowered. Gain automation here only attenuates the combined bed.
export function speakOverTable(ctx: BaseAudioContext, speaking: boolean, at = ctx.currentTime) {
  const bed = output(ctx);
  bed.gain.setTargetAtTime(speaking ? .46 : 1, at, speaking ? .027 : .21);
  return outputs.get(ctx)!.ceiling;
}

// Preserve HTML media playback if Web Audio is unavailable or still locked.
export function connectNarration(element: HTMLAudioElement) {
  if (active?.state !== "running") return;
  const ctx = acquireAudio();
  try {
    output(ctx);
    const source = ctx.createMediaElementSource(element);
    source.connect(outputs.get(ctx)!.ceiling);
    const lower = () => { speakOverTable(ctx, true); };
    const restore = () => { speakOverTable(ctx, false); };
    element.addEventListener("playing", lower);
    element.addEventListener("pause", restore);
    element.addEventListener("error", restore);
    element.addEventListener("ended", restore);
    return () => {
      element.removeEventListener("playing", lower);
      element.removeEventListener("pause", restore);
      element.removeEventListener("error", restore);
      element.removeEventListener("ended", restore);
      restore();
      source.disconnect();
      releaseAudio(ctx);
    };
  } catch { releaseAudio(ctx); }
}
