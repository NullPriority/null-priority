import { allowArtwork } from "./support/personalModel";
import { expect, test } from "@playwright/test";
import type { CatalogDeckCard, WorkspaceDeck } from "../src/api.ts";

test("@browser-lifecycle draft artwork controls require a save and open the exact owned face after reload", async ({ page }) => {
  const deckId = "4".repeat(32);
  const guestId = "5".repeat(32);
  const revisionId = "6".repeat(32);
  const fixtureName = "Fixture clockwork";
  const fixtureOracle = "10000000-0000-4000-8000-000000000011";
  const path = "/api/v1/me/decks/" + deckId;
  const savedUrl = "/#/decks/" + deckId;
  const selectedImage = path + "/artwork/revisions/" + revisionId + "/faces/" + fixtureOracle + "/0/image";
  const fixtureEntry: CatalogDeckCard = { name: fixtureName, cid: fixtureOracle.slice(0, 8), type_line: "Artifact Creature", mana_cost: "{2}", mana_value: 2 };
  const summary = { id: deckId, name: "Fixture deck", commanders: [], draft: { revision: 1, previous_id: null } };
  const writeRequests: string[] = [];
  const mediaReads: string[] = [];
  let artworkReads = 0;
  let definition: WorkspaceDeck | undefined;
  let png = "";
  const bulkPath = path + "/artwork/candidates/discard-drafts";
  const drafts = ["7".repeat(32), "8".repeat(32)].map(id => ({
    id, oracle: fixtureOracle, face: 0, status: "ready", kind: "full_card",
    approved: false, is_selected: false, origin: "generation", attempt: 1,
  }));
  let candidates: typeof drafts = [];

  await page.route("**/api/v1/**", (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === "GET" && url.pathname.startsWith(path + "/artwork/") && url.pathname.endsWith("/image")) {
      mediaReads.push(url.pathname);
    }
    if (request.method() !== "GET" && url.pathname.startsWith("/api/v1/me/decks/")) {
      writeRequests.push(request.method() + " " + url.pathname);
    }
    switch (url.pathname) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest: { guest_id: guestId, display_name: "Fixture artist", expires_at: "2099-01-01" } } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: guestId, preferences: {}, colors: null } });
      case "/api/v1/me/decks": return route.fulfill({ json: { decks: definition ? [summary] : [] } });
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return route.fulfill({ json: { decks: [], has_more: false } });
      case "/api/v1/me/deck-editor/search": return route.fulfill({ json: { cards: [fixtureEntry] } });
      case "/api/v1/me/decks/draft": {
        const draft = request.postDataJSON();
        definition = { name: draft.name, entries: draft.entries, commanders: [] };
        return route.fulfill({ json: { deck: summary, definition } });
      }
      case path: return route.fulfill({ json: { summary, deck: definition, card_details: { [fixtureName]: fixtureEntry }, primer: null } });
      case path + "/artwork":
        artworkReads++;
        return route.fulfill({ json: {
          deck_revision: deckId, theme: "", reference: "", generation_available: false, full_card_verification_available: false,
          cards: [{ oracle: fixtureOracle, name: fixtureName, faces: [fixtureName] }], candidates,
          revisions: [{ id: revisionId, name: "Fixture highlight", faces: [{ oracle: fixtureOracle, face: 0 }] }],
          selected_revision: revisionId, publication: { deck_public: false, shared_revision: null },
        } });
      case bulkPath:
        expect(request.postDataJSON()).toEqual({ deck_revision: deckId, candidates: drafts.map(draft => draft.id) });
        candidates = [];
        return route.fulfill({ json: { discarded: drafts.map(draft => draft.id) } });
      case selectedImage:
        return route.fulfill({ json: { png, card: {
          name: fixtureName, display_name: "Fixture copper crest", mana_cost: "{2}", type_line: "Artifact Creature",
          oracle_text: "This is the original fixture text.", colors: [], power: "2", toughness: "2",
          index: 0, count: 1, loyalty: null, defense: null,
        } } });
      default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
    }
  });

  await allowArtwork(page);
  await page.goto("/#/decks/new");
  png = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 48;
    canvas.height = 36;
    const paint = canvas.getContext("2d")!;
    paint.fillStyle = "#19334f";
    paint.fillRect(0, 0, 48, 36);
    paint.fillStyle = "#d0a870";
    paint.fillRect(9, 9, 28, 14);
    return canvas.toDataURL("image/png").split(",")[1];
  });

  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill(summary.name);
  await workspace.getByRole("button", { name: "Build from scratch", exact: true }).click();
  await workspace.getByRole("searchbox", { name: "Find a card" }).fill(fixtureName);
  await workspace.getByRole("button", { name: "Add " + fixtureName + " to Mainboard", exact: true }).click();
  const artwork = workspace.getByRole("button", { name: "Artwork for " + fixtureName, exact: true });
  const artworkLink = workspace.locator("header").getByRole("link", { name: "Artwork", exact: true });
  const save = workspace.getByRole("button", { name: "Save draft", exact: true });
  await expect(workspace.getByRole("list", { name: "Deck entries" })).toContainText(fixtureName);
  await expect(artwork).toHaveCount(0);
  await expect(artworkLink).toHaveCount(0);
  await expect(save).toBeEnabled();
  expect(artworkReads).toBe(0);
  expect(mediaReads).toEqual([]);

  await save.click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  await expect(page).toHaveURL(new RegExp("/decks/" + deckId + "$"));
  await expect(artwork).toBeVisible();
  await expect(artworkLink).toHaveAttribute("href", savedUrl.slice(1) + "/artwork");
  // Warm the saved face before switching. Opening Design cards should reuse
  // the same metadata and private preview, even when the size differs.
  await expect.poll(() => mediaReads.length).toBeGreaterThan(0);
  const warmed = { reads: artworkReads, images: mediaReads.length };
  await artworkLink.click();
  await expect(page.getByTestId("deck-artwork").locator(".workbench-card-image img").first()).toBeVisible();
  expect({ reads: artworkReads, images: mediaReads.length }).toEqual(warmed);

  await page.goto("/");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Find your table", exact: true })).toBeVisible();
  await expect(artwork).toHaveCount(0);
  await page.goto(savedUrl);
  await page.reload();
  await expect(artwork).toBeVisible();
  const editorImage = page.waitForRequest((request) => request.method() === "GET"
    && new URL(request.url()).pathname === selectedImage && page.url().endsWith("/artwork/" + fixtureOracle));
  await artwork.focus();
  await artwork.press("Enter");
  await expect(page).toHaveURL(new RegExp("/artwork/" + fixtureOracle + "$"));
  await editorImage;
  const panel = page.getByTestId("deck-artwork");
  await expect(panel.getByRole("heading", { name: "Alternate artwork" })).toBeFocused();
  const face = panel.getByTestId("artwork-card-face");
  await expect(face).toContainText("Fixture copper crest");
  await expect.poll(() => face.getByRole("img", { name: "Alternate artwork for " + fixtureName }).evaluate(
    (image) => (image as HTMLImageElement).naturalWidth)).toBe(48);
  expect([...new Set(mediaReads)]).toEqual([selectedImage]);
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await expect.poll(() => face.evaluate((element) => {
      const box = element.getBoundingClientRect();
      return Math.abs(box.width / box.height - 63 / 88);
    })).toBeLessThan(.001);
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth
      - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  }
  await page.setViewportSize({ width: 1440, height: 900 });

  candidates = drafts;
  await page.reload();
  const discardAll = panel.getByRole("button", { name: "Discard all", exact: true });
  await expect(discardAll).toBeEnabled();
  page.once("dialog", dialog => dialog.dismiss());
  await discardAll.click();
  expect(writeRequests).toEqual(["POST /api/v1/me/decks/draft"]);
  page.once("dialog", dialog => dialog.accept());
  await discardAll.click();
  await expect(panel.getByRole("status").filter({ hasText: "Discarded 2 drafts." })).toBeVisible();
  await expect(discardAll).toHaveCount(0);
  await expect(panel.getByTestId("artwork-card-face")).toContainText("Fixture copper crest");

  await panel.getByRole("link", { name: "Fixture deck", exact: true }).click();
  await expect(artwork).toBeFocused();
  await expect(panel).toHaveCount(0);
  await workspace.getByLabel("Quantity", { exact: true }).fill("2");
  await expect(artwork).toHaveCount(0);
  await expect(artworkLink).toBeVisible();
  await expect(workspace.getByRole("checkbox", { name: /Carry selected artwork when saving/ })).toBeChecked();
  expect(writeRequests).toEqual(["POST /api/v1/me/decks/draft", "POST " + bulkPath]);
});
