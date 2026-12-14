import { readFileSync } from "node:fs";
import { instructions } from "../src/tutorials/gameplay/guideText.ts";
import { test } from "node:test";
import assert from "node:assert/strict";
import { isDeckRoute, parseLobbyRoute } from "../src/lobbyRoutes.ts";
import { pairings, starterInput, starters } from "../src/tutorials/starters.ts";

test("lesson routes stay separate from editable decks and reject unknown chapters", () => {
  assert.deepEqual(parseLobbyRoute("#/tutorials"), { kind: "tutorials" });
  for (const course of ["editor", "gameplay", "board", "match"]) {
    const route = parseLobbyRoute("#/tutorials/" + course);
    assert.deepEqual(route, { kind: "tutorials", course });
    assert.equal(isDeckRoute(route), false);
  }
  assert.deepEqual(parseLobbyRoute("#/tutorials/match/auto"), { kind: "lobby" });
});

test("each seat gets a different starter and a complete, independent mainboard", () => {
  assert.equal(starters.length, 4);
  for (const deck of starters) {
    const entries = deck.list.split("\n");
    assert.equal(entries.reduce((n, line) => n + parseInt(line, 10), 0), 99);
    const cards = entries.map(line => line.replace(/^\d+ /, ""));
    assert.equal(new Set(cards).size, cards.length);
    assert.ok(!cards.includes(deck.commander));
    assert.ok(entries.every(line => /^1 /.test(line) || /^\d+ (Mountain|Plains|Forest|Island)$/.test(line)));
    assert.throws(() => pairings(deck, deck, 2));
    const bot = starterInput(deck);
    assert.equal(bot.model, "gpt-6.3-astra");
    assert.equal(bot.reasoning_effort, "low");
    assert.equal(bot.ultrafast, false);
    assert.equal(bot.saved_deck_id, undefined);
    assert.equal(bot.replace_own_seat, undefined);
    for (const opponent of starters.filter(candidate => candidate !== deck)) {
      assert.deepEqual(pairings(deck, opponent, 2), [deck, opponent]);
      const four = pairings(deck, opponent, 4);
      assert.equal(four[0], deck);
      assert.equal(new Set(four.map(d => d.commander)).size, 4);
    }
  }
});

test("both live courses ship a timed, voiced clip for every instruction", () => {
  const root = new URL("../src/tutorials/", import.meta.url);
  const board = JSON.parse(readFileSync(new URL("board/script.json", root), "utf8"));
  const timings = JSON.parse(readFileSync(new URL("guideTimings.json", root), "utf8"));
  const lines = { ...instructions, ...board };
  assert.deepEqual(Object.keys(timings).sort(), Object.keys(lines).sort());
  for (const [key, clip] of Object.entries(timings) as [string, {duration:number; words:{start:number;end:number;text:string}[]}][]) {
    assert.ok(readFileSync(new URL("../../public/meridian-audio/guide/"+key+".mp3", root)).length > 1000);
    assert.ok(clip.duration > 0 && clip.words.length > 0, key);
    let last = 0;
    for (const word of clip.words) {
      assert.ok(word.start >= last && word.start <= word.end && word.end <= clip.duration, key);
      last = word.end;
    }
  }
});
