import { expect, test } from "@playwright/test";

test("@browser-lifecycle Games and Decks load their lists independently", async ({ page }) => {
  let finishCompatibility: () => void = () => {};
  let finishFollows: () => void = () => {};
  const verify = new Promise<void>((resolve) => { finishCompatibility = resolve; });
  const follows = new Promise<void>((resolve) => { finishFollows = resolve; });
  const shared = { created_at: "2026-11-28T12:00:00Z", status: "paused" };
  const recent = [
    { ...shared, game_id: "1".repeat(32), room_id: "2".repeat(32), format_profile: "commander_duel" },
    { ...shared, game_id: "3".repeat(32), room_id: "4".repeat(32), format_profile: "commander_multiplayer" },
  ];
  await page.route("**/api/v1/me/decks", (route) => route.fulfill({ json: {
    decks: [{ id: "5".repeat(32), name: "Deck ready first", commanders: ["Yargle and Multani"] }],
  } }));
  await page.route((url) => url.pathname === "/api/v1/me/games", async (route) => {
    if (new URL(route.request().url()).searchParams.get("availability") === "summary") {
      await route.fulfill({ json: { games: recent } });
      return;
    }
    await verify;
    await route.fulfill({ json: { games: [recent[0], { ...recent[1], open_block: "game_rules_build_required" }] } });
  });
  await page.route("**/api/v1/me/deck-follows", async (route) => {
    await follows;
    await route.fulfill({ json: { decks: [] } });
  });

  try {
    await page.goto("/");
    await page.getByTestId("display-name").fill("Home loading reviewer");
    await page.getByTestId("create-guest").click();
    const history = page.getByRole("region", { name: "Recent games", exact: true });
    await expect(history.getByText("Commander duel", { exact: true })).toBeVisible();
    await expect(history.getByText("Checking replay availability…")).toBeVisible();
    await expect(history.getByRole("button", { name: "Open game" })).toHaveCount(0);

    finishCompatibility();
    await expect(history.getByRole("button", { name: "Open game" })).toHaveCount(1);
    await expect(history.getByText(/original rules build/i)).toBeVisible();
    await expect(history.getByText("Checking replay availability…")).toHaveCount(0);
    await page.getByRole("link", { name: "Decks", exact: true }).click();
    await page.getByRole("link", { name: /Your decks/ }).click();
    const library = page.getByRole("region", { name: "Saved decks", exact: true });
    await expect(library.getByRole("button", { name: "Use Deck ready first in a new table" })).toBeEnabled();
    await expect(history).toHaveCount(0);
  } finally {
    finishCompatibility();
    finishFollows();
  }
});

test("@browser-lifecycle keeps saved deck rows readable and actionable at desktop and phone widths", async ({ page }) => {
  const name = "Lantern Archive of the Silver Tide";
  const commanders = "Kamahl, Heart of Krosa and Tymna the Weaver";
  const id = "1".repeat(32);
  await page.route("**/api/v1/me/decks", (route) => route.fulfill({ json: {
    decks: [
      { id, name, commanders: ["Kamahl, Heart of Krosa", "Tymna the Weaver"], draft: { revision: 27, previous_id: null } },
      { id: "2".repeat(32), name: "Unfinished list", commanders: [] },
    ],
  } }));

  await page.setViewportSize({ width: 1366, height: 850 });
  await page.goto("/");
  await page.getByTestId("display-name").fill("Saved Decks reviewer");
  await page.getByTestId("create-guest").click();

  await page.getByRole("link", { name: "Decks", exact: true }).click();
  await page.getByRole("link", { name: /Your decks/ }).click();
  const library = page.getByRole("region", { name: "Saved decks", exact: true });
  const row = library.getByRole("listitem").filter({ hasText: name });
  const commander = row.getByText(commanders, { exact: true });
  const edit = row.getByRole("button", { name: `Edit ${name}`, exact: true });
  const use = row.getByRole("button", { name: `Use ${name} in a new table`, exact: true });
  const remove = row.getByRole("button", { name: `Remove ${name} from Saved decks`, exact: true });

  await expect(row.getByText(name, { exact: true })).toBeVisible();
  await expect(commander).toBeVisible();
  await expect(library.getByText("Commander not selected", { exact: true })).toBeVisible();
  await expect(library.getByText(/revision\s+\d+/i)).toHaveCount(0);
  await expect(edit).toBeVisible();

  const desktopCommander = await commander.boundingBox();
  const desktopEdit = await edit.boundingBox();
  if (!desktopCommander || !desktopEdit) throw new Error("Desktop row is missing its description or action.");
  expect(desktopEdit.x).toBeGreaterThan(desktopCommander.x + desktopCommander.width);

  await page.setViewportSize({ width: 360, height: 780 });
  await expect(use).toBeVisible();
  await expect(remove).toBeVisible();
  const phoneCommander = await commander.boundingBox();
  const phoneEdit = await edit.boundingBox();
  if (!phoneCommander || !phoneEdit) throw new Error("Phone row is missing its description or action.");
  expect(phoneEdit.y).toBeGreaterThan(phoneCommander.y + phoneCommander.height);
  expect(await row.evaluate((element) => element.scrollWidth)).toBe(await row.evaluate((element) => element.clientWidth));

  let removalRequests = 0;
  await page.route(`**/api/v1/me/decks/${id}`, (route) => {
    if (route.request().method() !== "DELETE") return route.fallback();
    removalRequests++;
    return route.fulfill({ status: 409, json: { detail: "Deck removal temporarily unavailable." } });
  });
  await remove.click();
  const confirmation = row.getByRole("group", { name: `Remove ${name}?`, exact: true });
  await expect(confirmation.getByText("Remove this list from Saved decks?")).toBeVisible();
  await confirmation.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(remove).toBeVisible();
  expect(removalRequests).toBe(0);

  await remove.click();
  await confirmation.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(page.getByRole("alert").getByText("Deck removal temporarily unavailable.", { exact: true })).toBeVisible();
  await expect(row).toBeVisible();
  expect(removalRequests).toBe(1);
});
