import { expect, test } from "@playwright/test";

test("an imported list updates the selected revision or stays independent, including at a table", async ({page}) => {
  const source = "https://archidekt.com/decks/4567";
  const commander = "Krenko, Tin Street Kingpin";
  const entries = [
    { name: commander, board:"commander", tags:[], quantity:1 },
    { name:"Mountain", board:"mainboard", tags:[], quantity:99 },
  ];
  const preview = {deck:{name:"Goblin parade", source, commanders:[commander], entries},card_details:{}};
  const updated = {...preview.deck,entries:[entries[0],{...entries[1], quantity:98},{...entries[1],name:"Sol Ring",quantity:1}]};
  let id = "";
  const matches = () => [{id, name:preview.deck.name, provider:"archidekt",revision:1}];
  await page.route("**/api/v1/cards/*/image?*",r=>r.abort());
  await page.route("**/api/v1/me/deck-editor/import", r => r.fulfill({json: id ?
    {deck:updated, matches:matches(),card_details:{}} : preview}));
  await page.goto("/tabletop");
  await page.getByTestId("display-name").fill("Import preview");
  await page.getByTestId("create-guest").click();
  await expect(page.getByTestId("create-room")).toBeVisible();
  const importList=async()=>{
    await page.goto("/tabletop#/decks/new");
    await page.getByLabel("Public deck URL").fill(source);
    await page.getByRole("button",{name:"Import deck",exact:true}).click();
  };
  await importList();
  const save = () => page.waitForResponse(r=>r.url().endsWith("/api/v1/me/decks/draft") && r.request().method()==="POST");
  const first = save();
  await page.getByRole("button",{name:"Save publicly"}).click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  id=(await (await first).json()).deck.id;
  await expect(page).toHaveURL(new RegExp(id+"$"));
  const original=id;
  await importList();
  const dialog=page.getByRole("dialog",{name:"Already in your library"});
  await dialog.locator("summary").click();
  await expect(dialog).toContainText("Sol Ring");
  if(process.env.NP_FLOW) await page.screenshot({path:process.env.NP_FLOW+"/Import-update.png"});
  const changing=save();
  await dialog.getByRole("button",{name:"Update from Archidekt"}).click();
  const changed=await (await changing).json();
  expect(changed.deck.draft).toMatchObject({revision:2,previous_id:original});
  expect(changed.deck.public).toBe(false);
  id=changed.deck.id;
  await expect(page).toHaveURL(new RegExp(id+"$"));
  await importList();
  await dialog.getByRole("button",{name:"Create a separate deck"}).click();
  await expect(page.getByLabel("Deck name",{exact:true})).toHaveValue("Goblin parade (copy)");
  const copying=save();
  await page.getByRole("button",{name:"Save publicly"}).click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  const copy=await (await copying).json();
  expect(copy.deck.draft).toMatchObject({revision:1,previous_id:null});
  await expect(page).toHaveURL(new RegExp(copy.deck.id+"$"));
  await page.goto("/tabletop");
  await page.getByTestId("create-room").click();
  await page.getByTestId("deck-source-url").fill(source);
  let selected="";
  await page.route("**/api/v1/rooms/*/deck", async route=>{
    if(route.request().method()!=="PUT")return route.continue();
    const body=route.request().postDataJSON();
    if(body.source_url){
      expect(body.review_import).toBe(true);
      return route.fulfill({status:409,json:{detail:{code:"existing_deck_import",message:"Already imported",deck:preview.deck,matches:matches()}}});
    }
    selected=body.saved_deck_id;
    expect(body.source_url).toBeNull();
    return route.continue();
  });
  await page.getByTestId("submit-deck").click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("button",{name:"Update from Archidekt"})).toBeEnabled();
  await expect(dialog.getByRole("button",{name:"Use existing deck"})).toBeEnabled();
  if(process.env.NP_FLOW)await page.screenshot({path:process.env.NP_FLOW+"/Import-match.png"});
  const submitted=page.waitForResponse(r=>r.url().endsWith("/deck") && r.request().method()==="PUT");
  await dialog.getByRole("button",{name:"Use existing deck"}).click();
  expect((await submitted).ok()).toBe(true);
  expect(selected).toBe(id);
});
