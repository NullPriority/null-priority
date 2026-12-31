import { expect, test, type Page } from "@playwright/test";
import { captureResult, openResults, publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

const secret = "9007199254740993";
const padded = "000000000000007";
const shell = (page: Page) => page.locator(".game-shell[data-view-revision]");
const form = (page: Page) => page.getByTestId("contextual-decision");

// Observe actual transport, without retaining the authenticated packets or capabilities.
async function reconnect(page: Page, gameId: string, principal: string, actor?: string) {
  let received = false;
  let leaked = false;
  let wrongActor = false;
  page.on("websocket", socket => {
    if (!socket.url().includes("/games/" + gameId + "/stream")) return;
    socket.on("framereceived", frame => {
      const text = frame.payload.toString();
      const message = JSON.parse(text);
      if (message.type !== "projection") return;
      const packet = message.packet;
      if (!received) {
        received = packet.principal === principal && packet.mode === "full";
        wrongActor = actor ? packet.decision?.actor !== actor || !packet.decision?.cap : !!packet.decision;
      }
      if (text.includes(secret) || text.includes(padded) || text.includes("number_commitments")) leaked = true;
    });
  });
  await page.reload();
  await expect(shell(page)).toBeVisible();
  await expect.poll(() => received).toBe(true);
  expect(wrongActor).toBe(false);
  return () => expect(leaked, "No secret response in any pre-reveal projection").toBe(false);
}

async function number(page: Page, actor: string, digits: string, duplicate = false) {
  await expect(form(page).locator("header .seat-label").first()).toHaveText("Seat " + actor);
  const input = page.getByTestId("choice-number");
  await expect(input).toHaveValue("");
  await input.fill(digits);
  const command = await submitOnce(page, () => page.getByTestId("submit-choice").press("Enter"), duplicate);
  expect(command.choices).toEqual({ number: digits });
  return command;
}

async function assertPrivate(page: Page, gameId: string) {
  const history = JSON.stringify(await publicEvents(page, gameId));
  for (const value of [secret, padded, "semantic.secret_numbers.revealed"]) {
    expect(history.includes(value)).toBe(false);
    await expect(shell(page)).not.toContainText(value);
  }
}

test.describe("@interaction-live voting and number commitments", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated interaction games");
  test.setTimeout(240_000);

  test("planar ballots advance by seat and recover the server's tied outcome", async ({ browser }) => {
    await withGame(browser, "vote", async ({ pages, spectator, gameId }) => {
      const ballots = [["A", "planeswalk"], ["B", "chaos"], ["C", "planeswalk"], ["D", "chaos"]] as const;
      for (const [index, [seat, choice]] of ballots.entries()) {
        const page = pages[seat];
        const vote = page.getByRole("group", { name: "Public vote" });
        const choose = page.getByRole("button", { name: "Make a choice", exact: true });
        await expect(vote.or(choose).first()).toBeVisible();
        if (await choose.isVisible()) await choose.click();
        await expect(vote).toContainText("Seat " + seat);
        for (const [prior, answer] of ballots.slice(0, index)) {
          await expect(vote).toContainText("Seat " + prior + " voted for " + answer);
        }
        await expect(spectator.getByTestId("choice-choice")).toHaveCount(0);
        const events = await publicEvents(spectator, gameId);
        expect(events.filter(row => row.code === "planar_vote.cast")).toHaveLength(index);
        expect(events.some(row => row.code === "planar_vote.result")).toBe(false);
        await page.getByTestId("choice-choice").selectOption(choice);
        const command = await submitOnce(page, () => page.getByTestId("submit-choice").press("Enter"), seat === "D");
        expect(command.choices).toEqual({ choice });
      }
      const history = await publicEvents(spectator, gameId);
      const tally = history.filter(row => row.code === "planar_vote.result");
      expect(tally).toHaveLength(1);
      expect(tally[0].result_v1).toMatchObject({
        kind: "public_vote", ballots, tally: { chaos: 2, planeswalk: 2 }, outcome: "chaos",
      });
      await spectator.reload();
      for (const viewer of [spectator, pages.A]) {
        const tray = await openResults(viewer);
        await expect(tray).toContainText("Result — chaos");
        await expect(tray).toContainText("planeswalk × 2");
        await expect(tray).toContainText("chaos × 2");
        if (viewer === spectator) {
          await tray.locator("summary").press("Enter");
          await captureResult(viewer, "planar");
        }
      }
    });
  });

  for (const scene of ["secret", "delegated-secret"] as const) {
    test(scene + " keeps commitments private through reconnect and reveals submitted digits once", async ({ browser }) => {
      await withGame(browser, scene, async ({ pages, spectator, gameId }) => {
        const delegated = scene === "delegated-secret";
        await number(pages.D, "D", secret);
        const checks = await Promise.all([
          reconnect(spectator, gameId, "spectator"),
          reconnect(pages.A, gameId, "pilot:A", delegated ? undefined : "A"),
          reconnect(pages.B, gameId, "pilot:B", "B"),
          reconnect(pages.C, gameId, "pilot:C", "C"),
        ]);
        await expect(spectator.getByTestId("choice-number")).toHaveCount(0);
        if (delegated) await expect(pages.A.getByTestId("choice-number")).toHaveCount(0);
        const first = await number(pages.B, "B", padded);
        if (delegated) await expect(form(pages.B)).toContainText("Choosing for Seat A");
        const second = await number(delegated ? pages.B : pages.A, "A", "0");
        expect(first.decision_id).toBe(second.decision_id);
        expect(first.command_id).not.toBe(second.command_id);
        expect(first.capability === second.capability).toBe(false);
        await expect(pages.B.getByTestId("choice-number")).toHaveCount(0);
        await Promise.all([pages.A, pages.B, pages.C, spectator].map(page => assertPrivate(page, gameId)));
        for (const check of checks) check();
        await number(pages.C, "C", "4", true);
        const history = await publicEvents(spectator, gameId);
        const reveals = history.filter(row => row.code === "semantic.secret_numbers.revealed");
        expect(reveals).toHaveLength(1);
        expect(reveals[0].result_v1).toMatchObject({
          kind: "secret_numbers", choices: [["A", "0"], ["B", padded], ["C", "4"], ["D", secret]],
        });
        await spectator.reload();
        for (const viewer of [spectator, pages.A, pages.B]) {
          const tray = await openResults(viewer);
          await expect(tray).toContainText("Seat B — " + padded);
          await expect(tray).toContainText("Seat D — " + secret);
          if (viewer === spectator) await captureResult(viewer, scene);
        }
      });
    });
  }
});
