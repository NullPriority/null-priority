import { expect, test, type Page } from "@playwright/test";
import type { CodexSeatConfiguration, Room, Seat } from "../src/api.ts";

const roomId = "b".repeat(32);
const owner = "1".repeat(32);
const peer = "2".repeat(32);
const roomPath = "/api/v1/rooms/" + roomId;
const settingsPath = roomPath + "/codex-seats";
const deck = {
  deck_id: "c".repeat(32), name: "Ready deck", deck_list_fingerprint: "d".repeat(64),
  format_legality: { status: "legal", issue_count: 0, issues: [] },
};
const openSeat = (seat: string): Seat => ({
  seat, guest_id: null, display_name: null, mine: false, ready: false, deck: null,
});
const humanSeat = (seat: string, guest: string, displayName: string): Seat => ({
  ...openSeat(seat), guest_id: guest, display_name: displayName, ready: true, deck,
});

async function attachRoom(page: Page, guest: string, currentRoom: () => Room) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(({ id }) => {
    sessionStorage.setItem("commander-room", id);
    document.cookie = "commander_csrf=fixture-csrf; Path=/";
  }, { id: roomId });
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    switch (path) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest: {
        guest_id: guest, display_name: guest === owner ? "Host" : "Other player", expires_at: "2099-01-01",
      } } });
      case "/api/v1/me/decks":
      case "/api/v1/me/deck-likes":
      case "/api/v1/me/deck-follows": return route.fulfill({ json: { decks: [] } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: guest, preferences: {}, colors: null } });
      case roomPath: {
        const room = currentRoom();
        return route.fulfill({ json: { room: {
          ...room, seats: room.seats.map((seat) => ({ ...seat, mine: seat.guest_id === guest })),
        } } });
      }
      default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
    }
  });
}

test("the host adds Codex under a live grant without a browser credential", async ({ page, browser }, info) => {
  const room: Room = {
    room_id: roomId, owner_guest_id: owner, status: "open", game_id: null,
    format_profile: "commander_multiplayer", seat_count: 4, spectator: false, visibility: "public",
    seats: [humanSeat("A", owner, "Host"), openSeat("B"), humanSeat("C", peer, "Other player"), openSeat("D")],
  };
  const configuration: CodexSeatConfiguration = {
    enabled: true, connected: false, default_call_limit: 20, max_call_limit: 60,
    models: [
      { id: "fixture-sol-id", label: "Codex Sol", reasoning_efforts: ["medium", "high"], ultrafast: true },
      { id: "fixture-regular-id", label: "Codex Standard", reasoning_efforts: ["low"], ultrafast: false },
    ],
  };
  const accessDenied = "Permission required: match.codex";
  let granted = true;
  const posted: unknown[] = [];
  const added: string[] = [];
  let setupReads = 0;
  let releaseFirst = () => {};
  const firstMayFinish = new Promise<void>((resolve) => { releaseFirst = resolve; });
  await attachRoom(page, owner, () => room);
  await page.route((url) => url.pathname.startsWith(settingsPath), async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === settingsPath) {
      if (++setupReads === 1) {
        return route.fulfill({ status: 500, json: { detail: "Temporary settings failure." } });
      }
      return route.fulfill({ json: { ...configuration, enabled: granted, connected: granted,
        models: granted ? configuration.models : [] } });
    }
    expect(granted).toBe(true);
    expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
    const body = request.postDataJSON();
    expect(request.method()).toBe("PUT");
    const seat = path.slice(settingsPath.length + 1);
    const index = room.seats.findIndex((entry) => entry.seat === seat);
    expect(room.seats[index].guest_id).toBeNull();
    expect(room.seats[index].codex).toBeUndefined();
    added.push(seat);
    posted.push(body);
    if (added.length === 1) await firstMayFinish;
    room.seats[index] = { ...openSeat(seat), codex: true, display_name: "Codex", ready: true,
      deck: { ...deck, name: body.name } };
    return route.fulfill({ json: { room } });
  });
  await page.route((url) => url.pathname === roomPath + "/start", (route) =>
    route.fulfill({ status: 403, json: { detail: accessDenied } }));
  await page.route((url) => url.pathname === roomPath + "/seats/B", async (route) => {
    expect(route.request().method()).toBe("DELETE");
    expect(room.seats[1].codex).toBe(true);
    room.seats[1] = openSeat("B");
    return route.fulfill({ json: { room } });
  });

  await page.goto("/");
  const setup = page.locator("details.codex-seat-setup");
  const startBar = page.locator(".start-bar");
  await expect(startBar).toHaveCSS("position", "sticky");
  await setup.getByText("Add Codex seat", { exact: true }).click();
  await expect(startBar).toHaveCSS("position", "static");
  await expect(setup.getByRole("alert")).toHaveText("Codex settings are temporarily unavailable.");
  await setup.getByRole("button", { name: "Retry loading Codex settings" }).click();
  await expect(setup.getByText("Codex uses the configured ChatGPT account’s allowance.", { exact: false })).toBeVisible();
  const code = setup.getByLabel("Codex pairing code");
  await expect(code).toHaveCount(0);

  const seat = setup.getByLabel("Open seat");
  const model = setup.getByRole("combobox", { name: "Model", exact: true });
  const speed = setup.getByLabel("Ultrafast", { exact: false });
  const callLimit = setup.getByLabel("Call limit");
  const add = setup.getByRole("button", { name: "Add Codex player", exact: true });
  await expect(seat.locator("option")).toHaveText(["Choose an open seat", "Seat B", "Seat D"]);
  await expect(seat).toHaveValue("B");
  await expect(code).toHaveCount(0);
  await expect(callLimit).toHaveCount(0);
  await speed.check();
  await model.selectOption({ label: "Codex Standard" });
  await expect(speed).toBeDisabled();
  await expect(speed).not.toBeChecked();
  await model.selectOption({ label: "Codex Sol" });
  await expect(speed).toBeEnabled();
  await speed.check();
  await setup.getByRole("combobox", { name: "Reasoning effort", exact: true }).selectOption({ label: "High" });
  await setup.getByLabel("Deck name").fill("Codex test deck");
  const list = "Commander:\n1 Yargle and Multani\nMainboard:\n99 Swamp";
  await setup.getByLabel("Pasted deck list").fill(list);
  await setup.getByLabel("Playing instructions (optional)").fill("Keep a land-heavy hand.");
  await expect(add).toBeEnabled();
  room.seats[1] = humanSeat("B", "3".repeat(32), "Late player");
  await expect(seat.locator("option")).toHaveText(["Choose an open seat", "Seat D"]);
  await expect(seat).toHaveValue("D");
  await expect(add).toBeEnabled();
  expect(added).toEqual([]);
  room.seats[1] = openSeat("B");
  await expect(seat.locator("option")).toHaveText(["Choose an open seat", "Seat B", "Seat D"]);
  await seat.selectOption({ label: "Seat D" });
  await expect(seat).toHaveValue("D");
  await seat.selectOption({ label: "Seat B" });
  await setup.screenshot({ path: info.outputPath("codex-seat-desktop.png") });
  await add.click();
  await expect(setup.getByRole("status")).toContainText("Checking the deck and adding the Codex player");
  releaseFirst();
  const botSeat = page.getByTestId("seat-B");
  await expect(botSeat.getByText("Codex player", { exact: true })).toBeVisible();
  await expect(botSeat.getByText("Codex test deck", { exact: true })).toBeVisible();
  await expect(page.getByTestId("start-game")).toBeEnabled();

  await seat.selectOption({ label: "Seat D" });
  await setup.getByLabel("Deck name").fill("Linked Codex list");
  const commander = setup.getByLabel("Commander (optional)");
  await expect(commander).toHaveAttribute("maxlength", "160");
  await commander.fill("Yargle and Multani");
  await setup.getByRole("combobox", { name: "Deck source", exact: true }).selectOption({ label: "Public deck link" });
  const link = setup.getByRole("textbox", { name: "Public deck link", exact: true });
  await expect(link).toHaveAttribute("maxlength", "400");
  await link.fill("https://archidekt.com/decks/1234");
  await add.click();
  await expect(page.getByTestId("seat-D").getByText("Linked Codex list", { exact: true })).toBeVisible();
  await expect(setup.getByText("Add Codex seat", { exact: true })).toBeVisible();
  await expect(setup).not.toHaveAttribute("open", "");
  await expect(startBar).toHaveCSS("position", "sticky");

  granted = false;
  await page.getByTestId("start-game").click();
  await expect(page.getByRole("alert")).toHaveText(accessDenied);
  await expect(setup).toHaveCount(0);
  await expect(code).toHaveCount(0);
  await expect(page.getByTestId("seat-C").getByText("Other player", { exact: true })).toBeVisible();
  expect(added).toEqual(["B", "D"]);
  expect(posted).toEqual([
    { model: "fixture-sol-id", reasoning_effort: "high", ultrafast: true, name: "Codex test deck",
      decklist: list, instructions: "Keep a land-heavy hand." },
    { model: "fixture-sol-id", reasoning_effort: "high", ultrafast: true, name: "Linked Codex list",
      commander: "Yargle and Multani", source_url: "https://archidekt.com/decks/1234" },
  ]);

  await page.getByTestId("remove-seat-B").click();
  await expect(botSeat.getByText("Open seat", { exact: true })).toBeVisible();
  const nonOwner = await browser.newPage();
  let peerSettingsReads = 0;
  try {
    await attachRoom(nonOwner, peer, () => room);
    await nonOwner.route((url) => url.pathname === settingsPath, async (route) => {
      peerSettingsReads++;
      return route.fulfill({ json: configuration });
    });
    await nonOwner.goto("/");
    await expect(nonOwner.getByTestId("seat-D").getByText("Codex player", { exact: true })).toBeVisible();
    await expect(nonOwner.getByText("Add Codex seat", { exact: true })).toHaveCount(0);
    await expect(nonOwner.getByText("Codex seats", { exact: true })).toHaveCount(0);
    await expect(nonOwner.getByTestId("remove-seat-D")).toHaveCount(0);
    expect(peerSettingsReads).toBe(0);
  } finally {
    await nonOwner.close();
  }
});

test("the host explicitly replaces their own seat, stays host, and fills the other Codex seats", async ({ page }) => {
  const room: Room = {
    room_id: roomId, owner_guest_id: owner, status: "open", game_id: null,
    format_profile: "commander_multiplayer", seat_count: 4, spectator: false, visibility: "invite",
    seats: [{ ...humanSeat("A", owner, "Host"), mine: true }, openSeat("B"), openSeat("C"), openSeat("D")],
  };
  const configuration: CodexSeatConfiguration = {
    enabled: true, connected: true, default_call_limit: 20, max_call_limit: 60,
    models: [{ id: "fixture-model", label: "Codex Sol", reasoning_efforts: ["low"], ultrafast: true }],
  };
  const writes: { seat: string; replace?: true }[] = [];
  const ownedDeck = { id: "e".repeat(32), name: "Host’s library deck", commanders: ["Ragavan, Nimble Pilferer"] };
  await attachRoom(page, owner, () => room);
  await page.route((url) => url.pathname === "/api/v1/me/decks", (route) =>
    route.fulfill({ json: { decks: [ownedDeck] } }));
  await page.route((url) => url.pathname.startsWith(settingsPath), async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === settingsPath) return route.fulfill({ json: configuration });
    expect(request.method()).toBe("PUT");
    expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
    const seat = path.slice(settingsPath.length + 1);
    const index = room.seats.findIndex((entry) => entry.seat === seat);
    const data = request.postDataJSON();
    if (seat === "B") {
      expect(data.saved_deck_id).toBe(ownedDeck.id);
      expect(data.decklist).toBeUndefined();
      expect(data.name).toBeUndefined();
    }
    if (seat === "A") {
      expect(data.replace_own_seat).toBe(true);
      expect(room.seats[index].guest_id).toBe(owner);
      room.spectator = true;
    } else {
      expect(data.replace_own_seat).toBeUndefined();
      expect(room.spectator).toBe(true);
      expect(room.seats[index].guest_id).toBeNull();
    }
    writes.push({ seat, replace: data.replace_own_seat });
    room.seats[index] = { ...openSeat(seat), codex: true, display_name: "Codex", ready: true, deck };
    return route.fulfill({ json: { room } });
  });
  let started = false;
  await page.route((url) => url.pathname === roomPath + "/start", async (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toMatchObject({ starting_life: 1 });
    expect(room.spectator).toBe(true);
    expect(room.seats.every((entry) => entry.codex && entry.ready)).toBe(true);
    started = true;
    return route.fulfill({ status: 409, json: { detail: "Start confirmed by the test." } });
  });

  await page.goto("/");
  const setup = page.locator("details.codex-seat-setup");
  await setup.getByText("Add Codex seat", { exact: true }).click();
  const ownSeat = setup.getByRole("button", { name: "Use Codex for my seat" });
  const open = setup.getByLabel("Open seat");
  await expect(open.locator("option")).toHaveText(["Choose an open seat", "Seat B", "Seat C", "Seat D"]);
  await ownSeat.click();
  await expect(setup.getByText("Codex will take your seat (A). You’ll watch the game and can still start it as host.")).toBeVisible();
  await expect(open).toHaveCount(0);
  await setup.getByRole("button", { name: "Cancel seat replacement" }).click();
  await expect(open).toBeVisible();
  expect(writes).toEqual([]);
  await ownSeat.click();
  await expect(setup.getByLabel("Deck source")).toHaveValue("saved");
  await expect(setup.getByLabel("Your saved deck")).toHaveValue(ownedDeck.id);
  await setup.getByLabel("Deck source").selectOption("text");
  const fillDeck = async () => {
    await setup.getByLabel("Deck name").fill("Codex smoke deck");
    await setup.getByLabel("Pasted deck list").fill("Commander:\n1 Ragavan, Nimble Pilferer\nMainboard:\n99 Mountain");
  };
  await fillDeck();
  await setup.getByRole("button", { name: "Replace my seat with Codex" }).click();
  await expect(page.getByTestId("seat-A").getByText("Codex player")).toBeVisible();
  await expect(page.getByTestId("watch-mode")).toBeVisible();
  await expect(ownSeat).toHaveCount(0);
  for (const seat of ["B", "C", "D"]) {
    await expect(open).toHaveValue(seat);
    if (seat === "B") {
      await setup.getByLabel("Deck source").selectOption("saved");
      await expect(setup.getByLabel("Your saved deck")).toHaveValue(ownedDeck.id);
    } else {
      await setup.getByLabel("Deck source").selectOption("text");
      await fillDeck();
    }
    await setup.getByRole("button", { name: "Add Codex player", exact: true }).click();
    await expect(page.getByTestId(`seat-${seat}`).getByText("Codex player")).toBeVisible();
  }
  expect(writes).toEqual([{ seat: "A", replace: true }, { seat: "B" }, { seat: "C" }, { seat: "D" }]);
  await page.getByText("Advanced settings", { exact: true }).click();
  await page.getByLabel("Starting life per player").fill("1");
  await page.getByTestId("start-game").click();
  await expect.poll(() => started).toBe(true);
  await expect(page.getByText("Start confirmed by the test.")).toBeVisible();
});

for (const mode of ["vacant", "table"] as const) {
  test(`@browser-lifecycle sets up ${mode === "table" ? "an all-Codex table" : "vacant Codex seats and retries a partial failure"}`, async ({ page }) => {
    const wholeTable = mode === "table";
    const room: Room = {
      room_id: roomId, owner_guest_id: owner, status: "open", game_id: null, spectator: false,
      format_profile: "commander_multiplayer", seat_count: 4, visibility: "invite",
      seats: [{ ...humanSeat("A", owner, "Host"), mine: true }, openSeat("B"),
        wholeTable ? openSeat("C") : humanSeat("C", peer, "Other player"), openSeat("D")],
    };
    const library = ["Alpha", "Beta", "Gamma", "Delta"].slice(0, wholeTable ? 4 : 2).map((name, index) => ({
      id: String(index + 3).repeat(32), name, commanders: ["Ragavan, Nimble Pilferer"],
    }));
    const configuration: CodexSeatConfiguration = {
      enabled: true, connected: true, default_call_limit: 20, max_call_limit: 60,
      models: [{ id: "fixture-model", label: "Codex Sol", reasoning_efforts: ["low"], ultrafast: true }],
    };
    const writes: { seat: string; deck: string; replace?: true }[] = [];
    let rejectOnce = !wholeTable;
    await attachRoom(page, owner, () => room);
    await page.route((url) => url.pathname === "/api/v1/me/decks", (route) => route.fulfill({ json: { decks: library } }));
    await page.route((url) => url.pathname.startsWith(settingsPath), async (route) => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      if (path === settingsPath) return route.fulfill({ json: configuration });
      const seat = path.slice(settingsPath.length + 1);
      const settings = request.postDataJSON();
      expect(request.method()).toBe("PUT");
      expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
      expect(settings.decklist).toBeUndefined();
      expect(settings.source_url).toBeUndefined();
      const chosen = library.find(({ id }) => id === settings.saved_deck_id);
      expect(chosen).toBeDefined();
      const index = room.seats.findIndex((row) => row.seat === seat);
      expect(room.seats[index].codex).toBeUndefined();
      expect(room.seats[index].guest_id).toBe(seat === "A" ? owner : null);
      writes.push({ seat, deck: settings.saved_deck_id, replace: settings.replace_own_seat });
      if (seat === "D" && rejectOnce) {
        rejectOnce = false;
        return route.fulfill({ status: 409, json: { detail: "Fixture failed to validate the deck." } });
      }
      if (seat === "A") room.spectator = true;
      room.seats[index] = { ...openSeat(seat), codex: true, display_name: "Codex", ready: true,
        deck: { ...deck, name: chosen!.name } };
      return route.fulfill({ json: { room } });
    });

    await page.goto("/");
    const setup = page.locator("details.codex-seat-setup");
    await setup.getByText("Add Codex seat", { exact: true }).click();
    const allCodex = setup.getByRole("button", { name: "Set up an all-Codex table" });
    if (!wholeTable) await expect(allCodex).toHaveCount(0);
    await (wholeTable ? allCodex : setup.getByRole("button", { name: "Fill vacant seats with Codex" })).click();
    const seats = wholeTable ? ["B", "C", "D", "A"] : ["B", "D"];
    const selected = await Promise.all(seats.map((seat) => setup.getByLabel(`Seat ${seat} deck`).inputValue()));
    expect(new Set(selected).size).toBe(seats.length);
    expect(writes).toEqual([]);
    await setup.getByLabel("Seat D deck").selectOption(selected[0]);
    selected[seats.indexOf("D")] = selected[0];
    await setup.getByRole("button", { name: `Add ${seats.length} Codex players` }).click();

    if (wholeTable) {
      await expect(page.getByTestId("watch-mode")).toBeVisible();
      await expect(page.getByTestId("start-game")).toBeEnabled();
      expect(writes).toEqual(seats.map((seat, index) => ({
        seat, deck: selected[index], replace: seat === "A" ? true : undefined,
      })));
    } else {
      await expect(setup.getByRole("alert")).toContainText("Seat D: Fixture failed to validate the deck.");
      await expect(page.getByTestId("seat-B").getByText("Codex player")).toBeVisible();
      await expect(setup.getByLabel("Seat B deck")).toHaveCount(0);
      await expect(setup.getByLabel("Seat D deck")).toHaveValue(selected[1]);
      await setup.getByRole("button", { name: "Add 1 Codex player" }).click();
      await expect(page.getByTestId("seat-D").getByText("Codex player")).toBeVisible();
      await expect(page.getByTestId("seat-C")).toContainText("Other player");
      expect(writes.map(({ seat }) => seat)).toEqual(["B", "D", "D"]);
    }
  });
}

test("@browser-lifecycle @T21 Meridian checks vacant seats and the host deck independently and offers one invite list", async ({ page }) => {
  const room: Room = {
    room_id: roomId, owner_guest_id: owner, status: "open", game_id: null, spectator: false,
    format_profile: "commander_multiplayer", seat_count: 4, visibility: "public",
    seats: [{ ...humanSeat("A", owner, "Host"), ready: false, deck: null },
      openSeat("B"), humanSeat("C", peer, "Seated player"), openSeat("D")],
  };
  const library = [
    { id: "3".repeat(32), name: "Bog table", commanders: ["Yargle and Multani"] },
    { id: "4".repeat(32), name: "Forest table", commanders: ["Rofellos, Llanowar Emissary"] },
  ];
  const calls: string[] = [];
  const invites: unknown[] = [];
  let unblock = () => {};
  const blocked = new Promise<void>(resolve => { unblock = resolve; });
  await attachRoom(page, owner, () => room);
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.route((url) => url.pathname === "/api/v1/me/decks", route => route.fulfill({ json: { decks: library } }));
  await page.route((url) => url.pathname === roomPath + "/deck", async route => {
    expect(route.request().method()).toBe("PUT");
    calls.push("host");
    room.seats[0] = { ...room.seats[0], ready: true, deck };
    return route.fulfill({ json: { deck, preflight: { trusted_only_ready: true }, format_legality: deck.format_legality } });
  });
  await page.route((url) => url.pathname.startsWith(settingsPath), async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === settingsPath) {
      return route.fulfill({ json: { enabled: true, connected: true, default_call_limit: 20, max_call_limit: 60,
        models: [
          { id: "gpt-6.2-astra", label: "GPT-6.2 Astra", reasoning_efforts: ["high"], ultrafast: false },
          { id: "gpt-6.2-sol", label: "GPT-6.2 Sol", reasoning_efforts: ["high", "low"], ultrafast: false },
        ] } });
    }
    const seat = path.slice(settingsPath.length + 1);
    const request = route.request().postDataJSON();
    expect(request.backfill).toBe(true);
    expect(request.model).toBe("gpt-6.2-sol");
    expect(request.reasoning_effort).toBe("low");
    expect(request).not.toHaveProperty("instructions");
    const chosen = library.find(item => item.id === request.saved_deck_id);
    expect(chosen).toBeDefined();
    calls.push(seat);
    if (seat === "B") await blocked;
    const index = room.seats.findIndex(item => item.seat === seat);
    room.seats[index] = { ...openSeat(seat), ready: true, display_name: "Codex " + seat,
      codex: true, codex_replaceable: true, deck: { ...deck, name: chosen!.name } };
    return route.fulfill({ json: { room } });
  });
  const discord = { id: "7".repeat(32), display_name: "Discord pilot", friend: true, offline: true, discord_online: true };
  const unverified = { id: "6".repeat(32), display_name: "Unverified pilot", friend: true, offline: true };
  await page.route((url) => url.pathname === roomPath + "/online-players", (route) => {
    const seats = new URL(route.request().url()).searchParams.get("kind") === "seat";
    return route.fulfill({ json: { players: [
      { id: "8".repeat(32), display_name: "Available pilot" }, ...(seats ? [discord, unverified] : []),
    ] } });
  });
  await page.route((url) => url.pathname === roomPath + "/player-invites", (route) => {
    invites.push(route.request().postDataJSON());
    return route.fulfill({ json: { invited: true } });
  });

  try {
    await page.goto("/tabletop");
    await expect(page.locator("main[data-meridian-lobby]")).toBeVisible();
    const header = page.locator(".room-header");
    expect((await header.boundingBox())!.height).toBeLessThan(170);
    const setup = page.locator("details.codex-seat-setup");
    await setup.getByText("Add Codex seat", { exact: true }).click();
    await setup.getByRole("button", { name: "Fill vacant seats with Codex" }).click();
    await expect(setup.getByRole("combobox", { name: "Model", exact: true })).toHaveValue("gpt-6.2-sol");
    await expect(setup.getByRole("combobox", { name: "Reasoning effort", exact: true })).toHaveValue("low");
    await expect(setup.getByRole("textbox", { name: "Playstyle instructions (optional)", exact: true })).toBeEmpty();
    const pick = setup.getByLabel("Seat B deck");
    await expect(pick.getByRole("option", { name: "Bog table — Yargle and Multani", exact: true })).toHaveCount(1);
    expect(await pick.inputValue()).not.toBe(await setup.getByLabel("Seat D deck").inputValue());
    await pick.selectOption(library[0].id);
    await setup.getByRole("button", { name: "Add 2 Codex players" }).click();
    await expect.poll(() => [...calls].sort()).toEqual(["B", "D"]);
    await expect(page.getByTestId("seat-D")).toContainText("Codex D");
    await expect(page.getByTestId("seat-B")).toContainText("Open seat");
    await expect(page.getByTestId("start-game")).toBeDisabled();

    await setup.locator("summary").click();
    const ownDeck = page.getByLabel("Select saved deck");
    await ownDeck.selectOption({ label: "Forest table — Rofellos, Llanowar Emissary" });
    await page.getByTestId("submit-deck").click();
    await expect(page.getByTestId("seat-A")).toContainText("Deck submitted");
    await expect(page.getByTestId("start-game")).toBeDisabled();

    await header.getByText("Invite", { exact: true }).click();
    const friend = header.getByRole("listitem").filter({ hasText: "Discord pilot" });
    await expect(friend).toContainText("Friend · Online on Discord");
    await expect(header.getByText("Unverified pilot")).toHaveCount(0);
    await expect(header.getByRole("listitem").filter({ hasText: "Available pilot" })).toContainText("Available in app");
    await expect(friend.getByRole("button", { name: "Invite Discord pilot to watch" })).toHaveCount(0);
    await friend.getByRole("button", { name: "Invite Discord pilot to play" }).click();
    await expect(header.getByRole("status")).toHaveText("Invitation sent to Discord pilot.");
    await header.getByRole("button", { name: "Invite Available pilot to play" }).click();
    await expect(header.getByRole("status")).toHaveText("Invitation sent to Available pilot.");
    await header.getByRole("button", { name: "Invite Available pilot to watch" }).click();
    await expect.poll(() => invites).toEqual([
      { player_id: discord.id, kind: "seat" },
      { player_id: "8".repeat(32), kind: "seat" }, { player_id: "8".repeat(32), kind: "watch" },
    ]);
    unblock();
    await expect(page.getByTestId("seat-B")).toContainText("Codex B");
    await expect(page.getByTestId("start-game")).toBeEnabled();
    expect([...calls].sort()).toEqual(["B", "D", "host"]);
    await page.screenshot({ path: test.info().outputPath("meridian-room-invite-and-codex.png") });
  } finally {
    unblock();
  }
});

for (const count of [1, 2, 3]) {
  test("@browser-lifecycle @T21 keeps Add visible for " + count + " vacant Codex seats", async ({ page }, info) => {
    const room: Room = {
      room_id: roomId, owner_guest_id: owner, status: "open", game_id: null, spectator: false,
      format_profile: "commander_multiplayer", seat_count: 4, visibility: "invite",
      seats: [humanSeat("A", owner, "Host"), ...["B", "C", "D"].map((name, index) => index < count
        ? openSeat(name) : humanSeat(name, String(index + 5).repeat(32), "Player " + name))],
    };
    const decks = ["Yargle and Multani", "Mishra, Eminent One", "Zimone and Dina"].map((commander, index) => ({
      id: String(index + 3).repeat(32), name: ["Bog table", "Workshop", "River table"][index], commanders: [commander],
    }));
    const submissions: unknown[] = [];
    await attachRoom(page, owner, () => room);
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.route((url) => url.pathname === "/api/v1/me/decks",
      route => route.fulfill({ json: { decks } }));
    await page.route((url) => url.pathname.startsWith(settingsPath), route => {
      if (route.request().method() !== "GET") submissions.push(route.request().postDataJSON());
      return route.fulfill({ json: {
        enabled: true, connected: true, default_call_limit: 20, max_call_limit: 60,
        models: [
          { id: "gpt-6.3-astra", label: "GPT-6.3-Astra", reasoning_efforts: ["low", "xhigh", "persistent"], ultrafast: false },
          { id: "gpt-6.2-astra", label: "GPT-6.2 Astra", reasoning_efforts: ["high"], ultrafast: false },
          { id: "gpt-6.2-sol", label: "GPT-6.2 Sol", reasoning_efforts: ["high", "low"], ultrafast: false },
        ],
      } });
    });
    await page.goto("/tabletop");
    await expect(page.locator("main[data-meridian-lobby]")).toBeVisible();
    const setup = page.locator("details.codex-seat-setup");
    await setup.getByText("Add Codex seat", { exact: true }).click();
    await setup.getByRole("button", { name: "Fill vacant seats with Codex" }).click();
    await expect(setup.getByRole("combobox", { name: "Model", exact: true })).toHaveValue("gpt-6.2-sol");
    await expect(setup.getByRole("combobox", { name: "Reasoning effort", exact: true })).toHaveValue("low");
    await setup.getByRole("combobox", { name: "Model", exact: true }).selectOption("gpt-6.3-astra");
    const astraEffort = setup.getByRole("combobox", { name: "Reasoning effort", exact: true });
    await expect(astraEffort.locator("option")).toHaveText(["Low", "Extra high", "Persistent"]);
    await expect(astraEffort).toHaveValue("low");
    await expect(setup.getByRole("checkbox", { name: /Ultrafast/ })).toBeDisabled();
    await expect(setup.getByRole("textbox", { name: "Playstyle instructions (optional)", exact: true })).toBeEmpty();
    await expect(setup.getByRole("combobox", { name: /^Seat [BCD] deck$/ })).toHaveCount(count);
    const proposal = setup.getByRole("button", { name: new RegExp("^Add " + count + " Codex player") });
    await expect(proposal).toBeEnabled();
    const panel = setup.locator(".codex-seat-setup-body");
    for (const height of [768, 650]) {
      await page.setViewportSize({ width: 1366, height });
      await expect(proposal).toBeInViewport({ ratio: 1 });
      const [actionBounds, panelBounds] = await Promise.all([proposal.boundingBox(), panel.boundingBox()]);
      expect(actionBounds!.y + actionBounds!.height).toBeLessThanOrEqual(panelBounds!.y + panelBounds!.height);
      expect(await panel.evaluate(element => element.scrollHeight - element.clientHeight)).toBeLessThanOrEqual(1);
      const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
      if (evidence && height === 768) {
        await page.screenshot({ path: evidence + "/" + info.project.name + "-meridian-codex-" + count + "-seat.png",
          fullPage: true, animations: "disabled" });
      }
    }
    expect(submissions).toEqual([]);
  });
}

test("@browser-lifecycle @T21 keeps seat positions stable while assigning library decks and discovering public decks", async ({ page }) => {
  const room: Room = {
    room_id: roomId, owner_guest_id: owner, status: "open", game_id: null, spectator: false,
    format_profile: "commander_multiplayer", seat_count: 4, visibility: "public",
    seats: [{ ...humanSeat("A", owner, "Host"), ready: false, deck: null }, openSeat("B"), openSeat("C"), openSeat("D")],
  };
  const publicDeck = { id: "7".repeat(32), name: "Public Garden", commanders: ["Yargle and Multani"], creator: "Gardener" };
  const followed = { id: "8".repeat(32), deck: { ...publicDeck, name: "Following the River" } };
  const precon = { ...publicDeck, id: "mtgjson-forest", name: "Forest precon", code: "SET", year: 2026 };
  await attachRoom(page, owner, () => room);
  const writes: Record<string, unknown> = {};
  await page.route("**/api/v1/me/deck-follows", route => route.fulfill({ json: { decks: [followed] } }));
  await page.route("**/api/v1/precons", route => route.fulfill({ json: { precons: [precon] } }));
  await page.route("**/api/v1/public/decks?*", route => {
    const { searchParams } = new URL(route.request().url());
    const match = searchParams.get("query") === "garden";
    return route.fulfill({ json: { decks: match ? [publicDeck] : [], has_more: false } });
  });
  await page.route(url => url.pathname.startsWith(settingsPath), route => {
    const target = new URL(route.request().url()).pathname.slice(settingsPath.length + 1);
    if (!target) return route.fulfill({ json: { enabled: true, connected: true,
      models: [{ id: "fixture", label: "Codex", reasoning_efforts: ["low"], ultrafast: false }] } });
    writes[target] = route.request().postDataJSON();
    const index = room.seats.findIndex(row => row.seat === target);
    room.seats[index] = { ...openSeat(target), codex: true, display_name: "Codex " + target, ready: true, deck };
    return route.fulfill({ json: { room } });
  });
  await page.goto("/tabletop");
  const setup = page.locator(".codex-seat-setup");
  const own = page.getByRole("region", { name: "Choose your deck" });
  await own.getByRole("button", { name: "Discover" }).click();
  await own.getByRole("searchbox").fill("garden");
  await own.getByRole("button", { name: /Public Garden/ }).click();
  const positions = () => page.locator("[data-meridian-seat]").evaluateAll(elements =>
    elements.map(el => [el.getBoundingClientRect().left, el.getBoundingClientRect().top + scrollY]));
  const before = await positions();
  expect(new Set(before.map(([, y]) => y)).size).toBe(1);
  await page.getByRole("button", { name: "Add Codex to seat D" }).press("Enter");
  await expect(setup.getByLabel("Open seat")).toHaveValue("D");
  const add = setup.getByRole("button", { name: "Add Codex player", exact: true });
  await expect(add).toBeDisabled();
  await setup.getByRole("button", { name: "Followed 1" }).click();
  await setup.getByRole("button", { name: /Following the River/ }).click();
  await expect(add).toBeEnabled();
  room.seats[3] = humanSeat("D", peer, "Late arrival");
  await expect(setup.getByRole("alert")).toContainText("Seat D is no longer open");
  await expect(add).toBeDisabled();
  await setup.getByLabel("Open seat").selectOption("B");
  await add.click();
  await expect(page.getByTestId("seat-B")).toContainText("Codex B");
  expect(writes.B).toEqual({ model: "fixture", reasoning_effort: "low", ultrafast: false, followed_deck_id: followed.id });
  expect(await positions()).toEqual(before);
  await expect(own.getByLabel("Select public deck")).toHaveValue("discover:" + publicDeck.id);
  await page.setViewportSize({ width: 375, height: 720 });
  await page.getByRole("button", { name: "Add Codex to seat C" }).click();
  await setup.getByRole("button", { name: "Fill vacant seats with Codex" }).click();
  await setup.getByRole("button", { name: "Discover" }).click();
  await setup.getByRole("searchbox").fill("garden");
  await setup.getByRole("button", { name: /Public Garden/ }).click();
  await expect(setup.getByLabel("Seat C deck")).toHaveValue("discover:" + publicDeck.id);
  await setup.getByRole("button", { name: "Browse decks for seat C" }).click();
  await setup.getByRole("button", { name: "Precons 1" }).click();
  await setup.getByRole("button", { name: /Forest precon/ }).click();
  await expect(setup.getByLabel("Seat C deck")).toHaveValue("precon:" + precon.id);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  await setup.getByRole("button", { name: "Add 1 Codex player" }).click();
  await expect(page.getByTestId("seat-C")).toContainText("Codex C");
  expect(writes.C).toEqual({ model: "fixture", reasoning_effort: "low", ultrafast: false, precon_id: precon.id });
  expect(Object.keys(writes)).toEqual(["B", "C"]);

  await page.route(url => url.pathname === roomPath + "/deck", route => {
    writes.A = route.request().postDataJSON();
    room.seats[0] = { ...room.seats[0], ready: true, deck: { ...deck, name: publicDeck.name, discovered: true } };
    return route.fulfill({ json: { deck: room.seats[0].deck, preflight: { trusted_only_ready: true }, format_legality: deck.format_legality } });
  });
  await page.getByTestId("submit-deck").click();
  await expect(page.getByTestId("deck-ready-summary")).toContainText(publicDeck.name);
  expect(writes.A).toMatchObject({ public_deck_id: publicDeck.id, saved_deck_id: null, decklist: "", source_url: null });
  expect(writes.A).not.toHaveProperty("followed_deck_id");
  await expect(page.getByTestId("start-game")).toBeEnabled();
});
