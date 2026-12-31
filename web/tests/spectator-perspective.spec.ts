import { expect, test, type Locator, type Response } from "@playwright/test";
import { castOffer, clickMove, driveTo, evidence, projectedPacket, startPlaytestPod } from "./support/playtest.ts";
import { completeCastGesture } from "./support/startup.ts";

const basicDeck = { commander: "Yargle and Multani", cards: "99 Swamp" };

async function expectUsableSearch(form: Locator, confirm: Locator) {
  await expect(confirm).toBeInViewport({ ratio: 1 });
  const fields = await form.locator(".contextual-fields").boundingBox();
  const footer = await form.locator("footer").boundingBox();
  expect(fields).not.toBeNull();
  expect(footer).not.toBeNull();
  expect(fields!.y + fields!.height).toBeLessThanOrEqual(footer!.y + 1);
}

async function hoveredCardLabelContrast(card: Locator) {
  return card.locator(":scope > small").first().evaluate((label) => {
    function luminance(color: string) {
      const channels = color.match(/\d+/g)!.slice(0, 3).map((value) => {
        const channel = Number(value) / 255;
        return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
    }
    const foreground = luminance(getComputedStyle(label).color);
    const background = luminance(getComputedStyle(label.parentElement!).backgroundColor);
    return (Math.max(foreground, background) + 0.05) / (Math.min(foreground, background) + 0.05);
  });
}

test("@browser-lifecycle the browser tab icon and its PNG fallback decode", async ({ page }) => {
  await page.goto("/");
  for (const { type, sizes, href } of [
    { type: "image/png", sizes: "32x32", href: "/favicon.png?v=gold-1" },
    { type: "image/svg+xml", sizes: "any", href: "/assets/null-priority-icon.svg" },
  ]) {
    const icon = page.locator(`link[rel="icon"][type="${type}"]`);
    await expect(icon).toHaveCount(1);
    await expect(icon).toHaveAttribute("sizes", sizes);
    await expect(icon).toHaveAttribute("href", href);
    const { ok, mime, width, height } = await page.evaluate(async (url) => {
      const response = await fetch(url);
      const image = new Image();
      image.src = url;
      await image.decode();
      return {
        ok: response.ok,
        mime: response.headers.get("content-type")?.split(";")[0],
        width: image.naturalWidth,
        height: image.naturalHeight,
      };
    }, href);
    expect(ok).toBe(true);
    expect(mime).toBe(type);
    expect(width).toBeGreaterThan(0);
    expect(height).toBe(width);
    if (type === "image/png") expect(width).toBe(32);
  }
});

test("@browser-lifecycle @browser-rules spectators can follow seats while a short private search stays usable", async ({ browser }, info) => {
  test.setTimeout(240_000);
  let roomCreation: Promise<Response> | undefined;
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander: "Mishra, Eminent One", cards: [
      "1 Sol Ring", "1 Dark Ritual", "1 Solemn Simulacrum",
      "4 Swamp (brc) 33", "4 Swamp (m21) 268", "2 Swamp (brc) 33",
      "18 Relentless Rats", "5 Mountain (brc) 35", "11 Relentless Rats",
      "3 Mountain (brc) 36", "49 Relentless Rats",
    ].join("\n") }, basicDeck, basicDeck, basicDeck,
  ], 6710, { width: 1366, height: 650 }, undefined, undefined, async (host) => {
    await host.getByLabel("Table visibility").selectOption("public");
    roomCreation = host.waitForResponse((response) =>
      new URL(response.url()).pathname === "/api/v1/rooms" && response.request().method() === "POST" && response.ok());
  });
  const [host, ...opponents] = pages;
  const spectatorContext = await browser.newContext({ viewport: { width: 1130, height: 720 } });
  try {
    const { invite_code: invite } = await (await roomCreation!).json();
    const spectator = await spectatorContext.newPage();
    let spectatorCommands = 0;
    spectator.on("request", (request) => {
      if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/commands")) spectatorCommands++;
    });
    await spectator.goto("/");
    await spectator.getByTestId("display-name").fill("Table observer");
    await spectator.getByTestId("create-guest").click();
    await spectator.getByTestId("invite-code").fill(invite);
    await spectator.getByTestId("watch-room").click();
    await expect(spectator.getByTestId("watch-mode")).toBeVisible();
    const publicBoards = spectator.locator(".boards-grid > .player-board:visible");
    await expect(publicBoards).toHaveCount(4);
    const overviewSeatWidth = (await spectator.getByTestId("player-A").boundingBox())!.width;
    const views = spectator.getByRole("combobox", { name: "Board view", exact: true });
    await expect(views).toBeVisible();
    await views.selectOption("A");
    await expect(publicBoards).toHaveCount(1);
    const seatA = spectator.getByTestId("player-A");
    await expect(seatA).toBeVisible();
    expect((await seatA.boundingBox())!.width).toBeGreaterThan(overviewSeatWidth * 1.5);

    // Keep the public stack settled until the test drives authorized passes.
    for (const player of pages) {
      const autoPass = player.getByTestId("auto-pass-toggle");
      if (await autoPass.getAttribute("aria-pressed") === "true") await autoPass.click();
      await expect(autoPass).toHaveAttribute("aria-pressed", "false");
    }
    await expect.poll(async () => (await projectedPacket(host)).principal).toBe("pilot:A");
    const land = host.getByTestId("decision-panel").locator('[data-testid^="action-play-land:"]').filter({ hasText: "Swamp" }).first();
    await driveTo(pages, land, info, "Play the opening Swamp");
    await clickMove(host, land);
    for (const name of ["Dark Ritual", "Sol Ring", "Solemn Simulacrum"]) {
      const offer = castOffer(host, name);
      await driveTo(pages, offer, info, `Cast ${name}`);
      await completeCastGesture(host, () => offer.click());
      const row = spectator.getByTestId("stack-panel").locator(".stack-row").filter({ hasText: name }).first();
      await expect(row).toContainText(name);
      if (name === "Solemn Simulacrum") await expect(row.locator(".card-cost-overlay .ms-4")).toBeVisible();
    }
    const optionalSearch = host.getByRole("form", { name: "Search for a basic land?" });
    const search = optionalSearch.getByRole("button", { name: "Search", exact: true });
    await driveTo(pages, search, info, "Resolve the optional entry search");
    const trigger = spectator.getByTestId("stack-panel").locator(".stack-row").filter({ hasText: "Solemn Simulacrum" })
      .filter({ has: spectator.getByText("triggered ability", { exact: true }) });
    await expect(trigger).toBeVisible();
    await expect(trigger.locator(".card-cost-overlay")).toHaveCount(0);

    const beforeReview = await host.locator(".game-shell").getAttribute("data-command-count");
    await optionalSearch.getByRole("button", { name: "Minimize choice" }).click();
    await host.getByTestId("open-table-command-palette").click();
    await host.getByRole("dialog", { name: "Command palette" }).getByRole("button", { name: /^Open current choice/ }).click();
    const restoreChoice = optionalSearch.getByRole("button", { name: "Show choice" });
    await expect(restoreChoice).toBeFocused();
    await host.keyboard.press("Enter");
    await expect(search).toBeVisible();
    await expect(host.locator(".game-shell")).toHaveAttribute("data-command-count", beforeReview!);
    await clickMove(host, search);

    await host.setViewportSize({ width: 900, height: 520 });
    const searchForm = host.getByRole("form", { name: "Choose a basic land" });
    const expanded = host.getByTestId("adaptive-decision").getByRole("dialog");
    if (!(await expanded.isVisible())) await searchForm.getByRole("button", { name: "Expand choice" }).click();
    await expect(expanded).toBeVisible();
    await host.keyboard.press("Control+k");
    await expect(host.getByRole("dialog", { name: "Command palette" })).toHaveCount(0);
    const filter = searchForm.getByRole("searchbox", { name: "Filter cards by name" });
    await filter.fill("Swamp");
    const result = searchForm.getByRole("button", { name: /^Swamp, Copy \d+ of \d+, (BRC #33|M21 #268)$/ }).first();
    const resultLabel = (await result.getAttribute("aria-label"))!;
    await result.focus();
    const preview = searchForm.locator(".card-choice-preview");
    await evidence(host, info, "short-laptop-search");
    await expect(preview).toBeVisible();
    await expect(preview).toContainText(resultLabel.split(", ").at(-1)!);
    await result.click();
    await expect.poll(() => hoveredCardLabelContrast(result)).toBeGreaterThanOrEqual(4.5);
    const confirm = searchForm.getByRole("button", { name: "Put onto battlefield", exact: true });
    await expectUsableSearch(searchForm, confirm);

    await host.setViewportSize({ width: 390, height: 540 });
    await expect(searchForm.getByRole("button", { name: resultLabel, exact: true })).toHaveAttribute("aria-pressed", "true");
    await preview.scrollIntoViewIfNeeded();
    await expect(preview).toBeInViewport();
    await expectUsableSearch(searchForm, confirm);
    await evidence(host, info, "short-phone-search");

    const privateRef = (await projectedPacket(host)).decision?.ctx.preview_cards?.[0]?.id;
    expect(typeof privateRef).toBe("string");
    const projection = await projectedPacket(spectator);
    expect(projection.principal).toBe("spectator");
    expect(projection.decision).toBeNull();
    expect(JSON.stringify(projection).includes(privateRef)).toBe(false);
    expect(Object.values(projection.state.players as Record<string, { hand?: unknown[]; known_hand?: unknown[]; known_top?: unknown[] }>)
      .every(({ hand, known_hand, known_top }) => !hand?.length && !known_hand?.length && !known_top?.length)).toBe(true);
    for (const peer of opponents) {
      expect(JSON.stringify(await projectedPacket(peer)).includes(privateRef)).toBe(false);
    }
    await expect(spectator.getByTestId("active-turn-label")).toContainText("Seat A");
    await expect(spectator.getByText("Waiting for Seat A to act.")).toBeVisible();
    await expect(spectator.getByTestId("own-hand")).toHaveCount(0);
    await expect(spectator.getByTestId("own-battlefield")).toHaveCount(0);
    await expect(spectator.locator('[data-testid^="action-"]')).toHaveCount(0);
    await expect(spectator.getByRole("form", { name: "Choose a basic land" })).toHaveCount(0);
    await evidence(spectator, info, "spectator-seat-a");
    await spectator.setViewportSize({ width: 620, height: 480 });
    await views.selectOption("C");
    await expect(spectator.getByTestId("player-C")).toBeVisible();
    await expect(seatA).toBeHidden();
    await expect(publicBoards).toHaveCount(1);
    await views.selectOption("A");
    const followedBattlefield = seatA.locator(".battlefield");
    const before = Number(await followedBattlefield.getAttribute("data-permanent-count"));
    await clickMove(host, confirm);
    await expect(followedBattlefield).toHaveAttribute("data-permanent-count", String(before + 1));
    await views.selectOption("");
    await expect(publicBoards).toHaveCount(4);
    expect(await spectator.evaluate(() => document.documentElement.scrollHeight)).toBe(480);
    expect(spectatorCommands).toBe(0);
    expect((await projectedPacket(spectator)).principal).toBe("spectator");
  } finally {
    await Promise.all([...contexts, spectatorContext].map((context) => context.close()));
  }
});
