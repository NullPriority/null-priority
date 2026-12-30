import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

const admin = ["admin.manage_roles", "account.read"];
const api = "/api/v1/admin/animations/";
const id = "engine/lightning-bolt/observed";
const row = (life: number) => ({life, bf: [], hand_n: 3, lib_n: 90, in: 1, gy: [], ex: [], cmd: []});
function captured() {
  const state = {
    game: {id: "test"}, turn: { active: "A", priority: "A", seq: 7, phase: "precombat_main", step: "main" },
    players: {A:row(40), B:row(40), C:row(40), D:row(40)}, stack: [],
  };
  const before = {
    principal: "spectator", viewHash: "first", viewRevision: 1, packetNumber: 1, fullSnapshot: true,
    decision: null, definitions: {}, events: [], state,
  };
  const after = {
    ...before, viewHash: "second", baseViewHash: "first", viewRevision: 2, packetNumber: 2, fullSnapshot: false,
    state: { ...state, players: { ...state.players, B:row(37) } },
    events: [{ id: 1, pub: true, c: "effect.damage", s: "Lightning Bolt dealt 3 damage to Seat B.",
      motion: {v:1, kind:"effect_damage", hits:[{recipient:{kind:"seat",ref:"B"},amount:3}]} }],
  };
  return {version:1, cards:{}, cases:[{
    id:"lightning-bolt", name:"Lightning Bolt", variants:{observed:{before,after}, coalesced:{before,after}},
  }]};
}

async function setup(page: Page, permissions = admin, scenes: object = captured()) {
  const fixture = {permissions, reads:0, writes: [] as unknown[], live: [] as string[],
    note:{scene_id:id, text:"Initial", revision:1, map:"forge", view:"spectator", updated_at:"2026-10-01T12:00:00Z"}};
  await page.route("**/api/v1/**", route => {
    const request = route.request();
    const reply = (json: object, status = 200) => route.fulfill({ json, status });
    const path = new URL(request.url()).pathname;
    if (path.startsWith(api)) fixture.reads++;
    if (path.startsWith("/api/v1/games/")) fixture.live.push(path);
    if (path.startsWith("/api/v1/cards/") && path.endsWith("/image")) {
      if (process.env.MTG_LOCAL_AI_LIVE === "1") return route.continue();
      return route.fulfill({contentType:"image/svg+xml",body:'<svg xmlns="http://www.w3.org/2000/svg" width="255" height="355"><rect width="100%" height="100%" fill="#293e54"/></svg>'});
    }
    switch (path) {
      case "/api/v1/system": return reply({card_data:{ready:true}});
      case "/api/v1/me": return reply({guest:{guest_id:"d".repeat(32),display_name:"Operator",expires_at:"2099-01-01"}});
      case "/api/v1/me/permissions": return reply({permissions:fixture.permissions,has_match_roles:true});
      case "/api/v1/admin": return reply({ permissions: [], roles: [], accounts: [] });
      case api + "scenes": return reply(scenes);
      case api + "notes": {
        if (request.method() === "GET") return reply({notes:[fixture.note]});
        expect(request.method()).toBe("PUT");
        const body = request.postDataJSON();
        fixture.writes.push(body);
        if (body.revision !== fixture.note.revision) return reply({detail:"Stale note"},409);
        fixture.note = {...fixture.note, ...body, revision:body.revision+1};
        return reply(fixture.note);
      }
      default: return reply({decks:[], preferences:{}});
    }
  });
  return fixture;
}

test("@browser-lifecycle Animations require both global permissions even with match access", async ({page}) => {
  const fixture = await setup(page, ["account.read"]);
  await page.goto("/#/admin/animations");
  await expect(page.getByText("You don’t have access to animations.")).toBeVisible();
  await expect(page.getByRole("link", {name:"Animations"})).toHaveCount(0);
  fixture.permissions = ["admin.manage_roles"];
  await page.reload();
  await expect(page.getByText("You don’t have access to animations.")).toBeVisible();
  expect(fixture.reads).toBe(0);
});

test("@browser-lifecycle Animations isolate the review, preserve drafts and resolve conflicting notes", async ({page}) => {
  // This journey verifies navigation and saved notes. Other scenes exercise playback.
  await page.emulateMedia({ reducedMotion: "reduce" });
  test.slow();
  const fixture = await setup(page);
  await page.goto("/tabletop#/admin/permissions");
  await page.getByRole("link", {name:"Animations"}).click();
  const lab = page.getByRole("region", {name:"Animations"});
  const note = lab.getByRole("textbox", {name:/Shared notes/});
  await expect(note).toHaveValue("Initial");
  await expect(lab.getByText("Lightning Bolt dealt 3 damage to Seat B.")).toBeVisible();
  await lab.getByRole("combobox", {name:"Map", exact:true}).selectOption("tide");
  await note.fill("Land later");
  await lab.getByRole("combobox", {name:"Playback", exact:true}).selectOption("coalesced");
  await expect(note).toHaveValue("");
  await lab.getByRole("combobox", {name:"Playback", exact:true}).selectOption("observed");
  await expect(note).toHaveValue("Land later");
  const save = lab.getByRole("button",{name:"Save note"});
  await save.click();
  await expect(save).toBeDisabled();
  expect(fixture.writes).toEqual([{scene_id:id, text:"Land later", map:"tide", view:"spectator", revision:1}]);
  fixture.note = {...fixture.note, revision:3, text:"Another draft"};
  await note.fill("Keep this draft");
  await save.click();
  await expect(lab.getByText("Another draft")).toBeVisible();
  await expect(note).toHaveValue("Keep this draft");
  await expect(save).toBeDisabled();
  await lab.getByRole("button",{name:"Keep my draft"}).click();
  await save.click();
  await expect.poll(() => fixture.note.revision).toBe(4);
  await lab.getByRole("searchbox").fill("lightning bolt");
  await expect(lab.locator("[data-animation-case]")).toHaveCount(1);
  await lab.getByRole("searchbox").fill("poison");
  await lab.getByRole("button", { name: /An opponent gains a poison counter/ }).click();
  await expect(lab.getByRole("alert")).toContainText("Missing card");
  expect(fixture.live).toEqual([]);
});

test("@browser-rules engine captures show the physical source and each impact from either side", async ({ page }) => {
  test.setTimeout(240_000);
  const data = JSON.parse(readFileSync(new URL("../../server/animation_cases.json", import.meta.url), "utf8"));
  const fixture = await setup(page, admin, { ...data, cards: {} });
  const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  const errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.setViewportSize({width: 1600, height: 1000});
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.addInitScript(() => {
    const seen: Record<string,string>[] = [];
    Object.assign(window, {seen});
    document.addEventListener("meridian-resolution-marker", event => {
      const element = event.target as HTMLCanvasElement;
      if (element && element.dataset) {
        seen.push({...element.dataset, event:(event as CustomEvent).detail.phase} as Record<string,string>);
      }
    }, true);
    document.addEventListener("meridian-effect-contact", event => {
      seen.push({event:"hit", seat: (event as CustomEvent).detail.seat});
    }, true);
  });
  await page.goto("/tabletop#/admin/animations");
  const lab = page.getByRole("region", {name:"Animations"});
  const camera = lab.getByRole("combobox", { name: "Perspective" });
  const reset = lab.getByRole("button", { name: "Reset", exact: true });
  const start = lab.getByRole("button", { name: "Play", exact: true });
  const sounds = lab.getByRole("status").filter({hasText:"Sound cues"});
  const observed = () => page.evaluate(() => (window as unknown as { seen: Record<string,string>[] }).seen);
  await expect(lab.locator("[data-animation-case='engine/beast-within']")).toBeVisible();
  const play = async (id: string, seat: string, family: string, hits: number, source: string) => {
    await camera.selectOption(seat);
    await lab.locator("[data-animation-case='engine/" + id + "']").click();
    await reset.click();
    await expect(start).toBeEnabled();
    await page.evaluate(() => { (window as unknown as {seen:unknown[]}).seen.length = 0; });
    await start.click();
    // Capture the fields together while the scene owns the canvas marker.
    await expect.poll(observed).toContainEqual(expect.objectContaining({
      event: "impact",
      resolution: family,
      resolutionTargets: String(hits),
      [id === "raid-bombardment" ? "resolutionEmitter" : "resolutionSpell"]: source,
      ...(id === "end-the-festivities" ? { blastHits: "2" } : {}),
    }));
    if (evidence) await page.screenshot({ path: evidence + "/" + id + "-" + seat + ".png" });
    await expect(sounds).toContainText(/damage|destroy|blast/i);
    if (id === "raid-bombardment") {
      await expect.poll(async () => (await observed()).filter(x => x.event === "hit" && x.seat === "B").length).toBe(2);
    }
  };
  await play("beast-within", "B", "destroy", 1, "S1");
  await play("beast-within", "A", "destroy", 1, "S1");
  await play("end-the-festivities", "B", "blast", 5, "S1");
  await play("raid-bombardment", "B", "damage", 2, "A899");
  expect(errors).toEqual([]);
  expect(fixture.live).toEqual([]);
});

test("isolated administrator can review real cards and save a note across reloads", async ({ page }) => {
  test.skip(process.env.MTG_E2E_ANIMATION_REVIEW !== "1", "Requires its own disposable review database");
  test.setTimeout(180_000);
  const python = process.env.MTG_E2E_PYTHON_RESOLVED;
  const dir = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (!python) throw Error("Missing isolated fixture interpreter");
  const label = "Lab QA " + randomBytes(6).toString("hex");
  await page.setViewportSize({width:1512, height:1070});
  await page.goto("/tabletop");
  await page.getByTestId("display-name").fill(label);
  await page.getByTestId("create-guest").click();
  await expect(page.getByTestId("lobby-profile")).toContainText(label);
  execFileSync(python, ["-B", "tests/support/animation_review_fixture.py", label], {windowsHide:true});
  const errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  await page.goto("/tabletop#/admin/configuration");
  await page.reload();
  const lobby = page.locator("#lobby-idle"), game = page.locator("#game-idle");
  await expect(lobby).toHaveValue("60");
  await expect(game).toHaveValue("60");
  await lobby.fill("75");
  await game.fill("90");
  const saveConfig = page.getByRole("button", {name:"Save changes"});
  const savedConfig = page.waitForResponse(r => r.url().endsWith("/admin/configuration") && r.request().method() === "PUT");
  await saveConfig.click();
  expect((await savedConfig).status()).toBe(200);
  await page.reload();
  await expect(lobby).toHaveValue("75");
  await expect(game).toHaveValue("90");
  if (dir) await page.screenshot({path: dir + "/idle-settings.png"});
  const result = page.waitForResponse(r => r.url().endsWith("/admin/animations/scenes"));
  await page.getByRole("link", {name:"Animations"}).click();
  const catalog = await (await result).json();
  expect(catalog.cases.length).toBeGreaterThanOrEqual(7);
  expect(Object.keys(catalog.cards).length).toBeGreaterThanOrEqual(85);
  const lab = page.getByRole("region", {name:"Animations"});
  expect(await lab.locator("[data-animation-case]").count()).toBeGreaterThanOrEqual(471);
  await lab.getByRole("combobox", {name:"Perspective"}).selectOption("B");
  await lab.getByRole("combobox", {name:"Map", exact:true}).selectOption("tide");
  await expect(lab.locator("canvas[data-resolution-spell=S1]")).toHaveCount(1, {timeout:40_000});
  const text = "Bring the sound in at impact.";
  const note = lab.getByRole("textbox", {name:/Shared notes/});
  await note.fill(text);
  const saved = page.waitForResponse(r => r.url().endsWith("/animations/notes") && r.request().method() === "PUT");
  await lab.getByRole("button",{name:"Save note"}).click();
  expect(await (await saved).json()).toMatchObject({
    scene_id:"engine/beast-within/observed", revision:1, view:"pilot:B", map:"tide", text,
  });
  await expect(lab.getByRole("button",{name:/Export saved notes \(1\)/})).toBeEnabled();
  if (dir) {
    const download = page.waitForEvent("download");
    await lab.getByRole("button", {name:/Export saved notes/}).click();
    await (await download).saveAs(dir + "/animation-notes.json");
    await page.screenshot({path:dir+"/real-admin.png",fullPage:true});
  }
  await page.reload();
  await expect(note).toHaveValue(text);
  await lab.getByRole("combobox", {name:"Animation type"}).selectOption("notes");
  await expect(lab.locator("[data-animation-case]")).toHaveCount(1);
  await expect(lab.locator("[data-animation-case]")).toContainText("Beast Within");
  await lab.getByRole("combobox", {name:"Animation type"}).selectOption("");
  await lab.locator("[data-animation-case='engine/raid-bombardment']").click();
  await expect(note).toHaveValue("");
  await lab.getByRole("searchbox").fill("poison");
  await lab.locator("[data-animation-case]").first().click();
  await expect(lab.locator("[data-animation-stage]")).toBeVisible();
  await expect(lab.getByRole("alert")).toHaveCount(0);
  expect(errors).toEqual([]);
});
