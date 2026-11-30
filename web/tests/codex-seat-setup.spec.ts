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

test("the public room host pairs and adds Codex only to an open seat", async ({ page, browser }, info) => {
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
  const pairingCode = "fixture-code-not-a-secret-0123456789";
  const wrongPairingCode = "fixture-invalid-code-012345678901234";
  const pairingCookie = "fixture_codex_pair=connected";
  const pairFirst = "Connect this browser to Codex before using an AI seat.";
  const startDenied = "The room host must start this match.";
  let startError = pairFirst;
  let rejectPairingCookie = false;
  let failFirstConnectedSettings = true;
  const posted: unknown[] = [];
  const added: string[] = [];
  let setupReads = 0;
  let releaseFirst = () => {};
  const firstMayFinish = new Promise<void>((resolve) => { releaseFirst = resolve; });
  await attachRoom(page, owner, () => room);
  await page.route((url) => url.pathname.startsWith(settingsPath), async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const headers = await request.allHeaders();
    const connected = !rejectPairingCookie && (headers.cookie?.split("; ").includes(pairingCookie) ?? false);
    if (path === settingsPath) {
      if (++setupReads === 1) {
        return route.fulfill({ status: 500, json: { detail: "Temporary settings failure." } });
      }
      if (connected && failFirstConnectedSettings) {
        if (connected) failFirstConnectedSettings = false;
        return route.fulfill({ status: 503, json: { detail: "Temporarily unavailable." } });
      }
      return route.fulfill({ json: { ...configuration, connected, models: connected ? configuration.models : [] } });
    }
    expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
    const body = request.postDataJSON();
    if (path === settingsPath + "/authorize") {
      expect(request.method()).toBe("POST");
      posted.push(body);
      if (body.code !== pairingCode) return route.fulfill({ status: 403, json: { detail: "Invalid pairing code." } });
      rejectPairingCookie = false;
      return route.fulfill({
        headers: { "Set-Cookie": pairingCookie + "; Path=/api/v1; HttpOnly; SameSite=Strict" },
        json: { connected: true },
      });
    }
    expect(connected).toBe(true);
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
    route.fulfill({ status: 403, json: { detail: startError } }));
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
  await expect(code).toHaveAttribute("type", "password");
  await code.fill(wrongPairingCode);
  await setup.getByRole("button", { name: "Pair Codex", exact: true }).click();
  await expect(setup.getByRole("alert")).toHaveText("Invalid pairing code.");
  await expect(code).toHaveValue("");
  await code.fill(pairingCode);
  await setup.getByRole("button", { name: "Pair Codex", exact: true }).click();
  await expect(setup.getByRole("alert")).toHaveText("Codex settings are temporarily unavailable.");
  await expect(code).toHaveCount(0);
  await setup.getByRole("button", { name: "Retry loading Codex settings" }).click();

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

  rejectPairingCookie = true;
  await page.getByTestId("start-game").click();
  await expect(page.getByRole("alert")).toHaveText(pairFirst);
  await expect(code).toBeVisible();
  await expect(code).toHaveValue("");
  await expect(add).toHaveCount(0);
  await code.fill(pairingCode);
  await setup.getByRole("button", { name: "Pair Codex", exact: true }).click();
  await expect(setup.getByText("This browser is paired for Codex seats.")).toBeVisible();
  await expect(page.getByText(pairFirst, { exact: true })).toHaveCount(0);
  await expect(code).toHaveCount(0);

  startError = startDenied;
  rejectPairingCookie = true;
  await page.getByTestId("start-game").click();
  await expect(page.getByRole("alert")).toHaveText(startDenied);
  await expect(code).toBeVisible();
  await code.fill(pairingCode);
  await setup.getByRole("button", { name: "Pair Codex", exact: true }).click();
  await expect(setup.getByText("This browser is paired for Codex seats.")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveText(startDenied);
  await expect(code).toHaveCount(0);
  await expect(page.getByTestId("seat-C").getByText("Other player", { exact: true })).toBeVisible();
  expect(added).toEqual(["B", "D"]);
  expect(posted).toEqual([
    { code: wrongPairingCode },
    { code: pairingCode },
    { model: "fixture-sol-id", reasoning_effort: "high", ultrafast: true,       name: "Codex test deck", decklist: list, instructions: "Keep a land-heavy hand." },
    { model: "fixture-sol-id", reasoning_effort: "high", ultrafast: true,       name: "Linked Codex list", commander: "Yargle and Multani", source_url: "https://archidekt.com/decks/1234" },
    { code: pairingCode },
    { code: pairingCode },
  ]);
  const storageValues = await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }));
  expect(storageValues.includes(pairingCode)).toBe(false);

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
    await expect(nonOwner.getByText("Codex seat connection", { exact: true })).toHaveCount(0);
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
