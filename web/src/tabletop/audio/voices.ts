import type { Figure, Preset } from "../motion/figureCatalog";
import type { Surface } from "./foley.ts";
import { dice, type Instruments, type Key } from "./instruments.ts";

export type Utterance = Preset | "hurt" | "heavy";

// A movement and a resonating material give each figure a sound at the
// table. Let the silhouette, pose and caption carry the speech.
type Timbre = [material: Surface, resonance: Key, pitch: number, pace: number];
const timbres: Record<Figure, Timbre> = {
  keeper: ["crystal", "dulcimer", 60, 1.04],
  rook: ["iron", "lute", 53, 1.02],
  orrery: ["iron", "glass", 49, 1.05],
  golem: ["crag", "wood", 54, 1.13],
  goblin: ["seal", "lute", 60, .82],
  elf: ["turn", "harp", 62, 1.03],
  hart: ["crystal", "glass", 55, 1.14],
  moth: ["slide", "glass", 62, .97],
  drake: ["ember", "dulcimer", 48, 1.14],
  ram: ["seal", "wood", 59, .95],
  owl: ["turn", "lute", 55, 1.12],
  lynx: ["hide", "koto", 57, .92],
  fox: ["fold", "lute", 64, .91],
  sprout: ["slide", "wood", 67, .8],
};

// Times follow the wind-up, head movement and settling portion of the
// gesture. No vowel oscillators or sliding low tones.
type Strike = [delay: number, interval: number, strength: number, decay: number];
const gestures: Record<Preset, Strike[]> = {
  hello: [[.04, 0, .6, .39], [.205, 7, .8, .54]],
  nice_play: [[.06, 0, .83, .7], [.122, 7, .56, .65]],
  thanks: [[.055, 7, .55, .33], [.213, 0, .72, .6]],
  good_game: [[.034, 0, .62, .57], [.176, 7, .76, .47], [.32, 12, .59, .55]],
  think: [[.13, 0, .54, .75]],
  taunt: [[.041, 7, .79, .22], [.154, 0, .57, .15], [.36, 0, .74, .35]],
  laugh: [[.035, 0, .67, .24], [.197, 3, .62, .21], [.32, 7, .49, .26]],
  surprise: [[.014, 12, .76, .54]],
  celebrate: [[.032, 0, .74, .43], [.145, 7, .69, .48], [.242, 12, .75, .6]],
  challenge: [[.01, 0, .83, .28], [.32, 0, .99, .41]],
};

export function speak(rack: Instruments, at: number, id: Figure, word: Utterance, pan: number, variation: number) {
  const [material, resonance, pitch, pace] = timbres[id];
  const random = dice(42043 + variation);
  const rate = (.95 + random() * .1) / pace;
  if (word === "hurt" || word === "heavy") {
    const heavy = word === "heavy";
    rack.contact("voices", at, material, rate * .89, heavy ? .081 : .058, pan);
    rack.key("voices", at + .016, heavy ? 46 : 52, .21, heavy ? .08 : .06, pan, "wood", .009);
    return;
  }
  rack.contact("voices", at, material, rate, .028, pan);
  if (id === "keeper" || id === "elf" || id === "hart") {
    rack.key("voices", at + .034, pitch, .84, .051, pan, "glass", .053);
  }
  for (const [time, interval, strength, decay] of gestures[word]) {
    rack.key("voices", at + time * pace, pitch + interval, decay, .075 * strength, pan, resonance, .012);
  }
}
