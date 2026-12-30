import { expect, test, type Page } from "@playwright/test";

const matches = "/api/v1/admin/matches";
const active = "1".repeat(32);
const paused = "2".repeat(32);
const inspect = ["admin.manage_roles", "account.read"];
const moderate = ["match.pause", "match.resume", "match.abandon"];
const guest = { guest_id: "a".repeat(32), display_name: "Operator", expires_at: "2099-01-01" };
const games = [
  { game_id: active, status: "active", created_at: "2026-12-04T15:07:00Z", names: ["Juniper Vale", "Sable North"] },
  { game_id: paused, status: "paused", created_at: "2026-12-03T09:12:00Z", names: ["Juniper Vale", "Rowan Lake"] },
];
const cards = { [active]: "Dawnwatch Ranger", [paused]: "River Gate" };
const secret = "Private hand sentinel";

function match(id: string, rich: boolean, revision = 50, localBot = false) {
  const row = games.find(game => game.game_id === id)!;
  const basic = { game_id: row.game_id, status: row.status };
  if (!rich) return basic;
  return {
    ...basic, seat_count: 2, created_at: row.created_at, updated_at: "2026-12-08T21:33:00Z",
    state_revision: revision, visibility: "invite", format_profile: "commander_duel", can_spectate: true,
    participants: row.names.map((name, i) => ({
      seat: i ? "B" : "A", name, kind: "player", host: !i, online: !i,
      ...(id === paused && i === 1 && localBot ? {
        name: "Local AI B", kind: "local_ai", local_ai_difficulty: 5, system_account: "local-ai-5", online: null,
      } : {}),
    })),
  };
}

function snapshot(id: string, revision = 50, name = cards[id], localBot = false) {
  const turn = { seq: 4, number: 2, active: "A", priority: "B", phase: "precombat_main", step: "main" };
  return {
    snapshot_id: id + revision.toString(16).padStart(32, "0"),
    game: { ...match(id, true, revision, localBot), turn_sequence: 4, active_player: turn.active, phase: turn.phase, step: turn.step },
    packet: {
      mode: "full", principal: "spectator", view_revision: revision, decision: null,
      state: {
        turn, stack: [], stack_n: 0,
        players: {
          A: { in: 1, life: 37, hand_n: 7, lib_n: 52, gy_n: 2, ex_n: 0, cmd: [], bf_n: 1,
            bf: [{ n: name, cid: "1234abcd", tap: 1, p: "2", q: "3" }] },
          B: { in: 1, life: 29, hand_n: 4, lib_n: 65, gy_n: 0, ex_n: 0, cmd: [], bf_n: 0, bf: [] },
        },
      },
    },
  };
}

type Reply = { status?: number; json: object };
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const row = (page: Page, id: string) => page.getByRole("button", { name: new RegExp(id) });
const details = (page: Page) => page.getByRole("region", { name: "Match details" });
const board = (page: Page) => page.getByRole("region", { name: "Live match board" });

async function openGames(page: Page, permissions = [...inspect, ...moderate], localBot = false) {
  const reads: string[] = [];
  const forbidden: string[] = [];
  const fixture = {
    permissions, reads, blocked: new Set<string>(),
    respond: async (id: string, _since: string | null): Promise<Reply> => ({ json: snapshot(id, 50, cards[id], localBot) }),
    async checkIsolation() {
      expect(forbidden).toEqual([]);
      await expect(page).toHaveURL(/#\/admin\/matches$/);
      const persisted = await page.context().storageState({ indexedDB: true });
      const tab = await page.evaluate(async () => {
        const requests = await Promise.all((await caches.keys()).map(async key => (await caches.open(key)).keys()));
        return [{ ...sessionStorage }, history.state, requests.flat().map(request => request.url)];
      });
      const saved = JSON.stringify([persisted, tab]);
      for (const marker of [active, paused, ...Object.values(cards), secret]) expect(saved).not.toContain(marker);
      expect(await page.evaluate(() => sessionStorage.getItem("commander-room"))).toBeNull();
    },
  };
  await page.clock.install();
  await page.routeWebSocket("**/api/v1/**", socket => {
    forbidden.push("WebSocket " + socket.url());
    void socket.close();
  });
  await page.route("**/api/v1/**", async route => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const send = (json: object) => route.fulfill({ json });
    // The lobby already sends an account heartbeat on every signed-in page.
    if (path === "/api/v1/me/presence" && request.method() === "POST") {
      const body = request.postDataJSON();
      if (url.search || Object.keys(body).some(k => !["available", "allow_private_profile"].includes(k))
          || Object.values(body).some(value => typeof value !== "boolean")) forbidden.push("match presence");
      return send({ available: true, invites: [], friends: [] });
    }
    if (request.method() !== "GET" || /^\/api\/v1\/(?:games|rooms)(?:\/|$)/.test(path)) {
      forbidden.push(request.method() + " " + path);
      return route.fulfill({ status: 403, json: {} });
    }
    if (path.includes("deadc0de") || decodeURIComponent(url.href).includes(secret)) forbidden.push("private art");
    if (path === "/api/v1/cards/1234abcd/image") return route.fulfill({
      contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="110"/>',
    });
    const rich = inspect.every(key => fixture.permissions.includes(key));
    const controls = moderate.filter(key => fixture.permissions.includes(key));
    const summary = (id: string) => rich && fixture.blocked.has(id)
      ? { ...match(id, true), can_spectate: false } : match(id, rich, 50, localBot);
    switch (path) {
      case "/api/v1/system": return send({ card_data: { ready: true } });
      case "/api/v1/me": return send({ guest });
      case "/api/v1/me/table-preferences": return send({ guest_id: guest.guest_id, preferences: {}, colors: null });
      case "/api/v1/me/permissions": return send({ permissions: fixture.permissions, has_match_roles: false });
      case matches: return send({ games: games.map(game => summary(game.game_id)) });
    }
    for (const { game_id: id } of games) {
      if (path === matches + "/" + id) return send({ game: summary(id), permissions: controls });
      if (path === matches + "/" + id + "/spectate") {
        if (!rich || fixture.blocked.has(id) || [...url.searchParams.keys()].some(k => k !== "since")) forbidden.push("invalid " + url.href);
        reads.push(id);
        return route.fulfill({ ...await fixture.respond(id, url.searchParams.get("since")),
          headers: { "Cache-Control": "private, no-store" } });
      }
    }
    if (path.startsWith(matches)) forbidden.push("unexpected " + path);
    return route.fulfill({ status: 404, json: { detail: "Unknown fixture endpoint" } });
  });
  await page.goto("/tabletop#/admin/matches");
  await expect(row(page, active)).toBeVisible();
  return fixture;
}

test("@browser-lifecycle local opponents have a difficulty and a system account in administration", async ({ page }) => {
  const fixture = await openGames(page, inspect, true);
  await expect(row(page, paused)).toContainText("Local AI B · Navigator");
  await row(page, paused).click();
  const bot = details(page).getByRole("listitem").filter({ hasText: "Local AI B" });
  await expect(bot).toContainText("System user · local-ai-5");
  await expect(bot).not.toContainText(/Online|Offline/);
  await fixture.checkIsolation();
});

async function narrowView(page: Page) {
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
}

test("@browser-lifecycle Games lists names, creation dates and statuses without loading unselected boards", async ({ page }) => {
  const fixture = await openGames(page);
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 844 });
    for (const { game_id, names, created_at, status } of games) {
      const entry = row(page, game_id);
      for (const name of names) await expect(entry).toContainText(name);
      await expect(entry).toContainText(new RegExp(status, "i"));
      await expect(entry.locator(`time[datetime="${created_at}"]`)).toBeVisible();
      expect(await entry.evaluate(node => node.getBoundingClientRect().right)).toBeLessThanOrEqual(width);
    }
  }
  const search = page.getByRole("searchbox", { name: "Find matches" });
  const filter = page.getByRole("combobox", { name: "Match status" });
  await search.fill("sAbLe");
  await expect(row(page, paused)).toHaveCount(0);
  await expect(row(page, active)).toBeVisible();
  await search.fill("Juniper");
  await filter.selectOption("paused");
  await expect(row(page, active)).toHaveCount(0);
  await expect(row(page, paused)).toBeVisible();
  await filter.selectOption("");
  await search.clear();
  await page.clock.fastForward(12_000);
  expect(fixture.reads).toEqual([]);
  await expect(page.getByRole("link", { name: "Games", exact: true })).toBeVisible();
  await row(page, active).click();
  const facts = details(page).getByRole("region", { name: "Match overview" });
  await expect(facts).toContainText("Sable North");
  await expect(facts).toContainText("Invite only");
  await expect(facts).toContainText("Host");
  await expect(facts.locator("time").first()).toHaveAttribute("datetime", games[0].created_at);
  await expect(button(page, "Pause match")).toBeVisible();
  await expect(button(page, "Abandon match")).toBeVisible();
  await expect(board(page)).toContainText(cards[active]);
  await expect(details(page)).toContainText(cards[active]);
  await narrowView(page);
  expect(fixture.reads).toEqual([active]);
  await row(page, paused).click();
  await expect(facts).toContainText("Rowan Lake");
  await expect(facts).not.toContainText("Sable North");
  await expect(button(page, "Resume match")).toBeVisible();
  await expect(board(page)).toContainText(cards[paused]);
  await expect(board(page)).not.toContainText(cards[active]);
  expect(fixture.reads).toEqual([active, paused]);
  await fixture.checkIsolation();
});

test("@browser-lifecycle read-only administrators get a single private snapshot and opt into live updates", async ({ page }) => {
  const fixture = await openGames(page, inspect);
  await row(page, active).click();
  await expect(board(page)).toContainText(cards[active]);
  await expect(details(page).getByRole("button", { name: /^(Pause|Resume|Abandon) match$/ })).toHaveCount(0);
  await page.clock.fastForward(16_000);
  expect(fixture.reads).toEqual([active]);
  fixture.respond = async id => ({ json: snapshot(id, 51, "Reed Scout") });
  await button(page, "Refresh snapshot").click();
  await expect(board(page)).toContainText("Reed Scout");
  await expect(board(page)).not.toContainText(cards[active]);
  expect(fixture.reads).toEqual([active, active]);
  await fixture.checkIsolation();

  let revision = 51;
  fixture.respond = async id => ({ json: snapshot(id, ++revision, "Scout " + revision) });
  await button(page, "Watch live").click();
  await expect(button(page, "Stop watching")).toBeVisible();
  await page.clock.fastForward(6_000);
  await expect(board(page)).toContainText("Scout ");
  const count = fixture.reads.length;
  await page.clock.fastForward(6_000);
  await expect.poll(() => fixture.reads.length).toBeGreaterThan(count);
  await expect(board(page)).toContainText("Scout " + revision);
  await button(page, "Stop watching").click();
  const stopped = fixture.reads.length;
  await page.clock.fastForward(16_000);
  expect(fixture.reads).toHaveLength(stopped);
  await button(page, "Hide board").click();
  await expect(button(page, "Show board")).toBeVisible();
  await expect(page.locator("body")).not.toContainText("Scout ");
  await page.clock.fastForward(12_000);
  expect(fixture.reads).toHaveLength(stopped);
  await button(page, "Show board").click();
  await expect(board(page)).toContainText("Scout ");
  expect(fixture.reads).toHaveLength(stopped + 1);
  await expect(page).toHaveURL(/#\/admin\/matches$/);
  await fixture.checkIsolation();
});

test("@browser-lifecycle changing the selected game discards a late snapshot and its refresh key", async ({ page }) => {
  const fixture = await openGames(page);
  await row(page, active).click();
  await expect(board(page)).toContainText(cards[active]);
  let release!: () => void;
  const held = new Promise<void>(resolve => { release = resolve; });
  let late = false;
  const seen: (string | null)[] = [];
  fixture.respond = async (id, since) => {
    seen.push(since);
    if (id === active) {
      await held;
      late = true;
      return { json: snapshot(id, 55, "Prior table only") };
    }
    return { json: snapshot(id) };
  };
  await button(page, "Refresh snapshot").click();
  await expect.poll(() => seen.length).toBe(1);
  try {
    await row(page, paused).click();
    await expect(board(page)).toContainText(cards[paused]);
  } finally {
    release();
  }
  await expect.poll(() => late).toBe(true);
  await page.clock.fastForward(12_000);
  expect(seen).toEqual([snapshot(active).snapshot_id, null]);
  await expect(board(page)).toContainText(cards[paused]);
  await expect(page.locator("body")).not.toContainText("Prior table only");
  await fixture.checkIsolation();
});

test("@browser-lifecycle hiding the page or losing admin access removes the live board", async ({ page }) => {
  const fixture = await openGames(page);
  await row(page, active).click();
  await expect(board(page)).toContainText(cards[active]);
  await button(page, "Watch live").click();
  const visible = async (show: boolean) => page.evaluate(value => {
    Object.defineProperty(document, "hidden", { configurable: true, value: !value });
    Object.defineProperty(document, "visibilityState", { configurable: true, value: value ? "visible" : "hidden" });
    document.dispatchEvent(new Event("visibilitychange"));
  }, show);
  await visible(false);
  await expect(page.locator("body")).not.toContainText(cards[active]);
  const count = fixture.reads.length;
  await page.clock.fastForward(16_000);
  expect(fixture.reads).toHaveLength(count);
  await visible(true);
  await expect(board(page)).toContainText(cards[active]);
  fixture.permissions = moderate;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(board(page)).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText("Sable North");
  await row(page, active).click();
  await expect(button(page, "Pause match")).toBeVisible();
  await expect(board(page)).toHaveCount(0);
  await page.clock.fastForward(16_000);
  expect(fixture.reads).toHaveLength(count + 1);
  await fixture.checkIsolation();
});

test("@browser-lifecycle moderator-only access retains direct lookup without player metadata or private viewing", async ({ page }) => {
  const fixture = await openGames(page, ["match.pause"]);
  await expect(row(page, active)).not.toContainText("Juniper Vale");
  await page.getByLabel("Match ID", { exact: true }).fill(active);
  await button(page, "Find match").click();
  await expect(button(page, "Pause match")).toBeVisible();
  await expect(button(page, "Abandon match")).toHaveCount(0);
  await expect(board(page)).toHaveCount(0);
  await expect(details(page)).not.toContainText("Sable North");
  expect(fixture.reads).toEqual([]);
  await fixture.checkIsolation();
});

test("@browser-lifecycle a newly restricted game retains moderation but cannot open a preview", async ({ page }) => {
  const fixture = await openGames(page);
  fixture.blocked.add(active);
  await row(page, active).focus();
  await page.keyboard.press("Enter");
  await expect(button(page, "Pause match")).toBeVisible();
  await expect(details(page)).toContainText("Sable North");
  await expect(board(page)).toHaveCount(0);
  await page.clock.fastForward(10_000);
  expect(fixture.reads).toEqual([]);
  await fixture.checkIsolation();
});

test("@browser-lifecycle board renders public permanents without private hand or face-down artwork", async ({ page }) => {
  const fixture = await openGames(page);
  fixture.respond = async id => {
    const response = snapshot(id);
    const { A } = response.packet.state.players;
    // Unexpected identity fields must not become text, tooltips, or image requests.
    const privateCard = { id: "forbidden-hand", n: secret, cid: "deadc0de", ctl: "A" };
    Object.assign(A, { hand: [privateCard], known_hand: [privateCard], known_top: [privateCard], bf_n: 2,
      bf: [...A.bf, { ...privateCard, id: "A7", fd: 1 }] });
    return { json: response };
  };
  await row(page, active).click();
  await expect(board(page)).toContainText(cards[active]);
  await expect(board(page)).toContainText("Face-down card");
  await expect(board(page)).toContainText("37 life");
  await expect(board(page)).toContainText("Hand 7");
  await expect(board(page).locator("img")).toHaveCount(1);
  await expect(board(page).locator("img")).toHaveAttribute("src", /\/cards\/1234abcd\/image/);
  const html = await board(page).innerHTML();
  for (const marker of [secret, "deadc0de", "forbidden-hand"]) expect(html).not.toContain(marker);
  await fixture.checkIsolation();
});

test("@browser-lifecycle a conditional refresh retains only the same snapshot, then clears it on revocation", async ({ page }) => {
  const fixture = await openGames(page);
  await row(page, active).click();
  await expect(board(page)).toContainText(cards[active]);
  let key: string | null = null;
  fixture.respond = async (id, since) => {
    key = since;
    return { json: { game: match(id, true), snapshot_id: since, unchanged: true } };
  };
  await button(page, "Refresh snapshot").click();
  await expect.poll(() => key).toBe(snapshot(active).snapshot_id);
  await expect(button(page, "Refresh snapshot")).toBeEnabled();
  await expect(board(page)).toContainText(cards[active]);
  fixture.respond = async () => ({ status: 403, json: { detail: "No longer authorized" } });
  await button(page, "Watch live").click();
  await expect(button(page, "Stop watching")).toBeVisible();
  await page.clock.fastForward(6_000);
  await expect(page.locator("body")).not.toContainText(cards[active]);
  await page.clock.fastForward(16_000);
  expect(fixture.reads).toEqual([active, active, active]);
  await fixture.checkIsolation();
});

const corrupt: Record<string, (id: string) => Reply> = {
  "wrong game": () => ({ json: snapshot(paused, 51, secret) }),
  "stale revision": id => ({ json: snapshot(id, 49, secret) }),
  "mismatched packet revision": id => {
    const result = snapshot(id, 51, secret);
    result.packet.view_revision = 50;
    return { json: result };
  },
  "pilot projection": id => {
    const result = snapshot(id, 51, secret);
    result.packet.principal = "pilot:A";
    return { json: result };
  },
  "command capability": id => {
    const result = snapshot(id, 51, secret);
    return { json: { ...result, packet: { ...result.packet, decision: { cap: secret } } } };
  },
  "invalid snapshot key": id => ({
    json: { game: match(id, true), snapshot_id: snapshot(paused).snapshot_id, unchanged: true },
  }),
  "expired privilege": id => ({ json: { ...snapshot(id, 51, secret), game: { ...match(id, true, 51), can_spectate: false } } }),
  "busy actor": () => ({ status: 429, json: { detail: "Already fetching" } }),
  "unavailable game": () => ({ status: 409, json: { detail: "Unavailable" } }),
};
for (const [reason, response] of Object.entries(corrupt)) {
  test(`@browser-lifecycle admin board fails closed after ${reason}`, async ({ page }) => {
    const fixture = await openGames(page);
    await row(page, active).click();
    await expect(board(page)).toContainText(cards[active]);
    fixture.respond = async id => response(id);
    await button(page, "Refresh snapshot").click();
    await expect(board(page).getByRole("alert")).toBeVisible();
    await expect(board(page)).not.toContainText(cards[active]);
    await expect(page.locator("body")).not.toContainText(secret);
    await page.clock.fastForward(12_000);
    expect(fixture.reads).toEqual([active, active]);
    await fixture.checkIsolation();
  });
}
