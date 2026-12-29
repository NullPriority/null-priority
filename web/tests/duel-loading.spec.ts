import { expect, test } from "@playwright/test";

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
