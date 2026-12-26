import { chromium, expect, test } from "@playwright/test";
import { checkOwner, guestJourney, principal } from "./support/accountJourney.ts";

test("@browser-lifecycle isolated guest profiles retain private decks and revoke logged-out sessions", async ({ baseURL }) => {
  test.setTimeout(180_000);
  if (!baseURL || new URL(baseURL).hostname !== "127.0.0.1") throw new Error("Requires isolated loopback");
  await guestJourney(directory => chromium.launchPersistentContext(directory, { baseURL, headless: true }), undefined, async (page, peer, owner, peerId) => {
    const key = "quorune:deck-draft:v1:" + owner.id + ":" + owner.deck;
    const rejected = async () => {
      await page.context().clearCookies();
      await page.reload();
      await expect(page.getByTestId("create-guest")).toBeVisible();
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
