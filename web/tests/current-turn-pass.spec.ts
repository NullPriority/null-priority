import { expect, test } from "@playwright/test";
import { boardCard, castOffer, clickMove, driveTo, projectedPacket, projectedState, startPlaytestPod } from "./support/playtest.ts";
import { recordOffer } from "./support/liveInteractions.ts";
import { driveUntil } from "./support/progress.ts";

test("@browser-rules @playtest-yield Pass turn honors a scoped stop, resumes, and returns on your next turn", async ({ browser }, info) => {
  test.setTimeout(300_000);
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander: "Yargle and Multani", cards: "1 Soul-Guide Lantern\n98 Swamp" },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
  ], 323);
  const [host, opponent] = pages;
  const tray = host.getByTestId("decision-panel");
  try {
    const turn = (await projectedState(host)).turn as { fast_empty_priority?: boolean };
    const serverHolds = turn.fast_empty_priority === true;
    const land = tray.locator('[data-testid^="action-play-land:"]').first();
    await driveTo(pages, land, info, "Play Lantern’s mana source");
    await clickMove(host, land);
    const stops = opponent.getByText("Priority stops", { exact: true });
    await stops.click();
    const stackHold = opponent.getByRole("checkbox", { name: "New spells and abilities" });
    await stackHold.check();
    await expect(opponent.getByText("Syncing priority stops…", { exact: true })).toHaveCount(0);
    await stops.click();
    const cast = castOffer(host, "Soul-Guide Lantern");
    await driveTo(pages, cast, info, "Offer the Lantern spell");
    await clickMove(host, cast);

    await expect(opponent.getByText("Priority held · New object on the stack", { exact: true })).toBeVisible();
    await clickMove(opponent, opponent.getByTestId("action-pass"));
    await stops.click();
    await stackHold.uncheck();
    await expect(opponent.getByText("Syncing priority stops…", { exact: true })).toHaveCount(0);
    await stops.click();

    const activation = tray.locator('[data-testid^="action-activate:"]').filter({ hasText: "Soul-Guide Lantern" }).first();
    await driveTo(pages, activation, info, "Wait for the activation stop");
    const railCombat = opponent.getByTestId("phase-rail").getByRole("button", { name: /^Combat\b/ });
    await railCombat.click();
    const endOfCombat = opponent.getByRole("group", { name: "Priority steps" })
      .getByRole("button", { name: "End of combat", exact: true });
    await endOfCombat.click();
    await expect(endOfCombat).toHaveAttribute("aria-pressed", "true");
    await expect(opponent.getByText("Syncing priority stops…", { exact: true })).toHaveCount(0);
    await railCombat.click();
    await expect(activation).toBeVisible();
    const activationId = (await activation.getAttribute("data-testid"))?.replace("action-", "");
    expect(activationId).toBeTruthy();

    const { decision } = await projectedPacket(host);
    const receipt = host.waitForResponse((response) => response.request().method() === "POST"
      && response.url().endsWith("/commands") && response.request().postDataJSON().action_id === "pass");
    await host.getByTestId("table-bottom-dock").getByRole("button", { name: "Pass turn", exact: true }).click();
    const response = await receipt;
    expect((await response.json()).receipt.code).toBe("accepted");
    expect(response.request().postDataJSON().choices.pass_turn_sequence).toBe(1);
    expect(response.request().postDataJSON().choices.ignored_activation_ids).toContain(activationId);
    recordOffer(decision, response.request().postDataJSON(), false);
    await expect(opponent.getByText("Priority held · End of combat", { exact: true })).toBeVisible({ timeout: 60_000 });
    await expect(opponent.getByTestId("exact-step-label")).toHaveText(/end of combat/i);
    await expect(opponent.getByTestId("decision-panel").locator('[data-testid^="action-activate:"]')).toHaveCount(0);
    const hostDock = host.getByTestId("table-bottom-dock");
    await hostDock.getByRole("button", { name: "Cancel pass turn", exact: true }).click();
    await expect(host.getByText("Syncing priority stops…", { exact: true })).toHaveCount(0);
    await clickMove(opponent, opponent.getByTestId("action-pass"));
    await expect(hostDock.getByText("Priority held · Pass turn canceled", { exact: true })).toBeVisible();

    const hostStops = hostDock.locator(".priority-controls");
    await hostStops.getByText("Priority stops", { exact: true }).click();
    await hostStops.getByRole("combobox", { name: "Priority stop turn" }).selectOption("B");
    const scopedStop = serverHolds ? host.waitForResponse((reply) => reply.request().method() === "PUT"
      && reply.url().endsWith("/priority-holds") && reply.request().postDataJSON().seat_steps?.B?.includes("end_combat")) : undefined;
    const combatStop = hostStops.getByRole("button", { name: "End of combat", exact: true });
    await combatStop.click();
    await expect(combatStop).toHaveAttribute("aria-pressed", "true");
    if (scopedStop) {
      const scopeResponse = await scopedStop;
      expect(scopeResponse.ok()).toBe(true);
      expect((await scopeResponse.json()).holds).toMatchObject({ steps: [], seat_steps: { B: ["end_combat"] } });
    }
    await hostStops.locator("summary").click();

    const autoPass = host.waitForResponse((reply) => reply.request().method() === "POST"
      && reply.url().endsWith("/commands") && reply.request().postDataJSON().choices?.pass_turn_sequence === 2);
    await hostDock.getByRole("button", { name: "Pass turn", exact: true }).click();
    const heldInCombat = hostDock.getByText("Priority held · End of combat", { exact: true });
    const returnToHost = hostDock.getByText("Priority held · Your turn", { exact: true });
    const others = pages.filter((page) => page !== host);
    const [automaticPass] = await Promise.all([autoPass, (async () => {
      const land = opponent.getByTestId("decision-panel").locator('[data-testid^="action-play-land:"]').first();
      await driveTo(others, land, info, "Give Seat B a normal land play while Seat A is yielding");
      await clickMove(opponent, land);
      await driveUntil(others, () => heldInCombat.isVisible(), info, {
        label: "Pass through routine priority until Seat B’s selected end-of-combat stop", overallMs: 65_000,
      });
    })()]);
    expect((await automaticPass.json()).receipt.code).toBe("accepted");
    expect(automaticPass.request().postDataJSON().choices.ignored_activation_ids).toContain(activationId);
    await expect(host.getByTestId("active-turn-label")).toContainText("Seat B");
    await expect(heldInCombat).toBeVisible();
    await expect(hostDock.getByRole("button", { name: "Cancel pass turn", exact: true })).toHaveCount(0);

    const resume = hostDock.getByRole("button", { name: "Pass turn anyway", exact: true });
    await expect(resume).toBeEnabled();
    await resume.click();
    for (const next of others.slice(1)) {
      const land = next.getByTestId("decision-panel").locator('[data-testid^="action-play-land:"]').first();
      await driveTo(others, land, info, "A later opponent can play a land while Seat A is still yielding");
      await clickMove(next, land);
    }
    await driveUntil(others, () => returnToHost.isVisible(), info, {
      label: "Resume once and leave the next Seat A priority window open", overallMs: 85_000,
    });
    await expect(returnToHost).toBeVisible();
    await expect(hostDock.getByRole("button", { name: "Pass turn", exact: true })).toBeVisible();

    const autoPassToggle = host.getByTestId("auto-pass-toggle");
    if (await autoPassToggle.getAttribute("aria-pressed") === "false") await autoPassToggle.click();
    await expect(autoPassToggle).toHaveAttribute("aria-pressed", "true");
    await expect(host.getByText("Syncing priority stops…", { exact: true })).toHaveCount(0);
    await hostStops.locator("summary").click();
    const cleared = serverHolds ? host.waitForResponse((reply) => {
      if (reply.request().method() !== "PUT" || !reply.url().endsWith("/priority-holds")) return false;
      const body = reply.request().postDataJSON();
      return body.steps?.length === 0 && Object.keys(body.seat_steps ?? {}).length === 0;
    }) : undefined;
    const clearStops = hostStops.getByRole("button", { name: "Clear all priority stops" });
    await clearStops.click();
    await expect(clearStops).toBeDisabled();
    await expect(combatStop).toHaveAttribute("aria-pressed", "false");
    if (cleared) {
      const clearedResponse = await cleared;
      expect(clearedResponse.ok()).toBe(true);
      const { holds } = await clearedResponse.json();
      expect(holds.steps).toEqual([]);
      expect(holds.seat_steps ?? {}).toEqual({});
    }
    await expect(autoPassToggle).toHaveAttribute("aria-pressed", "true");
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});


for (const automatic of [true, false]) {
  const mode = automatic ? "automatic" : "full-control";
  test("@browser-rules " + mode + " Resolve preserves priority and phase boundaries", async ({ browser }, info) => {
    test.setTimeout(150_000);
    const { pages, contexts } = await startPlaytestPod(browser, [
      { commander: "Yargle and Multani", cards: "1 Sol Ring\n98 Swamp" },
      { commander: "Yargle and Multani", cards: "99 Swamp" },
    ], 323);
    const [host] = pages;
    const tray = host.getByTestId("decision-panel");
    try {
      const land = tray.locator('[data-testid^="action-play-land:"]').first();
      await driveTo(pages, land, info, "Offer the first land");
      const dock = host.getByTestId("table-bottom-dock");
      const stops = dock.locator(".priority-controls > summary");
      await stops.click();
      await expect.poll(() => dock.locator(".priority-controls > .priority-controls-panel").evaluate((panel) => {
        const header = panel.closest(".game-shell")?.querySelector(".game-topbar");
        const bounds = panel.getBoundingClientRect();
        return Boolean(header && bounds.top >= header.getBoundingClientRect().bottom && bounds.bottom <= window.innerHeight);
      })).toBe(true);
      await dock.getByRole("button", { name: "First main phase", exact: true }).click();
      await dock.getByRole("button", { name: "Second main phase", exact: true }).click();
      await expect(dock.getByText("Syncing priority stops…")).toHaveCount(0);
      await stops.click();
      await expect(dock.getByText("Priority held · First main phase", { exact: true })).toBeVisible();
      const toggle = host.getByTestId("auto-pass-toggle");
      if (!automatic) {
        await toggle.click();
        await expect(toggle).toContainText("Full control");
      }
      await clickMove(host, land);
      await expect(dock.getByText("Priority held · First main phase", { exact: true })).toHaveCount(0);
      const cast = castOffer(host, "Sol Ring");
      await expect(cast).toBeVisible();

      const normalPass = () => host.waitForResponse((response) => {
        const request = response.request();
        return request.method() === "POST" && response.url().endsWith("/commands")
          && request.postDataJSON().action_id === "pass";
      });
      if (automatic) {
        const expected = normalPass();
        await clickMove(host, cast);
        const response = await expected;
        expect((await response.json()).receipt.code).toBe("accepted");
        expect(response.request().postDataJSON().choices).toEqual({});
        await expect(boardCard(host, "Sol Ring")).toBeVisible();
        await expect(dock.getByText("Priority held · Second main phase", { exact: true })).toBeVisible({ timeout: 60_000 });
        await expect(host.getByTestId("action-pass")).toBeVisible();
      } else {
        await clickMove(host, cast);
        const resolve = tray.getByRole("button", { name: "Resolve", exact: true });
        const resolveStack = dock.getByRole("button", { name: "Resolve stack", exact: true });
        for (const viewport of [{ width: 1460, height: 800 }, { width: 390, height: 620 }]) {
          await host.setViewportSize(viewport);
          for (const control of [resolve, resolveStack]) {
            await expect(control).toBeInViewport();
            await expect.poll(() => control.evaluate((element) => {
              const style = window.getComputedStyle(element);
              return element.scrollWidth <= element.clientWidth + 1 && style.textOverflow !== "ellipsis";
            })).toBe(true);
          }
        }
        const expected = normalPass();
        await resolve.press("Enter");
        const response = await expected;
        expect((await response.json()).receipt.code).toBe("accepted");
        expect(response.request().postDataJSON().choices).toEqual({});
        await expect(boardCard(host, "Sol Ring")).toBeVisible();
        await expect(toggle).toContainText("Full control");
        await expect(host.getByTestId("action-pass")).toBeVisible();
        await expect(dock.getByText("Priority held · First main phase", { exact: true })).toHaveCount(0);
      }
    } finally {
      await Promise.all(contexts.map((context) => context.close()));
    }
  });
}
