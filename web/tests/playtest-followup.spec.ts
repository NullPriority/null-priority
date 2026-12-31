import { expect, test } from "@playwright/test";
import { boardCard, castOffer, clickMove, driveTo, evidence, projectedPacket, projectedState, startPlaytestPod } from "./support/playtest.ts";

async function mountFollowupSurface(page: import("@playwright/test").Page, mode: string) {
  await page.goto("/");
  await page.evaluate(async (surface) => {
    const fixture = "/tests/support/playtest-surface.tsx";
    (await import(fixture)).mountPlaytestSurface(surface);
  }, mode);
}

test("@browser-rules a manual land play cancels Pass Turn before the fetch window", async ({ page }) => {
  await mountFollowupSurface(page, "manual-land-pass");
  await page.getByRole("button", { name: "Pass turn", exact: true }).click();
  await expect(page.getByRole("button", { name: "Cancel pass turn", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Play Vista manually", exact: true }).click();
  await expect(page.getByText("Priority held · Pass turn canceled")).toBeVisible();
  await expect(page.getByRole("button", { name: "Cancel pass turn", exact: true })).toHaveCount(0);
  await expect(page.getByLabel("Automatic passes")).toHaveText("0");
});

test("@browser-rules match artwork preloads the whole pack and reuses it across zones and taps", async ({ page }) => {
  await page.clock.install();
  const faces = Array.from({ length: 425 }, (_, index) => ({
    seat: "A", oracle: index.toString(16).padStart(8, "0"), face: 0,
    asset: index.toString(16).padStart(64, "0"),
  }));
  const expected = faces.at(-1)!;
  const replacementAsset = "f".repeat(64);
  const webp = "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA";
  const replacementWebp = "UklGRh4AAABXRUJQVlA4TBEAAAAvAAAAAAfQpEZ0q/+BiOh/AAA=";
  const card = { name: "Preloaded card", type_line: "Creature", artwork_kind: "full_card" };
  const warmed = new Set<string>();
  const checked: Array<{ ref: string; known: string | null }> = [];
  let revision = 1;
  let originalRequests = 0;
  await page.route("**/api/v1/games/*/artwork/status", (route) => route.fulfill({
    json: { active: true, epoch: revision - 1, saved_version: String(revision), approved_seats: ["A"] },
  }));
  await page.route("**/api/v1/games/*/artwork/preload", (route) => route.fulfill({ json: {
    version: String(revision),
    faces: faces.map((face, index) => ({
      ...face, asset: revision === 2 && face === expected ? replacementAsset : face.asset,
      path: `/artwork-cache-fixture/${revision}/${index}`,
    })),
    originals: [],
  } }));
  const replacementPath = `/artwork-cache-fixture/2/${faces.length - 1}`;
  await page.route("**/artwork-cache-fixture/**", (route) => {
    const url = new URL(route.request().url());
    expect(url.searchParams.get("preview_width")).toBe("488");
    warmed.add(url.pathname);
    return route.fulfill({ json: { webp: url.pathname === replacementPath ? replacementWebp : webp, card } });
  });
  await page.route("**/api/v1/games/*/artwork/image?**", (route) => {
    const params = new URL(route.request().url()).searchParams;
    const known = params.get("known");
    checked.push({ ref: params.get("reference")!, known });
    const asset = revision === 2 ? replacementAsset : expected.asset;
    return route.fulfill({ json: known === asset ? { asset, png: null } : {
      asset, webp: revision === 2 ? replacementWebp : webp, card,
    } });
  });
  await page.route("**/api/v1/cards/000001a8/image?**", (route) => { originalRequests++; return route.abort(); });
  await mountFollowupSurface(page, "match-artwork-preload");
  const hand = page.getByTestId("hand-artwork");
  await expect(hand.locator("img")).toHaveAttribute("src", /^data:image\/webp/);
  const hover = page.getByTestId("hover-card-preview");
  const oracle = hover.getByLabel("Oracle text");
  await hand.locator(".card-tile").hover();
  await expect(oracle).toHaveText("Destroy target creature.");
  await expect(oracle).toBeInViewport();
  await expect(hover.locator('img[src^="data:image/webp"]')).toBeVisible();
  await expect(page.getByTestId("artwork-hover-preview")).toHaveCount(0);
  await expect.poll(() => warmed.size).toBe(faces.length);
  await page.getByRole("button", { name: "Move card to stack" }).click();
  await expect(page.getByTestId("stack-artwork").locator("img")).toHaveAttribute("src", /^data:image\/webp/);
  await page.getByRole("button", { name: "Move card to battlefield" }).click();
  const permanent = page.getByTestId("battlefield-artwork").locator("img");
  await expect(permanent).toHaveAttribute("src", /^data:image\/webp/);
  await page.getByTestId("battlefield-artwork").locator(".card-tile").hover();
  await expect(oracle).toBeInViewport();
  await expect(hover.locator('[data-counter-name="charge"]')).toContainText("2");
  await permanent.evaluate((image) => { image.dataset.tapCheck = "same-image"; });
  await page.getByRole("button", { name: "Tap permanent" }).click();
  await expect(permanent).toHaveAttribute("data-tap-check", "same-image");
  await page.getByRole("button", { name: "Move card to graveyard" }).click();
  await expect(page.getByTestId("graveyard-artwork").locator("img")).toHaveAttribute("src", /^data:image\/webp/);
  // The hand and battlefield can share an object reference, but they are
  // separate authorizations. All three reads should reuse the pack pixels.
  // Tapping and moving between public zones need no additional requests.
  expect(checked).toEqual(["A425", "S425", "A425"].map(ref => ({ ref, known: expected.asset })));
  expect(originalRequests).toBe(0);

  revision = 2;
  await page.clock.fastForward(5000);
  await expect(page.getByTestId("graveyard-artwork").locator("img"))
    .toHaveAttribute("src", "data:image/webp;base64," + replacementWebp);
  expect([...warmed].filter((path) => path.startsWith("/artwork-cache-fixture/2/"))).toEqual([replacementPath]);
  expect(originalRequests).toBe(0);
});

test("@browser-rules match artwork reuses a confirmed fallback across public zone changes", async ({ page }) => {
  await page.clock.install();
  let revision = 1;
  const checks: string[] = [];
  const knownAssets: Array<string | null> = [];
  const asset = "a".repeat(64);
  const webp = "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA";
  await page.route("**/api/v1/games/*/artwork/status", (route) => route.fulfill({
    json: { active: true, epoch: revision, saved_version: String(revision), approved_seats: ["A"] },
  }));
  await page.route("**/api/v1/games/*/artwork/preload", (route) => route.fulfill({
    json: { version: String(revision), faces: [], originals: [] },
  }));
  await page.route("**/api/v1/games/*/artwork/image?**", (route) => {
    const params = new URL(route.request().url()).searchParams;
    const known = params.get("known");
    checks.push(params.get("reference")!);
    knownAssets.push(known);
    if (revision === 1) return route.fulfill({ json: { png: null, missing: true } });
    if (revision === 4) return route.fulfill({ json: { png: null } });
    return route.fulfill({ json: known === asset ? { asset, png: null } : {
      webp, asset, card: { name: "Preloaded card", type_line: "Creature", artwork_kind: "full_card" },
    } });
  });
  await page.route("**/api/v1/cards/000001a8/image?**", (route) => {
    expect(new URL(route.request().url()).searchParams.get("preview")).toBe("true");
    return route.fulfill({ contentType: "image/webp", body: Buffer.from(webp, "base64") });
  });
  await mountFollowupSurface(page, "match-artwork-preload");
  const fallback = /\/api\/v1\/cards\/000001a8\/image/;
  await expect(page.getByTestId("hand-artwork").locator("img")).toHaveAttribute("src", fallback);
  expect(checks).toEqual(["A425"]);

  await page.getByRole("button", { name: "Move card to battlefield" }).click();
  const permanent = page.getByTestId("battlefield-artwork").locator("img");
  await expect(permanent).toHaveAttribute("src", fallback);
  expect(checks).toEqual(["A425", "A425"]);
  await page.getByRole("button", { name: "Tap permanent" }).click();
  await page.getByRole("button", { name: "Move card to graveyard" }).click();
  const graveyard = page.getByTestId("graveyard-artwork").locator("img");
  await expect(graveyard).toHaveAttribute("src", fallback);
  expect(checks).toEqual(["A425", "A425"]);

  revision = 2;
  await page.clock.fastForward(5000);
  await expect(graveyard).toHaveAttribute("src", "data:image/webp;base64," + webp);
  expect(checks).toEqual(["A425", "A425", "A425"]);

  await page.getByRole("button", { name: "Move card to revealed hand" }).click();
  const revealed = page.getByTestId("revealed-artwork").locator("img");
  await expect(revealed).toHaveAttribute("src", "data:image/webp;base64," + webp);
  expect(checks).toEqual(["A425", "A425", "A425", "B425"]);

  revision = 3;
  await page.clock.fastForward(5000);
  await expect.poll(() => knownAssets).toEqual([null, null, null, null, asset]);
  await expect(revealed).toHaveAttribute("src", "data:image/webp;base64," + webp);

  revision = 4;
  await page.clock.fastForward(5000);
  await expect.poll(() => knownAssets).toEqual([null, null, null, null, asset, asset]);
  await expect(revealed).toHaveAttribute("src", fallback);
});

test("@browser-rules Pass turn stays selected through Resolve stack and a required choice", async ({ page }) => {
  await mountFollowupSurface(page, "stack-stop");
  await page.getByRole("button", { name: "Pass turn", exact: true }).click();
  const passes = page.getByLabel("Automatic passes");
  const next = page.getByRole("button", { name: "Next window" });
  await expect(passes).toHaveText("1");
  await next.click();
  const actions = page.getByRole("group", { name: "Priority controls" });
  await expect(actions.locator('button[data-testid="action-pass"] + button')).toHaveText("First main");
  await expect(actions.getByRole("button", { name: "Resolve", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Pass turn anyway" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Resolve stack", exact: true }).click();
  await expect(passes).toHaveText("2");
  await expect(page.getByRole("button", { name: "Cancel pass turn" })).toHaveAttribute("aria-pressed", "true");
  await next.click();
  await expect(passes).toHaveText("2");
  await expect(page.getByRole("button", { name: "Cancel pass turn" })).toHaveAttribute("aria-pressed", "true");
  await next.click();
  await expect(passes).toHaveText("3");
});

test("@browser-rules own fetch yields through mana offers and preserves real responses", async ({ page }) => {
  await mountFollowupSurface(page, "fetch-auto-pass");
  const passes = page.getByLabel("Automatic passes");
  await expect(passes).toHaveText("0");
  await page.getByRole("button", { name: "Opponent fetch" }).click();
  await page.getByRole("button", { name: "Remove spell response" }).click();
  await expect(passes).toHaveText("0");
  await mountFollowupSurface(page, "fetch-auto-pass");
  await page.getByRole("button", { name: "Remove spell response" }).click();
  await expect(passes).toHaveText("1");
});

async function routePlaytestCardArt(page: import("@playwright/test").Page) {
  await page.route("**/api/v1/cards/*/image?**", (route) => route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="672" height="936"><rect width="672" height="936" fill="green"/></svg>',
  }));
}

test("@browser-rules search shows readable previews and fits complete cards in the expanded window", async ({ page }) => {
  await routePlaytestCardArt(page);
  await page.setViewportSize({ width: 1420, height: 780 });
  await mountFollowupSurface(page, "search-layout");
  const choice = page.getByTestId("contextual-decision");
  if (await choice.getByRole("button", { name: "Expand choice" }).isVisible()) {
    await choice.getByRole("button", { name: "Expand choice" }).click();
  }
  const dialog = page.getByTestId("adaptive-decision").getByRole("dialog");
  const track = dialog.locator(".card-choice-options");
  for (const viewport of [{ width: 1420, height: 780 }, { width: 445, height: 480 }]) {
    await page.setViewportSize(viewport);
    await expect(track.locator("img").first()).toHaveAttribute("src", /size=normal/);
    await expect.poll(() => track.evaluate((element) => {
      const bounds = element.getBoundingClientRect();
      return [...element.children].every((child) => {
        const card = child.getBoundingClientRect();
        return card.bottom <= bounds.bottom + 1 && card.right <= bounds.right + 1 && card.height > 0;
      });
    })).toBe(true);
    await expect(dialog.getByRole("button", { name: "Find no land" })).toBeInViewport();
  }
});

test("@browser-rules library filters combine, sort by mana value, and keep a selected card", async ({ page }) => {
  await routePlaytestCardArt(page);
  await page.setViewportSize({ width: 1420, height: 900 });
  await mountFollowupSurface(page, "search-layout");
  const choice = page.getByTestId("contextual-decision");
  const expand = choice.getByRole("button", { name: "Expand choice" });
  if (await expand.isVisible()) await expand.click();
  await choice.getByRole("combobox", { name: "Color", exact: true }).selectOption("U");
  await choice.getByRole("combobox", { name: "Card type", exact: true }).selectOption("Instant");
  await choice.getByRole("combobox", { name: "Sort order", exact: true }).selectOption("mana-high");
  const results = choice.getByRole("group", { name: "Search results" }).locator(".card-choice-button");
  await expect(results).toHaveCount(2);
  await expect(results.first()).toHaveAccessibleName(/Blue answer/);
  await results.last().click();
  await expect(results.last()).toHaveAttribute("aria-pressed", "true");
  await choice.getByRole("combobox", { name: "Mana value", exact: true }).selectOption("4");
  await expect(results).toHaveCount(1);
  await expect(choice.getByText("1 selected · choose 0–1", { exact: true })).toBeVisible();
  await choice.getByRole("combobox", { name: "Mana value", exact: true }).selectOption("");
  await expect(results.last()).toHaveAttribute("aria-pressed", "true");
});

test("@browser-rules Wurm tokens stack only with matching abilities and show their keywords", async ({ page }) => {
  await mountFollowupSurface(page, "board");
  const deathtouch = page.locator('[data-card-ref="T1"]');
  const lifelink = page.locator('[data-card-ref="T2"]');
  await expect(deathtouch.locator('[data-ability="deathtouch"]')).toBeVisible();
  await expect(lifelink.locator('[data-ability="lifelink"]')).toBeVisible();
  await expect(page.getByRole("button", { name: "Show all 2 Wurm cards" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Show all 3 Wurm cards" })).toHaveCount(0);
  const details = page.getByTestId("hover-card-preview").getByLabel("Current abilities");
  await deathtouch.hover();
  await expect(details).toHaveText("Deathtouch");
  await lifelink.hover();
  await expect(details).toHaveText("Lifelink");
});

test("@browser-rules lore count appears below battlefield art", async ({ page }) => {
  await mountFollowupSurface(page, "board");
  const saga = page.locator(".battlefield-card").filter({ hasText: "Saga with lore" });
  const badge = saga.locator(".battlefield-lore-badge");
  await expect(badge).toHaveText("2");
  await expect(badge).toHaveAttribute("title", "2 lore counters");
  await expect(saga.locator(".battlefield-card-art")).not.toContainText("Lore");
  const [art, count] = await Promise.all([saga.locator(".battlefield-card-art").boundingBox(), badge.boundingBox()]);
  expect(count!.y).toBeGreaterThanOrEqual(art!.y + art!.height - 1);
});

test("@browser-rules The One Ring shows its burden counters while tapped", async ({ page }) => {
  await mountFollowupSurface(page, "board");
  const ring = page.locator(".battlefield-card").filter({ hasText: "The One Ring" });
  await expect(ring).toHaveClass(/tapped/);
  const burden = ring.locator(".battlefield-burden-badge");
  await expect(burden).toBeVisible();
  await expect(burden).toHaveText(/Burden\s*2/);
  await expect(burden).toHaveAttribute("title", "2 burden counters");
});

test("@browser-rules a committed commander cast releases a canceled Pass turn hold", async ({ page }) => {
  await mountFollowupSurface(page, "commander-hold");
  const passes = page.getByLabel("Automatic passes");
  await expect(passes).toHaveText("1");
  await page.getByRole("button", { name: "Pass turn", exact: true }).click();
  await page.getByRole("button", { name: "Cancel pass turn", exact: true }).click();
  await expect(page.getByText("Priority held · Pass turn canceled")).toBeVisible();
  await page.getByRole("button", { name: "Next window" }).click();
  await expect(passes).toHaveText("1");
  await page.getByRole("button", { name: "Confirm cast receipt" }).click();
  await expect(passes).toHaveText("2");
});

test("@browser-rules private library look shows the card and removes the hover after shuffle", async ({ page }) => {
  const reads: string[] = [];
  page.on("request", (request) => {
    if (request.resourceType() === "image") reads.push(new URL(request.url()).pathname);
  });
  await routePlaytestCardArt(page);
  await mountFollowupSurface(page, "private-library");
  await expect(page.getByRole("group", { name: "Privately viewed library cards" })).toContainText("Privately known land");
  await expect(page.getByRole("button", { name: "Continue", exact: true })).toBeVisible();
  const library = page.getByRole("button", { name: "Library 38" });
  await library.hover();
  const hover = page.getByTestId("zone-peek");
  await expect(hover).toContainText("Privately known land");
  await expect(hover.locator("img")).toHaveAttribute("src", /size=large/);
  await page.getByRole("button", { name: "Shuffle library" }).click();
  await library.hover();
  await expect(hover).toHaveCount(0);
  await expect(library).not.toContainText("Privately known land");
  expect(reads).toContain("/api/v1/cards/01234567/image");
  expect(reads).not.toContain("/api/v1/cards/87654321/image");
});

test("@browser-rules stack spells name their announced targets in plain text", async ({ page }) => {
  await mountFollowupSurface(page, "stack-targets");
  const note = page.getByTestId("stack-announced-targets");
  await expect(note).toContainText("Targets:");
  await expect(note).toContainText("Forest (Seat C’s battlefield, copy 2 of 2)");
  await expect(note).toContainText("Seat B");
  await expect(note.getByRole("button", { name: "Lower spell · Stack #2" })).toBeVisible();
});

for (const payLife of [true, false]) {
  test(`@browser-rules Arid Mesa previews eligible lands and ${payLife ? "pays for untapped" : "accepts tapped"} entry`, async ({ browser }, info) => {
    const decks = [
      { commander: "The First Sliver", cards: "1 Arid Mesa\n1 Steam Vents\n1 Plains\n96 Forest" },
      { commander: "Yargle and Multani", cards: "99 Forest" },
    ];
    const { pages, contexts } = await startPlaytestPod(browser, decks, 1, { width: 1460, height: 900 });
    const [host] = pages;
    try {
      const play = host.getByTestId("own-hand").getByRole("button", { name: "Play Arid Mesa", exact: true });
      await driveTo(pages, play, info, "Offer Arid Mesa from the opening hand");
      if (payLife) {
        await play.hover();
        await host.keyboard.press("Alt");
        const pinned = host.getByRole("complementary", { name: /Pinned card viewer.*Arid Mesa/ });
        await expect(pinned).toBeVisible();
        await host.mouse.move(3, 3);
        await expect(pinned.locator(".inspector-text")).toHaveCSS("user-select", "text");
        await expect(pinned).toContainText("Arid Mesa");
        await host.keyboard.press("Alt");
        await expect(pinned).toHaveCount(0);
      }
      await clickMove(host, play);
      const mesa = boardCard(host, "Arid Mesa").first();
      await mesa.click();
      const review = host.getByTestId("submit-choice");
      if (await review.isVisible()) await clickMove(host, review);
      const selection = host.getByTestId("contextual-decision");
      await driveTo(pages, selection.getByRole("button", { name: "Steam Vents", exact: true }), info, "Resolve Arid Mesa");
      const plains = selection.getByRole("button", { name: "Plains", exact: true });
      const steamVents = selection.getByRole("button", { name: "Steam Vents", exact: true });
      await expect(selection.getByRole("button", { name: "Forest", exact: true })).toHaveCount(0);
      if (payLife) {
        const filter = selection.getByRole("searchbox", { name: "Filter cards by name" });
        await filter.fill("No eligible card with this name");
        await filter.press("Enter");
        await expect(selection).toContainText("No eligible cards match this search.");
        await filter.fill("steam");
        await expect(plains).toHaveCount(0);
        await steamVents.click();
        const expanded = host.getByTestId("adaptive-decision").getByRole("dialog");
        if (!(await expanded.isVisible())) {
          await selection.getByRole("button", { name: "Expand choice", exact: true }).click();
        }
        await expect(expanded).toBeVisible();
        await expect(expanded.getByRole("button", { name: "Steam Vents", exact: true })).toHaveAttribute("aria-pressed", "true");
        await expanded.getByRole("button", { name: "Return to table", exact: true }).click();
        await expect(steamVents).toHaveAttribute("aria-pressed", "true");
        await expect(filter).toHaveValue("steam");
        await filter.fill("");
      }
      await plains.click();
      await expect(selection.getByRole("button", { name: /pay 2 life/i })).toHaveCount(0);
      await steamVents.click();
      await expect(selection.getByTestId("card-inspector")).toContainText(/Island Mountain/);
      await selection.getByTestId("submit-choice").click();
      await expect(selection.getByRole("heading", { name: "How should Steam Vents enter?" })).toBeVisible();
      await selection.getByRole("button", { name: "Choose another land" }).click();
      await plains.click();
      await expect(selection.getByRole("button", { name: /pay 2 life/i })).toHaveCount(0);
      await steamVents.click();
      await selection.getByTestId("submit-choice").click();
      await clickMove(host, selection.getByRole("button", {
        name: payLife ? "Pay 2 life · Enter untapped" : "Enter tapped", exact: true,
      }));
      await expect.poll(async () => {
        const state = await projectedState(host);
        return { life: state.players.A.life, tapped: state.players.A.bf.find((card: { n: string }) => card.n === "Steam Vents")?.tap ?? 0 };
      }).toEqual(payLife ? { life: 37, tapped: 0 } : { life: 39, tapped: 1 });
      const activity = host.getByTestId("activity-panel");
      await expect(activity).toContainText("Arid Mesa");
      await activity.getByRole("button", { name: "Arid Mesa", exact: true }).first().hover();
      await expect(host.getByRole("region", { name: "Card viewer", exact: true })).toContainText("Arid Mesa");
    } finally {
      await Promise.all(contexts.map((context) => context.close()));
    }
  });
}

test("@browser-rules a recorded stack loop waits for an opponent and stops on their response", async ({ browser }, info) => {
  test.setTimeout(100_000);
  const decks = [
    { commander: "The First Sliver", cards: "1 Shuko\n1 Llanowar Elves\n97 Forest" },
    { commander: "Yargle and Multani", cards: "1 Nature's Claim\n98 Forest" },
  ];
  const { pages, contexts } = await startPlaytestPod(browser, decks, 2064, { width: 1460, height: 900 });
  const [host, opponent] = pages;
  for (const page of pages) page.setDefaultTimeout(12_000);
  try {
    const forest = (page: typeof host) => page.getByTestId("own-hand").getByRole("button", { name: "Play Forest", exact: true }).first();
    const elves = castOffer(host, "Llanowar Elves");
    await driveTo(pages, forest(host), info, "Play the first Forest");
    await clickMove(host, forest(host));
    await driveTo(pages, elves, info, "Cast Llanowar Elves");
    await clickMove(host, elves);
    await driveTo(pages, forest(opponent), info, "Give the opponent a Forest");
    await clickMove(opponent, forest(opponent));
    await driveTo(pages, forest(host), info, "Play the second Forest");
    await clickMove(host, forest(host));
    const shuko = castOffer(host, "Shuko");
    await driveTo(pages, shuko, info, "Cast Shuko");
    await clickMove(host, shuko);

    const equip = host.getByTestId("decision-panel").locator('[data-testid^="action-activate:"]').filter({ hasText: /equip/i }).first();
    const attachmentGroup = host.getByRole("group", { name: "Attached to Llanowar Elves", exact: true });
    const visibleAttachment = attachmentGroup.locator(".card-tile");
    async function useEquip() {
      await equip.click();
      await host.getByRole("button", { name: /Select Llanowar Elves/ }).first().click();
      await clickMove(host, host.getByTestId("submit-choice"));
    }

    await driveTo(pages, equip, info, "Offer Shuko equip");
    await useEquip();
    await driveTo(pages, equip, info, "Finish the initial equip");
    await expect(visibleAttachment).toBeVisible();
    await visibleAttachment.hover();
    await expect(host.getByRole("region", { name: "Card viewer", exact: true })).toContainText("Shuko");
    const parentRect = (await boardCard(host, "Llanowar Elves").first().boundingBox())!;
    const attachedRect = (await visibleAttachment.boundingBox())!;
    expect(attachedRect.x).toBeGreaterThanOrEqual(parentRect.x + parentRect.width);
    expect(attachedRect.y).toBeLessThan(parentRect.y + parentRect.height);
    await expect(host.locator(".has-attached-cards .attachment-connector")).toBeVisible();
    await visibleAttachment.focus();
    await expect(visibleAttachment).toBeFocused();
    await expect(host.getByRole("region", { name: "Card viewer", exact: true })).toContainText("Shuko");
    await evidence(host, info, "equipment-beside-creature");

    const loop = host.locator(".loop-controls");
    await loop.locator("summary").click();
    await loop.getByRole("button", { name: "Record loop" }).click();
    await useEquip();
    const ownPass = host.getByTestId("action-pass");
    await clickMove(host, ownPass);
    const response = castOffer(opponent, "Nature's Claim");
    await expect(response).toBeVisible();
    await clickMove(opponent, opponent.getByTestId("action-pass"));
    await driveTo(pages, loop.locator("summary").filter({ hasText: "Ready" }), info, "Return to the original priority window");
    await loop.locator("summary").click();
    await loop.getByRole("spinbutton").fill("2");
    await loop.getByRole("button", { name: "Repeat recorded loop" }).click();
    await expect(response).toBeVisible();
    await expect(loop.getByRole("status")).toContainText("Waiting for priority to return");
    // Shuko is the only artifact or enchantment. The cast submits the
    // engine's single legal target without a second confirmation.
    await clickMove(opponent, response);
    await expect(opponent.getByRole("button", { name: /Select Shuko/ })).toHaveCount(0);
    await expect(loop.getByText("Loop stopped because another action or decision changed the sequence.")).toBeVisible();
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});

test("@browser-rules trigger cards reorder by resolution and graveyard cards fill a second row", async ({ page }, info) => {
  await page.setViewportSize({ width: 1460, height: 900 });
  const mount = async (mode: string) => {
    await page.goto("/");
    await page.evaluate(async (mode) => {
      const path = "/tests/support/playtest-surface.tsx";
      (await import(path)).mountPlaytestSurface(mode);
    }, mode);
  };

  await page.route(/\/api\/v1\/cards\/(?:first|second)\/image\?/, (route) => route.fulfill({
    contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="63" height="88"/>',
  }));
  await mount("trigger");
  const rows = page.locator(".trigger-order-cards > li");
  await expect(rows.first()).toContainText("Resolves first");
  await expect(rows.first()).toContainText("Create a token");
  await expect(rows.last()).toContainText("Resolves last");
  await expect(rows.first().locator(".trigger-order-position")).toContainText("1");
  const firstArt = rows.first().locator(".trigger-order-position img");
  await expect(firstArt).toHaveAttribute("src", /\/cards\/second\/image\?size=small/);
  await expect(firstArt).toBeVisible();
  await rows.last().getByRole("button", { name: "Move trigger 2 earlier in resolution" }).click();
  await expect(rows.first()).toContainText("Draw a card");
  await page.getByTestId("submit-choice").click();
  await expect(page.locator("body")).toHaveAttribute("data-submitted-order", JSON.stringify(["S2", "S1"]));
  await evidence(page, info, "trigger-order");

  await mount("combat");
  await expect(page.getByRole("list", { name: "Combat steps" }).locator('[aria-current="step"]')).toHaveText("First-strike damage");

  await mount("graveyard");
  const graveyard = page.getByRole("group", { name: "Graveyard", exact: true });
  const tiles = graveyard.locator(".zone-card-grid > .card-tile");
  await expect.poll(() => tiles.evaluateAll((cards) => new Set(cards.map((card) => card.getBoundingClientRect().top)).size)).toBeGreaterThan(1);
  const refs = await tiles.evaluateAll((cards) => cards.map((card) => card.getAttribute("data-card-ref")));
  expect(refs.every((ref) => /^card-\d+$/.test(ref ?? ""))).toBe(true);
  const positions = refs.map((ref) => Number(ref!.slice("card-".length)));
  const direction = positions[1] - positions[0];
  expect(Math.abs(direction)).toBe(1);
  const next = graveyard.getByRole("button", { name: "Next Graveyard page" });
  await expect(next).toBeEnabled();
  await next.click();
  await expect(tiles.first()).toHaveAttribute("data-card-ref", "card-" + String(positions.at(-1)! + direction));
  await graveyard.getByRole("button", { name: "Previous Graveyard page" }).click();
  await expect(tiles.first()).toHaveAttribute("data-card-ref", refs[0]!);
  await evidence(page, info, "graveyard-two-rows");

  await mount("board");
  const lands = page.getByRole("group", { name: "Lands", exact: true });
  await expect(lands.getByRole("button", { name: "Show all 2 Forest cards" })).toBeVisible();
  await expect(lands.locator(".battlefield-land-grid")).toHaveCSS("overflow-y", "auto");
  await expect(lands.getByRole("button", { name: "Inspect Snow-Covered Forest", exact: true })).toBeVisible();
  await expect(lands.getByRole("button", { name: "Next Lands page" })).toHaveCount(0);

  await mount("bulk");
  await page.getByRole("button", { name: "Assign all available attackers to Seat A, 40 life" }).click();
  await expect(page.getByText("4 of 30004 attackers unassigned")).toBeVisible();
  await page.getByTestId("submit-choice").click();
  await expect(page.locator("body")).toHaveAttribute("data-assigned", "30000");

  await mount("priority");
  await page.getByText("Priority stops", { exact: true }).click();
  const skip = page.getByRole("checkbox", { name: /Skip unchanged this game.*Emry/ });
  const advance = page.getByRole("button", { name: "Next priority window" });
  const passes = page.getByLabel("Automatic passes");
  await expect(passes).toHaveText("0");
  await skip.check();
  await expect(passes).toHaveText("1");
  await advance.click();
  await expect(passes).toHaveText("2");
  await advance.click();
  await expect(skip).not.toBeChecked();
  await expect(passes).toHaveText("2");
});


test("@browser-rules entry designation starts with deck types and searches the full catalog", async ({ page }) => {
  await page.goto("/");
  await page.evaluate(async () => {
    const path = "/tests/support/playtest-surface.tsx";
    (await import(path)).mountPlaytestSurface("entry-type");
  });
  const choice = page.getByTestId("contextual-decision");
  await expect(choice.getByRole("radio", { name: "Elf", exact: true })).toBeVisible();
  await expect(choice.getByRole("radio", { name: "Brushwagg", exact: true })).toHaveCount(0);
  await expect(choice).not.toContainText("A87");
  await choice.getByRole("searchbox", { name: "Search all creature types" }).fill("brush");
  await choice.getByRole("radio", { name: "Brushwagg", exact: true }).check();
  await choice.getByTestId("submit-choice").click();
  await expect(page.locator("body")).toHaveAttribute("data-chosen-type", "A87:brushwagg");
});


test("@browser-rules Polluted Delta offers private hover and focus previews with reachable short-window controls", async ({ browser }, info) => {
  const decks = [
    { commander: "The First Sliver", cards: "1 Polluted Delta\n1 Watery Grave\n1 Island\n96 Forest" },
    { commander: "Yargle and Multani", cards: "99 Forest" },
  ];
  const { pages, contexts } = await startPlaytestPod(browser, decks, 1, { width: 1460, height: 900 });
  const [owner, peer] = pages;
  try {
    const play = owner.getByTestId("own-hand").getByRole("button", { name: "Play Polluted Delta", exact: true });
    await driveTo(pages, play, info, "Offer Polluted Delta");
    await clickMove(owner, play);
    await boardCard(owner, "Polluted Delta").first().click();
    const review = owner.getByTestId("submit-choice");
    if (await review.isVisible()) await clickMove(owner, review);
    const selection = owner.getByTestId("contextual-decision");
    const island = selection.getByRole("button", { name: /^Island(?: |$)/ });
    const grave = selection.getByRole("button", { name: /^Watery Grave(?: |$)/ });
    await driveTo(pages, grave, info, "Resolve the actual Polluted Delta activation");
    const pending = await projectedPacket(owner);
    expect(pending.decision.kind).toBe("search.fetch");
    const eligible = pending.decision.ctx.preview_cards as { id: string; n: string }[];
    expect(eligible.map((card) => card.n).sort()).toEqual(["Island", "Watery Grave"]);
    const foreign = await projectedPacket(peer);
    expect(foreign.decision).toBeNull();
    for (const card of eligible) expect(JSON.stringify(foreign)).not.toContain(JSON.stringify(card.id));
    expect(JSON.stringify(foreign)).not.toContain("Watery Grave");
    await expect(peer.getByTestId("contextual-decision")).toHaveCount(0);

    const viewer = selection.getByRole("region", { name: "Card preview", exact: true });
    await grave.hover();
    await expect(viewer.locator(".inspector-heading strong").filter({ hasText: /^Watery Grave$/ }).first()).toBeVisible();
    await island.focus();
    await expect(island).toBeFocused();
    await expect(viewer.locator(".inspector-heading strong").filter({ hasText: /^Island$/ }).first()).toBeVisible();
    await expect(peer.getByRole("region", { name: "Card viewer", exact: true })).not.toContainText("Watery Grave");

    const noLand = selection.getByRole("button", { name: "Find no land", exact: true });
    const expand = selection.getByRole("button", { name: /^(Expand choice|Return to table)$/ });
    for (const viewport of [{ width: 740, height: 432 }, { width: 420, height: 440 }]) {
      await owner.setViewportSize(viewport);
      // Search results scroll inside the picker while its footer remains usable.
      await island.scrollIntoViewIfNeeded();
      for (const control of [noLand, expand, island]) {
        await expect(control).toBeInViewport();
        await expect.poll(() => control.evaluate((el) => {
          const box = el.getBoundingClientRect();
          return el.contains(document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2));
        })).toBe(true);
      }
    }
    const opened = owner.getByTestId("adaptive-decision").getByRole("dialog");
    if (!(await opened.isVisible())) await expand.click();
    await expect(opened).toBeVisible();
    await owner.keyboard.press("Escape");
    await expect(opened).toHaveCount(0);
    await expect(noLand).toBeInViewport();
    await island.focus();
    await island.press("Space");
    await expect(island).toHaveAttribute("aria-pressed", "true");
    const chosen = owner.waitForResponse((response) => response.request().method() === "POST" &&
      response.url().endsWith("/commands") && response.request().postDataJSON().action_id === "choose");
    await selection.getByTestId("submit-choice").press("Enter");
    const response = await chosen;
    const islandRef = eligible.find((card) => card.n === "Island")!.id;
    expect(response.request().postDataJSON().choices.search_card).toBe(islandRef);
    expect((await response.json()).receipt.code).toBe("accepted");
    await expect.poll(async () => (await projectedState(owner)).players.A.bf.some((card: { id: string }) => card.id === islandRef)).toBe(true);
    // The desktop viewer is hidden by the phone layout while the choice is active.
    const finished = await projectedPacket(owner);
    expect(finished.decision?.kind).not.toBe("search.fetch");
    expect(JSON.stringify(finished.state.players)).not.toContain("Watery Grave");
    await owner.setViewportSize({ width: 1460, height: 900 });
    await expect(viewer).toHaveCount(0);
    const tableViewer = owner.getByRole("region", { name: "Card viewer", exact: true });
    await expect(tableViewer).toBeVisible();
    await expect(tableViewer).not.toContainText("Watery Grave");
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
