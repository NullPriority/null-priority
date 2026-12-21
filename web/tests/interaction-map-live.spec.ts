import path from "node:path";
import { expect, test } from "@playwright/test";
import { projectedPacket } from "./support/playtest";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions";

test.describe("@interaction-live attacking token destinations", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(240_000);
  test.use({ actionTimeout: 18_000 });

  test("assign independent defenders to both Warleader tokens and recover their combat state", async ({ browser }, info) => {
    await withGame(browser, "map", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
      const { decision } = await projectedPacket(A);
      expect(decision.ctx.operation).toBe("choose_fixed_attacking_token_destinations");
      expect(decision.legal_actions[0].form.fields[0]).toMatchObject({
        name: "attacking", control: "object_map", minimum: 2, keys: ["attacking:0", "attacking:1"],
        options: [{ value: "B" }, { value: "C" }, { value: "D" }],
      });
      const field = A.getByTestId("meridian-field");
      const first = field.getByRole("button", { name: /^Attacker 1\b/ });
      const second = field.getByRole("button", { name: /^Attacker 2\b/ });
      const seat = (id: string) => field.locator('[data-seat-target="' + id + '"]');
      const confirm = A.getByTestId("submit-choice");
      const arrows = A.getByTestId("target-arrow-layer");
      const writes: string[] = [];
      A.on("request", request => {
        if (request.method() === "POST" && request.url().endsWith("/commands")) writes.push(request.url());
      });
      await expect(field.locator("[data-entering-attacker]")).toHaveCount(2);
      await expect(first).toHaveAccessibleName(/Cat Token · 1\/1/);
      await expect(second.locator(".attacker-name")).toHaveText("Cat");
      await expect(first.locator(".attacker-card b")).toHaveText("1/1");
      const token = decision.ctx.attacker_previews["attacking:0"];
      expect(token).toMatchObject({ n: "Cat Token", p: 1, q: 1, tok: 1 });
      const art = first.locator(".attacker-art img");
      await expect(art).toBeVisible();
      expect(new URL(await art.evaluate((img: HTMLImageElement) => img.src)).searchParams.get("token_art"))
        .toBe(token.art_key);
      await expect.poll(() => art.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
      await expect(A.getByTestId("choice-attacking-attacking-0")).toHaveCount(0);
      await expect(confirm).toBeDisabled();
      async function drag(target: string, cancel = false) {
        const from = (await first.boundingBox())!;
        const to = (await seat(target).boundingBox())!;
        await A.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
        await A.mouse.down();
        await A.mouse.move(to.x + to.width / 2, to.y + to.height / 2, { steps: 12 });
        const face = first.locator(".attacker-card");
        const x = to.x + to.width / 2;
        const y = to.y + to.height / 2;
        await expect.poll(async () => {
          const lifted = (await face.boundingBox())!;
          const gap = Math.max(lifted.x - x, x - lifted.x - lifted.width);
          return gap > 0 && gap <= 20 && lifted.y <= y && lifted.y + lifted.height >= y;
        }).toBe(true);
        await expect(face).toBeInViewport({ ratio: 1 });
        if (target === "B" && process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
          await field.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "drag-cat.png"), animations: "disabled" });
        }
        if (cancel) await A.keyboard.press("Escape");
        await A.mouse.up();
        await expect(face).toHaveCSS("transform", "none");
      }
      await drag("A");
      await expect(first).not.toHaveAttribute("data-assigned-target", /.+/);
      await drag("C", true);
      await expect(first).not.toHaveAttribute("data-assigned-target", /.+/);
      await drag("B");
      await expect(first).toHaveAttribute("data-assigned-target", "B");
      await expect(confirm).toBeDisabled();
      for (const viewer of [B, C, D, spectator]) {
        const packet = await projectedPacket(viewer);
        expect(packet.decision ?? null).toBeNull();
        expect(JSON.stringify(packet)).not.toContain("attacking:0");
        await expect(viewer.locator("[data-entering-attacker]")).toHaveCount(0);
        expect(packet.state.players.A.bf.filter((card: { tok?: number }) => card.tok)).toHaveLength(0);
      }
      await second.click();
      await seat("D").click();
      await expect(second).toHaveAttribute("data-assigned-target", "D");
      await expect(confirm).toBeEnabled();
      await second.press("Enter");
      await seat("C").press("Enter");
      await expect(second).toHaveAttribute("data-assigned-target", "C");
      await expect(first).toHaveAccessibleName(/Seat B/);
      await expect(second).toHaveAccessibleName(/Seat C/);
      await expect(arrows).toHaveAttribute("data-staged-combat-arrow-count", "2");
      expect(writes).toHaveLength(0);
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await field.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "live-object-map.png"), animations: "disabled" });
      }
      const command = await submitOnce(A, () => confirm.press("Enter"), true);
      expect(command.action_id).toBe("choose");
      expect(command.choices).toEqual({ attacking: { "attacking:0": "B", "attacking:1": "C" } });
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const viewer of [A, B, spectator]) {
        const { players } = (await projectedPacket(viewer)).state;
        const cats = players.A.bf.filter((card: { tok?: number }) => card.tok);
        expect(cats).toHaveLength(2);
        expect(cats).toEqual(expect.arrayContaining(["B", "C"].map(atk =>
          expect.objectContaining({ n: "Cat Token", tap: 1, atk }))));
        expect(players.A.bf).toContainEqual(expect.objectContaining({ id: "A91", atk: "D" }));
        const history = await publicEvents(viewer, gameId);
        expect(history.filter(row => row.code === "token.create")).toHaveLength(1);
        expect(history.filter(row => row.code === "combat.attack")).toHaveLength(1);
        await expect(viewer.locator('[data-card-ref="' + cats[0].id + '"]').first()).toBeVisible();
      }
    });
  });

  test("compact table retains a dragged destination across rotation and offers offscreen defenders", async ({ browser }, info) => {
    await withGame(browser, "map", async ({ pages: { A }, spectator, gameId }) => {
      const field = A.getByTestId("meridian-field");
      const slot = (n: number) => field.locator("[data-entering-attacker]").nth(n - 1);
      const seat = (id: string) => field.locator('[data-seat-target="' + id + '"]');
      const confirm = A.getByTestId("submit-choice");
      await A.setViewportSize({ width: 390, height: 760 });
      await A.locator('[data-compact-seat="B"]').click();
      await expect(seat("B")).toBeInViewport();
      await expect(slot(1)).toBeInViewport({ ratio: 1 });
      const assertStackClear = async () => {
        const controls = await field.getByRole("region", { name: "Entering attackers" }).boundingBox();
        const stack = await field.locator("[data-compact-stack]").boundingBox();
        expect(controls).toBeTruthy();
        expect(stack).toBeTruthy();
        expect(controls!.y + controls!.height).toBeLessThanOrEqual(stack!.y);
      };
      await assertStackClear();
      const from = (await slot(1).boundingBox())!;
      const to = (await seat("B").boundingBox())!;
      await A.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
      await A.mouse.down();
      await A.mouse.move(to.x + to.width / 2, to.y + to.height / 2, { steps: 12 });
      await A.mouse.up();
      await expect(slot(1)).toHaveAttribute("data-assigned-target", "B");
      await expect(confirm).toBeDisabled();
      await A.setViewportSize({ width: 760, height: 390 });
      await expect(slot(1)).toHaveAccessibleName(/Seat B/);
      await A.locator('[data-compact-seat="B"]').click();
      await expect(seat("C")).toHaveCount(0);
      await slot(2).click();
      await field.getByText("Defenders", { exact: true }).click();
      await field.getByRole("group", { name: "Defenders for attacker 2" })
        .getByRole("button", { name: "Seat C", exact: true }).click();
      await expect(slot(2)).toHaveAttribute("data-assigned-target", "C");
      await expect(confirm).toBeInViewport();
      if (await field.locator("[data-compact-stack]").isVisible()) await assertStackClear();
      await A.setViewportSize({ width: 390, height: 760 });
      await expect(slot(1)).toHaveAccessibleName(/Seat B/);
      await expect(slot(2)).toHaveAccessibleName(/Seat C/);
      await assertStackClear();
      await expect(confirm).toBeEnabled();
      await expect(confirm).toBeInViewport();
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await A.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "live-map-portrait.png"), animations: "disabled" });
      }
      await expect(spectator.locator("[data-entering-attacker]")).toHaveCount(0);
      const command = await submitOnce(A, () => confirm.click(), true);
      expect(command.choices).toEqual({ attacking: { "attacking:0": "B", "attacking:1": "C" } });
      expect((await publicEvents(spectator, gameId)).filter(row => row.code === "token.create")).toHaveLength(1);
    });
  });
});
