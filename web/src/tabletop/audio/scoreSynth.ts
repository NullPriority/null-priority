import { pitch, type Instruments, type Tone } from "./instruments.ts";

export type Strings = "bass" | "cello" | "viola";
export type Pad = "iron" | "moss" | "dusk" | "deep" | "veil";
export type Counter = "spiccato" | "tremolo" | "lute" | "harp" | "koto" | "dulcimer" | "glass";

type Solo = [main: Tone, second: Tone, octave: number, attack: number, top: number,
  vibrato: number, bend: number, blend: number, gain: number];
const principals = {
  horn:    ["horn",  "brass", -12, .148, 1830,  3, -29, .47, 1.09],
  cornet:  ["brass", "horn",    0, .132, 1410,  4, -17, .27, .86],
  flute:   ["flute", "pipe",    0, .088, 2470, 10, -41, .39, .76],
  oboe:    ["bore",  "cane",    0, .104, 2010,  8, -12, .34, .91],
  shawm:   ["cane",  "bore",    0, .074, 1760, 13, -67, .33, .93],
  violin:  ["upper", "lower",   0, .171, 3850, 12, -27, .62, 1.28],
  viola:   ["lower", "upper",   0, .133, 3020,  9, -36, .55, 1.17],
  cello:   ["lower", "horn",  -12, .182, 2360,  7, -25, .35, 1.19],
} satisfies Record<string, Solo>;
export type Lead = keyof typeof principals;

export function solo(rack: Instruments, lead: Lead, at: number, midi: number, length: number,
  level: number, pan: number, expression: number, connected: boolean) {
  const [main, second, transpose, rise, top, vibrato, scoop, blend, gain] = principals[lead];
  const hz = pitch(midi + transpose), peak = Math.max(hz * 2.7, top * expression);
  const onset = Math.min(length * .42, rise * (connected ? .64 : 1));
  const bow = main === "lower" || main === "upper";
  const body = level * gain;
  for (const part of [0, 1]) {
    const side = part ? 1 : -1;
    const f = hz * (1 + side * (bow ? .0035 : .0017));
    const attack = onset * (part ? 1.19 : .89);
    const hold = Math.max(.035, length * .89 - attack);
    rack.note("music", at + part * .018, f, length + .48, body * (part ? blend : 1 - blend * .52),
      pan + side * (bow ? .23 : .092), part ? second : main, attack, hold, f, {
        bend: (connected ? scoop * .31 : scoop) + side * 4, glide: onset * 1.18,
        drift: side * 3, vibrato: vibrato * (part ? .64 : 1),
        cutoff: hz * 1.84, open: [onset + hold * .34, peak * (part ? .81 : 1)],
        settle: hz * 2.26, sweep: length * .76, resonance: 1.4, swell: 1.19,
      });
  }
}

const colors: Record<Pad, Tone> = {
  dusk: "frost", deep: "triangle", iron: "ember", moss: "cloud", veil: "glass",
};

// Two string desks and one distant oscillator per note. The desks enter at
// slightly different times and sustain across the pulse.
export function strings(rack: Instruments, section: Strings, pad: Pad, at: number,
  midi: number, duration: number, level: number, pan: number, swell: number) {
  const hz = pitch(midi);
  const ceiling = section === "bass" ? 1520 : section === "cello" ? 2340 : 3020;
  for (const side of [-1, 1]) {
    const f = hz * (1 + side * .0032);
    const onset = duration * (.18 + side * .061);
    rack.note("music", at, f, duration + .93, level * .49, pan + side * .3,
      side > 0 ? "upper" : "lower", onset, duration * .88 - onset, f, {
        drift: side * 5, bend: side * 7, glide: .23, cutoff: 491,
        open: [duration * (.55 + side * .13), ceiling * swell], settle: 510,
        sweep: duration * .56, resonance: .81, swell: 1.16,
      });
  }
  rack.note("music", at + .063, hz, duration + 1.52, level * .44, -pan * .61,
    colors[pad], duration * .39, duration * .43, hz, {
      drift: 4, cutoff: 343, open: [duration * .71, 940 * swell], settle: 490, sweep: .96,
    });
}

export function bass(rack: Instruments, at: number, root: number, gate: number,
  level: number, lift: number, beat: number) {
  const hz = pitch(root);
  rack.note("music", at, hz, gate + .35, level * .81, 0, "sub", .126, gate * .68, hz, {
    cutoff: hz * 1.58, open: [gate * .44, hz * 3.84 * lift], settle: hz * 1.91,
    sweep: gate * .53, swell: 1.16,
  });
  rack.note("music", at + .038, hz * 2, gate + .49, level * .29, 0, "lower",
    .15, gate * .51, hz * 2, { cutoff: 312, open: [.26, 811 * lift], settle: 331, sweep: gate });
  // The filtered octave articulates longer notes. Let the fundamental
  // sustain across the subdivisions.
  for (let t = beat * .74; t < gate - .14; t += beat * .75) {
    rack.note("music", at + t, hz * 2, beat * .83, level * .53, 0, "ember", .071, .065,
      hz * 2, { cutoff: 177, open: [.079, 612 * lift], settle: 267, sweep: .19 });
  }
}

export function counter(rack: Instruments, shape: Counter, at: number, midi: number,
  gate: number, level: number, pan: number) {
  if (shape === "spiccato" || shape === "tremolo") {
    const hz = pitch(midi);
    const strokes = shape === "tremolo" ? 3 : 1;
    for (let i = 0; i < strokes; i++) {
      const duration = gate / strokes;
      rack.note("music", at + i * duration, hz, duration + .215, level * (i ? .82 : 1.11),
        pan, i % 2 ? "upper" : "lower", .034, duration * .36, hz, {
          cutoff: 635, open: [.061, 3050], settle: 620, sweep: duration * .8, bend: -13,
        });
    }
    return;
  }
  if (shape === "glass") {
    const hz = pitch(midi);
    rack.note("music", at, hz, gate + .99, level * .56, pan, "frost", gate * .44,
      gate * .42, hz, { bend: -28, drift: 6, cutoff: 751, open: [.21, 2800], settle: 740 });
    return;
  }
  rack.key("music", at, midi, gate + (shape === "lute" ? .53 : 1.14),
    level * 1.07, pan, shape, .012);
}

// One common resonant answer in the current key. This is independent of the
// ambient bells, which can be disabled without muting the score.
export function answer(rack: Instruments, pad: Pad, at: number, midi: number,
  gate: number, level: number, pan: number) {
  const hz = pitch(midi);
  rack.note("music", at, hz, gate + .97, level, pan, colors[pad], .12, gate * .43, hz,
    { drift: 5, cutoff: 386, open: [.24, 1900], settle: 530, sweep: .59, swell: 1.14 });
}

export function drum(rack: Instruments, at: number, kind: number, root: number, level: number,
  side: number) {
  const force = kind === 1 ? .53 : kind === 2 ? .42 : .21;
  rack.key("music", at + .002, root + 12 + kind * 3, .22, level * force, side * .16, "mallet", .004);
  if (kind === 1) {
    rack.key("music", at, root, 1.42, level * 1.51, 0, "frame", .006);
    rack.key("music", at + .011, root + 12, .38, level * .4, side * .12, "hide", .006);
  } else if (kind === 2) {
    rack.key("music", at, root + 12, .56, level * .73, side * .28, "hide", .005);
  } else {
    rack.key("music", at, root + 19, .23, level * .49, -side * .46, "wood", .006);
  }
}

// Light catches the natural harmonics of a glass strike and drifts across
// the stereo field. Short release, with no feedback or free-running source.
export function glint(rack: Instruments, at: number, midi: number, side: number, level: number) {
  const hz = pitch(midi);
  rack.key("music", at, midi, 2.51, level, side * .46, "bell", .027);
  rack.note("music", at + .096, hz * 2.008, 1.96, level * .47, -side * .67, "glass", .35, .17, hz * 2,
    { drift: 7, bend: -56, glide: .34 });
  rack.note("music", at + .31, hz * 3.004, 1.61, level * .21, side * .74, "sine", .28, .12, hz * 3);
}

// A slow, slightly bent pair of harmonics. The fifth enters from the opposite
// side as the octave recedes. Both follow the current harmony.
export function overtones(rack: Instruments, at: number, midi: number, duration: number,
  level: number, side: number) {
  const f = pitch(midi);
  rack.note("music", at, f * 2, duration + .95, level, side * .67,
    "frost", duration * .62, duration * .12, f * 2, {
      cutoff: 530, open: [duration * .73, 3270], settle: 790, sweep: .81,
      bend: -112, glide: duration * .67, drift: 5,
    });
  rack.note("music", at + duration * .37, f * 3, duration + .74, level * .61, -side * .71,
    "pipe", duration * .52, .12, f * 3.009, { drift: -11 });
}
