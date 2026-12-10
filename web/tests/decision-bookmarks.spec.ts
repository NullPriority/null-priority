import { expect, test } from "@playwright/test";
import { projectedPacket, startPlaytestPod } from "./support/playtest";
import { openGameMenu } from "./support/startup";

test("@browser-lifecycle a pilot privately bookmarks a decision while the profile history stays hidden", async ({ browser }) => {
  test.setTimeout(120_000);
  const { contexts, pages: [host, peer] } = await startPlaytestPod(browser, [
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Adeline, Resplendent Cathar", cards: "99 Plains" },
  ], 74611, { width: 1440, height: 820 }, undefined, async (page) => {
    await page.context().route("**/api/v1/cards/*/image?*", (route) => route.abort());
  }, async (owner) => {
    await owner.evaluate(async () => {
      const module = "/src/api.ts";
      const { api } = await import(module);
      const { guest_id: guest } = await api.tableSettings();
      await api.updateTableSettings(guest, { preferences: { autoPass: false } });
    });
  });
  try {
    const before = await projectedPacket(host);
    const label = "Private priority reminder";
    await openGameMenu(peer);
    await expect(peer.getByRole("button", { name: "Bookmark decision" })).toHaveCount(0);
    await openGameMenu(host);
    await host.getByRole("button", { name: "Bookmark decision", exact: true }).click();
    await host.getByLabel("Private label", { exact: true }).fill(label);
    const saving = host.waitForResponse((response) => response.request().method() === "POST"
      && new URL(response.url()).pathname.endsWith("/decision-bookmarks"));
    await host.getByRole("button", { name: "Save bookmark", exact: true }).click();
    const saved = await saving;
    expect(saved.ok(), await saved.text()).toBe(true);
    expect(saved.request().postDataJSON()).toEqual({
      decision_id: before.decision.id, expected_view_revision: before.view_revision, label,
    });
    await expect(host.getByText("Bookmark saved.", { exact: true })).toBeVisible();
    expect((await projectedPacket(host)).view_revision).toBe(before.view_revision);

    for (const page of [host, peer]) {
      await page.getByRole("button", { name: "Leave room", exact: true }).click();
      await page.getByRole("link", { name: "Your profile", exact: true }).click();
    }
    const history = (page: typeof host) => page.evaluate(async () => {
      const module = "/src/api.ts";
      const { request } = await import(module);
      return await request("/api/v1/me/decision-bookmarks");
    });
    for (const page of [host, peer]) {
      await expect(page.getByRole("region", { name: "Recent decision bookmarks" })).toHaveCount(0);
    }
    expect(JSON.stringify(await history(host))).toContain(label);
    expect(JSON.stringify(await history(peer))).not.toContain(label);

    await host.getByRole("link", { name: "Games", exact: true }).click();
    await host.getByRole("button", { name: "Rejoin game", exact: true }).click();
    await expect(host.getByTestId("connection-label")).toHaveText("Connected");
    const rejoined = await projectedPacket(host);
    expect(rejoined.principal).toBe(before.principal);
    expect(rejoined.view_revision).toBe(before.view_revision);
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
