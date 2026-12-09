import { expect, test, type Page } from "@playwright/test";
import type { CodexSeatConfiguration, Room, Seat } from "../src/api";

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
      case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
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
  await setup.getByRole("combobox", { name: "Deck source", exact: true }).selectOption({ label: "Moxfield or Archidekt link" });
  const link = setup.getByLabel("Public deck link");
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
