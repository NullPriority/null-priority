import { expect, test, type Page } from "@playwright/test";
import { createRoomAndJoinSeatB, enter, submitImmediateAction } from "./support/tableAuth.ts";
import { startRoomGame } from "./support/startup.ts";
import { viewRevision } from "./support/progress.ts";
import { startPrintWatch, printReport } from "./support/printReadiness.ts";

for (const [size, width, height] of [["desktop", 1536, 960], ["phone", 390, 844]] as const) {
  test("Local duel opens with the map, hand and commander ready on " + size, async ({ page }) => {
    test.skip(process.env.MTG_LOCAL_AI_LIVE !== "1", "Requires the pinned card database");
    test.setTimeout(250_000);
    await page.setViewportSize({ width, height });
    await page.addInitScript(() => {
      performance.setResourceTimingBufferSize(6000);
      const mark = (name: string) => {
        if (!performance.getEntriesByName(name, "mark").length) performance.mark(name);
      };
      window.addEventListener("click", event => {
        if (event.target instanceof Element && event.target.closest("[data-testid=local-ai-start]")) mark("launch");
      }, true);
      const native = window.Worker;
      window.Worker = class extends native {
        constructor(url: string | URL, options?: WorkerOptions) {
          if (String(url).includes("environment.worker")) mark("terrain");
          super(url, options);
        }
      };
      const observer = new MutationObserver(() => {
        if (document.querySelector("[data-table-opening]")) mark("cover");
        const table = document.querySelector(".game-shell");
        if (!table) return;
        mark("projection");
        if (table.querySelector("[data-field-renderer=webgl]")) mark("board");
        if (!table.hasAttribute("inert")) {
          mark("visible");
          observer.disconnect();
        }
      });
      observer.observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["inert", "data-field-renderer"] });
    });
    await page.goto("/tabletop#/local-ai");
    await page.getByLabel("Guest name", { exact: true }).fill("Opening hand");
    const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
    await page.getByTestId("local-ai-start").click();
    await expect(page.locator(".game-shell")).toBeAttached({ timeout: 180_000 });
    await expect(page.getByTestId("action-keep")).toBeVisible({ timeout: 45_000 });
    if (evidence) await page.screenshot({ path: evidence + "/" + size + "-first-frame.png" });
    const result = await page.evaluate(() => {
      const start = performance.getEntriesByName("launch")[0].startTime;
      const resources = performance.getEntriesByType("resource") as PerformanceResourceTiming[];
      const launch = resources.find(item => item.name.endsWith("/start"));
      const images = [...document.querySelectorAll<HTMLImageElement>("[data-hand-print] img, [data-zone-offer=cmd] img")];
      const canvas = document.querySelector<HTMLCanvasElement>("[data-field-paint] canvas");
      return {
        marks: Object.fromEntries(["terrain", "cover", "projection", "board", "visible"].map(name => {
          const entry = performance.getEntriesByName(name, "mark")[0];
          return [name, entry && Math.round(entry.startTime - start)];
        })),
        startResponse: launch && Math.round(launch.responseEnd - start),
        hand: document.querySelectorAll("[data-hand-print]").length,
        commanders: document.querySelectorAll("[data-zone-offer=cmd]").length,
        images: images.length, ready: images.filter(image => image.complete && image.naturalWidth > 0).length,
        grain: canvas?.dataset.grain, boardPrints: canvas?.dataset.textureReady, boardTarget: canvas?.dataset.textureTarget,
      };
    });
    console.info(size, JSON.stringify(result));
    expect(result.marks.visible).toBeGreaterThanOrEqual(result.marks.board);
    expect(result.marks.cover).toBeLessThanOrEqual(result.marks.visible);
    expect(result.grain).toBe("full");
    expect(result.hand).toBe(7);
    expect(result.commanders).toBeGreaterThan(0);
    expect(result.images).toBe(result.ready);
    await expect(page.getByTestId("action-keep")).toBeEnabled();
    for (const id of ["action-keep", "action-mulligan"]) {
      await expect(page.getByTestId(id)).toBeInViewport({ ratio: 1 });
    }
    await expect.poll(() => page.locator("[data-hand-print]").evaluateAll(prints => {
      const keep = document.querySelector("[data-testid=action-keep]")!.getBoundingClientRect();
      return prints.length === 7 && prints.every(print => {
        const face = print.getBoundingClientRect();
        return face.height > 80 && face.top > 0 && face.bottom <= innerHeight + 1 &&
          (face.right <= keep.left || face.bottom <= keep.top);
      });
    })).toBe(true);
  });
}

async function submitList(page: Page, commander: string, list: string) {
  await page.getByTestId("deck-paste-toggle").click();
  await page.getByTestId("deck-name").fill("Ink " + commander);
  await page.getByTestId("commander-name").fill(commander);
  await page.getByTestId("deck-list").fill("Commander:\n1 " + commander + "\n\nMainboard:\n" + list);
  await page.getByTestId("submit-deck").click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  await expect(page.getByRole("button", { name: "Change deck", exact: true })).toBeVisible({ timeout: 90_000 });
}

test("A live duel renders draws, enemy plays and a newly public library print", async ({ browser }) => {
  test.skip(process.env.MTG_LOCAL_AI_LIVE !== "1", "Requires the pinned card database and real card artwork");
  test.setTimeout(300_000);
  const a = await browser.newPage({ viewport: { width: 1536, height: 960 } });
  const b = await browser.newPage({ viewport: { width: 1536, height: 960 } });
  const pictures = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  const hand = (page: Page, name: string) => page.locator('[data-fan-entry][aria-label^="' + name + '"]').first();
  const printed = a.locator("[data-field-paint] canvas:not([data-terrain-bridge])").first();
  const stamp = async (name: string) => {
    if (pictures) await a.screenshot({ path: pictures + "/" + name + ".png" });
  };
  async function play(page: Page, name: string) {
    const card = hand(page, name);
    await expect(card).toBeVisible();
    const ref = await card.getAttribute("data-fan-entry");
    await card.press("Enter");
    await expect(page.locator('[data-fan-entry="' + ref + '"]')).toHaveCount(0);
    return ref!;
  }
  async function end(page: Page) {
    const button = page.getByRole("button", { name: "End turn", exact: true }).first();
    await expect(button).toBeEnabled();
    await button.click();
  }
  async function advance(until: () => Promise<boolean>) {
    await expect.poll(async () => {
      if (await until()) return true;
      for (const page of [a, b]) {
        const pass = page.getByTestId("action-pass");
        if (await pass.isVisible() && await pass.isEnabled() && !await until()) {
          const before = await viewRevision(page);
          await pass.click({ timeout: 2500 }).catch(() => undefined);
          await expect.poll(() => viewRevision(page), {timeout: 5000}).toBeGreaterThan(before);
          break;
        }
      }
      return false;
    }, { timeout: 65_000, intervals: [150, 260, 500] }).toBe(true);
  }
  async function ready(ref: string) {
    await expect.poll(async () => (await printed.getAttribute("data-painted-prints"))?.split(" ")).toContain(ref);
    await expect(printed).not.toHaveAttribute("data-unready-print-draws", /[1-9]/);
  }
  const requests: string[] = [];
  const opened = new Set<string>();
  a.on("websocket", socket => socket.on("framereceived", ({ payload }) => {
    if (!socket.url().endsWith("/stream") || typeof payload !== "string") return;
    const frame = JSON.parse(payload);
    // Retain only visible references. Never record key bytes or the private packet.
    for (const ref of Object.keys(frame.sealed_prints ?? {})) opened.add(ref);
  }));
  try {
    await startPrintWatch(a);
    // Hold only image delivery. All bytes still come from the running app.
    if (process.env.MTG_E2E_SLOW_FACES === "1") {
      await a.route(/\/api\/v1\/cards\/(4b6377da|14c8f55d|e4d9c9c9|68954295|b34bb2dc)\/image/, async route => {
        await new Promise(resolve => setTimeout(resolve, 900));
        await route.continue().catch(() => {});
      });
    }
    a.on("request", r => { if (r.url().includes("/api/v1/cards/")) requests.push(new URL(r.url()).pathname); });
    // Only fix the room's shuffle. Both clients play against the real server.
    await a.route(/\/api\/v1\/rooms$/, route => route.continue({
      postData: JSON.stringify({ ...route.request().postDataJSON(), seed: 955177 }),
    }));
    await Promise.all([enter(a, "Vale", { route: "/tabletop" }), enter(b, "Rowan", { route: "/tabletop" })]);
    await createRoomAndJoinSeatB(a,b);
    const lobbyStart = performance.now();
    await submitList(a, "Isamaru, Hound of Konda", "1 Danitha Capashen, Paragon\n98 Plains");
    await submitList(b, "Goreclaw, Terror of Qal Sisma", "1 Lantern of Insight\n1 Llanowar Elves\n1 Grizzly Bears\n96 Forest");
    const packed = process.env.MTG_E2E_PACK_CHECK === "1";
    const downloads = () => a.evaluate(() => (performance.getEntriesByType("resource") as PerformanceResourceTiming[])
      .filter(e => e.name.includes("/artwork/preload?bundle="))
      .map(e => ({ bytes:e.encodedBodySize, ms:Math.round(e.duration) })));
    const readyAt = performance.now();
    if (packed) await expect.poll(downloads, {timeout:45000}).toEqual(expect.arrayContaining([
      expect.objectContaining({bytes: expect.any(Number)})]));
    console.log("lobby",JSON.stringify({submit:Math.round(readyAt - lobbyStart),extra:Math.round(performance.now()-readyAt),packs:await downloads()}));
    const click = performance.now();
    await startRoomGame(a);
    await expect(a.getByTestId("action-keep")).toBeEnabled({ timeout: 45_000 });
    console.log("Start to playable hand", Math.round(performance.now() - click));
    await submitImmediateAction(a, "keep");
    await submitImmediateAction(b, "keep");
    await expect(hand(a, "Danitha")).toHaveCount(0);
    await expect(hand(b, "Lantern")).toBeVisible();
    await expect(hand(b, "Llanowar")).toBeVisible();
    await end(a);
    await advance(() => b.locator('[data-fan-entry][aria-label^="Forest"][data-playable]').first().isVisible());
    expect(requests.some(url => /14c8f55d|e4d9c9c9|68954295|eaddc7cf|b34bb2dc/.test(url))).toBeFalsy();
    const beforePlay = new Set(opened);
    const forest = await play(b, "Forest");
    expect(beforePlay.has(forest)).toBeFalsy();
    await ready(forest);
    const beforeCast = new Set(opened);
    const elf = await play(b, "Llanowar");
    expect(beforeCast.has(elf)).toBeFalsy();
    await advance(async () => await hand(a, "Danitha").count() > 0);
    await ready(elf);
    await expect(hand(a, "Danitha").locator("[data-fan-face]")).not.toHaveAttribute("data-dealing");
    await expect(hand(a, "Danitha").locator("img:visible")).toHaveAttribute("src", /4b6377da/);
    await expect(hand(a, "Danitha").locator("img:visible")).toHaveJSProperty("complete",true);
    const drawn = await hand(a, "Danitha").getAttribute("data-fan-entry");
    await hand(a, "Danitha").focus();
    await stamp("danitha-drawn");
    await advance(() => a.locator('[data-fan-entry][aria-label^="Plains"][data-playable]').first().isVisible());
    await play(a, "Plains");
    await end(a);
    await advance(() => b.locator('[data-fan-entry][aria-label^="Lantern"][data-playable]').first().isVisible());
    expect(requests.some(url => /14c8f55d/.test(url))).toBeFalsy();
    const beforeReveal = new Set(opened);
    const lantern = await play(b, "Lantern");
    const library = a.locator('[data-seat=B] [data-zone-well="lib"]');
    await advance(() => library.locator("[data-library-visibility]").isVisible());
    await ready(lantern);
    await expect(library.locator("[data-library-visibility]")).toHaveAttribute("title", /Grizzly Bears/);
    const top = (await library.getAttribute("data-card-ref"))!;
    await ready(top);
    expect(beforeReveal.has(lantern) || beforeReveal.has(top)).toBeFalsy();
    await expect(library.locator("[data-library-turn]")).toHaveCount(0);
    await stamp("opponent-reveals");
    console.log("Opponent artwork requests",requests.filter(url=> /14c8f55d|e4d9c9c9|68954295|eaddc7cf|b34bb2dc/.test(url)).length);
    if (process.env.MTG_SEALED_PRINTS === "0") {
      expect(requests.some(url => /14c8f55d/.test(url))).toBeTruthy();
      expect(opened.size).toBe(0);
    }
    const frames = await printReport(a);
    const refs = { forest, elf, lantern, top, drawn: drawn! };
    const times = Object.fromEntries(Object.entries(refs).map(([name, ref]) =>
      [name, Math.round(frames.firstPaint[ref] - frames.projected[ref])]));
    console.log("Rendered prints", JSON.stringify({ times, gaps: frames.gaps, samples: frames.prints, granted: opened.size }));
    expect(frames.prints["Danitha in hand"]).toBeGreaterThan(0);
    if (packed) {
      expect([forest, elf, lantern, top].every(ref => opened.has(ref))).toBeTruthy();
      expect(requests.some(url => /14c8f55d|e4d9c9c9|68954295|eaddc7cf|b34bb2dc/.test(url))).toBeFalsy();
    }
    expect(frames.gaps).toEqual([]);
  } finally {
    await Promise.all([a.close(), b.close()]);
  }
});

// Opt-in timing run. Wait for all deliveries here to measure their cost.
// The application itself never holds Start on speculative image downloads.
for (const seats of [2, 4]) {
  test("Measure complete private lobby print preparation for " + seats + " players", async ({ browser }) => {
    test.skip(process.env.MTG_E2E_PACK_BENCH !== "1", "Requires locally warmed featured lists");
    test.setTimeout(360_000);
    const tables: Page[] = [];
    const sealed = process.env.MTG_SEALED_PRINTS === "1";
    try {
      for (const letter of "ABCD".slice(0, seats)) {
        const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
        tables.push(page);
        await page.addInitScript(() => performance.setResourceTimingBufferSize(4000));
        await enter(page, "Tester " + letter, { route: "/tabletop" });
      }
      const [host] = tables;
      const response = await host.request.get("/api/v1/local-ai/decks");
      const data = await response.json() as { decks: { name: string; commander: string; list: string }[] };
      const decks = ["The Runebinder", "The Wild Stampede"].map(title => data.decks.find(row => row.name === title)!);
      await host.getByTestId("room-size").selectOption(String(seats));
      await host.getByTestId("create-room").click();
      const invite = await host.getByTestId("room-invite").textContent();
      for (const [i, other] of tables.slice(1).entries()) {
        await other.getByTestId("invite-code").fill(invite!);
        await other.getByTestId("seat-select").selectOption("BCD"[i]);
        await other.getByTestId("join-room").click();
        await expect(other.getByTestId("deck-paste-toggle")).toBeVisible();
      }
      const began = performance.now();
      await Promise.all(tables.map((page, i) => {
        const item = decks[i % 2];
        return submitList(page, item.commander, item.list);
      }));
      await expect(host.getByTestId("start-game")).toBeEnabled({ timeout: 120_000 });
      const ready = performance.now();
      const packets = async () => Promise.all(tables.map(page => page.evaluate(() => {
        const entries = performance.getEntriesByType("resource") as PerformanceResourceTiming[];
        const bundles = entries.filter(e => e.name.includes("/preload?bundle=") && e.encodedBodySize > 0);
        const original = entries.filter(e => e.name.includes("/cards/") && e.name.includes("preview_width=976"));
        return { packs: bundles.length, bytes: bundles.reduce((n, e) => n + e.encodedBodySize, 0),
          packMs: bundles.map(e => Math.round(e.duration)), originals: original.length };
      })));
      const waitForPacks = process.env.MTG_E2E_START_IMMEDIATELY !== "1";
      if (sealed && waitForPacks) await expect.poll(async () => (await packets()).every(s => s.packs >= seats - 1),
        { timeout: 120_000 }).toBeTruthy();
      const timed = await packets();
      console.log("Lobby benchmark", JSON.stringify({ seats, sealed,
        submitMs: Math.round(ready - began), warmAfterReadyMs: Math.round(performance.now() - ready), timed }));
      if (seats === 2) {
        const start = performance.now();
        await startRoomGame(host);
        await expect(host.getByTestId("action-keep")).toBeEnabled({ timeout: 90_000 });
        const after = await packets();
        if (waitForPacks) expect(after.map(s=>s.packs)).toEqual(timed.map(s=>s.packs));
        console.log("Full duel playable", JSON.stringify({sealed, ms: Math.round(performance.now() - start), after}));
      }
    } finally {
      await Promise.all(tables.map(page => page.close()));
    }
  });
}
