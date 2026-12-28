import { take } from "./takeBank.ts";
import type { Take } from "./takes.ts";
import type { Family, Skin } from "../motion/effectLibrary";
import type { Mana } from "../motion/landingWeight";
import type { Figure } from "../motion/figureCatalog";
import { speak, type Utterance } from "./voices.ts";
import { dice, type Instruments } from "./instruments.ts";
import type { Surface } from "./foley.ts";

type Point = { pan: number; delay: number; contact?: string };
export type Cue = Point & (
  | { bus: "voices"; figure: Figure; word: Utterance }
  | { bus: "combat"; amount: number; blocked?: boolean; firstStrike: boolean; from?: number }
  | { bus: "cards"; action: "shuffle" | "tap" | "untap" | "draw" | "land" | "enter" | "mill" | "transfer" | "leave" | "sacrifice";
      weight?: number; mana?: Mana; commander?: boolean }
  | { bus: "spells"; family: Family; skin: Skin; weight?: number; targetPan?: number }
);

const arrivals: Partial<Record<Mana, Surface>> = {
  W: "crystal", U: "current", B: "retire", R: "flame", G: "tear", C: "iron",
};
const skins: Record<Skin, Surface> = {
  flame: "flame", ice: "shard", arc: "spark", stone: "fracture",
  void: "rift", star: "current", gold: "seal", grove: "leather",
};

const element: Record<Mana, Take> = { W: "white", U: "blue", B: "black", R: "red", G: "green", C: "colorless" };
const strike: Partial<Record<Skin, Take>> = { flame: "red", ice: "ice", arc: "lightning", star: "cosmic", void: "cosmic" };

// A struck surface supplies the body. A shorter, brighter texture locates
// contact in space. Each layer owns its buffer source and release envelope.
export function directImpact(r: Instruments, at: number, pan: number, skin: Skin, amount: number,
  variation: number, level = 1, group?: symbol) {
  const random = dice(variation * 3791 + 641);
  const force = Math.min(1, Math.sqrt(Math.max(0, amount) / 6));
  const rate = .96 - .13 * force + random() * .14;
  const body = (.49 + force * .19) * level;
  const edge = .34 * level;
  if (!r.recorded("spells", at, "heavy", body, pan * .65, rate, 0, group)) {
    r.contact("spells", at, "hide", rate, .49 * body, pan * .65, group);
  }
  if (!r.recorded("spells", at, strike[skin] ?? "lightning", edge, pan, .91 + random() * .18, .004, group)) {
    r.contact("spells", at + .004, skins[skin], rate, .46 * edge, pan, group);
  }
}

// The scene has already selected a contact time. Only the textures and
// secondary target lock follow it. A rule change is never inferred from FX.
function recorded(r: Instruments, cue: Exclude<Cue, { bus: "voices" }>, at: number, variation: number) {
  if (!take("tap")) return false;
  const pan = cue.pan;
  const rate = 1 + (variation % 5 - 2) * .012;
  if (cue.bus === "combat") {
    const impact = cue.blocked ? "block" : cue.amount >= 5 ? "heavy" : "hit";
    r.recorded("combat", at, impact, cue.amount >= 5 ? .77 : .62, pan, rate);
    return true;
  }
  if (cue.bus === "cards") {
    if (cue.action === "enter" || cue.action === "land") {
      const mass = Math.max(.5, Math.min(1.55, cue.weight ?? .8));
      r.recorded("cards", at, cue.commander ? "commander" : cue.action, .5 + .15 * mass, pan, 1.065 - mass * .075);
      if (cue.mana && cue.action === "enter") r.recorded("cards", at, element[cue.mana], .27, pan, rate);
    } else {
      r.recorded("cards", at, cue.action === "leave" ? "transfer" : cue.action, cue.action === "draw" || cue.action === "leave" ? .46 : .56, pan,
        cue.action === "tap" || cue.action === "untap" ? 1 : rate);
    }
    return true;
  }
  const { family, skin } = cue;
  // These layered cues use the local foley bank in both audio modes.
  if (family === "pulse" || family === "drain") return false;
  if (family === "damage") {
    directImpact(r, at, pan, skin, cue.weight ?? 1, variation);
  } else if (family !== "leave") {
    const key = family === "state" ? "flip" : family === "combat" ? "block" : family;
    r.recorded("spells", at, key, family === "restore" ? .49 : .64, pan, family === "restore" ? 1 : rate);
    if (cue.targetPan !== undefined && (family === "cast" || family === "ability")) {
      r.recorded("spells", at, "target", .37, cue.targetPan, 1, family === "cast" ? .18 : .133);
    }
  }
  return true;
}

export function sound(r: Instruments, cue: Cue, start: number, variation: number) {
  if (cue.bus === "voices") return speak(r, start + cue.delay / 1000, cue.figure, cue.word, cue.pan, variation);
  const bus = cue.bus, random = dice(137867 * variation + 7335);
  const t = start + cue.delay / 1000, pan = cue.pan;
  if (cue.bus === "spells" && cue.family === "leave") return;
  if (recorded(r, cue, t, variation)) return;
  const tuning = .945 + random() * .11;
  const contact = (name: Surface, gain: number, rate = 1, delay = 0, position = pan) =>
    r.contact(bus, t + delay, name, rate * tuning, gain, Math.max(-1, Math.min(1, position)));
  // The dry transient marks the frame of contact. The room and loose
  // pieces follow it. Low energy has a narrower stereo image.
  const weight = (force: number, wide = false) => {
    contact("hide", .19 + .086 * force, 1.1 - force * .23);
    contact("leather", .144, .84, .048, pan + .11);
    contact("thunder", .134 + .124 * force, wide ? 1.02 : 1.24, .004, pan * .43);
  };
  if (cue.bus === "combat") {
    const force = Math.min(1, Math.sqrt(cue.amount / 10));
    weight(force);
    if (cue.firstStrike) contact("spark", .136, 1.11);
    if (force > .65) contact("crag", .161, .9, .028, pan - .21);
    return;
  }
  if (cue.bus === "cards") {
    const action = cue.action;
    if (action === "shuffle") {
      for (let i = 0; i < 8; i++) {
        const side = i % 2 ? 1 : -1;
        contact("slide", .09, .94 + .038 * i, i * .041, pan + side * .085);
      }
      contact("table", .12, 1.09, .419);
    } else if (action === "draw" || action === "mill" || action === "transfer" || action === "leave") {
      const count = action === "mill" ? 3 : action === "draw" && (cue.weight ?? 1) > 1 ? 2 : 1;
      for (let i = 0; i < count; i++) {
        contact("slide", .243 / Math.sqrt(count), (action === "transfer" ? 1.18 : .97) + i * .087, i * .054, pan + i * .043);
      }
    } else if (action === "tap" || action === "untap") {
      contact("turn", .147, action === "tap" ? .91 : 1.09);
    } else if (action === "sacrifice") {
      contact("tear", .225, .89);
      contact("hide", .162, .85, .049);
      contact("retire", .17, 1.04, .036, pan - .1);
    } else if (action === "land") {
      contact("table", .286);
      contact("leather", .068, .83, .029);
    } else {
      const mass = Math.min(1.55, cue.weight ?? .8);
      contact("table", .235, 1.055 - mass * .086);
      contact("crag", .101 + .091 * mass, 1.22 - mass * .17, .008);
      const material = cue.mana && arrivals[cue.mana];
      if (material) contact(material, .084 + .041 * mass, .96, .038, pan + .09);
      if (cue.commander) {
        contact("thunder", .293, .97, .011, pan * .44);
        contact("vault", .126, .87, .067, pan - .23);
        contact("dust", .125, 1.1, .065, pan + .29);
      }
    }
    return;
  }
  const { family, skin } = cue;
  const mass = Math.min(1.2, .55 + Math.sqrt(cue.weight ?? 1) * .16);
  if (family === "pulse") {
    contact("hide", .132 * mass, .94, 0, 0);
    contact("ember", .144, 1.17, .012, -.42);
    contact("burn", .113, .91, .052, .42);
    return;
  }
  if (family === "drain") {
    contact("rift", .125, .81);
    contact("current", .118, 1.12, .121, (pan + (cue.targetPan ?? 0)) / 2);
    contact("crystal", .079, .76, .443, cue.targetPan);
    return;
  }
  if (family === "cast" || family === "ability") {
    const cast = family === "cast";
    contact(cast ? "tension" : "leather", cast ? .153 : .125, cast ? .94 : 1.1);
    if (cast) contact("script", .152, 1.02, .01, pan * .5);
    else contact("seal", .111, 1.08, .016);
    if (cue.targetPan !== undefined) contact("seal", .156, .88, cast ? .18 : .133, cue.targetPan);
    return;
  }
  if (family === "fizzle") {
    contact("ember", .145, 1.21);
    contact("retire", .14, 1.35, .022);
    return;
  }
  if (family === "counter") {
    contact("seal", .216, .82);
    contact("fracture", .193, 1.19, .009);
    contact("crystal", .112, 1.16, .019);
    return;
  }
  const wide = family === "blast" || family === "sweep" || family === "banish";
  if (family === "exile" || family === "banish") {
    contact("rift", .153, wide ? .92 : 1.09);
    contact("fold", .185, wide ? .98 : 1.23, .006);
    contact("spark", .103, .76, wide ? .425 : .344);
    contact(skin === "star" ? "crystal" : "retire", wide ? .205 : .153, wide ? .93 : 1.02, .042);
  } else if (family === "damage" || family === "destroy" || wide) {
    if (wide) weight(mass, true);
    else if (family === "destroy") {
      contact("crag", .29, .87);
      contact("dust", .218, 1.03, .026, pan - .16);
    } else {
      contact("spark", .176, 1.08);
      contact("hide", .103 + .07 * mass, 1.22, .006, pan * .5);
    }
    contact(skins[skin], wide ? .126 : .199, .96, .007);
    if (skin === "flame") contact("burn", .272, .91, .008, pan - .15);
    if (skin === "ice") contact("crystal", .148, 1.02, .008, pan + .13);
    if (skin === "arc") {
      contact("spark", .129, .77, .079, pan - .26);
      contact("iron", .203, 1.16, .028, pan + .17);
    }
  } else if (family === "enhance" || family === "restore") {
    contact("current", .063, family === "restore" ? .91 : 1.15);
    contact(family === "restore" ? "crystal" : "script", .145, family === "restore" ? .89 : 1.17, .012);
    contact("leather", .084, 1.1);
    if (family === "enhance") contact("seal", .11, .98, .026);
  } else {
    contact("leather", .157, .85);
    contact("wake", .069, 1.12, .04);
  }
  if (wide) {
    // A wipe has a single impact and one outward wave regardless of count.
    const debris = family === "banish" ? "current" : family === "blast" ? "ember" : "fracture";
    for (const [i, side] of [-.56, .63, -.78, .76].entries()) {
      contact(debris, .118 - i * .015, .69 + random() * .51, [.043, .122, .205, .335][i], side);
    }
    if (family !== "banish") contact("dust", .244, 1.08, .067, -.09);
    if (family === "sweep") contact("vault", .207, .84, .064, .08);
  }
}
