import path from "node:path";
import { expect, test } from "@playwright/test";

test.describe("Result tray @interaction-lab", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/tabletop-showcase?showcase=1&lab=1");
    await page.getByLabel("Fixture").selectOption("dice");
  });

  test("exact overflow, keyboard paging and reduced motion", async ({ page }) => {
    await page.setViewportSize({ width: 960, height: 480 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.getByLabel("Lifecycle").selectOption("Overflow");
    const tray = page.getByRole("region", { name: "Results" });
    await expect(tray).toContainText("65 results");
    await expect(tray).toContainText("Effective 22 · Face unavailable");
    await expect(tray).not.toContainText("Face 22");
    await expect(tray).toContainText("8 − 2 = 6");
    await expect(tray.getByRole("button", { name: /animation/ })).toHaveCount(0);
    await tray.locator("summary").press("Enter");
    await expect(tray.getByRole("listitem")).toHaveCount(12);
    for (let i = 1; i < 6; i++) await tray.getByRole("button", { name: "Next", exact: true }).press("Enter");
    await expect(tray.getByRole("listitem")).toHaveCount(5);
    await expect(tray.getByRole("listitem").last()).toContainText("d20 · 9");
    expect(await tray.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  });

  test("a settled roll shows the face, signed adjustment and total without technical IDs", async ({ page }) => {
    await page.getByLabel("Lifecycle").selectOption("Completed");
    const tray = page.getByRole("region", { name: "Results" });
    await expect(tray).toContainText("20 + 3 = 23");
    await expect(tray).toContainText("Paid 1 life for +1");
    await expect(tray.locator(".die-mark")).toHaveText("20");
    await expect(tray).not.toContainText(/Event |Revision |Group /);
    await expect(tray.getByRole("button", { name: "Replay animation" })).toBeVisible();
  });

  for (const scene of ["dice", "coin"]) {
    test(scene + " lands on the issued result without sending a command", async ({ page }, info) => {
      const tray = page.getByRole("region", { name: "Results" });
      await page.getByLabel("Fixture").selectOption(scene);
      await page.getByLabel("Lifecycle").selectOption("Completed");
      const writes: string[] = [];
      page.on("request", request => { if (request.method() === "POST") writes.push(request.url()); });
      const replay = tray.getByRole("button", { name: "Replay animation" });
      await expect(replay).toBeVisible();
      // The imprint exists only during the last fraction of a second.
      // Record DOM insertions rather than sampling between animation frames.
      await tray.evaluate(element => {
        const observer = new MutationObserver(records => {
          for (const record of records) for (const node of record.addedNodes) {
            if (node instanceof SVGTextElement) {
              element.setAttribute("data-observed-imprint", node.textContent ?? "");
              observer.disconnect();
            }
          }
        });
        observer.observe(element, { subtree: true, childList: true });
      });
      await replay.click();
      await expect(tray).toHaveAttribute("data-observed-imprint", scene === "dice" ? "20" : "✦");
      await expect(tray.locator("svg")).toHaveCount(0);
      await expect(tray).toContainText(scene === "dice" ? "20 + 3 = 23" : "Won");
      expect(writes).toEqual([]);
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await tray.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "settled-" + scene + ".png") });
      }
    });
  }

  test("bounded dice animation settles without changing the ledger", async ({ page }) => {
    await page.getByLabel("Lifecycle").selectOption("Overflow");
    const tray = page.getByRole("region", { name: "Results" });
    await tray.getByRole("button", { name: "Replay animation" }).click();
    const start = await page.evaluate(() => performance.now());
    await expect(tray.locator("svg path").first()).toBeAttached();
    await expect(tray).toContainText("12 of 65 shown in motion");
    await expect(tray.getByRole("button", { name: "Replay animation" })).toBeVisible();
    await expect(tray.locator("svg")).toHaveCount(0);
    console.log("Replay click through settled assertion (ms)", await page.evaluate(() => performance.now()) - start);
    await expect(tray).toContainText("65 results");
  });

  test("reconnect deduplicates receipts and leaves replay local", async ({ page }) => {
    await page.getByLabel("Lifecycle").selectOption("Reconnect");
    const tray = page.getByRole("region", { name: "Results" });
    await expect(tray).toContainText("3 results");
    await expect(tray.locator("svg")).toHaveCount(0);
    await tray.getByRole("button", { name: "Older results" }).click();
    await expect(tray).toContainText("Won");
    await expect(tray).not.toContainText(/\b(heads|tails)\b/i);
    const writes: string[] = [];
    page.on("request", request => { if (request.method() === "POST") writes.push(request.url()); });
    await tray.getByRole("button", { name: "Replay animation" }).press("Enter");
    await expect(tray.locator("svg path").first()).toBeAttached();
    await tray.getByRole("button", { name: "Skip animation" }).press("Enter");
    await expect(tray.locator("svg")).toHaveCount(0);
    await tray.getByRole("button", { name: "Newer results" }).click();
    await expect(tray).toContainText("Effective 22");
    expect(writes).toEqual([]);
  });
});

test("@interaction-lab history fills a multi-page gap once and resets on timeline replacement", async ({ page }) => {
  const base = { actor: "A", audience: "public", stage: "committed", revision: 7, group: "sample" };
  const roll = { id: 5, result_v1: { ...base, event_id: 5, kind: "die", effective: 22, sides: 20 } };
  const coin = { id: 30, result_v1: { ...base, event_id: 30, kind: "coin", won: false } };
  let replacement = false;
  await page.route("**/api/v1/**", route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/sample/events/history")) return route.fulfill({ json: {
      events: replacement ? [coin] : [roll], next_before: replacement ? 30 : 5, has_more: false,
    } });
    if (url.pathname.endsWith("/sample/events")) return route.fulfill({ json:
      url.searchParams.get("after") === "5" ? { events: [roll], next_after: 29, has_more: true }
        : { events: [coin], next_after: 30, has_more: false },
    });
    return route.fulfill({ status: 404 });
  });
  await page.goto("/tabletop-showcase?showcase=1&lab=1");
  await page.evaluate(async () => {
    const support = "/tests/support/session-outcomes.tsx";
    (await import(support)).mount();
  });
  const panel = page.getByRole("complementary", { name: "Game outcomes" });
  await expect(panel).toContainText("Results · 1");
  await page.getByRole("button", { name: "Reconnect", exact: true }).click();
  await panel.getByRole("button", { name: "Results · 2" }).press("Enter");
  await expect(panel).toContainText("Lost");
  await expect(panel.locator("svg")).toHaveCount(0);
  await panel.getByRole("button", { name: "Older results" }).press("Enter");
  await expect(panel).toContainText("22Effective result · Face unavailable");
  await page.keyboard.press("Escape");
  await expect(panel.getByRole("button", { name: "Results · 2" })).toBeFocused();
  replacement = true;
  await page.getByRole("button", { name: "Replace timeline" }).click();
  await panel.getByRole("button", { name: "Results · 1" }).click();
  await expect(panel).toContainText("Lost");
  await expect(panel).not.toContainText("Face unavailable");
});

test("@interaction-lab a split roll is labelled partial until its exact group is recovered", async ({ page }) => {
  const before: number[] = [];
  const group = Array.from({ length: 525 }, (_, i) => {
    const id = i + 8;
    return { id, result_v1: { event_id: id, first_event_id: 8, group: "dice:8", kind: "die",
      revision: 9, actor: "B", stage: "committed", audience: "public", sides: 1000, effective: i + 1 } };
  }).reverse();
  await page.route("**/api/v1/games/sample/events/history?*", route => {
    const url = new URL(route.request().url());
    const cursor = Number(url.searchParams.get("before") ?? 533);
    before.push(cursor);
    const events = group.filter(event => event.id < cursor).slice(0, 100);
    return route.fulfill({ json: {
      events, has_more: events.at(-1)!.id > 8, next_before: events.at(-1)!.id,
    } });
  });
  await page.goto("/tabletop-showcase?showcase=1&lab=1");
  await page.evaluate(async () => {
    const support = "/tests/support/session-outcomes.tsx";
    (await import(support)).mount();
  });
  const panel = page.getByRole("complementary", { name: "Game outcomes" });
  await panel.getByRole("button", { name: "Results · 100" }).click();
  await expect(panel).toContainText("Partial roll · 400 loaded");
  await expect(panel.getByRole("button", { name: "Replay animation" })).toHaveCount(0);
  expect(before).toEqual([533, 433, 333, 233]);
  await panel.getByRole("button", { name: "Load earlier rolls" }).click();
  await expect(panel).toContainText("Partial roll · 500 loaded");
  await panel.getByRole("button", { name: "Load earlier rolls" }).click();
  await expect(panel).toContainText("525 results");
  await expect(panel.locator("svg")).toHaveCount(0);
  const totals = panel.getByRole("group", { name: "Distribution" });
  await expect(totals.locator("div")).toHaveCount(12);
  await expect(totals).toContainText("Effective 1 ·");
  await panel.getByRole("button", { name: "Next totals" }).press("Enter");
  await expect(totals).toContainText("Effective 13 ·");
  await panel.locator("summary").press("Enter");
  await expect(panel.getByRole("listitem")).toHaveCount(12);
  expect(before).toEqual([533, 433, 333, 233, 133, 33]);
});

test("@interaction-lab a failed older read still drains the queued reconnect", async ({ page }) => {
  const coin = (id: number) => ({ id, result_v1: { event_id: id, group: "flip-" + id, revision: id,
    actor: "A", stage: "committed", audience: "public", kind: "coin", won: id === 5 } });
  let release!: () => void;
  const blocked = new Promise<void>(resolve => { release = resolve; });
  const cursors: string[] = [];
  await page.route("**/api/v1/games/sample/events**", async route => {
    const url = new URL(route.request().url());
    if (url.searchParams.has("before")) {
      cursors.push("older");
      await blocked;
      return route.fulfill({ status: 503, json: { detail: "Interrupted" } });
    }
    if (url.searchParams.has("after")) {
      cursors.push("after " + url.searchParams.get("after"));
      return route.fulfill({ json: { events: [coin(5), coin(6)], next_after: 6, has_more: false } });
    }
    return route.fulfill({ json: { events: [coin(5)], next_before: 5, has_more: true } });
  });
  await page.goto("/tabletop-showcase?showcase=1&lab=1");
  await page.evaluate(async () => {
    const support = "/tests/support/session-outcomes.tsx";
    (await import(support)).mount();
  });
  const panel = page.getByRole("complementary", { name: "Game outcomes" });
  await panel.getByRole("button", { name: "Results · 1" }).click();
  await panel.getByRole("button", { name: "Load earlier activity" }).click();
  await expect.poll(() => cursors).toEqual(["older"]);
  await page.getByRole("button", { name: "Reconnect", exact: true }).click();
  release();
  await expect(panel).toContainText("2 / 2");
  await expect(panel).toContainText("Lost");
  await expect(panel.getByRole("button", { name: "Retry history" })).toBeVisible();
  await expect(panel.locator(".outcome-toss")).toHaveCount(0);
  expect(cursors).toEqual(["older", "after 5"]);
});

test("@interaction-lab recovery retries the correct cursor on both sides of history", async ({ page }) => {
  const row = (id: number) => ({ id, result_v1: { event_id: id, group: "flip-" + id,
    actor: "B", stage: "committed", audience: "public", revision: id, kind: "coin", won: id % 2 === 0 } });
  const seen: string[] = [];
  await page.route("**/api/v1/games/sample/events**", route => {
    const url = new URL(route.request().url());
    const before = url.searchParams.get("before");
    const key = before ? "before " + before : url.pathname.endsWith("/history") ? "latest" : "after " + url.searchParams.get("after");
    const fail = !seen.includes(key);
    seen.push(key);
    if (fail) return route.fulfill({ status: 503, json: { detail: "Interrupted" } });
    const id = before ? 1 : key === "latest" ? 2 : 3;
    return route.fulfill({ json: { events: [row(id)], next_before: id, next_after: id, has_more: id === 2 } });
  });
  await page.goto("/tabletop-showcase?showcase=1&lab=1");
  await page.evaluate(async () => {
    const support = "/tests/support/session-outcomes.tsx";
    (await import(support)).mount();
  });
  const panel = page.getByRole("complementary", { name: "Game outcomes" });
  const retry = panel.getByRole("button", { name: "Retry history" });
  await panel.getByRole("button", { name: "Results unavailable" }).click();
  await retry.click();
  await expect(panel).toContainText("Won");
  await panel.getByRole("button", { name: "Load earlier activity" }).click();
  await retry.click();
  await expect(panel).toContainText("2 / 2");
  await page.getByRole("button", { name: "Reconnect", exact: true }).click();
  await retry.click();
  await expect(panel).toContainText("3 / 3");
  await expect(panel).toContainText("Lost");
  expect(seen).toEqual(["latest", "latest", "before 2", "before 2", "after 2", "after 2"]);
});
