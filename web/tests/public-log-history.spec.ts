import { expect, test, type Locator } from "@playwright/test";

import { startPlaytestPod } from "./support/playtest";
import { openGameMenu } from "./support/startup";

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

test("@browser-lifecycle opens public and expanded activity logs newest-first and scrolls to the beginning", async ({ browser }) => {
  test.setTimeout(120_000);
  const deck = { commander: "Yargle and Multani", cards: "99 Swamp" };
  const { contexts, pages: [host] } = await startPlaytestPod(browser, [deck, deck], 92117);
  try {
    const gameId = (await host.locator(".game-shell").getAttribute("data-game-id"))!;
    const base = "/api/v1/games/" + gameId + "/events";
    const cursors: Array<string | null> = [];
    let hasNew = false;
    await host.route("**" + base + "/history?**", async (route) => {
      const before = new URL(route.request().url()).searchParams.get("before");
      cursors.push(before);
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
    await host.getByTestId("open-public-log").click();
    const dialog = host.getByTestId("public-game-log");
    const fullLog = dialog.getByRole("list", { name: "Public events" });
    const publicRows = fullLog.getByTestId("public-log-entry");
    await expect(publicRows.first()).toHaveAttribute("data-event-id", "150");
    await expect(publicRows.last()).toHaveAttribute("data-event-id", "51");
    expect(cursors).toEqual([null]);
    await scrollToOlder(fullLog, true);
    await expect(publicRows.last()).toHaveAttribute("data-event-id", "1");
    await expect(fullLog.getByText("Beginning of game")).toBeVisible();
    expect(cursors).toEqual([null, "51"]);

    hasNew = true;
    await dialog.getByTestId("refresh-public-log").click();
    await expect(publicRows.first()).toHaveAttribute("data-event-id", "151");
    await expect(publicRows).toHaveCount(150);
    await expect(fullLog.getByText("Routine pass")).toHaveCount(0);
    const routine = dialog.getByRole("checkbox", { name: "Show routine entries" });
    await routine.check();
    await expect(fullLog.getByText("Routine pass")).toBeVisible();
    await expect(publicRows).toHaveCount(151);
    await routine.uncheck();
    await dialog.getByRole("button", { name: "Close", exact: true }).click();
    await openGameMenu(host);
    await host.getByTestId("open-public-log").click();
    await expect(publicRows.first()).toHaveAttribute("data-event-id", "151");
    await expect.poll(() => fullLog.evaluate((scroller) => scroller.scrollTop)).toBe(0);
    await dialog.getByRole("button", { name: "Close", exact: true }).click();

    await openGameMenu(host);
    await host.getByTestId("open-recent-activity").click();
    const expanded = host.getByRole("dialog", { name: "Recent activity" });
    const activity = expanded.getByRole("list", { name: "Recent activity" });
    await expect(activity.locator("[data-event-id]").first()).toHaveAttribute("data-event-id", "151");
    await expect.poll(() => activity.evaluate((scroller) => scroller.scrollTop)).toBe(0);
    await scrollToOlder(activity);
    await expect(activity.getByText("Beginning of game")).toBeVisible();
    await expect(activity.locator('[data-event-id="1"]')).toContainText("Recorded play 1");
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
