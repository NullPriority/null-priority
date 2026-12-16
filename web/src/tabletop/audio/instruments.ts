import { output } from "./output.ts";
import { take, leadIn } from "./takeBank.ts";
import type { Take } from "./takes.ts";
import { foley, type Surface } from "./foley.ts";
import { channels, type Channel, type Mix } from "./mix.ts";

export function dice(seed: number) {
  let x = seed || 1;
  return () => {
    x ^= x << 13;
    x ^= x >>> 17;
    x ^= x << 5;
    return (x >>> 0) / 4294967296;
  };
}
export const pitch = (midi: number) => 440 * 2 ** ((midi - 69) / 12);

// The immutable Fourier coefficients are shared by the score. The three
// existing game effect waves are unchanged and stay on their own buses.
const partials = {
  brass: [1, .47, .45, .21, .12, .08, .05, .03],
  pipe: [1, .12, .05, .017],
  glass: [1, .05, .014, .16, 0, .04],
  horn: [.78, 1, .62, .32, .34, .16, .09, .12, .047, .029, .018],
  bore: [1, .12, .74, .18, .23, .17, .29, .057, .11, .097, .028],
  cane: [.53, 1, .72, .55, .24, .31, .144, .17, .085, .074, .062, .042, .02],
  flute: [1, .42, .092, .053, .12, .052, .031, .014],
  sub: [1, .38, .19, .094, .064, .023],
  cloud: [1, .22, .36, .09, .07, .12, .034, .09, .05],
  frost: [1, .056, .17, .18, .09, .046, .023, .14, .048],
  ember: [1, .65, .18, .35, .12, .14, .049, .13, .015, .08, .052, .051],
};
type Bow = "lower" | "upper";
export type Tone = keyof typeof partials | Bow | "sine" | "triangle";

// Spread the upper harmonics of a bowed section over nearby frequencies.
// The player at the centre holds pitch. Others drift slightly either side.
// One periodic wave per register, with no per-sample JS or extra oscillators.
const resolution = 96;
function sectionWave(ctx: BaseAudioContext, tone: Bow) {
  const upper = tone === "upper", r = dice(upper ? 92351 : 74462);
  const sin = new Float32Array(2048), cos = new Float32Array(2048);
  for (let n = 1; n <= 20; n++) {
    const body = upper ? 1 + .57 * Math.cos(n * 1.97) : 1 - .59 * Math.cos(n * 1.41);
    const level = body / n ** (upper ? .79 : .92);
    const width = Math.ceil(n * .74);
    for (let k = -width; k <= width; k++) {
      const phase = r() * 2 * Math.PI;
      const amplitude = level * (k === 0 ? .85 : .57 / Math.sqrt(2 * width));
      const index = n * resolution + k;
      cos[index] = Math.cos(phase) * amplitude;
      sin[index] = Math.sin(phase) * amplitude;
    }
  }
  return ctx.createPeriodicWave(cos, sin);
}

// Ratio to the fundamental, amplitude, and decay constant in seconds.
// Membrane and rim modes die away independently after a mallet strike.
type Mode = [number, number, number];
// Closely spaced, short-lived resonances give a drum its mallet attack.
// This buffer is shared across the different skin pitches.
function mallet(): Mode[] {
  const random = dice(55192);
  return Array.from({ length: 72 }, (_, i) => [
    (358 + (i + random()) ** 1.27 * 22) / pitch(60),
    .093 + .048 * random(),
    .014 + .037 * random(),
  ]);
}
const modes = {
  mallet: mallet(),
  frame: [[1, .82, .39], [1.56, .42, .32], [2.13, .27, .18], [2.32, .14, .16],
    [2.93, .23, .084], [3.63, .17, .091], [4.21, .11, .068], [5.12, .12, .052],
    [7.06, .082, .026], [9.18, .12, .021], [11.37, .083, .017], [17.6, .047, .013]],
  hide: [[1, .7, .15], [1.61, .32, .106], [2.05, .31, .076], [2.69, .33, .057],
    [3.7, .22, .061], [4.13, .13, .033], [5.61, .094, .026], [8.31, .086, .024],
    [11.76, .072, .012], [14.32, .048, .013]],
  wood: [[1, .69, .098], [1.51, .23, .049], [2.34, .34, .032], [3.42, .2, .039],
    [4.31, .33, .022], [6.48, .13, .014], [8.97, .098, .012], [12.13, .12, .009]],
  gong: [[1, .56, 1.31], [1.013, .38, 1.08], [1.498, .23, .92], [2.06, .26, .52],
    [2.931, .11, .44], [3.24, .06, .36], [4.082, .11, .13], [5.13, .072, .12]],
  bell: [[1, .68, 1.78], [1.004, .25, 1.36], [2.001, .23, .84], [2.998, .11, .49],
    [4.24, .19, .39], [5.37, .091, .27], [6.65, .08, .19], [8.81, .06, .11]],
  glass: [[1, .67, 1.12], [1.012, .29, .93], [2.009, .31, .67], [3.003, .17, .38],
    [4.002, .15, .24], [6.031, .086, .17], [8.018, .072, .13]],
  harp: [[1, .65, 1.03], [2.001, .46, .54], [3.002, .41, .42], [4.004, .13, .32],
    [5.006, .13, .22], [6.008, .097, .12], [7.011, .14, .086], [9.018, .042, .042]],
  lute: [[1, .72, .39], [2.002, .39, .32], [3.001, .26, .25], [4.009, .067, .12],
    [5.002, .21, .17], [6.021, .12, .12], [8.031, .094, .068], [12.09, .08, .043]],
  koto: [[1, .63, .72], [1.008, .21, .49], [2.014, .57, .39], [3.019, .32, .33],
    [4.06, .16, .24], [5.083, .13, .16], [8.37, .17, .041], [12.49, .071, .028]],
  dulcimer: [[1, .6, .89], [1.005, .27, .68], [2.004, .38, .54], [2.009, .19, .31],
    [3.008, .3, .21], [4.039, .13, .11], [6.04, .14, .085], [8.07, .083, .037]],
} satisfies Record<string, Mode[]>;
export type Key = keyof typeof modes;


function sample(ctx: BaseAudioContext, partials: Mode[], root: number, duration: number) {
  const rate = 24000;
  const buffer = ctx.createBuffer(1, rate * duration, rate);
  const data = buffer.getChannelData(0);
  for (const [ratio, level, decay] of partials) {
    const angle = 2 * Math.PI * ratio * root / rate;
    const damping = Math.exp(-1 / (rate * decay));
    const pole = 2 * damping * Math.cos(angle);
    const feedback = damping * damping;
    // Damped sinusoidal resonator with no per-frame trigonometry.
    const phase = (ratio - 1) * 1.03;
    let previous = level * Math.sin(phase - angle), current = level * Math.sin(phase);
    const length = Math.min(data.length, rate * decay * 8);
    for (let i = 0; i < length; i++) {
      const next = current * pole - previous * feedback;
      data[i] += current;
      previous = current;
      current = next;
    }
  }
  for (let i = data.length - 640; i < data.length; i++) data[i] *= (data.length - i) / 640;
  return buffer;
}

// These buffers contain no user data and have no connection to their
// original context. Cache at most eleven instruments (under 4 MB) across focus
// changes. The rack still owns and stops every scheduled source.
const keys = new Map<Key, AudioBuffer>();

let hall: AudioBuffer | undefined;
function makeHall(ctx: BaseAudioContext) {
  const random = dice(24526);
  const impulse = ctx.createBuffer(2, Math.floor(ctx.sampleRate * 2.37), ctx.sampleRate);
  for (let ch = 0; ch < 2; ch++) {
    const wave = impulse.getChannelData(ch);
    let previous = 0;
    for (let j = Math.floor(ctx.sampleRate * .034); j < wave.length; j++) {
      const d = 1 - j / wave.length;
      previous = previous * (.61 + .26 * (1 - d)) + random() - .5;
      wave[j] = previous * d * d * d;
    }
  }
  return impulse;
}

// Per-note pitch and filter movement for music. Modulation lives and dies
// with the carrier so a world change also clears scheduled future notes.
type Color = {
  bend?: number; drift?: number; cutoff?: number; settle?: number;
  sweep?: number; resonance?: number; glide?: number;
  open?: [delay: number, peak: number]; vibrato?: number;
  swell?: number;
};
type Source = AudioBufferSourceNode | OscillatorNode;
type Strip = { input: GainNode; fader: GainNode; score?: GainNode };
const epsilon = .00001;

export class Instruments {
  readonly ctx: BaseAudioContext;
  private readonly strips = new Map<Channel, Strip>();
  private readonly sources = new Map<Source, { channel: Channel; start: number; retiring?: boolean; group?: symbol }>();
  private readonly waves = new Map<string, PeriodicWave>();
  private readonly master: GainNode;
  private readonly noise: AudioBuffer;
  private readonly limiter: DynamicsCompressorNode;
  private readonly musicLevel: GainNode;

  constructor(ctx: BaseAudioContext, mix: Mix) {
    this.ctx = ctx;
    const out = this.master = ctx.createGain();
    this.musicLevel = ctx.createGain();
    this.musicLevel.connect(out);
    const limiter = this.limiter = ctx.createDynamicsCompressor();
    limiter.threshold.value = -11;
    limiter.ratio.value = 10;
    limiter.knee.value = 9;
    limiter.attack.value = .003;
    limiter.release.value = .19;
    // Keep the mix linear at normal levels. Soften only rare summed peaks
    // before the compressor and its automatic make-up gain.
    const guard = ctx.createWaveShaper();
    guard.curve = Float32Array.from({ length: 2049 }, (_, i) => {
      const x = i / 1024 - 1, a = Math.abs(x);
      return a <= .21 ? x : Math.sign(x) * (.21 + .14 * Math.tanh((a - .21) / .14));
    });
    out.connect(guard).connect(limiter).connect(output(ctx));
    const floor = ctx.createBiquadFilter(), presence = ctx.createBiquadFilter(), top = ctx.createBiquadFilter();
    floor.type = "highpass";
    floor.frequency.value = 43;
    floor.Q.value = -3;
    presence.type = "peaking";
    presence.frequency.value = 2940;
    presence.gain.value = -2.25;
    presence.Q.value = .93;
    top.type = "highshelf";
    top.frequency.value = 5920;
    top.gain.value = -3.2;
    floor.connect(presence).connect(top).connect(out);
    const random = dice(60553);
    this.noise = ctx.createBuffer(1, Math.ceil(ctx.sampleRate * .06), ctx.sampleRate);
    const data = this.noise.getChannelData(0);
    for (let i = 0; i < data.length; i++) data[i] = random() * 2 - 1;
    for (const channel of channels) {
      const input = ctx.createGain(), fader = ctx.createGain();
      input.connect(fader).connect(channel === "music" ? this.musicLevel : channel === "ambience" ? out : floor);
      const score = channel === "music" || channel === "ambience" ? ctx.createGain() : undefined;
      score?.connect(input);
      this.strips.set(channel, { input, fader, score });
      // Two diffuse stereo reflections before each fader. A muted bus also
      // silences its tails. No feedback loops survive a table change.
      if (channel === "cards" || channel === "ambience") continue;
      const music = channel === "music", voice = channel === "voices";
      let reflections: AudioNode = input;
      if (music) {
        // A diffuse stereo hall. The impulse comes from our own filtered noise.
        // Keep this on the music bus so muting it also cuts the room tail.
        const room = ctx.createConvolver(), wet = ctx.createGain();
        const highpass = ctx.createBiquadFilter();
        highpass.type = "highpass";
        highpass.frequency.value = 239;
        reflections = highpass;
        wet.gain.value = .79;
        if (hall?.sampleRate !== ctx.sampleRate) hall = makeHall(ctx);
        room.buffer = hall;
        input.connect(highpass).connect(room).connect(wet).connect(fader);
      }
      for (const side of [-1, 1]) {
        const delay = ctx.createDelay(), filter = ctx.createBiquadFilter();
        const amount = ctx.createGain(), pan = ctx.createStereoPanner();
        pan.pan.value = .7 * side;
        delay.delayTime.value = (side > 0 ? .069 : .113) * (music ? 1 : voice ? .34 : .48);
        filter.frequency.value = music ? 2590 : 1750;
        amount.gain.value = (music ? .129 : .094) * (side > 0 ? 1 : .66);
        reflections.connect(delay).connect(filter).connect(pan).connect(amount).connect(fader);
      }
    }
    this.update(mix, true);
  }

  // A mastered recording already has its own acoustic space. Feed the
  // user fader directly, leaving the event duck and master limiter intact.
  recordedMusicBus() {
    return this.strips.get("music")!.fader;
  }

  update(mix: Mix, initial = false) {
    const time = this.ctx.currentTime;
    const change = (gain: AudioParam, level: number) => {
      const value = (level / 100) ** 1.35;
      if (initial) gain.value = value;
      else {
        gain.cancelScheduledValues(time);
        gain.setTargetAtTime(value, time, .012);
      }
    };
    change(this.master.gain, mix.muted ? 0 : mix.master);
    for (const [channel, strip] of this.strips) change(strip.fader.gain, mix[channel]);
  }

  // Carve space for an impact, then ease back into the sustained chord. This
  // gain stage is separate from the listener's live music and master faders.
  breathe(at: number, depth: number, beat: number) {
    const level = this.musicLevel.gain;
    level.cancelScheduledValues(at);
    level.setValueAtTime(1, at);
    level.linearRampToValueAtTime(depth, at + .081);
    level.setValueAtTime(depth, at + beat * .39);
    level.linearRampToValueAtTime(1, at + beat * 1.39);
  }

  // Swap just the two score sends ahead of the shared room and user faders.
  // Release held tones in place so no future attack opens prematurely.
  crossfade(downbeat: number) {
    const now = this.ctx.currentTime;
    const start = Math.max(now, downbeat - .09);
    for (const channel of ["music", "ambience"] as const) {
      const strip = this.strips.get(channel)!;
      strip.score!.gain.setTargetAtTime(0, start, .145);
      const incoming = this.ctx.createGain();
      incoming.gain.value = 0;
      incoming.gain.setTargetAtTime(1, start, .119);
      incoming.connect(strip.input);
      strip.score = incoming;
    }
    for (const [source, item] of this.sources) {
      if (item.retiring || (item.channel !== "music" && item.channel !== "ambience")) continue;
      if (item.start >= downbeat - .001) {
        // In particular, never stack kicks from both maps on the new beat.
        source.stop(now);
        this.sources.delete(source);
      } else {
        item.retiring = true;
      }
    }
  }

  // No React state, animation clock or game RNG drives a sound. Every note
  // is scheduled on the audio clock, given a finite lifetime and then released.
  private play(source: Source, channel: Channel, start: number, duration: number, volume: number,
    pan: number, attack: number, hold: number, filter?: BiquadFilterNode, swell?: number, group?: symbol) {
    if (this.sources.size >= 176) return;
    const envelope = this.ctx.createGain(), position = this.ctx.createStereoPanner();
    const end = start + duration;
    const peak = start + Math.min(duration * .82, attack);
    const release = Math.min(peak + hold, end - .006);
    const gain = envelope.gain;
    // A buffer can begin on the sample just before the scheduled attack.
    // Keep that first sample silent even when the audio clock rounds down.
    gain.value = 0;
    gain.setValueAtTime(0, start);
    gain.linearRampToValueAtTime(volume, peak);
    if (swell && release > peak) {
      gain.linearRampToValueAtTime(volume * swell, peak + (release - peak) * .61);
    }
    if (release > peak) gain.linearRampToValueAtTime(volume * .85, release);
    gain.exponentialRampToValueAtTime(Math.max(epsilon, volume * .016), end - .003);
    gain.linearRampToValueAtTime(0, end);
    position.pan.value = Math.max(-.92, Math.min(.92, pan));
    const strip = this.strips.get(channel)!;
    if (filter) source.connect(filter);
    (filter ?? source).connect(envelope).connect(position);
    position.connect(strip.score ?? strip.input);
    this.sources.set(source, { channel, start, group });
    source.onended = () => {
      this.sources.delete(source);
      position.disconnect();
    };
    source.start(start);
    source.stop(end + .005);
  }

  note(channel: Channel, at: number, hz: number, seconds: number, level: number,
    pan = 0, tone: Tone = "sine", attack = .007, hold = 0, endHz = hz, color?: Color) {
    const source = this.ctx.createOscillator();
    if (tone === "sine" || tone === "triangle") source.type = tone;
    else {
      let wave = this.waves.get(tone);
      if (!wave) {
        if (tone === "upper" || tone === "lower") wave = sectionWave(this.ctx, tone);
        else {
          const harmonics = new Float32Array([0, ...partials[tone]]);
          wave = this.ctx.createPeriodicWave(new Float32Array(harmonics.length), harmonics);
        }
        this.waves.set(tone, wave);
      }
      source.setPeriodicWave(wave);
    }
    const division = tone === "upper" || tone === "lower" ? resolution : 1;
    source.frequency.setValueAtTime(hz / division, at);
    if (endHz !== hz) source.frequency.exponentialRampToValueAtTime(endHz / division, at + seconds * .75);
    if (!color) return this.play(source, channel, at, seconds, level, pan, attack, hold);
    const { bend = 0, drift = 0, cutoff, settle = cutoff, sweep = .2, resonance = 0, open, vibrato = 0 } = color;
    source.detune.setValueAtTime(bend, at);
    const glide = Math.min(color.glide ?? .081, seconds / 3);
    source.detune.linearRampToValueAtTime(0, at + glide);
    if (drift || vibrato) {
      // Slow oscillator wander, plus a delayed vibrato on held melody notes.
      // Finite automation keeps the modulation on the audio clock.
      const step = vibrato ? .043 : .16;
      for (let t = glide + step; t < seconds; t += step) {
        const wow = drift * Math.sin((at + t) * 4.17 + pan * 5);
        const pressure = vibrato * Math.max(0, Math.min(1, (t - .19) * 4));
        source.detune.linearRampToValueAtTime(wow + pressure * Math.sin(t * (30.3 + 1.4 * Math.sin(at) + pan * 2)), at + t);
      }
    }
    let filter: BiquadFilterNode | undefined;
    if (cutoff && settle) {
      filter = this.ctx.createBiquadFilter();
      filter.Q.value = resonance;
      filter.frequency.setValueAtTime(cutoff, at);
      if (open) filter.frequency.exponentialRampToValueAtTime(open[1], at + open[0]);
      filter.frequency.exponentialRampToValueAtTime(settle, at + sweep + (open?.[0] ?? 0));
    }
    this.play(source, channel, at, seconds, level, pan, attack, hold, filter, color.swell);
  }

  key(channel: "music" | "ambience" | "voices", at: number, midi: number, seconds: number,
    level: number, pan: number, key: Key, attack = .004) {
    const source = this.ctx.createBufferSource();
    const root = key === "frame" ? 38 : key === "hide" ? 48 : 60;
    let buffer = keys.get(key);
    if (!buffer) {
      const decay = key === "mallet" ? .43 : key === "wood" ? .81 : key === "hide" ? 1.6 : 4;
      buffer = sample(this.ctx, modes[key], pitch(root), decay);
      keys.set(key, buffer);
    }
    source.buffer = buffer;
    source.playbackRate.value = 2 ** ((midi - root) / 12);
    if (key === "frame" || key === "hide" || key === "koto") {
      source.detune.setValueAtTime(key === "koto" ? -21 : 233, at);
      source.detune.linearRampToValueAtTime(0, at + .078);
    }
    this.play(source, channel, at, seconds, level, pan, attack, seconds * .63);
  }

  ambientHit(at:number, clip:AudioBuffer, level:number, pan:number) {
    const source=this.ctx.createBufferSource();
    source.buffer=clip;
    this.play(source,"ambience",at,clip.duration,level,pan,.0008,clip.duration-.008);
  }

  recorded(channel: "cards" | "combat" | "spells", at: number, key: Take, level: number,
    pan: number, rate = 1, delay = leadIn(key), group?: symbol) {
    const clip = take(key);
    if (!clip) return false;
    const source = this.ctx.createBufferSource();
    source.buffer = clip;
    source.playbackRate.value = rate;
    const length = clip.duration / rate;
    this.play(source, channel, at + delay, length, level, pan, .0008, length - .008, undefined, undefined, group);
    return true;
  }

  contact(channel: "cards" | "combat" | "spells" | "voices", at: number, body: Surface, rate: number, level: number, pan: number, group?: symbol) {
    const source = this.ctx.createBufferSource();
    source.buffer = foley(this.ctx, body);
    source.playbackRate.value = rate;
    const length = source.buffer.duration / rate;
    this.play(source, channel, at, length, level, pan, .001, length * .81, undefined, undefined, group);
  }

  // A brief dry contact texture. Fixed spectral centre, no looping or sweeps.
  click(channel: "combat" | "spells" | "cards" | "music", at: number, center: number, seconds: number, level: number, pan: number) {
    const source = this.ctx.createBufferSource(), filter = this.ctx.createBiquadFilter();
    source.buffer = this.noise;
    filter.type = "bandpass";
    filter.frequency.value = center;
    filter.Q.value = .9;
    this.play(source, channel, at, seconds, level, pan, .0015, 0, filter);
  }

  // Skip and motion changes withdraw only this volley’s future sources.
  // Already audible contacts release naturally over the following impact.
  cancelUpcoming(group: symbol) {
    const now = this.ctx.currentTime;
    for (const [source, item] of this.sources) {
      if (item.group !== group || item.start <= now) continue;
      source.stop(now);
      this.sources.delete(source);
    }
  }

  stop(channel?: Channel, preserve?: symbol) {
    if (channel === "music") {
      this.musicLevel.gain.cancelScheduledValues(this.ctx.currentTime);
      this.musicLevel.gain.setValueAtTime(1, this.ctx.currentTime);
    }
    const now = this.ctx.currentTime;
    for (const [source, item] of this.sources) {
      if (channel && channel !== item.channel) continue;
      if (preserve && item.group === preserve) continue;
      source.stop(now);
      this.sources.delete(source);
    }
    if (!channel) this.limiter.disconnect();
  }
}
