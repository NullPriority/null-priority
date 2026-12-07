import { expect, test } from "@playwright/test";

import { driveTo, startPlaytestPod } from "./support/playtest";
import { openGameMenu } from "./support/startup";

test("@browser-lifecycle private response times show only the current account's recorded actions", async ({ browser }, info) => {
  test.setTimeout(165_000);
  const deck = { commander: "Yargle and Multani", cards: "99 Swamp" };
  const { contexts, pages: [host, other] } = await startPlaytestPod(
    browser, [deck, deck], 84222, undefined, undefined,
    (page) => page.route("**/api/v1/cards/*/image?*", (route) => route.abort()),
    async (page) => { await page.getByRole("combobox", { name: "Table visibility" }).selectOption("invite"); },
  );
  const outsiderContext = await browser.newContext();
  contexts.push(outsiderContext);
  try {
    const gameId = await host.locator(".game-shell").getAttribute("data-game-id");
    expect(gameId).toBeTruthy();
    await driveTo([host, other], host.getByTestId("action-pass"), info, "Reach turn-one priority");
    await openGameMenu(host);
    await host.getByTestId("action-concede").click();
    await host.getByTestId("choice-dialog").getByTestId("submit-choice").click();
    await expect(other.getByTestId("game-over-banner")).toContainText("Seat B wins");

    await Promise.all([host, other].map(async (page) => {
      await page.getByRole("button", { name: "Leave room", exact: true }).click();
      await expect(page.getByRole("link", { name: "Your profile", exact: true })).toBeVisible();
      await page.getByRole("link", { name: "Your profile", exact: true }).click();
    }));
    const yourTimes = (page: typeof host) => page.getByRole("region", { name: "Your response times", exact: true });
    for (const page of [host, other]) {
      await expect(yourTimes(page).getByRole("combobox", { name: "Match", exact: true })).toHaveValue(gameId!);
      await expect(yourTimes(page).getByRole("heading", { name: /^Opening hands ·/ })).toBeVisible();
      await expect(yourTimes(page).getByText("Keep opening hand", { exact: true })).toBeVisible();
    }
    await expect(yourTimes(host).getByRole("heading", { name: /^Turn 1 ·/ })).toBeVisible();
    await expect(yourTimes(host).getByText("Concede", { exact: true })).toBeVisible();
    await expect(yourTimes(other).getByText("Concede", { exact: true })).toHaveCount(0);

    const outsider = await outsiderContext.newPage();
    await outsider.goto("/");
    await outsider.getByTestId("display-name").fill("Timing outsider");
    await outsider.getByTestId("create-guest").click();
    await outsider.getByRole("link", { name: "Your profile", exact: true }).click();
    await expect(yourTimes(outsider).getByText("Recorded matches you play appear here.")).toBeVisible();
    const denied = await outsider.evaluate(async (id) => {
      const path = "/api/v1/me/response-times/" + id;
      const tab = sessionStorage.getItem("commander-browser-tab") ?? "";
      return (await fetch(path, { headers: { "X-Commander-Tab": tab }, credentials: "same-origin" })).status;
    }, gameId);
    expect(denied).toBe(404);
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});

test("@browser-lifecycle game performance drills into measured calls and sampled stack frames", async ({ page }) => {
  const guest = { guest_id: "f".repeat(32), display_name: "Performance operator", expires_at: "2099-01-01" };
  const captured = "a".repeat(32);
  const historical = "b".repeat(32);
  const at = "2026-12-07T18:00:00Z";
  const profile = { guest, stats: { games: 0, wins: 0, losses: 0, draws: 0 }, games: [],
    lifetime: { completed: 0, wins: 0, losses: 0, draws: 0, pending: 0, unavailable: 0, aborted: 0, unfinished: 0 } };
  const timing = {
    id: 18, turn: 3, revision: 54, kind: "command", at_ms: Date.parse(at), queue_ms: 23, wall_ms: 220,
    phases: [
      { name: "Rules execution", wall_ms: 120, cpu_ms: 80, unmapped_samples: 1,
        spans: [{ name: "Apply rules action", wall_ms: 103, cpu_ms: 73, spans: [] }],
        stacks: [{ frames: ["quorune.service:command:458", "quorune.session:act:30"], samples: 5 }] },
      { name: "Persistence", wall_ms: 100, cpu_ms: 8, unmapped_samples: 0,
        spans: [{ name: "Write game record", wall_ms: 90, cpu_ms: 6, spans: [] }], stacks: [] },
    ],
  };
  await page.route("**/api/v1/**", route => {
    const url = new URL(route.request().url());
    const json = (payload: object) => route.fulfill({ json: payload });
    switch (url.pathname) {
      case "/api/v1/system": return json({ card_data: { ready: true } });
      case "/api/v1/me": return json({ guest });
      case "/api/v1/me/table-preferences": return json({ preferences: {} });
      case "/api/v1/me/profile": return json(profile);
      case "/api/v1/me/response-times": return json({ games: [] });
      case "/api/v1/me/game-performance": return json({ games: [
        { id: captured, status: "active", created_at: at, recorded: 1 },
        { id: historical, status: "complete", created_at: "2026-11-05T12:00:00Z", recorded: 0 },
      ] });
      case "/api/v1/me/game-performance/" + captured:
        return json(url.searchParams.has("before") ? { events: [], next_before: null } : { events: [timing], next_before: 18 });
      case "/api/v1/me/game-performance/" + historical: return json({ events: [], next_before: null });
      case "/api/v1/me/decks":
      case "/api/v1/public/decks":
      case "/api/v1/me/deck-follows": return json({ decks: [] });
      default: return route.fulfill({ status: 404, json: {} });
    }
  });
  await page.goto("/#/profile");
  const perf = page.getByRole("region", { name: "Game performance", exact: true });
  const graph = perf.getByRole("group", { name: "Interactive server performance flamegraph" });
  await expect(graph.getByRole("button", { name: "Queue wait · 23 ms" })).toBeVisible();
  await expect(graph.getByRole("button", { name: "Apply rules action · 103 ms" })).toBeVisible();
  await graph.getByRole("button", { name: "Persistence · 100 ms" }).click();
  await expect(perf.getByText(/8 ms running on its thread · 92 ms off-thread or waiting/)).toBeVisible();
  await perf.getByRole("button", { name: "Reset zoom" }).click();
  await perf.getByRole("combobox", { name: "Breakdown" }).selectOption("sampled");
  const functionBlock = graph.getByRole("button", { name: /quorune.session:act:30/ });
  await expect(functionBlock).toBeVisible();
  await perf.getByRole("searchbox", { name: "Highlight a function" }).fill("session");
  await expect(graph.getByRole("button", { name: /quorune.service:command:458/ })).toHaveAttribute("data-dim", "true");
  await perf.getByRole("combobox", { name: "Turn", exact: true }).selectOption("3");
  await expect(perf.getByRole("combobox", { name: "Flamegraph selection" })).toContainText("All 1 actions shown");
  await perf.getByRole("button", { name: "Earlier activity" }).click();
  await expect(perf.getByText("This game has no captured performance data.")).toBeVisible();
  await perf.getByRole("combobox", { name: "Game", exact: true }).selectOption(historical);
  await expect(perf.getByText("This game has no captured performance data.")).toBeVisible();
});
