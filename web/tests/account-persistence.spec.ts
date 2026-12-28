import { chromium, expect, test } from "@playwright/test";
import { checkOwner, guestJourney, principal } from "./support/accountJourney.ts";

test("@browser-lifecycle only a returning guest gets a dismissible recovery offer", async ({ context, page, baseURL }) => {
  test.skip(process.env.VITE_GUEST_RETURN !== "1", "Opt-in guest return prototype");
  if (!baseURL || new URL(baseURL).hostname !== "127.0.0.1") throw new Error("Requires isolated loopback");
  await context.route("**/api/v1/auth/providers", route => route.fulfill({ json: { discord: true } }));
  await page.goto("/");
  await page.getByTestId("display-name").fill("Returning player");
  await page.getByTestId("create-guest").click();
  const id = await principal(page);
  await expect(page.getByTestId("guest-return")).toHaveCount(0);
  const peer = await context.newPage();
  await peer.goto("/");
  await expect(peer.getByTestId("create-guest")).toBeVisible();
  await expect(peer.getByTestId("guest-return")).toHaveCount(0);
  await peer.close();

  async function reopen(previous: typeof page) {
    const next = await context.newPage();
    await previous.close();
    await next.goto("/");
    expect(await principal(next)).toBe(id);
    const offer = next.getByRole("complementary", { name: "Returning guest" });
    await expect(offer).toBeVisible();
    await expect(offer).toContainText("Link Discord to keep playing on any device.");
    await expect(offer).not.toContainText("Returning player");
    await expect(next.getByTestId("account-dialog")).toHaveCount(0);
    return { next, offer };
  }
  const first = await reopen(page);
  await first.offer.getByRole("button", { name: "Not now" }).click();
  await expect(first.offer).toHaveCount(0);
  await first.next.reload();
  expect(await principal(first.next)).toBe(id);
  await expect(first.offer).toHaveCount(0);

  const second = await reopen(first.next);
  await second.next.route("**/api/v1/auth/discord/start", route => route.fulfill({ status: 409, json: {} }));
  await second.offer.getByRole("button", { name: "Link a sign-in method" }).click();
  const start = second.next.waitForRequest("**/api/v1/auth/discord/start");
  await second.next.getByTestId("link-discord").click();
  expect((await start).postDataJSON()).toEqual({ link_current: true });
  await expect(second.next.getByTestId("account-conflict")).toBeVisible();
  await second.next.keyboard.press("Escape");
  await expect(second.offer).toHaveCount(0);
  expect(await principal(second.next)).toBe(id);

  const third = await reopen(second.next);
  await third.offer.getByRole("button", { name: "Not you?" }).click();
  await expect(third.next.getByTestId("guest-logout-warning")).toBeVisible();
  await third.next.getByTestId("confirm-guest-logout").click();
  await expect(third.next.getByTestId("create-guest")).toBeVisible();
  await expect(third.offer).toHaveCount(0);
});

test("@browser-lifecycle isolated guest profiles retain private decks and revoke logged-out sessions", async ({ baseURL }) => {
  test.setTimeout(180_000);
  if (!baseURL || new URL(baseURL).hostname !== "127.0.0.1") throw new Error("Requires isolated loopback");
  await guestJourney(directory => chromium.launchPersistentContext(directory, { baseURL, headless: true }), undefined, async (page, peer, owner, peerId) => {
    const key = "quorune:deck-draft:v1:" + owner.id + ":" + owner.deck;
    const rejected = async () => {
      await page.context().clearCookies();
      await page.reload();
      await expect(page.getByTestId("create-guest")).toBeVisible();
      await expect(page.getByTestId("display-name")).toHaveAccessibleDescription(/we can’t recover your guest account/);
      await expect(page.getByText("Unsent deck edit")).toHaveCount(0);
      expect(await page.evaluate(() => sessionStorage.getItem("np:active-profile"))).toBeNull();
    };
    const cookies = await page.context().cookies();
    const draft = JSON.stringify({ name: "Unsent deck edit" });
    const readDraft = () => page.evaluate(k => localStorage.getItem(k), key);
    await page.evaluate(({ k, v }) => localStorage.setItem(k, v), { k: key, v: draft });
    await rejected();
    await page.reload();
    await expect(page.getByTestId("create-guest")).toBeVisible();
    await page.context().addCookies(cookies);
    await page.reload();
    await checkOwner(page, owner);
    expect(await readDraft()).toBe(draft);

    await rejected();
    await page.getByTestId("display-name").fill("Replacement guest");
    await page.getByTestId("create-guest").click();
    expect(await principal(page)).not.toBe(owner.id);
    expect(await readDraft()).toBeNull();
    expect(await principal(peer)).toBe(peerId);
  });
});
