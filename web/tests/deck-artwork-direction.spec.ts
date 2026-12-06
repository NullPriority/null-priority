import { expect, test } from "@playwright/test";

test("saves and reloads editable deck direction and a private reference without a provider", async ({ page }, info) => {
  const deckName = "Lantern garden fixture";
  const note = "Carry through the gray stone and sea-green rim light";
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Private reference editor");
  await page.getByTestId("create-guest").click();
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

  const artwork = page.getByTestId("deck-artwork");
  async function open() {
    await artwork.getByText("Deck direction and private reference", { exact: true }).click();
  }
  await workspace.getByRole("link", { name: "Alternate artwork", exact: true }).click();
  await artwork.getByText("Complete card prompt templates", { exact: true }).click();
  const samples = artwork.locator(".artwork-template-samples");
  await expect(samples.getByRole("img")).toHaveCount(4);
  await expect.poll(() => samples.locator("img").evaluateAll((images) =>
    images.every((node) => node instanceof HTMLImageElement && node.naturalWidth > 0))).toBe(true);
  await expect(samples.getByTestId("artwork-card-face")).toHaveCount(0);
  await samples.getByRole("button", { name: "Start with Stained glass dawn" }).click();
  await artwork.getByRole("combobox", { name: "Frame direction", exact: true }).selectOption("Angular inked border");
  await artwork.getByRole("textbox", { name: "Custom direction", exact: true }).fill("Use sapphire edge highlights.");
  await artwork.getByRole("button", { name: "Use prompt for complete card" }).click();
  const theme = artwork.getByRole("textbox", { name: "Theme brief", exact: true });
  await expect(theme).toHaveValue(/Complete card style: Interpret the character[\s\S]*angular indigo[\s\S]*Use sapphire edge highlights/);
  await expect(artwork.getByRole("combobox", { name: "Image format", exact: true })).toHaveValue("full_card");
  await artwork.locator(".artwork-template-lab").screenshot({ path: info.outputPath("thalia-prompt-templates.png") });
  await artwork.getByText("Complete card prompt templates", { exact: true }).click();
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
  await open();
  await expect(direction.getByRole("textbox", { name: "Palette", exact: true })).toHaveValue("Black stone and sea-green light");
  await expect(reference.getByLabel("Reference notes", { exact: true })).toHaveValue(note);
  await expect(reference.getByRole("img", { name: "Saved private reference" })).toBeVisible();
  await reference.getByRole("button", { name: "Remove reference", exact: true }).click();
  await expect(reference.getByRole("img", { name: "Saved private reference" })).toHaveCount(0);
  await expect(reference.getByLabel("Reference notes", { exact: true })).toHaveValue("");
});
