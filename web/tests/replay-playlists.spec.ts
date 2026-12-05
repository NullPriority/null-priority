import { expect, test } from "@playwright/test";
import type { ReplayChapterIndex } from "../src/api";
import { clickMove, driveTo, evidence, projectedState, startPlaytestPod, submitSingleCleanupDiscard } from "./support/playtest";
import { driveUntil } from "./support/progress";
import { openGameMenu } from "./support/startup";

test("@browser-lifecycle shares ordered notes over real chapters through normal spectator access", async ({ browser }, info) => {
  test.setTimeout(240_000);
  const deck = { commander: "Yargle and Multani", cards: "99 Swamp" };
  const { contexts, pages: [host, opponent] } = await startPlaytestPod(browser, [deck, deck], 20557, undefined, undefined,
    page => page.route("**/api/v1/cards/*/image?*", route => route.abort()),
    async page => {
      await page.getByLabel("Table visibility").selectOption("public");
      await page.evaluate(async () => {
        const module = "/src/api.ts";
        const { api } = await import(module);
        const { guest_id: guest } = await api.tableSettings();
        await api.updateTableSettings(guest, { preferences: { autoPass: false } });
      });
    });
  const viewerContext = await browser.newContext({ viewport: { width: 390, height: 844 } });
  contexts.push(viewerContext);
  try {
    await expect(host.getByTestId("auto-pass-toggle")).toContainText("Full control");
    const gameId = (await host.locator(".game-shell").getAttribute("data-game-id"))!;
    await driveUntil([host, opponent], async () => (await projectedState(host)).turn.seq >= 2, info, {
      label: "Record chapters from two turns", overallMs: 120_000, noProgressMs: 30_000,
      advance: () => submitSingleCleanupDiscard([host, opponent]),
    });
    await driveTo([host, opponent], host.getByTestId("action-pass"), info, "Reach an authorized concession window");
    await openGameMenu(host);
    const concede = host.getByTestId("action-concede");
    await expect(concede).toBeEnabled();
    await concede.click();
    await clickMove(host, host.getByTestId("choice-dialog").getByTestId("submit-choice"));
    await expect(opponent.getByTestId("game-over-banner")).toContainText("Seat B wins");

    const index = await host.evaluate(async (id): Promise<ReplayChapterIndex> => {
      const tab = sessionStorage.getItem("commander-browser-tab")!;
      const response = await fetch(`/api/v1/games/${id}/replay-chapters`, { headers: { "X-Commander-Tab": tab } });
      if (!response.ok) throw new Error(`Chapter list returned ${response.status}`);
      return response.json();
    }, gameId);
    const turns = index.chapters.filter(chapter => chapter.kind === "turn");
    expect(turns.length).toBeGreaterThanOrEqual(2);
    const [first, second] = turns;
    const link = (id: string) => `/?view=replay#/replay/${gameId}/${id}`;
    await host.goto(link(first.id));
    await host.getByRole("link", { name: "Add to replay playlist", exact: true }).click();
    await expect(host.getByRole("textbox", { name: "Chapter link" })).toHaveValue(`#/replay/${gameId}/${first.id}`);
    await host.getByLabel("Playlist title").fill("Opening turn primer");
    await host.getByRole("button", { name: "Add chapter" }).click();
    await host.getByLabel("Annotation 1").fill("Discuss the opening hand decisions.");
    await host.getByLabel("Chapter link").fill(link(second.id));
    await host.getByRole("button", { name: "Add chapter" }).click();
    await host.getByLabel("Annotation 2").fill("Start the lesson with the second turn.");
    await host.getByRole("button", { name: "Move chapter 2 up" }).click();
    await expect(host.getByLabel("Annotation 1")).toHaveValue("Start the lesson with the second turn.");
    await host.getByRole("button", { name: "Save playlist" }).click();
    await expect(host.getByRole("status").filter({ hasText: "Playlist saved." })).toBeVisible({ timeout: 40_000 });
    await host.getByRole("button", { name: "Create share link" }).click();
    const share = host.getByRole("textbox", { name: "Share link" });
    await expect(share).toBeVisible({ timeout: 40_000 });
    const sharedHref = await share.inputValue();

    const viewer = await viewerContext.newPage();
    await viewer.goto(sharedHref);
    await expect(viewer.getByRole("heading", { name: "Replay playlist", exact: true })).toBeVisible();
    await viewer.getByTestId("display-name").fill("Tournament lesson viewer");
    await viewer.getByTestId("create-guest").click();
    const opens = viewer.getByRole("button", { name: "Open public replay" });
    await expect(opens).toBeVisible();
    await expect(viewer.getByText("Start the lesson with the second turn.")).toHaveCount(0);
    await expect(viewer.getByRole("link", { name: second.label, exact: true })).toHaveCount(0);
    const enrolled = viewer.waitForResponse(response => response.request().method() === "POST"
      && new URL(response.url()).pathname === `/api/v1/public/games/${gameId}/watch`);
    await opens.click();
    expect((await enrolled).status()).toBe(200);
    const panel = viewer.getByRole("region", { name: "Opening turn primer" });
    await expect(panel.getByRole("link")).toHaveText([second.label, first.label]);
    await expect(panel.locator(".replay-playlist-note")).toHaveText([
      "Start the lesson with the second turn.", "Discuss the opening hand decisions.",
    ]);
    await evidence(viewer, info, "authorized-playlist");
    await panel.getByRole("link", { name: second.label, exact: true }).click();
    await expect(viewer.getByRole("heading", { name: second.label })).toBeVisible({ timeout: 40_000 });
    await expect(viewer.getByLabel("First recorded command")).toHaveValue(String(second.first_command));
    await viewer.getByRole("checkbox", { name: "I consent to preparing this dry preview" }).check();
    await viewer.getByRole("button", { name: "Prepare preview" }).click();
    await viewer.getByText("Your authorized view", { exact: true }).click({ timeout: 50_000 });
    await expect(viewer.getByText(/^After command /).first()).toBeVisible();
    await expect(viewer.getByText(/^Visible hand/)).toHaveCount(0);

    await host.getByRole("button", { name: "Stop sharing" }).click();
    await expect(host.getByText("Sharing stopped.", { exact: true })).toBeVisible();
    await viewer.goto(sharedHref);
    await expect(viewer.getByRole("alert")).toContainText("unavailable");
    await expect(viewer.getByText("Start the lesson with the second turn.")).toHaveCount(0);
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});
