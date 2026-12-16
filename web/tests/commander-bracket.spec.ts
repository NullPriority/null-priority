import { test, expect } from "@playwright/test";

test("saved bracket warnings explain card limits and the guide preserves the owner's label", async ({ page }) => {
  const output = process.env.MTG_BRACKET_EVIDENCE;
  const id = "a".repeat(32);
  const name = "Nightfall Archive";
  const commanders = ["Griselbrand"];
  const summary = { id, name, commanders, bracket: 3, draft: { revision: 1, previous_id: null },
    game_changers: [{ name: "Griselbrand", quantity: 1 }, { name: "Mana Vault", quantity: 1 }] };
  const entries = [
    { board: "commander", name: "Griselbrand", quantity: 1, tags: [] },
    { board: "mainboard", name: "Mana Vault", quantity: 1, tags: [] },
    { board: "mainboard", name: "Swamp", quantity: 98, tags: [] },
  ];
  await page.route("**/api/v1/me/decks", route => route.fulfill({ json: { decks: [summary] } }));
  await page.route("**/api/v1/me/decks/" + id + "?workspace=true", route =>
    route.fulfill({ json: { deck: { name, entries, commanders }, summary, card_details: {}, primer: null } }));
  await page.route("**/api/v1/me/decks/" + id + "/artwork", route => route.fulfill({ json: { cards: [] } }));
  await page.setViewportSize({ width: 1440, height: 960 });
  await page.goto("/tabletop");
  await page.getByTestId("display-name").fill("Bracket explorer");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Decks", exact: true }).click();
  await expect(page.getByText("Review 4+ · 1 fast mana")).toBeVisible();
  const guide = page.getByRole("button", { name: "Compare Commander brackets" });
  const search = page.getByRole("search");
  const initial = await search.boundingBox();
  await guide.click();
  expect(await search.boundingBox()).toEqual(initial);
  await page.getByRole("button", {name:/3 · Clash/}).hover();
  await expect(page.getByText(/none in Permanent Fast Mana/)).toBeVisible();
  if (output) await page.screenshot({path: output + "/bracket-library.png", animations: "disabled"});
  await page.keyboard.press("Escape");
  await expect(page.getByRole("region", {name:"Bracket guidance"})).toBeHidden();
  await page.getByRole("link", { name: /Nightfall Archive/ }).click();
  await expect(page.getByText("Outside bracket limits")).toBeVisible();
  const explain = page.getByRole("button", {name:"Explain this deck’s bracket"});
  await explain.click();
  const panel = page.getByRole("region", {name:"Bracket guidance"});
  await expect(panel.getByText("Mana Vault · Permanent Fast Mana")).toBeVisible();
  const compare = panel.getByRole("button", {name:"Brackets 1–5"});
  await compare.click();
  await panel.getByRole("button", {name:/4 · High-Power/}).focus();
  await expect(panel.getByText(/including up to three/)).toBeVisible();
  const select = page.getByRole("combobox", {name:"Commander bracket", exact:true});
  await expect(select).toHaveValue("3");
  await panel.getByRole("button", {name:"This deck"}).click();
  if (output) await page.screenshot({path:output + "/bracket-editor.png"});
  await panel.getByRole("button", {name:"Use bracket 4"}).click();
  await expect(select).toHaveValue("4");
  await page.keyboard.press("Escape");
  await select.selectOption("2");
  await explain.click();
  await expect(panel.getByText(/Check bracket 2/)).toBeVisible();
  await page.setViewportSize({width:390,height:844});
  await compare.click();
  await panel.getByRole("button", {name:/5 · Unlimited/}).click();
  await expect(panel.getByText(/competitive EDH/)).toBeVisible();
  await expect(select).toHaveValue("2");
  expect(await panel.evaluate(node => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1);
  if (output) await panel.screenshot({path:output + "/bracket-phone.png", animations: "disabled",
    style: ".np-links { visibility: hidden !important; }"});
});
