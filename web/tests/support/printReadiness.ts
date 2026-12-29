import type { Page } from "@playwright/test";

type Watch = { gaps: string[]; prints: Record<string, number>; painted: string[];
  projected: Record<string, number>; firstPaint: Record<string, number>; };
declare global {
  interface Window { watchedPrints: Watch }
}

export async function startPrintWatch(page: Page) {
  await page.addInitScript(() => {
    performance.setResourceTimingBufferSize(5000);
    const log: Watch = window.watchedPrints = { gaps: [], prints: {}, painted: [], projected:{}, firstPaint:{} };
    new MutationObserver(() => {
      for (const node of document.querySelectorAll<HTMLElement>(
        "[data-seat=B] [data-scene-key][data-card-ref], [data-fan-entry][aria-label^=Danitha]")) {
        const id = node.dataset.cardRef ?? node.dataset.fanEntry!;
        log.projected[id] ??= performance.now();
      }
    }).observe(document, { childList: true, subtree: true, attributes:true, attributeFilter:["data-card-ref"] });
    const record = (key: string, ok: boolean) => {
      if (!ok && !log.gaps.includes(key)) log.gaps.push(key);
      if (ok) log.prints[key] = (log.prints[key] ?? 0) + 1;
    };
    function sample() {
      const root = document.querySelector<HTMLElement>(".game-shell:not([inert])");
      if (root && !document.hidden) {
        const canvas = root.querySelector<HTMLCanvasElement>("[data-field-paint] canvas:not([data-terrain-bridge])");
        if (canvas?.dataset.unreadyPrintDraws) record("unready mesh",false);
        for (const id of canvas?.dataset.paintedPrints?.split(" ") ?? []) if (id && !log.painted.includes(id)) {
          log.painted.push(id);
          log.firstPaint[id] ??= performance.now();
        }
        const dealt = root.querySelector<HTMLElement>("[data-fan-entry][aria-label^=Danitha]");
        if (dealt && !dealt.querySelector("[data-dealing]")) {
          const loaded = [...dealt.querySelectorAll<HTMLImageElement>("[data-hand-print] img")]
            .some(img => img.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }) && img.complete && img.naturalWidth);
          record("Danitha in hand",loaded);
          if (loaded) log.firstPaint[dealt.dataset.fanEntry!] ??= performance.now();
        }
        for (const img of root.querySelectorAll<HTMLImageElement>("[data-hand-print] img, [data-draw-face] img, [data-tableau-ref] img, img[data-zone-cue=land], img[data-slam-ref], [data-library-turn] img")) {
          if (img.closest("[data-dealing]") || !img.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})) continue;
          const cid = img.src.startsWith("blob:") ? "unsealed" : img.src.match(/cards\/([a-f\d]+)/)?.[1];
          if (!cid) continue;
          const role = img.closest("[data-draw-face]") ? "drawing" : img.closest("[data-library-turn]") ? "revealing"
            : img.closest("[data-hand-print]") ? "hand" : img.closest("[data-tableau-ref]") ? "stack" : "entering";
          if (role === "drawing" && new DOMMatrix(getComputedStyle(img.parentElement!).transform).m33 < 0) continue;
          if (role === "revealing" && new DOMMatrix(getComputedStyle(img.parentElement!).transform).m33 > 0) continue;
          record(role + " " + cid, img.complete && img.naturalWidth > 0 && img.naturalHeight > 0);
        }
      }
      requestAnimationFrame(sample);
    }
    requestAnimationFrame(sample);
  });
}
export const printReport = (page: Page) => page.evaluate(() => window.watchedPrints);
