import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const repo = resolve(process.argv[2] ?? ".");
const benchmark = process.argv.includes("--benchmark");
const projection = benchmark || process.argv.includes("--projection");
const web = resolve(repo, "web");
const resolveWeb = createRequire(resolve(web, "package.json"));
const { createServer } = await import(pathToFileURL(resolveWeb.resolve("vite")).href);
const { chromium } = resolveWeb("playwright");
const server = await createServer({
  root: web,
  configFile: resolve(web, "vite.config.ts"),
  logLevel: "error",
  server: { host: "127.0.0.1", port: 0, open: false },
});

try {
  await server.listen();
  const address = server.httpServer.address();
  const settings = { headless: true };
  if (process.env.NULL_PRIORITY_CHROMIUM_CHANNEL) settings.channel = process.env.NULL_PRIORITY_CHROMIUM_CHANNEL;
  const browser = await chromium.launch(settings);
  try {
    const page = await browser.newPage();
    // A same-origin asset avoids initializing an authenticated game room.
    const origin = `http://127.0.0.1:${address.port}`;
    await page.goto(origin + "/src/styles.css");
    const result = await page.evaluate(async ({ benchmark, projection }) => {
      const native = await import("/src/nativeBrowserRules.ts");
      const choices = await import("/src/choices.ts");
      const references = {
        control: "refs", name: "picks", label: "References", distinct: true,
        minimum: 2, maximum: 2, allowed_cardinalities: [2], legal_refs: ["a", "b", "c"],
        subset_maxima: [{ refs: ["a", "b"], maximum: 1 }], maximal_refs: ["a", "b", "c"],
      };
      const referenceCases = [
        [references, ["a"]],
        [references, ["a", "c"]],
        [references, ["a", "a", "unavailable"]],
        [{ ...references, allowed_cardinalities: ["2"] }, ["a", "c"]],
        [{ ...references, subset_maxima: [{ refs: ["b"] }] }, ["a", "c"]],
      ];
      const referenceErrors = () => referenceCases.map(([field, picks]) =>
        choices.validateChoices({ v: 1, fields: [field], submit_label: "Submit" }, { picks }),
      );
      const fallbackReferenceErrors = referenceErrors();
      const active = await native.initializeNativeBrowserRules();
      const api = await import("/src/api.ts");
      const automation = await import("/src/tableAutomation.ts");
      const table = await import("/src/tablePresentation.ts");
      const codes = automation.PRIORITY_STOPS.map(({ id }) => id);
      const captions = automation.PRIORITY_STOPS.map(({ label }) => label);
      const acknowledged = { stack: ["first"], graveyard: "original", graveyardStack: [] };
      const changed = { stack: ["second", "first"], graveyard: "after", graveyardStack: ["second"] };
      const labels = {
        active,
        status: ["active", "paused", "waiting", "complete", "other"].map(
          (value) => native.nativeDisplayRule("statusLabel", value)
        ),
        room: ["commander_duel", "commander_multiplayer", "other"].map(
          (value) => native.nativeDisplayRule("roomFormat", value)
        ),
        unsupportedString: native.nativeDisplayRule("roomFormat", String.fromCharCode(0xd800)),
        openBlock: api.gameOpenBlockLabel("game_rules_build_required"),
        nativeOpenBlock: native.nativeDisplayRule("gameOpenBlockLabel", "saved_game_unavailable"),
        draft: native.nativeDisplayRule("draftKey", "pilot-β"),
        nativeStack: native.nativeRemainsOfCapturedStack(["top", "lower"], ["lower"]),
        stack: automation.remainsOfCapturedStack(["top", "lower"], ["top"]),
        sparseFallback: native.nativeRemainsOfCapturedStack(["top"], new Array(1)),
        seats: table.orderedTableSeats(["\uE000", "A", "😀"], "A"),
        nativeSeats: native.nativeOrderedTableSeats(["C", "A", "B"], "B"),
        selection: table.isMandatorySelection("mulligan.bottom"),
        nativeSelection: native.nativeMandatorySelection("priority"),
        nativePriority: native.nativeSelectedPriorityStop("combat", "combat_damage", true, 1,
          ["first_strike_damage"], false, true, codes, captions),
        priority: automation.selectedPriorityStop("end", "end_step", false, 0, ["before_my_turn"], true),
        emptyPriority: automation.selectedPriorityStop("combat", "declare_attackers", false, 0,
          ["declare_attackers"], false, false),
        nativeYield: native.nativeTurnYieldProgress("game", "pilot", 2, "game", 3, "pilot"),
        turnYield: automation.turnYieldProgress({gameId: "game", seat: "pilot", startedTurn: 2, releasedPoint: null},
          "game", 3, "other"),
        nativeActivity: native.nativePriorityActivityHold(acknowledged.stack, changed.stack, "original", "after", [],
          changed.graveyardStack, true, true),
        activity: automation.priorityActivityHold(acknowledged, changed, {stack: true, graveyard: false}),
        nativeReferenceIssues: native.nativeReferenceSelectionIssues(
          ["a", "a", "unavailable"], ["a", "b", "c"], ["c"], true, 2, 2, [2], [{ refs: ["a", "b"], maximum: 1 }],
        ),
        fallbackReferenceErrors,
        nativeReferenceErrors: referenceErrors(),
      };
      if (!projection) return labels;
      const protocol = await import("/src/protocol.ts");
      const state = { cards: [{ id: "one" }, { id: "two" }], retained: { public: true } };
      const operations = [
        { op: "remove", path: "/cards/0" },
        { op: "add", path: "/cards/-", value: { id: "three" } },
        { op: "add", path: "/cards/0/~1~0", value: true },
        { op: "add", path: "/cards/0/__proto__", value: { own: true } },
      ];
      const patched = native.nativeProjectionPatch(state, operations);
      const reference = protocol.applyPatch(state, operations);
      const rootRemoved = native.nativeProjectionPatch(state, [{ op: "remove", path: "" }]);
      const unusualIndex = native.nativeProjectionPatch(state, [{ op: "remove", path: "/cards/-1" }]);
      const ownLiteralKey = Object.hasOwn(patched.cards[0], "__proto__")
        && Object.getPrototypeOf(patched.cards[0]) === Object.prototype;
      const nativeMatchesReference = JSON.stringify(patched) === JSON.stringify(reference);
      const reusesBranch = patched.retained === state.retained;
      const leavesInputUntouched = state.cards.length === 2 && state.cards[0].id === "one"
        && !Object.hasOwn(state.cards[1], "/~");

      const hash = async (json) => {
        const bytes = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(json)));
        return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("").slice(0, 20);
      };
      const common = { v: "3.0", principal: "pilot:public-test", decision: null, defs: [], events: [] };
      const first = await protocol.ingestPacket(null, {
        ...common, mode: "full", pkt: 1, view_revision: 1,
        view: await hash(JSON.stringify(state)), state,
      });
      let nativeCopies = 0;
      const fromEntries = Object.fromEntries;
      let second;
      try {
        Object.fromEntries = (entries) => {
          nativeCopies++;
          return fromEntries(entries);
        };
        second = await protocol.ingestPacket(first, {
          ...common, mode: "delta", pkt: 2, view_revision: 2, base: first.viewHash,
          view: await hash('{"cards":[{"/~":true,"__proto__":{"own":true},"id":"two"},{"id":"three"}],"retained":{"public":true}}'),
          patch: operations,
        });
      } finally {
        Object.fromEntries = fromEntries;
      }
      let timings;
      if (benchmark) {
        const fixture = {
          table: { name: "benchmark" },
          players: {
            a: { life: 40, battlefield: Array.from({ length: 40 }, (_, id) => ({ id, power: 2, tapped: false })) },
            b: { life: 40, battlefield: Array.from({ length: 40 }, (_, id) => ({ id, power: 3, tapped: false })) },
          },
        };
        const edits = [
          { op: "replace", path: "/players/a/battlefield/1/tapped", value: true },
          { op: "replace", path: "/players/b/battlefield/4/power", value: 2 },
          { op: "replace", path: "/players/a/life", value: 38 },
          { op: "replace", path: "/players/b/life", value: 37 },
        ];
        const run = (apply) => {
          const start = performance.now();
          for (let index = 0; index < 2_000; index++) apply(fixture, edits);
          return (performance.now() - start) / 2_000;
        };
        run(protocol.applyPatch);
        run(native.nativeProjectionPatch);
        timings = [];
        for (let iteration = 0; iteration < 8; iteration++) {
          const writers = iteration % 2
            ? { wasm: native.nativeProjectionPatch, js: protocol.applyPatch }
            : { js: protocol.applyPatch, wasm: native.nativeProjectionPatch };
          timings.push(Object.fromEntries(Object.entries(writers).map(([name, apply]) => [name, run(apply)])));
        }
      }
      return {
        ...labels,
        nativeMatchesReference,
        rootRemoved,
        unusualIndex,
        ownLiteralKey,
        reusesBranch,
        leavesInputUntouched,
        packetAppliedThroughWasm: nativeCopies > 0 && second.state.retained === first.state.retained
          && Object.isFrozen(second.state.cards) && Object.hasOwn(second.state.cards[0], "__proto__"),
        timings,
      };
    }, { benchmark, projection });
    assert.equal(result.active, true);
    assert.deepEqual(result.status, ["Playing", "Paused", "Delayed view warming", "Complete", "Ended"]);
    assert.deepEqual(result.room, ["Commander duel", "Commander table", "Commander"]);
    assert.equal(result.unsupportedString, undefined);
    assert.equal(result.openBlock, "Original rules build required");
    assert.equal(result.nativeOpenBlock, "Saved game unavailable");
    assert.equal(result.draft, "quorune:table-settings-draft:pilot-β");
    assert.equal(result.nativeStack, true);
    assert.equal(result.stack, false);
    assert.equal(result.sparseFallback, undefined);
    assert.deepEqual(result.seats, ["😀", "\uE000", "A"]);
    assert.deepEqual(result.nativeSeats, ["C", "A", "B"]);
    assert.equal(result.selection, true);
    assert.equal(result.nativeSelection, false);
    assert.equal(result.nativePriority, "After first-strike damage");
    assert.equal(result.priority, "End step before your turn");
    assert.equal(result.emptyPriority, undefined);
    assert.equal(result.nativeYield, "returned");
    assert.equal(result.turnYield, "passing");
    assert.equal(result.nativeActivity, "Graveyard activity");
    assert.equal(result.activity, "New object on the stack");
    assert.deepEqual(result.nativeReferenceIssues, ["cardinality", "distinct", "maximum", "unavailable", "subset"]);
    assert.deepEqual(result.nativeReferenceErrors, result.fallbackReferenceErrors);
    assert.deepEqual(result.nativeReferenceErrors[0], [
      "References requires 2 selection(s).",
      "References requires at least 2 selection(s).",
      "References must include another eligible permanent while a selection slot remains.",
    ]);
    assert.deepEqual(result.nativeReferenceErrors[1], []);
    if (projection) {
      assert.equal(result.rootRemoved, null);
      assert.equal(result.unusualIndex, undefined);
      for (const key of ["nativeMatchesReference", "ownLiteralKey", "reusesBranch", "leavesInputUntouched", "packetAppliedThroughWasm"]) {
        assert.equal(result[key], true, key);
      }
    }
    console.log(projection
      ? "Headless Chromium verified display functions and normal WebAssembly projection ingest"
      : "Headless Chromium verified application WebAssembly display functions");
    if (result.timings) {
      console.log(JSON.stringify({ patch_milliseconds_per_call: result.timings }, null, 2));
    }
  } finally {
    await browser.close();
  }
} finally {
  await server.close();
}
