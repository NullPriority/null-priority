import { expect, test } from "@playwright/test";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
import { entryCases } from "../src/tabletop/dev/entryCases";
import { cardMotionCases } from "../src/tabletop/dev/cardMotionCases";

const explorer = process.env.NP_ANIMATION_EXPLORER;
const selection = new Set(process.env.NP_CARD_CASES?.split(",").filter(Boolean));
const examples = [...cardMotionCases, {id: "drain"}, ...entryCases].filter(({ id }) => !selection.size || selection.has(id));

type Proof = {
  marks: Record<string, number>;
  sounds: number[];
  pixels: number[];
  frames: number;
  longestFrame: number;
};
type Observed = Window & { activity?: Proof };

function expectedEffect(id: string) {
  if (id === "entry/tokens") return "token-arrival:true";
  if (id.startsWith("entry/")) return id === "entry/land" ? "physical-drop:" : "impact-ref:";
  if (["battle", "land", "land-top", "land-remote", "commander", "search", "quick", "siege-return"].includes(id)) return "physical-drop:";
  if (id === "bottom" || id === "bottom-rise") return "outcome:bottom";
  if (id === "tokens") return "token-arrival:true";
  if (id === "equip") return "attachment-placement:side";
  if (id === "tap" || id === "untap") return "turning:";
  if (id === "draw" || id === "ponder") return "zone-cue:draw";
  if (id === "remote-draw") return "draw-sleeve:";
  if (id === "life-permanent" || id === "drain") return "life-origin:permanent";
  if (id === "life-fallback") return "life-origin:health";
  if (id === "ability") return "stack-cue-origin:";
  if (id === "shuffle" || id === "shuffle-remote") return "library-shuffle:";
  if (id === "copy") return "tableau-ref:S971";
  if (id.startsWith("cast") || id === "siege-cast") return "flight-ref:";
  if (id === "bounce" || id === "remote-bounce") return "outcome:return";
  if (id === "death") return "resolution:leave";
  if (id === "grave-exile" || id === "grave-exile-many") return "exile-series:";
  if (id === "siege-exile") return "resolution:exile";
  if (["enhance", "restore", "resolve", "counter", "fizzle", "destroy", "sweep", "exile", "banish"].includes(id)) return "resolution:" + id;
  return "outcome-travel:true";
}

test("offline card review plays the selected table transitions", async ({ page }, info) => {
  test.skip(!explorer, "Requires the locally assembled animation viewer and its artwork");
  test.setTimeout(60_000 + examples.length * 30_000);
  expect(examples.length).toBeGreaterThan(0);
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("request", request => {
    const url = new URL(request.url());
    if (url.protocol === "http:" || url.protocol === "https:") errors.push("Network request " + url.pathname);
  });
  await page.addInitScript(() => {
    const host = window as Observed;
    const start = AudioBufferSourceNode.prototype.start;
    AudioBufferSourceNode.prototype.start = function (...args) {
      if (host.activity && this.buffer && this.context.state === "running") {
        host.activity.sounds.push(Math.round(this.buffer.duration * 1000));
      }
      return start.apply(this, args);
    };
    const markers = ["zone-cue", "outcome", "outcome-travel", "exile-series", "stack-cue", "turning", "arrival-mode",
      "resolution", "physical-drop", "attachment-placement", "flight-ref", "tableau-ref", "landing", "state-death", "token-arrival",
      "stack-cue-origin", "library-shuffle", "draw-sleeve", "library-sleeve", "express-cast", "siege-flip",
      "wipe-phase", "wipe-piles", "spell-pickup", "cause", "outcome-ref", "outcome-count", "mana-impact", "life-origin", "impact-mana", "impact-ref", "arrival-style", "commander-slam", "mana-value", "shake",
      "lethal-contact", "life-contact", "before-hit", "damage-shown-at", "blast-hits", "blast-survivors", "library-reveal", "known-top-count", "arrival-ref", "impact-form"];
    const attrs = markers.map(key => "data-" + key);
    const selector = attrs.map(key => "[" + key + "]").join(",");
    const note = (element: Element, proof: Proof) => {
      for (const attribute of attrs) {
        const value = element.getAttribute(attribute);
        if (value) proof.marks[attribute.slice(5) + ":" + value] ??= Math.round(performance.now());
      }
    };
    new MutationObserver(records => {
      const proof = host.activity;
      if (!proof) return;
      for (const record of records) {
        if (record.type === "attributes" && record.target instanceof Element) note(record.target, proof);
        for (const node of record.addedNodes) if (node instanceof Element) {
          note(node, proof);
          for (const el of node.querySelectorAll(selector)) note(el, proof);
        }
      }
    }).observe(document, { childList: true, subtree: true, attributes: true, attributeFilter: attrs });
    let previous = 0;
    function sample(time: number) {
      const proof = host.activity;
      if (proof) {
        if (proof.frames++) proof.longestFrame = Math.max(proof.longestFrame, Math.round(time - previous));
        for (const img of document.querySelectorAll<HTMLImageElement>("[data-slam-ref], [data-zone-cue], [data-tableau-ref] img, [data-draw-face] img")) {
          if (!img.naturalWidth || img.hidden) continue;
          const width = img.getBoundingClientRect().width;
          if (width > 0) proof.pixels.push(Math.round(100 * img.naturalWidth / width) / 100);
        }
      }
      previous = time;
      requestAnimationFrame(sample);
    }
    requestAnimationFrame(sample);
  });
  const root = pathToFileURL(resolve(explorer!)).href;
  const ready = page.locator('[data-animation-state="ready"]');
  const play = page.getByTestId("play-animation");
  for (const { id } of examples) await test.step(id, async () => {
    const entry = entryCases.find(row => row.id === id);
    const route = entry ? id : (id === "drain" ? "effect/" : "card/") + id;
    await page.goto(root + "#" + new URLSearchParams({ id: route }));
    await expect(page.locator("[data-animation-id]")).toHaveAttribute("data-animation-id", route);
    await expect(ready).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId("meridian-field")).toHaveAttribute("data-field-renderer", "webgl");
    await expect(play).toBeEnabled();
    await page.evaluate(() => {
      (window as Observed).activity = { marks: {}, frames: 0, longestFrame: 0, sounds: [], pixels: [] };
    });
    await play.click();
    const expected = expectedEffect(id);
    await page.waitForFunction(marker => Object.keys((window as Observed).activity?.marks ?? {}).some(key => key.startsWith(marker))
      || document.querySelector('[data-animation-state="ended"]') !== null, expected);
    await info.attach(id.replace("/", "-") + "-table", { body: await page.screenshot({ type: "jpeg", quality: 88 }), contentType: "image/jpeg" });
    await expect(page.locator('[data-animation-state="ended"]')).toBeVisible();
    const proof = await page.evaluate(() => {
      const host = window as Observed;
      const { marks, frames, longestFrame, sounds, pixels } = host.activity!;
      delete host.activity;
      const canvas = document.querySelector<HTMLCanvasElement>("canvas[data-environment]");
      const doubled = [...document.querySelectorAll("[data-zone-well] span[data-short]")].filter(node =>
        !["none", "normal"].includes(getComputedStyle(node, "::after").content) && parseFloat(getComputedStyle(node).fontSize) > 0);
      return { marks, frames, longestFrame, sounds, minPixels: pixels.length ? Math.min(...pixels) : null,
        doubled: doubled.length, protector: document.querySelector("[data-scene-key='A980']")?.closest<HTMLElement>("[data-seat]")?.dataset.seat,
        canvasScale: canvas && canvas.width / canvas.getBoundingClientRect().width };
    });
    await info.attach(id.replace("/", "-") + "-proof", { body: JSON.stringify(proof), contentType: "application/json" });
    console.log(id, JSON.stringify(proof));
    expect.soft(Object.keys(proof.marks).some(key => key.startsWith(expected)), id + " " + expected).toBeTruthy();
    expect.soft(proof.sounds.some(duration => duration < 2000), id + " sound effect").toBeTruthy();
    expect.soft(proof.doubled, id + " zone captions").toBe(0);
    if (entry) {
      expect.soft(proof.marks["arrival-style:" + entry.arrival], id + " appearance").toBeDefined();
      if (entry.key.startsWith("mix-")) expect.soft(proof.marks["impact-form:" + entry.key.slice(4).toUpperCase()], entry.title).toBeDefined();
      if (entry.key === "multiple") expect.soft(Object.keys(proof.marks).filter(k => k.startsWith("arrival-ref:")), entry.title).toHaveLength(4);
      if (entry.commander) expect.soft(proof.marks["commander-slam:true"], id + " crest").toBeDefined();
      if (entry.group === "Mana value") {
        const mana = Number(entry.key.slice(5));
        expect.soft(proof.marks["mana-value:" + mana], entry.title).toBeDefined();
        expect.soft(Object.keys(proof.marks).some(k => k.startsWith("shake:")), id).toBeTruthy();
      }
    }
    if (id === "battle") expect.soft(proof.protector).toBe("B");
    if (id === "restore") expect.soft(proof.marks["life-origin:spell"]).toBeDefined();
    if (id === "drain") expect.soft(proof.marks["resolution:drain"]).toBeDefined();
    if (id === "quick") expect.soft(proof.marks["express-cast:A980"]).toBeDefined();
    if (id === "siege-cast") expect.soft(proof.marks["siege-flip:S970"]).toBeDefined();
    if (id === "counter") expect.soft(Object.keys(proof.marks).filter(key => key.startsWith("spell-pickup:"))).toHaveLength(2);
    if (id === "search-shuffle" || id === "put-back-shuffle") expect.soft(proof.marks["library-shuffle:A"]).toBeDefined();
    expect.soft(proof.frames, id + " rendering").toBeGreaterThan(1);
  });
  expect(errors).toEqual([]);
});
