import { readFileSync, statSync } from "node:fs";
import { resolutionPlan } from "../src/tabletop/motion/resolutionPlan.ts";
import { takes } from "../src/tabletop/audio/takes.ts";
import { output, speakOverTable } from "../src/tabletop/audio/output.ts";
import { joinSeconds, sequenceWindow, validRecording, warmIntro } from "../src/tabletop/audio/recordedScore.ts";
import assert from "node:assert/strict";
import test from "node:test";
import type { JsonValue } from "../src/generated/protocol.ts";
import { worldIds } from "../src/tabletop/scene/worlds.ts";
import { barLength, musicalSignal, playBar, Score, scores } from "../src/tabletop/audio/score.ts";
import { sound, type Cue } from "../src/tabletop/audio/effects.ts";
import { contactQueue } from "../src/tabletop/audio/syncFX.ts";
import { invitationArrivals } from "../src/tabletop/audio/invitation.ts";
import { pitch, type Instruments } from "../src/tabletop/audio/instruments.ts";
import { solo } from "../src/tabletop/audio/scoreSynth.ts";
import { volleyWindow } from "../src/tabletop/audio/volleyAudio.ts";
import { speak } from "../src/tabletop/audio/voices.ts";
import { figures, presets } from "../src/tabletop/motion/figureCatalog.ts";
import { budget, planAudio, type Hearing } from "../src/tabletop/audio/planAudio.ts";

type Row = Record<string, JsonValue>;
const receipt = 1500;
const hit = { recipient: { kind: "seat", ref: "B" }, amount: 4 };
const damage = { c: "effect.damage", id: 8, pub: true, motion: { v: 1, kind: "effect_damage", hits: [hit] } };
const actor = { kind: "spell", ctl: "A", id: "S4", n: "Example", targets: ["B"] };
const combat = { c: "combat.damage", id: 9, pub: true, motion: {
  v: 1, kind: "hits", turn: 1, step: 1, firstStrike: true, hits: [{ ...hit, source: { kind: "card", ref: "A1" } }],
} };
function frame(index: number, events: Row[] = [], stack: Row[] = []): Hearing {
  const scope = "table";
  return {
    board: { scope, view: {
      principal: "spectator", viewHash: "fixture", packetNumber: index, viewRevision: index, receivedAt: receipt,
      state: { players: { A: { in: 1, bf: [{ id: "A1", n: "Example", tap: 0 }] }, B: { in: 1, life: 40 } },
        stack, turn: { seq: 1 } },
      definitions: {}, decision: null, events,
    } },
    layout: { cards: [], lanes: [], guides: [], seats: [] }, width: 900, animated: true, contacts: true,
    observation: { scope, online: true, full: false, revision: index, turn: 1, figures: { B: "fox" } },
  };
}
const listen = (from: Hearing, to: Hearing) => planAudio(from, to, receipt);

test("opponent waves and drains have separate synchronized local sounds, including in a duel", () => {
  const marked = { ...damage, a: "A", motion: { ...damage.motion, each_opponent: true } };
  const loss = { id: 9, pub: true, a: "A", c: "effect.life", motion: { v: 1, kind: "opponent_loss", losses: { B: 4 } } };
  const batch = (event: Row) => listen(frame(1), frame(2, [event]));
  const pulse = batch(marked), drain = batch(loss);
  assert.deepEqual(pulse.flatMap(c => c.bus === "spells" ? [c.family] : []), ["pulse"]);
  assert.deepEqual(drain.map(c => c.bus === "spells" ? c.family : c.bus), ["drain"]);
  assert.equal(drain[0].contact, "effect:2-opponents-9");
  assert.ok(!batch(damage).some(c => c.bus === "spells" && c.family === "pulse"));
  assert.deepEqual(batch({ ...loss, pub: false }), []);
  assert.deepEqual(batch({ ...loss, motion: { ...loss.motion, losses: { B: 0 } } }), []);
  const multiplayer = (event: Row) => {
    const next = frame(2, [event]).board;
    const players = { A: { in: 1, life: 41 }, B: { in: 1, life: 39 }, C: { in: 1, life: 39 } };
    const state = { ...next.view.state, players };
    return resolutionPlan(frame(1).board, { ...next, view: { ...next.view, state } });
  };
  const hits = [hit, { recipient: { kind: "seat", ref: "C" }, amount: 1 }];
  assert.deepEqual(multiplayer({ ...marked, motion: { ...marked.motion, hits } })[0].targets.map(t => t.ref), ["B", "C"]);
  assert.equal(multiplayer({ ...marked, motion: { ...damage.motion, hits } }).some(s => s.family === "pulse"), false);
  const [cutthroat] = multiplayer({ ...loss, motion: { ...loss.motion, losses: { B: 1, C: 1 } } });
  assert.deepEqual(cutthroat.targets.map(t => [t.ref, t.loss, t.amount]), [["B", 1, undefined], ["C", 1, undefined]]);
  const textures = (events: Cue[]) => {
    const result: string[] = [];
    const rack = { contact: (_bus: string, _time: number, name: string) => result.push(name) } as unknown as Instruments;
    for (const cue of events) if (cue.bus === "spells") sound(rack, cue, 0, 1);
    return result;
  };
  assert.deepEqual(textures(pulse), ["hide", "ember", "burn"]);
  assert.deepEqual(textures(drain), ["rift", "current", "crystal"]);
});

test("all maps have independent patches and two complete phrases on a 24 tick grid", () => {
  assert.deepEqual(Object.keys(scores).sort(), [...worldIds].sort());
  const pieces = Object.values(scores);
  assert.equal(new Set(pieces.map(p => p.patches.join("/"))).size, worldIds.length);
  const themes = new Set<string>();
  for (const { bars, beats, tempo, mix } of pieces) {
    assert.ok(bars.length >= 10 && tempo >= 106 && tempo <= 112);
    assert.ok(mix.every(level => Number.isFinite(level) && level >= 0));
    const limit = beats * 24;
    for (const [chord, tune, motion, bass, drums, later] of bars) {
      assert.ok(chord.every(p => p >= 28 && p <= 74));
      for (const line of [tune, motion, bass, drums, later]) {
        for (const [start, ticks, pitch] of line) {
          assert.ok([start, ticks, pitch].every(Number.isInteger));
          assert.ok(start >= 0 && ticks > 0 && start + ticks <= limit);
          if (line === drums) assert.ok([1, 2, 3].includes(pitch));
          else if (line === bass) assert.ok(chord[0] + pitch >= 28 && chord[0] + pitch <= 60);
          else assert.ok(pitch >= 36 && pitch <= 87);
        }
      }
    }
    for (const lane of [1, 5] as const) {
      const notes = bars.map(bar => bar[lane].map(n => n[2]));
      assert.ok(notes.filter(bar => bar.length).length >= bars.length / 2);
      themes.add(JSON.stringify(notes));
    }
  }
  assert.equal(themes.size, worldIds.length * 2);
});

test("maps reprise distinct themes in three to six beats without a quarter-note kick loop", () => {
  const themes = new Set<string>(), meters = new Set<number>();
  for (const world of worldIds) {
    const { bars, beats, tempo } = scores[world];
    meters.add(beats);
    assert.equal(barLength(world), beats * (60 / tempo));
    const [, hook, , pedal, drums] = bars[0];
    assert.ok(hook.length >= 2 && pedal.length && drums.length, world);
    assert.deepEqual(bars[4][1], hook, world);
    assert.notDeepEqual(bars[5][1], bars[1][1], world);
    for (const [, , , bass, hits] of bars) {
      assert.ok(bass.every(([, , interval]) => interval === 0 || interval === 12));
      assert.ok(hits.filter(([, , drum]) => drum === 1).length < beats, world);
    }
    themes.add(JSON.stringify(hook));
  }
  assert.deepEqual([...meters].sort(), [3, 4, 5, 6]);
  assert.equal(themes.size, worldIds.length);
});

test("solo instruments swell and shorten their approach for connected notes", () => {
  const instruments = new Set(Object.values(scores).map(piece => piece.patches[2]));
  assert.deepEqual([...instruments].sort(), ["cello", "cornet", "flute", "horn", "oboe", "shawm", "viola", "violin"]);
  for (const lead of instruments) {
    const notes: Parameters<Instruments["note"]>[] = [];
    const rack = {
      note: (...args: Parameters<Instruments["note"]>) => notes.push(args),
    } as unknown as Instruments;
    solo(rack, lead, 1, 65, .7, .1, 0, 1, false);
    solo(rack, lead, 1.7, 67, .7, .1, 0, 1, true);
    assert.equal(notes.length, 4);
    for (const [channel, , , duration, , , , attack, hold, , color] of notes) {
      assert.equal(channel, "music");
      assert.ok(duration > .7 && attack! > .01 && hold! > .25);
      assert.ok(color?.open && color.open[0] > 0 && color.open[1] > color.cutoff!);
      assert.ok(color.vibrato && color.drift && color.swell! > 1);
    }
    assert.ok(notes[2][7]! < notes[0][7]!, lead);
  }
});

test("bass stays centred, chimes are sparse and later cycles exchange the lead", () => {
  for (const world of worldIds) {
    const { bars } = scores[world];
    let bells = 0;
    const phrase = (start: number) => {
      const pitches: number[] = [];
      for (let bar = 0; bar < bars.length; bar++) {
        const notes: Parameters<Instruments["note"]>[] = [];
        const rack = {
          note: (...args: Parameters<Instruments["note"]>) => notes.push(args),
          key: (...args: Parameters<Instruments["key"]>) => {
            assert.equal(args[0], "music");
            if (args[6] === "bell") bells++;
          },
        } as unknown as Instruments;
        playBar(rack, world, 0, bar + start, true, false);
        const bass = notes.filter(n => n[6] === "sub");
        assert.ok(bass.length && bass.every(n => n[5] === 0), world);
        pitches.push(...notes.filter(n => n[10]?.vibrato).map(n => n[2]));
        assert.ok(notes.length < 80);
      }
      return pitches;
    };
    const first = phrase(0);
    assert.ok(bells >= 1 && bells <= 2, world);
    assert.notDeepEqual(first, phrase(4 * bars.length), world);
  }
});

test("public recovery across a bar line follows the harmony and leaves the ambient keys alone", () => {
  for (const world of worldIds) {
    const pitches: number[] = [];
    const rack = {
      note: (_: string, _at: number, hz: number) => pitches.push(hz),
      key: () => assert.fail("Unexpected sampled accent in a musical answer"),
    } as unknown as Instruments;
    const beat = 60 / scores[world].tempo;
    new Score(rack, world, 0).respond({ kind: "mend", delay: 0, pan: 0 }, barLength(world) - beat * .85);
    const [first, second] = scores[world].bars;
    assert.deepEqual(pitches, [first[0][1], second[0][2], second[0][3]].map(pitch), world);
  }
});

test("map changes share one outgoing beat, even if the selection changes again before that beat", () => {
  for (const world of worldIds) {
    const transitions: number[] = [];
    const notes: number[] = [];
    const rack = {
      crossfade: (at: number) => transitions.push(at),
      note: (_: string, at: number) => notes.push(at),
      key: (_: string, at: number) => notes.push(at),
    } as unknown as Instruments;
    const epoch = .04;
    const beat = 60 / scores[world].tempo;
    const now = epoch + beat * 2.71;
    const downbeat = new Score(rack, world, epoch).transition(now);
    assert.equal(downbeat, epoch + beat * 3);
    const replacement = new Score(rack, "tide", downbeat).transition(now + .01);
    assert.deepEqual(transitions, [downbeat, downbeat]);
    new Score(rack, "transit", replacement).bar(0, true, true);
    assert.equal(Math.min(...notes), downbeat);
  }
});

test("later phrases thin out before the main tune returns", () => {
  for (const world of worldIds) {
    let pitched = 0;
    const rack = {
      note: () => pitched++, key: () => pitched++, breathe: () => {},
      click: () => assert.fail("Score must not play noise bursts"),
    } as unknown as Instruments;
    const score = new Score(rack, world, 0);
    const bars = scores[world].bars.length;
    const parts: string[] = [];
    const counts: number[] = [];
    for (let i = 0; i < 4 * bars; i++) {
      // A public turn every few bars keeps the timeline active.
      if (i % 7 === 6) score.respond({ kind: "turn", delay: 0, pan: 0 }, i * barLength(world));
      const before = pitched;
      parts.push(score.bar(i, true, false));
      counts.push(pitched - before);
    }
    assert.ok(parts.slice(0, bars).every(p => p === "call"));
    assert.ok(parts.slice(bars, 2 * bars).includes("pulse"));
    assert.ok(parts.slice(2 * bars, 3 * bars).includes("rest"));
    assert.ok(parts.slice(3 * bars).includes("air"));
    const starts = (pass: number) => counts.slice(pass * bars, (pass + 1) * bars).reduce((a, b) => a + b);
    assert.ok(starts(0) > starts(2) && starts(2) > starts(3), world);
    assert.ok(Math.max(...counts) < 100);
  }
});

test("the ensemble breathes on the next eighth, with one reply per phrase and quiet bars", () => {
  for (const world of worldIds) {
    const calls: number[] = [], levels: number[] = [];
    const rack = {
      note: (_: string, time: number) => calls.push(time),
      key: (_: string, time: number) => calls.push(time),
      click: () => {},
      breathe: (_: number, depth: number) => levels.push(depth),
    } as unknown as Instruments;
    const score = new Score(rack, world, .1);
    assert.deepEqual([0, 1, 2, 3].map(k => score.bar(k, true, false)), ["call", "call", "call", "call"]);
    const time = .1 + barLength(world) * 3.1;
    const signal = { kind: "strike" as const, delay: 154, pan: .2 };
    const response = score.respond(signal, time)!;
    assert.equal(response.impact, time + .154);
    assert.equal(response.next, "rest");
    const tick = barLength(world) / scores[world].beats / 2;
    const grid = (response.reply - .1) / tick;
    assert.ok(Math.abs(grid - Math.round(grid)) < 1e-7);
    assert.ok(response.reply > response.impact && response.reply <= response.impact + tick + .091);
    assert.deepEqual(levels, [.54]);
    const count = calls.length;
    for(let i=0; i<32; i++) assert.equal(score.respond(signal, time + i / 1000), undefined);
    assert.equal(calls.length, count);
    assert.equal(score.bar(4, true, false), "rest");
    assert.equal(score.respond({ ...signal, kind: "mend" }, time + 6)?.next, "call");
  }
});
test("music and environmental accents are independent and leave space for long decisions", () => {
  for (const world of worldIds) {
    let keys = 0, contacts = 0;
    const rack = {
      key(channel: string, at: number, midi: number, duration: number) {
        assert.equal(channel, "ambience");
        assert.ok(Number.isFinite(at) && midi >= 48 && midi <= 88 && duration <= 1.2);
        keys++;
      },
      note: () => assert.fail("Unexpected tone with music off"),
      click: () => assert.fail("Unexpected noise with music off"),
    } as unknown as Instruments;
    const score = new Score(rack, world, 0);
    score.bar(0, false, false);
    assert.equal(keys, 0);
    for (let i = 0; i < 11; i++) score.bar(i, false, true);
    assert.equal(keys, 6);

    const music = new Score({
      key(channel: string, at: number, midi: number) {
        assert.equal(channel, "music");
        assert.ok(Number.isFinite(at) && midi >= 28 && midi <= 87);
      },
      note(channel: string, at: number, hz: number) {
        assert.equal(channel, "music");
        assert.ok(Number.isFinite(at) && Number.isFinite(hz));
      },
      click(channel: string, _at: number, _hz: number, seconds: number) {
        assert.equal(channel, "music");
        assert.ok(seconds <= .05);
        contacts++;
      },
    } as unknown as Instruments, world, 0);
    for (let i = 0; i < 32; i++) music.bar(i, true, false);
    assert.ok(contacts <= 64);
    const idle = Math.ceil(60 / barLength(world));
    const longPause = Array.from({length: 8}, (_, i) => music.bar(idle + i, true, false));
    assert.equal(longPause.filter(part => part === "air").length, 6);
    const at = barLength(world) * (idle + 8);
    assert.equal(music.respond({kind: "turn", delay: 0, pan: 0}, at)?.next, "call");
    assert.equal(music.bar(idle + 9, true, false), "call");
  }
});
test("the next arrangement follows public casts, recovery and counters without retriggering a full phrase", () => {
  const replies: number[] = [];
  const rack = {
    note: (_: string, at: number) => replies.push(at),
    breathe: () => {},
  } as unknown as Instruments;
  const score = new Score(rack, "tide", 0);
  for (const [i, family] of (["cast", "restore", "counter"] as const).entries()) {
    const signal = musicalSignal([{bus: "spells", family, skin: "gold", delay: 0, pan: 0}], false)!;
    const answer = score.respond(signal, i * 6 + 2.46);
    assert.equal(answer?.next, ["pulse", "call", "rest"][i]);
  }
  assert.equal(replies.length, 7);
  assert.deepEqual(replies, [...replies].sort((a,b) => a - b));
});
test("cards, spell styles and combat use brief contacts without swept noise", () => {
  let textures = 0;
  const rack = {
    note: () => {},
    contact: (_: string, at: number, _body: string, rate: number) => {
      assert.ok(at >= .4 && rate >= .5 && rate <= 2.1);
      textures++;
    },
    click: (_: string, at: number, hz: number, duration: number) => {
      assert.ok(at >= .4 && hz > 0 && duration <= .06);
    },
  } as unknown as Instruments;
  const point = {pan: 0, delay: 400};
  const cues: Cue[] = [{bus: "combat", amount: 10, firstStrike: true, from: -.5, ...point}];
  for (const action of ["tap", "untap", "draw", "mill", "transfer", "leave", "land", "enter"] as const) {
    cues.push({bus: "cards", action, weight: 2, ...point});
  }
  for (const skin of ["arc", "flame", "gold", "grove", "stone", "ice", "void", "star"] as const) {
    for (const family of ["blast", "cast", "fizzle", "counter", "restore"] as const) {
      cues.push({bus: "spells", family, skin, ...point});
    }
  }
  for (const cue of cues) {
    const before = textures;
    sound(rack, cue, 0, 12);
    if (cue.bus === "cards") assert.ok(textures > before, cue.action);
  }
  assert.ok(textures > 0);
});
test("priority, drawing, taps, speech and stale rows cannot trigger music", () => {
  assert.equal(musicalSignal([], false), undefined);
  assert.equal(musicalSignal([
    { bus: "cards", action: "tap", delay: 0, pan: 0 },
    { bus: "cards", action: "draw", delay: 0, pan: 0 },
    { bus: "voices", figure: "owl", word: "think", delay: 0, pan: 0 },
  ], false), undefined);
  assert.equal(musicalSignal(listen(frame(1), frame(2, [{ ...damage, pub: false }])), false), undefined);
  assert.equal(musicalSignal([], true)?.kind, "turn");
  assert.equal(musicalSignal(listen(frame(1), frame(2, [damage])), true)?.kind, "strike");
});
test("each confirmed trigger in a combined attack gets its own synchronized hit sound", () => {
  const data = JSON.parse(readFileSync(new URL("../../server/animation_cases.json", import.meta.url), "utf8"));
  const { before, after } = data.cases.find((row: Row) => row.id === "raid-bombardment").variants.coalesced;
  const a = frame(1), b = frame(2);
  a.board = { scope: "table", view: before };
  b.board = { scope: "table", view: after };
  const sounds = listen(a, b).filter(cue => cue.bus === "spells" && cue.family === "damage");
  assert.equal(sounds.length, 2);
  assert.deepEqual(sounds.map(cue => cue.contact), ["effect:22-S2", "effect:22-S2/1"]);
  assert.equal(sounds[1].delay - sounds[0].delay, 160);
});

test("an unattributed hit only uses the public recipient and the local style choice", () => {
  const next = frame(2, [damage, damage]);
  next.effects = { damage: "ice" };
  const cues = listen(frame(1, [], [actor]), next);
  assert.deepEqual(cues, [
    { bus: "spells", family: "damage", skin: "ice", weight: 4, delay: 142, pan: 0, contact: "effect:2-damage" },
    { bus: "voices", figure: "fox", word: "hurt", delay: 191, pan: 0, contact: "effect:2-damage" },
  ]);
});
test("no replay from private, old, stale, disconnected, foreign or discontinuous projections", () => {
  const first = frame(1);
  const next = frame(2, [damage]);
  assert.deepEqual(listen(first, frame(2, [{ ...damage, pub: false }])), []);
  assert.deepEqual(listen(frame(1, [damage]), next), []);
  assert.deepEqual(listen(first, frame(3, [damage])), []);
  assert.deepEqual(planAudio(first, next, receipt + 410), []);
  for (const change of [{ principal: "pilot:A" }, { fullSnapshot: true }, { timeline: "rewind" }]) {
    const target = frame(2, [damage]);
    Object.assign(target.board.view, change);
    assert.deepEqual(listen(first, target), []);
  }
  next.observation.online = false;
  assert.deepEqual(listen(first, next), []);
});
test("only a validated stack transition distinguishes counter and fizzle", () => {
  for (const fail of [true, false]) {
    const event = { c: "stack.counter", pub: true, id: 42, motion: { kind: "stack", v: 1, ref: "S4", did_not_resolve: fail } };
    const [cue] = listen(frame(1, [], [actor]), frame(2, [event]));
    assert.equal(cue?.bus === "spells" && cue.family, fail ? "fizzle" : "counter");
    assert.deepEqual(listen(frame(1, [], [{...actor, fd: true}]), frame(2, [event])), []);
    assert.deepEqual(listen(frame(1, [], [actor]), frame(2)), []);
  }
});
test("only the first three contacts of a large wave and one voice are scheduled", () => {
  const full = { ...combat, motion: { ...combat.motion, hits: Array(32).fill(combat.motion.hits[0]) } };
  const before = frame(1), after = frame(2, [full]);
  const cues = listen(before, after);
  assert.equal(cues.filter(c => c.bus === "combat").length, 3);
  assert.equal(cues.filter(c => c.bus === "voices").length, 1);
  assert.equal(cues[0].delay, 464);
  const choose = budget();
  assert.deepEqual(choose(cues, 0), cues);
  assert.deepEqual(choose(cues, 2), []);
  after.animated = false;
  assert.equal(listen(before, after)[0].delay, 0);
  assert.deepEqual(listen(before, frame(2, [{...combat, motion: {...combat.motion, turn: 2}}])), []);
});
test("only a fresh new emote on the current table gets a voice", () => {
  const first = frame(1);
  const second = { ...first, observation: { ...first.observation,
    emotes: [{ id: "1", seat: "B", preset: "laugh" as const, captionUntil: receipt + 200 }] } };
  assert.deepEqual(listen(first, second), [{ bus: "voices", figure: "fox", word: "laugh", delay: 0, pan: 0 }]);
  assert.deepEqual(listen(second, second), []);
  assert.deepEqual(planAudio(first, second, receipt + 300), []);
});
test("public tap changes and draws sound without inspecting a hand", () => {
  const before = frame(1), after = frame(2);
  after.board.view.state.players = { A: { in: 1, bf: [{ id: "A1", n: "Example", tap: 1 }] }, B: { in: 1, life: 40 } };
  assert.deepEqual(listen(before, after), [{bus: "cards", action: "tap", pan: 0, delay: 0}]);
  const draw = { c: "card.draw", id: 13, pub: true, a: "A", motion: { kind: "draw", v: 1, count: 2 } };
  assert.deepEqual(listen(before, frame(2, [draw])), [{bus: "cards", action: "draw", delay: 0, pan: 0, weight: 2}]);
});

test("a public cast can latch one visible target, never a private draft or hidden ref", () => {
  const cast = {id: 10, pub: true, a: "A", c: "stack.cast", motion: {v: 1, kind: "stack", ref: actor.id}};
  const play = (targets: string[]) => {
    const [cue] = listen(frame(1), frame(2, [cast], [{...actor, targets}]));
    assert.equal(cue.bus, "spells");
    if (cue.bus === "spells") return cue.targetPan;
  };
  for (const ref of ["A1", "B"]) assert.equal(play(["hidden", ref]), 0);
  for (const refs of [[], ["hidden"], ["S4"]]) assert.equal(play(refs), undefined);
  assert.deepEqual(listen(frame(1), frame(2, [], [actor])), []);
  assert.deepEqual(listen(frame(1), frame(2, [{...cast, pub: false}], [actor])), []);
  assert.deepEqual(listen(frame(1), frame(2, [cast], [{...actor, fd: 1}])), []);
});
test("a commander landing uses the public arrival, mana and travel time once", () => {
  const entry = {id: 1, pub: true, c: "stack.resolve", a: "A", entry_cues: {v: 1, cards: [{seat: "A", ref: "A2"}]},
    motion: {v: 1, kind: "stack", ref: actor.id, arrival: {ref: "A2", seat: "A", zone: "bf"}}};
  const old = frame(1, [], [actor]);
  const now = frame(2, [entry]);
  now.board.view.state.players = {A: {in: 1, bf: [{id: "A2", n: actor.n, cmd: 1, colors: ["G"], mv: 7}]}};
  now.layout.cards.push({key: "A2", seat: "A", x: 425, y: 100, width: 50, height: 70, card: {id: "A2", name: actor.n}});
  const [cue] = listen(old, now);
  assert.deepEqual(cue, {bus: "cards", action: "enter", pan: 0, commander: true, mana: "G", weight: 1.55, delay: 594, contact: "drop:A2"});
  now.animated = false;
  assert.deepEqual(listen(old, now), [{...cue, delay: 0, contact: undefined}]);
  now.board.view.state.players = {A: {in: 1, bf: [{id: "A2", n: "?", fd: 1}]}};
  assert.deepEqual(listen(old, now), []);
});
test("a public graveyard move is only a sacrifice when the public record explicitly says so", () => {
  const card = {id: "A1", n: "Example"};
  const move = {id: 4, c: "zone.move", pub: true, motion: {v: 1, kind: "depart", ref: "A1", to: "gy", seat: "A"}};
  const cost = {id: 5, c: "cost.sacrifice", pub: true, cards: [card]};
  function play(events: Row[], face: Row = card) {
    const after = frame(2, events);
    after.board.view.state.players = {A: {in: 1, bf: [], gy: [face]}};
    return listen(frame(1), after);
  }
  const neutral = [{bus: "cards", action: "leave", pan: 0, delay: 0}];
  const sacrifice = [{...neutral[0], action: "sacrifice"}];
  assert.deepEqual(play([move]), neutral);
  assert.deepEqual(play([move, {...cost, pub: false}]), neutral);
  assert.deepEqual(play([move, cost]), sacrifice);
  assert.deepEqual(play([{...cost, c: "choice.sacrifice"}]), sacrifice);
  assert.deepEqual(play([move, cost], {...card, fd: 1}), []);
  assert.deepEqual(play([{...cost, pub: false}]), []);
  assert.deepEqual(play([{...cost, cards: [{id: "A2", n: "Other"}]}]), []);
  assert.equal(musicalSignal(play([move, cost]), false)?.kind, "break");
});
test("exile, destruction and mass damage each retain one impact for a full public wave", () => {
  for (const count of [1, 30]) {
    const cards = Array.from({length: count}, (_, i) => ({id: "A" + i, n: "Example"}));
    const before = frame(1);
    before.board.view.state.players = {A: {in: 1, bf: cards}};
    for (const pile of ["gy", "ex"] as const) {
      const events = cards.map((card, i) => ({id: i + 1, pub: true, c: pile === "ex" ? "permanent.exile" : "permanent.destroyed",
        motion: {v: 1, kind: "depart", ref: card.id, seat: "A", to: pile}}));
      const after = frame(2, events);
      after.board.view.state.players = {A: {in: 1, bf: [], [pile]: cards}};
      const cues = listen(before, after);
      const family = pile === "ex" ? (count === 1 ? "exile" : "banish") : (count === 1 ? "destroy" : "sweep");
      assert.deepEqual(cues.map(c => c.bus === "spells" && c.family), [family]);
      after.animated = false;
      assert.equal(listen(before, after)[0].delay, 0);
    }
    const hits = cards.map(card => ({recipient: {kind: "card", ref: card.id}, amount: 3}));
    const after = frame(2, [{...damage, c: "effect.damage.fixed_set", motion: {...damage.motion, hits}}]);
    after.board.view.state.players = before.board.view.state.players;
    assert.deepEqual(listen(before, after).map(c => c.bus === "spells" && c.family), [count === 1 ? "damage" : "blast"]);
  }
});
test("a confirmed volley gives every hit an independent overlapping contact on the public clock", () => {
  for (const count of [1, 90, 118, 512]) {
    const spacing = count > 118 ? 23.5 : 82;
    const hits = Array.from({length:count}, (_,i) => ({
      at: 760 + i * spacing, seat: i < 38 ? "B" : "C", first: i === 0 || i === 38, end: i === 37 || i === count - 1,
    }));
    let cursor = 0, elapsed = 0;
    while (cursor < hits.length) {
      const batch = volleyWindow(hits, cursor, elapsed);
      assert.ok(batch.ready.length <= 12);
      for (const row of batch.ready) {
        assert.equal(row.index, cursor++);
        assert.ok(Math.abs(elapsed + row.delay * 1000 - row.hit.at) < .01);
        assert.ok(row.level > 0 && row.level <= 1);
      }
      assert.equal(batch.cursor, cursor);
      assert.equal(volleyWindow(hits, cursor, elapsed).ready.length, 0);
      if (batch.wait === undefined) break;
      elapsed += batch.wait + 12;
    }
    assert.equal(cursor, count);
    assert.equal(volleyWindow(hits, 0, 20000).ready.length, 0);
  }
});

test("a late first commit still plays the opening impact once without replaying an old volley", () => {
  const hits = [760, 968, 1116].map((at, i) => ({at, seat:"B", first:i===0, end:i===2}));
  const first = volleyWindow(hits, 0, 819);
  assert.deepEqual(first.ready.map(r => r.index), [0,1]);
  assert.equal(first.ready[0].delay, .003);
  assert.deepEqual(volleyWindow(hits, first.cursor, 970).ready.map(r => r.index), [2]);
  assert.deepEqual(volleyWindow(hits, 0, 2000).ready, []);
});

test("a new direct damage impact can overlap a previous spell", () => {
  const choose = budget();
  const cue: Cue = { bus:"spells", family:"damage", skin:"arc", pan:0, delay:0 };
  assert.deepEqual(choose([cue], 10), [cue]);
  assert.deepEqual(choose([cue], 92), [cue]);
  assert.deepEqual(choose([cue], 92), []);
});

test("all emotes use short material sounds on the character channel", () => {
  for (const figure of figures) for (const word of presets) {
    const layers: unknown[][] = [];
    const play = (...args:unknown[]) => layers.push(args);
    speak({ key:play, contact:play } as unknown as Instruments, 4, figure, word, .2, 9);
    assert.ok(layers.length >= 2 && layers.length <= 5);
    for (const [bus, when] of layers) {
      assert.equal(bus, "voices");
      assert.ok(Number(when) >= 4 && Number(when) < 4.5);
    }
  }
});

test("an invitation batch rings once, with silent initial, reconnect, expired and unavailable rows", () => {
  const inbox = invitationArrivals();
  const now = Date.parse("2026-12-12T10:00:00Z");
  const seat = {id: "one", host_name: "Host", format_profile: "commander_duel", kind: "seat" as const,
    expires_at: "2026-12-12T10:05:00Z"};
  const watch = {...seat, id: "two", kind: "watch" as const};
  assert.equal(inbox.update([seat], true, now), false);
  assert.equal(inbox.update([seat, watch, {...seat, id: "three"}], true, now), true);
  assert.equal(inbox.update([watch, seat], true, now), false);
  assert.equal(inbox.update([], true, now), false);
  assert.equal(inbox.update([watch], true, now), false);
  inbox.reset();
  assert.equal(inbox.update([{...seat, id: "reconnect"}], true, now), false);
  assert.equal(inbox.update([{...seat, id: "old", expires_at: new Date(now).toISOString()}], true, now), false);
  assert.equal(inbox.update([{...seat, id: "empty", expires_at: ""}], true, now), false);
  assert.equal(inbox.update([{...seat, id: "disabled"}], false, now), false);
  assert.equal(inbox.update([{...seat, id: "disabled"}], true, now), false);
  assert.equal(inbox.update([{...watch, id: "new"}], true, now), true);
});

test("a dying attacker shares a single impact clock with the blocker, ahead of destruction", () => {
  const old = frame(8);
  old.board.view.state.combat = { atk: { B27: "A" } };
  const cards = [{ id: "B27" }, { id: "A1" }];
  const damage = { ...combat, cards, motion: { ...combat.motion,
    hits: [{recipient: { kind: "card", ref: "A1" }, amount: 2}] } };
  const death = { c:"permanent.destroyed", id:10, pub:true, cards, motion:{kind:"depart", v:1, ref:"B27", to:"gy", seat:"B"} };
  const contact = (f: Hearing) => listen(old, f).find(c => c.bus === "combat")?.contact;
  assert.equal(contact(frame(9, [damage,death])), "effect:clash-9");
  assert.equal(contact(frame(9, [damage,{...death,pub:false}])), undefined);
  assert.equal(contact(frame(9, [damage,{...death,cards:cards.slice(0,1)}])), undefined);
  assert.equal(contact(frame(10, [damage,death])), undefined);
});

test("the landing voice waits for the painted frame even if the flight mounted late", async () => {
  const css = Object.getOwnPropertyDescriptor(globalThis, "CSS");
  Object.defineProperty(globalThis, "CSS", { configurable: true, value: { escape: String } });
  let frame: (() => void) | undefined;
  let loaded = false;
  const field = Object.assign(new EventTarget(), {
    ownerDocument: { defaultView: { document: {hidden:false}, requestAnimationFrame(f:()=>void){ frame=f;return 1; }, cancelAnimationFrame(){ frame=undefined; }}},
    querySelector: () => loaded ? {} : null,
  });
  const calls: Cue[] = [];
  const queue = contactQueue(field as unknown as HTMLElement, cue => calls.push(cue));
  const cue = {bus:"cards",action:"land",delay:3,pan:0,contact:"drop:A3"} as const;
  const land = () => field.dispatchEvent(new CustomEvent("meridian-touchdown", {detail:"A3"}));
  try {
    queue.send(cue);
    loaded = true;
    await new Promise(resolve => setTimeout(resolve, 14));
    land(); land();
    assert.equal(calls.length, 0);
    frame!();
    assert.deepEqual(calls, [{ ...cue, delay: 0 }]);
    queue.send(cue); land(); queue.clear();
    assert.equal(frame, undefined);
    assert.equal(calls.length, 1);
    // With no flight, play on the first paint instead of a phantom landing.
    loaded = false;
    queue.send({ ...cue, delay: 620 });
    const paint = frame as (() => void) | undefined;
    paint!();
    assert.equal(calls.length, 2);
  } finally {
    queue.dispose();
    if (css) Object.defineProperty(globalThis, "CSS", css);
    else Reflect.deleteProperty(globalThis, "CSS");
  }
});

test("renderer contacts release only matching public effects and reactions once", async () => {
  const field = new EventTarget();
  const calls: Cue[] = [];
  const queue = contactQueue(field as HTMLElement, cue => calls.push(cue));
  const mark = (phase: string, key = "3-S1") =>
    field.dispatchEvent(new CustomEvent("meridian-resolution-marker", {detail: {phase, key}}));
  const cue = {bus: "spells", family: "damage", skin: "flame", pan: .2, delay: 4, contact: "effect:3-S1"} as const;
  try {
    mark("impact");
    mark("start");
    queue.send(cue);
    queue.send({bus: "voices", word: "hurt", figure: "fox", pan: .2, delay: 53, contact: cue.contact});
    mark("impact", "4-S1");
    await new Promise(resolve => setTimeout(resolve, 14));
    assert.equal(calls.length, 0);
    mark("impact");
    mark("impact");
    assert.deepEqual(calls.map(c => [c.bus, c.delay]), [["spells", 0], ["voices", 49]]);
    queue.send(cue);
    mark("cancel");
    mark("impact");
    queue.send(cue);
    queue.clear("spells");
    mark("impact");
    assert.equal(calls.length, 2);
    queue.send(cue);
    await new Promise(resolve => setTimeout(resolve, 14));
    assert.equal(calls.length, 3);
    queue.send(cue);
    queue.dispose();
    mark("impact");
    assert.equal(calls.length, 3);
  } finally {
    queue.dispose();
  }
});
test("static combat has no flight reservation and a public strike shares its cue key with the reaction", () => {
  const before = frame(1), after = frame(2, [combat]);
  assert.deepEqual(listen(before, after).map(c => c.contact), ["strike:9/0", "strike:9/0"]);
  after.animated = false;
  assert.deepEqual(listen(before, after).map(c => c.contact), [undefined, undefined]);
});

test("each reviewed cue has a non-overlapping mono region, headroom and a bounded delay", () => {
  const bytes = readFileSync(new URL("../src/tabletop/audio/takes.wav", import.meta.url));
  assert.equal(bytes.toString("ascii", 0, 4), "RIFF");
  assert.equal(bytes.toString("ascii", 8, 12), "WAVE");
  assert.equal(bytes.readUInt16LE(22), 1);
  assert.equal(bytes.readUInt32LE(24), 32000);
  assert.equal(bytes.readUInt16LE(34), 16);
  const data = bytes.indexOf("data") + 8;
  assert.equal(Object.keys(takes).length, 51);
  let end = 0;
  for (const [name, [start, length, delay]] of Object.entries(takes)) {
    assert.ok(start >= end && delay >= 0 && delay <= 180, name);
    end = start + length;
    assert.ok(data + 2 * end <= bytes.length);
    let peak = 0;
    for (let i = start; i < end; i++) peak = Math.max(peak, Math.abs(bytes.readInt16LE(data + 2 * i)));
    assert.ok(peak > 300 && peak < 28000, name);
  }
  // A tap turns in 385 ms. Leave room for one frame either side of the midpoint.
  const [first, frames, offset] = takes.tap;
  let best = 0, time = 0;
  for (let i = 0; i < frames; i += 160) {
    let power = 0;
    for (let j = i; j < Math.min(frames, i + 160); j++) {
      power += bytes.readInt16LE(data + 2 * (first + j)) ** 2;
    }
    if (power > best) { best = power; time = offset + i / 32; }
  }
  assert.ok(Math.abs(time - 192.5) < 18, String(time));
});

test("the shared output leaves quiet audio intact and ducks only the bed while speaking", () => {
  const changes: number[][] = [];
  const bus = { curve: new Float32Array(), connect() { return this; } };
  const bed = { connect() { return bus; }, gain: { setTargetAtTime(...args: number[]) { changes.push(args); } } };
  const ctx = { currentTime: 1, createGain: () => bed, createWaveShaper: () => bus } as unknown as BaseAudioContext;
  assert.equal(output(ctx), output(ctx));
  assert.equal(speakOverTable(ctx, true), bus);
  speakOverTable(ctx, false, 4);
  assert.deepEqual(changes, [[.25, 1, .027], [1, 4, .21]]);
  assert.equal(bus.curve[2048], 0);
  assert.equal(bus.curve[2560], .25);
  for (const x of bus.curve) assert.ok(Math.abs(x) <= .361);
});

test("recorded scores stay on the sample grid through the last-to-first overlap", () => {
  const song = { world: "grove" as const, release: "1324354657687980", title: "Fixture",
    tempo: 110, sampleRate: 44100, lead: 4410, parts: [44101, 91355, 77003] };
  assert.ok(validRecording(song, "grove"));
  assert.ok(!validRecording(song, "tide"));
  assert.ok(!validRecording({ ...song, parts: [1, -1] }, "grove"));
  assert.ok(!validRecording({ ...song, release: "bad" }, "grove"));
  let at = 0, elapsed = 0;
  for (let i = 0; i < 1024; i++) {
    const a = sequenceWindow(song, at, .3, elapsed);
    elapsed += song.parts[at];
    at = a.next;
    const b = sequenceWindow(song, at, .3, elapsed);
    assert.ok(Math.abs(a.start + a.duration - b.start - joinSeconds) < 1e-9);
    assert.equal(a.offset, .1);
  }
});

test("arrival shares only the opening download unless the first section is short", (t) => {
  const requests: string[] = [];
  t.mock.method(globalThis, "fetch", async (url: string) => {
    requests.push(url);
    return new Response("sample");
  });
  const song = { world: "grove" as const, title: "Test", release: "1234567890123456", tempo: 90,
    lead: 4410, sampleRate: 44100, parts: [17 * 44100, 17 * 44100] };
  warmIntro(song);
  warmIntro(song);
  assert.deepEqual(requests, ["/assets/score/grove/1234567890123456/0.mp3"]);
  warmIntro({ ...song, parts: [44100, 44100] });
  assert.equal(requests.length, 2);
  assert.equal(requests[1], "/assets/score/grove/1234567890123456/1.mp3");
});

test("changing maps or choosing quiet drops obsolete intro downloads", (t) => {
  const signals: AbortSignal[] = [];
  t.mock.method(globalThis, "fetch", async (_url: string, options: RequestInit) => {
    signals.push(options.signal!);
    return new Response("sample");
  });
  const song = { world: "forge" as const, title: "Test", release: "0234567890123456", tempo: 90,
    lead: 4410, sampleRate: 44100, parts: [17 * 44100, 17 * 44100] };
  warmIntro(song);
  warmIntro({ ...song, world: "tide" });
  assert.deepEqual(signals.map(signal => signal.aborted), [true, false]);
  warmIntro();
  assert.equal(signals[1].aborted, true);
  warmIntro(song);
  assert.equal(signals.length, 3);
  warmIntro();
});

test("every table has a dedicated local instrumental with a complete loop", () => {
  const versions = new Set<string>();
  for (const world of worldIds) {
    const url = new URL("../src/tabletop/audio/recordings/" + world + ".json", import.meta.url);
    const value: unknown = JSON.parse(readFileSync(url, "utf8"));
    assert.ok(validRecording(value, world), world);
    assert.ok(!versions.has(value.release), world);
    versions.add(value.release);
    let duration = 0;
    for (const [index, samples] of value.parts.entries()) {
      const mp3 = new URL("../public/assets/score/" + world + "/" + value.release + "/" + index + ".mp3", import.meta.url);
      const size = statSync(mp3).size;
      assert.ok(size > 50000 && size <= 1_200_000, world);
      duration += samples / value.sampleRate;
    }
    assert.ok(duration >= 240 && duration <= 360, world);
  }
  assert.equal(versions.size, 22);
});
