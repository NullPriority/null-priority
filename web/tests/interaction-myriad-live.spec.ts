import path from "node:path";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

async function drag(page: Page, from: Locator, to: Locator) {
  await expect(from).toBeVisible();
  await expect(to).toBeVisible();
  const start = (await from.boundingBox())!;
  const end = (await to.boundingBox())!;
  await page.mouse.move(start.x + start.width / 2, start.y + start.height / 2);
  await page.mouse.down();
  await page.mouse.move(end.x + end.width / 2, end.y + end.height / 2, { steps: 12 });
  await page.mouse.up();
}

async function privateDraft(viewer: Page) {
  const packet = await projectedPacket(viewer);
  expect(packet.decision ?? null).toBeNull();
  expect(JSON.stringify(packet).includes("myriad:C")).toBe(false);
  await expect(viewer.locator("[data-entering-attacker]")).toHaveCount(0);
  expect(packet.state.players.A.bf.filter((card: { tok?: number }) => card.tok)).toHaveLength(0);
}

test.describe("@interaction-live Myriad", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(300_000);
  test.use({ actionTimeout: 20_000 });

  test("declining all creates no copies or destination offer", async ({ browser }) => {
    await withGame(browser, "myriad", async ({ pages: { A }, spectator, gameId }) => {
      const baseline = (await publicEvents(spectator, gameId)).at(-1)?.id ?? 0;
      const confirm = A.getByRole("button", { name: "Decline all", exact: true });
      const command = await submitOnce(A, () => confirm.press("Enter"), true);
      expect(command.choices).toEqual({ attacking: { "myriad:C": "decline", "myriad:D": "decline" } });
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      await expect(A.locator("[data-entering-attacker]")).toHaveCount(0);
      const packet = await projectedPacket(A);
      expect(packet.decision.kind).toBe("priority");
      expect(packet.state.stack ?? []).toHaveLength(0);
      await privateDraft(spectator);
      const events = (await publicEvents(spectator, gameId)).filter(row => row.id > baseline);
      expect(events.filter(row => row.code === "token.create")).toHaveLength(0);
      expect(events.filter(row => row.code === "stack.resolve")).toHaveLength(1);
    });
  });

  for (const both of [true, false]) test(both
    ? "keep two destination offers separate and drag one copy to a planeswalker"
    : "decline the first copy and retain the second opponent's exact slot", async ({ browser }, info) => {
    await withGame(browser, "myriad", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
      const field = A.getByTestId("meridian-field");
      const seat = (id: string) => field.locator('[data-seat-target="' + id + '"]');
      const confirm = A.getByTestId("submit-choice");
      const tokens = field.locator("[data-entering-attacker]");
      const writes: string[] = [];
      A.on("request", request => {
        if (request.method() === "POST" && request.url().endsWith("/commands")) writes.push(request.url());
      });
      const baseline = (await publicEvents(spectator, gameId)).at(-1)?.id ?? 0;
      const first = (await projectedPacket(A)).decision;
      expect(first.ctx.operation).toBe("choose_myriad_token_destinations");
      expect(first.ctx.opponents).toEqual(["C", "D"]);
      expect(first.legal_actions[0].form.fields[0]).toMatchObject({
        name: "attacking", control: "object_map", minimum: 2, keys: ["myriad:C", "myriad:D"],
        options: [{ value: "create" }, { value: "decline" }],
      });
      await expect(tokens).toHaveCount(0);
      await expect(confirm).toHaveAccessibleName("Decline all");
      await seat("C").click();
      await expect(confirm).toHaveAccessibleName("Create 1 copy");
      await seat("C").click();
      await expect(confirm).toHaveAccessibleName("Decline all");
      if (both) await seat("C").click();
      await seat("D").press("Enter");
      await expect(confirm).toHaveAccessibleName(both ? "Create 2 copies" : "Create 1 copy");
      await expect(confirm).toBeInViewport({ ratio: 1 });
      const instruction = A.locator(".board-choice-title");
      await expect(instruction).toBeInViewport({ ratio: 1 });
      expect(await instruction.evaluate(node => node.scrollWidth <= node.clientWidth)).toBe(true);
      await privateDraft(B);
      await privateDraft(spectator);
      expect(writes).toHaveLength(0);
      if (both && process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await A.mouse.move(3, 4);
        await expect(A.locator("[data-fan-entry][data-raised]")).toHaveCount(0);
        await A.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "live-myriad-create.png"), animations: "disabled" });
      }
      const create = await submitOnce(A, () => confirm.press("Enter"), true);
      expect(create.choices).toEqual({ attacking: { "myriad:C": both ? "create" : "decline", "myriad:D": "create" } });
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const second = (await projectedPacket(A)).decision;
      expect(second.id).not.toBe(first.id);
      expect(second.ctx.operation).toBe(first.ctx.operation);
      expect(second.ctx.destinations).toEqual(both ? { C: ["C", "T1"], D: ["D", "T2"] } : { D: ["D", "T2"] });
      expect(second.legal_actions[0].form.fields[0].keys).toEqual(both ? ["myriad:C:0", "myriad:D:0"] : ["myriad:D:0"]);
      await expect(tokens).toHaveCount(both ? 2 : 1);
      const creatures = field.locator('[data-lane="A:creatures"]');
      await expect(creatures.locator("[data-entering-attacker]")).toHaveCount(both ? 2 : 1);
      await expect(creatures.locator('[data-card-ref="A92"]')).toHaveCount(1);
      await expect(A.locator(".entering-attackers")).toHaveCount(0);
      await expect(tokens.first()).toHaveAccessibleName(/Copy of Grizzly Bears · 2\/2/);
      for (const card of await tokens.all()) {
        await expect(card).toHaveAttribute("data-tapped", "true");
        await expect(card).toHaveAccessibleName(/Tapped/);
        await expect.poll(() => card.evaluate(node => node.clientWidth > node.clientHeight)).toBe(true);
        await expect.poll(() => card.locator("img").evaluate(img =>
          Math.abs(new DOMMatrix(getComputedStyle(img).transform).b))).toBeCloseTo(1);
      }
      const original = (await projectedPacket(A)).state.players.A.bf.find((card: { id: string }) => card.id === "A92");
      expect(Object.values(second.ctx.attacker_previews)).toContainEqual(
        expect.objectContaining({ n: original.n, cid: original.cid, tap: 1, copy_of: original.id }));
      const copyArt = tokens.first().locator(".attacker-card img");
      await expect(copyArt).toBeVisible();
      expect(await copyArt.getAttribute("src")).toContain("/cards/" + original.cid + "/image");
      await expect.poll(() => copyArt.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
      await expect(confirm).toBeDisabled();
      const defenders = A.getByText("Defenders", { exact: true });
      if (both) {
        await drag(A, tokens.first(), seat("D"));
        await expect(tokens.first()).not.toHaveAttribute("data-assigned-target", /.+/);
        await defenders.click();
        const choices = A.getByRole("group", { name: "Defenders for attacker 1" });
        await expect(choices.getByRole("button")).toHaveCount(2);
        await expect(choices.getByRole("button", { name: "Seat C", exact: true })).toBeVisible();
        await expect(choices.getByRole("button", { name: /guardian/i })).toBeVisible();
        await defenders.click();
        await drag(A, tokens.first(), field.locator('[data-card-ref="T1"]').first());
        await expect(tokens.first()).toHaveAttribute("data-assigned-target", "T1");
        await expect(confirm).toBeDisabled();
      }
      const last = tokens.last();
      await drag(A, last, field.locator('[data-card-ref="T1"]').first());
      await expect(last).not.toHaveAttribute("data-assigned-target", /.+/);
      await last.click();
      await defenders.click();
      const choices = A.getByRole("group", { name: "Defenders for attacker " + (both ? 2 : 1) });
      await expect(choices.getByRole("button")).toHaveCount(2);
      await expect(choices.getByRole("button", { name: /guardian/i })).toBeVisible();
      await choices.getByRole("button", { name: "Seat D", exact: true }).press("Enter");
      await expect(last).toHaveAttribute("data-assigned-target", "D");
      await expect(confirm).toBeEnabled();
      await expect(A.getByTestId("target-arrow-layer")).toHaveAttribute("data-staged-combat-arrow-count", both ? "2" : "1");
      for (const viewer of [B, C, D, spectator]) await privateDraft(viewer);
      expect(writes).toHaveLength(1);
      if (both && process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await A.mouse.move(3, 4);
        await expect(A.locator("[data-fan-entry][data-raised]")).toHaveCount(0);
        await A.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "live-myriad-targets.png"), animations: "disabled" });
      }
      const targets = await submitOnce(A, () => confirm.click(), true);
      expect(targets.choices).toEqual({ attacking: both ? { "myriad:C:0": "T1", "myriad:D:0": "D" } : { "myriad:D:0": "D" } });
      await expect(tokens).toHaveCount(0);
      await expect(A.getByTestId("submit-choice")).toHaveCount(0);
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const viewer of [A, C, spectator]) {
        const board = (await projectedPacket(viewer)).state.players.A.bf;
        expect(board).toContainEqual(expect.objectContaining({ id: "A92", atk: "B" }));
        const copies = board.filter((card: { tok?: number }) => card.tok);
        expect(copies).toHaveLength(both ? 2 : 1);
        for (const target of both ? ["T1", "D"] : ["D"]) {
          expect(copies).toContainEqual(expect.objectContaining({ n: "Grizzly Bears", tap: 1, atk: target }));
        }
        for (const copy of copies) {
          const real = viewer.locator('[data-lane="A:creatures"] [data-card-ref="' + copy.id + '"]');
          await expect(real).toHaveAttribute("data-tapped", "true");
        }
        const history = await publicEvents(viewer, gameId);
        expect(history.filter(event => event.id > baseline && event.code === "token.create")).toHaveLength(1);
      }
    });
  });
});
