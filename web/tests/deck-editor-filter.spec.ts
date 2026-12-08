import { expect, test } from "@playwright/test";

test("@browser-lifecycle filters editing to a visible row", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/me/deck-editor/printings?*", (route) => route.abort());
  await page.route("**/api/v1/cards/*/image?*", (route) => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Deck filter reviewer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  const workspace = page.getByRole("region", { name: "Deck workspace" });
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  await workspace.getByLabel("Deck text or Null Priority JSON").fill(
    "Commander:\n1 Yargle and Multani #lead-tag\nMainboard:\n99 Mountain #mana-tag",
  );
  await workspace.getByRole("button", { name: "Review import", exact: true }).click();
  await workspace.getByRole("button", { name: "Replace draft contents", exact: true }).click();

  const editor = workspace.getByRole("region", { name: "Visual deck editor" });
  const form = editor.getByRole("region", { name: "Selected card" });
  const filter = editor.getByLabel("Filter cards, types, and tags");
  const rows = editor.getByRole("list", { name: "Deck entries" });
  const mountain = rows.getByRole("button", { name: /copies Mountain Mainboard/ });
  await expect(form.getByLabel("Card name")).toHaveValue("Yargle and Multani");

  const lead = rows.getByRole("button", { name: /copies Yargle and Multani Commander/ });
  await lead.focus();
  await lead.press("ArrowDown");
  await expect(mountain).toBeFocused();
  await expect(form.getByLabel("Card name")).toHaveValue("Mountain");
  await mountain.press("Home");
  await expect(lead).toBeFocused();
  await lead.press("/");
  await expect(filter).toBeFocused();
  await filter.fill("mana-tag");
  await expect(filter).toBeFocused();
  await expect(mountain).toBeVisible();
  await expect(mountain).toHaveAttribute("aria-pressed", "false");
  await expect(form).toHaveCount(0);
  await expect(editor.getByText("Select a visible card to edit.")).toBeVisible();

  await mountain.focus();
  await mountain.press("Enter");
  await expect(mountain).toHaveAttribute("aria-pressed", "true");
  await expect(form.getByLabel("Card name")).toHaveValue("Mountain");
  await form.getByRole("textbox", { name: "Tags", exact: true }).fill("changed-tag");
  await expect(rows.getByText("No cards match.")).toBeVisible();
  await expect(form).toHaveCount(0);

  await filter.fill("");
  await expect(form.getByRole("textbox", { name: "Tags", exact: true })).toHaveValue("changed-tag");
  await editor.getByRole("list", { name: "Visible deck sections" })
    .getByRole("button", { name: /^Mainboard / }).click();
  await expect(form).toHaveCount(0);
  const commander = rows.getByRole("button", { name: /copies Yargle and Multani Commander/ });
  await commander.focus();
  await commander.press("Enter");
  await expect(form.getByRole("textbox", { name: "Tags", exact: true })).toHaveValue("#lead-tag");
});
