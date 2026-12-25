import { expect, test, type Locator, type Page } from "@playwright/test";

import { clickMove, driveTo, projectedState, startPlaytestPod, startRulesPod } from "./support/playtest.ts";
import { driveUntil } from "./support/progress.ts";
import { openGameMenu } from "./support/startup.ts";

function historyRows(from: number, count: number) {
  return Array.from({ length: count }, (_, index) => ({
    id: from - index, code: from - index === 100 ? "priority.pass" : "stack.cast", actor: "A", importance: 1,
    summary: from - index === 100 ? "Routine pass" : "Recorded play " + (from - index),
  }));
}

function scrollToOlder(log: Locator, suppressScrollEvent = false) {
  return log.evaluate((scroller, suppress) => {
    if (suppress) {
      scroller.addEventListener("scroll", (event) => event.stopImmediatePropagation(), { capture: true, once: true });
    }
    scroller.scrollTop = scroller.scrollHeight;
  }, suppressScrollEvent);
}

test("@browser-lifecycle recovers older results from the game menu without opening the log", async ({ browser }) => {
  test.setTimeout(120_000);
  const deck = { commander: "Yargle and Multani", cards: "99 Swamp" };
  const { contexts, pages: [host] } = await startPlaytestPod(browser, [deck, deck], 92118);
  try {
    const gameId = await host.locator(".game-shell").getAttribute("data-game-id");
    const cursors: (string | null)[] = [];
    await host.route("**/games/" + gameId + "/events/history?**", route => {
      const before = new URL(route.request().url()).searchParams.get("before");
      cursors.push(before);
      const coin = { id: 5, result_v1: { event_id: 5, group: "flip-5", revision: 1,
        actor: "A", stage: "committed", audience: "public", kind: "coin", won: true } };
      return route.fulfill({ json: before === null
        ? { events: historyRows(150, 100), next_before: 51, has_more: true }
        : { events: [coin], next_before: 5, has_more: false } });
    });
    await openGameMenu(host);
    expect(cursors).toEqual([]);
    await host.getByRole("button", { name: "Recent results" }).click();
    const panel = host.getByRole("complementary", { name: "Game outcomes" });
    await expect(panel).toContainText("No results in this activity.");
    await panel.getByRole("button", { name: "Load earlier activity" }).click();
    await expect(panel).toContainText("Won");
    await expect(panel.locator(".outcome-toss")).toHaveCount(0);
    expect(cursors).toEqual([null, "51"]);
    await panel.getByRole("button", { name: "Hide results" }).press("Escape");
    await expect(host.getByTestId("open-game-menu")).toBeFocused();
    await expect(panel).toHaveCount(0);
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-lifecycle opens the full game log newest-first and scrolls to the beginning", async ({ browser }) => {
  test.setTimeout(120_000);
  const deck = { commander: "Yargle and Multani", cards: "99 Swamp" };
  const { contexts, pages: [host] } = await startPlaytestPod(browser, [deck, deck], 92117);
  try {
    const gameId = (await host.locator(".game-shell").getAttribute("data-game-id"))!;
    const base = "/api/v1/games/" + gameId + "/events";
    const cursors: Array<string | null> = [];
    let hasNew = false;
    let olderUnavailable = true;
    await host.route("**" + base + "/history?**", async (route) => {
      const before = new URL(route.request().url()).searchParams.get("before");
      cursors.push(before);
      if (before !== null && olderUnavailable) {
        await route.fulfill({ status: 503, json: { detail: "History temporarily unavailable" } });
        return;
      }
      await route.fulfill({ json: before === null
        ? { events: historyRows(hasNew ? 151 : 150, 100), next_before: hasNew ? 52 : 51, has_more: true }
        : { events: historyRows(Number(before) - 1, Number(before) - 1), next_before: 1, has_more: false },
      });
    });
    await host.route("**" + base + "?**", async (route) => {
      const after = Number(new URL(route.request().url()).searchParams.get("after"));
      const events = hasNew && after === 150 ? historyRows(151, 1) : [];
      await route.fulfill({ json: { events, has_more: false, next_after: events[0]?.id ?? after } });
    });

    await openGameMenu(host);
    await host.getByTestId("open-recent-activity").click();
    const dialog = host.getByTestId("public-game-log");
    const fullLog = dialog.getByRole("list", { name: "Game events" });
    const publicRows = fullLog.getByTestId("public-log-entry");
    await expect(publicRows.first()).toHaveAttribute("data-event-id", "150");
    await expect(publicRows.last()).toHaveAttribute("data-event-id", "51");
    expect(cursors).toEqual([null]);
    await scrollToOlder(fullLog, true);
    await expect(dialog.getByRole("alert")).toBeVisible();
    // Keep the footer visible long enough to catch automatic re-observation.
    await new Promise((resolve) => setTimeout(resolve, 500));
    expect(cursors).toEqual([null, "51"]);
    olderUnavailable = false;
    await fullLog.getByRole("button", { name: "Load older events" }).click();
    await expect(dialog.getByRole("alert")).toHaveCount(0);
    await expect(publicRows.last()).toHaveAttribute("data-event-id", "1");
    await expect(fullLog.getByText("Beginning of game")).toBeVisible();
    expect(cursors).toEqual([null, "51", "51"]);

    hasNew = true;
    await dialog.getByTestId("refresh-public-log").click();
    await expect(publicRows.first()).toHaveAttribute("data-event-id", "151");
    await expect(fullLog.getByText("Routine pass")).toBeVisible();
    await expect(publicRows).toHaveCount(151);
    const routine = dialog.getByRole("checkbox", { name: "Show routine entries" });
    await routine.uncheck();
    await expect(fullLog.getByText("Routine pass")).toHaveCount(0);
    await expect(publicRows).toHaveCount(150);
    await dialog.getByRole("button", { name: "Back to table", exact: true }).click();
    await openGameMenu(host);
    await host.getByTestId("open-recent-activity").click();
    await expect(publicRows.first()).toHaveAttribute("data-event-id", "151");
    await expect.poll(() => fullLog.evaluate((scroller) => scroller.scrollTop)).toBe(0);
    await dialog.getByRole("button", { name: "Back to table", exact: true }).click();

    await openGameMenu(host);
    await host.getByTestId("open-recent-activity").click();
    await expect(publicRows.first()).toHaveAttribute("data-event-id", "151");
    await expect.poll(() => fullLog.evaluate((scroller) => scroller.scrollTop)).toBe(0);
    await scrollToOlder(fullLog);
    await expect(fullLog.getByText("Beginning of game")).toBeVisible();
    await expect(fullLog.locator('[data-event-id="1"]')).toContainText("Recorded play 1");
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});

for (const viewport of [{ width: 1366, height: 768 }, { width: 1920, height: 1080 }]) {
  test(`@browser-lifecycle @T11 keeps table actions and a detached public log usable at ${viewport.width}`, async ({ browser }, info) => {
    test.setTimeout(120_000);
    const deck = { commander: "Yargle and Multani", cards: "99 Swamp" };
    const streams = new Map<Page, number>();
    const { contexts, pages } = await startRulesPod(browser, [deck, deck], 92119, viewport, undefined,
      page => page.on("websocket", socket => {
        if (new URL(socket.url()).pathname.endsWith("/stream")) streams.set(page, (streams.get(page) ?? 0) + 1);
      }), undefined, ["/tabletop", "/"]);
    const [host] = pages;
    try {
      const gameId = (await host.locator(".game-shell").getAttribute("data-game-id"))!;
      const endpoint = "/api/v1/games/" + gameId + "/events";
      let hasNew = false;
      await host.route("**" + endpoint + "/history?**", async route => {
        const before = new URL(route.request().url()).searchParams.get("before");
        const rows = historyRows(150, 100).map(row => row.id === 149
          ? { ...row, private: true, summary: "Fixture-only private activity" } : row);
        const packet = before === null
          ? { events: rows, next_before: 51, has_more: true }
          : { events: historyRows(Number(before) - 1, Number(before) - 1), next_before: 1, has_more: false };
        await route.fulfill({ json: packet });
      });
      await host.route("**" + endpoint + "?**", async route => {
        const after = Number(new URL(route.request().url()).searchParams.get("after"));
        const events = hasNew && after === 150 ? historyRows(151, 1) : [];
        await route.fulfill({ json: { events, has_more: false, next_after: events[0]?.id ?? after } });
      });

      const pass = host.getByTestId("action-pass");
      await driveTo(pages, pass, info, "Find an issued local priority pass");
      await openGameMenu(host);
      await host.getByTestId("open-recent-activity").click();
      const fullscreen = host.getByTestId("public-game-log");
      await expect(fullscreen.getByTestId("public-log-entry").first()).toHaveAttribute("data-event-id", "150");
      await expect(fullscreen.getByText("Fixture-only private activity")).toHaveCount(0);
      const open = fullscreen.getByRole("button", { name: "Open log in window", exact: true });
      await host.evaluate(() => {
        const original = window.open;
        window.open = () => { window.open = original; return null; };
      });
      await open.click();
      await expect(fullscreen.getByRole("status")).toContainText("Allow pop-ups");
      const opened = host.waitForEvent("popup");
      await open.click();
      const popup = await opened;
      const publicLog = popup.getByTestId("public-game-log");
      const feed = publicLog.getByRole("list", { name: "Game events" });
      const publicRows = feed.getByTestId("public-log-entry");
      await expect(fullscreen).toHaveCount(0);
      await expect(pass).toBeEnabled();
      await expect(publicRows.first()).toHaveAttribute("data-event-id", "150");
      await expect(publicLog.getByText("Fixture-only private activity")).toHaveCount(0);
      await scrollToOlder(feed);
      await expect(publicRows.last()).toHaveAttribute("data-event-id", "1");
      await expect(feed.getByText("Beginning of game")).toBeVisible();
      await scrollToOlder(feed);
      await expect(publicRows.last()).toBeInViewport();

      const anchor = await feed.evaluate(scroller => {
        const top = scroller.getBoundingClientRect().top;
        const row = [...scroller.querySelectorAll<HTMLElement>("[data-event-id]")]
          .find(candidate => candidate.getBoundingClientRect().bottom > top)!;
        return { id: row.dataset.eventId, offset: row.getBoundingClientRect().top - top };
      });
      expect(Number(anchor.id)).toBeLessThan(150);
      hasNew = true;
      await clickMove(host, pass);
      await expect(publicRows.first()).toHaveAttribute("data-event-id", "151");
      await expect(publicRows.last()).toBeInViewport();
      await expect.poll(() => feed.evaluate((scroller, saved) => {
        const row = scroller.querySelector<HTMLElement>(`[data-event-id="${saved.id}"]`)!;
        return Math.abs(row.getBoundingClientRect().top - scroller.getBoundingClientRect().top - saved.offset);
      }, anchor)).toBeLessThanOrEqual(2);
      await publicLog.getByRole("button", { name: "Latest", exact: true }).click();
      await expect.poll(() => feed.evaluate(scroller => scroller.scrollTop)).toBe(0);
      const closing = popup.waitForEvent("close");
      await publicLog.getByRole("button", { name: "Close", exact: true }).click().catch(error => {
        if (!popup.isClosed()) throw error;
      });
      await closing;
      expect(streams.get(host)).toBe(1);
    } finally {
      await Promise.all(contexts.map(context => context.close()));
    }
  });
}

test("@browser-rules @T11 shows actual plays, the target, and the counter outcome in the public log", async ({ browser }, info) => {
  test.setTimeout(150_000);
  const { contexts, pages } = await startRulesPod(browser, [
    { commander: "Yargle and Multani", cards: "1 Sol Ring\n98 Swamp" },
    { commander: "Mishra, Eminent One", cards: "1 An Offer You Can't Refuse\n98 Island" },
  ], 323, { width: 1366, height: 768 }, undefined, undefined, undefined, ["/", "/tabletop"]);
  const [caster, responder] = pages;
  try {
    const casterHand = caster.getByTestId("tabletop-hand");
    const usesMeridian = await casterHand.isVisible();
    const casterOffer = (name: string, action: "play-land" | "cast") => usesMeridian
      ? casterHand.locator("button[data-playable]")
        .and(casterHand.getByRole("button", { name: new RegExp("^" + name + ", A · Hand") })).first()
      : caster.getByTestId("decision-panel").locator(`[data-testid^="action-${action}:"]`)
        .filter({ hasText: name }).first();
    const swamp = casterOffer("Swamp", "play-land");
    const island = responder.getByTestId("tabletop-hand").locator("button[data-playable]")
      .and(responder.getByRole("button", { name: /^Island, B · Hand/ })).first();
    const ring = casterOffer("Sol Ring", "cast");
    const counter = responder.getByTestId("tabletop-hand").locator("button[data-playable]")
      .and(responder.getByRole("button", { name: /^An Offer You Can't Refuse, B · Hand/ }));
    for (const [page, offer, card] of [[caster, swamp, "Swamp"], [responder, island, "Island"], [caster, ring, "Sol Ring"]] as const) {
      await driveTo(pages, offer, info, "Reach the issued " + card + " offer");
      await clickMove(page, offer);
    }
    await driveTo(pages, counter, info, "Reach the issued counterspell offer");
    await counter.click();
    await expect(counter).toHaveAttribute("data-latched", "true");
    await counter.click();
    await responder.getByTestId("stack-panel").getByRole("button", { name: "Select Sol Ring" }).click();
    const draft = responder.getByTestId("public-action-draft");
    await clickMove(responder, draft.getByTestId("submit-choice"));
    await driveUntil(pages, async () => {
      const board = (await projectedState(caster)).players.A.bf as Array<{ n?: string }>;
      return board.filter(card => card.n === "Treasure Token").length === 2;
    }, info, { label: "Resolve the counterspell and create two Treasures", overallMs: 30_000, noProgressMs: 10_000 });

    const liveFeed = responder.getByRole("list", { name: "Recent activity" });
    const liveCreated = liveFeed.locator("li[data-event-id]").filter({ hasText: "Created 2 Treasure tokens." });
    await expect(liveCreated.locator(".activity-source")).toHaveText("An Offer You Can't Refuse");
    await expect(liveCreated.getByText("Seat A", { exact: true })).toBeVisible();

    await openGameMenu(responder);
    await responder.getByTestId("open-recent-activity").click();
    const fullscreen = responder.getByTestId("public-game-log");
    const opened = responder.waitForEvent("popup");
    await fullscreen.getByRole("button", { name: "Open log in window", exact: true }).click();
    const popup = await opened;
    const log = popup.getByTestId("public-game-log");
    const routine = log.getByRole("checkbox", { name: "Show routine entries" });
    await expect(routine).not.toBeChecked();
    for (const summary of ["Played Swamp.", "Played Island.", "Tapped Island for 1 blue mana.", "Cast Sol Ring."]) {
      await expect(log.getByText(summary, { exact: true })).toBeVisible();
    }
    await expect(log.getByText(/Cast An Offer You Can't Refuse.*Sol Ring/)).toBeVisible();
    const countered = log.getByTestId("public-log-entry").filter({ hasText: "Sol Ring was countered" });
    await expect(countered.locator(".activity-source")).toHaveText("An Offer You Can't Refuse");
    const created = log.getByTestId("public-log-entry").filter({ hasText: "Created 2 Treasure tokens." });
    await expect(created.locator(".activity-source")).toHaveText("An Offer You Can't Refuse");
    await expect(created.getByText("Seat A", { exact: true })).toBeVisible();
    await expect(log.getByText(/Turn \d+ · [AB] · Main Phase 1/)).toHaveCount(0);
    await expect(log.getByText(/combat phase ended|completed cleanup/i)).toHaveCount(0);
    const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
    if (evidence) {
      await liveFeed.screenshot({ path: [evidence, info.project.name + "-live-activity.png"].join("/"), animations: "disabled" });
      await log.screenshot({ path: [evidence, info.project.name + "-complete-log.png"].join("/"), animations: "disabled" });
    }
    await routine.check();
    await expect(log.getByText(/Turn \d+ · [AB] · Main Phase 1/).first()).toBeVisible();
    await expect(log.getByText(/combat phase ended|completed cleanup/i).first()).toBeVisible();
    await expect(log.getByText(/\d+:[a-z_]+\/[a-z_]+\./)).toHaveCount(0);
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});
