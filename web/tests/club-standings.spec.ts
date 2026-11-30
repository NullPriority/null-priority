import { expect, test } from "@playwright/test";

import { driveTo, startPlaytestPod } from "./support/playtest";
import { openGameMenu } from "./support/startup";

test("@browser-lifecycle publishes the exact completed club match after a second player confirms", async ({ browser }, info) => {
  test.setTimeout(165_000);
  const deck = { commander: "Yargle and Multani", cards: "99 Swamp" };
  const { contexts, pages: [host, other] } = await startPlaytestPod(
    browser, [deck, deck], 15283, undefined, undefined,
    (page) => page.route("**/api/v1/cards/*/image?*", (route) => route.abort()),
    async (page) => { await page.getByRole("combobox", { name: "Table visibility" }).selectOption("invite"); },
  );
  const outside = await browser.newContext();
  contexts.push(outside);
  try {
    const gameId = await host.locator(".game-shell").getAttribute("data-game-id");
    expect(gameId).toBeTruthy();
    await driveTo([host, other], host.getByTestId("action-pass"), info, "Reach the conceded priority window");
    await openGameMenu(host);
    await host.getByTestId("action-concede").click();
    await host.getByTestId("choice-dialog").getByTestId("submit-choice").click();
    await expect(other.getByTestId("game-over-banner")).toContainText("Seat B wins");

    await Promise.all([host, other].map(async (page) => {
      await page.getByRole("button", { name: "Leave room", exact: true }).click();
      await expect(page.getByRole("link", { name: "Clubs", exact: true })).toBeVisible();
    }));
    await host.getByRole("link", { name: "Clubs", exact: true }).click();
    const directory = host.getByRole("region", { name: "Clubs", exact: true });
    await expect(directory.getByLabel("Club name")).toBeVisible();
    await directory.getByLabel("Club name").fill("Recorded games club");
    await directory.getByRole("button", { name: "Create private club", exact: true }).click();
    const club = host.getByRole("region", { name: "Recorded games club", exact: true });
    await club.getByRole("button", { name: "Create invite link", exact: true }).click();
    const clubUrl = host.url();
    const invite = club.getByRole("textbox", { name: "Invite link", exact: true });
    await expect(invite).toBeVisible();
    await other.goto(await invite.inputValue());
    await other.getByRole("button", { name: "Accept invite", exact: true }).click();

    await host.reload();
    const hostStandings = host.getByRole("region", { name: "Standings", exact: true });
    const otherStandings = other.getByRole("region", { name: "Standings", exact: true });
    await hostStandings.getByRole("combobox", { name: "Your completed match" }).selectOption(gameId!);
    await hostStandings.getByRole("button", { name: "Report match", exact: true }).click();
    const pending = hostStandings.getByRole("list", { name: "Matches awaiting confirmation" });
    await expect(pending.getByText("Playtester B won", { exact: true })).toBeVisible();
    await expect(hostStandings.getByText("No confirmed matches yet.", { exact: true })).toBeVisible();
    await expect(hostStandings.getByRole("button", { name: "Confirm match", exact: true })).toHaveCount(0);

    await other.reload();
    await otherStandings.getByRole("button", { name: "Confirm match", exact: true }).click();
    const recent = otherStandings.getByRole("list", { name: "Recent confirmed results", exact: true });
    await expect(recent.getByRole("listitem")).toHaveCount(1);
    await expect(recent.getByText("Playtester B won", { exact: true })).toBeVisible();
    await expect(recent.getByRole("link")).toHaveCount(0);
    await expect(otherStandings.getByRole("list", { name: "Matches awaiting confirmation" })).toHaveCount(0);

    await host.reload();
    const ranks = hostStandings.getByRole("list", { name: "Club standings", exact: true });
    await expect(ranks.getByRole("listitem").filter({ hasText: "Playtester A" })).toContainText("0 wins · 1 loss · 0 draws");
    await expect(ranks.getByRole("listitem").filter({ hasText: "Playtester B" })).toContainText("1 win · 0 losses · 0 draws");
    await expect(hostStandings.getByRole("link")).toHaveCount(0);

    const reader = await outside.newPage();
    await reader.goto("/");
    await reader.getByTestId("display-name").fill("Club outsider");
    await reader.getByTestId("create-guest").click();
    await expect(reader.getByRole("link", { name: "Clubs", exact: true })).toBeVisible();
    await reader.goto(clubUrl);
    await expect(reader.getByRole("alert")).toHaveText("Club not found.");
    await expect(reader.getByText("Playtester B won", { exact: true })).toHaveCount(0);
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
