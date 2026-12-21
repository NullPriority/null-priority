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

test("@interaction-lab current card designations stay compact and follow the active face", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 640 });
  await mount(page, "designations");
  const viewer = page.getByTestId("card-inspector-expanded");
  const facts = viewer.getByRole("list", { name: "Current designations" });
  for (const label of ["Paired with D7", "Chosen number 8", "Chosen faction · Khans", "Monstrous 0", "Goaded by Seat B, Seat D",
    "2 regeneration shields", "Suspected", "Saddled", "Harnessed", "Renowned", "Prepared", "Unearthed"]) {
    await expect(facts.getByText(label, { exact: true })).toBeVisible();
  }
  expect(await facts.evaluate(list => list.scrollWidth <= list.clientWidth)).toBe(true);
  await viewer.getByRole("button", { name: "Westvale Cult Leader" }).press("Enter");
  await expect(facts).toHaveCount(0);
  await viewer.getByRole("button", { name: "Hanweir Militia Captain" }).press("Enter");
  await expect(facts).toContainText("Paired with D7");
});

test("@interaction-lab room and case information uses only authorized fields", async ({ page }) => {
  await mount(page, "doors");
  const facts = page.getByRole("list", { name: "Current designations" });
  await expect(facts.getByText("Unlocked · Study")).toBeVisible();
  await expect(facts.getByText("Locked · Cellar")).toBeVisible();
  await expect(facts.getByText("Solved")).toBeVisible();
  await expect(facts.getByText("Class level 2")).toBeVisible();
  await expect(facts.getByRole("listitem")).toHaveCount(4);
});

test("@interaction-lab a concealed card displays only its explicitly projected foretell price", async ({ page }) => {
  await mount(page, "foretold");
  const viewer = page.getByTestId("card-inspector-expanded");
  const facts = viewer.getByRole("list", { name: "Current designations" });
  await expect(facts.getByRole("listitem")).toHaveCount(1);
  await expect(facts).toContainText("Foretell");
  await expect(facts.getByRole("img", { name: "blue mana" })).toBeVisible();
  await expect(viewer).not.toContainText("Hanweir");
  await mount(page, "face-down");
  await expect(page.getByTestId("card-inspector-expanded").last().getByRole("list",
    { name: "Current designations" })).toHaveCount(0);
});

test("@interaction-lab public disguise facts never read hidden printed markers", async ({ page }) => {
  await mount(page, "masked");
  const facts = page.getByRole("list", { name: "Current designations" });
  for (const value of ["Disguise", "Base 2/2", "Ward", "Attacked last turn"]) await expect(facts).toContainText(value);
  await expect(facts).not.toContainText(/Hidden marker|Chosen number|Chosen faction|Dragons|Hanweir/);
  await mount(page, "stickered");
  await expect(facts).toContainText("Sticker · Flying");
  await expect(facts).toContainText("Saddle payments this turn · 2");
});

test("@interaction-lab face-down order uses only current peers in the same projected zone", async ({ page }) => {
  await mount(page, "ordered");
  const viewers = page.getByTestId("card-inspector-expanded");
  const expected = ["Foretold · 2 of 2", "Foretold · 1 of 2", "Entered face down · 2 of 203", "Cast face down · 1 of 2"];
  for (const [index, label] of expected.entries()) {
    await expect(viewers.nth(index)).toContainText(label);
    await expect(page.locator(".card-tile").nth(index)).toHaveAccessibleDescription(label);
  }
  await expect(viewers.first()).not.toContainText("Known to owner");
  await expect(viewers.last()).not.toContainText("Entered face down");
  await expect(page.locator("main").last()).not.toContainText(/9078|9013|4823|7261|4077/);
});

test("@interaction-lab held draws distinguish deferred reveals without exposing identity", async ({ page }) => {
  await mount(page, "held");
  const viewers = page.getByTestId("card-inspector-expanded");
  await expect(viewers.first()).toContainText("Your draw held during casting · Reveal deferred");
  await expect(viewers.last()).toContainText("Draw held during activation");
  await expect(viewers.last()).not.toContainText(/Your draw|Reveal deferred/);
  await expect(page.locator(".card-tile").first()).toHaveAccessibleDescription("Your draw held during casting · Reveal deferred");
  await expect(viewers.locator("img")).toHaveCount(0);
});

test("@interaction-lab merged printed sides preserve component positions and expire with the live carrier", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 640 });
  await mount(page, "physical");
  const inspector = page.getByTestId("card-inspector-expanded");
  const sheet = inspector.locator(".inspector-printed-sides");
  await sheet.getByText("Merged components · 3").press("Enter");
  const slots = sheet.getByRole("listitem");
  await expect(slots).toHaveCount(3);
  await expect(slots.first()).toHaveText("No printed sides supplied");
  await expect(slots.last()).toContainText("Front and back · Printed text unavailable");
  await slots.nth(1).getByText("Front · Paper front").press("Enter");
  await expect(slots.nth(1)).toContainText("Creature · 2/3");
  await expect(slots.nth(1).getByRole("img", { name: "blue mana" })).toBeVisible();
  await slots.nth(1).getByText("Back · Paper reverse").press("Enter");
  await expect(slots.nth(1)).toContainText("Loyalty 4");
  await expect(slots.nth(1)).toContainText("Draw a card.");
  await expect(sheet).not.toContainText("Never print");
  expect(await sheet.evaluate(row => row.scrollWidth <= row.clientWidth)).toBe(true);
  for (const label of ["Revoked", "Moved", "Reentered", "Concealed"]) {
    await page.getByRole("button", { name: label, exact: true }).click();
    await expect(sheet).toHaveCount(0);
    await expect(inspector).not.toContainText("Paper reverse");
  }
  await page.getByRole("button", { name: "Single", exact: true }).click();
  await sheet.getByText("Printed sides").press("Enter");
  await expect(sheet.getByText("Back · Paper reverse")).toBeVisible();
  await page.getByRole("button", { name: "Switchable", exact: true }).click();
  await expect(sheet).toHaveCount(0);
  await expect(inspector.getByRole("button", { name: "Westvale Cult Leader" })).toBeVisible();
});

test("@interaction-lab commander damage stays with the designated physical instance", async ({ page }) => {
  await mount(page, "commander");
  const facts = page.getByRole("list", { name: "Current designations" });
  await expect(facts).toContainText("Commander damage dealt · Seat B · 5");
  await expect(facts).not.toContainText(/Seat D|· 8|· 9|commander:A:1/);
});
