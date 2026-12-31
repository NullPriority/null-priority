import { expect, type BrowserContext, type Page } from "@playwright/test";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

const menu = 'summary[aria-label="Account and tools"]';
const preferences = "/me/table-preferences";
const decks = "/me/decks";

export async function account(page: Page) {
  if (!await page.getByTestId("account-dialog").isVisible()) {
    if (!await page.getByTestId("account-settings").isVisible()) await page.locator(menu).click();
    await page.getByTestId("account-settings").click();
  }
  await expect(page.getByTestId("account-dialog")).toBeVisible();
}

export async function api(page: Page, path: string, method = "GET", data?: unknown) {
  return page.evaluate(async ({ path, method, data }) => {
    const tab = sessionStorage.getItem("commander-browser-tab");
    if (!tab) throw new Error("The browser did not establish an account tab");
    const cookies = document.cookie.split(";").map(c => c.trim());
    const csrf = cookies.find(c => c.startsWith("commander_csrf_" + location.port + "="))
      ?? cookies.find(c => c.startsWith("commander_csrf="));
    const result = await fetch("/api/v1" + path, {
      method, cache: "no-store", credentials: "same-origin",
      headers: {
        "X-Commander-Tab": tab,
        ...(method === "GET" ? {} : {
          "Content-Type": "application/json",
          "X-CSRF-Token": decodeURIComponent(csrf?.split("=", 2)[1] ?? ""),
        }),
      },
      body: data === undefined ? undefined : JSON.stringify(data),
    });
    return { status: result.status, body: await result.json().catch(() => null) };
  }, { path, method, data });
}

export async function principal(page: Page) {
  await expect(page.locator(menu + ', [data-testid="account-settings"]:visible').first()).toBeVisible();
  const me = await api(page, "/me");
  expect(me.status).toBe(200);
  expect(me.body.guest.guest_id).toMatch(/^[a-f0-9]{32}$/);
  return me.body.guest.guest_id as string;
}

async function guest(page: Page, name: string) {
  await page.goto("/");
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
  return principal(page);
}

export type SavedAccount = { id: string; deck: string };

export async function checkOwner(page: Page, owner: SavedAccount) {
  expect(await principal(page)).toBe(owner.id);
  const settings = await api(page, preferences);
  expect(settings.body).toMatchObject({ guest_id: owner.id, preferences: { handWidth: 41 } });
  const saved = await api(page, decks);
  expect(saved.body.decks).toContainEqual(expect.objectContaining({ id: owner.deck, public: false }));
}

export async function logout(page: Page, anonymous: boolean, open: (directory: string) => Promise<BrowserContext>) {
  await account(page);
  const tab = await page.evaluate(() => sessionStorage.getItem("commander-browser-tab"));
  const origin = new URL(page.url()).origin;
  const stale = await open("");
  try {
    await stale.addCookies(await page.context().cookies(origin));
    const probe = await stale.newPage();
    await probe.goto("/api/v1/health");
    const status = () => probe.evaluate(async tab => (await fetch("/api/v1/me", {
      cache: "no-store", headers: { "X-Commander-Tab": tab! },
    })).status, tab);
    expect(await status()).toBe(200);
    await page.getByTestId("account-dialog").getByTestId("sign-out").click();
    if (anonymous) {
      await expect(page.getByTestId("guest-logout-warning")).toBeVisible();
      await page.getByTestId("keep-guest").click();
      await expect(page.getByTestId("link-email")).toBeVisible();
      await page.getByTestId("account-dialog").getByTestId("sign-out").click();
      await page.getByTestId("confirm-guest-logout").click();
    }
    await expect(page.getByTestId("create-guest")).toBeVisible();
    expect(await status()).toBe(401);
    await page.reload();
    await expect(page.getByTestId("create-guest")).toBeVisible();
    expect((await api(page, "/me")).status).toBe(401);
  } finally {
    await stale.close();
  }
}

export async function guestJourney(
  open: (directory: string) => Promise<BrowserContext>,
  restart?: () => Promise<void>,
  linkedChecks?: (a: Page, b: Page, owner: SavedAccount, peer: string) => Promise<void>,
) {
  const dir = await mkdtemp(join(tmpdir(), "np-account-"));
  const contexts = new Set<BrowserContext>();
  async function profile(name: string) {
    const context = await open(join(dir, name));
    contexts.add(context);
    return context.pages()[0] ?? await context.newPage();
  }
  async function closeAll() {
    for (const context of contexts) await context.close();
    contexts.clear();
  }
  try {
    const a = await profile("a");
    const id = await guest(a, "Browser owner");
    const saved = await api(a, decks + "/draft", "POST", {
      name: "Private browser deck", public: false,
      entries: [{ name: "Mountain", board: "mainboard", quantity: 1 }],
    });
    expect(saved.status).toBe(200);
    const owner = { id, deck: saved.body.deck.id as string };
    expect(owner.deck).toBeTruthy();
    expect((await api(a, preferences, "PATCH", { guest_id: id, preferences: { handWidth: 41 } })).status).toBe(200);
    await a.reload();
    await checkOwner(a, owner);
    const otherTab = await a.context().newPage();
    await otherTab.goto("/");
    await expect(otherTab.getByTestId("create-guest")).toBeVisible();
    await checkOwner(a, owner);
    await otherTab.close();
    const reopened = await a.context().newPage();
    await a.close();
    await reopened.goto("/");
    await checkOwner(reopened, owner);
    await closeAll();
    await restart?.();
    const back = await profile("a");
    await back.goto("/");
    await checkOwner(back, owner);
    const b = await profile("b");
    const peer = await guest(b, "Browser peer");
    expect(peer).not.toBe(id);
    const inventory = await api(b, decks);
    expect(inventory.status).toBe(200);
    expect(inventory.body.decks).not.toContainEqual(expect.objectContaining({ id: owner.deck }));
    expect((await api(b, decks + "/" + owner.deck)).status).toBe(404);
    expect((await api(b, decks + "/" + owner.deck + "/primer", "PUT",
      { markdown: "Foreign change", visibility: "private" })).status).toBe(404);
    expect((await api(b, preferences, "PATCH", { guest_id: id, preferences: { handWidth: 35 } })).status).toBe(403);
    await checkOwner(back, owner);
    await linkedChecks?.(back, b, owner, peer);
    await logout(b, true, open);
  } finally {
    await closeAll();
    await rm(dir, { recursive: true, force: true, maxRetries: 5 });
  }
}
