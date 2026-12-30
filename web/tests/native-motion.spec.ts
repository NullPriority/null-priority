import { expect, test, type Browser, type Page } from "@playwright/test";
import { clickMove, projectedPacket, startPlaytestPod } from "./support/playtest";
import { startRoomGame } from "./support/startup";
import { chooseVisibleRef, nativeMotionMove, nativeMotionPasses, observedCues, watchMotion } from "./support/nativeMotionWitness";

function fixtureSeed(caseName: "bolt" | "raid") {
  const seeds = JSON.parse(process.env.NP_NATIVE_MOTION_SEEDS ?? "{}");
  const seed = seeds[caseName];
  if (!Number.isSafeInteger(seed) || seed < 1) throw new Error(`Missing verified opening seed for ${caseName}`);
  return seed;
}

async function startMotionRoom(browser: Browser, seed: number, lists: [string, string]) {
  const traces = new Map<Page, ReturnType<typeof watchMotion>>();
  const room = await startPlaytestPod(browser, [
    { commander: "The Lady of the Mountain", cards: lists[0] },
    { commander: "Jedit Ojanen", cards: lists[1] },
  ], seed, undefined, undefined, async page => {
    traces.set(page, watchMotion(page));
    await page.route("**/api/v1/cards/*/image**", route => route.abort());
  }, undefined, undefined, undefined, async page => {
    await clickMove(page, page.getByRole("button", { name: /^Keep/ }).first());
  }, "flat", async host => {
    await host.getByRole("checkbox", { name: "Experimental native rules" }).check();
    await startRoomGame(host, "A");
  });
  return { ...room, traces, pilots: room.pages as [Page, Page] };
}

function mainFor(seat: string, turn: number) {
  return (packet: Awaited<ReturnType<typeof projectedPacket>>) => packet.state.turn.active === seat
    && packet.state.turn.phase === "precombat_main" && packet.state.turn.number === turn;
}

function effectHit(row: Record<string, any>, kind: "seat" | "card", ref: string, amount: number) {
  return row.c === "effect.damage" && row.motion?.kind === "effect_damage"
    && row.motion.hits.some((hit: any) => hit.amount === amount && hit.recipient.kind === kind && hit.recipient.ref === ref);
}

test.describe("authorized native tabletop motion", () => {
  test.skip(!process.env.NP_NATIVE_MOTION_SEEDS, "requires the separately verified motion fixture seeds and adapter");

  test("paid Bolt links the actual stack resolution, damage and public departure for both controllers", async ({ browser }) => {
    const room = await startMotionRoom(browser, fixtureSeed("bolt"), ["98 Mountain\n1 Lightning Bolt", "98 Island\n1 Flying Men"]);
    const [a, b] = room.pilots;
    try {
      await nativeMotionPasses(room.pilots, mainFor("A", 1));
      await nativeMotionMove(room.pilots, a, "play_land", "Play Mountain");
      await nativeMotionPasses(room.pilots, mainFor("B", 2));
      await nativeMotionMove(room.pilots, b, "play_land", "Play Island");
      await nativeMotionMove(room.pilots, b, "activate", "Activate Island");
      await nativeMotionMove(room.pilots, b, "cast", "Cast Flying Men");
      await nativeMotionPasses(room.pilots, packet => packet.state.players.B.bf.some((row: any) => row.n === "Flying Men"));
      await nativeMotionPasses(room.pilots, packet => packet.decision?.actor === "A");
      const flying = (await projectedPacket(a)).state.players.B.bf.find((row: any) => row.n === "Flying Men").id;
      await nativeMotionMove(room.pilots, a, "activate", "Activate Mountain");
      await nativeMotionMove(room.pilots, a, "cast", "Cast Lightning Bolt", offer => chooseVisibleRef(offer, flying));
      const bolt = (await projectedPacket(a)).state.stack.find((row: any) => row.n === "Lightning Bolt").id;
      for (const pilot of room.pilots) {
        await expect.poll(async () => {
          const trace = await observedCues(pilot, room.traces.get(pilot)!);
          return trace.some(beat => !beat.full && beat.stack.some(cue => cue.kind === "enter" && cue.ref === bolt));
        }).toBe(true);
      }
      await nativeMotionPasses(room.pilots, packet => packet.state.players.B.gy.some((row: any) => row.n === "Flying Men"));

      for (const pilot of room.pilots) {
        const frames = room.traces.get(pilot)!;
        await expect.poll(async () => {
          const trace = await observedCues(pilot, frames);
          const hit = trace.find(beat => beat.events.some(row => effectHit(row, "card", flying, 3)));
          return Boolean(hit
            && !hit.full && hit.stack.some(cue => cue.kind === "resolve" && cue.ref === bolt && cue.arrival?.zone === "gy")
            && hit.events.some(row => (row.motion as any)?.kind === "depart" && (row.motion as any)?.ref === flying)
            && trace.every(beat => beat.granted === null || beat.principal === `pilot:${beat.granted}`));
        }).toBe(true);
      }
    } finally {
      await Promise.all(room.contexts.map(ctx => ctx.close()));
    }
  });

  test("Raid Bombardment's real attack trigger preserves the public source and exact noncombat hit", async ({ browser }) => {
    const room = await startMotionRoom(browser, fixtureSeed("raid"),
      ["97 Mountain\n1 Raging Goblin\n1 Raid Bombardment", "99 Island"]);
    const [a] = room.pilots;
    try {
      await nativeMotionPasses(room.pilots, mainFor("A", 1));
      await nativeMotionMove(room.pilots, a, "play_land", "Play Mountain");
      await nativeMotionMove(room.pilots, a, "activate", "Activate Mountain");
      await nativeMotionMove(room.pilots, a, "cast", "Cast Raging Goblin");
      await nativeMotionPasses(room.pilots, mainFor("A", 3));
      await nativeMotionMove(room.pilots, a, "play_land", "Play Mountain");
      await nativeMotionPasses(room.pilots, mainFor("A", 5));
      await nativeMotionMove(room.pilots, a, "play_land", "Play Mountain");
      for (let i = 0; i < 3; i++) await nativeMotionMove(room.pilots, a, "activate", "Activate Mountain");
      await nativeMotionMove(room.pilots, a, "cast", "Cast Raid Bombardment");
      await nativeMotionPasses(room.pilots, packet => packet.decision?.legal_actions.some((offer: any) => offer.action === "attack"));
      const raid = (await projectedPacket(a)).state.players.A.bf.find((row: any) => row.n === "Raid Bombardment").id;
      await nativeMotionMove(room.pilots, a, "attack", undefined, offer => chooseVisibleRef(offer, "B", "Raging Goblin"));
      await nativeMotionPasses(room.pilots, packet => packet.state.players.B.life === 39);

      for (const pilot of room.pilots) {
        await expect.poll(async () => {
          const trace = await observedCues(pilot, room.traces.get(pilot)!);
          const entered = trace.flatMap(beat => beat.stack).find(cue => cue.kind === "enter" && cue.source === raid);
          return Boolean(entered && trace.some(beat => !beat.full
            && beat.stack.some(cue => cue.kind === "resolve" && cue.ref === entered.ref)
            && beat.events.some(row => effectHit(row, "seat", "B", 1))));
        }).toBe(true);
      }
    } finally {
      await Promise.all(room.contexts.map(ctx => ctx.close()));
    }
  });
});
