import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { executableChoices, initialChoices, validateChoices } from "../src/choices.ts";
import type { ChoiceForm } from "../src/generated/protocol.ts";
import { clickMove, projectedPacket } from "./support/playtest";
import { openGameMenu } from "./support/startup";

type NativePack = {
  cards: { id: string; name: string }[];
  decks: { name: string; commander: string; main: { card: string; quantity: number }[] }[];
};

function submittedDeck(pack: NativePack, index: number) {
  const names = new Map(pack.cards.map(card => [card.id, card.name]));
  const deck = pack.decks[index];
  const commander = names.get(deck.commander)!;
  const main = deck.main.map(card => `${card.quantity} ${names.get(card.card)}`).join("\n");
  return { name: deck.name, commander, list: `Commander:\n1 ${commander}\n\nMainboard:\n${main}` };
}

async function useDeck(page: Page, deck: { name: string; commander: string; list: string }) {
  const textEditor = page.getByRole("button", { name: "Edit as text", exact: true });
  const paste = page.getByTestId("deck-paste-toggle");
  const list = page.getByTestId("deck-list");
  await expect(paste.or(textEditor)).toBeVisible();
  if (await textEditor.isVisible()) await textEditor.click();
  if (!await list.isVisible()) await paste.click();
  await expect(list).toBeVisible();
  await page.getByTestId("deck-name").fill(deck.name);
  await page.getByTestId("commander-name").fill(deck.commander);
  await list.fill(deck.list);
  const checked = page.waitForResponse(response =>
    response.request().method() === "PUT" && /\/api\/v1\/rooms\/[^/]+\/deck$/.test(new URL(response.url()).pathname));
  await page.getByTestId("submit-deck").click();
  await page.getByRole("button", { name: "Use without saving", exact: true }).click();
  const response = await checked;
  expect(response.ok(), await response.text()).toBe(true);
}

test("@browser-native editable payment prefixes omit unselected ranges without filling required choices", () => {
  const form: ChoiceForm = {
    v: 1,
    submit_label: "Cast",
    fields: [
      { name: "slot-1", label: "Target", control: "refs", required: true, minimum: 1, maximum: 1,
        options: [{ value: "A" }, { value: "B" }] },
      { name: "slot-2", label: "Reserve U mana", control: "integer", required: false,
        minimum: 0, maximum: 1, default: null, native_payment_role: "extension" },
    ],
  };
  const draft = initialChoices(form);
  expect(draft["slot-2"]).toBeNull();
  expect(executableChoices(form, draft)).not.toHaveProperty("slot-2");
  expect(validateChoices(form, draft)).not.toEqual([]);
  const selected = { ...draft, "slot-1": ["B"] };
  expect(validateChoices(form, selected)).toEqual([]);
  expect(executableChoices(form, selected)).toEqual({ "slot-1": ["B"] });
});

test("@browser-native authenticated room starts a supported native duel with Local AI", async ({ page }) => {
  const packFile = process.env.MTG_NATIVE_GAME_PACK;
  test.skip(!packFile, "requires a verified native pack and the matching isolated extension");
  const pack = JSON.parse(readFileSync(packFile!, "utf8")) as NativePack;
  expect(pack.decks.length).toBeGreaterThanOrEqual(2);
  const a = submittedDeck(pack, 0);
  const b = submittedDeck(pack, 1);
  const original = readFileSync(new URL("../../examples/zimone-and-dina.txt", import.meta.url), "utf8");

  // Images are orthogonal to this fixture and may not fetch externally.
  await page.route("**/api/v1/cards/*/image**", route => route.abort());
  const holdWrites: string[] = [];
  page.on("request", request => {
    if (request.method() !== "GET" && request.url().endsWith("/priority-holds")) holdWrites.push(request.method());
  });
  await page.goto("/");
  await page.getByTestId("display-name").fill("Native browser pilot");
  await page.getByTestId("create-guest").click();
  await page.getByTestId("room-size").selectOption("2");
  await page.getByTestId("create-room").click();
  const native = page.getByRole("checkbox", { name: "Experimental native rules" });
  await expect(native).toBeVisible();
  await expect(native).not.toBeChecked();
  await expect(native).toHaveAccessibleDescription(/manual priority/i);

  const localAi = page.locator("details").filter({ has: page.getByText("Add Local AI", { exact: true }) });
  await localAi.locator("summary").first().click();
  await localAi.getByLabel("AI deck source").selectOption("text");
  await localAi.getByLabel("Deck name", { exact: true }).fill(b.name);
  await localAi.getByLabel("AI deck list").fill(b.list);
  const assignment = page.waitForResponse(/\/local-ai-seats\/B$/);
  await localAi.getByRole("button", { name: "Add Local AI player" }).click();
  expect((await assignment).ok()).toBe(true);
  await useDeck(page, { name: "Original Zimone and Dina", commander: "Zimone and Dina", list: original });

  const start = async () => {
    const result = page.waitForResponse(response =>
      response.request().method() === "POST" && /\/api\/v1\/rooms\/[^/]+\/start$/.test(new URL(response.url()).pathname));
    await page.getByTestId("start-game").click();
    return result;
  };
  await native.check();
  const rejected = await start();
  expect(rejected.status()).toBe(409);
  expect(rejected.request().postDataJSON().backend).toBe("native");
  await expect(page.getByRole("alert")).toContainText(/native rules profile cannot start/i);
  await expect(page.getByTestId("seat-A")).toContainText("Original Zimone and Dina");

  await page.getByTestId("unready-deck").click();
  await useDeck(page, a);
  await page.getByRole("combobox", { name: "Starting player" }).selectOption("B");
  await native.check();
  const started = await start();
  expect(started.ok(), await started.text()).toBe(true);
  expect((await started.json()).game_id).toMatch(/^native_/);
  await expect(page.locator(".game-shell")).toBeVisible();
  await expect.poll(async () => (await projectedPacket(page)).view_revision).toBeGreaterThan(0);
  await expect.poll(async () => (await projectedPacket(page)).decision?.actor).toBe("A");
  const before = await projectedPacket(page);
  expect(before.principal).toBe("pilot:A");
  expect(before.state.players.A.hand).toBeDefined();
  expect(before.state.players.B).not.toHaveProperty("hand");
  await expect(page.getByText("Manual priority", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Auto-pass" })).toHaveCount(0);

  await page.reload();
  await expect.poll(async () => (await projectedPacket(page)).decision?.id).toBe(before.decision.id);
  await clickMove(page, page.getByRole("button", { name: /^Keep/ }).first());
  expect((await projectedPacket(page)).view_revision).toBeGreaterThan(before.view_revision);

  await openGameMenu(page);
  await page.getByTestId("stop-reason").fill("Pause native fixture");
  const stopped = page.waitForResponse(response => response.url().endsWith("/stop") && response.request().method() === "POST");
  await page.getByTestId("stop-game").click();
  expect((await stopped).ok()).toBe(true);
  const held = (await projectedPacket(page)).view_revision;
  await expect.poll(async () => (await projectedPacket(page)).decision).toBeNull();
  expect((await projectedPacket(page)).view_revision).toBe(held);
  await openGameMenu(page);
  const resumed = page.waitForResponse(response => response.url().endsWith("/resume") && response.request().method() === "POST");
  await page.getByTestId("resume-game").click();
  expect((await resumed).ok()).toBe(true);
  expect(holdWrites).toEqual([]);
});

test("@browser-native direct duel keeps the signed-in pilot and native priority settings", async ({ page }) => {
  const packFile = process.env.MTG_NATIVE_GAME_PACK;
  test.skip(!packFile, "requires a verified native pack and the matching isolated extension");
  const pack = JSON.parse(readFileSync(packFile!, "utf8")) as NativePack;
  const a = submittedDeck(pack, 0);
  const b = submittedDeck(pack, 1);

  await page.route("**/api/v1/cards/*/image**", route => route.abort());
  await page.goto("/");
  await page.getByTestId("display-name").fill("Returning native pilot");
  const registered = page.waitForResponse(response => response.url().endsWith("/api/v1/guests") && response.request().method() === "POST");
  await page.getByTestId("create-guest").click();
  const guest = (await (await registered).json()).guest;
  await expect(page.getByTestId("create-room")).toBeVisible();

  const restored = page.waitForResponse(response => new URL(response.url()).pathname === "/api/v1/me" && response.ok());
  await page.goto("/duel");
  expect((await (await restored).json()).guest.guest_id).toBe(guest.guest_id);
  const duel = page.getByTestId("duel");
  async function importDeck(deck: typeof a) {
    await duel.getByRole("button", { name: "Import", exact: true }).click();
    await duel.getByLabel("Deck list", { exact: true }).fill(deck.list);
    await duel.getByLabel("Deck name", { exact: true }).fill(deck.name);
    await duel.getByLabel("Commander", { exact: true }).fill(deck.commander);
  }
  await importDeck(a);
  await duel.getByRole("button", { name: "Choose bot deck" }).click();
  await importDeck(b);
  const difficulty = duel.getByRole("slider", { name: "AI difficulty" });
  await difficulty.press("Home");
  await difficulty.press("ArrowRight");
  const rules = duel.getByRole("checkbox", { name: "Experimental native rules" });
  await rules.check();
  await expect(difficulty).toHaveCount(0);
  await rules.uncheck();
  await expect(difficulty).toHaveValue("2");
  await rules.check();
  const nativePriority = duel.getByRole("checkbox", { name: "Native priority stops and Pass Turn" });
  await nativePriority.check();
  const started = page.waitForResponse(response => response.request().method() === "POST" && /\/api\/v1\/rooms\/[^/]+\/start$/.test(new URL(response.url()).pathname));
  await duel.getByTestId("local-ai-start").click();
  const result = await started;
  expect(result.ok(), await result.text()).toBe(true);
  expect(result.request().postDataJSON()).toMatchObject({ backend: "native", native_priority_controls: true });
  await expect.poll(async () => (await projectedPacket(page)).decision?.actor).toBe("A");
  const opening = await projectedPacket(page);
  expect(opening.principal).toBe("pilot:A");
  expect(opening.state.players.B).not.toHaveProperty("hand");

  const control = page.getByRole("button", { name: /^(Manual priority|Auto-pass empty priority)$/ });
  if (!await control.isVisible()) await openGameMenu(page);
  await expect(control).toBeVisible();
  const startingLabel = await control.textContent();
  const manual = startingLabel === "Auto-pass empty priority";
  const saved = page.waitForResponse(response => response.url().endsWith("/priority-holds")
    && response.request().method() === "PUT" && response.request().postDataJSON().preserve_empty === manual);
  await control.click();
  const savedPolicy = await saved;
  expect(savedPolicy.ok(), await savedPolicy.text()).toBe(true);
  expect((await savedPolicy.json()).policy.seat).toBe("A");
  await expect(control).toHaveText(manual ? "Manual priority" : "Auto-pass empty priority");
  expect((await projectedPacket(page)).decision.id).toBe(opening.decision.id);

  const returned = page.waitForResponse(response => new URL(response.url()).pathname === "/api/v1/me" && response.ok());
  await page.reload();
  expect((await (await returned).json()).guest.guest_id).toBe(guest.guest_id);
  await expect.poll(async () => (await projectedPacket(page)).decision?.id).toBe(opening.decision.id);
  if (!await control.isVisible()) await openGameMenu(page);
  await expect(control).toHaveText(manual ? "Manual priority" : "Auto-pass empty priority");
});
