import { expect, test, type Page } from "@playwright/test";
import decks from "../src/localAiDecks.json" with { type: "json" };
import { clickMove, projectedPacket } from "./support/playtest";
import { viewRevision } from "./support/progress";
import { openGameMenu } from "./support/startup";

async function capture(page: Page, name: string) {
  const dir = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (dir) await page.screenshot({ path: dir + "/local-ai-" + name + ".png", animations: "disabled",
    fullPage: (page.viewportSize()?.width ?? 1280) > 700, mask: [page.locator(".invite-chip")], maskColor: "#0b1f25" });
}

test("@browser-lifecycle Local AI difficulty supports the keyboard and all five pointer stops", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto("/tabletop#/local-ai");
  const slider = page.getByRole("slider", { name: "AI difficulty" });
  await expect(slider).toHaveValue("4");
  await expect(slider).toHaveAttribute("aria-valuetext", "4 of 5 · Strategist");
  await expect(slider).toHaveAccessibleDescription(/counterattacks/);
  await expect(page.getByTestId("local-ai-start")).toBeInViewport({ ratio: 1 });
  await capture(page, "strategist");
  await slider.press("Home");
  await expect(slider).toHaveAttribute("aria-valuetext", "1 of 5 · Learner");
  await slider.press("ArrowRight");
  await expect(slider).toHaveAttribute("aria-valuetext", "2 of 5 · Standard");
  await slider.press("End");
  await expect(slider).toHaveAttribute("aria-valuetext", "5 of 5 · Navigator");
  await expect(slider).toHaveAccessibleDescription(/Preview.*public board/);
  await slider.press("ArrowLeft");
  await expect(slider).toHaveValue("4");
  await slider.press("ArrowLeft");
  await expect(slider).toHaveAttribute("aria-valuetext", "3 of 5 · Tactical");
  await page.getByRole("button", {name: "Watch 4 AI"}).click();
  await expect(page.getByRole("heading", { name: /Observer table/ })).toBeVisible();
  await expect(slider).toHaveValue("3");
  await expect(page.getByTestId("local-ai-start")).toBeInViewport({ ratio: 1 });
  await capture(page, "watch-tactical");
  for (const width of [1280, 960, 390, 320]) {
    await page.setViewportSize({ width, height: 720 });
    await expect(slider).toBeInViewport({ ratio: 1 });
    await slider.scrollIntoViewIfNeeded();
    const track = (await slider.boundingBox())!;
    for (const index of [0, 3, 1, 2, 4]) {
      await slider.click({ position: { x: (index + .5) * track.width / 5, y: track.height * .82 } });
      await expect(slider).toHaveValue(String(index + 1));
    }
    const labels = await slider.evaluate(node => [...node.parentElement!.querySelectorAll(":scope > span")].map(stop => {
      const range = new Range();
      range.selectNodeContents(stop.lastChild!);
      const { left, right } = range.getBoundingClientRect();
      return { left, right };
    }));
    expect(labels).toHaveLength(5);
    expect(labels.every((r, i) => r.left >= 0 && r.right <= width && (!i || r.left > labels[i - 1].right))).toBe(true);
    const preview = page.locator("p").filter({ hasText: /Preview.*public board/ });
    const info = (await preview.boundingBox())!;
    const start = (await page.getByTestId("local-ai-start").boundingBox())!;
    expect(info.y + info.height).toBeLessThan(start.y);
    await expect(page.getByTestId("local-ai-start")).toBeInViewport({ ratio: 1 });
    await capture(page, "navigator-watch-" + width);
  }
});

test("@browser-lifecycle Local AI responds to a tap on a difficulty name on a phone", async ({ browser }) => {
  const page = await browser.newPage({ hasTouch: true, viewport: { width: 390, height: 844 } });
  try {
    await page.goto("/tabletop#/local-ai");
    const slider = page.getByRole("slider", { name: "AI difficulty" });
    await expect(slider).toHaveValue("4");
    const track = (await slider.boundingBox())!;
    // Tap the label below the second dial.
    await slider.tap({ position: { x: track.width * 3 / 10, y: track.height - 5 } });
    await expect(slider).toHaveValue("2");
    await expect(slider).toHaveAccessibleDescription(/combat trades/);
    await slider.tap({ position: { x: track.width * 9 / 10, y: track.height - 5 } });
    await expect(slider).toHaveAttribute("aria-valuetext", "5 of 5 · Navigator");
    await expect(page.getByTestId("local-ai-start")).toBeInViewport({ ratio: 1 });
  } finally {
    await page.close();
  }
});

test("@browser-lifecycle Navigator link selects the preview and leaves custom seat defaults intact", async ({ page }) => {
  await page.route("**/api/v1/cards/*/image**", route => route.abort());
  await page.goto("/#/local-ai/navigator");
  const slider = page.getByRole("slider", { name: "AI difficulty" });
  await expect(slider).toHaveAttribute("aria-valuetext", "5 of 5 · Navigator");
  await expect(slider).toHaveAccessibleDescription(/Preview.*combat.*public board/);
  await expect(page.getByLabel("Guest name", { exact: true })).toHaveValue("");
  await expect(page.getByRole("button", { name: "Start duel" })).toBeDisabled();
  await page.getByLabel("Guest name", { exact: true }).fill("Guest pilot");
  await expect(page.getByRole("button", { name: "Start duel" })).toBeEnabled();
  await capture(page, "navigator-link");
  for (const mode of ["Watch 4 AI", "You + 3 AI", "1v1 duel"]) {
    await page.getByRole("button", { name: mode }).click();
    await expect(slider).toHaveValue("5");
  }
  await page.getByRole("button", { name: "Open custom table" }).click();
  const form = page.locator("details").filter({ has: page.getByText("Add Local AI", { exact: true }) });
  await form.locator("summary").first().click();
  await expect(form.getByLabel("AI seat")).toHaveValue("B");
  await expect(slider).toHaveValue("4");
  await slider.press("End");
  await expect(slider).toHaveValue("5");
  await form.getByLabel("AI seat").selectOption("A");
  await expect(slider).toHaveValue("4");
  await form.getByLabel("AI seat").selectOption("B");
  await expect(slider).toHaveValue("5");
  await expect(page.getByTestId("room-action-bar")).toHaveCSS("position", "static");
  await capture(page, "navigator-seat");
  await page.setViewportSize({ width: 390, height: 844 });
  await slider.evaluate(node => node.scrollIntoView({ block: "center" }));
  const track = (await slider.boundingBox())!;
  await slider.click({ position: { x: track.width * .7, y: track.height - 4 } });
  await expect(slider).toHaveValue("4");
  await slider.click({ position: { x: track.width * .9, y: track.height - 4 } });
  await expect(slider).toHaveValue("5");
  await capture(page, "navigator-seat-mobile");
  await form.getByLabel("AI deck source").selectOption("text");
  await form.getByLabel("Deck name", { exact: true }).fill("Navigator test list");
  await form.getByLabel("AI deck list").fill("Commander:\n1 Yargle and Multani\n\nMainboard:\n99 Swamp");
  const assignment = page.waitForResponse(/\/local-ai-seats\/B$/);
  await form.getByRole("button", { name: "Add Local AI player" }).click();
  const response = await assignment;
  expect(response.status()).toBe(200);
  expect(response.request().postDataJSON().difficulty).toBe(5);
  await expect(page.getByTestId("seat-B")).toContainText("Level 5 · Navigator");
  await page.reload();
  await expect(page.getByTestId("seat-B")).toContainText("Level 5 · Navigator");
});

test("@browser-lifecycle Local AI offers a guest duel and accepts a pasted list in a custom table", async ({ page }) => {
  // The launcher must also work with an offline image cache.
  await page.route("**/api/v1/cards/*/image**", route => route.abort());
  await page.goto("/tabletop#/local-ai");
  await expect(page.getByLabel("Guest name", { exact: true })).toHaveValue("");
  await expect(page.getByRole("button", { name: "Start duel" })).toBeDisabled();
  await page.getByLabel("Guest name", { exact: true }).fill("Guest pilot");
  await expect(page.getByRole("button", { name: "Start duel" })).toBeEnabled();
  for (const width of [320, 390, 1280]) {
    await page.setViewportSize({ width, height: 840 });
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
    await expect(page.getByTestId("local-ai-start")).toBeInViewport({ ratio: 1 });
    await capture(page, String(width));
  }
  await page.getByRole("button").filter({ hasText: decks[1].commander }).click();
  await expect(page.getByLabel("Seat B commander")).toHaveValue(decks[0].cid);
  await page.getByRole("button", { name: "You + 3 AI" }).click();
  await expect(page.getByLabel("Seat D commander")).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 720 });
  await expect(page.getByTestId("local-ai-start")).toBeInViewport({ ratio: 1 });
  await capture(page, "compact");
  await page.getByRole("button", { name: "Watch 4 AI" }).click();
  await expect(page.getByRole("button", { name: "Watch game" })).toBeEnabled();
  await page.getByRole("button", { name: "1v1 duel" }).click();
  await page.getByRole("button", { name: "Open custom table" }).click();
  const form = page.locator("details").filter({ has: page.getByText("Add Local AI", { exact: true }) });
  await form.locator("summary").first().click();
  await expect(form.getByLabel("AI seat")).toHaveValue("B");
  const difficulty = form.getByRole("slider", { name: "AI difficulty" });
  await expect(difficulty).toHaveValue("4");
  await difficulty.press("Home");
  await difficulty.press("ArrowRight");
  await expect(difficulty).toHaveValue("2");
  await capture(page, "custom-level");
  await form.getByLabel("AI deck source").selectOption("text");
  await form.getByLabel("Deck name", { exact: true }).fill("Custom guest list");
  await form.getByLabel("AI deck list").fill("Commander:\n1 Yargle and Multani\n\nMainboard:\n99 Swamp");
  const assigned = page.waitForResponse(/\/local-ai-seats\/B$/);
  await form.getByRole("button", { name: "Add Local AI player" }).click();
  const response = await assigned;
  expect(response.status()).toBe(200);
  expect(response.request().postDataJSON()).not.toHaveProperty("model");
  expect(response.request().postDataJSON().difficulty).toBe(2);
  await expect(page.getByTestId("seat-B")).toContainText("Local AI");
  await expect(page.getByTestId("seat-B")).toContainText("Level 2 · Standard");
  await expect(page.getByTestId("seat-B")).toContainText("Custom guest list");
  await capture(page, "custom");
  await page.getByTestId("remove-seat-B").click();
  await expect(page.getByTestId("seat-B")).not.toContainText("Local AI");
  await form.locator("summary").first().click();
  await form.getByLabel("AI seat").selectOption("A");
  await expect(difficulty).toHaveValue("4");
  await difficulty.press("Home");
  await form.getByRole("button", { name: "Replace my seat with Local AI" }).click();
  await expect(page.getByTestId("watch-mode")).toBeVisible();
  await expect(page.getByTestId("seat-A")).toContainText("Local AI");
  await expect(page.getByTestId("seat-A")).toContainText("Level 1 · Learner");
});

test("@browser-lifecycle Local AI never starts or takes the host seat after a failed observer deck check", async ({ page }) => {
  const submissions: string[] = [];
  await page.route("**/api/v1/rooms/*/local-ai-seats/*", async route => {
    submissions.push(route.request().url().split("/").pop()!);
    await route.fulfill({ status: 409, json: { detail: "Deck check failed on purpose" } });
  });
  const starts: string[] = [];
  page.on("request", request => { if (request.url().endsWith("/start")) starts.push(request.method()); });
  await page.goto("/#/local-ai");
  await page.getByLabel("Guest name", { exact: true }).fill("Observer");
  await page.getByRole("button", { name: "Watch 4 AI" }).click();
  const left = page.waitForResponse(response => response.url().endsWith("/membership") && response.request().method() === "DELETE");
  await page.getByTestId("local-ai-start").click();
  await expect(page.getByRole("alert")).toContainText("Deck check failed on purpose");
  expect((await left).ok()).toBe(true);
  expect(submissions.sort()).toEqual(["B", "C", "D"]);
  expect(starts).toEqual([]);
  await expect(page.getByTestId("local-ai-start")).toBeEnabled();
});

test("@browser-lifecycle cancelling Local AI setup keeps the guest and discards late seat responses", async ({ page }) => {
  let release!: () => void;
  const checked = new Promise<void>(resolve => { release = resolve; });
  const requests: string[] = [];
  page.on("request", request => {
    if (request.method() === "POST") requests.push(new URL(request.url()).pathname);
  });
  await page.route("**/api/v1/rooms/*/local-ai-seats/*", async route => {
    await checked;
    await route.fulfill({ json: { room: {} } });
  });
  await page.goto("/tabletop");
  await page.getByTestId("display-name").fill("Returning player");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Play Local AI" }).click();
  await expect(page.getByLabel("Guest name")).toHaveCount(0);
  await page.getByRole("button", { name: "Watch 4 AI" }).click();
  const checking = page.waitForRequest(/\/local-ai-seats\/B$/);
  const left = page.waitForResponse(response => response.url().endsWith("/membership") && response.request().method() === "DELETE");
  try {
    await page.getByTestId("local-ai-start").click();
    await checking;
    await page.getByRole("button", { name: "Cancel setup" }).click();
  } finally {
    release();
  }
  expect((await left).ok()).toBe(true);
  await expect(page.getByTestId("local-ai-start")).toBeEnabled();
  expect(requests.filter(path => path.endsWith("/guests"))).toHaveLength(1);
  expect(requests.filter(path => path.endsWith("/start"))).toHaveLength(0);
  await page.getByRole("button", { name: "Back to home" }).click();
  await expect(page.getByTestId("create-room")).toBeVisible();
});

test("@browser-lifecycle stale seat receipts return the guest to the real room for review", async ({ page }) => {
  // Simulate accepted assignments that are no longer present at the final roster read.
  const assigned: Record<string, number> = {};
  await page.route("**/api/v1/rooms/*/local-ai-seats/*", route => {
    assigned[route.request().url().at(-1)!] = route.request().postDataJSON().difficulty;
    return route.fulfill({ json: { room: {} } });
  });
  const starts: string[] = [];
  page.on("request", request => { if (request.url().endsWith("/start")) starts.push(request.method()); });
  await page.goto("/tabletop#/local-ai");
  await page.getByLabel("Guest name", { exact: true }).fill("Table owner");
  await page.getByRole("button", { name: "Watch 4 AI" }).click();
  await page.getByRole("slider", {name: "AI difficulty"}).press("ArrowLeft");
  await page.getByTestId("local-ai-start").click();
  await expect(page.getByRole("alert")).toContainText("needs review");
  expect(assigned).toEqual({ A: 3, B: 3, C: 3, D: 3 });
  await page.getByRole("button", { name: "Open prepared table" }).click();
  await expect(page.getByTestId("seat-A")).toContainText("Table owner");
  await expect(page.getByTestId("seat-B")).toContainText("Open seat");
  expect(starts).toEqual([]);
});

// The compact browser catalogue does not ship the cards in the six demo decks.
for (const [mode, level, life] of [
  ["1v1 duel", 4, 20], ["1v1 duel", 5, 20], ["1v1 duel", 2, 40], ["You + 3 AI", 3, 40], ["Watch 4 AI", 1, 40],
  ["You + 3 AI", 5, 40], ["Watch 4 AI", 5, 40],
] as const) {
  const finish = mode === "Watch 4 AI" && level === 1 && process.env.MTG_LOCAL_AI_FINISH === "1";
  const difficulty = finish ? 4 : level;
  test(`Local AI live · ${mode} · level ${difficulty}`, async ({ page }) => {
    test.skip(process.env.MTG_LOCAL_AI_LIVE !== "1", "Requires the pinned card database");
    test.setTimeout(finish ? 30 * 60_000 : 240000);
    const begin = Date.now();
    const assigned: string[] = [];
    const codex: string[] = [];
    const navigatorImage = mode === "1v1 duel" ? "navigator-duel" : mode === "You + 3 AI" ? "navigator-pod" : "navigator-watch";
    const image = difficulty === 5 ? navigatorImage : mode === "1v1 duel" && life === 40 ? "1v1-40" : mode.slice(0, 3);
    const settings: number[] = [];
    const humanSettings: unknown[] = [];
    page.on("request", request => {
      const path = new URL(request.url()).pathname;
      if (path.includes("/local-ai-seats/")) {
        assigned.push(path.at(-1)!);
        settings.push(request.postDataJSON().difficulty);
      }
      if (request.method() === "PUT" && path.endsWith("/deck") && "difficulty" in request.postDataJSON()) {
        humanSettings.push(request.postDataJSON().difficulty);
      }
      if (path.startsWith("/api/") && path.includes("/codex")) codex.push(path);
    });
    await page.goto(difficulty === 5 ? "/tabletop#/local-ai/navigator" : "/tabletop#/local-ai");
    await page.getByLabel("Guest name", { exact: true }).fill("Field tester");
    await page.getByRole("button", { name: mode }).click();
    const slider = page.getByRole("slider", { name: "AI difficulty" });
    if (difficulty === 1) await slider.press("Home");
    if (difficulty === 2) {
      await slider.press("Home");
      await slider.press("ArrowRight");
      await page.getByLabel("Starting life").selectOption("40");
    }
    if (difficulty === 3) await slider.press("ArrowLeft");
    await capture(page, image);
    const start = page.waitForResponse(/\/rooms\/[^/]+\/start$/, { timeout: 150000 });
    await page.getByTestId("local-ai-start").click();
    const response = await start;
    expect(response.status()).toBe(200);
    expect(response.request().postDataJSON().starting_life).toBe(life);
    expect(assigned.length).toBe(mode === "1v1 duel" ? 1 : mode === "Watch 4 AI" ? 4 : 3);
    expect(settings).toEqual(assigned.map(() => difficulty));
    expect(humanSettings).toEqual([]);
    await expect(page.getByTestId("meridian-field")).toBeVisible({ timeout: 60000 });
    await expect(page.getByTestId("player-B")).toHaveAttribute("aria-label", /Local AI B/);
    if (mode !== "Watch 4 AI") {
      await expect(page.getByTestId("action-keep")).toBeEnabled({ timeout: 30000 });
      await clickMove(page, page.getByTestId("action-keep"));
      await expect(page.getByTestId("action-keep")).toHaveCount(0);
    } else {
      expect(assigned.at(-1)).toBe("A");
      const initial = await viewRevision(page);
      await expect.poll(() => viewRevision(page), { timeout: 30000 }).toBeGreaterThan(initial);
      expect((await projectedPacket(page)).decision ?? null).toBeNull();
    }
    await expect(page.getByTestId("paused-banner")).toHaveCount(0);
    await capture(page, image + "-game");
    await openGameMenu(page);
    await page.getByTestId("stop-game").click();
    await expect(page.getByTestId("paused-banner")).toContainText("Pause for a table break");
    await openGameMenu(page);
    await page.getByTestId("resume-game").click();
    await expect(page.getByTestId("paused-banner")).toHaveCount(0);
    if (mode === "Watch 4 AI") {
      const resumed = await viewRevision(page);
      await expect.poll(() => viewRevision(page), { timeout: 30000 }).toBeGreaterThan(resumed);
      await expect(page.getByText("Match resumed from the preserved decision boundary.")).toHaveCount(0);
    }
    if (finish) {
      await page.keyboard.press("Escape");
      let previous = -1;
      let progress = Date.now();
      let lastReport = 0;
      const game = page.locator(".game-shell");
      while (true) {
        const { lifecycleStatus, commandCount, eventCount, activePlayer, step } = await game.evaluate(el => ({ ...(el as HTMLElement).dataset }));
        if (Number(commandCount) !== previous) {
          previous = Number(commandCount);
          progress = Date.now();
        }
        if (Date.now() - lastReport >= 30000 || lifecycleStatus !== "active") {
          console.log(JSON.stringify({ elapsedMs: Date.now() - begin, lifecycleStatus, commandCount, eventCount, activePlayer, step }));
          lastReport = Date.now();
        }
        if (lifecycleStatus === "complete") break;
        expect(lifecycleStatus).toBe("active");
        expect(Date.now() - progress, "No new command reached the observer for 90 seconds").toBeLessThan(90000);
        await page.waitForTimeout(2000);
      }
      const result = page.getByTestId("game-over-banner");
      await expect(result).toBeVisible();
      await expect(result).toContainText("Game complete");
      await expect(result).toContainText(/Seat [A-D] wins|ended in a draw/);
      console.log(await result.innerText());
      await capture(page, "terminal");
    }
    expect(codex).toEqual([]);
  });
}
