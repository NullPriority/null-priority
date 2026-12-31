import { expect, test } from "@playwright/test";

const owner = "a".repeat(32);
const base = "/api/v1/me/appearance";
const image = (source: string, field: string, revision: number) => base + "/media/" + source + "/" + field + "?v=" + revision;

for (const layout of [{ url: "/", width: 1320 }, { url: "/tabletop", width: 375 }]) {
  test("profile appearance, sync and conflict recovery at " + layout.width + "px", async ({ page }) => {
    await page.setViewportSize({ width: layout.width, height: 840 });
    const webp = await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = 8;
      canvas.height = 8;
      const ctx = canvas.getContext("2d")!;
      ctx.fillStyle = "#467d6d";
      ctx.fillRect(0, 0, 8, 8);
      return canvas.toDataURL("image/webp");
    });
    const bytes = Buffer.from(webp.split(",")[1], "base64");
    let revision = 0;
    let stale = false;
    let customName = "River";
    let syncedName = "Willow";
    let customAvatar = false;
    let customBanner = false;
    let sources = { display_name: "custom", avatar: "custom", banner: "custom" };
    const writes: Record<string, unknown>[] = [];
    const badRequests: string[] = [];
    const appearance = () => {
      const custom = {
        display_name: customName,
        avatar_url: customAvatar ? image("custom", "avatar", revision) : null,
        banner_url: customBanner ? image("custom", "banner", revision) : null,
      };
      const providers = {
        google: { display_name: syncedName, avatar_url: image("google", "avatar", revision), banner_url: null },
        discord: { display_name: null, avatar_url: null, banner_url: image("discord", "banner", revision) },
        apple: { display_name: null, avatar_url: "https://images.invalid/avatar.svg", banner_url: null },
      };
      return {
        guest_id: owner, custom, sources, providers, revision,
        display_name: sources.display_name === "custom" ? customName : syncedName,
        avatar_url: sources.avatar === "custom" ? custom.avatar_url : providers.google.avatar_url,
        banner_url: sources.banner === "custom" ? custom.banner_url : providers.discord.banner_url,
      };
    };
    await page.route("https://images.invalid/**", route => {
      badRequests.push(route.request().url());
      return route.abort();
    });
    await page.route("**/api/v1/**", async route => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      const { display_name, avatar_url, banner_url } = appearance();
      const guest = { guest_id: owner, display_name, avatar_url, banner_url, expires_at: "2099-01-01",
        discord_linked: true, linked_methods: ["google", "discord", "apple"] };
      if (path.startsWith(base)) expect(request.headers()["x-commander-tab"]).toMatch(/^[a-f0-9]{32}$/);
      if (path.startsWith(base + "/media/")) {
        return route.fulfill({ body: bytes, contentType: "image/webp", headers: { "cache-control": "private, no-store" } });
      }
      if (path === base) {
        if (request.method() === "PATCH") {
          const change = request.postDataJSON();
          expect(change.revision).toBe(revision);
          expect(change).not.toHaveProperty("guest_id");
          if (stale) {
            stale = false;
            revision++;
            return route.fulfill({ status: 409, json: { detail: "Profile changed" } });
          }
          writes.push(change);
          sources = change.sources;
          if (change.display_name !== undefined) customName = change.display_name;
          if (change.avatar_data !== undefined) customAvatar = Boolean(change.avatar_data);
          if (change.banner_data !== undefined) customBanner = Boolean(change.banner_data);
          revision++;
        }
        return route.fulfill({ json: appearance() });
      }
      switch (path) {
        case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
        case "/api/v1/me": return route.fulfill({ json: { guest } });
        case "/api/v1/auth/providers": return route.fulfill({ json: { discord: true, google: true, apple: true } });
        case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: owner, preferences: {}, colors: null } });
        case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
        case "/api/v1/me/games": return route.fulfill({ json: { games: [] } });
        case "/api/v1/me/profile": return route.fulfill({ json: { guest, games: [],
          stats: { games: 0, wins: 0, losses: 0, draws: 0 },
          lifetime: { completed: 0, wins: 0, losses: 0, draws: 0, pending: 0, unavailable: 0, aborted: 0, unfinished: 0 } } });
        default: return route.fulfill({ status: 404, json: { detail: "Fixture unavailable" } });
      }
    });
    await page.goto(layout.url);
    const card = page.getByTestId("lobby-profile");
    const editor = page.getByTestId("profile-editor");
    const preview = editor.getByTestId("profile-preview");
    const save = editor.getByTestId("save-profile");
    await expect(card).toContainText("River");
    await card.getByTestId("edit-profile").click();
    await expect(editor.getByTestId("source-avatar").locator('option[value=apple]')).toHaveCount(0);
    await expect(editor.getByTestId("source-banner").locator('option[value=google]')).toHaveCount(0);
    await editor.getByTestId("profile-name").fill("Oak");
    await expect(preview).toContainText("Oak");
    await editor.getByTestId("upload-avatar").setInputFiles({
      name: "wrong.png", mimeType: "image/png", buffer: Buffer.from("<svg xmlns='http://www.w3.org/2000/svg'></svg>"),
    });
    await expect(editor.getByRole("alert")).toBeVisible();
    await editor.getByTestId("upload-avatar").setInputFiles({
      name: "huge.png", mimeType: "image/png", buffer: Buffer.alloc(2 * 1024 * 1024 + 1),
    });
    await expect(editor.getByRole("alert")).toContainText("2 MiB");
    for (const field of ["avatar", "banner"]) {
      await editor.getByTestId("upload-" + field).setInputFiles({
        name: field + ".webp", mimeType: "image/webp", buffer: bytes,
      });
      await expect(preview.getByTestId("profile-" + field + "-image")).toBeVisible();
    }
    await expect(card).toContainText("River");
    expect(await editor.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
    await save.click();
    await expect(editor).toBeHidden();
    await expect(card).toContainText("Oak");
    expect(writes[0]).toMatchObject({ display_name: "Oak", avatar_data: webp, banner_data: webp });
    await page.getByRole("link", { name: "Your profile", exact: true }).click();
    await expect(page.locator("#player-profile-title")).toHaveText("Oak");
    await card.getByTestId("edit-profile").click();
    await editor.getByTestId("source-display_name").selectOption("google");
    await editor.getByTestId("source-avatar").selectOption("google");
    await expect(preview).toContainText("Willow");
    await save.click();
    await expect(editor).toBeHidden();
    expect(writes[1]).toEqual({ revision: 1, sources: { display_name: "google", avatar: "google", banner: "custom" } });
    syncedName = "Winter";
    revision++;
    await page.goto(layout.url);
    await page.reload();
    await expect(card).toContainText("Winter");
    await expect(card.getByTestId("profile-banner-image")).toBeVisible();
    if (!await page.getByTestId("account-settings").isVisible()) await page.locator("summary[aria-label='Account and tools']").click();
    await page.getByTestId("account-settings").click();
    await page.getByTestId("account-edit-profile").click();
    await editor.getByTestId("source-display_name").selectOption("custom");
    await expect(editor.getByTestId("profile-name")).toHaveValue("Oak");
    await editor.getByTestId("source-avatar").selectOption("custom");
    await expect(preview.getByTestId("profile-avatar-image")).toBeVisible();
    stale = true;
    await save.click();
    await expect(editor.getByRole("alert")).toContainText("changed elsewhere");
    await editor.getByRole("button", { name: "Reload profile" }).click();
    await expect(editor.getByTestId("source-display_name")).toHaveValue("google");
    await editor.getByTestId("remove-banner").click();
    await save.click();
    await expect(editor).toBeHidden();
    await expect(card.getByTestId("profile-banner-image")).toHaveCount(0);
    expect(writes[2]).toMatchObject({ banner_data: null });
    expect(writes[2]).not.toHaveProperty("avatar_data");
    expect(badRequests).toEqual([]);
    expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]).includes("data:image/"))).toBe(false);
  });
}
