import { allowArtwork } from "./support/personalModel";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { findArtworkPreset, normalizeRecipeSearch, selectableArtworkRecipes } from "../src/artworkCuratedRecipes.ts";
import type { TemplateSource } from "../src/artworkGalleryManagement.ts";
import { defaultTypography, applyArtworkIngredient, artworkCreativeDistances, artworkEffects, combineArtworkBrief, readArtworkRecipe, selectArtworkIngredient } from "../src/artworkTemplates.ts";

const thalia = { oracle: "9b7f1d05-707c-4ed3-9f0e-8ced1232c2ee", name: "Thalia, Guardian of Thraben" };
const vivi = { oracle: "0452be2a-e97a-4269-a9e3-b616265ecb2e", name: "Vivi Ornitier" };
const deckId = "f".repeat(32);
const revision = "a".repeat(64);
const candidate = "e".repeat(32);
const revised = "d".repeat(32);
const deckPath = "/api/v1/me/decks/" + deckId;
const artworkPath = deckPath + "/artwork";
const subject = "Aster Vale, Gatewarden";
const ink = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zs1sAAAAASUVORK5CYII=";
const source = { ...thalia, faces: [thalia.name], commander: true,
  printing: { set_code: "dka", collector_number: "24", language: "en" } };
const deckSummary = { id: deckId, name: "Studio proof", commanders: [thalia.name], draft: { revision: 1 } };

test("@browser-lifecycle per-card artwork composes templates without changing the deck theme", async ({ page }, testInfo) => {
  const generationRequests: unknown[] = [];
  const edits: unknown[] = [];
  const lettered: unknown[] = [];
  let blank = "";
  const visualDirectory = process.env.MTG_ARTWORK_STUDIO_VISUAL_DIR;
  const visual = (file: string) => visualDirectory ? readFileSync(join(visualDirectory, file)).toString("base64") : ink;
  const individualDraft = { id: candidate, oracle: thalia.oracle, face: 0, origin: "generation",
    status: "ready", approved: false, attempt: 1, layered: true, editable_layers: true, kind: "full_card", display_name: subject };
  const revisedDraft = { ...individualDraft, id: revised, origin: "feedback", studio_focus: "foreground" };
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
        full_card_generation_available: true, full_card_editing_available: true, full_card_printing_reference_available: true, full_card_verification_available: true,
        cards: [{ ...vivi, faces: [vivi.name] }, source], candidates: edits.length ? [revisedDraft, individualDraft] : generationRequests.length ? [individualDraft] : [],
        revisions: [], selected_revision: null, publication: { deck_public: false, shared_revision: null },
      } });
      case artworkPath + "/batch": return route.fulfill({ json: { batch: null, can_plan: false, estimate: null } });
      case artworkPath + "/candidates/generate":
        generationRequests.push(req.postDataJSON());
        return route.fulfill({ status: 202, json: { candidate, status: "failed", failure: "lettering_required" } });
      case artworkPath + "/candidates/" + candidate + "/lettering":
      case artworkPath + "/candidates/" + revised + "/lettering":
        if (req.method() === "PUT") {
          lettered.push(req.postDataJSON());
          return route.fulfill({ json: { status: "ready" } });
        }
        return route.fulfill({ json: { png: blank, image_sha256: revision, lettering_style: "humanist", card: {
          index: 0, count: 1, name: thalia.name, display_name: subject, artwork_kind: "full_card",
          mana_cost: "{1}{W}", type_line: "Legendary Creature — Human Soldier",
          oracle_text: "First strike", power: "2", toughness: "1", colors: ["W"],
        } } });
      case artworkPath + "/candidates/feedback":
        edits.push(req.postDataJSON());
        return route.fulfill({ status: 202, json: { candidate: revised, status: "failed", failure: "lettering_required" } });
      case artworkPath + "/candidates/" + revised + "/before":
        return route.fulfill({ json: { png: visual("thalia-v2.png") } });
      case artworkPath + "/candidates/" + revised + "/image":
      case artworkPath + "/candidates/" + candidate + "/image":
        return route.fulfill({ json: { png: visual("thalia-v2.png"), image_sha256: revision, card: {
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

  await allowArtwork(page);
  await page.goto("/#/decks/" + deckId + "/artwork");
  blank = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 504;
    canvas.height = 704;
    const context = canvas.getContext("2d")!;
    context.fillStyle = "#101823";
    context.fillRect(0, 0, 504, 704);
    context.fillStyle = "#eeeadf";
    context.fillRect(0, 520, 504, 184);
    return canvas.toDataURL("image/png").split(",")[1];
  });
  const studio = page.getByTestId("deck-artwork");
  await studio.getByRole("button", { name: "Edit & publish", exact: true }).click();
  const card = studio.getByLabel("Card", { exact: true });
  await expect(card).toHaveValue(thalia.oracle);
  const preset = studio.getByRole("combobox", { name: "Recipe preset", exact: true });
  await expect(preset.locator("option")).toHaveCount(181);
  const search = studio.getByLabel("Search recipes", { exact: true });
  await studio.getByRole("combobox", { name: "Recipe collection" }).selectOption({ label: "Graphic spaces" });
  await expect(preset.locator("option")).toHaveCount(10);
  await search.fill("doppelganger");
  await expect(preset.locator("option")).toHaveCount(2);
  await preset.selectOption({ label: "Two-Tone Silhouettes" });
  await expect(studio.getByLabel("Illustration ingredient")).toHaveValue("negative-space-doppelganger-medium");
  await expect(studio.getByLabel("Rules panel ingredient")).toHaveValue("bare-inscription");
  await studio.getByRole("combobox", { name: "Recipe collection" }).selectOption("all");
  await search.clear();

  const collections = studio.getByRole("combobox", { name: "Recipe collection", exact: true });
  const gallery = studio.getByLabel("All templates card previews");
  await expect(gallery.locator(".artwork-template-tile")).toHaveCount(180);
  await expect(gallery.getByText("Preview pending", { exact: true })).toHaveCount(0);
  await expect(gallery.getByRole("img")).toHaveCount(180);
  expect(await gallery.getByRole("img").evaluateAll(images =>
    new Set(images.map(image => image.getAttribute("src")).filter(Boolean)).size)).toBe(180);
  await collections.selectOption("Print and optics");
  const conceptShelf = studio.getByLabel("Print and optics card previews");
  await expect(conceptShelf.getByRole("img")).toHaveCount(9);
  const conceptRail = conceptShelf.locator(".artwork-template-rail");
  await expect.poll(() => conceptRail.evaluate(node => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1);
  const last = conceptRail.getByRole("button").last();
  await last.focus();
  await expect(last).toBeInViewport();
  expect(await conceptRail.evaluate(element => element.scrollLeft)).toBe(0);
  await conceptShelf.evaluate(element => { element.scrollTop = 0; });
  await conceptShelf.getByRole("button", { name: /High-Contrast Wave Photography/ }).click();
  await expect(studio.getByLabel("Illustration ingredient")).toHaveValue("schlieren-current-medium");
  await expect(studio.getByLabel("Frame ingredient")).toHaveValue("borderless");

  await collections.selectOption("all");
  await search.fill("Optical Spell Diagram");
  await preset.selectOption({ label: "Prismatic Ink Wash" });
  await expect(studio.getByLabel("Rules panel ingredient")).toHaveValue("bare-inscription");
  const distance = studio.getByRole("slider", { name: "Creative distance" });
  const useReference = studio.getByLabel("Use the base image as a reference");
  await expect(distance).toHaveAttribute("aria-valuetext", "Recompose");
  await expect(studio.getByLabel("Starting template")).toContainText("Prismatic Ink Wash");
  await expect(studio.getByLabel("Starting template")).toContainText("Ink blue, cyan and warm amber");
  await expect(useReference).toBeChecked();
  await distance.press("Home");
  await expect(distance).toHaveAttribute("aria-valuetext", "Restyle");
  await expect(useReference).toBeChecked();
  await useReference.uncheck();
  await card.selectOption(vivi.oracle);
  await expect(useReference).toBeChecked();
  await card.selectOption(thalia.oracle);
  await expect(useReference).not.toBeChecked();
  await useReference.check();
  await expect(studio.getByLabel("Illustration ingredient").locator("option[value=infrared-familiar-medium]")).toHaveCount(0);

  await search.fill("vivi thermal");
  await expect(preset.locator("option")).toHaveCount(2);
  await preset.selectOption({ label: "Thermal Photography" });
  await expect(studio.getByLabel("Illustration ingredient")).toHaveValue("infrared-familiar-medium");
  await expect(studio.getByLabel("Rules panel ingredient")).toHaveValue("negative-space");
  await expect(studio.getByRole("group", { name: "A rising heat plume clears the top visual boundary" })
    .getByLabel("Depth")).toHaveValue("behind");
  await studio.getByLabel("Rules panel ingredient").selectOption("smoked-glass");
  await expect(studio.getByLabel("Rules panel ingredient")).toHaveValue("smoked-glass");
  await expect(card).toHaveValue(thalia.oracle);
  await expect(studio.getByLabel("Image format", { exact: true })).toHaveValue("full_card");
  expect(generationRequests).toHaveLength(0);

  await search.clear();
  await collections.selectOption("Material studies");
  const previewShelf = studio.getByLabel("Material studies card previews");
  const materialRail = previewShelf.locator(".artwork-template-rail");
  await materialRail.getByRole("button").first().hover();
  await page.mouse.wheel(0, 250);
  await expect.poll(() => previewShelf.evaluate(element => element.scrollTop)).toBeGreaterThan(0);
  expect(await materialRail.evaluate(node => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1);
  expect(await materialRail.evaluate(element => element.scrollLeft)).toBe(0);
  await previewShelf.evaluate(element => { element.scrollTop = 0; });
  const wovenPreview = previewShelf.getByRole("button", { name: /Indigo Tapestry/ });
  await expect(wovenPreview.getByRole("img")).toBeVisible();
  await wovenPreview.hover();
  await expect(page.locator(".artwork-template-hover")).toBeVisible();
  await wovenPreview.click();
  await expect(studio.getByLabel("Illustration ingredient")).toHaveValue("woven-battle-standard-medium");
  await expect(studio.getByLabel("Rules panel ingredient")).toHaveValue("woven-battle-standard-panel");
  expect(generationRequests).toHaveLength(0);
  await studio.getByRole("region", { name: "Template library" }).screenshot({
    path: testInfo.outputPath("template-selector-and-pickers.png"),
  });

  await collections.selectOption("all");
  await preset.selectOption({ label: "Two-Ink Beam Lithograph" });
  await expect(studio.getByRole("list", { name: "Recipe templates" }).getByRole("listitem")).toHaveCount(9);
  await studio.getByRole("button", { name: "Clear recipe", exact: true }).click();
  await studio.getByLabel("Illustration ingredient").selectOption("ink-and-ember");
  await studio.getByLabel("Blend with a second style").selectOption("watercolor");
  const addEffect = studio.getByLabel("Add overart effect");
  await addEffect.selectOption("sword-weave");
  await addEffect.selectOption("soft-fog");
  const sword = studio.getByRole("group", { name: "Continuous edge across the frame", exact: true });
  await sword.getByLabel("Depth").selectOption("front");
  await sword.getByLabel("Strength").selectOption("bold");
  await sword.getByLabel("Placement").selectOption("left");
  await studio.getByLabel("Alternate display name (optional)").fill(subject);
  await card.selectOption(vivi.oracle);
  await expect(studio.getByLabel("Alternate display name (optional)")).toHaveValue("");
  await expect(studio.getByRole("list", { name: "Recipe templates" })).toContainText("Continuous edge across the frame");
  await card.selectOption(thalia.oracle);
  await expect(studio.getByLabel("Alternate display name (optional)")).toHaveValue(subject);
  await studio.getByLabel("Use the base image as a reference").check();
  await studio.getByLabel("Generate individual layers and a finished draft", { exact: false }).check();
  await expect(studio.getByLabel("Source and draft").getByRole("img")).toHaveAttribute("src", /edition=dka&collector=24/);
  await studio.getByRole("button", { name: "Generate with Codex", exact: true }).click();
  const compare = studio.getByLabel("Original and alternate artwork");
  await expect(compare.getByRole("img", { name: /Original printing of Thalia/ })).toBeVisible();
  await expect(compare.getByRole("img", { name: /Complete card for Aster Vale, Gatewarden/ })).toBeVisible();
  expect(lettered).toEqual([expect.objectContaining({ image_sha256: revision, png: expect.stringMatching(/^iVBOR/) })]);
  await studio.getByText("Print, lettering and restoration tools", { exact: true }).click();
  await studio.getByText("Inspect seams and trim", { exact: true }).click();
  await studio.getByLabel("Card section").selectOption("rightLower");
  await expect(studio.getByRole("img", { name: "Right rail, lower detail" })).toBeVisible();
  expect(generationRequests).toEqual([expect.objectContaining({
    oracle: thalia.oracle, face: 0, deck_revision: revision, display_name: subject,
    art_direction: expect.stringMatching(/Illustration \[ink-and-ember\][\s\S]*Style blend \[watercolor\]: background[\s\S]*front\/bold\/left[\s\S]*behind\/balanced\/auto/), layered: true, use_original_printing: true,
  })]);
  await studio.getByText("Image generation proofs", { exact: true }).click();
  await expect(studio.getByRole("img", { name: "Composite before lettering" })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("studio-desktop.png"), fullPage: true });
  await compare.screenshot({ path: testInfo.outputPath("studio-comparison-desktop.png") });
  await studio.getByRole("region", { name: "Template library" }).screenshot({ path: testInfo.outputPath("studio-library.png") });
  await page.setViewportSize({ width: 390, height: 900 });
  await expect(compare).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: testInfo.outputPath("studio-mobile.png"), fullPage: true });
  await compare.screenshot({ path: testInfo.outputPath("studio-comparison-mobile.png") });
  const adjust = studio.getByRole("form", { name: "Refine this draft" });
  await adjust.getByLabel("Adjustment focus").selectOption("foreground");
  await adjust.getByRole("button", { name: "Bring one feature forward" }).click();
  await adjust.getByRole("button", { name: "Create revised draft" }).click();
  await expect(compare.getByRole("img", { name: /Previous draft for Thalia/ })).toBeVisible();
  expect(lettered).toHaveLength(2);
  expect(edits).toEqual([expect.objectContaining({
    candidate, focus: "foreground", feedback: expect.stringContaining("reach farther"),
    art_direction: expect.stringContaining("front/bold/left"),
  })]);
  await page.reload();
  await studio.getByRole("button", { name: "Edit & publish", exact: true }).click();
  const previewButtons = studio.getByRole("region", { name: "Artwork candidates" }).getByRole("button", { name: "Preview", exact: true });
  await previewButtons.first().click();
  await expect(compare.getByRole("img", { name: /Previous draft for Thalia/ })).toBeVisible();
  await studio.getByRole("button", { name: "Original printing", exact: true }).click();
  await expect(compare.getByRole("img", { name: /Original printing of Thalia/ })).toBeVisible();
});

test("typography is part of recipe identity for every preset", () => {
  for (const preset of selectableArtworkRecipes) {
    const typography = { ...defaultTypography, title_size:80 };
    const brief = combineArtworkBrief("", {...preset.recipe, typography});
    expect(brief.length, preset.name).toBeLessThanOrEqual(4000);
    expect(readArtworkRecipe(brief).typography).toEqual(typography);
    expect(combineArtworkBrief("", readArtworkRecipe(brief))).toBe(brief);
    expect(combineArtworkBrief("", {...preset.recipe, typography:defaultTypography})).not.toBe(brief);
  }
});

test("built-in recipes round-trip at every creative distance", () => {
  const styles = selectableArtworkRecipes.map(template => template.recipe.deckStyle);
  expect(new Set(styles).size).toBe(styles.length);
  expect(new Set(selectableArtworkRecipes.map(template => template.recipe.creativeDistance)))
    .toEqual(new Set(artworkCreativeDistances.map(option => option.id)));
  for (const template of selectableArtworkRecipes) {
    expect(artworkCreativeDistances.map(option => option.id)).toContain(template.recipe.creativeDistance);
    expect(template.recipe.deckStyle, template.name).toMatch(/title.*type line.*rules/i);
    expect(template.searchText, template.name).toContain(normalizeRecipeSearch(template.legacyName));
    expect(template.art, template.name).not.toBe("");
    expect(template.layout, template.name).not.toBe("");
    for (const distance of artworkCreativeDistances) {
      const recipe = { ...template.recipe, creativeDistance: distance.id };
      const brief = combineArtworkBrief("", recipe);
      const restored = readArtworkRecipe(brief);
      expect(brief.length, template.name).toBeLessThanOrEqual(4000);
      expect(restored.deckStyle, template.name).toBe(template.recipe.deckStyle);
      expect(restored.creativeDistance, template.name).toBe(distance.id);
      expect(artworkEffects(restored), template.name).toEqual(artworkEffects(recipe));
      expect(combineArtworkBrief("", restored), template.name).toBe(brief);
    }
  }
});

test("recipe edits replace preset guidance and poster palettes carry no sample mana", () => {
  const preset = findArtworkPreset("optical-spell-diagram")!;
  expect(combineArtworkBrief("", preset.recipe)).toContain("Deck style:");
  const edited = selectArtworkIngredient(preset.recipe, "panel", "smoked-glass");
  const brief = combineArtworkBrief("", edited);
  expect(brief).not.toContain("Deck style:");
  expect(brief).toContain("Rules panel [smoked-glass]");
  expect(readArtworkRecipe(brief).choices.panel).toBe("smoked-glass");

  const custom = applyArtworkIngredient(preset.recipe, {
    id: "user-" + "a".repeat(32), name: "Warm mono", category: "palette", direction: "Use burnt umber and pale buff.",
  });
  const customBrief = combineArtworkBrief("", custom);
  expect(customBrief).toContain("Use burnt umber and pale buff.");
  expect(customBrief).not.toContain("Deck style:");
  expect(customBrief.split("\n").find(line => line.startsWith("Palette ["))).not.toContain("warm amber");
  for (const poster of selectableArtworkRecipes.filter(item => item.family === "Poster editions")) {
    const palette = combineArtworkBrief("", poster.recipe).split("\n").find(line => line.startsWith("Palette ["));
    expect(palette).not.toMatch(/mana (?:pip|symbol)|casting symbol/i);
  }
});

test("mobile template administration dispatches every source and approves an uploaded card", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const admin = "/api/v1/admin/artwork/templates";
  const first = selectableArtworkRecipes[0];
  const second = selectableArtworkRecipes[1];
  const approvedDigest = "a".repeat(64);
  const draftDigest = "b".repeat(64);
  type Job = { template: string; version: number; source: {card_name: string; oracle: string; face: number;
    printing: {scryfall_id: string}}; recipe: string };
  type Row = { template: string; settings: object; version: number; published: string; draft: string | null;
    draft_version: number | null; typography_check?: {status:string; mode:string; warnings:string[]} };
  let row: Row = {template:first.id, settings:{}, version:0, published:approvedDigest, draft:null, draft_version:null};
  let secondRow: Row = {...row, template:second.id};
  let batchReady = false;
  let discarded: unknown;
  let uploaded = false;
  let savedSettings: Record<string, unknown> | undefined;
  const submissions: {collection: boolean; failed_run?: string; templates: Job[]}[] = [];
  let run: object | null = null;
  let approval: unknown;
  const catalogFile = new URL("../src/artworkTemplateSources.json", import.meta.url);
  const templateSources = JSON.parse(readFileSync(catalogFile, "utf8")) as Record<string, TemplateSource>;
  const original = templateSources[first.card];
  expect(original).toBeDefined();

  await page.route("**/api/v1/**", async route => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname;
    if (path.startsWith("/api/v1/cards/") || path.endsWith(".png")) {
      return route.fulfill({contentType:"image/png", body:Buffer.from(ink, "base64")});
    }
    if (path === admin + "/queue") {
      const submission = req.postDataJSON() as typeof submissions[number];
      submissions.push(submission);
      if (submission.failed_run) return route.fulfill({status:202, json:{run}});
      const state = submission.collection ? "waiting" : "failed";
      run = {id:"shared-run", active:submission.collection, stopping:false, counts:{[state]:submission.templates.length},
        templates:submission.templates.map(job => ({template:job.template, state}))};
      return route.fulfill({status:202, json:{run}});
    }
    if (path === admin + "/" + first.id + "/draft" && req.method() === "PUT") {
      const upload = req.postDataJSON();
      expect(upload.source.printing.scryfall_id).toBe(original?.printing.scryfall_id);
      expect(upload.png).toBe(ink);
      uploaded = true;
      row = {...row, draft:draftDigest, draft_version:0};
      return route.fulfill({json:row});
    }
    if (path.endsWith("/thumbnail")) return route.fulfill({contentType:"image/png", body:Buffer.from(ink, "base64")});
    if (path.endsWith("/draft/" + draftDigest)) return route.fulfill({json:{png:ink}});
    if (path === admin + "/" + second.id + "/discard") {
      discarded = req.postDataJSON();
      secondRow = {...secondRow, draft:null, draft_version:null};
      return route.fulfill({json:secondRow});
    }
    if (path === admin + "/source/" + original?.oracle + "/" + original?.face) {
      return route.fulfill({json:{card:{name:first.card, mana_cost:"{2}{W}", type_line:"Legendary Creature — Human",
        oracle_text:"Vigilance.\nExact catalog line with {T}.", power:"2", toughness:"3", index:0, count:1}}});
    }
    if (path === admin + "/" + first.id && req.method() === "PUT") {
      savedSettings = req.postDataJSON();
      row = {...row, version:1, settings:savedSettings!};
      return route.fulfill({json:row});
    }
    if (path === admin + "/" + first.id + "/approve") {
      approval = req.postDataJSON();
      row = {...row, published:draftDigest, draft:null, draft_version:null};
      return route.fulfill({json:row});
    }
    switch (path) {
      case admin: {
        if (batchReady) {
          batchReady = false;
          row = {...row, draft:draftDigest, draft_version:0, typography_check:{mode:"strict", status:"review", warnings:["Check title height."]}};
          secondRow = {...secondRow, draft:draftDigest, draft_version:0, typography_check:{mode:"balanced", status:"unverified", warnings:["Scan unavailable."]}};
          run = {id:"shared-run", active:false, stopping:false, counts:{ready:2, interrupted:177, failed:1},
            templates:selectableArtworkRecipes.map((preset,index) => ({template:preset.id, state:index < 2 ? "ready" : index === 2 ? "failed" : "interrupted"}))};
        }
        return route.fulfill({json:{templates:[row, secondRow], run, generation_available:true}});
      }
      case "/api/v1/system": return route.fulfill({json:{card_data:{ready:true}}});
      case "/api/v1/me": return route.fulfill({json:{guest:{guest_id:"c".repeat(32), display_name:"Template manager", expires_at:"2099-01-01"}}});
      case "/api/v1/me/permissions": return route.fulfill({json:{permissions:["artwork.manage_templates"], has_match_roles:false}});
      case "/api/v1/me/table-preferences": return route.fulfill({json:{guest_id:"c".repeat(32), preferences:{}, colors:null}});
      default: return route.fulfill({json:{}});
    }
  });

  await page.goto("/#/admin/artwork");
  const panel = page.getByRole("region", {name:"Artwork templates"});
  const firstTile = panel.getByRole("button", {name:"View " + first.name, exact:true});
  await expect(panel.locator(".artwork-template-grid figure")).toHaveCount(180);
  await panel.getByRole("searchbox", {name:"Search templates"}).fill(first.name);
  await expect(panel.locator(".artwork-template-grid figure")).toHaveCount(1);
  await firstTile.click();
  const dialog = page.getByRole("dialog", {name:first.name, exact:true});
  await dialog.getByRole("button", {name:"Generate draft", exact:true}).click();
  expect(submissions[0].templates.map(job => job.template)).toEqual([first.id]);
  await expect(dialog.getByRole("button", {name:"Retry draft", exact:true})).toBeEnabled();
  await dialog.getByRole("button", {name:"Close", exact:true}).click();
  await panel.getByRole("button", {name:"Generate all drafts", exact:true}).click();
  const generateReview = page.getByRole("dialog", { name: "Generate all template drafts?" });
  await expect(generateReview.getByRole("listitem")).toHaveCount(180);
  expect(submissions).toHaveLength(1);
  await generateReview.getByRole("button", { name: "Generate drafts" }).click();
  await expect.poll(() => submissions.length).toBe(2);
  expect(submissions[1].collection).toBe(true);
  expect(submissions[1].templates).toHaveLength(180);
  expect(new Set(submissions[1].templates.map(job => job.template)).size).toBe(180);
  for (const [index, preset] of selectableArtworkRecipes.entries()) {
    const pinned = templateSources[preset.card];
    expect(pinned, preset.id).toBeDefined();
    expect(submissions[1].templates[index], preset.id).toEqual({
      template:preset.id, version:0, source:{...pinned, card_name:preset.card}, recipe:combineArtworkBrief("", preset.recipe),
    });
  }
  await expect(panel.getByText(/0 of 180 processed/)).toBeVisible();
  await panel.getByRole("button", {name:"Drafts", exact:true}).click();
  await expect(panel.getByText(/No drafts yet/)).toBeVisible();
  batchReady = true;
  await expect(panel.locator(".artwork-template-grid figure")).toHaveCount(2);
  await expect(panel.getByText(/177 interrupted · 1 generation failed/)).toBeVisible();
  await expect(panel.getByText(/Draft typography · 0 passed · 1 need review · 1 unverified/)).toBeVisible();
  await expect(panel.getByText("Draft ready · Typography review needed")).toBeVisible();
  await expect(panel.getByText("Draft ready · Typography unverified")).toBeVisible();
  await panel.getByRole("button", {name:"Retry missing (178)", exact:true}).click();
  await expect(page.getByText(/checks for a matching saved image/)).toBeVisible();
  await page.getByRole("dialog", {name:"Retry missing drafts?"}).getByRole("button", {name:"Retry drafts"}).click();
  await expect.poll(() => submissions[2]?.failed_run).toBe("shared-run");
  expect(submissions[2].templates.map(job => job.template)).toEqual(selectableArtworkRecipes.slice(2).map(preset => preset.id));
  await expect(panel.locator(".artwork-template-grid figure")).toHaveCount(2);
  await expect(firstTile.getByRole("img", {name:/Draft preview/})).toBeVisible();
  await firstTile.click();
  await dialog.getByRole("button", {name:"Next", exact:true}).click();
  const secondDialog = page.getByRole("dialog", {name:second.name, exact:true});
  await secondDialog.getByRole("button", {name:"Discard draft", exact:true}).click();
  await expect.poll(() => discarded).toEqual({version:0, digest:draftDigest});
  await expect(secondDialog.getByText("Draft discarded.")).toBeVisible();
  await secondDialog.getByRole("button", {name:"Previous", exact:true}).click();
  const review = dialog.getByRole("region", {name:"Preview approval"});
  await review.getByLabel("Replace draft with PNG").setInputFiles({
    name:"complete-preview.png", mimeType:"image/png", buffer:Buffer.from(ink, "base64"),
  });
  await expect(review.getByRole("img", {name:/Public preview/})).toHaveAttribute("src", new RegExp(approvedDigest));
  await expect(review.getByRole("img", {name:/Source printing/})).toHaveAttribute("src", new RegExp(original!.printing.scryfall_id));
  await expect(review.getByRole("img", {name:/Draft preview/})).toBeVisible();
  const canonical = review.getByRole("region", {name:"Canonical card fields"});
  await expect(canonical).toContainText("Exact catalog line with {T}.");
  await expect(canonical).toContainText("{2}{W}");
  await expect(canonical).toContainText("2/3");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await expect.poll(() => uploaded).toBe(true);
  await expect(review.getByRole("checkbox")).toHaveCount(0);
  await review.getByRole("button", {name:"Approve and publish preview"}).click();
  expect(approval).toEqual({version:0, digest:draftDigest, reviewed:true});
  await expect(review.getByRole("img", {name:/Public preview/})).toHaveAttribute("src", new RegExp(draftDigest));
  await dialog.getByRole("button", {name:"Close", exact:true}).click();
  await expect(panel.getByText(/No drafts yet/)).toBeVisible();
  await panel.getByRole("button", {name:"All templates", exact:true}).click();
  await firstTile.click();
  await dialog.getByRole("button", {name:"Edit recipe", exact:true}).click();
  await dialog.getByRole("slider", {name:"Lettering integration"}).press("End");
  await dialog.getByRole("button", {name:"Save recipe"}).click();
  await expect.poll(() => savedSettings?.lettering_integration).toBe(100);
  expect(savedSettings?.recipe).toContain("Lettering integration: 100");

  await dialog.getByRole("button", {name:"Close", exact:true}).click();
  const recipeCatalog = JSON.parse(readFileSync(new URL("../src/artwork-recipe-catalog.json", import.meta.url), "utf8"));
  recipeCatalog.presets[1].name = "Updated Cyanotype Atlas";
  await page.route("**/api/v1/artwork/templates/recipe-catalog", route => route.fulfill({json:recipeCatalog}));
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(panel.getByRole("button", {name:"View Updated Cyanotype Atlas", exact:true})).toBeVisible();
});

test("the public template gallery works without signing in", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("display-name")).toBeVisible();
  await expect(page.getByRole("link", { name: "Artwork gallery", exact: true })).toHaveCount(0);
  await page.goto("/artwork/templates/");
  await expect(page).toHaveURL(/\/artwork\/templates\/$/);
  await expect(page.getByRole("heading", { name: "Artwork template gallery" })).toBeVisible();
  await expect(page.getByRole("button", { name: "My templates" })).toHaveCount(0);
  await page.route("**/api/v1/**", route => route.abort());
  await page.goto("/artwork/templates/?collection=Inscribed+legends");
  await expect(page.getByRole("heading", { name: "Artwork template gallery" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Inscribed legends" }).getByRole("img")).toHaveCount(20);
  await page.getByRole("button", { name: "View Ochre Guild Lithograph" }).click();
  const dialog = page.getByRole("dialog", { name: "Ochre Guild Lithograph" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("img")).toHaveJSProperty("complete", true);
  await expect(dialog.getByText("Print on stair risers")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await page.getByRole("combobox", { name: "Collection", exact: true }).selectOption("");
  await expect(page.locator("figure")).toHaveCount(180);
  await page.getByRole("combobox", { name: "Collection", exact: true }).selectOption("Poster editions");
  await expect(page.getByRole("region", { name: "Poster editions" }).getByRole("img")).toHaveCount(20);
});

test("deck rail keeps independent renders across navigation and applies the reviewed draft", async ({ page }, info) => {
  const extra = ["Counterspell", "Forest", "Swamp", "Sol Ring"].map((name, index) => ({
    name, oracle: String(index + 1).repeat(8) + "-0000-0000-0000-000000000000",
  }));
  const cards = [
    { ...vivi, type_lines: ["Legendary Creature — Wizard"], boards: ["mainboard"], mana_value: 3 },
    { ...extra[0], type_lines: ["Instant"], boards: ["mainboard"], mana_value: 2,
      printing: { set_code: "unknown", collector_number: "999" } },
    { ...extra[1], type_lines: ["Basic Land — Forest"], boards: ["mainboard"], mana_value: 0,
      printing: { set_code: "plist", collector_number: "12" } },
    { ...extra[2], copy_count: 5, type_lines: ["Basic Land — Swamp"], boards: ["mainboard"], mana_value: 0 },
    { ...extra[3], type_lines: ["Artifact"], boards: ["sideboard"], mana_value: 1 },
    { ...thalia, type_lines: ["Legendary Creature — Human"], boards: ["commander"], mana_value: 2, commander: true },
  ].map(card => ({ ...card, faces: [card.name] }));
  const submissions = new Map<string, { oracle: string; copy_number?: number; art_direction: string; source_printing?: object; source_revision?: string; use_original_printing?: boolean }>();
  const printingId = "a".repeat(8) + "-0000-0000-0000-000000000000";
  const printing = { scryfall_id: printingId, set_code: "proof", collector_number: "4", language: "en" };
  const originalRevision = "b".repeat(32);
  const oldImageHash = "a".repeat(64);
  let ready = false;
  let selected: string | null = originalRevision;
  let appliedOracle = thalia.oracle;
  let holdNextWorkspaceRead = false;
  let signalRefresh = () => {};
  let releaseRefresh = () => {};
  const refreshingAfterApply = new Promise<void>(resolve => { signalRefresh = resolve; });
  const releaseAfterApply = new Promise<void>(resolve => { releaseRefresh = resolve; });
  const earlierDraft = { id: "d".repeat(32), oracle: extra[3].oracle, face: 0, status: "ready", approved: false, kind: "full_card" };
  let batch: object | null = null;
  let assigned = false;
  let bulkRecipe: { scope: string; selected_recipe: string; source_printings: object[] } | undefined;
  const approval: unknown[] = [];
  const artwork = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 126; canvas.height = 176;
    const context = canvas.getContext("2d")!;
    context.fillStyle = "#123d44"; context.fillRect(0, 0, 126, 176);
    const original = canvas.toDataURL().split(",")[1];
    context.fillStyle = "#7c2c44"; context.fillRect(0, 0, 126, 176);
    return { original, draft: canvas.toDataURL().split(",")[1] };
  });
  const image = (oracle: string, old = false) => ({
    png: old ? artwork.original : artwork.draft, image_sha256: old ? oldImageHash : revision, card: {
      name: cards.find(card => card.oracle === oracle)?.name, index: 0, count: 1, artwork_kind: "full_card",
      mana_cost: "{1}{W}", oracle_text: "First strike", type_line: "Creature — Human",
      colors: ["W"], power: "2", toughness: "1",
    },
  });
  await page.route("**/api/v1/**", async route => {
    const req = route.request();
    const endpoint = new URL(req.url()).pathname;
    const reply = (json: object, status = 200) => route.fulfill({ json, status });
    if (endpoint.startsWith("/api/v1/cards/" + extra[1].oracle + "/")) return reply({}, 404);
    if (endpoint.startsWith("/api/v1/cards/") && new URL(req.url()).searchParams.get("edition") === "unknown")
      return reply({ detail: "Printing missing" }, 404);
    if (endpoint.startsWith("/api/v1/cards/")) return route.fulfill({ contentType: "image/png", body: Buffer.from(ink, "base64") });
    switch (endpoint) {
      case "/api/v1/system": return reply({ card_data: { ready: true } });
      case "/api/v1/me": return reply({guest:{guest_id:"c".repeat(32),display_name:"Artist",expires_at:"2099-01-01"}});
      case "/api/v1/me/table-preferences": return reply({ preferences: {} });
      case "/api/v1/me/decks": return reply({ decks: [deckSummary] });
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return reply({ decks: [], has_more: false });
      case deckPath: return reply({ summary: deckSummary, deck: { name: deckSummary.name, commanders: [thalia.name],
        entries: cards.map(card => ({ name: card.name, board: "mainboard", quantity: 1, tags: [] })) }, card_details: {}, primer: null });
      case "/api/v1/me/deck-editor/printings": return reply({ printings: [{ printing, set_name: "Fixture alternate printing",
        finishes: ["foil"] }], has_more: false, page: 1 });
      case artworkPath:
        if (holdNextWorkspaceRead) {
          holdNextWorkspaceRead = false;
          signalRefresh();
          await releaseAfterApply;
        }
        return reply({
        deck_revision: revision, theme: "", reference: "", generation_available: true, generation_provider: "codex",
        full_card_generation_available: true, full_card_verification_available: true, parallel_artwork_limit: 5,
        full_card_printing_reference_available: true,
        cards, candidates: [earlierDraft, ...[...submissions].map(([id, work], index) => ({
          id, oracle: work.oracle, copy_number: work.copy_number, face: 0, status: ready ? "ready" : "pending", approved: false,
          text_check_warning: ready && work.oracle === vivi.oracle,
          ...(!ready && { queue_state: index < 2 ? "rendering" : "queued", queued_at: 1700000000 + index,
            started_at: index < 2 ? 1700000100 + index : undefined }),
        } as object))],
        printing_recipes: selected === originalRevision ? {
          briefs: ["Template recipe:\nIllustration [cel]: Painted cel.\nComposition [procession]: Street.\nCreative distance: new-scene"], keys: { [thalia.oracle + "/0"]: 0 },
        } : undefined,
        selected_revision: selected, revisions: selected ? [{ id: selected, name: "Applied", faces: [{ oracle: appliedOracle, face: 0 }] }] : [],
        publication: { deck_public: false, shared_revision: null },
      });
      case artworkPath + "/batch": return reply({ batch: null, can_plan: false, estimate: null });
      case artworkPath + "/recipes": return reply({ recipes: [], ingredients: [], assignments: [] });
      case artworkPath + "/recipes/assignment":
        assigned = true;
        return reply({ recipes: [], ingredients: [], assignments: [{ scope: "all", name: "Card recipe", brief: "a recipe" }] });
      case artworkPath + "/recipes/queue":
        if (req.method() === "POST") {
          const body = req.postDataJSON();
          if (body.preview_only) return reply({faces: body.faces.map((face: {oracle: string; face: number}) =>
            ({...face, state:face.oracle === extra[3].oracle ? "skipped" : "waiting"}))});
          if (body.selected_recipe) bulkRecipe = body;
          else expect(assigned).toBeTruthy();
          batch = { id: "a", scope: "all", active: true, counts: { working: 1, waiting: 1, skipped: 1 }, faces: [
            { oracle: vivi.oracle, face: 0, state: "working" }, { oracle: thalia.oracle, face: 0, state: "waiting" },
            { oracle: extra[3].oracle, face: 0, state: "skipped" },
          ] };
        }
        return reply({ run: batch });
      case artworkPath + "/recipes/queue/stop":
        batch = { ...(batch ?? {}), active: false, stopping: true };
        return reply({ run: batch });
      case artworkPath + "/candidates/generate": {
        const payload = req.postDataJSON();
        expect(submissions.has(payload.submission_id)).toBeFalsy();
        submissions.set(payload.submission_id, payload);
        if (submissions.size === 1) return reply({ detail: "Bad gateway" }, 502);
        return reply({ candidate: payload.submission_id, status: "pending", queue_state: "queued" }, 202);
      }
      case artworkPath + "/selection/face":
        appliedOracle = req.postDataJSON().oracle;
        selected = "f".repeat(32);
        holdNextWorkspaceRead = true;
        return reply({ revision: selected });
    }
    const candidateMatch = endpoint.match(/\/candidates\/([a-f0-9]{32})\/(status|image|review)$/);
    if (candidateMatch) {
      const [,id,kind] = candidateMatch;
      const work = submissions.get(id);
      if (!work) return reply({}, 404);
      if (kind === "status") return reply({ status: ready ? "ready" : "pending" });
      if (kind === "image") return reply(image(work.oracle));
      approval.push(req.postDataJSON());
      return reply({ ok: true });
    }
    if (endpoint.includes("/revisions/") && appliedOracle) return reply(image(appliedOracle, endpoint.includes(originalRevision)));
    return reply({},404);
  });
  const savedTemplates: { name: string; brief: string; image_sha256: string; revision: string; public: boolean }[] = [];
  await page.route("**" + artworkPath + "/templates", route => {
    savedTemplates.push(route.request().postDataJSON());
    return route.fulfill({ status: 201, json: { id: "1".repeat(32), public: false } });
  });
  await page.route("**/api/v1/public/artwork/templates?*", route => route.fulfill({ json: {
    templates: [{ id: "1".repeat(32), name: "Porcelain", creator: "River", example: thalia.name,
      brief: savedTemplates[0]?.brief, public: true, preview: artwork.original }], has_more: false,
  } }));
  const url = "/#/decks/" + deckId + "/artwork";
  await page.clock.setFixedTime(new Date(1700000165000));
  await allowArtwork(page);
  await page.goto(url);
  const studio = page.getByTestId("deck-artwork");
  const rail = studio.getByRole("region", { name: "Deck cards" });
  const pick = studio.getByRole("combobox", { name: "Recipe preset" });
  const names = rail.locator(".workbench-card-tile").getByRole("button", { name: /^Select / });
  await expect(names).toHaveCount(6);
  await expect(names.locator("strong")).toHaveText([thalia.name, vivi.name, "Counterspell", "Sol Ring", "Forest", "Swamp"]);
  const fallback = rail.getByRole("button", { name: "Select Counterspell", exact: true });
  await fallback.scrollIntoViewIfNeeded();
  await expect(fallback.getByText("Default image · Printing unavailable")).toBeVisible();
  await expect.poll(() => fallback.locator("img").evaluate(img => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  await expect(fallback.locator("img")).not.toHaveAttribute("src", /edition=/);
  await expect(names.first()).toBeVisible();
  await expect(studio.getByText("Using the recipe from " + thalia.name, {exact:false})).toBeVisible();
  await expect(studio.getByRole("combobox", {name:"Illustration ingredient"})).toHaveValue("cel");
  await expect(studio.getByRole("combobox", {name:"Composition ingredient"})).toHaveValue("procession");
  await expect(studio.getByRole("slider", {name:"Creative distance"})).toHaveAttribute("aria-valuetext","New scene");
  await expect(studio.getByRole("button", {name:"Remix recipe"}).locator("svg")).toBeVisible();
  await studio.getByRole("button", { name: "Save template", exact: true }).click();
  const saveTemplate = page.getByRole("dialog", { name: "Save template", exact: true });
  await saveTemplate.getByLabel("Template name").fill("Porcelain");
  await expect(saveTemplate.getByRole("checkbox")).toBeChecked();
  await saveTemplate.getByRole("button", { name: "Use this sample" }).click();
  await saveTemplate.getByRole("button", { name: "Save template" }).click();
  const warning = page.getByRole("dialog", { name: "Who can see this template?" });
  await expect(warning.getByRole("button", { name: "Save as public" })).toBeVisible();
  expect(savedTemplates).toHaveLength(0);
  await page.keyboard.press("Escape");
  await expect(warning).toHaveCount(0);
  await expect(saveTemplate.getByLabel("Template name")).toHaveValue("Porcelain");
  await saveTemplate.getByRole("button", { name: "Save template" }).click();
  await warning.getByRole("button", { name: "Save as private" }).click();
  await expect(saveTemplate).toHaveCount(0);
  expect(savedTemplates[0]).toMatchObject({ public: false, name: "Porcelain", revision: originalRevision, image_sha256: oldImageHash });
  expect(savedTemplates[0].brief).toContain("Illustration [cel]");
  await studio.getByRole("button", { name: "Browse gallery" }).click();
  const communityPicker = page.getByRole("dialog", { name: "Choose a card template" });
  await communityPicker.getByRole("button", { name: "Community", exact: true }).click();
  await communityPicker.getByRole("button", { name: "View Porcelain" }).click();
  await communityPicker.getByRole("button", { name: "Use this template" }).click();
  await expect(studio.getByText(/Loaded Porcelain/)).toBeVisible();
  await expect(studio.getByRole("combobox", {name:"Illustration ingredient"})).toHaveValue("cel");
  await rail.getByRole("button", {name:"Select Forest"}).click();
  await expect(studio.getByText("Using the recipe from Porcelain", {exact:false})).toBeVisible();
  await expect(studio.getByRole("button", {name:"Test recipe"})).toBeEnabled();
  await rail.getByRole("button", {name:"Select " + thalia.name}).click();
  await rail.getByLabel("Show board").selectOption("sideboard");
  await expect(names).toHaveText(["Sol Ring"]);
  await rail.getByLabel("Show board").selectOption("");
  await rail.getByLabel("Filter by type").selectOption("Land");
  await expect(names.locator("strong")).toHaveText(["Forest", "Swamp"]);
  await expect(rail.getByText("Image unavailable · Forest")).toBeVisible();
  await rail.getByLabel("Filter by type").selectOption("");
  await rail.getByLabel("Order cards").selectOption("mana");
  await expect(names.locator("strong")).toHaveText(["Forest", "Swamp", "Sol Ring", "Counterspell", thalia.name, vivi.name]);
  await rail.getByLabel("Order cards").selectOption("default");
  await expect(rail.getByRole("button", { name: "Review and apply Sol Ring" })).toBeVisible();
  const cardSize = rail.getByRole("slider", { name: "Card size" });
  await cardSize.fill("275");
  await expect(rail.locator(".workbench-card-image").first()).toHaveCSS("height", "275px");
  await pick.selectOption({ label: "Prismatic Ink Wash" });
  await expect(studio.getByLabel("Frame ingredient", {exact:true})).toHaveValue("optical-spell-diagram-frame");
  await studio.getByLabel("Illustration ingredient", {exact:true}).selectOption("ink-and-ember");
  await expect(studio.getByLabel("Illustration ingredient", {exact:true})).toHaveValue("ink-and-ember");
  await studio.getByRole("button", {name:"Restore printing recipe"}).click();
  await expect(studio.getByLabel("Illustration ingredient", {exact:true})).toHaveValue("cel");
  await expect(studio.getByLabel("Composition ingredient", {exact:true})).toHaveValue("procession");
  await pick.selectOption({ label: "Prismatic Ink Wash" });
  await studio.getByRole("slider", { name: "Creative distance" }).press("Home");
  await rail.getByRole("button", { name: "Generate " + thalia.name }).click();
  await rail.getByRole("button", { name: "Split 5 copies" }).click();
  const copies = rail.getByRole("button", { name: /^Select Swamp · Copy/ });
  await expect(copies).toHaveCount(5);
  await rail.getByRole("button", { name: "Choose base printing for Swamp · Copy 3" }).click();
  await page.getByRole("dialog", { name: "Base printing for Swamp" })
    .getByRole("button", { name: /Fixture alternate printing/ }).click();
  await expect(rail.getByText(/Input · PROOF/)).toBeVisible();
  await expect(rail.getByRole("article").filter({ has: copies.nth(1) }).getByText(/Input · PROOF/)).toHaveCount(0);
  await rail.getByRole("button", { name: "Select Counterspell" }).click();
  await expect(pick).toHaveValue("optical-spell-diagram");
  await rail.getByRole("button", { name: "Select " + vivi.name }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await rail.getByRole("button", { name: "Choose base printing for " + vivi.name }).click();
  await expect(pick).toHaveValue("optical-spell-diagram");
  const printingDialog = page.getByRole("dialog", { name: "Base printing for " + vivi.name });
  await printingDialog.getByRole("button", { name: /Fixture alternate printing/ }).click();
  await expect(printingDialog).not.toBeVisible();
  await expect(rail.getByText(/Input · PROOF/)).toHaveCount(2);
  await pick.selectOption({ label: "Thermal Photography" });
  await rail.getByRole("button", { name: "Generate " + vivi.name }).click();
  for (const card of extra.slice(0,3)) await rail.getByRole("button", { name: "Generate " + card.name + (card.name === "Swamp" ? " · Copy 3" : "") }).click();
  await expect.poll(() => submissions.size).toBe(5);
  await expect(rail.getByRole("button", { name: "Generate Sol Ring" })).toBeDisabled();
  await expect(studio.getByRole("region", { name: "Renders" }).getByText("2 rendering · 3 queued")).toBeVisible();
  const elapsed = (name: string) => rail.locator(".workbench-card-tile")
    .filter({ has: page.getByRole("button", { name: "Select " + name, exact: true }) }).getByRole("timer");
  await expect(elapsed(thalia.name)).toHaveText("1:05");
  await expect(elapsed(vivi.name)).toHaveText("1:04");
  await expect(rail.getByRole("timer")).toHaveCount(2);
  await expect(studio.getByRole("region", { name: "Renders" }).getByRole("timer")).toHaveCount(0);
  await page.clock.setFixedTime(new Date(1700000170000));
  await expect(elapsed(thalia.name)).toHaveText("1:10");
  const previouslyApplied = [...submissions.values()].find(task => task.oracle === thalia.oracle);
  expect(previouslyApplied?.use_original_printing).toBe(true);
  expect(previouslyApplied?.source_revision).toBeUndefined();
  expect([...submissions.values()].find(task => task.oracle === vivi.oracle)).toMatchObject({ source_printing: printing });
  expect([...submissions.values()].find(task => task.oracle === vivi.oracle)?.source_revision).toBeUndefined();
  expect([...submissions.values()].find(task => task.oracle === thalia.oracle)?.art_direction).toContain("optical-spell-diagram");
  expect([...submissions.values()].find(task => task.oracle === vivi.oracle)?.art_direction).toContain("infrared-familiar");
  const independentDraft = [...submissions.values()].find(task => task.oracle === extra[0].oracle);
  expect(independentDraft?.art_direction).toContain("Creative distance: recompose");
  expect(independentDraft?.use_original_printing).toBe(true);
  expect(independentDraft?.art_direction).toContain("infrared-familiar");
  await studio.getByRole("link", { name: "Studio proof" }).click();
  await expect(page).toHaveURL(new RegExp(deckId + "$"));
  await page.goto(url);
  await expect(pick).toHaveValue("infrared-familiar");
  await expect(cardSize).toHaveValue("275");
  await expect(rail.getByText(/Input · PROOF/)).toHaveCount(2);
  await expect(elapsed(vivi.name)).toHaveText("1:09");
  ready = true;
  await expect(rail.getByRole("button", { name: "Review and apply " + thalia.name })).toBeVisible();
  await expect(rail.getByRole("timer")).toHaveCount(0);
  await expect(studio.getByText("6 unapplied drafts saved here", { exact: false })).toBeVisible();
  expect([...submissions.values()].find(task => task.oracle === extra[2].oracle))
    .toMatchObject({ copy_number: 3, source_printing: printing });
  await expect(copies).toHaveCount(5);
  await rail.getByRole("button", { name: "Review and apply Swamp" }).click();
  const swamp = page.getByRole("dialog", { name: "Apply artwork to Swamp" });
  await expect(swamp.getByLabel("Copy number")).toHaveValue("3");
  await swamp.getByRole("button", { name: "Keep as draft" }).click();
  await expect(rail.getByRole("button", { name: "Review and apply Swamp · Copy 2" })).toHaveCount(0);
  await rail.getByRole("button", { name: "Review and apply " + thalia.name }).click();
  const dialog = page.getByRole("dialog", { name: "Apply artwork to " + thalia.name });
  const comparison = dialog.locator(".workbench-artwork-comparison");
  await expect(comparison.locator("figcaption").first()).toHaveText("Current artwork");
  await expect(comparison.locator("figcaption").last()).toHaveText("New draft");
  await expect(comparison.locator("figure").first().locator("img")).toHaveAttribute("src", "data:image/png;base64," + artwork.original);
  await expect(comparison.locator("figure").last().locator("img")).toHaveAttribute("src", "data:image/png;base64," + artwork.draft);
  await dialog.screenshot({ path: info.outputPath("review-comparison-desktop.png") });
  await comparison.getByRole("button", { name: "Choose base printing for " + thalia.name }).click();
  await page.getByRole("dialog", { name: "Base printing for " + thalia.name })
    .getByRole("button", { name: /Fixture alternate printing/ }).click();
  await expect(dialog).toBeVisible();
  await expect(comparison.locator("figure").last().locator("img")).toHaveAttribute("src", "data:image/png;base64," + artwork.draft);
  expect(submissions.size).toBe(5);
  const canonical = dialog.locator("details").filter({ hasText: "Check the printed text against the card" });
  await expect(canonical.locator("summary")).toBeVisible();
  await canonical.locator("summary").click();
  await expect(canonical.getByText("First strike", { exact: true })).toBeVisible();
  await expect(canonical.getByText("Creature — Human", { exact: true })).toBeVisible();
  await expect(canonical.getByText("2/1", { exact: true })).toBeVisible();
  await expect(dialog.getByRole("checkbox")).toHaveCount(0);
  const tile = rail.getByRole("button", { name: "Select " + thalia.name });
  const tileImage = tile.locator("img");
  const draftSource = "data:image/png;base64," + artwork.draft;
  await expect(tileImage).toHaveAttribute("src", draftSource);
  const tracker = await tile.evaluateHandle(element => {
    const source = () => element.querySelector("img")?.getAttribute("src") ?? null;
    const seen = [source()];
    const observer = new MutationObserver(() => seen.push(source()));
    observer.observe(element, { subtree: true, childList: true, attributes: true, attributeFilter: ["src"] });
    return { seen, observer };
  });
  const refreshed = page.waitForResponse(response =>
    response.request().method() === "GET" && new URL(response.url()).pathname === artworkPath
      && response.status() === 200 && selected !== originalRevision
  );
  await dialog.getByRole("button", { name: "Approve & apply to deck" }).click();
  try {
    await refreshingAfterApply;
    await expect(dialog).not.toBeVisible();
    await expect(tileImage).toHaveAttribute("src", draftSource);
  } finally {
    releaseRefresh();
  }
  await refreshed;
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
  const seen = await tracker.evaluate(track => { track.observer.disconnect(); return track.seen; });
  await tracker.dispose();
  expect([...new Set(seen)]).toEqual([draftSource]);
  await expect(tileImage).toHaveAttribute("src", draftSource);
  expect(approval).toEqual([expect.objectContaining({ image_sha256: revision, mana_symbols: "{1}{W}", glyphs_confirmed: true,
    accept_text_check_warning: false })]);
  expect(appliedOracle).toBe(thalia.oracle);
  await rail.getByRole("button", { name: "Review and apply " + vivi.name }).click();
  const warned = page.getByRole("dialog", { name: "Apply artwork to " + vivi.name });
  const approveWarned = warned.getByRole("button", { name: "Approve & apply to deck" });
  await expect(warned.getByRole("checkbox")).toHaveCount(0);
  await expect(approveWarned).toBeEnabled();
  await warned.getByRole("button", { name: "Keep as draft" }).click();
  await rail.getByLabel("Filter by type").selectOption("Land");
  const all = studio.getByRole("button", {name:"Generate all", exact:true});
  await all.click();
  const batchReview = page.getByRole("dialog", { name: "Generate missing drafts?" });
  await expect(batchReview).toContainText("Only cards matching your filters");
  await expect(batchReview.getByRole("listitem")).toHaveText(["Forest", ...Array.from({length: 5}, (_, i) => "Swamp · Copy " + (i + 1))]);
  expect(bulkRecipe).toBeUndefined();
  await batchReview.getByRole("button", { name:"Cancel" }).click();
  await rail.getByLabel("Filter by type").selectOption("");
  await rail.getByRole("checkbox",{name:"Include " + thalia.name}).check();
  await rail.getByRole("checkbox",{name:"Include " + vivi.name}).check();
  await rail.getByLabel("Filter by type").selectOption("Land");
  await studio.getByRole("button",{ name:"Generate selected" }).click();
  await expect(batchReview.getByRole("listitem")).toHaveCount(2);
  await batchReview.getByRole("button", { name: "Generate missing drafts" }).click();
  await expect(rail).toBeVisible();
  await expect(rail.getByRole("button",{name:"Stop after current card"})).toBeVisible();
  await expect.poll(() => bulkRecipe).toBeDefined();
  expect(bulkRecipe).toMatchObject({faces:expect.arrayContaining([
    {oracle:thalia.oracle,face:0},{oracle:vivi.oracle,face:0}])});
  await studio.getByRole("button", {name:/^Queue/}).click();
  const run = studio.getByRole("region", { name: "Deck-wide artwork run" });
  await expect(run.getByText(vivi.name)).toBeVisible();
  await expect(run.getByRole("listitem").filter({ hasText: vivi.name }).getByRole("timer")).toHaveText("0:00");
  await expect(run.getByRole("timer")).toHaveCount(1);
  expect(bulkRecipe).toMatchObject({ scope: "all", selected_recipe: expect.stringContaining("infrared-familiar"),
    source_printings: expect.arrayContaining([
      { oracle: vivi.oracle, face: 0, source_printing: printing },
      { oracle: thalia.oracle, face: 0, source_printing: printing },
    ]) });
  await expect(run.getByRole("listitem").filter({ hasText: extra[3].name }).getByText("Skipped", { exact: true })).toBeVisible();
  await run.getByRole("button", { name: "Stop after current card" }).click();
  await expect(run.getByText("Finishing the current render.", { exact: false })).toBeVisible();
  await studio.getByRole("button", { name: "Design cards", exact: true }).click();
  await studio.screenshot({ path: info.outputPath("workbench-desktop.png") });
  await page.setViewportSize({ width: 390, height: 900 });
  await expect(rail).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await expect(pick).toBeHidden();
  await rail.getByRole("button", { name: "Filters" }).click();
  await expect(rail.getByLabel("Show board")).toBeVisible();
  await rail.getByRole("button", { name: "Filters" }).click();
  await studio.screenshot({ path: info.outputPath("workbench-mobile.png") });
  await studio.locator(".studio-toggle-tools").first().click();
  await expect(pick).toBeVisible();
  await studio.getByRole("button", { name: "Browse gallery" }).click();
  const gallery = page.getByRole("dialog", { name: "Choose a card template" });
  await gallery.getByRole("searchbox").fill("Prismatic Ink Wash");
  await gallery.getByRole("button", { name: "View Prismatic Ink Wash" }).click();
  await page.getByRole("button", {name: "Use this template"}).click();
  await expect(gallery).toBeHidden();
  await expect(pick).toHaveValue("optical-spell-diagram");
});


test("@browser-lifecycle applies verified drafts together and shows a shared print once", async ({ page }) => {
  const split = {
    oracle: "bbbbbbbb-0000-4000-8000-000000000000", name: "Copper Lane // Indigo Lane",
    faces: ["Copper Lane", "Indigo Lane"], shared_print: true, type_lines: ["Sorcery", "Sorcery"],
  };
  const token = { oracle: "aaaa0000-0000-4000-8000-000000000000", name: "Practice Token",
    faces: ["Practice Token"], boards: ["tokens"], type_lines: ["Token Artifact"] };
  const existingRevision = "7".repeat(32);
  const overriddenRevision = "8".repeat(32);
  let selection = existingRevision;
  let applyRequests = 0;
  const unchangedImageRequests: string[] = [];
  const thumbnailWebp = "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA";
  const hoverWebp = "UklGRjwAAABXRUJQVlA4IDAAAADQAQCdASoCAAEAAUAmJaACdLoB+AADsAD+8Skv/M0THMftX//TZv02b9Nm/9MWAAA=";
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/**", route => {
    const request = route.request();
    const url = new URL(request.url());
    const endpoint = url.pathname;
    const reply = (json: object, status = 200) => route.fulfill({ json, status });
    if (endpoint.endsWith("/faces/" + vivi.oracle + "/0/image")) {
      const width = url.searchParams.get("preview_width") ?? "976";
      unchangedImageRequests.push(width);
      expect(url.searchParams.get("preview")).toBe("true");
      return reply({ webp: width === "488" ? thumbnailWebp : hoverWebp, image_sha256: revision, card: {
        name: vivi.name, index: 0, count: 1, artwork_kind: "full_card",
        mana_cost: "{1}", type_line: "Creature", oracle_text: "", colors: [],
      } });
    }
    switch (endpoint) {
      case "/api/v1/system": return reply({ card_data: { ready: true } });
      case "/api/v1/me": return reply({ guest: { guest_id: "c".repeat(32), display_name: "Fixture artist", expires_at: "2099-01-01" } });
      case "/api/v1/me/table-preferences": return reply({ preferences: {} });
      case "/api/v1/me/decks": return reply({ decks: [deckSummary] });
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return reply({ decks: [], has_more: false });
      case deckPath:
        return reply({ summary: deckSummary, deck: {
          name: deckSummary.name, commanders: [thalia.name],
          entries: [{ name: thalia.name, quantity: 1, board: "commander" },
            { name: split.name, quantity: 1, board: "mainboard" }, { name: vivi.name, quantity: 1, board: "mainboard" }],
        }, card_details: {}, primer: null });
      case artworkPath:
        return reply({ deck_revision: revision, theme: "", reference: "", generation_available: false,
          cards: [source, split, token, { ...vivi, faces: [vivi.name] }], candidates: [
            { id: candidate, oracle: thalia.oracle, face: 0, kind: "full_card", status: "ready", attempt: 1, image_sha256: revision,
              is_selected: selection !== existingRevision, approved: selection !== existingRevision },
            { id: revised, oracle: split.oracle, face: 1, kind: "full_card", status: "ready", attempt: 3, image_sha256: "b".repeat(64),
              is_selected: selection === overriddenRevision, approved: selection === overriddenRevision, text_check_warning: true },
            { id: "9".repeat(32), oracle: split.oracle, face: 1, kind: "full_card", status: "ready", attempt: 1, approved: false },
          ],
          revisions: [{ id: selection, name: "Applied drafts", faces: [
            { oracle: vivi.oracle, face: 0, image_key: "unchanged selected artwork" },
            ...(selection !== existingRevision ? [{ oracle: thalia.oracle, face: 0 }] : []),
            ...(selection === overriddenRevision ? [{ oracle: split.oracle, face: 1 }] : []),
          ] }],
          selected_revision: selection, publication: { deck_public: false, shared_revision: null },
        });
      case artworkPath + "/recipes": return reply({ recipes: [], ingredients: [], assignments: [] });
      case artworkPath + "/recipes/queue": return reply({ run: null });
      case artworkPath + "/batch": return reply({ batch: null, can_plan: false, estimate: null });
      case artworkPath + "/selection/ready-drafts":
        expect(request.method()).toBe("PUT");
        applyRequests++;
        expect(request.postDataJSON()).toEqual({ deck_revision: revision, source: existingRevision, override_manual_review: true,
          candidates: [{ candidate, attempt: 1, reviewed_image_sha256: revision },
            { candidate: revised, attempt: 3, reviewed_image_sha256: "b".repeat(64) }],
        });
        selection = overriddenRevision;
        return reply({ revision: selection, applied: [
          { candidate, oracle: thalia.oracle, face: 0 }, { candidate: revised, oracle: split.oracle, face: 1 }],
          manual_review: 0, overridden_review: 1 });
      default: return reply({}, 404);
    }
  });
  await allowArtwork(page);
  await page.goto("/#/decks/" + deckId + "/artwork");
  const panel = page.getByTestId("deck-artwork");
  const rail = panel.getByRole("region", { name: "Deck cards", exact: true });
  await expect(rail.getByRole("heading", { name: "Deck cards", exact: true })).toHaveCount(0);
  const lastCard = rail.getByRole("region", { name: "Cards", exact: true }).locator("article").last();
  const firstToken = rail.getByRole("region", { name: "Tokens", exact: true }).locator("article").first();
  const lastCardBottom = await lastCard.evaluate(tile => tile.getBoundingClientRect().bottom);
  const firstTokenTop = await firstToken.evaluate(tile => tile.getBoundingClientRect().top);
  const sectionGap = firstTokenTop - lastCardBottom;
  expect(sectionGap).toBeGreaterThanOrEqual(0);
  expect(sectionGap).toBeLessThan(64);
  await expect(rail.getByRole("button", { name: "Select " + split.name, exact: true })).toHaveCount(1);
  await expect(rail.getByRole("button", { name: "Select Indigo Lane", exact: true })).toHaveCount(0);
  const sharedDraft = rail.getByRole("button", { name: "Review and apply " + split.name, exact: true });
  await expect(sharedDraft).toBeVisible();
  const bulk = rail.getByRole("group", { name: "Deck artwork actions" });
  await expect(bulk.getByRole("button", { name: "Generate all", exact: true })).toHaveCount(0);
  const actionRect = await bulk.boundingBox();
  const boardRect = await rail.getByRole("combobox", { name: "Show board" }).boundingBox();
  const railRect = await rail.boundingBox();
  expect(actionRect!.y).toBeGreaterThanOrEqual(boardRect!.y - 4);
  expect(actionRect!.x + actionRect!.width).toBeLessThanOrEqual(railRect!.x + railRect!.width);
  const unaffected = rail.locator("article").filter({ has: page.getByRole("button", { name: "Select " + vivi.name, exact: true }) });
  await expect(unaffected.locator("img")).toHaveAttribute("src", `data:image/webp;base64,${thumbnailWebp}`);
  await expect.poll(() => unchangedImageRequests).toEqual(["488"]);
  await unaffected.locator("img").hover();
  const artworkHover = page.getByTestId("artwork-hover-preview");
  await expect(artworkHover).toHaveAttribute("src", `data:image/webp;base64,${hoverWebp}`);
  await expect.poll(() => unchangedImageRequests).toEqual(["488", "976"]);
  await page.keyboard.press("Escape");
  await expect(artworkHover).toHaveCount(0);
  await bulk.getByRole("button", { name: "Approve all", exact: true }).click();
  const approval = page.getByRole("dialog", { name: "Approve these drafts?" });
  await expect(approval).toContainText(split.name);
  await expect(approval.getByRole("checkbox")).toHaveCount(0);
  await approval.getByRole("button", { name: "Approve and apply" }).click();
  await expect(rail.getByRole("button", { name: "Review and apply " + thalia.name, exact: true })).toHaveCount(0);
  await expect(bulk.getByRole("button", { name: "Approve all", exact: true })).toHaveCount(0);
  await expect(rail.getByText("Manual review overridden for 1 draft.", { exact: false })).toBeVisible();
  await expect(sharedDraft).toHaveCount(0);
  await expect(unaffected.locator("img")).toBeVisible();
  expect(unchangedImageRequests).toEqual(["488", "976"]);
  expect(applyRequests).toBe(1);
  const board = rail.getByRole("combobox", { name: "Show board", exact: true });
  await board.selectOption("tokens");
  await expect(rail.getByRole("region", { name: "Tokens", exact: true })
    .getByRole("button", { name: "Select Practice Token" })).toBeVisible();
  await expect(sharedDraft).toHaveCount(0);
  await board.selectOption("");
  await page.reload();
  await expect(bulk.getByRole("button", { name: "Approve all", exact: true })).toHaveCount(0);
  await expect(sharedDraft).toHaveCount(0);
});


test("@browser-lifecycle Generate again sends a correction for the exact draft", async ({ page }) => {
  let corrections: object[] = [];
  const generations: { submission_id: string; art_direction: string }[] = [];
  let corrected = false;
  let discarded = false;
  const current = { id: candidate, oracle: thalia.oracle, face: 0, status: "ready",
    approved: false, origin: "generation", kind: "full_card", attempt: 1 };
  const card = { name: thalia.name, index: 0, count: 1, artwork_kind: "full_card", mana_cost: "",
    type_line: "Creature", oracle_text: "", colors: [] };
  await page.route("**/api/v1/**", (route) => {
    const request = route.request();
    const endpoint = new URL(request.url()).pathname;
    const json = (payload: object, status = 200) => route.fulfill({ json: payload, status });
    switch (endpoint) {
      case "/api/v1/system": return json({ card_data: { ready: true } });
      case "/api/v1/me": return json({ guest: { guest_id: "c".repeat(32), display_name: "Editor", expires_at: "2099-01-01" } });
      case "/api/v1/me/table-preferences": return json({ preferences: {} });
      case "/api/v1/me/decks": return json({ decks: [deckSummary] });
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return json({ decks: [], has_more: false });
      case deckPath: return json({ summary: deckSummary, deck: { name: deckSummary.name, commanders: [thalia.name],
        entries: [{ name: thalia.name, quantity: 1, board: "commander" }] }, card_details: {}, primer: null });
      case artworkPath: return json({ deck_revision: revision, theme: "Fallback studio recipe", reference: "",
        generation_available: true, full_card_editing_available: true, full_card_generation_available: true,
        full_card_verification_available: true, cards: [source], candidates: discarded ? [] : [
          ...generations.toReversed().map(request => ({ ...current, id: request.submission_id })),
          corrected ? { ...current, id: revised, origin: "feedback" } : current,
        ], revisions: [], selected_revision: null,
        publication: { deck_public: false, shared_revision: null } });
      case artworkPath + "/recipes": return json({ recipes: [], ingredients: [], assignments: [] });
      case artworkPath + "/recipes/queue": return json({ run: null });
      case artworkPath + "/batch": return json({ batch: null, can_plan: false });
      case artworkPath + "/candidates/" + candidate + "/image":
      case artworkPath + "/candidates/" + revised + "/image": return json({ png: ink, image_sha256: revision, recipe_sha256: revision, card });
      case artworkPath + "/candidates/" + revised + "/status":
        return json(corrected ? { status: "ready" } : { status: "pending", queue_state: "queued" });
      case artworkPath + "/candidates/generate": {
        const body = request.postDataJSON();
        generations.push(body);
        return json({ candidate: body.submission_id, status: "ready" }, 202);
      }
      case artworkPath + "/candidates/feedback":
        corrections = [...corrections, request.postDataJSON()];
        return json({ candidate: revised, status: "pending", queue_state: "queued" }, 202);
      default:
        if (request.method() === "DELETE" && endpoint === artworkPath + "/candidates/" + generations[0]?.submission_id) {
          expect(new URL(request.url()).searchParams.get("draft_only")).toBe("true");
          discarded = true;
          return json({ ok: true });
        }
        return json({}, 404);
    }
  });
  await allowArtwork(page);
  await page.goto("/#/decks/" + deckId + "/artwork");
  const rail = page.getByRole("region", { name: "Deck cards", exact: true });
  const again = rail.getByRole("button", { name: "Refine artwork for " + thalia.name });
  await again.click();
  const correction = rail.getByRole("textbox", { name: "What should change?" });
  await expect(correction).toBeFocused();
  expect(corrections).toHaveLength(0);
  const submit = rail.getByRole("button", { name: "Generate corrected draft" });
  await expect(submit).toBeDisabled();
  await correction.fill("Change only the distant clouds.");
  await submit.click();
  await expect(correction).toHaveCount(0);
  expect(corrections).toEqual([{ deck_revision: revision, oracle: thalia.oracle, face: 0, candidate, revision: null,
    image_sha256: revision, feedback: "Change only the distant clouds.", correction_recipe: "Fallback studio recipe" }]);
  await expect(rail.locator("img")).toHaveAttribute("src", "data:image/png;base64," + ink);
  corrected = true;
  await expect(again).toBeEnabled();
  await page.getByRole("combobox", { name: "Recipe preset" }).selectOption({ label: "Tungsten Film" });
  await again.click();
  await expect(correction).toHaveValue("");
  await rail.getByRole("button", { name: "Generate with selected recipe" }).click();
  await expect.poll(() => generations.length).toBe(1);
  expect(generations[0].art_direction).toContain("halation-reel");
  expect(corrections).toHaveLength(1);
  const discard = rail.getByRole("button", { name: "Discard draft for " + thalia.name });
  await discard.click();
  const confirm = rail.getByRole("group", { name: "Confirm discard for " + thalia.name });
  await confirm.getByRole("button", { name: "Keep draft" }).click();
  expect(discarded).toBe(false);
  await discard.click();
  await confirm.getByRole("button", { name: "Delete draft", exact: true }).click();
  await expect.poll(() => discarded).toBe(true);
  await expect(discard).toHaveCount(0);
});

test("@browser-lifecycle approves seventeen separate land slots without loading every thumbnail", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 760 });
  const cards = ["Swamp", "Mountain"].map((name, i) => ({
    name, faces: [name], oracle: [thalia.oracle, vivi.oracle][i], copy_count: 8 + i,
    boards: ["mainboard"], type_lines: ["Basic Land — " + name],
  }));
  const rows = cards.flatMap(card => Array.from({ length: card.copy_count }, (_, i) => ({
    id: (card.oracle[0] + String(i + 1)).padEnd(32, "0"), oracle: card.oracle, face: 0, copy_number: i + 1,
    status: "ready", approved: false, kind: "full_card", text_check_warning: true, attempt: 1, image_sha256: revision,
  })));
  const earlier = cards.map((card, i) => ({ ...rows[i ? 8 : 0], id: (i ? "b" : "a").repeat(32) }));
  const candidates = [...rows, ...earlier];
  const requests = new Set<string>();
  const images = new Set<string>();
  let selected: string | null = null;
  const expected = [earlier[0], ...rows.slice(1)];
  await page.route("**/api/v1/**", route => {
    const request = route.request();
    const url = new URL(request.url());
    const endpoint = url.pathname;
    const reply = (json: object) => route.fulfill({ json });
    if (endpoint.endsWith("/image")) {
      if (endpoint.includes("/candidates/")) requests.add(endpoint);
      if (endpoint.includes("/revisions/")) images.add(endpoint.split("/faces/")[1] + "/" + url.searchParams.get("copy_number"));
      return reply({ png: ink, image_sha256: revision, card: {
        name: "Land", index: 0, count: 1, artwork_kind: "full_card", mana_cost: "", type_line: "Land", oracle_text: "", colors: [],
      } });
    }
    switch (endpoint) {
      case "/api/v1/system": return reply({ card_data: { ready: true } });
      case "/api/v1/me": return reply({ guest: { guest_id: "c".repeat(32), display_name: "Artist", expires_at: "2099-01-01" } });
      case "/api/v1/me/table-preferences": return reply({ preferences: {} });
      case "/api/v1/me/decks": return reply({ decks: [deckSummary] });
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return reply({ decks: [], has_more: false });
      case deckPath: return reply({ summary: deckSummary, deck: { name: deckSummary.name, commanders: [],
        entries: cards.map(card => ({ name: card.name, quantity: card.copy_count, board: "mainboard" })) },
        card_details: {}, primer: null });
      case artworkPath: return reply({ deck_revision: revision, theme: "", reference: "", cards, candidates,
        selected_revision: selected, revisions: selected ? [{ id: selected, name: "Land prints", faces: [], copy_faces: expected }] : [],
        generation_available: false });
      case artworkPath + "/recipes": return reply({ recipes: [], ingredients: [], assignments: [] });
      case artworkPath + "/recipes/queue": return reply({ run: null });
      case artworkPath + "/batch": return reply({ batch: null, can_plan: false, estimate: null });
      case artworkPath + "/selection/ready-drafts": {
        const body = request.postDataJSON();
        expect(body.override_manual_review).toBe(true);
        expect(body.source).toBeNull();
        expect(body.candidates).toHaveLength(17);
        expect(body.candidates.map((row: {candidate: string}) => row.candidate).sort()).toEqual(expected.map(row => row.id).sort());
        for (const row of expected) row.approved = true;
        selected = "8".repeat(32);
        return reply({ revision: selected, overridden_review: 17, manual_review: 0,
          applied: expected.map(row => ({ ...row, candidate: row.id })) });
      }
    }
    return route.fulfill({ status: 404, json: {} });
  });
  await allowArtwork(page);
  await page.goto("/#/decks/" + deckId + "/artwork");
  const rail = page.getByRole("region", { name: "Deck cards" });
  await expect(rail.getByRole("button", { name: /^Select Swamp · Copy/ })).toHaveCount(8);
  await expect(rail.getByRole("button", { name: /^Select Mountain · Copy/ })).toHaveCount(9);
  await rail.getByLabel("Draft for Swamp · Copy 1", { exact: true }).selectOption(earlier[0].id);
  await rail.getByRole("button", { name: "Approve all", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Approve these drafts?" });
  await expect(dialog.getByRole("listitem")).toHaveCount(17);
  expect(requests.size).toBeLessThan(17);
  await dialog.getByRole("button", { name: "Approve and apply" }).click();
  await expect(rail.getByText("Applied 17 drafts.", { exact: false })).toBeVisible();
  await page.reload();
  await expect(rail.getByRole("button", { name: /^Select Mountain · Copy/ })).toHaveCount(9);
  await expect(rail.getByRole("button", { name: "Approve all", exact: true })).toHaveCount(0);
  for (const card of cards) {
    const last = rail.getByRole("button", { name: "Select " + card.name + " · Copy " + card.copy_count });
    await last.scrollIntoViewIfNeeded();
    await expect.poll(() => images.has(card.oracle + "/0/image/" + card.copy_count)).toBe(true);
  }
});

test("@browser-lifecycle deck typography persists and a single explicit approval accepts reviewed lettering", async ({ page }) => {
  const reviews: unknown[] = [];
  let profile = { mode: "auto", family: "serif", title_case: "canonical", title_size: 72,
    type_size: 48, rules_size: 44, stats_size: 68, weight: 600, line_height: 1.12, max_reduction: 12 };
  await page.route("**/api/v1/**", async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path.startsWith("/api/v1/cards/")) return route.fulfill({ contentType: "image/png", body: Buffer.from(ink, "base64") });
    switch (path) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest: { guest_id: deckId, display_name: "Artist", expires_at: "2099-01-01" } } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: deckId, preferences: {}, colors: null } });
      case "/api/v1/me/decks": return route.fulfill({ json: { decks: [deckSummary] } });
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return route.fulfill({ json: { decks: [], has_more: false } });
      case deckPath: return route.fulfill({ json: { summary: deckSummary, deck: { name: deckSummary.name,
        entries: [{ name: thalia.name, quantity: 1, board: "commander" }], commanders: [thalia.name] }, card_details: {}, primer: null } });
      case artworkPath + "/candidates/" + candidate + "/review":
        reviews.push(req.postDataJSON());
        return route.fulfill({ json: {} });
      case artworkPath + "/selection/face":
        return route.fulfill({ json: { revision: "8".repeat(32) } });
      case artworkPath + "/typography/preview":
        return route.fulfill({ json: { profile:req.postDataJSON().profile, reference_url:"data:image/png;base64," + ink } });
      case artworkPath + "/typography":
        if (req.method() === "PUT") {
          expect(req.postDataJSON()).toEqual({ deck_revision: revision, profile: { ...profile, family: "mono", title_size: 80 } });
          profile = req.postDataJSON().profile;
        }
        return route.fulfill({ json: { profile, reference_url: "data:image/png;base64," + ink } });
      case artworkPath + "/batch": return route.fulfill({ json: { batch: null, can_plan: false, estimate: null } });
      case artworkPath: return route.fulfill({ json: { deck_revision: revision, theme: "", reference: "", generation_available: true,
        full_card_generation_available: true, cards: [source], candidates: [{ id: candidate, oracle: thalia.oracle, face: 0,
          status: "ready", kind: "full_card", attempt: 1, approved: false, text_check_warning: true,
          image_sha256: revision, typography_check: { status: "review", mode: "strict", warnings: ["Check title height"], measurements: {} } }],
        revisions: [], selected_revision: null, publication: { deck_public: false, shared_revision: null } } });
      case artworkPath + "/candidates/" + candidate + "/image":
        return route.fulfill({ json: { png: ink, image_sha256: revision, card: { index: 0, count: 1, name: thalia.name,
          artwork_kind: "full_card", mana_cost: "{1}{W}", type_line: "Legendary Creature — Human Soldier",
          oracle_text: "First strike", power: "2", toughness: "1", colors: ["W"] } } });
      default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
    }
  });
  await allowArtwork(page);
  await page.goto("/#/decks/" + deckId + "/artwork");
  const panel = page.locator(".artwork-ingredient-editor .deck-typography");
  await panel.locator("summary").click();
  await expect(panel.getByLabel("Consistency")).toHaveValue("auto");
  await panel.getByLabel("Font family").selectOption("mono");
  await panel.getByLabel("Title", { exact: true }).fill("80");
  await panel.getByRole("button", { name: "Save deck typography" }).click();
  await expect(panel.getByText(/Saved for future/)).toBeVisible();
  await page.reload();
  await panel.locator("summary").click();
  await expect(panel.getByLabel("Title", { exact: true })).toHaveValue("80");
  await expect(page.getByRole("button", { name: "Approve all", exact: true })).toBeEnabled();
  await page.getByRole("button", { name: /Review and apply Thalia/ }).click();
  await expect(page.getByText("Check title height")).toBeVisible();
  const approve = page.getByRole("button", { name: "Approve & apply to deck" });
  await expect(page.getByRole("dialog").getByRole("checkbox")).toHaveCount(0);
  await expect(approve).toBeEnabled();
  expect(reviews).toEqual([]);
  await approve.click();
  await expect.poll(() => reviews).toEqual([expect.objectContaining({
    approved: true, image_sha256: revision, accept_text_check_warning: true, glyphs_confirmed: true,
  })]);
});

test("@browser-lifecycle layered deck typography uses the saved face and refuses excess shrink", async ({ page }) => {
  await page.goto("/");
  const result = await page.evaluate(async () => {
    const path = "/src/cardLettering.ts";
    const { studioLetteringPng } = await import(path);
    const canvas = document.createElement("canvas");
    canvas.width = 1008;
    canvas.height = 1408;
    const backing = canvas.toDataURL();
    const face = { name: "Swamp", type_line: "Basic Land", mana_cost: "", oracle_text: "Draw a card.", power: "2", toughness: "2" };
    const typography = { mode: "strict", family: "mono", title_case: "upper", title_size: 80, type_size: 48,
      rules_size: 44, stats_size: 68, weight: 700, line_height: 1.12, max_reduction: 0 };
    const lines: [string, string][] = [];
    const anchors: number[][] = [];
    const draw = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (text, x, y, width) {
      lines.push([text, this.font]);
      if (text === "2/2") {
        const m = this.measureText(text);
        anchors.push([(x + m.actualBoundingBoxRight) / 1008,
          (y + (m.actualBoundingBoxDescent - m.actualBoundingBoxAscent) / 2) / 1408]);
      }
      draw.call(this, text, x, y, width);
    };
    try {
      await studioLetteringPng(backing, face, "humanist", { typography });
      await studioLetteringPng(backing, face, "humanist");

      try {
        await studioLetteringPng(backing, { ...face, name: "Overflow ".repeat(10) }, "humanist", { typography });
      } catch (error) {
        return { lines, anchors, error: String(error) };
      }
      return { lines, anchors, error: "" };
    } finally {
      CanvasRenderingContext2D.prototype.fillText = draw;
    }
  });
  expect(result.lines[0][0]).toBe("SWAMP");
  expect(result.lines[0][1]).toMatch(/80px.*Courier New/);
  expect(result.lines[1][1]).toContain("48px");
  expect(result.lines.find(([text]) => text === "2/2")?.[1]).toContain("68px");
  expect(result.anchors).toHaveLength(2);
  for (const [right, center] of result.anchors) {
    expect(right).toBeCloseTo(.942, 3);
    expect(center).toBeCloseTo(.957, 3);
  }
  expect(result.error).toContain("maximum shrink");
});

test("creator gallery opens a deck and saves a new sample only after public consent", async ({ page }) => {
  const brief = "Ink on cream\n\nTemplate recipe:\nIllustration [cel]: Painted cel.\nComposition [procession]: Street.";
  const cards = [source, { ...vivi, faces: [vivi.name] }];
  let render: { submission_id: string; oracle: string; art_direction: string } | undefined;
  let published: Record<string, unknown> | undefined;
  await page.route("**/api/v1/**", async route => {
    const req = route.request();
    const endpoint = new URL(req.url()).pathname;
    const reply = (json: object, status = 200) => route.fulfill({ json, status });
    if (endpoint.startsWith("/api/v1/cards/")) return route.fulfill({ contentType: "image/png", body: Buffer.from(ink, "base64") });
    switch (endpoint) {
      case "/api/v1/public/artwork/templates":
      case "/api/v1/me/artwork/templates": return reply({ templates: [{ id: candidate, name: "Paper city", example: thalia.name,
        public: true, brief, preview: ink, creator: "River" }], has_more: false });
      case "/api/v1/system": return reply({ card_data: { ready: true } });
      case "/api/v1/me": return reply({ guest: { guest_id: "c".repeat(32), display_name: "Viewer", expires_at: "2099-01-01" } });
      case "/api/v1/me/table-preferences": return reply({ preferences: {} });
      case "/api/v1/me/decks": return reply({ decks: [deckSummary] });
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return reply({ decks: [], has_more: false });
      case deckPath: return reply({ summary: deckSummary, deck: { name: deckSummary.name, commanders: [thalia.name],
        entries: cards.map(card => ({ name: card.name, board: "mainboard", quantity: 1, tags: [] })) }, card_details: {}, primer: null });
      case artworkPath: return reply({
        deck_revision: revision, theme: "", reference: "", generation_available: true, full_card_generation_available: true,
        generation_provider: "codex", full_card_verification_available: true, parallel_artwork_limit: 4, cards,
        candidates: render ? [{ id: render.submission_id, oracle: vivi.oracle, face: 0, kind: "full_card", status: "ready", approved: false }] : [],
        selected_revision: null, revisions: [], publication: { deck_public: false, shared_revision: null },
      });
      case artworkPath + "/batch": return reply({ batch: null, can_plan: false, estimate: null });
      case artworkPath + "/recipes": return reply({ recipes: [], ingredients: [], assignments: [] });
      case artworkPath + "/recipes/queue": return reply({ run: null });
      case artworkPath + "/candidates/generate":
        render = req.postDataJSON();
        return reply({ candidate: render!.submission_id, status: "ready" }, 202);
      case artworkPath + "/candidates/" + render?.submission_id + "/image":
        return reply({ image_sha256: revision, png: ink, card: { name: vivi.name, artwork_kind: "full_card" } });
      case artworkPath + "/templates":
        published = req.postDataJSON();
        return reply({ id: revised, public: true }, 201);
    }
    return reply({}, 404);
  });
  await allowArtwork(page);
  await page.goto("/artwork/templates/");
  await page.getByRole("button", { name: "Community", exact: true }).click();
  await page.getByRole("button", { name: "View Paper city" }).click();
  await page.getByLabel("Try on a deck").selectOption(deckId);
  await page.getByRole("button", { name: "Use this template" }).click();
  await expect(page.getByText(/Loaded Paper city/)).toBeVisible();
  await page.getByRole("button", { name: "Save template", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Save template" });
  await dialog.getByLabel("Template name").fill("My ink city");
  await dialog.getByLabel("Example card").selectOption({ label: vivi.name });
  await dialog.getByRole("button", { name: "Generate sample" }).click();
  await dialog.getByRole("button", { name: "Use this sample" }).click();
  expect(render).toMatchObject({ oracle: vivi.oracle, art_direction: brief });
  await dialog.getByRole("button", { name: "Save template" }).click();
  expect(published).toBeUndefined();
  await page.getByRole("button", { name: "Save as public" }).click();
  await expect(page.getByText(/Published to Community/)).toBeVisible();
  expect(published).toMatchObject({ public: true, brief, name: "My ink city", oracle: vivi.oracle,
    candidate: render!.submission_id, image_sha256: revision });
});

test("My templates keeps private samples out of Community until confirmed", async ({ page }) => {
  let shared = false;
  const template = { id: candidate, name: "Winter light", creator: "River", example: vivi.name, brief: "Cool hues", preview: ink };
  await page.route("**/api/v1/*/artwork/templates*", async route => {
    const mine = route.request().url().includes("/me/");
    return route.fulfill({ json: { templates: mine || shared ? [{ ...template, public: shared }] : [], has_more: false } });
  });
  await page.route("**/api/v1/me/decks", route => route.fulfill({ json: { decks: [] } }));
  await page.route("**/api/v1/me/artwork/templates/" + candidate, route => {
    expect(route.request().method()).toBe("PUT");
    shared = route.request().postDataJSON().public;
    return route.fulfill({ json: { public: shared } });
  });
  await allowArtwork(page);
  await page.route("**/api/v1/me", route => route.fulfill({ json: {
    guest: { guest_id: "a".repeat(32), display_name: "Creator", expires_at: "2099-01-01" },
  } }));
  await page.goto("/artwork/templates/");
  const mine = page.getByRole("button", { name: "My templates", exact: true });
  const community = page.getByRole("button", { name: "Community", exact: true });
  const tile = page.getByRole("button", { name: "View Winter light" });
  await community.click();
  await expect(page.getByText("No public templates yet.")).toBeVisible();
  await mine.click();
  await tile.click();
  await page.getByRole("button", { name: "Make public" }).click();
  await expect(page.getByRole("dialog", { name: "Who can see this template?" })).toBeVisible();
  expect(shared).toBe(false);
  await page.getByRole("button", { name: "Save as public" }).click();
  await expect(page.getByRole("dialog", { name: "Creator template" })).not.toBeVisible();
  await community.click();
  await expect(tile).toBeVisible();
  await mine.click();
  await tile.click();
  await page.getByRole("button", { name: "Make private" }).click();
  await expect(page.getByRole("dialog", { name: "Creator template" })).not.toBeVisible();
  await community.click();
  await expect(page.getByText("No public templates yet.")).toBeVisible();
});

test("@browser-lifecycle approve current artwork in bulk and requeue only missing or discarded faces", async ({ page }) => {
  const cards = ["Draft One", "Draft Two", "Discarded", "Failed", "Rendering", "Applied", "Approved", "Proof", "Copies"]
    .map((name, i) => ({ name, faces: [name], oracle: "aaaa0000-0000-4000-8000-00000000000" + i, copy_count: i === 8 ? 2 : 1 }));
  const draft = (i: number) => ({ image_sha256: revision, id: String(i + 1).repeat(32), oracle: cards[i].oracle, face: 0, attempt: 1,
    kind: "full_card", origin: "generation", status: "ready", approved: false });
  let candidates = [draft(0), draft(1), draft(2), { ...draft(3), status: "failed" },
    { ...draft(4), status: "pending" }, { ...draft(6), approved: true },
    { ...draft(7), status: "failed", failure: "lettering_required", editable_draft: true }];
  const initial = "b".repeat(32);
  let selected = initial;
  const approvals: unknown[] = [];
  const plans: { missing_only: boolean; faces: { oracle: string; face: number; copy_number?: number }[] }[] = [];
  const submissions: unknown[] = [];
  const run = { id: "run", scope: "all", active: false, counts: { ready: 1 },
    faces: [{ oracle: cards[2].oracle, face: 0, state: "ready", candidate: draft(2).id }] };
  await page.addInitScript(({ key, face }) => localStorage.setItem(key, JSON.stringify({
    selected: face, height: 180, cards: { [face]: { job: { id: "stale", status: "ready", started: 1 } } },
  })), { key: "null-priority:artwork-workbench:" + artworkPath + ":" + revision, face: cards[0].oracle + "/0" });
  await page.route("**/api/v1/**", route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    const reply = (json: object, status = 200) => route.fulfill({ json, status });
    if (path.endsWith("/image")) return reply({ png: ink, image_sha256: revision, card: {
      name: "Artwork", index: 0, count: 1, artwork_kind: "full_card", mana_cost: "", type_line: "Land", oracle_text: "", colors: [],
    } });
    switch (path) {
      case "/api/v1/system": return reply({ card_data: { ready: true } });
      case "/api/v1/me": return reply({ guest: { guest_id: deckId, display_name: "Fixture", expires_at: "2099-01-01" } });
      case "/api/v1/me/table-preferences": return reply({ guest_id: deckId, preferences: {}, colors: null });
      case "/api/v1/me/decks": return reply({ decks: [deckSummary] });
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return reply({ decks: [], has_more: false });
      case deckPath: return reply({ summary: deckSummary, deck: { name: deckSummary.name, commanders: [],
        entries: cards.map(c => ({ name: c.name, quantity: c.copy_count, board: "mainboard" })) }, card_details: {}, primer: null });
      case artworkPath: return reply({ deck_revision: revision, theme: "", reference: "", cards, candidates,
        generation_available: true, full_card_generation_available: true, generation_provider: "openai",
        full_card_printing_reference_available: false, selected_revision: selected, revisions: [{ id: selected, name: "Applied",
          faces: [{ oracle: cards[5].oracle, face: 0 }, ...(selected === initial ? [] : [{ oracle: cards[0].oracle, face: 0 }])],
          copy_faces: [{ oracle: cards[8].oracle, face: 0, copy_number: 1 }] }] });
      case artworkPath + "/batch": return reply({ batch: null, can_plan: false });
      case artworkPath + "/recipes": return reply({ recipes: [], ingredients: [], assignments: [] });
      case artworkPath + "/candidates/" + draft(2).id:
        expect(req.method()).toBe("DELETE");
        candidates = candidates.filter(row => row.id !== draft(2).id);
        return reply({ ok: true });
      case artworkPath + "/selection/ready-drafts":
        approvals.push(req.postDataJSON());
        selected = "d".repeat(32);
        candidates[0].approved = true;
        return reply({ revision: selected, applied: [{ candidate: draft(0).id, oracle: cards[0].oracle, face: 0 }],
          manual_review: 1, overridden_review: 0 });
      case artworkPath + "/recipes/queue": {
        if (req.method() === "GET") return reply({ run });
        const body = req.postDataJSON();
        if (body.preview_only) {
          plans.push(body);
          return reply({ faces: body.faces.map((face: { oracle: string }) =>
            ({ ...face, state: face.oracle === cards[3].oracle ? "skipped" : "waiting" })) });
        }
        submissions.push(body);
        if (submissions.length === 1) return reply({ detail: "Queue busy. Check again." }, 409);
        run.active = true;
        return reply({ run });
      }
      default: return reply({ detail: "Fixture route unavailable" }, 404);
    }
  });
  await allowArtwork(page);
  await page.goto("/#/decks/" + deckId + "/artwork");
  const rail = page.getByRole("region", { name: "Deck cards" });
  await rail.getByRole("button", { name: "Discard draft for Discarded" }).click();
  await rail.getByRole("button", { name: "Delete draft", exact: true }).click();
  await expect(rail.getByRole("button", { name: "Discard draft for Discarded" })).toHaveCount(0);
  await page.getByRole("button", { name: "Queue", exact: true }).click();
  const queue = page.getByRole("region", { name: "Deck-wide artwork run" });
  await expect(queue.getByText("No longer a draft")).toBeVisible();
  await queue.getByRole("button", { name: "Review ready drafts and missing cards" }).click();
  await rail.getByRole("button", { name: "Approve all", exact: true }).click();
  const approval = page.getByRole("dialog", { name: "Approve these drafts?" });
  await expect(approval.getByRole("listitem")).toHaveText(["Draft One", "Draft Two"]);
  expect(approvals).toEqual([]);
  await approval.getByRole("button", { name: "Approve and apply" }).click();
  await expect(rail.getByText(/Applied 1 draft.*1 still needs manual review/)).toBeVisible();
  expect(approvals).toEqual([{ deck_revision: revision, source: initial, override_manual_review: true,
    candidates: [0, 1].map(i => ({ candidate: draft(i).id, attempt: 1, reviewed_image_sha256: revision })) }]);
  await expect(rail.getByRole("button", { name: "Approve all", exact: true })).toHaveCount(0);
  await page.getByRole("combobox", { name: "Recipe preset" }).selectOption({ label: "Tungsten Film" });
  await rail.getByRole("button", { name: "Show missing only" }).click();
  await expect(rail.getByRole("article")).toHaveCount(3);
  const missing = rail.getByRole("button", { name: "Generate missing", exact: true });
  await missing.click();
  const preview = page.getByRole("dialog", { name: "Generate missing drafts?" });
  await expect(preview).toContainText("API credits");
  await expect(preview.getByRole("listitem")).toHaveText(["Copies · Copy 2", "Discarded"]);
  expect(plans[0]).toMatchObject({ missing_only: true, preview_only: true, source_printings: [] });
  expect(plans[0].faces).toEqual([{ oracle: cards[8].oracle, face: 0, copy_number: 2 },
    { oracle: cards[2].oracle, face: 0 }, { oracle: cards[3].oracle, face: 0 }]);
  await preview.getByRole("button", { name: "Cancel" }).click();
  expect(submissions).toEqual([]);
  for (let i = 0; i < 2; i++) {
    await missing.click();
    await preview.getByRole("button", { name: "Generate missing drafts" }).click();
    if (!i) await expect(rail.getByRole("alert")).toContainText("Queue busy");
  }
  await expect(missing).toBeDisabled();
  expect(plans).toHaveLength(3);
  const { preview_only, ...confirmed } = plans[0] as typeof plans[number] & { preview_only: boolean };
  expect(submissions).toEqual([0, 1].map(() => ({ ...confirmed, faces: confirmed.faces.slice(0, 2) })));
});

test("@browser-lifecycle reviews 71 flagged drafts in one confirmation while another render is pending", async ({ page }) => {
  const cards = Array.from({ length: 74 }, (_, i) => {
    const name = "Fixture " + String(i + 1).padStart(2, "0");
    return { name, oracle: "ff000000-0000-4000-8000-" + String(i + 1).padStart(12, "0"), faces: [name] };
  });
  const candidates = cards.map((card, i) => ({
    id: (i + 1).toString(16).padStart(32, "0"), oracle: card.oracle, face: 0, kind: "full_card", attempt: 1,
    approved: i === 72, status: i === 73 ? "pending" : "ready", typography_outdated: i === 71,
    image_sha256: (i + 1).toString(16).padStart(64, "0"),
    typography_check: { mode: "strict", status: "review", warnings: ["Check title height"], measurements: {} },
  }));
  const writes: unknown[] = [];
  let done = false;
  let running = true;
  await page.route("**/api/v1/**", route => {
    const req = route.request();
    const endpoint = new URL(req.url()).pathname;
    const reply = (json: object, status = 200) => route.fulfill({ json, status });
    if (endpoint.endsWith("/image")) return reply({ png: ink, image_sha256: revision, card: {
      name: "Fixture", index: 0, count: 1, artwork_kind: "full_card", mana_cost: "", type_line: "Land", oracle_text: "", colors: [],
    } });
    switch (endpoint) {
      case "/api/v1/system": return reply({ card_data: { ready: true } });
      case "/api/v1/me": return reply({ guest: { guest_id: deckId, display_name: "Fixture", expires_at: "2099-01-01" } });
      case "/api/v1/me/table-preferences": return reply({ guest_id: deckId, preferences: {}, colors: null });
      case "/api/v1/me/decks": return reply({ decks: [deckSummary] });
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return reply({ decks: [], has_more: false });
      case deckPath: return reply({ summary: deckSummary, deck: { name: deckSummary.name, commanders: [],
        entries: cards.map(card => ({ name: card.name, quantity: 1, board: "mainboard" })) }, card_details: {}, primer: null });
      case artworkPath: return reply({ deck_revision: revision, theme: "", reference: "", cards, candidates,
        generation_available: true, full_card_generation_available: true, selected_revision: done ? candidate : null,
        revisions: done ? [{ id: candidate, name: "Approved", faces: cards.slice(0, 71).map(card => ({ oracle: card.oracle, face: 0 })) }] : [] });
      case artworkPath + "/recipes": return reply({ recipes: [], ingredients: [], assignments: [] });
      case artworkPath + "/recipes/queue": {
        expect(req.method()).toBe("GET");
        return reply({ run: { id: "fixture", scope: "all", active: running, counts: running ? { working: 1 } : { ready: 1 } } });
      }
      case artworkPath + "/batch": return reply({ batch: null, can_plan: false });
      case artworkPath + "/selection/ready-drafts": {
        expect(req.method()).toBe("PUT");
        writes.push(req.postDataJSON());
        done = true;
        const applied = candidates.slice(0, 71).map(row => {
          row.approved = true;
          return { candidate: row.id, oracle: row.oracle, face: 0 };
        });
        return reply({ revision: candidate, applied, manual_review: 0, overridden_review: 71 });
      }
      default: return reply({}, 404);
    }
  });
  await allowArtwork(page);
  await page.goto("/#/decks/" + deckId + "/artwork");
  const rail = page.getByRole("region", { name: "Deck cards" });
  await expect(rail.getByText(/Current run.*0 ready.*1 left/)).toBeVisible();
  await expect(rail.getByRole("button", { name: "Generate all", exact: true })).toBeDisabled();
  const approve = rail.getByRole("button", { name: "Approve all", exact: true });
  await expect(approve).toContainText("71");
  await approve.click();
  const dialog = page.getByRole("dialog", { name: "Approve these drafts?" });
  await expect(dialog.getByRole("checkbox")).toHaveCount(0);
  await expect(dialog.getByRole("listitem")).toHaveCount(71);
  await expect(dialog.getByRole("listitem").last()).toContainText("Fixture 71 · Typography review · Check title height");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  expect(writes).toEqual([]);
  await approve.click();
  candidates[73].status = "ready";
  running = false;
  await expect(page.locator(".studio-actions button").filter({ hasText: "Approve all" })).toContainText("72");
  await expect(dialog.getByRole("listitem")).toHaveCount(71);
  await dialog.getByRole("button", { name: "Approve and apply" }).click();
  await expect(rail.getByText(/Applied 71 drafts/)).toBeVisible();
  expect(writes).toEqual([{ deck_revision: revision, source: null, override_manual_review: true,
    candidates: candidates.slice(0, 71).map(row => ({
      candidate: row.id, attempt: row.attempt, reviewed_image_sha256: row.image_sha256,
    })) }]);
  await expect(approve.locator("span")).toHaveText("1");
});
