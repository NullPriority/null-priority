import { allowArtwork } from "./support/personalModel";
import { expect, test } from "@playwright/test";

test("published thumbnail failures fall back and uploads use the selected face without generation", async ({ page }) => {
  const deckId = "f".repeat(32);
  const id = "12345678-1111-1111-1111-111111111111";
  const deck = "/api/v1/me/decks/" + deckId;
  const path = deck + "/artwork";
  const summary = { id: deckId, name: "A study in blue", commanders: [], draft: { revision: 1 } };
  const entry = { name: "Delver of Secrets", oracle: id, faces: ["Delver of Secrets", "Insectile Aberration"] };
  const writes: string[] = [];
  let upload: { png: string; oracle: string; face: number; kind: string } | undefined;
  let missed = false;
  await page.route("**/api/v1/**", route => {
    const req = route.request();
    const endpoint = new URL(req.url()).pathname;
    const reply = (json: object) => route.fulfill({ json });
    if (req.method() !== "GET" && endpoint !== "/api/v1/me/presence") writes.push(endpoint);
    if (endpoint.includes("/templates/woven-battle-standard/")) {
      missed = true;
      return route.abort();
    }
    switch (endpoint) {
      case "/api/v1/system": return reply({ card_data: { ready: true } });
      case "/api/v1/me": return reply({guest:{guest_id:"c".repeat(32),display_name:"Artist",expires_at:"2099-01-01"}});
      case "/api/v1/me/table-preferences": return reply({ preferences: {} });
      case "/api/v1/me/decks": return reply({ decks: [summary] });
      case "/api/v1/me/deck-follows":
      case "/api/v1/public/decks": return reply({ decks: [], has_more: false });
      case "/api/v1/artwork/templates": return reply({templates:[{template:"woven-battle-standard",published:"a".repeat(64),settings:{}}]});
      case deck: return reply({summary,deck:{name:summary.name,commanders:[],entries:[{name:entry.name,board:"mainboard",quantity:1,tags:[]}]},card_details:{}});
      case path: return reply({deck_revision:"a".repeat(64), theme:"", reference:"", generation_available:false, cards:[entry],
        candidates:upload ? [{id:"sample",oracle:id,face:1,status:"ready",kind:"illustration",origin:"import"}] : [],
        revisions:[], selected_revision:null, publication:{deck_public:false,shared_revision:null}});
      case path + "/batch": return reply({batch:null,can_plan:false,estimate:null});
      case path + "/recipes": return reply({recipes:[],ingredients:[],assignments:[]});
      case path + "/candidates/import": upload=req.postDataJSON(); return reply({candidate:"sample",face:1});
      case path + "/candidates/sample/image": return reply({png:upload?.png,image_sha256:"a".repeat(64),card:{
        index:1,count:2,name:entry.faces[1],artwork_kind:"illustration",mana_cost:"",type_line:"Creature",oracle_text:"Flying",colors:["U"]}});
      default: return route.fulfill({status:404,json:{}});
    }
  });
  await allowArtwork(page);
  await page.goto("/#/decks/" + deckId + "/artwork");
  await expect.poll(()=>missed).toBe(true);
  await expect.poll(()=>page.locator(".artwork-template-tile img").first().evaluate(el=>(el as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  const previews = page.locator(".artwork-template-tile img");
  await expect(previews).toHaveCount(180);
  expect(await previews.evaluateAll(async images => {
    await Promise.all(images.map(image => {
      (image as HTMLImageElement).loading = "eager";
      return (image as HTMLImageElement).decode();
    }));
    return images.every(image => (image as HTMLImageElement).naturalWidth > 0);
  })).toBe(true);
  await page.getByRole("button",{name:"Upload art"}).click();
  const uploadView = page.getByRole("region",{name:"Upload illustration"});
  await uploadView.getByLabel("Face").selectOption("1");
  const src = await page.evaluate(()=>{
    const canvas=document.createElement("canvas");
    canvas.width=canvas.height=880;
    const ctx=canvas.getContext("2d")!;
    ctx.fillStyle="#267";
    ctx.fillRect(0,0,880,880);
    return canvas.toDataURL().split(",")[1];
  });
  await uploadView.locator('input[type=file]').setInputFiles({name:"study.png",mimeType:"image/png",buffer:Buffer.from(src,"base64")});
  await uploadView.getByLabel("Upscale up to 2×").check();
  await uploadView.getByLabel("Boost contrast and color").check();
  const leave = page.waitForEvent("dialog").then(async dialog => {
    expect(dialog.message()).toContain("unimported crop");
    await dialog.dismiss();
  });
  await page.getByRole("navigation", { name: "Lobby", exact: true }).getByRole("link", { name: "Games" }).click();
  await leave;
  await expect(uploadView.getByLabel("Boost contrast and color")).toBeChecked();
  await uploadView.getByRole("button",{name:"Import illustration"}).click();
  await expect(page.getByRole("button",{name:"Edit & publish"})).toHaveAttribute("aria-pressed","true");
  expect(writes).toEqual([path + "/candidates/import"]);
  expect(upload).toMatchObject({oracle:id,face:1,kind:"illustration"});
  const png=Buffer.from(upload!.png,"base64");
  expect([png.readUInt32BE(16),png.readUInt32BE(20)]).toEqual([1760,1060]);
  await expect(page.getByTestId("artwork-card-face")).toContainText(entry.faces[1]);
});
