import type { Figure, Preset } from "../motion/figureCatalog";
import { dice, type Instruments } from "./instruments.ts";

// Pitch, vocal tract scale, rasp, pacing, vibrato and helmet resonance.
// Each figure has its own instrument. No speech services or recordings.
type Voice = [number, number, number, number, number, number];
const voices: Record<Figure, Voice> = {
  keeper: [129, .93, .13, 1.02, .011, .22],
  rook:   [109, .97, .25, .94, .013, .45],
  golem:  [76, .71, .51, 1.14, .009, .56],
  goblin: [212, 1.18, .49, .86, .035, 0],
  elf:    [223, 1.09, .06, 1.07, .017, 0],
  hart:   [151, .88, .1, 1.1, .024, .12],
  moth:   [296, 1.19, .07, 1.07, .037, .14],
  drake:  [89, .8, .72, 1.06, .042, .08],
  ram:    [120, .85, .53, .97, .05, .06],
  owl:    [193, .78, .04, 1.19, .022, 0],
  lynx:   [176, 1.02, .31, 1.03, .035, 0],
  fox:    [255, 1.17, .22, .91, .029, 0],
  sprout: [342, 1.32, .05, .84, .04, .09],
};
const vowels = {
  a: [765, 1190, 2590],
  e: [515, 1810, 2470],
  i: [350, 2140, 2880],
  o: [495, 820, 2390],
  u: [355, 727, 2190],
  m: [265, 1110, 2010],
};
export type Utterance = Preset | "hurt" | "heavy";
type Vowel = keyof typeof vowels;
type Syllable = [Vowel, Vowel, number, number, number, number, number];
// Vowel pair, three pitch targets, duration and following breath (ms).
const speech: Record<Utterance, Syllable[]> = {
  hurt: [["a","u",1.08,.91,.77,214,0]],
  heavy: [["a","o",1.03,.87,.68,361,0]],
  hello: [["e","i",.88,1.35,1.19,153,34], ["a","o",1.09,1.23,.91,247,0]],
  nice_play: [["o","a",.9,1.36,1.47,195,42], ["e","i",1.23,.99,.87,222,0]],
  thanks: [["m","e",1.09,1.18,1,165,27], ["e","u",1.03,.98,.83,180,0]],
  good_game: [["u","o",.99,1.12,.9,175,51], ["a","m",1.12,1.03,.77,306,0]],
  think: [["m","m",.83,.87,1.19,421,0]],
  taunt: [["a","e",.89,1.09,1.24,153,46], ["e","a",1.25,.89,1.36,234,0]],
  laugh: [["a","a",1.33,1.22,1,126,69], ["a","o",1.19,1.05,.91,143,48], ["a","a",1.05,.9,.7,180,0]],
  surprise: [["u","a",.85,1.6,1.27,372,0]],
  celebrate: [["i","a",1.09,1.45,1.61,266,32], ["u","u",1.2,1.55,1.27,259,0]],
  challenge: [["m","a",.82,1.13,1.26,195,36], ["a","o",1.28,.97,.74,207,0]],
};

const rate = 16000;
export function utterance(ctx: BaseAudioContext, id: Figure, word: Utterance, variation: number) {
  const [pitch, size, rasp, speed, trill, metal] = voices[id];
  const random = dice(variation + pitch * 71237);
  const tempo = speed * (.94 + random() * .12);
  const notes = speech[word];
  const duration = notes.reduce((sum, note) => sum + note[5] + note[6], 0);
  const samples = (ms: number) => Math.round(rate * tempo * ms / 1000);
  const buffer = ctx.createBuffer(1, samples(duration + 64), rate);
  const data = buffer.getChannelData(0);
  // A hit interrupts the breath. Reserve voiced contours for deliberate emotes.
  const bite = word === "hurt" || word === "heavy";
  const base = (bite ? 56 + pitch * .43 : pitch) * (.92 + random() * .16);
  const r = (bite ? [166, 225, 313] : [72, 107, 156]).map(width => Math.exp(-Math.PI * width / rate));
  const attack = samples(17), release = samples(78);
  let cursor = 0, peak = .0001;
  for (const [from, to, start, middle, end, ms, breath] of notes) {
    const first = vowels[from], last = vowels[to];
    const y = [0,0,0], previous = [0,0,0], poles = [0,0,0];
    let phase = 0, drift = 0, glottis = 0, alternate = 1, hiss = 0, vibrato = 0, resonance = 1;
    const breathy = .065 + .13 * rasp + (id === "moth" ? .21 : 0);
    const n = samples(ms);
    for (let i = 0; i < n; i++) {
      const u = i / n, t = i / rate;
      const progress = u * u * (3 - 2 * u);
      const arc = u < .42 ? start + (middle - start) * u / .42 : middle + (end - middle) * (u - .42) / .58;
      if (!(i % 16)) vibrato = trill * Math.sin(t * 41);
      const hz = base * arc * (1 + drift + vibrato);
      phase += hz / rate;
      if (phase >= 1) {
        phase--;
        drift = (random() - .5) * (.021 + .069 * rasp);
        alternate = -alternate;
      }
      // The derivative of a soft opening and rapid glottal closure excites
      // three moving formants. Alternate vocal folds roughen the lower voices.
      const open = phase < .42 ? phase / .42 : phase < .58 ? (.58 - phase) / .16 : 0;
      const opening = open * open * (3 - 2 * open);
      const air = random() - .5;
      const pulse = (opening - glottis) * (1 + alternate * rasp) * rate / hz;
      glottis = opening;
      const drive = bite
        ? pulse * (.24 - .21 * u) + air * (6 + 3 * rasp + 2 * Math.sin(u * Math.PI))
        : pulse + air * (breathy * 6 + Math.max(0, 1 - u * 8) * 4 + (u > .74 ? 1.15 : 0));
      if (!(i % 24)) {
        for (let k = 0; k < 3; k++) {
          const frequency = (first[k] + progress * (last[k] - first[k])) * size;
          poles[k] = 2 * r[k] * Math.cos(2 * Math.PI * frequency / rate);
        }
      }
      let signal = 0;
      for (let k = 0; k < 3; k++) {
        const v = drive + poles[k] * y[k] - r[k] * r[k] * previous[k];
        const diff = v - previous[k];
        previous[k] = y[k];
        y[k] = v;
        signal += diff * (k === 0 ? 1 : k === 1 ? .57 : .29);
      }
      hiss = .6 * hiss + .4 * air;
      const gate = Math.min(1, i / attack, (n - i) / release);
      const envelope = gate * (bite ? 1 - .77 * u : 1 - .28 * u);
      if (metal) resonance = 1 + metal * Math.sin(2 * Math.PI * base * .58 * t);
      const value = (signal * resonance + 30 * hiss * Math.max(0, u - .7)) * envelope;
      data[cursor + i] = value;
      peak = Math.max(peak, Math.abs(value));
    }
    cursor += n + samples(breath);
  }
  for (let i = 0; i < data.length; i++) data[i] = Math.tanh(data[i] * 1.45 / peak);
  return buffer;
}

export function speak(rack: Instruments, at: number, id: Figure, word: Utterance, pan: number, variation: number) {
  const [pitch] = voices[id];
  rack.voice(utterance(rack.ctx, id, word, variation), at, pan);
  if (word === "hurt" || word === "heavy") return;
  if (id === "golem" || id === "drake" || id === "ram") {
    rack.note("voices", at, pitch * 1.2, .36, .091, pan, "brass", .032, 0, pitch * .69);
  } else if (id === "owl" || id === "hart") {
    rack.note("voices", at, pitch * 1.8, .45, .103, pan, "pipe", .04, .11, pitch * 1.36);
  } else if (id === "sprout" || id === "moth") {
    rack.note("voices", at + .06, pitch * 3, .33, .044, pan, "glass", .015, 0, pitch * 4);
  }
}
