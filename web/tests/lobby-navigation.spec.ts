import { expect, test } from "@playwright/test";
import { allowArtwork } from "./support/personalModel";

test("Meridian navigation keeps core actions reachable on a phone and desktop", async ({page}) => {
  const dir = process.env.MTG_NAV_EVIDENCE;
  async function capture(name: string) {
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
    if (dir) {
      await page.evaluate(() => document.fonts.ready);
      await page.screenshot({ path: dir + "/" + name + ".png", animations: "disabled" });
    }
  }
  await page.setViewportSize({width:390,height:844});
  await page.route("**/api/v1/auth/providers", route => route.fulfill({json:{discord:true}}));
  await page.goto("/tabletop");
  const discord = page.getByRole("button", {name:"Sign in with Discord"});
  await expect(discord).toBeEnabled();
  await expect(page.locator(".entry-form button").first()).toHaveText("Sign in with Discord");
  await expect(page.getByTestId("display-name")).not.toBeFocused();
  await expect(page.getByTestId("display-name")).toBeVisible();
  await capture("Welcome-phone");
  await page.setViewportSize({width:1280,height:860});
  await capture("Welcome");
  await page.unroute("**/api/v1/auth/providers");
  await page.reload();
  await expect(page.getByTestId("display-name")).toBeVisible();
  await expect(discord).toHaveCount(0);
  await allowArtwork(page);
  await page.getByTestId("display-name").fill("Cedar Woods");
  await page.getByTestId("create-guest").click();
  const bar = page.locator(".np-bar");
  const more = bar.locator(".np-more > summary");
  const tools = bar.getByLabel("Account and tools");
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  await expect(page.getByTestId("create-room")).toBeVisible();
  await capture("Tables");
  for (const width of [960, 820, 781, 768, 390, 320]) {
    await page.setViewportSize({width,height:844});
    await expect(bar.getByRole("link",{name:"Tables",exact:true})).toBeVisible();
    await capture("Tables-" + width);
  }
  await more.focus();
  await more.press("Enter");
  await expect(bar.getByRole("link",{name:"Practice"})).toBeVisible();
  await expect(bar.getByRole("link",{name:"Administration"})).toHaveCount(0);
  await capture("More");
  await page.keyboard.press("Escape");
  await expect(more).toBeFocused();
  await tools.click();
  await expect(bar.getByRole("button",{name:"Report a bug"})).toBeVisible();
  await more.click();
  await expect(bar.getByRole("button",{name:"Report a bug"})).toBeHidden();
  await bar.getByRole("link",{name:"Practice"}).click();
  await expect(page.getByRole("link",{name:/Create or import/})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Practice",exact:true})).toBeFocused();
  await capture("Practice");
  await page.getByRole("link",{name:/Create or import/}).click();
  await expect(page).toHaveURL(/#\/decks\/new$/);
  await expect(page.getByRole("heading",{name:"Create a deck"})).toBeVisible();
  await page.setViewportSize({width:390,height:844});
  await capture("Build");
  await bar.getByRole("link",{name:"Tutorials"}).click();
  await expect(page.getByRole("link",{name:"Learn to play"})).toBeVisible();
  await capture("Tutorials-phone");
  await page.setViewportSize({width:1280,height:860});
  await capture("Tutorials");
  await more.click();
  await expect(bar.getByRole("link",{name:/Replay playlists|AI games/})).toHaveCount(0);
  await page.setViewportSize({width:3840,height:2160});
  await page.evaluate(() => document.fonts.ready);
  const positions = () => bar.locator(".np-links > a, .np-more > summary, .np-account").evaluateAll(
    nodes => nodes.map(node => { const {x,y} = node.getBoundingClientRect(); return [x,y]; }));
  const before = await positions();
  await bar.getByRole("link",{name:"Artwork gallery"}).click();
  await expect(page.getByRole("heading",{name:"Artwork template gallery"})).toBeVisible();
  expect(await positions()).toEqual(before);
  await bar.getByRole("link",{name:"Decks"}).click();
  await expect(page.locator(".deck-library-workspace")).toBeVisible();
  expect(await positions()).toEqual(before);
  await page.goBack();
  await expect(page.getByRole("heading",{name:"Artwork template gallery"})).toBeVisible();
  await page.setViewportSize({width:1280,height:860});
  await page.goto("/tabletop#/replay-playlists");
  await expect(page.getByRole("button",{name:"New playlist"})).toBeEnabled();
  await expect(page.getByLabel("Playlist title")).toBeHidden();
  await page.getByRole("button",{name:"New playlist"}).click();
  await expect(page.getByLabel("Playlist title")).toBeVisible();
  await capture("Playlists");
  await page.goto("/tabletop#/games/ai");
  await expect(page.locator(".np-models")).toBeVisible();
  await capture("History");
});

for (const entry of ["/", "/tabletop"]) {
  test(`Join Discord stays in the lobby header at ${entry}`, async ({ page, context }, info) => {
    const requests: string[] = [];
    const starts: unknown[] = [];
    let status = "unlinked";
    let checks = 0;
    let owner = "1".repeat(32);
    await page.addInitScript(() => { document.cookie = "commander_csrf=mock; Path=/"; });
    // Intercept the new tab too. Never send a request to Discord during tests.
    await context.route(/^https:\/\/discord\.(gg|com)\//, route => {
      requests.push(route.request().url());
      return route.fulfill({ contentType: "text/html", body: "<title>Community preview</title>" });
    });
    await page.route("**/api/v1/**", route => {
      switch (new URL(route.request().url()).pathname) {
        case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
        case "/api/v1/me": return route.fulfill({ json: { guest: {
          guest_id: owner, discord_linked: status !== "unlinked", display_name: "Cedar Woods", expires_at: "2099-01-01",
        } } });
        case "/api/v1/auth/providers": return route.fulfill({ json: { discord: true } });
        case "/api/v1/auth/discord/start":
          starts.push(route.request().postDataJSON());
          return route.fulfill({ status: 503, json: { detail: "Unavailable." } });
        case "/api/v1/me/discord-membership":
          expect(route.request().method()).toBe("GET");
          checks++;
          return status === "failed" ? route.fulfill({ status: 503, json: {} }) : route.fulfill({ json: { status } });
        case "/api/v1/me/presence": return route.fulfill({ json: { available: true, invites: [] } });
        case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
        case "/api/v1/me/games": return route.fulfill({ json: { games: [] } });
        default: return route.fulfill({ status: 404, json: { detail: "Unavailable." } });
      }
    });
    await page.goto(entry);
    const header = page.locator(".lobby-shell > header");
    const community = header.locator("a.lobby-discord");
    const invite = "https://discord.gg/kScbZdwK99";
    const channel = "https://discord.com/channels/1583926700952256674/1584998179823161434";
    async function destination(member: boolean) {
      await expect(community).toHaveAttribute("href", member ? channel : invite);
      await expect(community).toHaveAccessibleName(member ? "Open Discord" : "Join Discord");
      await expect(community).toHaveAttribute("target", "_blank");
      await expect(community).toHaveAttribute("rel", "noopener noreferrer");
      await expect(header.getByRole("button", { name: "Link Discord", exact: true })).toHaveCount(0);
    }
    async function visit() {
      const [popup] = await Promise.all([page.waitForEvent("popup"), community.click()]);
      await expect(popup).toHaveTitle("Community preview");
      expect(await popup.evaluate(() => window.opener === null && document.referrer === "")).toBe(true);
      await popup.close();
      await page.bringToFront();
    }
    await destination(false);
    expect(checks).toBe(0);
    expect(requests).toEqual([]);
    for (const width of [1440, 1280, 961, 781, 480, 390, 320]) {
      await page.setViewportSize({ width, height: 844 });
      await expect(community).toBeInViewport({ ratio: 1 });
      await community.click({ trial: true });
      expect(await header.evaluate(node => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(0);
      if (width === 1440 || width === 320) await header.screenshot({ path: info.outputPath("community-" + width + ".png") });
    }
    if (entry === "/tabletop") {
      await page.setViewportSize({ width: 390, height: 660 });
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(50);
      await expect(community).toBeInViewport({ ratio: 1 });
    }
    await visit();
    expect(requests).toEqual([invite]);
    expect(starts).toEqual([]);
    await expect(page.getByRole("dialog", { name: "Link Discord first" })).toHaveCount(0);

    status = "member";
    await page.reload();
    await destination(true);
    await visit();
    expect(requests).toEqual([invite, channel]);
    expect(starts).toEqual([]);

    for (const next of ["not_member", "unknown", "failed", "invalid"]) {
      const before = checks;
      const response = page.waitForResponse(r => r.url().endsWith("/api/v1/me/discord-membership"));
      status = next;
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
      await (await response).finished();
      expect(checks).toBeGreaterThan(before);
      await destination(false);
      status = "member";
      await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
      await destination(true);
    }
    const id = "a".repeat(32);
    for (const path of [`watch/${id}`, `recap/${id}`, `replay/${id}/turn-1`, "replay-playlists", `replay-playlists/shared/${id}`]) {
      await page.goto(entry + "#/" + path);
      await expect(community).toBeVisible();
      await destination(true);
    }
    owner = "2".repeat(32);
    status = "unlinked";
    await page.goto(entry);
    await page.reload();
    await destination(false);
    expect(starts).toEqual([]);
    expect(requests).toEqual([invite, channel]);
  });
}
