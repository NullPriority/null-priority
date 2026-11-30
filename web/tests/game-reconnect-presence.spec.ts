import { expect, test } from "@playwright/test";
import { projectedPacket, startPlaytestPod } from "./support/playtest";
import { openGameMenu } from "./support/startup";

test("@browser-lifecycle an authenticated seat reconnects after a dropped browser tab", async ({ browser }) => {
  test.setTimeout(120_000);
  const { contexts, pages: [host, player] } = await startPlaytestPod(browser, [
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Adeline, Resplendent Cathar", cards: "99 Plains" },
  ], 67267, { width: 1440, height: 820 }, undefined, async (page) => {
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
    const gameId = (await host.locator(".game-shell").getAttribute("data-game-id"))!;
    const seat = host.getByTestId("player-B");
    const badge = seat.getByText("Reconnecting", { exact: true });
    const initial = await projectedPacket(player);
    expect(initial.principal).toBe("pilot:B");
    const credentials = await player.evaluate(async () => {
      const module = "/src/api.ts";
      const { api } = await import(module);
      const { guest } = await api.me();
      const tab = sessionStorage.getItem("commander-browser-tab");
      const room = sessionStorage.getItem("commander-room");
      if (!tab || !room) throw new Error("The seated browser tab did not retain its session scope");
      return { tab, room, guestId: guest.guest_id };
    });
    await expect(badge).toHaveCount(0);
    await player.close();
    await expect(badge).toBeVisible();

    const returned = await contexts[1].newPage();
    await returned.addInitScript(({ tab, room }) => {
      sessionStorage.setItem("commander-browser-tab", tab);
      sessionStorage.setItem("commander-room", room);
    }, credentials);
    const connected = returned.waitForEvent("websocket", (stream) => new URL(stream.url()).pathname.endsWith("/stream"));
    await returned.goto("/");
    const socket = await connected;
    await expect(returned.getByTestId("connection-label")).toHaveText("Connected");
    await expect(returned.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
    expect(await returned.evaluate(async () => {
      const module = "/src/api.ts";
      const { api } = await import(module);
      return (await api.me()).guest.guest_id;
    })).toBe(credentials.guestId);
    const restored = await projectedPacket(returned);
    expect(restored.principal).toBe("pilot:B");
    expect(restored.view_revision).toBe(initial.view_revision);
    await expect(badge).toHaveCount(0);

    await openGameMenu(returned);
    const closed = socket.waitForEvent("close");
    await returned.getByRole("button", { name: "Leave room", exact: true }).click();
    await closed;
    await expect(returned.getByRole("heading", { name: "Find your table" })).toBeVisible();
    await expect(seat).toBeVisible();
    await expect(badge).toHaveCount(0);
    const unchanged = await projectedPacket(host);
    expect(unchanged.state.players.B.in).toBe(1);
    expect(unchanged.view_revision).toBe(initial.view_revision);
    await returned.getByRole("link", { name: "Games", exact: true }).click();
    await expect(returned.getByRole("button", { name: "Rejoin game", exact: true })).toBeVisible();
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
