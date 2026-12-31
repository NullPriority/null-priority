import { expect, test } from "@playwright/test";

import { driveTo, startPlaytestPod } from "./support/playtest.ts";
import { openGameMenu } from "./support/startup.ts";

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
      { name: "Rules execution", wall_ms: 120, cpu_ms: 80, mapped_samples: 11, unmapped_samples: 1,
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
  await expect(functionBlock).toHaveAccessibleName(/quorune.session:act:30 · 110 ms/);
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

test("@browser-lifecycle dashboard restricts access and compares measured and estimated usage", async ({ page }) => {
  const guest = { guest_id: "f".repeat(32), display_name: "Site operator", expires_at: "2099-01-01" };
  const at = "2026-12-10T11:45:00Z";
  let granted = false, requests = 0;
  const measured = { estimated_tokens: 0, measured_tokens: 600, uncached_tokens: 200,
    cached_input_tokens: 400, output_tokens: 30, measured_calls: 4, tokens_per_turn: 60 };
  await page.route("**/api/v1/**", route => {
    const send = (json: object) => route.fulfill({json});
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return send({card_data:{ready:true}});
      case "/api/v1/me": return send({guest});
      case "/api/v1/me/permissions": return send({permissions: granted ? ["account.read","admin.manage_roles"] : ["account.read"], has_match_roles:false});
      case "/api/v1/admin/dashboard":
        requests++;
        if (requests === 2) return route.fulfill({status:403,json:{}});
        return send({as_of:at,online_window_seconds:90,
          controls:{closed:false,frozen:false,match_limit:20,slots_used:1,can_edit_match_limit:false,
            can_pause_matches:false,can_resume_matches:false},
          totals:{accounts:2,online:1,active:1,paused:0,lobbies:1,completed_24h:2,aborted_24h:0},
          users:[{name:"Ellis",last_login:at,last_seen:at,online:true},{name:"Jordan",last_login:null,last_seen:null,online:false}],
          games:[{id:"livegame",format:"Commander",seats:4,status:"active",revision:30,updated_at:at,ai_seats:3}],
          lobbies:[{id:"lobby",host:"Friends",format:"Duel",visibility:"invite",occupied:1,seats:2,created_at:at}],
          benchmark:"Sample benchmark",
          ai_activity:[
            {...measured,kind:"game",game_id:"ready",seat:"D",label:"Pilot D",at,model:"Astra",reasoning_effort:"high",ultrafast:true,matched:true,uncached_tokens:null,cached_input_tokens:null,output_tokens:null,measured_calls:null},
            {...measured,kind:"primer",game_id:null,seat:null,label:"Old primer",at:"2026-11-05T12:00:00Z",model:"",reasoning_effort:"",ultrafast:null,matched:false,measured_tokens:null,uncached_tokens:null,estimated_tokens:700},
            {...measured,kind:"review",game_id:null,seat:null,label:"Deck check",at,model:"Sol",reasoning_effort:"low",ultrafast:false,matched:true},
          ],
          usage:[{...measured, game_id:"ready",ended_at:at,turns:10,seats:[{...measured,seat:"D",calls:5,threads:2,model:"Codex model",reasoning_effort:"high",ultrafast:true}]},
            {...measured,game_id:"older",ended_at:at,turns:10,measured_tokens:null,uncached_tokens:null,estimated_tokens:700,tokens_per_turn:70,seats:[]}]});
      default: return send({decks:[],preferences:{}});
    }
  });
  await page.goto("/#/admin/dashboard");
  await expect(page.getByText("You don’t have access to dashboard.")).toBeVisible();
  expect(requests).toBe(0);
  granted = true;
  await page.reload();
  const monitor = page.getByRole("region",{name:"Dashboard",exact:true});
  await expect(monitor.getByText("Ellis")).toBeVisible();
  const navigation = page.getByRole("navigation", {name:"Administration"});
  await expect(navigation.getByRole("link", { name:"People" })).toBeVisible();
  await expect(navigation.getByRole("link", { name:"Games", exact:true })).toHaveAttribute("href", "#/admin/matches");
  const controls = monitor.getByRole("region", {name:"Match controls"});
  await expect(controls.getByText(/1 of 20 game slots in use/)).toBeVisible();
  await expect(controls.locator("button, input")).toHaveCount(0);
  await monitor.getByLabel("Online only").check();
  await expect(monitor.getByText("Jordan")).toHaveCount(0);
  await expect(monitor.getByText("Estimated 700",{exact:false})).toHaveCount(0);
  await page.getByRole("link",{name:"Token usage",exact:true}).click();
  const usage = page.getByRole("region",{name:"Token usage",exact:true});
  const trend = usage.getByRole("figure",{name:"Measured turn trends"});
  await expect(trend).toContainText("60");
  await usage.getByLabel("Pilot count").selectOption("1");
  await usage.getByLabel("Turn metric").selectOption("fresh");
  await expect(trend).toContainText("20");
  await expect(usage.getByRole("region",{name:"Player presence"})).toHaveCount(0);
  for (const category of ["Game pilots","Primers","Deck reviews"]) {
    await expect(usage.getByRole("figure",{name:category+" by active day"})).toBeVisible();
  }
  await expect(usage.getByRole("figure",{name:"Tokens per review"})).toBeVisible();
  await expect(usage.getByRole("figure",{name:"Tokens per primer"})).toBeVisible();
  await expect(usage.getByText("Estimated 700",{exact:false})).toBeVisible();
  await usage.locator("summary").filter({hasText:"Measured 600"}).press("Enter");
  await expect(usage.getByText("Codex model")).toBeVisible();
  await expect(usage.getByRole("cell",{name:"200",exact:true})).toHaveCount(2);
  await usage.getByLabel("Activity type").selectOption("primer");
  await expect(usage.locator(".monitor-activity")).toHaveCount(1);
  await usage.locator(".monitor-activity summary").press("Enter");
  await expect(usage.getByText("Unmatched", {exact:true})).toBeVisible();
  await expect(usage.locator(".monitor-activity").getByText("Unknown",{exact:true})).toHaveCount(3);
  await usage.getByLabel("Activity period").selectOption("7");
  await expect(usage.getByText("No matching activity.")).toBeVisible();
  await usage.getByLabel("Activity type").selectOption("game");
  await usage.locator(".monitor-activity summary").click();
  await expect(usage.locator(".monitor-activity").getByText("On",{exact:true})).toBeVisible();
  await expect(usage.locator(".monitor-activity").getByText("Unknown",{exact:true})).toHaveCount(4);
  await page.setViewportSize({width:390,height:790});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await usage.getByRole("button",{name:"Refresh"}).click();
  await expect(usage.getByRole("alert")).toBeVisible();
  await expect(usage.getByText("Codex model")).toHaveCount(0);
});

test("@browser-lifecycle dashboard edits game capacity without pausing matches", async ({ page }) => {
  const guest = {guest_id:"e".repeat(32), display_name:"Operator", expires_at:"2099-01-01"};
  const writes: unknown[] = [];
  let limit = 20;
  let editable = true;
  let finishRefresh!: () => void;
  const afterRevocation = new Promise<void>(resolve => { finishRefresh = resolve; });
  await page.route("**/api/v1/**", async route => {
    const send = (json: object) => route.fulfill({json});
    const request = route.request();
    switch (new URL(request.url()).pathname) {
      case "/api/v1/system": return send({card_data:{ready:true}});
      case "/api/v1/me": return send({guest});
      case "/api/v1/me/permissions":
        return send({permissions:["admin.manage_roles","account.read","match.pause","match.resume"], has_match_roles:false});
      case "/api/v1/admin/dashboard":
        if (!editable) await afterRevocation;
        return send({as_of:"2026-12-10T11:45:00Z",online_window_seconds:90,
          controls:{closed:false,frozen:false,match_limit:limit,slots_used:3,can_edit_match_limit:editable,
            can_pause_matches:editable,can_resume_matches:editable},
          totals:{accounts:1,online:1,active:1,paused:1,lobbies:0,completed_24h:0,aborted_24h:0},
          users:[{name:"Ellis",last_login:null,last_seen:null,online:true}],
          games:[],lobbies:[],ai_activity:[],usage:[],benchmark:"Sample benchmark"});
      case "/api/v1/admin/match-limit":
        expect(request.method()).toBe("PUT");
        writes.push(request.postDataJSON());
        if (writes.length === 1) editable = false;
        if (!editable) return route.fulfill({status:403,json:{detail:"Permission revoked"}});
        limit = request.postDataJSON().match_limit;
        return send({match_limit:limit});
      case "/api/v1/admin/site-controls":
        throw new Error("Editing capacity must leave the emergency controls alone.");
      default: return send({decks:[],preferences:{}});
    }
  });
  await page.goto("/#/admin/dashboard");
  const panel = page.getByRole("region", {name:"Match controls"});
  const open = panel.getByRole("button", {name:"Manage all matches"});
  await open.click();
  await expect(panel.getByRole("button", {name:"Disable new matches"})).toBeEnabled();
  await expect(panel.getByRole("button", {name:"Pause all matches"})).toBeEnabled();
  const input = panel.getByRole("spinbutton", {name:"Maximum simultaneous games"});
  const save = panel.getByRole("button", {name:"Save limit"});
  await expect(input).toHaveValue("20");
  await expect(save).toBeDisabled();
  for (const invalid of ["", "0", "-1", "2.5", "2147483648"]) {
    await input.fill(invalid);
    await expect(save).toBeDisabled();
  }
  expect(writes).toHaveLength(0);
  await input.fill("2");
  const dashboard = page.getByRole("region", {name:"Dashboard",exact:true});
  await expect(dashboard.getByText("Ellis")).toBeVisible();
  await save.click();
  try {
    await expect(dashboard.getByRole("alert")).toContainText("Checking your access");
    await expect(panel).toHaveCount(0);
    await expect(dashboard.getByText("Ellis")).toHaveCount(0);
  } finally { finishRefresh(); }
  await expect(panel.getByText(/3 of 20 game slots in use/)).toBeVisible();
  await expect(panel.locator("button, input")).toHaveCount(0);
  expect(writes).toEqual([{match_limit:2}]);
  editable = true;
  await dashboard.getByRole("button", {name:"Refresh"}).click();
  await open.click();
  await expect(input).toHaveValue("20");
  await input.fill("2");
  await input.press("Enter");
  await expect(panel.getByText("Game limit saved.")).toBeVisible();
  await expect(panel.getByText(/3 games exceed the current limit of 2/)).toBeVisible();
  await expect(panel.getByText("No slots available for new matches.")).toBeVisible();
  await page.reload();
  await open.click();
  await expect(input).toHaveValue("2");
  await page.setViewportSize({width:390,height:790});
  await input.fill("35");
  await save.click();
  await expect(panel.getByText(/3 of 35 game slots in use/)).toBeVisible();
  await expect(panel.getByText("Matches are open.")).toBeVisible();
  expect(await panel.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
  expect(writes).toEqual([{match_limit:2}, {match_limit:2}, {match_limit:35}]);
});

test("@browser-lifecycle dashboard follows current pause and resume grants across refreshes", async ({ page }) => {
  const guest = {guest_id:"e".repeat(32), display_name:"Operator", expires_at:"2099-01-01"};
  const writes: unknown[] = [];
  let expired = false;
  let finishCheck!: () => void;
  const afterExpiry = new Promise<void>(resolve => { finishCheck = resolve; });
  const state = {closed:true, frozen:true, match_limit:20, slots_used:1,
    can_pause_matches:true, can_resume_matches:true, can_edit_match_limit:true, match_limit_upgrade_required:false};
  await page.route("**/api/v1/**", async route => {
    const send = (json: object) => route.fulfill({json});
    const request = route.request();
    switch (new URL(request.url()).pathname) {
      case "/api/v1/system": return send({card_data:{ready:true}});
      case "/api/v1/me": return send({guest});
      case "/api/v1/me/permissions":
        // Keep the navigation snapshot fixed while dashboard permissions change.
        return send({permissions:["admin.manage_roles","account.read","match.pause","match.resume"], has_match_roles:false});
      case "/api/v1/admin/dashboard":
        if (expired) {
          await afterExpiry;
          return route.fulfill({status:401,json:{detail:"Session expired"}});
        }
        return send({as_of:"2026-12-10T11:45:00Z",online_window_seconds:90,controls:state,
          totals:{accounts:1,online:1,active:0,paused:1,lobbies:0,completed_24h:0,aborted_24h:0},
          users:[],games:[],lobbies:[],ai_activity:[],usage:[],benchmark:"Sample benchmark"});
      case "/api/v1/admin/site-controls": {
        expect(request.method()).toBe("PUT");
        const body = request.postDataJSON();
        writes.push(body);
        if (expired) return route.fulfill({status:401,json:{detail:"Session expired"}});
        state.slots_used++;
        if (body.control === "frozen") state.frozen = body.enabled;
        if (body.control === "closed") state.closed = body.enabled;
        return send({failed:[]});
      }
      default: return send({decks:[],preferences:{}});
    }
  });
  await page.goto("/#/admin/dashboard");
  const monitor = page.getByRole("region", {name:"Dashboard",exact:true});
  const panel = monitor.getByRole("region", {name:"Match controls"});
  const open = panel.getByRole("button", {name:"Manage all matches"});
  const editor = panel.getByRole("spinbutton", {name:"Maximum simultaneous games"});
  const actions = panel.locator(".admin-actions button");
  const updated = async () => {
    await expect(panel).toContainText(state.slots_used + " of 20 game slots in use");
  };
  async function refresh(pause: boolean, resume: boolean, upgrade = false) {
    Object.assign(state, {can_pause_matches:pause, can_resume_matches:resume,
      can_edit_match_limit:pause && resume && !upgrade, match_limit_upgrade_required:upgrade});
    state.slots_used++;
    await monitor.getByRole("button", {name:"Refresh"}).click();
    await updated();
  }
  await open.click();
  await editor.fill("19");
  await expect(actions).toHaveText(["Lift start restriction","Release pause","Retry pause"]);
  await refresh(true, false);
  await open.click();
  await expect(actions).toHaveText(["Retry pause"]);
  await expect(editor).toHaveCount(0);
  page.once("dialog", dialog => dialog.accept());
  await actions.first().click();
  await expect.poll(() => writes.length).toBe(1);
  await updated();
  await refresh(false, true);
  await open.click();
  await expect(actions).toHaveText(["Lift start restriction","Release pause"]);
  await panel.getByRole("button", {name:"Release pause"}).click();
  await expect(actions).toHaveText(["Lift start restriction"]);
  await actions.first().click();
  await expect(panel.locator("button, input")).toHaveCount(0);
  await refresh(true, false);
  await open.click();
  await expect(actions).toHaveText(["Disable new matches","Pause all matches"]);
  await refresh(false, false);
  await expect(panel.locator("button, input")).toHaveCount(0);
  await refresh(true, true, true);
  await expect(panel.getByText(/Upgrade the server database/)).toBeVisible();
  await open.click();
  await expect(editor).toHaveCount(0);
  await expect(actions).toHaveText(["Disable new matches","Pause all matches"]);
  await refresh(true, true);
  await open.click();
  await expect(editor).toHaveValue("20");
  await expect(panel.getByText(/Upgrade the server database/)).toHaveCount(0);
  expired = true;
  await panel.getByRole("button", {name:"Disable new matches"}).click();
  try {
    await expect(monitor.getByRole("alert")).toContainText("Checking your access");
    await expect(panel).toHaveCount(0);
    await expect(monitor.getByRole("heading", {name:"Games in progress"})).toHaveCount(0);
  } finally { finishCheck(); }
  await expect(monitor.getByRole("alert")).toContainText("Couldn’t load site activity");
  await expect(panel).toHaveCount(0);
  expect(writes).toEqual([{control:"frozen",enabled:true}, {control:"frozen",enabled:false},
    {control:"closed",enabled:false}, {control:"closed",enabled:true}]);
});

test("@browser-lifecycle admin activity opens exact accounts and persists analytics widgets", async ({ page }) => {
  const guest = { guest_id:"a".repeat(32), display_name:"Operator", expires_at:"2099-01-01" };
  const profile = "b".repeat(32), account = "c".repeat(32);
  const now = "2026-12-16T18:00:00Z";
  const stats = {games:11, completed:8, abandoned:2, hosted:5, decks:6, published:2, following:2, liked:7, last_game:now};
  const users = [
    {name:"Alex", online:true, profile, stats, first_login:"2024-05-02T12:00:00Z", last_seen:now, last_login:now, discord_linked:true},
    {name:"Alex", online:false, profile:"e".repeat(32), stats:{...stats, decks:8}, first_login:"2023-05-02T12:00:00Z", last_seen:null, last_login:null},
    {name:"Cedar", online:false, profile:"f".repeat(32), stats:{...stats, decks:1, published:0}, first_login:null, last_seen:null, last_login:null},
  ];
  let reads = 0, granted = true;
  const days = Array.from({ length:90 }, (_,i) => ({
    date:new Date(Date.parse(now) - (89-i)*86400000).toISOString().slice(0,10),
    games:i%9+1, completed:i%8, abandoned:i%3, lobbies:i%11, decks:i%14, revisions:i%4, players:i%6, accounts:i%10,
  }));
  await page.route("**/api/v1/**", route => {
    const url = new URL(route.request().url());
    const send = (json: object) => route.fulfill({json});
    switch (url.pathname) {
      case "/api/v1/system": return send({card_data:{ready:true}});
      case "/api/v1/me": return send({guest});
      case "/api/v1/me/permissions": return send({permissions:["admin.manage_roles","account.read"],has_match_roles:false});
      case "/api/v1/admin/dashboard": return send({as_of:now,users,online_window_seconds:90,games:[],lobbies:[],
        totals:{accounts:3,online:1,lobbies:0,active:0,paused:0,completed_24h:8,aborted_24h:2}});
      case "/api/v1/admin": return send({
        accounts:url.searchParams.get("profile") === profile ? [{guest_id:account, display_name:"Alex", discord_linked:true}] : [],
        roles:[], permissions:[],
      });
      case "/api/v1/admin/accounts/" + account + "/grants": return send({grants:[]});
      case "/api/v1/admin/analytics":
        if (url.searchParams.get("player") === account) return send(stats);
        reads++;
        return granted ? send({as_of:now,days}) : route.fulfill({status:403,json:{}});
      default: return send({decks:[], preferences:{}});
    }
  });
  await page.clock.install();
  await page.goto("/tabletop#/admin/dashboard");
  const table = page.getByRole("region", {name:"Player presence"});
  const output = process.env.MTG_ADMIN_EVIDENCE;
  await expect(table.getByRole("link")).toHaveCount(3);
  await table.getByRole("button", {name:"First sign-in"}).click();
  await expect(table.getByRole("row").nth(1).locator('time[datetime="2024-05-02T12:00:00Z"]')).toHaveCount(1);
  await table.getByRole("button", {name:"First sign-in"}).click();
  await expect(table.getByRole("row").nth(1).locator('time[datetime="2023-05-02T12:00:00Z"]')).toHaveCount(1);
  await expect(table.getByRole("row").last().getByText("Unknown", {exact:true})).toHaveCount(3);
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize({width:1280,height:920});
  if (output) await page.screenshot({path:output + "/admin-players.png",fullPage:true});
  await table.getByRole("button", {name:"Decks"}).click();
  await expect(table.getByRole("link").first()).toHaveAttribute("href", "#/admin/accounts/" + "e".repeat(32));
  await page.getByLabel("Find player").fill("Al");
  await page.getByLabel("Account type").selectOption("linked");
  await page.getByLabel("Activity filter").selectOption("public");
  await expect(table.getByRole("link")).toHaveCount(1);
  await table.getByRole("cell", {name:"11", exact:true}).click();
  await expect(page).toHaveURL(new RegExp("/admin/accounts/" + profile + "$"));
  await expect(page.getByRole("region", {name:"Account details"})).toContainText(account);
  await expect(page.getByRole("region", {name:"Player statistics"})).toContainText("Games played11");
  if (output) await page.screenshot({path:output + "/admin-account.png",fullPage:true});
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize({width:1280,height:920});
  await page.goBack();
  await expect(page.getByLabel("Find player")).toHaveValue("Al");
  await expect(page.getByLabel("Account type")).toHaveValue("linked");
  await expect(table.getByRole("columnheader", {name:"Decks"})).toHaveAttribute("aria-sort","descending");
  await expect(table.getByRole("link")).toHaveCount(1);
  await page.getByRole("link", {name:"Analytics",exact:true}).click();
  const analytics = page.getByRole("region", {name:"Site analytics"});
  await expect(analytics.getByRole("article")).toHaveCount(2);
  await expect(analytics.getByRole("slider", {name:"Inspect Games started"})).toBeVisible();
  if (output) await page.screenshot({path:output + "/analytics-default.png",fullPage:true});
  await analytics.getByRole("combobox", {name:"Period", exact:true}).selectOption("7");
  await analytics.getByRole("combobox", {name:"Add chart", exact:true}).selectOption("players");
  await analytics.getByRole("button", {name:"Move Decks created earlier"}).click();
  await analytics.getByRole("button", {name:"Remove Games started"}).click();
  await analytics.getByRole("article", {name:"Decks created"}).getByRole("button", {name:"Line"}).click();
  await page.reload();
  await expect(analytics.getByRole("article").first()).toHaveAccessibleName("Decks created");
  await expect(analytics.getByRole("article").first().getByRole("button", {name:"Line"})).toHaveAttribute("aria-pressed","true");
  await expect(analytics.getByRole("slider").first()).toHaveAttribute("max","6");
  const before = reads;
  await page.clock.fastForward(30_100);
  await expect.poll(() => reads).toBeGreaterThan(before);
  if (output) await page.screenshot({path:output + "/analytics.png",fullPage:true});
  await page.setViewportSize({width:390,height:844});
  await expect(analytics.getByRole("slider").first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  if (output) await page.screenshot({path:output + "/analytics-mobile.png",fullPage:true});
  granted = false;
  await analytics.getByRole("button",{name:"Refresh"}).click();
  await expect(analytics.getByRole("alert")).toBeVisible();
  await expect(analytics.getByRole("slider")).toHaveCount(0);
});
