import { expect, test } from "@playwright/test";

test("@browser-lifecycle opens a replay chapter link and prepares the recorded command range", async ({ page }) => {
  const gameId = "a".repeat(32);
  const base = "/api/v1/games/" + gameId;
  const route = "/?view=replay#/replay/" + gameId + "/";
  await page.goto("/");
  await page.getByTestId("display-name").fill("Replay chapter reader");
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  await page.route("**" + base + "/replay-chapters", (request) => request.fulfill({ json: {
    chapters: [
      { id: "turn-10", label: "Turn 2 · Seat A", kind: "turn", first_command: 8, last_command: 15 },
      { id: "stack-12", label: "Spell · command 10", kind: "stack", first_command: 10, last_command: 12 },
    ],
    spectator: false, public_table: false,
  } }));
  await page.route("**" + base + "/replay-clips", async (request) => {
    expect(request.request().postDataJSON()).toMatchObject({
      first_command: 10, last_command: 12, audience: "self", consent: true,
    });
    await request.fulfill({ json: {
      clip_id: "b".repeat(32), game_id: gameId, audience: "self",
      expires_at: "2026-11-30T06:00:00Z", author: true, consents_required: 1, consents_given: 1,
      can_consent: false, share_preview: [], requester_preview: [],
    } });
  });
  await page.goto(route + "turn-10");
  await expect(page.getByRole("heading", { name: "Turn 2 · Seat A" })).toBeVisible();
  await expect(page.getByRole("spinbutton", { name: "First recorded command" })).toHaveValue("8");
  await expect(page.getByRole("spinbutton", { name: "Last recorded command" })).toHaveValue("15");
  await page.getByRole("combobox", { name: "Replay chapter" }).selectOption("stack-12");
  await page.getByRole("link", { name: "Open chapter link" }).click();
  await expect(page.getByRole("heading", { name: "Spell · command 10" })).toBeVisible();
  await expect(page.getByRole("spinbutton", { name: "First recorded command" })).toHaveValue("10");
  await expect(page.getByRole("spinbutton", { name: "Last recorded command" })).toHaveValue("12");
  await page.getByRole("checkbox", { name: "I consent to preparing this dry preview" }).check();
  await page.getByRole("button", { name: "Prepare preview" }).click();
  await expect(page.getByText("Your authorized view")).toBeVisible();

  await page.goto(route + "bookmark-" + "c".repeat(32));
  await expect(page.getByText("This chapter is unavailable.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Prepare preview" })).toHaveCount(0);
});
