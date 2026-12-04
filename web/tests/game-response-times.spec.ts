import { expect, test } from "@playwright/test";

import { driveTo, startPlaytestPod } from "./support/playtest";
import { openGameMenu } from "./support/startup";

test("@browser-lifecycle private response times show only the current account's recorded actions", async ({ browser }, info) => {
  test.setTimeout(165_000);
  const deck = { commander: "Yargle and Multani", cards: "99 Swamp" };
  const { contexts, pages: [host, other] } = await startPlaytestPod(
    browser, [deck, deck], 84222, undefined, undefined,
    (page) => page.route("**/api/v1/cards/*/image?*", (route) => route.abort()),
    async (page) => { await page.getByRole("combobox", { name: "Table visibility" }).selectOption("invite"); },
  );
  const outsiderContext = await browser.newContext();
  contexts.push(outsiderContext);
  try {
    const gameId = await host.locator(".game-shell").getAttribute("data-game-id");
    expect(gameId).toBeTruthy();
    await driveTo([host, other], host.getByTestId("action-pass"), info, "Reach turn-one priority");
    await openGameMenu(host);
    await host.getByTestId("action-concede").click();
    await host.getByTestId("choice-dialog").getByTestId("submit-choice").click();
    await expect(other.getByTestId("game-over-banner")).toContainText("Seat B wins");

    await Promise.all([host, other].map(async (page) => {
      await page.getByRole("button", { name: "Leave room", exact: true }).click();
      await expect(page.getByRole("link", { name: "Your profile", exact: true })).toBeVisible();
      await page.getByRole("link", { name: "Your profile", exact: true }).click();
    }));
    const yourTimes = (page: typeof host) => page.getByRole("region", { name: "Your response times", exact: true });
    for (const page of [host, other]) {
      await expect(yourTimes(page).getByRole("combobox", { name: "Match", exact: true })).toHaveValue(gameId!);
      await expect(yourTimes(page).getByRole("heading", { name: /^Opening hands ·/ })).toBeVisible();
      await expect(yourTimes(page).getByText("Keep opening hand", { exact: true })).toBeVisible();
    }
    await expect(yourTimes(host).getByRole("heading", { name: /^Turn 1 ·/ })).toBeVisible();
    await expect(yourTimes(host).getByText("Concede", { exact: true })).toBeVisible();
    await expect(yourTimes(other).getByText("Concede", { exact: true })).toHaveCount(0);

    const outsider = await outsiderContext.newPage();
    await outsider.goto("/");
    await outsider.getByTestId("display-name").fill("Timing outsider");
    await outsider.getByTestId("create-guest").click();
    await outsider.getByRole("link", { name: "Your profile", exact: true }).click();
    await expect(yourTimes(outsider).getByText("Recorded matches you play appear here.")).toBeVisible();
    const denied = await outsider.evaluate(async (id) => {
      const path = "/api/v1/me/response-times/" + id;
      const tab = sessionStorage.getItem("commander-browser-tab") ?? "";
      return (await fetch(path, { headers: { "X-Commander-Tab": tab }, credentials: "same-origin" })).status;
    }, gameId);
    expect(denied).toBe(404);
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
