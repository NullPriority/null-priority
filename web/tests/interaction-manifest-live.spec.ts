import { expect, test, type Page } from "@playwright/test";
import type { Decision } from "../src/generated/protocol.ts";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, recordOffer, submitOnce, withGame } from "./support/liveInteractions.ts";

const cases = [
  ["manifest-zero", []],
  ["manifest-creature", ["Viashino Firstblade"]],
  ["manifest-noncreature", ["Lightning Bolt"]],
  ["manifest-two", ["Lightning Bolt", "Viashino Firstblade"]],
] as const;

async function pass(pilot: Page) {
  const button = pilot.getByTestId("action-pass");
  await expect(button).toBeEnabled();
  await submitOnce(pilot, () => button.press("Enter"));
}

async function hiddenFrom(page: Page, gameId: string, markers: readonly string[]) {
  const packet = await projectedPacket(page);
  const history = await publicEvents(page, gameId);
  const visible = JSON.stringify([packet, history, await page.locator(".game-shell").innerText()]);
  expect(markers.some(marker => visible.includes(marker)), "Hidden identity was disclosed").toBe(false);
  expect(history.some(row => row.code === "library.look")).toBe(false);
  await expect(page.getByTestId("choice-card")).toHaveCount(0);
}

test.use({ actionTimeout: 22_000, screenshot: "off", trace: "off" });

test.describe("@interaction-live Manifest Dread", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(280_000);

  for (const [scenario, names] of cases) test(scenario + " preserves private faces through recovery", async ({ browser }) => {
    await withGame(browser, scenario, async ({ pages: { A, B, C, D }, spectator, gameId }) => {
      if (names.length <= 1) {
        await pass(A);
        await pass(B);
        await pass(C);
        if (names.length === 1) {
          // Capture the issued private ref before the browser's unique-answer
          // command reaches the server. Never log the packet or its capability.
          const endpoint = /\/api\/v1\/games\/[^/]+\/commands$/;
          let offer: Decision | undefined;
          await A.route(endpoint, async route => {
            offer = (await projectedPacket(A)).decision;
            await route.continue();
          }, { times: 1 });
          const [response] = await Promise.all([A.waitForResponse(endpoint), pass(D)]);
          const envelope = response.request().postDataJSON();
          const { receipt } = await response.json();
          expect(offer?.kind).toBe("semantic.choice");
          const field = offer!.legal_actions[0].form!.fields[0];
          expect(field.control).toBe("ref");
          expect(field.required).toBe(true);
          expect(field.options).toHaveLength(1);
          expect(envelope.choices).toEqual({ card: "A92" });
          expect(receipt.ok && !receipt.replayed && receipt.command_id === envelope.command_id).toBe(true);
          recordOffer(offer!, envelope, false);
        } else {
          await pass(D);
        }
      } else {
        for (const other of [B, C, D, spectator]) await hiddenFrom(other, gameId, [...names, "A92", "A93"]);
        const picker = A.getByTestId("choice-card");
        await expect(picker).toBeVisible();
        expect(await picker.locator("option").evaluateAll(rows =>
          rows.map(row => row.textContent).join("|")) === names.join("|")).toBe(true);
        await picker.press("End");
        await expect(picker).toHaveValue("A93");
        const choice = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
        expect(choice.choices).toEqual({ card: "A93" });
      }
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const packet = await projectedPacket(A);
      const owner = packet.state.players.A;
      expect(packet.decision.kind).toBe("priority");
      expect(owner.lib_n).toBe(0);
      expect(packet.state.stack ?? []).toHaveLength(0);
      const history = await publicEvents(spectator, gameId);
      expect(history.filter(row => row.code === "stack.resolve")).toHaveLength(1);
      expect(history.filter(row => row.code === "zone.move")).toHaveLength(names.length);
      expect(owner.gy.map((card: { n: string }) => card.n)).toEqual([...names.slice(0, -1), "Manifest Dread"]);
      if (!names.length) {
        expect(owner.bf ?? []).toHaveLength(0);
        await expect(A.getByTestId("choice-card")).toHaveCount(0);
        return;
      }
      const identity = names[names.length - 1];
      const ref = names.length === 2 ? "A93" : "A92";
      expect(owner.bf.length === 1 && owner.bf[0].n === identity && owner.bf[0].fd === 1).toBe(true);
      const turnUp = packet.decision.legal_actions.some((row: { id: string }) => row.id === "turn-face-up:" + ref + ":manifest");
      expect(turnUp).toBe(identity === "Viashino Firstblade");
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const other of [B, C, D, spectator]) {
        await hiddenFrom(other, gameId, [identity, owner.bf[0].cid]);
        const [face] = (await projectedPacket(other)).state.players.A.bf;
        expect(face.id === ref && face.fd === 1 && face.n === "?" && !face.cid).toBe(true);
        expect(face.fd_base).toMatchObject({ power: 2, toughness: 2 });
        await expect(other.locator('[data-card-ref="' + ref + '"]').first()).toBeVisible();
      }
    });
  });
});
