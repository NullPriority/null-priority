import { expect, test, type Page } from "@playwright/test";

test.use({ timezoneId: "UTC" });

async function join(page: Page, name: string) {
  await page.goto("/");
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("link", { name: "Clubs", exact: true })).toBeVisible();
}

test("@browser-lifecycle a private club admits by link and grants only its moderator schedule access", async ({ page: owner, browser, baseURL }) => {
  const viewerContext = await browser.newContext({ baseURL, timezoneId: "UTC" });
  const viewer = await viewerContext.newPage();
  const name = "Library Club";
  const organizer = "Club organizer";
  try {
    await join(owner, "Club owner");
    await join(viewer, organizer);

    await owner.getByRole("link", { name: "Clubs", exact: true }).click();
    const directory = owner.getByRole("region", { name: "Clubs", exact: true });
    await directory.getByLabel("Club name", { exact: true }).fill(name);
    await directory.getByRole("button", { name: "Create private club", exact: true }).click();
    const hostClub = owner.getByRole("region", { name, exact: true });
    await expect(hostClub.getByText("Role Owner", { exact: true })).toBeVisible();
    const clubURL = owner.url();

    await hostClub.getByRole("button", { name: "Schedule game night", exact: true }).click();
    await hostClub.getByLabel("Game night title", { exact: true }).fill("Friday Commander");
    await hostClub.getByLabel("Starts (local time)", { exact: true }).fill("2034-11-03T19:30");
    await hostClub.getByLabel("Game night notes", { exact: true }).fill("Bring a precon.");
    await hostClub.getByRole("button", { name: "Save game night", exact: true }).click();
    const hostNights = hostClub.getByRole("region", { name: "Online game nights", exact: true });
    await expect(hostNights.getByText("Friday Commander", { exact: true })).toBeVisible();

    await viewer.getByRole("link", { name: "Clubs", exact: true }).click();
    await expect(viewer.getByText("You haven’t joined a club yet.", { exact: true })).toBeVisible();
    await viewer.goto(clubURL);
    await expect(viewer.getByRole("alert")).toHaveText("Club not found.");
    await expect(viewer.getByText(name, { exact: true })).toHaveCount(0);
    await expect(viewer.getByText("Friday Commander", { exact: true })).toHaveCount(0);

    await hostClub.getByRole("button", { name: "Create invite link", exact: true }).click();
    const inviteField = hostClub.getByRole("textbox", { name: "Invite link", exact: true });
    await expect(inviteField).toBeVisible();
    const inviteURL = await inviteField.inputValue();
    expect(new URL(inviteURL).hash).toMatch(/^#\/club-invite\/[A-Za-z0-9_-]{43}$/);
    await viewer.goto(inviteURL);
    const invitation = viewer.getByRole("region", { name: "Private club invitation", exact: true });
    await expect(invitation.getByText("You’re invited to " + name + ".")).toBeVisible();
    await expect(viewer.getByText("Friday Commander", { exact: true })).toHaveCount(0);
    await invitation.getByRole("button", { name: "Accept invite", exact: true }).click();

    const guestClub = viewer.getByRole("region", { name, exact: true });
    await expect(guestClub.getByText("Role Member", { exact: true })).toBeVisible();
    await expect(guestClub.getByText("Friday Commander", { exact: true })).toBeVisible();
    await expect(guestClub.getByRole("button", { name: "Schedule game night", exact: true })).toHaveCount(0);
    await expect(guestClub.getByRole("region", { name: "Invite a player", exact: true })).toHaveCount(0);
    await viewer.reload();
    await expect(guestClub.getByText("Role Member", { exact: true })).toBeVisible();

    await owner.reload();
    const role = hostClub.getByRole("combobox", { name: "Role for " + organizer, exact: true });
    await role.selectOption({ label: "Moderator" });
    await expect(hostClub.getByText("Club role updated.", { exact: true })).toBeVisible();
    await viewer.reload();
    await expect(guestClub.getByText("Role Moderator", { exact: true })).toBeVisible();
    await expect(guestClub.getByRole("region", { name: "Invite a player", exact: true })).toHaveCount(0);
    await expect(guestClub.getByRole("combobox", { name: "Role for " + organizer, exact: true })).toHaveCount(0);

    await guestClub.getByRole("button", { name: "Edit Friday Commander", exact: true }).click();
    await guestClub.getByLabel("Game night title", { exact: true }).fill("Saturday Commander");
    await guestClub.getByLabel("Starts (local time)", { exact: true }).fill("2034-11-04T20:00");
    await guestClub.getByRole("button", { name: "Save game night", exact: true }).click();
    const guestNights = guestClub.getByRole("region", { name: "Online game nights", exact: true });
    await expect(guestNights.getByText("Saturday Commander", { exact: true })).toBeVisible();
    await expect(guestNights.locator("time")).toHaveAttribute("datetime", "2034-11-04T20:00:00+00:00");
    viewer.once("dialog", (dialog) => void dialog.accept());
    await guestNights.getByRole("button", { name: "Cancel Saturday Commander", exact: true }).click();
    await expect(guestNights.getByText(/· Cancelled$/)).toBeVisible();
    await owner.reload();
    await expect(hostNights.getByText(/· Cancelled$/)).toBeVisible();

    owner.once("dialog", (dialog) => void dialog.accept());
    await hostClub.getByRole("button", { name: "Remove " + organizer, exact: true }).click();
    await expect(hostClub.getByText("Club member removed.", { exact: true })).toBeVisible();
    await viewer.reload();
    await expect(viewer.getByRole("alert")).toHaveText("Club not found.");
    await expect(viewer.getByText("Saturday Commander", { exact: true })).toHaveCount(0);
    await viewer.goto(inviteURL);
    await expect(viewer.getByRole("alert")).toHaveText("This club invitation is unavailable.");
  } finally {
    await viewerContext.close();
  }
});
