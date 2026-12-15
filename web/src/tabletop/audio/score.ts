import type { World } from "../scene/worlds";
import { dice, type Instruments } from "./instruments.ts";
import { answer, bass, counter, drum, glint, overtones, solo, strings, type Lead } from "./scoreSynth.ts";
import { scores } from "./scoreBook.ts";
import type { Cue } from "./effects";

export { scores };
const quarter = (world: World) => 60 / scores[world].tempo;
export const barLength = (world: World) => quarter(world) * scores[world].beats;
const harmony = (world: World, index: number) => {
  const bars = scores[world].bars;
  return bars[index % bars.length][0];
};

type Part = "call" | "rest" | "pulse" | "air";

// Each group lasts four measures. Crescendos grow inside the held notes.
// The second statement passes the tune to another desk before the return.
const arcs = [.78, .87, 1.09, .91, .73, .84, 1.14, .92, .72, .89, .79, .95, .69, .57, .75, .92];
const partners: Record<Lead, Lead> = {
  horn: "viola", cornet: "flute", flute: "violin", shawm: "cello",
  oboe: "viola", violin: "oboe", viola: "horn", cello: "flute",
};

function arrangement(world: World, index: number): Part {
  const n = scores[world].bars.length;
  const section = Math.floor(index / n) % 4;
  const bar = index % n;
  if (section === 1 && bar < 3) return "pulse";
  if (section === 2 && bar % 8 === 7) return "rest";
  if (section === 3) {
    if (bar === 6) return "air";
    if (bar >= 12) return "pulse";
    return bar % 4 === 0 ? "call" : "rest";
  }
  return "call";
}

export function playBar(rack: Instruments, world: World, at: number, index: number,
  music: boolean, ambience: boolean, part: Part = "call") {
  const { tempo, bars, patches, accents, mix } = scores[world];
  const beat = quarter(world), duration = barLength(world);
  const random = dice(tempo * 237173 + index * 97957);
  const bar = index % bars.length;
  const [chord, theme, inner, pedal, rhythm, variation] = bars[bar];
  const [root, a, b, c] = chord;
  // Isolated glints at irregular intervals. No continuous ambient source.
  if (ambience && [0, 4, 7].includes(index % 11)) {
    const side = index % 2 ? -.61 : .61;
    const t = at + duration * (.14 + .24 * random());
    rack.key("ambience", t, c + 12, 1.18, .014, side, accents[0], .046);
    rack.key("ambience", t + beat * .69, b + 12, 1.08, .01, -side, accents[1], .087);
  }
  if (!music || part === "air") return;
  const rest = part === "rest";
  const pass = Math.floor(index / bars.length) % 4;
  const cycle = Math.floor(index / (bars.length * 4)) % 3;
  const [section, pad, lead, line] = patches;
  const [bedLevel, lowLevel, leadLevel, innerLevel, drumLevel] = mix;
  const phrase = Math.floor(index / 4) % arcs.length;
  const intensity = arcs[phrase] + .076 * Math.sin(index * 1.53);
  const chamber = pass === 3 || (pass === 2 && bar % 8 < 4);
  const swell = bar >= 8 && bar < 12 && !chamber;
  const start = (tick: number) => at + tick * beat / 24;
  const quiet = pad === "deep" || pad === "veil";
  const martial = pad === "iron" || line === "tremolo";
  const first = bar < 2;
  // Let the last quiet chord ring through the break before the return.
  const sustain = pass === 3 && bar === 5 ? duration * 1.67 : duration;
  // The three players trade registers but never leave the written chord.
  for (const [j, midi] of [a, b, c].entries()) {
    if ((rest && j === 1) || (first && quiet && j === 2)) continue;
    const shift = pass === 1 && j === 0 ? 12 : pass === 2 && j === 2 ? -12 : 0;
    strings(rack, section, pad, at + j * .019, midi + shift, sustain,
      bedLevel * (rest ? .61 : .91 + .18 * intensity), (j - 1) * .48, intensity);
  }
  // A high harmonic moves across the field before a resolution, including
  // in smaller ensembles. It fades on the same bus as the held notes.
  if (!rest && (bar % 4 === 2 || (first && pad === "dusk") || bar === 11)) {
    overtones(rack, at, bar % 2 ? c : b, duration, innerLevel * .43, bar % 8 > 3 ? -1 : 1);
  }
  if (rest) return;
  for (const [i, [tick, length, octave]] of pedal.entries()) {
    if (chamber && i) continue;
    bass(rack, start(tick), root + octave, length * beat / 24,
      lowLevel * (octave ? .62 : chamber ? .68 : 1), intensity, beat);
  }
  if (!chamber || part === "pulse") {
    for (const [i, [tick, , kind]] of rhythm.entries()) {
      if (first && quiet && kind === 1) continue;
      const strike = i ? .82 + .16 * random() : .92;
      const strength = strike * (.72 + intensity * .34) * (martial ? 1 : quiet ? .69 : .86);
      const side = (i + bar) % 2 ? 1 : -1;
      drum(rack, start(tick) + (tick ? .017 * random() : 0), kind, root, drumLevel * strength, side);
    }
    // A soft answering hand and a rolled pickup across the longer measures.
    const last = rhythm.at(-1);
    if (last && bar % 4 !== 3 && (!quiet || swell)) {
      const when = start(last[0]) - beat * .25;
      if (when > at) drum(rack, when, 2, root + 5, drumLevel * .39, -.77);
      if (duration > beat * 4 && bar % 2 === 1) {
        drum(rack, at + duration - beat * .55, 3, root + 4, drumLevel * .4, .73);
      }
    }
    if (swell && bar % 2 === 0) {
      drum(rack, at + duration - beat * .36, 2, root, drumLevel * .41, -.73);
    }
  }
  for (const [i, [tick, length, midi]] of inner.entries()) {
    if (chamber && i !== 1) continue;
    const reverse = pass === 1 || (cycle === 2 && bar % 4 === 1);
    const note = reverse ? inner[inner.length - 1 - i][2] : midi;
    counter(rack, line, start(tick) + random() * .018, note, length * beat / 24,
      innerLevel * (part === "pulse" ? 1.21 : .73 + .3 * random()), i % 2 ? -.39 : .37);
  }
  if (part !== "call") return;
  // Chimes close selected phrases. Only the quieter maps start with one.
  const bell = quiet ? bar === 0 || bar === 11 : martial ? bar === 7 : bar === 3 || bar === 12;
  if (bell) {
    const time = at + duration * (bar === 0 ? .13 : .64);
    glint(rack, time, c + 12, index % 2 ? -.81 : .81, .022);
  }
  const reprise = pass === 1 || (pass === 2 && bar % 8 < 4);
  const trade = cycle > 0 && bar % 4 === cycle;
  const melody = trade || reprise ? variation : theme;
  const instrument = chamber || reprise || (cycle === 1 && bar >= 8) ? partners[lead] : lead;
  for (const [i, [tick, length, midi]] of melody.entries()) {
    if (chamber && i > 1) continue;
    const previous = melody[i - 1];
    const connected = !!previous && previous[0] + previous[1] === tick;
    const contour = i === 0 ? 1 : .91 + random() * .1;
    const level = leadLevel * (length <= 12 ? .82 : .98) * (chamber ? .72 : contour);
    const time = start(tick) + random() * .011;
    solo(rack, instrument, time, midi, beat * length / 24, level,
      instrument === lead ? -.137 : .18, intensity, connected);
    if (swell && length >= 36) {
      solo(rack, "viola", time + .036, midi - 12, beat * length / 24, level * .48, .34, intensity, false);
    }
  }
}


export type Signal = { kind: "strike" | "mend" | "break" | "cast" | "arrive" | "turn"; delay: number; pan: number };

// Pick a single musical answer per update. Chat, gestures, card draws,
// priority changes and tapping do not steer the ensemble.
export function musicalSignal(cues: Cue[], newTurn: boolean): Signal | undefined {
  const choices: Signal[] = [];
  for (const cue of cues) {
    const { delay, pan } = cue;
    if (cue.bus === "combat") return { kind: "strike", delay, pan };
    if (cue.bus === "cards" && cue.action === "sacrifice") return { kind: "break", delay, pan };
    if (cue.bus === "cards" && cue.action === "enter") choices.push({ kind: "arrive", delay, pan });
    if (cue.bus !== "spells") continue;
    switch (cue.family) {
      case "damage": case "blast": case "destroy": case "sweep": return { kind: "strike", delay, pan };
      case "counter": case "fizzle": case "exile": case "banish": return { kind: "break", delay, pan };
      case "restore": case "enhance": return { kind: "mend", delay, pan };
      case "cast": choices.push({ kind: "cast", delay, pan }); break;
    }
  }
  return newTurn ? { kind: "turn", delay: 0, pan: 0 } : choices[0];
}

export class Score {
  private readonly world: World;
  private readonly epoch: number;
  private readonly rack: Instruments;
  private nextReply = -Infinity;
  private lastEvent: number;
  private nextPart?: Part;

  constructor(rack: Instruments, world: World, epoch: number) {
    this.world = world;
    this.rack = rack;
    this.epoch = epoch;
    this.lastEvent = epoch;
  }

  // Leave enough lead time for the outgoing beat to hand off to a new tempo.
  // While a switch is still queued, reuse that downbeat for a newer choice.
  transition(now: number) {
    const beat = quarter(this.world);
    const beats = Math.max(0, Math.ceil((now + .1 - this.epoch) / beat));
    const downbeat = this.epoch + beats * beat;
    this.rack.crossfade(downbeat);
    return downbeat;
  }

  bar(index: number, music: boolean, ambience: boolean): Part {
    const at = this.epoch + index * barLength(this.world);
    const idle = at - this.lastEvent > 58;
    const bar = index % 8;
    const part = this.nextPart ?? (idle ? (bar < 2 ? "rest" : "air") : arrangement(this.world, index));
    this.nextPart = undefined;
    playBar(this.rack, this.world, at, index, music, ambience, part);
    return part;
  }

  respond(signal: Signal, at: number) {
    const { kind, delay, pan } = signal;
    const beat = quarter(this.world);
    const impact = at + delay / 1000;
    if (impact < this.nextReply) return;
    // Snap the reply, never the actual game sound. Revoice each note
    // separately if an answer crosses a bar line.
    const tick = beat / 2;
    const reply = this.epoch + Math.max(0, Math.ceil((impact + .09 - this.epoch) / tick)) * tick;
    this.lastEvent = impact;
    this.nextReply = reply + beat * 2.5;
    const hush = kind === "strike" || kind === "break";
    this.nextPart = hush ? "rest" : kind === "cast" ? "pulse" : "call";
    const [, pad] = scores[this.world].patches;
    if (hush) this.rack.breathe(impact, kind === "strike" ? .54 : .72, beat);
    const figure = {
      cast: [0, 2], arrive: [0, 1], mend: [0, 1, 2],
      strike: [0], break: [2, 1], turn: [1, 2, 0],
    }[kind];
    for (const [i, tone] of figure.entries()) {
      const time = reply + tick * (i === 2 ? 3 : i);
      const bar = Math.floor((time - this.epoch + .0001) / barLength(this.world));
      const [root, ...keys] = harmony(this.world, bar);
      const note = kind === "strike" ? root + 12 : keys[tone];
      answer(this.rack, pad, time, note, beat * .73, hush ? .032 : .037,
        pan * .37 + (i % 2 ? .26 : -.26));
    }
    return { kind, impact, reply, next: this.nextPart };
  }
}
