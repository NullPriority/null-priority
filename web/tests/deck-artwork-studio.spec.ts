import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

const thalia = { oracle: "9b7f1d05-707c-4ed3-9f0e-8ced1232c2ee", name: "Thalia, Guardian of Thraben" };
const vivi = { oracle: "0452be2a-e97a-4269-a9e3-b616265ecb2e", name: "Vivi Ornitier" };
const deckId = "f".repeat(32);
const revision = "a".repeat(64);
const candidate = "e".repeat(32);
const deckPath = "/api/v1/me/decks/" + deckId;
const artworkPath = deckPath + "/artwork";
const subject = "Aster Vale, Gatewarden";
const ink = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zs1sAAAAASUVORK5CYII=";
const source = { ...thalia, faces: [thalia.name], commander: true,
  printing: { set_code: "dka", collector_number: "24", language: "en" } };
const deckSummary = { id: deckId, name: "Studio proof", commanders: [thalia.name], draft: { revision: 1 } };

test("@browser-lifecycle per-card artwork composes templates without changing the deck theme", async ({ page }, testInfo) => {
  const generationRequests: unknown[] = [];
  const visualDirectory = process.env.MTG_ARTWORK_STUDIO_VISUAL_DIR;
  const visual = (file: string) => visualDirectory ? readFileSync(join(visualDirectory, file)).toString("base64") : ink;
  const individualDraft = { id: candidate, oracle: thalia.oracle, face: 0, origin: "generation",
    status: "ready", approved: false, attempt: 1, layered: true, kind: "full_card", display_name: subject };
  await page.route("**/api/v1/**", async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path.startsWith("/api/v1/cards/")) {
      return route.fulfill({ contentType: "image/png", body: Buffer.from(visual("thalia-original.png"), "base64") });
    }
    switch (path) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest: { guest_id: "c".repeat(32),
        display_name: "Artist", expires_at: "2099-01-01" } } });
      case "/api/v1/me/table-preferences":
        return route.fulfill({ json: { guest_id: "c".repeat(32), preferences: {}, colors: null } });
      case "/api/v1/me/decks": return route.fulfill({ json: { decks: [deckSummary] } });
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return route.fulfill({ json: { decks: [], has_more: false } });
      case deckPath: return route.fulfill({ json: { summary: deckSummary, deck: {
        name: deckSummary.name, entries: [{ name: thalia.name, quantity: 1, board: "commander" },
          { name: vivi.name, quantity: 1, board: "mainboard" }], commanders: [thalia.name],
      }, card_details: {}, primer: null } });
      case artworkPath: return route.fulfill({ json: {
        deck_revision: revision, theme: "", reference: "", generation_available: true, generation_provider: "codex",
        full_card_generation_available: true, full_card_printing_reference_available: true, full_card_verification_available: true,
        cards: [{ ...vivi, faces: [vivi.name] }, source], candidates: generationRequests.length ? [individualDraft] : [],
        revisions: [], selected_revision: null, publication: { deck_public: false, shared_revision: null },
      } });
      case artworkPath + "/batch": return route.fulfill({ json: { batch: null, can_plan: false, estimate: null } });
      case artworkPath + "/candidates/generate":
        generationRequests.push(req.postDataJSON());
        return route.fulfill({ status: 202, json: { candidate, status: "ready" } });
      case artworkPath + "/candidates/" + candidate + "/image":
        return route.fulfill({ json: { png: visual("thalia-v2.png"), card: {
          index: 0, count: 1, name: thalia.name, display_name: subject, artwork_kind: "full_card",
          mana_cost: "{1}{W}", type_line: "Legendary Creature — Human Soldier",
          oracle_text: "First strike", power: "2", toughness: "1", colors: ["W"],
        } } });
      case artworkPath + "/candidates/" + candidate + "/layers":
        return route.fulfill({ json: { roles: ["illustration", "frame", "foreground", "composite"] } });
      case artworkPath + "/candidates/" + candidate + "/layers/composite":
        return route.fulfill({ json: { png: ink } });
      default: return route.fulfill({ status: 404, json: { detail: "Studio fixture route unavailable." } });
    }
  });

  await page.goto("/#/decks/" + deckId + "/artwork");
  const studio = page.getByTestId("deck-artwork");
  const card = studio.getByLabel("Card", { exact: true });
  await expect(card).toHaveValue(thalia.oracle);
  await studio.getByText("Template library", { exact: false }).click();
  await studio.getByRole("button", { name: "Spell in two inks", exact: true }).click();
  await expect(studio.getByRole("list", { name: "Recipe templates" }).getByRole("listitem")).toHaveCount(7);
  await studio.getByRole("button", { name: "Clear recipe", exact: true }).click();
  await studio.getByRole("button", { name: /Ink and ember/ }).click();
  const category = studio.getByLabel("Template category");
  await category.selectOption("overlap");
  await studio.getByRole("button", { name: /Sword through the frame/ }).click();
  await studio.getByLabel("Alternate display name (optional)").fill(subject);
  await card.selectOption(vivi.oracle);
  await expect(studio.getByLabel("Alternate display name (optional)")).toHaveValue("");
  await expect(studio.getByRole("list", { name: "Recipe templates" })).toContainText("Sword through the frame");
  await card.selectOption(thalia.oracle);
  await expect(studio.getByLabel("Alternate display name (optional)")).toHaveValue(subject);
  await studio.getByLabel("Use the original MTG printing as the image reference").check();
  await studio.getByLabel("Generate individual layers and a finished draft", { exact: false }).check();
  const original = page.waitForRequest((request) => request.url().includes("edition=dka&collector=24"));
  await studio.getByRole("button", { name: "Generate with Codex", exact: true }).click();
  await original;
  const compare = studio.getByLabel("Original and alternate artwork");
  await expect(compare.getByRole("img", { name: /Original printing of Thalia/ })).toBeVisible();
  await expect(compare.getByRole("img", { name: /Complete card for Aster Vale, Gatewarden/ })).toBeVisible();
  expect(generationRequests).toEqual([expect.objectContaining({
    oracle: thalia.oracle, face: 0, deck_revision: revision, display_name: subject,
    art_direction: expect.stringMatching(/Illustration \[ink-and-ember\][\s\S]*single-ended blade/), layered: true, use_original_printing: true,
  })]);
  await studio.getByText("Image generation proofs", { exact: true }).click();
  await expect(studio.getByRole("img", { name: "Composite before lettering" })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("studio-desktop.png"), fullPage: true });
  await compare.screenshot({ path: testInfo.outputPath("studio-comparison-desktop.png") });
  await studio.locator(".artwork-template-lab").screenshot({ path: testInfo.outputPath("studio-library.png") });
  await page.setViewportSize({ width: 390, height: 900 });
  await expect(compare).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: testInfo.outputPath("studio-mobile.png"), fullPage: true });
  await compare.screenshot({ path: testInfo.outputPath("studio-comparison-mobile.png") });
});
