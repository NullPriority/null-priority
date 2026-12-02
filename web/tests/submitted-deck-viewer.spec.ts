import { expect, test, type Route } from "@playwright/test";
import { startPlaytestPod } from "./support/playtest";
import { viewRevision } from "./support/progress";
import { openGameMenu } from "./support/startup";

const image = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGOQNVH5DwACXAF1yAlG6QAAAABJRU5ErkJggg==", "base64",
);
const cardImage = /\/api\/v1\/cards\/[^/]+\/image(?:\?|$)/;
const serveImage = (route: Route) => route.fulfill({ contentType: "image/png", body: image });

test("@browser-lifecycle opens only the seated player's submitted deck and preserves the table", async ({ browser }) => {
  test.setTimeout(120_000);
  const { contexts, pages: [host, opponent] } = await startPlaytestPod(browser, [
    { commander: "Yargle and Multani", cards: "98 Swamp (m21) 269 *F*\n1 Forest" },
    { commander: "Adeline, Resplendent Cathar", cards: "99 Plains" },
  ], 62036, { width: 1440, height: 820 }, undefined, async (page) => {
    await page.context().route(cardImage, serveImage);
  }, async (owner) => {
    await owner.getByLabel("Table visibility").selectOption("public");
    await owner.evaluate(async () => {
      const module = "/src/api.ts";
      const { api } = await import(module);
      const { guest_id: guest } = await api.tableSettings();
      await api.updateTableSettings(guest, { preferences: { autoPass: false } });
    });
  });
  const spectatorContext = await browser.newContext();
  try {
    for (const page of [host, opponent]) {
      const autoPass = page.getByTestId("auto-pass-toggle");
      if (await autoPass.getAttribute("aria-pressed") === "true") await autoPass.click();
      await expect(autoPass).toHaveAttribute("aria-pressed", "false");
    }
    const revisions = await Promise.all([viewRevision(host), viewRevision(opponent)]);
    const commands: string[] = [];
    for (const context of [...contexts, spectatorContext]) context.on("request", (request) => {
      if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/commands")) {
        commands.push(request.url());
      }
    });

    const dock = host.getByRole("group", { name: "Seat A card zones" });
    const openDeck = dock.getByRole("button", { name: "Browse your library", exact: true });
    await expect(dock.getByRole("button", { name: "Library 92", exact: true })).toBeVisible();
    await expect(dock.locator('[data-target-zone="A-known_top"] + button')).toHaveAccessibleName("Browse your library");
    const response = host.waitForResponse((reply) => new URL(reply.url()).pathname.endsWith("/my-deck"));
    await openDeck.click();
    const library = host.getByRole("dialog", { name: "Your library", exact: true });
    await expect(library.getByText("92 cards in library", { exact: true })).toBeVisible();
    await library.getByRole("combobox", { name: "Card type" }).selectOption("Land");
    await library.getByRole("combobox", { name: "Mana value" }).selectOption("0");
    await expect(library.getByRole("heading", { name: /Lands/ })).toBeVisible();
    const popupReady = host.waitForEvent("popup");
    await library.getByRole("button", { name: "Open in window", exact: true }).click();
    const popup = await popupReady;
    await popup.route(cardImage, serveImage);
    await popup.getByLabel("Show submitted deck").check();
    const deckReply = await response;
    expect(deckReply.request().method()).toBe("GET");
    expect(deckReply.headers()["cache-control"]).toBe("private, no-store");
    await expect(popup.getByRole("heading", { name: "Your library", exact: true })).toBeVisible();
    await expect(popup.getByText("Playtest deck A", { exact: true })).toBeVisible();
    await expect(popup.getByRole("heading", { name: "Commander · 1" })).toBeVisible();
    await expect(popup.getByRole("heading", { name: "Main deck · 99" })).toBeVisible();
    await expect(popup.getByRole("button", { name: /Swamp/ })).toContainText("98 ×");
    await expect(popup.getByRole("button", { name: /Swamp/ })).toContainText("M21 #269 · Foil");
    await expect(popup.getByText(/Plains|Adeline|Playtest deck B/)).toHaveCount(0);

    await popup.getByRole("button", { name: /Swamp/ }).click();
    const selected = popup.getByRole("region", { name: "Selected card" });
    await expect(selected).toContainText("Basic Land");
    await expect(selected.locator("img")).toHaveAttribute("src", /^https?:\/\/.+\/api\/v1\/cards\/.+edition=m21&collector=269/);
    await popup.getByRole("button", { name: /Swamp/ }).press("ArrowUp");
    await expect(selected.getByRole("heading", { name: "Forest" })).toBeVisible();
    await popup.getByRole("button", { name: "Card grid", exact: true }).click();
    await expect(popup.getByRole("button", { name: "Card grid", exact: true })).toHaveAttribute("aria-pressed", "true");
    const search = popup.getByRole("searchbox", { name: "Search cards" });
    await search.fill("foREST");
    await expect(popup.getByRole("button", { name: /Forest/ })).toBeVisible();
    await expect(popup.getByRole("button", { name: /Swamp/ })).toHaveCount(0);

    const fallbackTrigger = opponent.getByRole("button", { name: "Browse your library", exact: true });
    await fallbackTrigger.click();
    const fallback = opponent.getByRole("dialog", { name: "Your library", exact: true });
    await fallback.getByLabel("Show submitted deck").check();
    await expect(fallback.getByText("Playtest deck B", { exact: true })).toBeVisible();
    await expect(fallback.getByRole("button", { name: /Plains/ })).toContainText("99 ×");
    const fallbackSearch = fallback.getByRole("searchbox", { name: "Search cards" });
    await fallbackSearch.fill("Swamp");
    await expect(fallback.getByRole("status")).toHaveText("No matching cards.");
    await opponent.keyboard.press("Escape");
    await expect(fallback).toHaveCount(0);
    await expect(fallbackTrigger).toBeFocused();

    const gameId = await host.locator(".game-shell").getAttribute("data-game-id");
    const spectator = await spectatorContext.newPage();
    await spectator.goto("/#/watch/" + gameId);
    await spectator.getByTestId("display-name").fill("Submitted deck spectator");
    await spectator.getByTestId("create-guest").click();
    await spectator.getByRole("button", { name: "Watch game", exact: true }).click();
    await expect(spectator.getByTestId("watch-mode")).toBeVisible();
    await expect(spectator.getByRole("button", { name: "Browse your library", exact: true })).toHaveCount(0);

    const activity = host.getByTestId("activity-panel");
    await expect(activity.getByRole("list", { name: "Recent activity" })).toBeVisible();
    const cardViewerReady = host.waitForEvent("popup");
    await host.getByRole("button", { name: "Open in window", exact: true }).click();
    const cardViewer = await cardViewerReady;
    await expect(cardViewer.getByTestId("card-inspector-expanded")).toBeVisible();
    await expect(activity.getByRole("list", { name: "Recent activity" })).toHaveCount(0);
    await cardViewer.close();

    expect(await Promise.all([viewRevision(host), viewRevision(opponent)])).toEqual(revisions);
    await openGameMenu(host);
    const closed = popup.waitForEvent("close");
    await host.getByRole("button", { name: "Leave room", exact: true }).click();
    await closed;
    await expect(host.getByRole("heading", { name: "Find your table" })).toBeVisible();
    expect(commands).toEqual([]);
  } finally {
    await Promise.all([...contexts, spectatorContext].map((context) => context.close()));
  }
});
