import { expect, test, type Page } from "@playwright/test";

async function mount(page: Page, mode: string, imageAvailable = true, images?: URL[], frontResponse?: Promise<void>) {
  await page.route(/\/api\/v1\/cards\/.+\/image\?/, async (route) => {
    const url = new URL(route.request().url());
    images?.push(url);
    if (url.searchParams.get("face") === "0") await frontResponse;
    return imageAvailable ? route.fulfill({
      contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="63" height="88"/>',
    }) : route.fulfill({ status: 404 });
  });
  await page.goto("/");
  await page.evaluate(async (mode) => {
    const support = "/tests/support/card-condition-surface.tsx";
    (await import(support)).mountCardConditionSurface(mode);
  }, mode);
  return page.getByRole("region", { name: "Card condition", exact: true });
}

test("@browser-rules card viewer identifies projected counters separately from damage and temporary stats", async ({ page }) => {
  const conditions = await mount(page, "viewer");
  await expect(conditions.getByText("Current 6/5", { exact: true })).toBeVisible();
  await expect(conditions.getByText("2 damage marked", { exact: true })).toBeVisible();
  await expect(conditions.getByText("Temporary +2 power, −1 toughness", { exact: true })).toBeVisible();
  const counters = conditions.getByRole("list", { name: "Counters", exact: true });
  await expect(counters.getByRole("listitem")).toHaveCount(15);
  await expect(counters.locator('[data-counter-name="+1/+1"]')).toContainText("Each counter increases power and toughness by 1.");
  await expect(counters.locator('[data-counter-name="+0/+2"]')).toContainText("Each counter increases toughness by 2.");
  const indestructible = counters.locator('[data-counter-name="indestructible"]');
  await expect(indestructible).toContainText("2 ×");
  await expect(indestructible).toContainText("Cannot be destroyed, including by lethal damage.");
  await expect(indestructible.locator(".ms-ability-indestructible")).toHaveAttribute("aria-hidden", "true");
  await expect(counters.locator('[data-counter-name="vigilance"] .ms-ability-vigilance')).toHaveCount(1);
  await expect(counters.locator('[data-counter-name="shadow"]')).toContainText("only by creatures with shadow");
  await expect(counters.locator('[data-counter-name="shadow"] .ms')).toHaveCount(0);
  const unknown = counters.locator('[data-counter-name="journey of remembrance"]');
  await expect(unknown).toHaveText("1 ×journey of remembrance");
  await expect(unknown.locator(".ms")).toHaveCount(0);
  for (const [name, detail] of Object.entries({
    lore: "On a Saga", loyalty: "On a planeswalker", defense: "On a battle",
    shield: "is prevented if possible", stun: "would untap", finality: "exile it instead",
  })) await expect(counters.locator(`[data-counter-name="${name}"]`)).toContainText(detail);
  await expect(counters.locator('[data-counter-name="wish"], [data-counter-name="oil"]')).toHaveText(["2 ×wish", "3 ×oil"]);
  await expect(counters.locator('[data-counter-name="menace"], [data-counter-name="trample"], [data-counter-name="deathtouch"], .ms-ability-flying')).toHaveCount(0);
  await expect(counters.getByText("2 damage marked", { exact: true })).toHaveCount(0);
  await expect(counters.getByText("Temporary +2 power, −1 toughness", { exact: true })).toHaveCount(0);
});

test("@browser-rules battlefield tiles show the current Flying and Shroud glyphs", async ({ page }) => {
  await mount(page, "battlefield");
  const tile = page.getByRole("button", { name: "Inspect Hanweir Militia Captain", exact: true });
  await expect(tile.locator(".ms-ability-flying")).toBeVisible();
  await expect(tile.locator(".ms-ability-shroud")).toBeVisible();
  await expect(tile.locator(".battlefield-ability-badge")).toHaveCount(2);
  await expect(tile).toHaveAccessibleDescription(/Flying, Shroud/);
});

test("@browser-rules battlefield badges omit ability words and keyword actions", async ({ page }) => {
  await mount(page, "battlefield");
  for (const name of ["Fleet Captain Christopher Pike", "Jumbo Cactuar", "Badgermole Cub", "Viscera Seer"]) {
    const tile = page.getByRole("button", { name: `Inspect ${name}`, exact: true });
    await expect(tile).toBeVisible();
    await expect(tile.locator(".battlefield-ability-badges")).toHaveCount(0);
    await expect(tile).not.toHaveAccessibleDescription(/Yes|No|10,000 Needles|Earthbend|Scry/i);
  }
  const keywords = page.getByRole("button", { name: "Inspect Public keywords", exact: true });
  await expect(keywords.locator('[data-ability="toxic 2"] .ms-ability-toxic')).toBeVisible();
  await expect(keywords.locator('[data-ability="protection from red"] .ms-ability-protection-red')).toBeVisible();
  await expect(keywords.locator('[data-ability="undying"] .ms-ability-undying')).toBeVisible();
  await expect(keywords).toHaveAccessibleDescription(/Protection from red, Toxic 2, Undying/);
});

test("@browser-rules card viewer keeps conditions current-face only and preserves the art fallback", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  const conditions = await mount(page, "viewer", false);
  const viewer = page.getByTestId("card-inspector-expanded");
  await expect(viewer.getByText("Card art unavailable", { exact: true })).toBeVisible();
  await expect(conditions.getByText("very-long-unknown-label-that-must-wrap-at-phone-width", { exact: true })).toBeVisible();
  const overflow = await conditions.evaluate((element) => element.scrollWidth > element.clientWidth);
  expect(overflow).toBe(false);
  await viewer.getByRole("button", { name: "Westvale Cult Leader" }).click();
  await expect(conditions).toHaveCount(0);
  await expect(viewer.getByText(/power and toughness are each equal/)).toBeVisible();
  await viewer.getByRole("button", { name: "Hanweir Militia Captain" }).click();
  await expect(conditions.getByText("Current 6/5", { exact: true })).toBeVisible();
});

test("@browser-rules face-down and hover card viewers retain their visibility boundaries", async ({ page }) => {
  const hiddenImages: URL[] = [];
  const hidden = await mount(page, "face-down", true, hiddenImages);
  const viewer = page.getByTestId("card-inspector-expanded");
  await expect(viewer.getByText("Face-down card", { exact: true })).toBeVisible();
  await expect(viewer.getByText("This card’s identity is hidden.", { exact: true })).toBeVisible();
  await expect(viewer.locator("img")).toHaveCount(0);
  await expect(viewer.getByRole("button", { name: "Westvale Cult Leader" })).toHaveCount(0);
  await expect(hidden.getByText("Current 2/2", { exact: true })).toBeVisible();
  await expect(hidden.locator('[data-counter-name="vigilance"]')).toContainText("1 ×");
  expect(hiddenImages).toHaveLength(0);

  const hoverImages: URL[] = [];
  const compact = await mount(page, "hover", true, hoverImages);
  await expect(page.getByTestId("hover-card-preview")).toBeVisible();
  await expect(compact.locator('[data-counter-name="shadow"]')).toContainText("1 ×");
  await expect(compact.locator('[data-counter-name="shadow"] .card-inspector-counter-detail')).toHaveCount(0);
  await expect.poll(() => hoverImages.map((url) => url.searchParams.get("face"))).toEqual(["0"]);
});

test("@browser-rules card viewer warms the alternate face of its exact printing while the front loads", async ({ page }) => {
  const images: URL[] = [];
  const { promise, resolve } = Promise.withResolvers<void>();
  try {
    await mount(page, "printing", true, images, promise);
    const viewer = page.getByTestId("card-inspector-expanded");
    const art = viewer.locator(".inspector-art img");
    const other = viewer.getByRole("button", { name: "Westvale Cult Leader" });
    await expect(other).toHaveAttribute("aria-pressed", "false");
    await expect.poll(() => images.map((url) => url.searchParams.get("face"))).toEqual(["0", "1"]);
    expect(await art.evaluate((image: HTMLImageElement) => image.complete)).toBe(false);
    const warmed = images[1];
    expect(warmed.pathname).toBe("/api/v1/cards/2d8eba16/image");
    expect(Object.fromEntries(warmed.searchParams)).toEqual({
      size: "large", face: "1", edition: "soi", collector: "21", language: "en", fallback: "true",
    });
    await other.click();
    await expect(art).toHaveAttribute("src", warmed.pathname + warmed.search);
    await expect.poll(() => art.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(63);
  } finally {
    resolve();
  }
});

test("@browser-rules Oracle text puts loyalty symbols and abilities on separate lines", async ({ page }) => {
  await mount(page, "loyalty");
  const rules = page.getByRole("region", { name: "Oracle text", exact: true });
  const abilities = rules.locator(".oracle-loyalty-ability");
  await expect(abilities).toHaveCount(3);
  for (const [index, label, glyph] of [
    [0, "Plus 1 loyalty", "ms-loyalty-up"],
    [1, "Zero loyalty", "ms-loyalty-zero"],
    [2, "Minus 7 loyalty", "ms-loyalty-down"],
  ] as const) {
    const icon = abilities.nth(index).getByRole("img", { name: label, exact: true });
    await expect(icon).toBeVisible();
    await expect(icon.locator(`i.ms.${glyph}[aria-hidden="true"]`)).toBeVisible();
  }
  await expect(abilities.nth(1).getByRole("img", { name: "blue mana" })).toBeVisible();
  await expect(rules).not.toContainText(" / ");
});

test("@browser-rules an emblem can show its exact public creation rules before a server upgrade", async ({ page }) => {
  await mount(page, "emblem");
  const viewer = page.getByTestId("card-inspector-expanded");
  await expect(viewer.locator(".emblem-placeholder")).toBeVisible();
  await expect(viewer.getByRole("region", { name: "Oracle text" })).toContainText("Untap your permanents.");
  await expect(viewer.getByRole("region", { name: "Oracle text" })).toContainText("Draw a card.");
  await expect(viewer).not.toContainText("Hidden event text.");
});

test("@browser-rules flip status rotates the shared print independently of tapping", async ({ page }) => {
  await mount(page, "flip");
  const untapped = page.locator('.battlefield-card[data-card-ref="F1"]');
  const tapped = page.locator('.battlefield-card[data-card-ref="F2"]');
  await expect(untapped).toHaveAttribute("data-flipped", "true");
  await expect(tapped).toHaveAttribute("data-flipped", "true");
  await expect(untapped.locator(".battlefield-printed-face")).toHaveCSS("rotate", "180deg");
  await expect(tapped.locator(".battlefield-printed-face")).toHaveCSS("rotate", "270deg");
  const preview = page.getByTestId("artwork-card-face");
  await expect(preview.locator('[data-orientation="upright"]')).toContainText("Copper lookout");
  const inverted = preview.locator('[data-orientation="inverted"]');
  await expect(inverted).toContainText("Indigo lookout");
  await expect(inverted).toHaveCSS("rotate", "180deg");
});
