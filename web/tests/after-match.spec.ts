import { expect, test } from "@playwright/test";
import { clickMove, driveTo, evidence, startPlaytestPod } from "./support/playtest.ts";
import { openGameMenu, startRoomGame } from "./support/startup.ts";

test("@browser-lifecycle visually editing a saved deck keeps its tags and chosen printing", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("display-name").fill("Deck editor playtester");
  await page.getByTestId("create-guest").click();
  await page.getByTestId("create-room").click();
  await page.getByTestId("deck-paste-toggle").click();
  await page.getByTestId("deck-name").fill("Original editor list");
  await page.getByTestId("commander-name").fill("Krenko, Tin Street Kingpin");
  await page.getByTestId("deck-list").fill(
    "Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n98 Mountain\n1 Command Tower (cmr) 479 #Ramp",
  );
  const imported = page.waitForResponse((response) => response.url().endsWith("/deck") && response.request().method() === "PUT");
  await page.getByTestId("submit-deck").click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  const original = (await (await imported).json()).deck;
  await page.getByTestId("unready-deck").click();
  const current = { set_code: "cmr", collector_number: "479", language: "en", scryfall_id: "64e72ac3-2b4f-43d8-9708-afe1b67c5d00" };
  const printing = { set_code: "sld", collector_number: "758", language: "en", scryfall_id: "bdbf73e9-91ff-4c25-b618-62d652e75587" };
  const alternate = { set_code: "cmr", collector_number: "350", language: "ja", scryfall_id: "ba96faa9-2e4f-45b8-851a-0cdb7b40270b" };
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => {
    const params = new URL(route.request().url()).searchParams;
    const name = params.get("name");
    if (name !== "Command Tower") return route.abort();
    const includeOtherLanguages = params.get("include_other_languages") === "true";
    const secondPage = params.get("page") === "2";
    return route.fulfill({ json: {
      name, cid: "0895c9b7", mana_cost: "", mana_value: 0, type_line: "Land",
      has_more: !secondPage,
      printings: secondPage
        ? [{ printing, set_name: "Secret Lair Drop", finishes: ["nonfoil"] }]
        : [
          { printing: current, set_name: "Commander Legends", finishes: ["nonfoil", "foil"] },
          ...(includeOtherLanguages ? [{ printing: alternate, set_name: "Commander Legends", finishes: ["nonfoil"] }] : []),
        ],
    } });
  });
  const editor = page.getByRole("region", { name: "Visual deck editor" });
  await expect(editor).toBeVisible();
  await editor.getByLabel("Filter cards, types, and tags").fill("Ramp");
  const tower = editor.getByRole("button", { name: /^1 copies Command Tower / });
  await expect(tower).toHaveCount(1);
  await tower.click();
  const opener = editor.getByRole("button", { name: "Browse printings" });
  await opener.press("Enter");
  const gallery = page.getByRole("dialog", { name: "Printings for Command Tower" });
  await expect(gallery.getByRole("heading")).toBeFocused();
  await expect(gallery.getByRole("button", { name: /CMR #479/ })).toHaveAttribute("aria-current", "true");
  await expect(gallery.getByRole("button", { name: /Japanese/ })).toHaveCount(0);
  await gallery.getByRole("checkbox", { name: "Show alternate languages" }).check();
  await expect(gallery.getByRole("button", { name: /CMR #350.*Japanese/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(gallery).toBeHidden();
  await expect(opener).toBeFocused();
  await expect(editor).toContainText("CMR #479");
  await opener.click();
  await gallery.getByRole("button", { name: /CMR #350.*Japanese/ }).click();
  await expect(editor).toContainText("CMR #350 · Japanese");
  await opener.click();
  await gallery.getByRole("checkbox", { name: "Show alternate languages" }).uncheck();
  await expect(gallery.getByRole("figure", { name: "Current printing" })
    .getByText(/^CMR #350 · Japanese\b/)).toBeVisible();
  await expect(gallery.getByRole("button", { name: /Japanese/ })).toHaveCount(0);
  await gallery.getByRole("button", { name: "Next", exact: true }).click();
  await expect(gallery.getByText("1–1 of 1 · Page 2")).toBeVisible();
  await gallery.getByRole("button", { name: /Secret Lair Drop/ }).press("Enter");
  await expect(gallery).toBeHidden();
  await expect(editor).toContainText("SLD #758");
  await page.getByTestId("deck-name").fill("Edited visual list");
  const updated = page.waitForResponse((response) => response.url().endsWith("/deck") && response.request().method() === "PUT");
  await page.getByTestId("submit-deck").click();
  const result = await updated;
  expect(result.ok()).toBe(true);
  const saved = (await result.json()).deck;
  expect(saved.deck_id).not.toBe(original.deck_id);
  const { edited, library } = await page.evaluate(async (url) => {
    const headers = { "X-Commander-Tab": sessionStorage.getItem("commander-browser-tab") ?? "" };
    const [submitted, saved] = await Promise.all([
      fetch(url, { headers }), fetch("/api/v1/me/decks", { headers }),
    ]);
    if (!submitted.ok || !saved.ok) throw new Error(`Could not read the room deck or library: ${submitted.status}/${saved.status}`);
    return { edited: await submitted.json(), library: (await saved.json()).decks };
  }, result.url());
  expect(edited.source_deck_id).toBe(original.saved_deck_id);
  expect(edited.deck.entries.find((entry: { name: string }) => entry.name === "Command Tower")).toMatchObject({
    tags: ["#Ramp"], printing: { ...printing, finish: "nonfoil" },
  });
  expect(library).toEqual([expect.objectContaining({ id: original.saved_deck_id, name: original.name })]);
  await page.getByTestId("unready-deck").click();
  await expect(page.getByTestId("deck-name")).toHaveValue("Edited visual list");
  await editor.getByLabel("Filter cards, types, and tags").fill("Ramp");
  await tower.click();
  await expect(editor).toContainText("SLD #758");
});

test("@browser-lifecycle @playtest-rematch finish a game, find saved decks, and play a fresh match", async ({ browser }, info) => {
  test.setTimeout(240_000);
  const deck = { commander: "Yargle and Multani", cards: "99 Swamp" };
  const { contexts, pages } = await startPlaytestPod(browser, [deck, deck], 19191);
  const [host, opponent] = pages;
  try {
    await driveTo(pages, host.getByTestId("action-pass"), info, "Hold a priority window");
    const game = host.locator(".game-shell");
    const previousId = await game.getAttribute("data-game-id");
    expect(previousId).toBeTruthy();
    await openGameMenu(host);
    await host.getByTestId("action-concede").click();
    const confirmation = host.getByTestId("choice-dialog");
    await expect(confirmation).toContainText("Concede game");
    await host.keyboard.press("Escape");
    await expect(confirmation).toHaveCount(0);
    await expect(host.getByTestId("game-over-banner")).toHaveCount(0);
    await openGameMenu(host);
    await host.getByTestId("action-concede").click();
    await clickMove(host, confirmation.getByTestId("submit-choice"));

    await expect(opponent.getByTestId("game-over-banner")).toContainText("Seat B wins");
    await evidence(host, info, "finished-game-actions");
    await host.getByTestId("game-over-banner").getByRole("button", { name: "Leave room" }).click();
    await host.getByRole("link", { name: "Decks", exact: true }).click();
    const saved = host.getByRole("complementary", { name: "Your decks" });
    await expect(saved).toContainText("Playtest deck A");
    await expect(saved).not.toContainText("Playtest deck B");
    await evidence(host, info, "saved-decks");
    await saved.getByRole("link", { name: /Playtest deck A/ }).click();
    await expect(host.locator(".visual-deck-editor")).toContainText("Swamp");
    await host.getByRole("link", { name: "Back to Your decks" }).click();
    await host.goto("/");
    const recent = host.getByRole("region", { name: "Recent games" });
    await host.getByRole("link", { name: "Your profile", exact: true }).click();
    await expect(recent).toContainText("Complete");
    await recent.getByRole("button", { name: /^View game.*Complete/ }).click();
    await expect(game).toHaveAttribute("data-game-id", previousId!);
    await expect(host.getByTestId("own-hand")).toHaveCount(0);
    const rematch = host.getByTestId("game-over-banner").getByRole("button", { name: "Start a new game" });
    await expect(rematch).toBeVisible();

    await rematch.click();
    await opponent.bringToFront();
    await expect(host.getByTestId("deck-ready-summary")).toHaveCount(0);
    await expect(opponent.getByTestId("submit-deck")).toBeVisible();
    await expect(opponent.getByTestId("deck-ready-summary")).toHaveCount(0);
    await opponent.getByTestId("submit-deck").click();
    await expect(opponent.getByTestId("deck-ready-summary")).toContainText("Playtest deck B");
    // The rematch first restores the submitted deck into the visual editor.
    // Choose the saved source explicitly before exercising its edit action.
    await expect(host.getByTestId("deck-name")).toHaveValue("Playtest deck A");
    await host.getByRole("combobox", { name: "Select saved deck" }).selectOption({ label: "Playtest deck A" });
    await host.getByRole("button", { name: "Edit saved list" }).click();
    await expect(host.locator(".visual-deck-editor")).toContainText("Swamp");
    await host.getByTestId("deck-name").fill("Rematch deck");
    await host.getByTestId("submit-deck").click();
    await expect(host.getByTestId("deck-ready-summary")).toContainText("Rematch deck");
    const deckChecks = host.getByRole("region", { name: "Your deck checks" });
    await expect(deckChecks).toContainText("Commander legality");
    await expect(deckChecks).toContainText("Passed current checks");
    await expect(deckChecks).toContainText("Match readiness");
    await startRoomGame(host);
    await expect(game).not.toHaveAttribute("data-game-id", previousId!);
    await expect(host.getByTestId("action-keep")).toBeVisible();
    await clickMove(host, host.getByTestId("action-keep"));
    await expect(opponent.getByTestId("action-keep")).toBeVisible();
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
