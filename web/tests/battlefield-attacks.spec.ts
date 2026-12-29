import { expect, test, type Page } from "@playwright/test";

async function mount(page: Page, options: { spectator: boolean; taxed: boolean; compact: boolean; allowEmpty?: boolean; sole?: boolean | "mixed" }
  = { spectator: false, taxed: false, compact: false }) {
  await page.route(/\/api\/v1\/cards\/.+\/image\?/, (route) => route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="63" height="88"/>',
  }));
  await page.goto("/");
  await page.evaluate(async (options) => {
    const support = "/tests/support/battlefield-attack-surface.tsx";
    (await import(support)).mountBattlefieldAttackSurface(options);
  }, options);
  return page.getByRole("form", { name: "Declare attackers", exact: true });
}

test("@browser-rules @combat @quick-play a sole defender is staged but the attacker still requires confirmation", async ({ page }) => {
  const controls = await mount(page, { spectator: false, taxed: false, compact: false, sole: true });
  const creature = page.locator('[data-card-ref="A1"]').first();
  const confirm = controls.getByTestId("submit-choice");
  await expect(confirm).toBeDisabled();
  await creature.click();
  await expect(confirm).toBeEnabled();
  await expect(confirm).toHaveText("Declare 1 attacker");
  await expect(page.locator("body")).not.toHaveAttribute("data-attack-commands");
  await creature.click();
  await expect(confirm).toBeDisabled();
  await creature.press("Enter");
  await expect(confirm).toBeEnabled();
  await page.getByRole("button", { name: "Renew attack decision" }).click();
  await expect(confirm).toBeDisabled();
  await creature.press("Enter");
  await expect(page.locator("body")).not.toHaveAttribute("data-attack-commands");
  await confirm.click();
  await expect(page.locator("body")).toHaveAttribute("data-attack-commands", JSON.stringify(["attack", { attackers: { A1: "C" } }]));
});

test("@browser-rules @combat @quick-play single legal planeswalker and taxed seat retain their own assignments", async ({ page }) => {
  const form = await mount(page, { spectator: false, taxed: true, compact: false, allowEmpty: false, sole: true });
  await form.getByRole("button", { name: "Attack with all creatures" }).click();
  const confirm = form.getByTestId("submit-choice");
  await expect(confirm).toHaveText("Confirm 2 attackers");
  await expect(form.getByRole("button", { name: "No attacks", exact: true })).toBeDisabled();
  await confirm.click();
  await expect(form.getByRole("alert")).toContainText("Choose mana or life");
  await form.getByRole("combobox").selectOption("life");
  await expect(page.locator("body")).not.toHaveAttribute("data-attack-commands");
  await confirm.click();
  const sent = await page.locator("body").getAttribute("data-attack-commands");
  expect(JSON.parse(sent!)).toEqual(["attack", { attackers: { A1: "C", A2: "B2" }, phyrexian_payments: { "tax-A1-C": "life" } }]);
  await page.getByRole("button", { name: "Change attacking player" }).click();
  await expect(form).toHaveCount(0);
});

test("@browser-rules @combat @quick-play the next attacker can still choose between a seat and a planeswalker", async ({ page }) => {
  const form = await mount(page, { spectator: false, taxed: false, compact: false, sole: "mixed" });
  const confirm = form.getByTestId("submit-choice");
  await page.getByRole("button", { name: "Stage attacker Gravecrawler", exact: true }).click();
  await expect(confirm).toBeEnabled();
  await page.getByRole("button", { name: "Stage attacker Bloom Tender", exact: true }).click();
  await expect(confirm).toBeDisabled();
  await expect(form.getByTestId("attack-target-C")).toBeEnabled();
  await form.getByTestId("attack-target-B2").click();
  await expect(confirm).toBeEnabled();
  await expect(page.locator("body")).not.toHaveAttribute("data-attack-commands");
  await confirm.click();
  expect(JSON.parse((await page.locator("body").getAttribute("data-attack-commands"))!))
    .toEqual(["attack", { attackers: { A1: "C", A2: "B2" } }]);
});

test("@browser-rules @combat drags battlefield attackers to different legal defenders and submits the exact draft", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 750 });
  const controls = await mount(page);
  const first = page.getByRole("button", { name: "Stage attacker Gravecrawler", exact: true });
  const second = page.getByRole("button", { name: "Stage attacker Bloom Tender", exact: true });
  const karn = page.locator('[data-card-ref="B2"]');
  await expect(page.getByRole("button", { name: "Stage attacker Spellseeker", exact: true })).toHaveCount(0);
  await first.dragTo(karn);
  await expect(controls.getByRole("button", { name: "Declare 0 attackers", exact: true })).toBeDisabled();
  await first.dragTo(page.getByTestId("player-B").locator("header"));
  await expect(first).toHaveAttribute("data-tapped", "false");
  await expect(first).toHaveAttribute("data-staged-attack", "true");
  await expect(first).toHaveAccessibleDescription(/Staged to attack Seat B/);
  await expect(first.getByTestId("card-current-stats")).toHaveText("3/2");
  await expect(first.locator(".battlefield-printed-face")).toHaveCSS("rotate", "90deg");
  await expect(page.getByRole("group", { name: "Attached to Gravecrawler" })).toBeVisible();
  await second.dragTo(karn);
  await expect(second).toHaveAccessibleDescription(/Staged to attack Karn, the Great Creator/);
  for (const attacker of [first, second]) {
    await expect.poll(() => attacker.evaluate((card) => {
      const frame = card.querySelector(".battlefield-card-art")!.getBoundingClientRect();
      const image = card.querySelector<HTMLImageElement>(".battlefield-printed-face img");
      if (!image?.naturalWidth) return Infinity;
      const art = image.getBoundingClientRect();
      return Math.max(Math.abs(frame.left - art.left), Math.abs(frame.right - art.right),
        Math.abs(frame.top - art.top), Math.abs(frame.bottom - art.bottom));
    })).toBeLessThan(2);
  }
  await expect(page.locator("body")).not.toHaveAttribute("data-attack-commands", /./);
  await controls.getByRole("button", { name: "Declare 2 attackers", exact: true }).click();
  await expect(page.locator("body")).toHaveAttribute("data-attack-commands",
    JSON.stringify(["attack", { attackers: { A1: "B", A2: "B2" } }]));
});

test("@browser-rules @combat attack with all assigns a defender then lets one creature stay back", async ({ page }) => {
  const controls = await mount(page);
  await controls.getByRole("button", { name: "Attack with all creatures" }).click();
  await expect(controls.getByText("Choose a defender for the staged creatures.")).toBeVisible();
  await expect(controls.getByRole("button", { name: "Confirm 2 attackers" })).toBeDisabled();
  await controls.getByTestId("attack-target-C").click();
  const first = page.getByRole("button", { name: "Stage attacker Gravecrawler", exact: true });
  await expect(first).toHaveAccessibleDescription(/Staged to attack Seat C/);
  await expect(page.getByRole("button", { name: "Stage attacker Bloom Tender", exact: true }))
    .toHaveAccessibleDescription(/Staged to attack Seat C/);
  await expect(page.locator("body")).not.toHaveAttribute("data-attack-commands", /./);
  await first.click();
  await controls.getByRole("button", { name: "Confirm 1 attacker" }).click();
  await expect(page.locator("body")).toHaveAttribute("data-attack-commands",
    JSON.stringify(["attack", { attackers: { A2: "C" } }]));
});

test("@browser-rules @combat a narrow touch flow can use the detached seat target and preserve a required payment", async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, viewport: { width: 390, height: 760 }, hasTouch: true, isMobile: true });
  try {
    const page = await context.newPage();
    const controls = await mount(page, { spectator: false, taxed: true, compact: true });
    const first = page.getByRole("button", { name: "Stage attacker Gravecrawler", exact: true });
    const target = controls.getByRole("button", { name: "Attack Seat C, detached board", exact: true });
    await expect(page.getByTestId("player-C")).toBeHidden();
    await first.tap();
    await expect(controls.getByRole("button", { name: "Declare 1 attacker", exact: true })).toBeDisabled();
    await expect(controls.getByRole("button", { name: "Attack Karn, the Great Creator", exact: true })).toBeDisabled();
    await target.tap();
    const declare = controls.getByRole("button", { name: "Declare 1 attacker", exact: true });
    await declare.tap();
    await expect(controls.getByRole("alert")).toContainText("Choose mana or life");
    await expect(page.locator("body")).not.toHaveAttribute("data-attack-commands", /./);
    await controls.getByRole("combobox", { name: /Attack tax/ }).selectOption("life");
    await declare.tap();
    await expect(page.locator("body")).toHaveAttribute("data-attack-commands",
      JSON.stringify(["attack", { attackers: { A1: "C" }, phyrexian_payments: { "tax-A1-C": "life" } }]));
    const rect = await controls.evaluate((element) => ({
      width: element.clientWidth,
      scroll: element.scrollWidth,
      right: element.querySelector(".battlefield-attack-confirm")!.getBoundingClientRect().right,
      bottom: element.querySelector(".battlefield-attack-confirm")!.getBoundingClientRect().bottom,
    }));
    expect(rect.scroll).toBeLessThanOrEqual(rect.width);
    expect(rect.right).toBeLessThan(390);
    expect(rect.bottom).toBeLessThan(760);
  } finally {
    await context.close();
  }
});

test("@browser-rules @combat keyboard staging, cancellation, a renewed offer and no attacks stay local until submission", async ({ page }) => {
  const controls = await mount(page);
  const source = page.getByRole("button", { name: "Stage attacker Gravecrawler", exact: true });
  const target = controls.getByRole("button", { name: "Attack Seat B", exact: true });
  const noAttack = controls.getByRole("button", { name: "No attacks", exact: true });
  await source.press("Enter");
  await expect(target).toBeFocused();
  await target.press("Space");
  await expect(source).toHaveAttribute("aria-pressed", "true");
  await source.press("Space");
  await expect(source).toHaveAttribute("aria-pressed", "false");
  const forged = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    data.setData("application/x-quorune-attack", "A1");
    return data;
  });
  await target.dispatchEvent("drop", { dataTransfer: forged });
  await source.dispatchEvent("dragstart", { dataTransfer: forged });
  await source.dispatchEvent("dragend", { dataTransfer: forged });
  await expect(controls.getByRole("button", { name: "Declare 0 attackers", exact: true })).toBeDisabled();
  await source.press("Enter");
  await target.press("Enter");
  await page.getByRole("button", { name: "Renew attack decision" }).click();
  await expect(source).toHaveAttribute("aria-pressed", "false");
  await expect(page.locator("body")).not.toHaveAttribute("data-attack-commands", /./);
  await source.press("Enter");
  await noAttack.press("Enter");
  await expect(page.locator("body")).toHaveAttribute("data-attack-commands", JSON.stringify(["attack", { attackers: {} }]));

  await mount(page, { spectator: true, taxed: false, compact: false });
  await expect(controls).toHaveCount(0);
  await expect(page.locator("[data-attack-source]")).toHaveCount(0);
  await expect(page.locator("body")).not.toHaveAttribute("data-attack-commands", /./);

  await mount(page, { spectator: false, taxed: false, compact: false, allowEmpty: false });
  await expect(noAttack).toBeDisabled();
  await noAttack.dispatchEvent("click");
  await expect(page.locator("body")).not.toHaveAttribute("data-attack-commands", /./);
});
