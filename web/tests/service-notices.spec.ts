import { expect, test } from "@playwright/test";

test("guests can review notices without losing their display name", async ({ page }) => {
  await page.route("**/api/v1/system", route => route.fulfill({ json: { card_data: { ready: true } } }));
  await page.route("**/api/v1/me", route => route.fulfill({ status: 401, json: { detail: "Signed out" } }));
  await page.goto("/");
  const input = page.getByTestId("display-name");
  await input.fill("Alice");
  const footer = page.locator("footer.service-notices");
  await expect(footer).toContainText("Wizards of the Coast");
  await expect(footer).toContainText("not affiliated");
  await expect(footer.getByRole("link", { name: "Fan Content Policy" })).toHaveAttribute(
    "href", "https://company.wizards.com/en/legal/fancontentpolicy",
  );
  for (const name of ["Privacy Notice", "Terms and Conditions"]) {
    const trigger = footer.getByRole("button", { name });
    await trigger.click();
    const dialog = page.getByRole("dialog", { name });
    await expect(dialog).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(trigger).toBeFocused();
  }
  await expect(input).toHaveValue("Alice");
});
