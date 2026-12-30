import { expect, test } from "@playwright/test";
import type { Guest } from "../src/api.ts";

test("guest and Discord onboarding preserve the chosen identity and invite", async ({ page }, info) => {
  const invite = "A".repeat(24);
  const guest: Guest = { guest_id: "1".repeat(32), display_name: "Table owner", expires_at: "2099-01-01" };
  const deck = { id: "2".repeat(32), name: "Owned commander deck", commanders: ["Yargle and Multani"] };
  let current: Guest | undefined;
  let nextCallback = "canceled";
  const requests: unknown[] = [];
  let releaseStart = () => {};
  const releaseFirst = new Promise<void>((resolve) => { releaseStart = resolve; });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    switch (new URL(request.url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return current
        ? route.fulfill({ json: { guest: current } })
        : route.fulfill({ status: 401, json: { detail: "Sign in first." } });
      case "/api/v1/auth/providers": return route.fulfill({ json: { discord: true } });
      case "/api/v1/auth/discord/start": {
        const body = request.postDataJSON();
        requests.push(body);
        if (requests.length === 1) await releaseFirst;
        if (body.link_current) expect(current?.guest_id).toBe(guest.guest_id);
        else expect(current).toBeUndefined();
        return route.fulfill({ json: { authorization_url: "/fixture/discord" } });
      }
      case "/api/v1/guests": {
        requests.push(request.postDataJSON());
        current = guest;
        return route.fulfill({ json: { guest } });
      }
      case "/api/v1/auth/logout":
        requests.push("logout");
        current = undefined;
        return route.fulfill({ json: { signed_out: true } });
      case "/api/v1/me/decks":
        return route.fulfill({ json: { decks: current?.guest_id === guest.guest_id ? [deck] : [] } });
      case "/api/v1/me/games": return route.fulfill({ json: { games: [] } });
      case "/api/v1/me/table-preferences":
        return route.fulfill({ json: { guest_id: current?.guest_id, preferences: {}, colors: null } });
      default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
    }
  });
  await page.route("**/fixture/discord", (route) => {
    if (nextCallback === "canceled") {
      return route.fulfill({ status: 303, headers: { location: "/?discord_error=canceled" } });
    }
    current = { ...guest, discord_linked: true };
    return route.fulfill({ status: 303, headers: { location: "/" } });
  });

  await page.goto("/#/invite/" + invite);
  const name = page.getByRole("textbox", { name: "Display name" });
  const guestButton = page.getByTestId("create-guest");
  const discord = page.getByRole("button", { name: "Sign in with Discord", exact: true });
  await expect(guestButton).toBeDisabled();
  await expect(discord).toBeEnabled();
  await expect(page.getByRole("region", { name: "Sign in" })).toContainText("Sign in with Discord to get started");
  await page.setViewportSize({ width: 360, height: 740 });
  await expect(name).toBeVisible();
  await expect(discord).toBeVisible();
  expect(await page.locator("body").evaluate(body => body.scrollWidth <= innerWidth)).toBe(true);
  await page.setViewportSize({ width: 1440, height: 900 });
  await name.fill("Unused on Discord");
  await discord.click();
  await expect(guestButton).toBeDisabled();
  releaseStart();
  await expect(page.getByRole("alert")).toHaveText("Discord sign-in was canceled. Try again or continue as a guest.");
  await expect(page).toHaveURL(new RegExp("/#/invite/" + invite + "$"));
  await expect(page.getByRole("heading", { name: "Discord account" })).toBeVisible();
  await page.locator(".hero-card").screenshot({ path: info.outputPath("onboarding-desktop.png") });

  await name.fill("  " + guest.display_name + "  ");
  await guestButton.click();
  const identity = page.locator(".lobby-identity");
  await expect(identity.getByText("Guest", { exact: true })).toBeVisible();
  await expect(page.getByTestId("invite-code")).toHaveValue(invite);
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  await page.getByRole("navigation", { name: "Lobby" }).getByRole("link", { name: "Decks", exact: true }).click();
  await expect(page.getByText(deck.name, { exact: true })).toBeVisible();

  nextCallback = "linked";
  await identity.getByTestId("account-settings").click();
  await page.getByTestId("account-dialog").getByRole("button", { name: "Link Discord account", exact: true }).click();
  await expect(identity.getByText("Discord linked", { exact: true })).toBeVisible();
  await expect(identity.getByRole("button", { name: "Link Discord account", exact: true })).toHaveCount(0);
  await expect(page.getByText(deck.name, { exact: true })).toBeVisible();
  await identity.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(discord).toBeVisible();
  await expect(page.getByText(deck.name, { exact: true })).toHaveCount(0);
  await expect(name).toHaveValue("");
  await expect(guestButton).toBeDisabled();
  await discord.click();
  await expect(identity.getByText("Discord linked", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  await page.getByRole("navigation", { name: "Lobby" }).getByRole("link", { name: "Decks", exact: true }).click();
  await expect(page.getByText(deck.name, { exact: true })).toBeVisible();
  expect(requests).toEqual([
    { link_current: false }, { display_name: guest.display_name },
    { link_current: true }, "logout", { link_current: false },
  ]);
});
