import {expect, test} from "@playwright/test";

for(const players of [2,4]) test("@browser-lifecycle live tutorial opens a real "+players+"-seat game and teaches the first turn", async ({page})=>{
  test.setTimeout(195000);
  await page.setViewportSize({width:1366,height:768});
  await page.emulateMedia({reducedMotion:players===4?"reduce":"no-preference"});
  const commands:string[]=[];
  page.on("request",r=>{
    if (r.method()==="POST" && r.url().endsWith("/commands")) commands.push(r.postDataJSON().action_id);
  });
  const capture=async (name:string)=>{
    const evidence=process.env.MTG_TABLETOP_EVIDENCE_DIR;
    if (!evidence) return;
    await page.waitForTimeout(360);
    await page.screenshot({path:evidence+"/lesson-"+players+"-"+name+".jpg",quality:91});
  };
  try {
    await page.goto("/tabletop#/tutorials");
    await page.getByTestId("display-name").fill("New player");
    await page.getByTestId("create-guest").click();
    await page.getByRole("link",{name:"Learn to play",exact:true}).click();
    const opened=page.waitForResponse(r=>r.url().endsWith("/practice/learn/"+(players===2?"duel":"table")),{timeout:105000});
    await page.getByRole("button",{name:players===2?"Start guided duel":"Start four-player lesson"}).click();
    const result=await opened;
    expect(result.status()).toBe(201);
    const coach=page.getByRole("complementary",{name:"Lesson"});
    const stage=(name:string)=>expect(coach).toHaveAttribute("data-guide",name,{timeout:18000});
    const hand=(name:string)=>page.locator('[data-fan-entry][aria-label^="'+name+',"]').first();
    const field=page.getByTestId("meridian-field");
    const keep=page.getByTestId("action-keep");
    await stage("forest");
    await expect(field.locator("[data-seat-target]")).toHaveCount(players);
    await expect(field.locator("[data-fan-entry]")).toHaveCount(7);
    await expect(keep).toBeDisabled();
    await expect(page.getByRole("button",{name:/take a mulligan/i})).toHaveCount(0);
    await expect(page.locator(".decision-copy")).not.toContainText("A mulligan draws");
    const ids=()=>field.locator("[data-fan-entry]").evaluateAll(cards=>cards.map(c=>c.getAttribute("data-fan-entry")));
    const original=await ids();
    await page.keyboard.press("r");
    await expect.poll(ids).not.toEqual(original);
    const shuffled=await ids();
    expect([...shuffled].sort()).toEqual([...original].sort());
    await page.keyboard.press("Shift+r");
    expect(await ids()).toEqual(shuffled);
    await field.locator("[data-fan-entry]").first().press("Shift+ArrowRight");
    await expect.poll(ids).toEqual([shuffled[1],shuffled[0],...shuffled.slice(2)]);
    await capture("opening");
    await hand("Forest").click();
    await stage("elf");
    await capture("inspect");
    await hand("Llanowar Elves").click();
    await stage("keep");
    expect(commands).toHaveLength(0);
    await keep.click();
    await stage("pass");
    await capture("upkeep");
    await page.getByTestId("action-pass").click();
    await expect(page.locator(".game-shell")).toHaveAttribute("data-step","draw",{timeout:12000});
    await page.getByTestId("action-pass").click();
    await stage("land");
    await capture("land");
    const forest=hand("Forest");
    const id=await forest.getAttribute("data-fan-entry");
    await forest.click();
    await expect(forest).toHaveAttribute("data-latched","true");
    expect(commands.filter(k=>k.startsWith("play-land:"))).toHaveLength(0);
    if(players===2){
      const origin=(await forest.boundingBox())!;
      const table=(await field.boundingBox())!;
      await page.mouse.move(origin.x+origin.width/2,origin.y+origin.height/2);
      await page.mouse.down();
      await page.mouse.move(table.x+table.width*.54,table.y+table.height*.35,{steps:4});
      await expect(forest).toHaveAttribute("data-drop-ready","true");
      await page.mouse.up();
    }else await forest.click();
    await stage("auto");
    await page.getByTestId("auto-mana-top-toggle").click();
    await stage("tap");
    await capture("tap");
    const source=field.locator('[data-scene-key="'+id+'"]');
    await source.click({force:true});
    expect(commands.some(k=>k.startsWith("activate:"))).toBe(false);
    await source.dblclick({force:true});
    await stage("cast");
    await expect(source).toHaveAttribute("data-tapped","true");
    await capture("mana");
    const elf=hand("Llanowar Elves");
    await elf.click();
    await expect(elf).toHaveAttribute("data-latched","true");
    await elf.click();
    await stage("pass");
    await capture("stack");
    await page.getByTestId("action-pass").click();
    await stage("end");
    await capture("resolved");
    await page.getByRole("button",{name:"End turn",exact:true}).click();
    // Ending the turn resolves multiple priority rounds. Give each advancing
    // state the same stall budget without submitting passes from the test.
    const shell = page.locator(".game-shell");
    const deadline = Date.now() + 40_000;
    while (await shell.getAttribute("data-active-player") === "A" && Date.now() < deadline) {
      const revision = await shell.getAttribute("data-state-revision");
      await page.waitForFunction(previous => {
        const game = document.querySelector<HTMLElement>(".game-shell");
        return game && (game.dataset.activePlayer === "B" || game.dataset.stateRevision !== previous);
      }, revision, { timeout: 12_000 });
    }
    await expect(shell).toHaveAttribute("data-active-player", "B");
    await capture("opponent");
    await expect.poll(async()=>page.locator('[data-seat="B"] [data-scene-key]:not([data-zone-well])').count(), {timeout:40000}).toBeGreaterThan(0);
    await capture("landed-opponent");
    expect(commands.filter(k=>k.startsWith("play-land:"))).toHaveLength(1);
    expect(commands.filter(k=>k.startsWith("cast:"))).toHaveLength(1);
    expect(commands.filter(k=>k.startsWith("activate:"))).toHaveLength(1);
  } catch(error) {
    await capture("problem");
    console.log("progress",commands,await page.locator(".live-lesson").innerText({timeout:1500}).catch(()=>"no lesson"));
    throw error;
  }
});
