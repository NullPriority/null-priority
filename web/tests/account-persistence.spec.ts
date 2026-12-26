import { chromium, test } from "@playwright/test";
import { guestJourney } from "./support/accountJourney.ts";

test("@browser-lifecycle isolated guest profiles retain private decks and revoke logged-out sessions", async ({ baseURL }) => {
  test.setTimeout(180_000);
  if (!baseURL || new URL(baseURL).hostname !== "127.0.0.1") throw new Error("Requires isolated loopback");
  await guestJourney(directory => chromium.launchPersistentContext(directory, { baseURL, headless: true }));
});
