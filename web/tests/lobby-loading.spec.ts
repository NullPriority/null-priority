import { expect, test, type Page } from "@playwright/test";

const card = (id: string) => "/api/v1/cards/" + id + "/image?size=png&face=0&preview=true&preview_width=976";
const token = card("token") + "&token_name=Angel+Token&token_art=0123456789abcdef01234567";

async function openRoom(page: Page, role: "pilot" | "observer" | "owner", muted = false, classic = false) {
  const room = "1".repeat(32), host = "2".repeat(32), pilot = "3".repeat(32);
  const guest = role === "owner" ? host : role === "pilot" ? pilot : "4".repeat(32);
  const requests: string[] = [];
  const manifests: number[] = [];
  let world = "tide";
  let revision = 0;
  let playing = false;
  await page.addInitScript(({ room, muted }) => {
    sessionStorage.setItem("commander-room", room);
    localStorage.setItem("np:meridian-audio:v1", JSON.stringify({ muted }));
    const transcript: string[] = [];
    Object.assign(window, { transcript });
    const WorkerBase = window.Worker;
    window.Worker = class extends WorkerBase {
      override postMessage(data: { world?: string }) {
        if (data?.world) transcript.push("paint:" + data.world);
        super.postMessage(data);
      }
    };
    const fetch = window.fetch;
    window.fetch = (input, init) => {
      if (typeof input === "string" && input.startsWith("/assets/score/")) {
        const part = input.split("/")[3];
        transcript.push("intro:" + part);
        return new Promise<Response>((_, reject) => init?.signal?.addEventListener("abort", () => {
          transcript.push("discard:" + part);
          reject(new DOMException("Cancelled", "AbortError"));
        }));
      }
      return fetch(input, init);
    };
  }, { room, muted });
  await page.route("**/api/v1/**", async route => {
    const url = new URL(route.request().url());
    const path = url.pathname.slice(7);
    const send = (json: unknown) => route.fulfill({ json });
    if (path === "/system") return send({ card_data: { ready: true } });
    if (path === "/me") return send({ guest: { guest_id: guest, display_name: "Aster", expires_at: "2099-01-01" } });
    if (path === "/me/table-preferences") return send({ guest_id: guest, preferences: {}, colors: null });
    if (path === "/rooms/" + room) return send({ room: {
      room_id: room, status: playing ? "active" : "open", game_id: playing ? "5".repeat(32) : null, owner_guest_id: host, table_map: world,
      visibility: "public", format_profile: "commander_duel", seat_count: 2, spectator: role === "observer",
      seats: [host, pilot].map((id, i) => ({ seat: "AB"[i], guest_id: id, mine: id === guest,
        display_name: i ? "Guest" : "Host", ready: !i && revision > 0,
        deck: !i && revision ? { deck_id: String(revision).repeat(32), name: "Deck",
          format_legality: { status: "legal", issue_count: 0, issues: [] } } : null })),
    } });
    if (path === "/rooms/" + room + "/artwork/preload") {
      manifests.push(revision);
      const originals = [card("12345678"), token];
      if (role === "owner") originals.push(card("abcdef01"));
      if (revision > 1) originals.push(card("1234ffff"));
      return send({ version: null, faces: [], originals });
    }
    if (path.startsWith("/cards/")) {
      requests.push(url.pathname + url.search);
      return route.fulfill({ contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="4" height="6"/>' });
    }
    return route.fulfill({ status: 404, json: {} });
  });
  await page.goto(classic ? "/" : "/tabletop");
  await expect(page.getByTestId("seat-A")).toBeVisible();
  const log = () => page.evaluate(() => (window as Window & { transcript?: string[] }).transcript);
  return { requests, manifests, log, submit: () => revision++, start: () => { playing = true; },
    swap: (next: string) => { world = next; } };
}

for (const role of ["owner", "pilot", "observer"] as const) {
  test("The lobby warms only authorized full prints for the " + role, async ({ page }) => {
    const lobby = await openRoom(page, role, role === "observer");
    await expect.poll(lobby.log).toContain("paint:tide");
    expect(lobby.manifests).toEqual([]);
    lobby.submit();
    const expected = [card("12345678"), token];
    if (role === "owner") expected.push(card("abcdef01"));
    await expect.poll(() => lobby.requests.slice().sort()).toEqual(expected.sort());
    lobby.submit();
    await expect.poll(() => lobby.requests.slice().sort()).toEqual([...expected, card("1234ffff")].sort());
    expect(lobby.manifests).toEqual([1, 2]);
    if (role === "observer") expect((await lobby.log())?.some(line => line.startsWith("intro:"))).toBe(false);
  });
}

test("Classic uses normal previews for the same authorized faces without scene or score downloads", async ({ page }) => {
  const lobby = await openRoom(page, "pilot", false, true);
  lobby.submit();
  await expect.poll(() => lobby.requests.slice().sort()).toEqual([
    "/api/v1/cards/12345678/image?size=normal&face=0&preview=true",
    "/api/v1/cards/token/image?size=normal&face=0&preview=true&token_name=Angel+Token&token_art=0123456789abcdef01234567",
  ]);
  expect(await lobby.log()).toEqual([]);
});

test("Map changes retire stale music and replace the terrain before deck submission", async ({ page }) => {
  const lobby = await openRoom(page, "pilot");
  await expect.poll(lobby.log).toEqual(expect.arrayContaining(["intro:tide", "paint:tide"]));
  lobby.swap("grove");
  await expect.poll(lobby.log).toEqual(expect.arrayContaining(["discard:tide", "intro:grove", "paint:grove"]));
  lobby.swap("quiet");
  await expect.poll(lobby.log).toContain("discard:grove");
  lobby.swap("tide");
  await expect.poll(async () => (await lobby.log())?.filter(line => line === "paint:tide")).toHaveLength(2);
  expect(lobby.requests).toEqual([]);
});

test("Direct duel starts the selected music before submission and carries full prints into play", async ({ page }) => {
  test.skip(process.env.MTG_LOCAL_AI_LIVE !== "1", "Requires the pinned card database");
  test.setTimeout(210_000);
  const decks: string[][] = [];
  const intro: string[] = [];
  let started = false;
  const early = new Set<string>();
  page.on("response", async response => {
    if (/\/rooms\/[^/]+\/start$/.test(response.url())) started = true;
    if (/\/rooms\/[^/]+\/artwork\/preload$/.test(response.url()) && response.ok()) {
      const manifest = await response.json().catch(() => null);
      if (manifest) decks.push(manifest.originals);
    }
  });
  page.on("request", request => {
    const url = new URL(request.url());
    if (url.pathname.startsWith("/assets/score/")) intro.push(url.pathname);
    if (!started && url.pathname.startsWith("/api/v1/cards/")) early.add(url.pathname + url.search);
  });
  await page.goto("/tabletop#/duel");
  await page.getByLabel("Guest name", { exact: true }).fill("Duelist");
  await expect.poll(() => intro.some(path => path.includes("/tide/"))).toBe(true);
  const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  await expect(page.getByTestId("local-ai-start")).toBeEnabled();
  if (evidence) await page.screenshot({ path: evidence + "/duel-lobby.png", animations: "disabled" });
  const gameManifest = page.waitForResponse(/\/games\/[^/]+\/artwork\/preload$/, { timeout: 170_000 });
  await page.getByTestId("local-ai-start").click();
  const manifest = await Promise.race([gameManifest, page.locator("[data-testid=duel] [role=alert]").first()
    .waitFor({ state: "visible", timeout: 170_000 }).then(() => { throw Error("Local duel setup failed"); })]);
  const { originals } = await manifest.json() as { originals: string[] };
  await expect(page.getByTestId("action-keep")).toBeVisible({ timeout: 45_000 });
  expect(decks.length).toBeGreaterThan(0);
  expect(originals.length).toBeGreaterThan(0);
  const shared = originals.filter(url => early.has(url));
  expect(shared.length).toBeGreaterThan(0);
  expect(originals.every(url => url.includes("size=png") && url.includes("preview_width=976"))).toBe(true);
  expect(new Set(intro.map(path => path.split("/")[3]))).toEqual(new Set(["tide"]));
  await expect(page.locator("[data-field-paint] canvas")).toHaveAttribute("data-environment", "tide");
  if (evidence) await page.screenshot({ path: evidence + "/duel-opening.png", animations: "disabled" });
  console.info("Full print URLs requested before game start", shared.length, "of", originals.length);
});

test("An authorized print in flight stays claimed while the game connects", async ({ page }) => {
  await page.routeWebSocket("**/api/v1/games/*/stream", () => {});
  await page.addInitScript(() => {
    const decode = HTMLImageElement.prototype.decode;
    const held = new Promise<void>(resolve => window.addEventListener("release-prints", () => resolve(), { once: true }));
    HTMLImageElement.prototype.decode = async function () {
      if (this.src.includes("preview_width=976") && this.fetchPriority === "low") {
        const element = this;
        const observer = new MutationObserver(() => {
          if (!element.hasAttribute("src")) document.body.dataset.abortedPrint = "true";
        });
        observer.observe(element, { attributes: true, attributeFilter: ["src"] });
        await held;
        observer.disconnect();
      }
      return decode.call(this);
    };
  });
  const lobby = await openRoom(page, "owner");
  lobby.submit();
  await expect.poll(() => lobby.requests.length).toBe(2);
  lobby.start();
  await expect(page.locator("[data-table-opening]")).toBeVisible();
  await page.evaluate(() => window.dispatchEvent(new Event("release-prints")));
  await expect.poll(() => lobby.requests.length).toBe(3);
  await expect(page.locator("body")).not.toHaveAttribute("data-aborted-print", "true");
  expect((await lobby.log())?.filter(item => item === "intro:tide")).toHaveLength(1);
  expect(await lobby.log()).not.toContain("discard:tide");
});
