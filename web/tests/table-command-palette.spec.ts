import { expect, test, type Response } from "@playwright/test";
import { castOffer, clickMove, driveTo, evidence, projectedPacket, startPlaytestPod } from "./support/playtest.ts";

test("@browser-rules the command palette opens real choices and respects projection scope", async ({ browser }, info) => {
  test.setTimeout(240_000);
  const commander = "Yargle and Multani";
  let roomCreation: Promise<Response> | undefined;
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander, cards: "1 Duress\n98 Swamp" }, { commander, cards: "99 Swamp" },
  ], 6710, { width: 1366, height: 650 }, undefined, undefined, async (host) => {
    await host.getByLabel("Table visibility").selectOption("public");
    roomCreation = host.waitForResponse((response) =>
      new URL(response.url()).pathname === "/api/v1/rooms" && response.request().method() === "POST" && response.ok());
  });
  const [host] = pages;
  const observerContext = await browser.newContext({ viewport: { width: 390, height: 540 } });
  try {
    for (const seat of pages) {
      const autoPass = seat.getByTestId("auto-pass-toggle");
      if (await autoPass.getAttribute("aria-pressed") === "true") await autoPass.click();
      await expect(autoPass).toHaveAttribute("aria-pressed", "false");
    }
    const land = host.getByTestId("decision-panel").locator('[data-testid^="action-play-land:"]').first();
    await driveTo(pages, land, info, "Reach the opening land offer");
    await clickMove(host, land);
    const duress = castOffer(host, "Duress");
    await driveTo(pages, duress, info, "Offer Duress to the actual priority holder");

    const { invite_code: invite } = await (await roomCreation!).json();
    const observer = await observerContext.newPage();
    let observerCommands = 0;
    observer.on("request", (request) => {
      if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/commands")) observerCommands++;
    });
    await observer.goto("/");
    await observer.getByTestId("display-name").fill("Palette observer");
    await observer.getByTestId("create-guest").click();
    await observer.getByTestId("invite-code").fill(invite);
    await observer.getByTestId("watch-room").click();
    await expect(observer.getByTestId("watch-mode")).toBeVisible();

    const observerLaunch = observer.getByTestId("open-table-command-palette");
    const observerPalette = observer.getByRole("dialog", { name: "Command palette" });
    const observerSearch = observerPalette.getByRole("searchbox", { name: "Search actions, cards and panels" });
    await expect(observerLaunch).toBeInViewport({ ratio: 1 });
    await observerLaunch.click();
    await expect(observerSearch).toBeFocused();
    await expect(observerSearch).toBeInViewport({ ratio: 1 });
    await observerSearch.fill("Duress");
    await expect(observerPalette).toContainText("No matching commands.");
    await expect(observerPalette.getByRole("group", { name: "Actions" })).toHaveCount(0);
    await observerSearch.fill("game log");
    const openLog = observerPalette.getByRole("button", { name: "Open game log" });
    await expect(openLog).toBeInViewport({ ratio: 1 });
    await evidence(observer, info, "mobile-public-command-palette");
    await openLog.click();
    await expect(observer.getByTestId("public-game-log")).toBeVisible();
    await observer.keyboard.press("Control+k");
    await expect(observerPalette).toHaveCount(0);
    await observer.keyboard.press("Escape");
    await expect(observer.getByTestId("public-game-log")).toHaveCount(0);
    await observerLaunch.click();
    await observerSearch.fill(commander);
    await observerPalette.getByRole("button", { name: `Inspect ${commander}`, exact: true }).first().click();
    await expect(observer.getByRole("dialog", { name: `Card viewer: ${commander}` })).toBeVisible();
    await observer.keyboard.press("Escape");
    expect((await projectedPacket(observer)).principal).toBe("spectator");
    expect(observerCommands).toBe(0);

    let hostCommands = 0;
    host.on("request", (request) => {
      if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/commands")) hostCommands++;
    });
    const launch = host.getByTestId("open-table-command-palette");
    const palette = host.getByRole("dialog", { name: "Command palette" });
    const search = palette.getByRole("searchbox", { name: "Search actions, cards and panels" });
    const cast = palette.getByRole("group", { name: "Actions" }).getByRole("button", { name: /^Cast Duress/ });
    await host.getByRole("slider", { name: "Table card size" }).first().focus();
    await host.keyboard.press("Control+k");
    await expect(palette).toHaveCount(0);
    await launch.focus();
    await host.keyboard.press("Control+k");
    await expect(search).toBeFocused();
    await search.fill("cast Duress");
    await expect(cast).toBeVisible();

    const shell = host.locator(".game-shell");
    const gameId = (await shell.getAttribute("data-game-id"))!;
    const stop = await host.evaluate(async (id) => {
      const module = "/src/api.ts";
      const { api } = await import(module);
      return (await api.stop(id, "Pause palette test")).game.status;
    }, gameId);
    expect(stop).toBe("paused");
    await expect(shell).toHaveAttribute("data-lifecycle-status", "paused");
    await expect(palette).toBeVisible();
    await expect(cast).toHaveCount(0);
    await expect(palette).toContainText("No matching commands.");
    expect(hostCommands).toBe(0);
    await host.keyboard.press("Escape");
    await expect(palette).toHaveCount(0);
    await expect(launch).toBeFocused();

    const resume = await host.evaluate(async (id) => {
      const module = "/src/api.ts";
      const { api } = await import(module);
      return (await api.resume(id)).game.status;
    }, gameId);
    expect(resume).toBe("active");
    await expect(shell).toHaveAttribute("data-lifecycle-status", "active");
    await driveTo(pages, duress, info, "Resume the same legal Duress offer");
    await host.getByTestId("auto-mana-toggle").click();
    await expect(host.getByTestId("auto-mana-toggle")).toHaveAttribute("aria-pressed", "false");
    const beforeDraft = hostCommands;
    await host.keyboard.press("Control+k");
    await expect(search).toBeFocused();
    await search.fill("cast Duress");
    await search.press("ArrowDown");
    await expect(cast).toBeFocused();
    await host.keyboard.press("Enter");

    await expect(palette).toHaveCount(0);
    const draft = host.getByTestId("public-action-draft");
    await expect(draft).toContainText("Duress");
    await expect.poll(() => draft.evaluate((form) => form.contains(document.activeElement))).toBe(true);
    const submit = draft.getByTestId("submit-choice");
    await expect(submit).toBeDisabled();
    expect(hostCommands).toBe(beforeDraft);
    const target = host.getByRole("button", { name: /^Select Seat B,/ });
    await target.focus();
    await host.keyboard.press("Enter");
    await expect(draft).toContainText("1 / 1 · Seat B");
    await clickMove(host, submit);
    expect(hostCommands).toBe(beforeDraft + 1);
    await expect(observer.getByTestId("stack-panel")).toContainText("Duress");
    await observerLaunch.click();
    await observerSearch.fill("Duress");
    await expect(observerPalette.getByRole("button", { name: "Inspect Duress", exact: true })).toBeVisible();
    await expect(observerPalette.getByRole("group", { name: "Actions" })).toHaveCount(0);
    expect(observerCommands).toBe(0);
  } finally {
    await Promise.all([...contexts, observerContext].map((context) => context.close()));
  }
});
