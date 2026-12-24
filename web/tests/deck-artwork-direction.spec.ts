import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

test("saves and reloads editable deck direction and a private reference without a provider", async ({ page }, info) => {
  const deckName = "Lantern garden fixture";
  const note = "Carry through the gray stone and sea-green rim light";
  await page.route("**/api/v1/cards/*/image?*", (route) => {
    const fixture = process.env.MTG_ARTWORK_STUDIO_VISUAL_DIR;
    if (fixture && route.request().url().includes("edition=dka&collector=24")) {
      return route.fulfill({ contentType: "image/png", body: readFileSync(join(fixture, "thalia-original.png")) });
    }
    return route.abort();
  });
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Private reference editor");
  await page.getByTestId("create-guest").click();
  const galleryLink = page.getByRole("navigation", { name: "Lobby" }).getByRole("link", { name: "Artwork gallery" });
  await expect(galleryLink).toHaveAttribute("href", "#/artwork/templates");
  await expect(galleryLink).not.toHaveAttribute("target", "_blank");
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill(deckName);
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON")
    .fill("Commander:\n1 Yargle and Multani\nMainboard:\n96 Swamp\n1 Sol Ring\n1 Llanowar Elves\n1 Cultivate");
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  await workspace.getByRole("button", { name: "Save draft", exact: true }).click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();

  const artwork = page.getByTestId("deck-artwork");
  async function open() {
    await artwork.getByText("Deck direction and private reference", { exact: true }).click();
  }
  await workspace.getByRole("link", { name: "Artwork", exact: true }).click();
  await artwork.getByRole("button", { name: "Edit & publish", exact: true }).click();
  const templates = artwork.getByRole("region", { name: "Template library" });
  await templates.getByRole("combobox", { name: "Recipe collection", exact: true }).selectOption("Crafted objects");
  await expect(templates.getByRole("heading", { name: "Crafted objects", exact: true })).toBeVisible();
  const samples = artwork.getByLabel("Crafted objects card previews");
  await expect(samples.getByRole("img")).toHaveCount(10);
  await expect.poll(() => samples.locator("img").evaluateAll((images) =>

    images.some((node) => node instanceof HTMLImageElement && node.naturalWidth > 0))).toBe(true);
  await expect(samples.getByTestId("artwork-card-face")).toHaveCount(0);
  const layout = await templates.evaluate(element => ({
    current: element.getBoundingClientRect().right,
    parent: element.parentElement!.getBoundingClientRect().right,
  }));
  expect(layout.current).toBeLessThanOrEqual(layout.parent + 1);
  await samples.getByRole("button", { name: /Gilded Stained Glass/ }).click();
  await artwork.getByLabel("Frame ingredient").selectOption("inked-rails");
  await artwork.getByLabel("Override or add direction").fill("Use sapphire edge highlights.");
  await artwork.getByRole("button", { name: "Save recipe as deck theme" }).click();
  const theme = artwork.getByRole("textbox", { name: "Theme brief", exact: true });
  await expect(theme).toHaveValue(/Illustration \[stained-glass\]: Build the illustration[\s\S]*angular ink rails[\s\S]*Use sapphire edge highlights/);
  const shelf = artwork.getByRole("region", { name: "Reusable recipes" });
  await templates.getByText("Add custom ingredient", { exact: true }).click();
  await templates.getByLabel("Ingredient name").fill("Studio silver");
  await templates.getByLabel("Ingredient category", { exact: true }).selectOption("surface");
  await templates.getByLabel("Visual instruction").fill("Brush clean silver tooth over deep blue ink.");
  await templates.getByRole("button", { name: "Save and apply ingredient", exact: true }).click();
  await expect(templates.getByRole("list", { name: "Recipe templates" })).toContainText("Studio silver");
  await expect(templates.getByLabel("Surface ingredient")).toHaveAccessibleDescription("Brush clean silver tooth over deep blue ink.");
  await shelf.getByText("Saved ingredients", { exact: true }).click();
  await expect(shelf.getByRole("button", { name: "Studio silver", exact: true })).toBeVisible();
  await shelf.getByLabel("Recipe name").fill("Sapphire folio");
  await shelf.getByRole("button", { name: "Save recipe", exact: true }).click();
  await expect(shelf.getByRole("status")).toHaveText("Recipe saved.");
  await shelf.getByText("Apply a recipe to the deck", { exact: true }).click();
  await shelf.getByLabel("Card group").selectOption("creatures");
  await shelf.getByRole("button", { name: "Assign current recipe", exact: true }).click();
  await expect(shelf.getByRole("status")).toHaveText("Recipe assigned to this deck group.");
  await expect(shelf.getByText("Sapphire folio", { exact: true }).last()).toBeVisible();
  await templates.screenshot({ path: info.outputPath("thalia-prompt-templates.png") });
  await open();
  const direction = artwork.getByRole("group", { name: "Art direction guide" });
  await expect(direction.getByText(/Yargle and Multani/)).toBeVisible();
  await expect(direction.getByText(/Swamp, Sol Ring/)).toBeVisible();
  await expect(direction.getByText(/Llanowar Elves/)).toBeVisible();
  await expect(direction.getByText(/Cultivate/)).toBeVisible();
  await direction.getByRole("textbox", { name: "Palette", exact: true }).fill("Black stone and sea-green light");
  await direction.getByRole("button", { name: "Save direction guide" }).click();

  const data = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 4;
    canvas.height = 4;
    const context = canvas.getContext("2d")!;
    context.fillStyle = "#387b72";
    context.fillRect(0, 0, 4, 4);
    return canvas.toDataURL("image/png").split(",")[1];
  });
  const reference = artwork.getByRole("group", { name: "Private reference" });
  await reference.getByLabel("Reference PNG", { exact: true }).setInputFiles({
    name: "reference.png", mimeType: "image/png", buffer: Buffer.from(data, "base64"),
  });
  await reference.getByLabel("Reference notes", { exact: true }).fill(note);
  await reference.getByRole("button", { name: "Save private reference" }).click();
  await expect(reference.getByRole("img", { name: "Saved private reference" })).toBeVisible();

  await page.reload();
  await artwork.getByRole("button", { name: "Edit & publish", exact: true }).click();
  await expect(artwork.getByRole("list", { name: "Recipe templates" })).toContainText("Angular inked rails");
  await shelf.getByLabel("Saved recipes").selectOption({ label: "Sapphire folio" });
  await expect(templates.getByRole("list", { name: "Recipe templates" })).toContainText("Studio silver");
  await expect(templates.getByLabel("Surface ingredient")).toHaveAccessibleDescription("Brush clean silver tooth over deep blue ink.");
  await open();
  await expect(direction.getByRole("textbox", { name: "Palette", exact: true })).toHaveValue("Black stone and sea-green light");
  await expect(reference.getByLabel("Reference notes", { exact: true })).toHaveValue(note);
  await expect(reference.getByRole("img", { name: "Saved private reference" })).toBeVisible();
  await reference.getByRole("button", { name: "Remove reference", exact: true }).click();
  await expect(reference.getByRole("img", { name: "Saved private reference" })).toHaveCount(0);
  await expect(reference.getByLabel("Reference notes", { exact: true })).toHaveValue("");
});
