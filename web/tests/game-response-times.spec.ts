import { expect, test } from "@playwright/test";

import { driveTo, startPlaytestPod } from "./support/playtest";
import { openGameMenu } from "./support/startup";

test("@browser-lifecycle private response times remain account-scoped while the profile panel is disabled", async ({ browser }, info) => {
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
    const timing = (page: typeof host) => page.evaluate(async (id) => {
      const module = "/src/api.ts";
      const { request } = await import(module);
      return request("/api/v1/me/response-times/" + id);
    }, gameId) as Promise<{ turns: { turn: number; actions: { action: string }[] }[] }>;
    for (const page of [host, other]) {
      await expect(page.getByRole("region", { name: "Your response times", exact: true })).toHaveCount(0);
      const turns = (await timing(page)).turns;
      expect(turns.find(turn => turn.turn === 0)?.actions.map(action => action.action)).toContain("keep");
      expect(turns.flatMap(turn => turn.actions.map(action => action.action)).includes("concede")).toBe(page === host);
    }

    const outsider = await outsiderContext.newPage();
    await outsider.goto("/");
    await outsider.getByTestId("display-name").fill("Timing outsider");
    await outsider.getByTestId("create-guest").click();
    await outsider.getByRole("link", { name: "Your profile", exact: true }).click();
    await expect(outsider.getByRole("region", { name: "Your response times", exact: true })).toHaveCount(0);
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

test("@browser-lifecycle only administrators can open game performance and drill into captures", async ({ page }) => {
  const guest = { guest_id: "f".repeat(32), display_name: "Performance operator", expires_at: "2099-01-01" };
  const captured = "a".repeat(32);
  const historical = "b".repeat(32);
  const at = "2026-12-07T18:00:00Z";
  const profile = { guest, stats: { games: 0, wins: 0, losses: 0, draws: 0 }, games: [],
    lifetime: { completed: 0, wins: 0, losses: 0, draws: 0, pending: 0, unavailable: 0, aborted: 0, unfinished: 0 } };
  const timing = {
    id: 18, turn: 3, revision: 54, kind: "command", at_ms: Date.parse(at), queue_ms: 23, wall_ms: 220,
    response: { automated: true, browser_ms: 44, browser_render_ms: 30,
      ready_to_receive_ms: 158, server_to_stream_ms: 60, request_intake_ms: 19,
      stream_schedule_ms: 3, stream_observation_ms: 49, stream_preparation_ms: 8 },
    phases: [
      { name: "Rules execution", wall_ms: 120, cpu_ms: 80, unmapped_samples: 1,
        spans: [{ name: "Apply rules action", wall_ms: 103, cpu_ms: 73, spans: [] }],
        stacks: [{ frames: ["quorune.service:command:458", "quorune.session:act:30"], samples: 5 }] },
      { name: "Persistence", wall_ms: 100, cpu_ms: 8, unmapped_samples: 0,
        spans: [{ name: "Write game record", wall_ms: 90, cpu_ms: 6, spans: [] }], stacks: [] },
    ],
  };
  let administrator = false;
  let performanceRequests = 0;
  await page.route("**/api/v1/**", route => {
    const url = new URL(route.request().url());
    const json = (payload: object) => route.fulfill({ json: payload });
    switch (url.pathname) {
      case "/api/v1/system": return json({ card_data: { ready: true } });
      case "/api/v1/me": return json({ guest });
      case "/api/v1/me/table-preferences": return json({ preferences: {} });
      case "/api/v1/me/profile": return json(profile);
      case "/api/v1/me/permissions": return json({
        permissions: administrator ? ["admin.manage_roles", "match.performance"] : ["account.read", "match.performance"],
        has_match_roles: false,
      });
      case "/api/v1/admin/game-performance":
        performanceRequests++;
        return json({ games: [
        { id: captured, status: "active", created_at: at, recorded: 1 },
        { id: historical, status: "complete", created_at: "2026-11-05T12:00:00Z", recorded: 0 },
      ] });
      case "/api/v1/admin/game-performance/" + captured:
        return json(url.searchParams.has("before") ? { events: [], next_before: null } : { events: [timing], next_before: 18 });
      case "/api/v1/admin/game-performance/" + historical: return json({ events: [], next_before: null });
      case "/api/v1/me/decks":
      case "/api/v1/public/decks":
      case "/api/v1/me/deck-follows": return json({ decks: [] });
      default: return route.fulfill({ status: 404, json: {} });
    }
  });
  const perf = page.getByRole("region", { name: "Game performance", exact: true });
  await page.goto("/#/admin/performance");
  await expect(page.getByText("You don’t have access to game performance.", { exact: true })).toBeVisible();
  await expect(perf).toHaveCount(0);
  expect(performanceRequests).toBe(0);

  administrator = true;
  await page.goto("/#/profile");
  await page.reload();
  await expect(page.getByRole("heading", { name: guest.display_name, exact: true })).toBeVisible();
  await expect(perf).toHaveCount(0);
  expect(performanceRequests).toBe(0);
  await page.getByRole("link", { name: "Administration", exact: true }).click();
  await page.getByRole("link", { name: "Game performance", exact: true }).click();
  const graph = perf.getByRole("group", { name: "Interactive server performance flamegraph" });
  await expect(perf.locator("dl")).toContainText("Captures selected");
  await perf.getByRole("button", { name: "Select slowest capture" }).click();
  await expect(perf.getByRole("combobox", { name: "Flamegraph selection" })).toHaveValue("18");
  await expect(graph.getByRole("button", { name: "Queue wait · 23 ms" })).toBeVisible();
  await perf.getByText("Recorded activity", { exact: true }).click();
  await expect(perf.getByRole("columnheader", { name: "HTTP intake" })).toBeVisible();
  await expect(perf.getByRole("columnheader", { name: "Delivery estimate" })).toBeVisible();
  await expect(perf.getByRole("cell", { name: "5 ms", exact: true }))
    .toHaveAttribute("title", /stream serialization and delivery/);
  await expect(perf.getByRole("cell", { name: "19 ms", exact: true })).toBeVisible();
  await expect(perf.getByRole("cell", { name: "60 ms", exact: true }))
    .toHaveAttribute("title", "Before stream 3 ms · Actor observation 49 ms · Stream setup 8 ms");
  await perf.getByText("Recorded activity", { exact: true }).click();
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
  await expect(perf.getByRole("combobox", { name: "Flamegraph selection" })).toContainText("All captured activity (1)");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(graph).toBeVisible();
  expect(await perf.evaluate(panel => panel.scrollWidth <= panel.clientWidth + 1)).toBe(true);
  await perf.getByRole("button", { name: "Earlier activity" }).click();
  await expect(perf.getByText("This game has no captured performance data.")).toBeVisible();
  await perf.getByRole("combobox", { name: "Game", exact: true }).selectOption(historical);
  await expect(perf.getByText("This game has no captured performance data.")).toBeVisible();
});
