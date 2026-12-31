import { expect, test, type Browser } from "@playwright/test";
import { clickMove, projectedPacket, startRulesPod } from "./support/playtest.ts";
import { openGameMenu } from "./support/startup.ts";
import { disableAutoPass } from "./support/tableAuth.ts";

test("@browser-lifecycle an authenticated seat reconnects after a dropped browser tab", async ({ browser }) => {
  test.skip(process.env.VITE_TABLETOP_ENABLED !== "0" && process.env.VITE_TABLETOP_DUAL_RENDERER === "0",
    "Meridian-only build");
  await exerciseReconnect(browser, "/", false);
});

test("@browser-lifecycle Meridian shows remote reconnect presence on the affected seat", async ({ browser }) => {
  test.skip(process.env.VITE_TABLETOP_ENABLED === "0", "Classic-only build");
  const path = process.env.VITE_TABLETOP_DUAL_RENDERER === "0" ? "/" : "/tabletop";
  await exerciseReconnect(browser, path, true);
});

async function exerciseReconnect(browser: Browser, path: "/" | "/tabletop", meridian: boolean) {
  test.setTimeout(120_000);
  const { contexts, pages: [host, player] } = await startRulesPod(browser, [
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Adeline, Resplendent Cathar", cards: "99 Plains" },
  ], 67267, { width: 1440, height: 820 }, undefined, async (page) => {
    await page.context().route("**/api/v1/cards/*/image?*", (route) => route.abort());
  }, async (owner) => {
    await disableAutoPass(owner);
  }, [path, path]);
  try {
    const board = host.getByTestId("meridian-field");
    if (meridian) {
      await expect(board).toBeVisible();
      for (const page of [host, player]) {
        const hold = page.getByTestId("hold-priority-toggle");
        if (await hold.getAttribute("aria-pressed") === "false") await hold.click();
        await expect(hold).toHaveAttribute("aria-pressed", "true");
      }
      if (await host.getByTestId("action-pass").isEnabled({ timeout: 1_000 }).catch(() => false)) {
        await clickMove(host, host.getByTestId("action-pass"));
      }
      await expect(player.getByTestId("action-pass")).toBeEnabled();
    }
    const gameId = (await host.locator(".game-shell").getAttribute("data-game-id"))!;
    const seat = host.getByTestId("player-B");
    const badge = seat.getByRole("status").filter({ hasText: /^Reconnecting$/ });
    const initial = await projectedPacket(player);
    const hostInitial = await projectedPacket(host);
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

    async function reopenSeat(context = contexts[1]) {
      const page = await context.newPage();
      await page.addInitScript(({ tab, room }) => {
        sessionStorage.setItem("commander-browser-tab", tab);
        sessionStorage.setItem("commander-room", room);
      }, credentials);
      const [socket] = await Promise.all([
        page.waitForEvent("websocket", {
          predicate: stream => new URL(stream.url()).pathname.endsWith("/stream"),
          timeout: 20_000,
        }),
        page.goto(path),
      ]);
      await expect(page.getByTestId("connection-label")).toHaveText("Connected");
      await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      return { page, socket };
    }

    await expect(badge).toHaveCount(0);
    if (meridian) {
      // A duplicated live tab is intentionally isolated. A second authenticated
      // connection uses a separate browser profile and the real seat cookie.
      const origin = new URL(player.url()).origin;
      const peer = await browser.newContext({ baseURL: origin, viewport: { width: 1440, height: 820 } });
      try {
        await peer.addCookies(await contexts[1].cookies(origin));
        await peer.route("**/api/v1/cards/*/image?*", route => route.abort());
        const { page: secondTab } = await reopenSeat(peer);
        const simultaneous = await projectedPacket(secondTab);
        expect(simultaneous.principal).toBe("pilot:B");
        expect(simultaneous.decision?.id).toBe(initial.decision?.id);
        await expect(badge).toHaveCount(0);
      } finally {
        await peer.close();
      }
      await expect(player.getByTestId("connection-label")).toHaveText("Connected");
      await expect(badge).toHaveCount(0);
    }
    await player.close();
    await expect(badge).toBeVisible({ timeout: 10_000 });
    if (meridian) {
      await expect(badge).toHaveAccessibleName("Seat B connection");
      await host.setViewportSize({ width: 390, height: 844 });
      const frame = host.locator('[data-meridian-frame="live"]');
      await expect(frame).toHaveAttribute("data-compact-table", "true");
      await expect(seat.getByRole("button", { name: /^Seat B,.*Priority$/ })).toBeVisible();
      await expect(badge).toBeInViewport({ ratio: 1 });
      for (const name of ["Show stack", "Collapse hand"]) {
        const control = board.getByRole("button", { name, exact: true });
        await control.click({ trial: true });
        const [status, button] = await Promise.all([badge.boundingBox(), control.boundingBox()]);
        if (!status || !button) throw new Error(`Missing layout bounds for Reconnecting or ${name}`);
        const overlaps = status.x < button.x + button.width && button.x < status.x + status.width &&
          status.y < button.y + button.height && button.y < status.y + status.height;
        expect(overlaps, `Reconnecting overlaps ${name}`).toBe(false);
      }
    }
    await expect(host.getByTestId("player-A").getByText("Reconnecting", { exact: true })).toHaveCount(0);
    await expect(host.getByTestId("connection-label")).toHaveText("Connected");
    expect((await projectedPacket(host)).decision?.id).toBe(hostInitial.decision?.id);

    const { page: returned, socket } = await reopenSeat();
    expect(await returned.evaluate(async () => {
      const module = "/src/api.ts";
      const { api } = await import(module);
      return (await api.me()).guest.guest_id;
    })).toBe(credentials.guestId);
    const restored = await projectedPacket(returned);
    expect(restored.principal).toBe("pilot:B");
    expect(restored.view_revision).toBe(initial.view_revision);
    expect(restored.decision?.id).toBe(initial.decision?.id);
    await expect(returned.getByTestId("player-B").getByText("Reconnecting", { exact: true })).toHaveCount(0);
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
    await returned.getByRole("link", { name: meridian ? "Tables" : "Games", exact: true }).click({ timeout: 10_000 });
    await expect(returned.getByRole("button", { name: meridian ? "Resume game" : "Rejoin game", exact: true })).toBeVisible();
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
}
