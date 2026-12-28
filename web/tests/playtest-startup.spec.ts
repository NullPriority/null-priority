import { expect, test } from "@playwright/test";

test("@browser-lifecycle startup can recover from an unavailable server and submits the guest once", async ({ page }) => {
  await page.route("**/api/v1/system", (route) => route.fulfill({
    status: 503, json: { detail: "Service unavailable in the startup test" },
  }), { times: 1 });
  await page.goto("/");
  await expect(page).toHaveTitle(/Null Priority.*Commander Online/);
  await expect(page.getByRole("heading", { name: "Couldn’t open Null Priority" })).toBeVisible();
  await expect(page.getByText("Service unavailable in the startup test")).toBeHidden();
  await page.getByText("Connection details", { exact: true }).click();
  await expect(page.getByText("Service unavailable in the startup test")).toBeVisible();
  await page.getByRole("button", { name: "Retry connection" }).click();
  await expect(page.getByRole("form", { name: "Play as a guest" })).toBeVisible();
  await expect(page.getByTestId("display-name")).toHaveAccessibleDescription(
    /This browser remembers you between visits.*before linking a sign-in method, we can’t recover your guest account/,
  );
  await expect(page.getByRole("link", { name: "Player guide" })).toHaveAttribute("href", "/guide.html");
  await page.getByTestId("display-name").fill("Returning guest");
  let requests = 0;
  await page.route("**/api/v1/guests", async (route) => {
    requests += 1;
    await route.continue();
  });
  await page.getByTestId("create-guest").evaluate((button) => {
    const form = (button as HTMLButtonElement).form!;
    form.requestSubmit();
    form.requestSubmit();
  });
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Null Priority", exact: true })).toBeVisible();
  expect(requests).toBe(1);
  const identity = page.locator(".lobby-identity");
  await expect(identity.getByText("Signed in as", { exact: true })).toBeVisible();
  await expect(identity.getByText("Returning guest", { exact: true })).toBeVisible();
});

test.describe("public discovery", () => {
  test.use({ javaScriptEnabled: false, viewport: { width: 360, height: 720 } });

  test("the homepage links to a readable player guide without script execution", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute("href", "https://nullpriority.com/");
    expect(JSON.parse(await page.locator('script[type="application/ld+json"]').innerText())).toMatchObject({
      name: "Null Priority", url: "https://nullpriority.com/",
    });
    await page.getByRole("link", { name: "Read the player guide" }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Play Commander online with friends");
    await expect(page.getByRole("link", { name: "Open the lobby" })).toHaveAttribute("href", "/");
    expect(await page.locator("body").evaluate(body => body.scrollWidth <= innerWidth)).toBe(true);
  });
});
