import { expect, test, type Page } from "@playwright/test";

async function enter(page: Page, name: string) {
  await page.goto("/");
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("heading", { name: "Find your table", exact: true })).toBeVisible();
}

test("@browser-lifecycle finds the AI game history with readable results and a winning deck link on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const guestId = "1".repeat(32);
  const gameId = "2".repeat(32);
  const deckId = "3".repeat(32);
  await page.route("**/api/v1/**", (route) => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest: {
        guest_id: guestId, display_name: "AI results viewer", expires_at: "2099-01-01",
      } } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: guestId, preferences: {}, colors: null } });
      case "/api/v1/me/decks":
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return route.fulfill({ json: { decks: [], has_more: false } });
      case "/api/v1/public/decks/" + deckId: return route.fulfill({ json: {
        deck: { id: deckId, name: "Storm Study", commanders: ["Storm Captain"],
          entries: [{ name: "Storm Captain", quantity: 1, board: "commander" }], saved_at: "2026-05-20T16:00:00Z" },
        card_details: {}, can_follow: false, is_owner: false, follower_count: 0,
      } });
      default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
    }
  });
  const requestedProfiles: string[] = [];
  let releaseInitial: () => void = () => {};
  let releaseFiltered: () => void = () => {};
  const initialVerification = new Promise<void>((resolve) => { releaseInitial = resolve; });
  const filteredVerification = new Promise<void>((resolve) => { releaseFiltered = resolve; });
  await page.route(/\/api\/v1\/ai-games(?:\?|$)/, async (route) => {
    const query = new URL(route.request().url()).searchParams;
    requestedProfiles.push(query.get("profile") || "");
    const summary = query.get("availability") === "summary";
    if (!summary) await (query.has("profile") ? filteredVerification : initialVerification);
    await route.fulfill({ json: {
      matches: [{
        game_id: gameId, created_at: "2026-05-20T16:00:00Z", format_profile: "commander_duel",
        codex_seats: 1, status: "complete", outcome: summary ? null : "codex_win", winning_model: summary ? null : "pilot-blue",
        winning_deck: summary ? null : { name: "Storm Study", commanders: ["Talrand, Sky Summoner"], public_id: deckId },
        can_rejoin: false, can_watch: true,
      }],
      has_more: false,
      overview: { matches: 1, settled_matches: summary ? 0 : 1, codex_wins: summary ? 0 : 1, draws: 0,
        unfinished: 0, pending: summary ? 1 : 0, unavailable: 0, aborted: 0 },
      models: summary ? [] : [{ model: "pilot-blue", format_profile: "commander_duel", seats: 1, wins: 1, draws: 0 }],
    } });
  });
  await page.goto("/");
  await page.getByRole("link", { name: "Games", exact: true }).click();
  await page.getByRole("link", { name: "AI games", exact: true }).click();
  await expect(page.getByRole("heading", { name: "AI games", exact: true })).toBeVisible();
  try {
    await expect(page.getByText("Completed", { exact: true })).toBeVisible();
    await expect(page.getByText("1 result pending", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "View game" })).toHaveCount(0);
  } finally {
    releaseInitial();
  }
  await expect(page.getByRole("table", { name: "Results by model" })).toBeVisible();
  await expect(page.getByRole("button", { name: "View game" })).toBeVisible();
  await expect(page.getByRole("rowheader", { name: "pilot-blue" })).toBeVisible();
  await expect(page.getByText("Codex won · pilot-blue")).toBeVisible();
  await expect(page.getByRole("link", { name: "Storm Study" })).toHaveAttribute("href", "#/decks/" + deckId);
  await page.getByRole("combobox", { name: "Format", exact: true }).selectOption("commander_duel");
  try {
    await expect.poll(() => requestedProfiles).toContain("commander_duel");
    await expect(page.getByText("Completed", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "View game" })).toHaveCount(0);
  } finally {
    releaseFiltered();
  }
  await expect(page.getByRole("button", { name: "View game" })).toBeVisible();
  const gameLists = page.getByRole("navigation", { name: "Game lists", exact: true });
  await expect(gameLists.getByRole("link", { name: "AI games", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(gameLists.getByRole("link", { name: "Public tables", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(391);

  const publicDeck = page.getByRole("region", { name: "Storm Study", exact: true });
  await page.getByRole("link", { name: "Storm Study", exact: true }).click();
  await expect(page).toHaveURL(new RegExp("/decks/" + deckId + "$"));
  await expect(publicDeck.getByRole("list", { name: "Deck entries" }).getByText("Storm Captain", { exact: true })).toBeVisible();
  await expect(gameLists).toHaveCount(0);
  await page.goBack();
  await expect(page).toHaveURL(/#\/games\/ai$/);
  await expect(gameLists.getByRole("link", { name: "AI games", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("link", { name: "Storm Study", exact: true })).toBeVisible();
  await expect(publicDeck).toHaveCount(0);
  await page.goForward();
  await expect(page).toHaveURL(new RegExp("/decks/" + deckId + "$"));
  await expect(publicDeck).toBeVisible();
});

test("@browser-lifecycle refreshes the player directory after the manager marks and restores a system account", async ({ page }) => {
  await enter(page, "System account operator");
  const account = { id: "4".repeat(32), display_name: "Rules QA", system_account: false };
  const flips: boolean[] = [];
  await page.route(/\/api\/v1\/me\/system-accounts(?:[/?]|$)/, async (route) => {
    if (route.request().method() === "PUT") {
      account.system_account = route.request().postDataJSON().system_account;
      flips.push(account.system_account);
      await route.fulfill({ json: { system_account: account.system_account } });
      return;
    }
    const query = new URL(route.request().url()).searchParams.get("query");
    await route.fulfill({ json: { can_manage: true, accounts: query || account.system_account ? [account] : [] } });
  });
  await page.route(/\/api\/v1\/profiles(?:\?|$)/, async (route) => {
    await route.fulfill({ json: { profiles: account.system_account ? [] : [
      { id: "5".repeat(32), display_name: account.display_name, following: false },
    ] } });
  });
  await page.getByRole("link", { name: "Find players" }).click();
  await expect(page.getByRole("link", { name: "Rules QA" })).toBeVisible();
  await page.locator("summary", { hasText: "Manage system accounts" }).click();
  await page.getByLabel("Search accounts by name").fill("Rules");
  await page.getByRole("button", { name: "Search accounts" }).click();
  const checkbox = page.getByRole("checkbox", { name: "System account for Rules QA" });
  await checkbox.click();
  await expect(checkbox).toBeChecked();
  await expect(page.getByRole("link", { name: "Rules QA" })).toHaveCount(0);
  await checkbox.click();
  await expect(checkbox).not.toBeChecked();
  await expect(page.getByRole("link", { name: "Rules QA" })).toBeVisible();
  expect(flips).toEqual([true, false]);
});
