import { expect, type Page } from "@playwright/test";
import type { DecisionPacket, JsonValue, LegalAction } from "../../src/generated/protocol";
import type { GameLifecycle } from "../../src/api/types/game";
import { projectedPacket } from "./playtest";
import { viewRevision } from "./progress";

type Frame = { packet: DecisionPacket; game: GameLifecycle; connection: number };

/** Listen to the real, authenticated, consumed WebSocket frames. */
export function watchMotion(page: Page) {
  let connection = 0;
  const frames: Frame[] = [];
  page.on("websocket", socket => {
    if (!new URL(socket.url()).pathname.endsWith("/stream")) return;
    const started = ++connection;
    socket.on("framereceived", ({ payload }) => {
      if (typeof payload !== "string") return;
      const envelope = JSON.parse(payload);
      if (envelope.type === "projection" && envelope.packet && envelope.game) {
        frames.push({ packet: envelope.packet, game: envelope.game, connection: started });
      }
    });
  });
  return frames;
}

/** Apply the same decoder and motion planners as the live tabletop. */
export async function observedCues(page: Page, frames: Frame[]) {
  return page.evaluate(async frames => {
    const protocol = "/src/protocol.ts";
    const stack = "/src/tabletop/motion/planStackMotion.ts";
    const zone = "/src/tabletop/motion/planZoneMotion.ts";
    const evidence = "/src/tabletop/motion/planCues.ts";
    const { ingestPacket } = await import(protocol) as typeof import("../../src/protocol");
    const { planStackCues } = await import(stack) as typeof import("../../src/tabletop/motion/planStackMotion");
    const { planZoneCues } = await import(zone) as typeof import("../../src/tabletop/motion/planZoneMotion");
    const { recentPublicEvents } = await import(evidence) as typeof import("../../src/tabletop/motion/planCues");
    let prior: import("../../src/tabletop/motion/planCues").BoardMotion | undefined;
    const results = [];
    for (const { packet, game, connection } of frames) {
      const scope = String(connection);
      if (scope !== prior?.scope) prior = undefined;
      const view = await ingestPacket(prior?.view ?? null, packet, undefined, game);
      const next = { scope, view };
      const events = prior ? recentPublicEvents(prior, next) : [];
      results.push({
        full: packet.mode === "full", principal: view.principal,
        granted: view.decision?.actor ?? null, ownsCapability: typeof view.decision?.cap === "string",
        stack: prior ? planStackCues(prior, next) : [],
        zone: prior ? planZoneCues(prior, next, view.principal.replace("pilot:", "")) : [],
        events,
      });
      prior = next;
    }
    return results;
  }, frames);
}

/** Only the observed current native offer and its advertised aliases are submitted. */
export async function nativeMotionMove(pilots: [Page, Page], page: Page, kind: string, label?: string,
  choose?: (offer: LegalAction) => Record<string, JsonValue>) {
  const packet = await projectedPacket(page);
  const decision = packet.decision;
  const offer = decision?.legal_actions.find((row: LegalAction) => row.action === kind && (!label || row.label === label));
  expect(offer, `Current offer for ${label ?? kind}`).toBeTruthy();
  const choices = choose?.(offer) ?? {};
  const receipt = await page.evaluate(async data => {
    const module = "/src/api.ts";
    const { api } = await import(module);
    return (await api.command(data.game, { protocol_version: "3.0", game_id: data.game,
      command_id: crypto.randomUUID(), decision_id: data.decision,
      capability: data.capability, action_id: data.offer, expected_view_revision: data.revision,
      choices: data.choices })).receipt;
  }, { game: packet.state.game.id, decision: decision.id, capability: decision.cap,
    offer: offer.id, revision: packet.view_revision, choices });
  expect(receipt.ok, JSON.stringify(receipt)).toBe(true);
  await Promise.all(pilots.map(pilot => expect.poll(() => viewRevision(pilot)).toBeGreaterThanOrEqual(receipt.state_revision)));
}

export function chooseVisibleRef(offer: LegalAction, ref: string, label?: string): Record<string, JsonValue> {
  const fields = offer.form?.fields.filter(field => (!label || label === field.label) && Array.isArray(field.options)
    && field.options.some(option => option && typeof option === "object" && !Array.isArray(option) && option.value === ref)) ?? [];
  expect(fields, `Authorized live ref ${ref}`).toHaveLength(1);
  return { [String(fields[0].name)]: [ref] };
}

export async function nativeMotionPasses(pilots: [Page, Page], stop: (packet: Awaited<ReturnType<typeof projectedPacket>>) => boolean) {
  for (let beats = 0; beats < 80; beats++) {
    const first = await projectedPacket(pilots[0]);
    if (stop(first)) return;
    const player = first.decision ? pilots[0] : pilots[1];
    const packet = first.decision ? first : await projectedPacket(player);
    const kinds = new Set((packet.decision?.legal_actions ?? []).map((action: LegalAction) => action.action));
    if (packet.state.turn.step === "cleanup" && kinds.has("choose")) {
      await nativeMotionMove(pilots, player, "choose", undefined, offer => {
        const [field] = offer.form?.fields ?? [];
        expect(offer.form?.fields).toHaveLength(1);
        expect(field?.control).toBe("refs");
        expect(field?.minimum).toBe(field?.maximum);
        const minimum = Number(field.minimum);
        const options = Array.isArray(field.options) ? field.options : [];
        const refs = options.slice(0, minimum).flatMap(option =>
          option && typeof option === "object" && !Array.isArray(option) && typeof option.value === "string" ? [option.value] : []);
        expect(refs).toHaveLength(minimum);
        return { [String(field.name)]: refs };
      });
      continue;
    }
    const pass = ["pass", "attack", "block"].find(kind => kinds.has(kind));
    expect(pass, "A normal pass or an explicit empty combat declaration").toBeTruthy();
    await nativeMotionMove(pilots, player, pass!);
  }
  throw new Error("The native table did not reach the expected authorized boundary");
}
