import { expect, test } from "@playwright/test";

test("@browser-lifecycle removes the current saved deck from its editor", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Saved deck removal reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const library = page.getByRole("complementary", { name: "Your decks", exact: true });
  await library.getByRole("link", { name: "New deck", exact: true }).click();

  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  const remove = workspace.getByRole("button", { name: "Remove saved deck", exact: true });
  await expect(remove).toHaveCount(0);
  const name = workspace.getByLabel("Deck name", { exact: true });
  await name.fill("First saved revision");
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill("Mainboard:\n1 Mountain");
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();
  const save = workspace.getByRole("button", { name: "Save draft", exact: true });
  await save.click();
  await page.getByRole("button", { name: "Save as public", exact: true }).click();
  await expect(workspace.getByText("Saved draft · revision 1")).toBeVisible();
  await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
  await name.fill("Current saved revision");
  const saved = page.waitForResponse((response) =>
    response.url().endsWith("/api/v1/me/decks/draft") && response.request().method() === "POST",
  );
  await save.click();
  const reply = await saved;
  expect(reply.ok()).toBe(true);
  const id = (await reply.json()).deck.id;
  await expect(workspace.getByText("Saved draft · revision 2")).toBeVisible();

  const deletions: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "DELETE") deletions.push(new URL(request.url()).pathname);
  });
  await expect(workspace.getByRole("region", {name: "Deck settings"})).toBeVisible();
  await name.fill("A local edit");
  await remove.focus();
  await remove.press("Enter");
  const confirm = page.getByRole("dialog", { name: "Remove saved deck?" });
  await expect(confirm.getByText("Current saved revision", { exact: true })).toBeVisible();
  await expect(confirm.getByRole("button", { name: "Cancel", exact: true })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(remove).toBeFocused();
  await expect(name).toHaveValue("A local edit");
  expect(deletions).toEqual([]);

  await remove.press("Enter");
  await expect(confirm.getByRole("button")).toHaveText(["Remove", "Cancel"]);
  const button = confirm.getByRole("button", { name: "Remove", exact: true });
  await button.focus();
  await button.press("Enter");
  await expect(remove).toHaveCount(0);
  await expect(library.getByRole("heading", { name: "Your decks" })).toBeFocused();
  await expect(page.getByText("Removed Current saved revision from Saved decks.", { exact: true })).toBeVisible();
  expect(deletions).toEqual(["/api/v1/me/decks/" + id]);
  await page.reload();
  await expect(library.getByRole("link", { name: "New deck", exact: true })).toBeVisible();
  await expect(library.getByRole("link", { name: /saved revision/ })).toHaveCount(0);
});
