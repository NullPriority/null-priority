import { expect, test } from "@playwright/test";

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
  await bar.getByRole("link",{name:"Replay playlists"}).click();
  await expect(page.getByRole("button",{name:"New playlist"})).toBeEnabled();
  await expect(page.getByLabel("Playlist title")).toBeHidden();
  await page.getByRole("button",{name:"New playlist"}).click();
  await expect(page.getByLabel("Playlist title")).toBeVisible();
  await capture("Playlists");
  await page.getByRole("link",{name:/AI games/}).click();
  await expect(page.locator(".np-models")).toBeVisible();
  await capture("History");
});
