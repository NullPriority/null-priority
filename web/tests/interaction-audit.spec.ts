import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
import automatic from "../../platform/ui-automatic-families.json" with { type: "json" };
import contracts from "../../platform/ui-interactions.json" with { type: "json" };

const root = process.env.NP_INTERACTION_EXPLORER
  ? pathToFileURL(resolve(process.env.NP_INTERACTION_EXPLORER)).href
  : "/tabletop-showcase?showcase=1&lab=1&audit=1";

test("@interaction-lab visual audit keeps local forms independent and restores review links", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  const requests: string[] = [];
  page.on("request", req => {
    if (req.method() !== "GET" || /^\/api\//.test(new URL(req.url()).pathname) ||
      (process.env.NP_INTERACTION_EXPLORER && /^https?:/.test(req.url()))) requests.push(req.url());
  });
  await page.goto(root + "#id=sample%2Fscry&flat=true&lab=true");
  const game = page.frameLocator("iframe");
  await expect(game.getByTestId("lab-stage").getByTestId("decision-panel")).toBeVisible();
  await expect(game.getByTestId("lab-stage").getByText("Sun Herald").first()).toBeVisible();
  await page.getByRole("button", { name: "Next interaction" }).click();
  await expect(page.getByRole("heading", { name: "Target selection" })).toBeVisible();
  await page.getByLabel("Viewport").selectOption("Phone");
  await expect(page.locator("iframe")).toHaveCSS("width", "390px");
  await page.getByRole("button", { name: "Mark reviewed" }).click();
  await page.getByRole("button", { name: "Issue notes" }).click();
  await page.getByRole("textbox", { name: "Issue notes" }).fill("Check spacing");
  expect(page.url()).not.toContain("spacing");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Target selection" })).toBeVisible();
  await expect(page.getByLabel("Viewport")).toHaveValue("Phone");
  await expect(page.getByRole("button", { name: "✓ Reviewed", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Issue notes" }).click();
  await expect(page.getByRole("textbox", { name: "Issue notes" })).toHaveValue("Check spacing");
  await page.getByLabel("Lifecycle").selectOption("Waiting");
  await expect(game.getByTestId("lab-stage").getByText("Waiting for the remaining players.")).toBeVisible();
  await page.getByLabel("Lifecycle").selectOption("Normal");
  await page.getByRole("button", { name: "Reset", exact: true }).click();
  await expect(game.getByTestId("lab-stage").getByTestId("decision-panel")).toBeVisible();
  expect(requests).toEqual([]);
  expect(errors).toEqual([]);
});

test("@interaction-lab visual audit distinguishes automatic paths and blocked requests", async ({ page }) => {
  await page.goto(root + "#flat=true");
  const game = page.frameLocator("iframe");
  await page.getByLabel("Preview type").selectOption("");
  const lookup = page.getByRole("searchbox");
  await lookup.fill(automatic.groups[0].operations[0]);
  await page.locator("aside button").filter({ hasText: "Automatic" }).first().click();
  await expect(game.getByRole("heading", { name: "No direct prompt observed" })).toBeVisible();
  await expect(game.getByTestId("decision-panel")).toBeHidden();
  await lookup.fill(Object.keys(contracts.contract_reviews)[0]);
  await page.locator("aside button").filter({ hasText: "Contract review" }).first().click();
  await expect(game.getByRole("heading", { name: "No playable example yet" })).toBeVisible();
  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await lookup.fill("no_such_operation_98374");
  await expect(page.getByRole("button", { name: "Next interaction" })).toBeDisabled();
});

test("@interaction-lab visual audit restores crowded board and shows the same decision in the game", async ({ page }) => {
  await page.goto(root + "#id=scene%2Fdungeon&flat=true");
  const game = page.frameLocator("iframe");
  const panel = game.locator('[data-testid="decision-panel"]:visible');
  const counts = game.locator(".game-shell [data-permanent-count]");
  await expect(panel).toBeVisible();
  await expect(counts).toHaveCount(4);
  const before = await counts.evaluateAll(items => items.map(item => Number(item.getAttribute("data-permanent-count"))));
  await page.getByRole("button", { name: "Crowded" }).click();
  await expect(page).toHaveURL(/crowded=true/);
  await expect(game.getByTestId("audit-game")).toHaveAttribute("data-audit-ref",/crowded=true/);
  if (process.env.NP_INTERACTION_EXPLORER) {
    await expect.poll(async () => counts.evaluateAll(items => items.reduce((n,item) =>
      n + Number(item.getAttribute("data-permanent-count")),0))).toBeGreaterThan(before.reduce((a,b) => a+b,0));
  }
  await page.reload();
  await expect(page.getByRole("button", { name: "Crowded" })).toHaveAttribute("aria-pressed", "true");
  await expect(panel).toBeVisible();
  await page.getByRole("button", { name: "Form only" }).click();
  await expect(game.getByTestId("lab-stage")).toBeVisible();
  await expect(panel).toBeVisible();
});

test("@interaction-lab switching scenarios preserves the game and renderer", async ({ page }) => {
  await page.goto(root + "#id=scene%2Fdungeon");
  const frame = page.frameLocator("iframe");
  const game = frame.getByTestId("audit-game");
  await expect(game).toHaveAttribute("data-audit-ready", /^(webgl|dom)$/, { timeout: 30000 });
  const first = await game.elementHandle();
  const renderer = await game.getAttribute("data-audit-ready");
  const canvas = renderer === "webgl" ? await game.locator("canvas[data-environment]").first().elementHandle() : null;
  await page.getByLabel("Preview type").selectOption("");
  await page.getByRole("searchbox").fill("sample/scry");
  await page.getByRole("searchbox").press("Enter");
  await expect(game).toHaveAttribute("data-audit-ref", "#id=sample%2Fscry");
  await expect(game).toHaveAttribute("data-audit-ready", renderer!);
  expect(await first!.evaluate(node => node.isConnected)).toBe(true);
  if (canvas) expect(await canvas.evaluate(node => node.isConnected)).toBe(true);
  else await expect(page.getByText("2D fallback", { exact: true })).toBeVisible();
});


test("@interaction-lab feedback keeps legacy drafts, categories, contexts and export scope", async ({ page }) => {
  await page.addInitScript(() => {
    if (window !== window.top) return;
    localStorage.setItem("np.interactionAudit.v1", JSON.stringify({
      reviewed: ["sample/scry"], notes: { "#id=sample%2Fscry": "Legacy observation" },
    }));
  });
  await page.goto(root + "#id=sample%2Fscry&flat=true");
  await page.getByRole("button", { name: "Issue notes" }).click();
  const note = page.getByRole("textbox", { name: "Issue notes" });
  await note.fill("Desktop problem");
  await page.getByLabel("Issue type").selectOption("Layout");
  await page.getByLabel("Review status", {exact:true}).selectOption("Needs fix");
  await page.getByLabel("Category", {exact:true}).selectOption("F09");
  await expect(note).toHaveValue("");
  await note.fill("Other category");
  await page.getByLabel("Review status", {exact:true}).selectOption("Retest");
  await page.getByLabel("Viewport").selectOption("Phone");
  await expect(note).toHaveValue("");
  await note.fill("Phone only");
  await page.reload();
  await page.getByRole("button", { name: "Issue notes" }).click();
  await page.getByLabel("Category", {exact:true}).selectOption("F09");
  await expect(note).toHaveValue("Phone only");
  async function download(name: RegExp) {
    const pending = page.waitForEvent("download");
    await page.getByRole("button", {name}).click();
    return JSON.parse(await readFile(await (await pending).path(), "utf8"));
  }
  const scoped = await download(/Export F09/);
  expect(scoped.categories).toHaveLength(1);
  expect(scoped.categories[0].contexts).toEqual(expect.arrayContaining([
    expect.objectContaining({note:"Phone only", status:"Draft", context:expect.objectContaining({viewport:"Phone"})}),
    expect.objectContaining({note:"Other category", status:"Retest"}),
  ]));
  const all = await download(/Export all/);
  expect(all.categories).toHaveLength(2);
  expect(all.categories.find((category: {id:string}) => category.id === "F18").contexts).toEqual(expect.arrayContaining([
    expect.objectContaining({note:"Legacy observation", status:"Reviewed"}),
    expect.objectContaining({note:"Desktop problem", status:"Needs fix", issueType:"Layout"}),
  ]));
});

test("@interaction-lab feedback file sync is opt-in and stops at external edits", async ({ page }) => {
  await page.addInitScript(() => {
    const state = { writes:0, contents:"", pickers:0 };
    Object.defineProperty(window, "showDirectoryPicker", {value: async () => {
      state.pickers++;
      return {
        getFileHandle: async (name: string) => ({
          name, getFile: async () => new File([state.contents],name),
          createWritable: async () => {
            let content = "";
            return { write: (value:string) => { content = value; }, close: () => { state.writes++; state.contents = content; } };
          },
        }),
      };
    }});
    Object.assign(window,{ auditFileTest:state });
  });
  await page.goto(root + "#id=sample%2Fscry&flat=true");
  await page.getByRole("button", { name: "Issue notes" }).click();
  const draft = page.getByRole("textbox", { name: "Issue notes" });
  await draft.fill("Private draft");
  const state = () => page.evaluate(() => (window as unknown as {
    auditFileTest: { contents:string; writes:number; pickers:number };
  }).auditFileTest);
  expect(await state()).toEqual({writes:0,pickers:0,contents:""});
  await page.getByRole("button", { name: "Choose folder to sync" }).click();
  await expect.poll(async () => (await state()).contents).toContain("Private draft");
  await draft.fill("Revised comment");
  await expect.poll(async () => (await state()).contents).toContain("Revised comment");
  await page.evaluate(() => {
    (window as unknown as { auditFileTest:{contents:string} }).auditFileTest.contents = "External edit";
  });
  await draft.fill("Last draft");
  await expect(page.getByText(/Sync stopped. Export all/)).toBeVisible();
  expect((await state()).contents).toEqual("External edit");
  await page.reload();
  await page.getByRole("button", { name: "Issue notes" }).click();
  await expect(draft).toHaveValue("Last draft");
  expect((await state()).pickers).toEqual(0);
});
