import { expect, test, type Locator, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { openGameMenu } from "./support/startup.ts";
import { openResults, publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

const digits = "9007199254740993";
const padded = "000000000000007";
const reveal = "semantic.secret_numbers.revealed";

async function companion(page: Page) {
  await openGameMenu(page);
  await page.getByTestId("open-recent-activity").click();
  const fullscreen = page.getByTestId("public-game-log");
  const [popup] = await Promise.all([
    page.waitForEvent("popup"),
    fullscreen.getByRole("button", { name: "Open log in window" }).click(),
  ]);
  const log = popup.getByTestId("public-game-log");
  await expect(log).toBeVisible();
  await log.getByRole("checkbox", { name: "Show routine entries" }).check();
  return log;
}

async function commit(page: Page, value: string) {
  const current = await projectedPacket(page);
  await expect(page.locator(".game-shell")).toHaveAttribute("data-view-revision", String(current.view_revision));
  await page.getByTestId("choice-number").fill(value);
  await submitOnce(page, () => page.getByTestId("submit-choice").press("Enter"));
}

// Return booleans only. An unexpected leak must not print a private packet
// or raw capability into the failure report.
async function unreleased(page: Page, gameId: string, log: Locator) {
  const safe = await page.evaluate(async ({ gameId, markers }) => {
    const headers = { "X-Commander-Tab": sessionStorage.getItem("commander-browser-tab")! };
    return Promise.all(["state?full=true", "events?after=0&limit=200", "events/history?limit=200"].map(async route => {
      const response = await fetch("/api/v1/games/" + gameId + "/" + route, { headers, cache: "no-store" });
      const body = await response.text();
      return response.ok && !markers.some(marker => body.includes(marker));
    }));
  }, { gameId, markers: [digits, padded, reveal, "number_commitments"] });
  expect(safe).toEqual([true, true, true]);
  for (const locator of [log, page.locator(".game-shell")]) {
    await expect(locator).not.toContainText(digits);
    await expect(locator).not.toContainText(padded);
  }
}

async function readReveal(log: Locator, eventId: number) {
  const row = log.locator('[data-event-id="' + eventId + '"]');
  await expect(row).toHaveCount(1, { timeout: 35_000 });
  await row.locator("summary").first().press("Enter");
  const tray = row.getByRole("region", { name: "Results" });
  await expect(tray).toContainText("Seat B — " + padded);
  await expect(tray).toContainText("Seat D — " + digits);
}

test("@interaction-live companion windows respect the delayed spectator reveal boundary", async ({ browser }) => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(240_000);
  await withGame(browser, "delayed-secret", async ({ pages, spectator, gameId }) => {
    await commit(pages.D, digits);
    await commit(pages.B, padded);
    await commit(pages.A, "0");
    const playerLog = await companion(pages.A);
    const delayedLog = await companion(spectator);
    await expect(delayedLog.getByText("Oldest released event")).toBeVisible();
    await Promise.all([unreleased(pages.A, gameId, playerLog), unreleased(spectator, gameId, delayedLog)]);

    const beforeCommit = performance.now();
    await commit(pages.C, "4");
    const reveals = (await publicEvents(pages.A, gameId)).filter(row => row.code === reveal);
    expect(reveals).toHaveLength(1);
    const id = reveals[0].id;
    await readReveal(playerLog, id);
    await delayedLog.getByTestId("refresh-public-log").click();
    await unreleased(spectator, gameId, delayedLog);
    await expect(delayedLog.locator('[data-event-id="' + id + '"]')).toHaveCount(1, { timeout: 35_000 });
    expect(performance.now() - beforeCommit).toBeGreaterThanOrEqual(12_000);
    await readReveal(delayedLog, id);
    await spectator.reload();
    await expect(await openResults(spectator)).toContainText(digits);
    const released = (await publicEvents(spectator, gameId)).filter(row => row.code === reveal);
    expect(released).toHaveLength(1);
    expect(released[0].result_v1).toEqual(reveals[0].result_v1);
  });
});
