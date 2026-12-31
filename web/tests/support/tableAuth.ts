import { expect, type Page } from "@playwright/test";
import { viewRevision } from "./progress.ts";

export interface EnterOptions {
  route?: string;
  exact?: boolean;
}

export async function enter(page: Page, name: string, options: EnterOptions = {}) {
  const { route = "/", exact = false } = options;
  await page.goto(route);
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("heading", { name: "Find your table", exact })).toBeVisible();
}

export async function submitImmediateAction(page: Page, actionId: string) {
  const revision = await viewRevision(page);
  await page.getByTestId(`action-${actionId}`).click();
  await expect.poll(() => viewRevision(page)).toBeGreaterThan(revision);
}

export async function submitOpenChoice(page: Page, force = false) {
  const revision = await viewRevision(page);
  if (force) {
    await page.getByTestId("submit-choice").click({ force: true });
  } else {
    await page.getByTestId("submit-choice").click();
  }
  await expect.poll(() => viewRevision(page)).toBeGreaterThan(revision);
}

export async function actionIsReady(page: Page, testId: string): Promise<boolean> {
  const action = page.getByTestId(testId);
  if (!(await action.isVisible().catch(() => false))) return false;
  return action.isEnabled({ timeout: 250 }).catch(() => false);
}

export async function practiceGame(page: Page, gameId: string) {
  return page.evaluate(async (id) => {
    const module = "/src/api.ts";
    const { api } = await import(module);
    return (await api.game(id)).game;
  }, gameId);
}

export async function disableAutoPass(page: Page) {
  await page.evaluate(async () => {
    const module = "/src/api.ts";
    const { api } = await import(module);
    const { guest_id: guest } = await api.tableSettings();
    await api.updateTableSettings(guest, { preferences: { autoPass: false } });
  });
}

export async function submitPrivateDeck(page: Page, name: string, commander: string, land: string) {
  await page.getByTestId("deck-paste-toggle").click();
  await page.getByTestId("deck-name").fill(name);
  await page.getByTestId("commander-name").fill(commander);
  await page.getByTestId("deck-list").fill("Commander:\n1 " + commander + "\n\nMainboard:\n99 " + land);
  await page.getByTestId("submit-deck").click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  await expect(page.getByRole("button", { name: "Change deck", exact: true })).toBeVisible();
}

export function canonicalizeState(state: unknown): string {
  return JSON.stringify(state, (_key, value: unknown) => {
    if (value === null || typeof value !== "object" || Array.isArray(value)) return value;
    const row = value as Record<string, unknown>;
    return Object.fromEntries(Object.keys(row).sort().map((key) => [key, row[key]]));
  });
}

export async function createRoomAndJoinSeatB(host: Page, guest: Page, options: { publicTable?: boolean } = {}) {
  await host.getByTestId("room-size").selectOption("2");
  if (options.publicTable) {
    await host.getByLabel("Table visibility").selectOption("public");
  }
  await host.getByTestId("create-room").click();
  const invite = await host.getByTestId("room-invite").textContent();
  expect(invite).toBeTruthy();
  await guest.getByTestId("invite-code").fill(invite!);
  await guest.getByTestId("seat-select").selectOption("B");
  await guest.getByTestId("join-room").click();
  return invite!;
}

export async function openDeckTextImport(page: Page, deckName: string, options: { publicListing?: boolean } = {}) {
  const workspace = page.getByRole("region", { name: "Deck workspace", exact: true });
  await workspace.getByLabel("Deck name", { exact: true }).fill(deckName);
  if (options.publicListing === false) {
    await workspace.getByLabel("List in Public decks", { exact: true }).uncheck();
  }
  await workspace.getByRole("button", { name: "Text and import", exact: true }).click();
  await workspace.getByRole("button", { name: "Deck text or JSON", exact: true }).click();
  return workspace;
}
