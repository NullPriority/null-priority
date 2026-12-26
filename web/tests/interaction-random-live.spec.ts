import { expect, test, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { captureResult, recordOffer, withGame, openResults, publicEvents, submitOnce } from "./support/liveInteractions.ts";
import { readOutcomes } from "../src/outcomes.ts";

test.describe("@interaction-live random results", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 20_000 });

  test("adjust a die with an issued option, then resolve the follow-up", async ({ browser }) => {
    await withGame(browser, "dice", async ({ pages: { A }, spectator, gameId }) => {
      const before = await projectedPacket(A);
      const option = before.decision.legal_actions[0].choice_schema.legal_values
        .find((value: string) => value.endsWith(":die:1:+1"));
      expect(option).toBeTruthy();
      expect(readOutcomes(await publicEvents(spectator, gameId))).toHaveLength(0);
      const selector = A.getByTestId("choice-choice");
      if (await selector.evaluate(node => node.tagName === "SELECT")) {
        await selector.selectOption(option);
      } else {
        const choices = before.decision.legal_actions[0].form.fields[0].options;
        const label = choices.find((row: { value: string }) => row.value === option).label;
        await selector.click();
        await A.getByRole("option", { name: label, exact: true }).click();
      }
      const submit = A.getByTestId("submit-choice");
      // Lose the response after acceptance. The next decision can arrive
      // over the socket before the player requests an idempotent retry.
      const deliveries: string[] = [];
      const acknowledgements: boolean[] = [];
      await A.route("**/commands", async route => {
        deliveries.push(route.request().postData()!);
        const response = await route.fetch();
        const { receipt } = await response.json();
        expect(receipt.ok).toBe(true);
        acknowledgements.push(receipt.replayed);
        if (deliveries.length === 1) await route.abort("connectionreset");
        else await route.fulfill({ response });
      }, { times: 2 });
      // Start the UI assertion clock after the server actually accepted
      // the command and the transport discarded its response.
      await Promise.all([
        A.waitForEvent("requestfailed", {
          predicate: request => request.method() === "POST" && request.url().endsWith("/commands"),
          timeout: 45_000,
        }),
        submit.press("Enter"),
      ]);
      const retry = A.getByTestId("command-retry").getByRole("button", { name: "Retry exact command" });
      await expect(retry).toBeVisible();
      await Promise.all([
        A.waitForResponse(response => response.request().method() === "POST" && response.url().endsWith("/commands"),
          { timeout: 45_000 }),
        retry.click({ timeout: 12_000 }),
      ]);
      await expect(retry).toBeHidden();
      expect(acknowledgements).toEqual([false, true]);
      expect(deliveries[0] === deliveries[1]).toBe(true);
      expect(JSON.parse(deliveries[0]).choices).toEqual({ choice: option });
      recordOffer(before.decision, JSON.parse(deliveries[0]), true);
      await expect.poll(async () => (await projectedPacket(A)).decision?.id).not.toBe(before.decision.id);
      const tray = await openResults(spectator);
      await expect(tray).toContainText("20 + 3 = 23");
      await expect(tray).not.toContainText("Face 23");
      await expect(tray).toContainText("Paid 1 life for +1");
      await expect(submit).toBeEnabled();
      await submitOnce(A, () => submit.click());
      await checkRecovery(spectator, gameId, "die", "20 + 3 = 23");
    });
  });

  test("ordinary passes resolve a win-only flip once", async ({ browser }) => {
    await withGame(browser, "coin", async ({ pages, spectator, gameId }) => {
      const passes = Object.values(pages).map(page => page.getByTestId("action-pass"));
      for (let turn = 0; turn < 4; turn++) {
        let index = -1;
        await expect.poll(async () => {
          const ready = await Promise.all(passes.map(async p => await p.isVisible() && await p.isEnabled()));
          index = ready.indexOf(true);
          return ready.filter(Boolean).length;
        }).toBe(1);
        const page = Object.values(pages)[index];
        const envelope = await submitOnce(page, () => passes[index].click(), true);
        expect(envelope.choices).toEqual({});
        await expect(passes[index]).toBeHidden();
        if (readOutcomes(await publicEvents(spectator, gameId)).length) break;
      }
      for (const target of [pages.A, spectator]) {
        const tray = await openResults(target);
        await expect(tray).toContainText("Lost");
        await expect(tray).not.toContainText(/\b(?:heads|tails)\b/i);
      }
      await checkRecovery(pages.A, gameId, "coin", "Lost");
    });
  });
});

async function checkRecovery(page: Page, gameId: string, kind: string, summary: string) {
  const outcomes = readOutcomes(await publicEvents(page, gameId));
  expect(outcomes.map(row => row.kind)).toEqual([kind]);
  await page.reload();
  await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
  const tray = await openResults(page);
  await expect(tray).toContainText(summary);
  await expect(tray.locator("svg")).toHaveCount(0);
  await expect(tray).not.toContainText(/Event |Revision |Group /);
  if (kind === "die") await expect(tray.locator(".die-mark")).toHaveText("20");
  expect(readOutcomes(await publicEvents(page, gameId))).toEqual(outcomes);
  await captureResult(page, kind);
  await page.getByRole("button", { name: "Hide results" }).click();
  await page.getByTestId("open-game-menu").click();
  await page.getByRole("button", { name: "Game log", exact: true }).click();
  const log = page.getByRole("dialog", { name: "Complete game log" });
  const text = kind === "die" ? "d20 · 20 + 3 = 23 · Paid 1 life" : "Coin flip · Lost";
  const line = log.getByTestId("public-log-entry").filter({ hasText: text });
  await expect(line).toHaveCount(1);
  await expect(line).not.toContainText(/Revision |Event |Group /);
}
