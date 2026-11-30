import { expect, test } from "@playwright/test";

test("@browser-lifecycle saved playgroups stay out of Home and open lobbies", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("display-name").fill("Private lobby host");
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  await expect(page.getByText("Saved playgroups", { exact: true })).toHaveCount(0);
  await page.getByTestId("create-room").click();
  await expect(page.getByTestId("room-invite")).toBeVisible();
  await expect(page.getByText("Saved playgroups", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Home", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
});
