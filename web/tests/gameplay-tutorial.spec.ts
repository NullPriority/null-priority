import { useQuietTable } from "./support/playtest.ts";
import { serveOfflinePrints } from "./support/offlinePrints.ts";
import {expect, test} from "@playwright/test";

for(const players of [2,4]) test("@browser-lifecycle live tutorial opens a real "+players+"-seat game and guides three turns through blocking", async ({page})=>{
  // Keep the 12-second per-revision stall check. The animated duel
  // traverses more than 50 packets on software WebGL.
  // The duel includes narrated combat after the last attack. Software
  // rendering on CI can consume eight minutes before the trigger resolves.
  test.setTimeout(players === 2 ? 840_000 : 600_000);
  // A real image request can briefly mount badges and then fail in the compact catalog.
  await serveOfflinePrints(page, "Goreclaw");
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
    const learn = page.getByRole("link",{name:"Learn to play",exact:true});
    await expect(learn).toBeVisible();
    await useQuietTable(page);
    await learn.click();
    const opened=page.waitForResponse(r=>r.url().endsWith("/practice/learn/"+(players===2?"duel":"table")),{timeout:105000});
    // Capture the first playback even if rendering the initial board outlasts the clip.
    await page.evaluate(() => {
      const observer = new MutationObserver(() => {
        const speaking = document.querySelector(".live-lesson [data-speaking=true]");
        if (!speaking) return;
        document.documentElement.dataset.firstSpeech = speaking.getAttribute("data-narration") ?? "";
        observer.disconnect();
      });
      observer.observe(document.body, { subtree:true, childList:true, attributes:true, attributeFilter:["data-speaking"] });
    });
    await page.getByRole("button",{name:players===2?"Start guided duel":"Start four-player lesson"}).click();
    const result=await opened;
    expect(result.status()).toBe(201);
    const coach=page.getByRole("complementary",{name:"Lesson"});
    const stage=(name:string)=>expect(coach).toHaveAttribute("data-guide",name,{timeout:65000});
    async function checkSlab(){
      // The visible mesh, dim cutout and accent must agree. A square hit
      // button does not describe the card viewed by a perspective camera.
      await expect.poll(()=>page.evaluate(()=>{
        const edge=document.querySelector(".guide-light .rim")?.getAttribute("d");
        const cut=document.querySelector('[data-hole="target"]')?.getAttribute("d");
        const item=document.querySelector("[data-guided-slab]");
        if(!edge||cut!==edge||!item)return false;
        const points=[...edge.matchAll(/Q(-?[\d.]+) (-?[\d.]+)/g)];
        return points.length===4 && Math.abs(Number(points[0][1])-Number(points[3][1]))>.3;
      })).toBe(true);
    }
    const hand=(name:string)=>page.locator('[data-fan-entry][aria-label^="'+name+',"]').first();
    const field=page.getByTestId("meridian-field");
    const keep=page.getByTestId("action-keep");
    await stage("forest");
    if(players===2)await expect(coach).toContainText("Welcome to Null Priority.");
    await expect(coach).not.toContainText(/Meridian/i);
    const voice=coach.getByRole("button",{name:"Lesson narration"});
    await expect(voice).toHaveAttribute("aria-pressed","true");
    const cue=coach.locator("[data-narration]");
    await expect(cue).toHaveAttribute("data-narration",players===2?"A1":"A1pod");
    await expect(page.locator(".guide-light")).toBeVisible();
    await expect(page.locator(".guide-light")).toHaveCSS("pointer-events","none");
    await expect(page.locator("[data-guided-hand] [data-fan-face]")).toHaveCount(1);
    await expect(page.locator(".guide-light .rim").first()).toHaveAttribute("d","");
    await expect(page.locator("html")).toHaveAttribute("data-first-speech",players===2?"A1":"A1pod");
    await voice.click();
    await expect(cue).not.toHaveAttribute("data-speaking","true");
    await expect(coach).toContainText("Select a highlighted Forest");
    await voice.click();
    await coach.getByRole("button",{name:"Replay instruction"}).click();
    await expect(cue).toHaveAttribute("data-speaking","true");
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
    await hand("Forest").click({timeout:8000});
    await stage("elf");
    await capture("inspect");
    // Keyboard activation addresses the intended card while reordered
    // neighbors are still fanning out. Pointer casting is exercised below.
    await hand("Llanowar Elves").press("Enter");
    await stage("keep");
    await expect(page.locator("[data-guided-hand]")).toHaveCount(2,{timeout:13500});
    await capture("two-forests");
    await expect(page.locator("[data-guided-hand]")).toHaveCount(3,{timeout:18000});
    await capture("three-forests");
    expect(commands).toHaveLength(0);
    await keep.click();
    await stage("pass");
    await capture("upkeep");
    await expect(coach).toHaveAttribute("data-lesson-cue","A4");
    await expect(page.getByTestId("action-pass")).toHaveCount(0);
    // Duel starters skip the draw step entirely. Multiplayer still teaches the draw.
    await expect(coach).toHaveAttribute("data-lesson-cue",players===2?"B1":"A5",{timeout:35000});
    await stage("land");
    await capture("land");
    const forest=hand("Forest");
    const id=await forest.getAttribute("data-fan-entry");
    await forest.click({timeout:8000});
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
    }else await forest.click({timeout:8000});
    await stage("auto");
    await page.getByTestId("auto-mana-top-toggle").click();
    await stage("tap");
    await checkSlab();
    await capture("tap");
    const source=field.locator('[data-scene-key="'+id+'"]');
    await source.click({force:true});
    expect(commands.some(k=>k.startsWith("activate:"))).toBe(false);
    await source.dblclick({force:true});
    await stage("cast");
    await expect(source).toHaveAttribute("data-tapped","true");
    await capture("mana");
    const elf=hand("Llanowar Elves");
    await elf.click({timeout:8000});
    await expect(elf).toHaveAttribute("data-latched","true");
    await elf.click({timeout:8000});
    await expect(coach).toHaveAttribute("data-lesson-cue","B5");
    await expect(page.getByTestId("action-pass")).toHaveCount(0);
    // No manual Resolve action after the student casts a spell.
    await stage("end");
    const newlyControlled = field.locator('[data-seat="A"] [data-scene-key][data-summoning-sick]');
    await expect(newlyControlled).toHaveCount(1);
    await expect(newlyControlled).toHaveAccessibleName(/Llanowar Elves.*Summoning sickness/);
    await expect(newlyControlled).not.toHaveAttribute("data-print-in-flight","true");
    await newlyControlled.focus();
    await expect(page.locator('[data-meridian-viewer] [data-condition="summoning-sickness"]')).toContainText("Summoning sickness");
    // Compact CI includes rules and names even when a print is unavailable.
    const viewer = page.locator("[data-meridian-viewer]");
    await expect(page.locator('[data-ability="summoning-sickness"]')).toHaveCount(0);
    await page.getByRole("button",{name:"End turn",exact:true}).focus();
    await capture("resolved");
    // Check transient coach prompts as well as final states. A normal
    // assertion at the next decision misses one-frame instructions.
    await coach.evaluate(node=>{
      const cues:string[]=[];
      const heights=new Set<number>();
      const read=()=>{
        const title=node.querySelector("h2")?.textContent ?? "";
        if(cues.at(-1)!==title)cues.push(title);
        heights.add(node.getBoundingClientRect().height);
      };
      read();
      const changes=new MutationObserver(read);
      changes.observe(node,{subtree:true,childList:true,characterData:true,attributes:true});
      Object.assign(node,{readLesson:()=>{
        changes.disconnect();
        return {cues,heights:[...heights]};
      }});
    });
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
    const submit=page.locator("[data-meridian-attack-actions], [data-meridian-block-controls]").getByTestId("submit-choice");
    const selectCombatant=(seat:string)=>field.locator('[data-seat="'+seat+'"] [data-scene-key][data-combat-choice="available"]');
    const playHand=async(name:string)=>{
      const card=hand(name);
      await card.click({timeout:8000});
      await expect(card).toHaveAttribute("data-latched","true");
      await card.click({timeout:8000});
    };
    const passButton=page.getByTestId("action-pass");
    if(players===2) {
      await expect(coach).toHaveAttribute("data-lesson-cue","C1draw",{timeout:30000});
      await expect(shell).toHaveAttribute("data-step","draw");
      await capture("second-draw");
    }
    for(const turn of [2,3]) {
      // Give the three opponents their own progress windows. A stalled
      // table must still fail even on the slow software renderer.
      if (players === 4) {
        await expect(shell).toHaveAttribute("data-active-player", "A", {timeout:150_000});
      }
      await stage("land");
      await expect(newlyControlled).toHaveCount(0);
      await capture("turn"+turn+"-land");
      await playHand("Forest");
      await expect(page.getByTestId("auto-mana-top-toggle")).toBeDisabled();
      if(turn===2){
        await stage("bear");
        await capture("bear");
        await playHand("Runeclaw Bear");
      }else{
        await stage("commander");
        await capture("commander");
        await page.getByTestId("zone-A-command").click({force:true});
        await capture("open-command");
        await page.getByRole("button",{name:"Goreclaw, Terror of Qal Sisma",exact:true}).click();
      }
      await stage("combat");
      await expect(newlyControlled).toHaveAccessibleName(turn===2 ? /Runeclaw Bear/ : /Goreclaw/);
      await expect(page.getByTestId("phase-rail").getByRole("button",{name:"Combat",exact:true})).toBeDisabled();
      await capture("turn"+turn+"-combat");
      await expect(passButton).toHaveText("Combat");
      await passButton.click();
      await stage("attack");
      await checkSlab();
      await capture("turn"+turn+"-attack");
      await expect(submit).toBeDisabled();
      await expect(page.getByRole("button",{name:/^(Attack All|No Attacks)$/i})).toHaveCount(0);
      await expect(selectCombatant("A")).toHaveCount(1);
      await expect(selectCombatant("A")).toHaveAccessibleName(turn===2?/Llanowar Elves/:/Runeclaw Bear/);
      await selectCombatant("A").click({force:true});
      await capture("turn"+turn+"-assign");
      await expect(submit).toBeDisabled();
      await field.locator('[data-seat-target="B"][data-combat-choice="available"]').click({force:true});
      await expect(submit).toHaveText("Confirm 1 attacker");
      await submit.click();
      await stage("end");
      await capture("turn"+turn+"-end");
      await passButton.click();
    }
    await stage("block");
    await capture("block");
    await expect(submit).toBeDisabled();
    await selectCombatant("A").click({force:true});
    await checkSlab();
    await capture("choose-block");
    await expect(selectCombatant("B")).toHaveAccessibleName(/Goblin Piker/);
    await selectCombatant("B").click({force:true});
    await capture("confirm-block");
    await submit.click();
    if(players===2)await expect(coach).toHaveAttribute("data-lesson-cue","C9");
    else await stage("complete");
    await expect(page.locator(".game-shell")).toHaveAttribute("data-step","combat_damage");
    await expect(newlyControlled.locator("[data-power-toughness]")).toHaveText("4/1");
    await expect(newlyControlled.locator("[data-remaining-toughness]")).toHaveText("1");
    await viewer.getByLabel("Card viewer contents").selectOption("both");
    await newlyControlled.focus();
    await expect(viewer.locator(".card-inspector-marked-damage")).toHaveText("−2 combat · B");
    await expect(viewer.locator(".inspector-print-damage")).toHaveText("2 damage");
    if(players===2){
      await capture("survived");
      await expect(coach).toHaveAttribute("data-lesson-cue","C10",{timeout:45000});
      await expect(field.locator('[data-seat="B"] [aria-label*="Hulking Bugbear"]').first()).toBeVisible();
      await expect(coach).toHaveAttribute("data-lesson-cue","C11",{timeout:45000});
      await stage("land");
      await playHand("Forest");
      await stage("inspect");
      const leader=field.locator('[data-scene-key][aria-label*="Goreclaw"]:not([data-zone-well])').first();
      await leader.hover({force:true});
      await expect(viewer.getByText("Goreclaw, Terror of Qal Sisma", {exact:true}).first()).toBeVisible();
      await stage("discount");
      await hand("Gigantic Big Bear").hover({force:true});
      await expect(coach).toHaveAttribute("data-lesson-cue","D2");
      await expect(viewer.getByText("Goreclaw, Terror of Qal Sisma",{exact:true}).first()).toBeVisible();
      await stage("haste");
      await expect(hand("Gigantic Big Bear").locator("[data-fan-face] .ms-3").first()).toHaveCount(1);
      await capture("discount");
      await playHand("Gigantic Big Bear");
      await stage("combat");
      await passButton.click();
      await stage("attack");
      await expect(selectCombatant("A")).toHaveCount(2);
      for(const name of ["Goreclaw","Gigantic Big Bear"]){
        await selectCombatant("A").and(page.getByRole("button",{name:new RegExp(name)})).click({force:true});
        await expect(submit).toBeDisabled();
      }
      await page.mouse.move(570,260);
      await expect(page.locator("canvas[data-attack-arrow-count]")).toHaveAttribute("data-attack-arrow-count","2");
      await capture("two-arrows");
      await field.locator('[data-seat-target="B"][data-combat-choice="available"]').click({force:true});
      await expect(submit).toHaveText("Confirm 2 attackers");
      await submit.click();
      for(const cue of ["D6","D7","D8"]){
        await expect(coach).toHaveAttribute("data-lesson-cue",cue,{timeout:45000});
        await capture(cue);
      }
      await stage("complete");
      await expect(page.locator(".damage-assignments")).toHaveCount(0);
      expect(commands.filter(k=>k==="assign_damage")).toHaveLength(1);
      await expect(field.locator('[data-seat-target="B"]')).toHaveAccessibleName(/24/);
      await expect(coach.getByRole("button",{name:"Next tutorial",exact:true})).toBeVisible();
    }
    await coach.getByRole("button",{name:"Continue playing"}).focus();
    await capture("complete");
    const measured=await coach.evaluate(node=>(node as HTMLElement & {
      readLesson:()=>{cues:string[]; heights:number[]}
    }).readLesson());
    expect(measured.heights).toHaveLength(1);
    expect(measured.cues[0]).toBe("Summoning sickness");
    expect(measured.cues).toContain("Turn two • Main 1");
    expect(measured.cues).toContain("Surviving damage");
    await coach.getByRole("button",{name:players===2?"Continue playing":"Return to tutorials"}).click();
    await expect(coach).toHaveCount(0);
    await expect(page.locator(".guide-light")).toHaveCount(0);
    if (players===2) await expect(page.getByTestId("hold-priority-toggle")).toBeVisible();
    else await expect(page.getByRole("link",{name:"Learn to play",exact:true})).toBeVisible();
    await capture("after");
    expect(commands.filter(k=>k.startsWith("play-land:"))).toHaveLength(players===2?4:3);
    expect(commands.filter(k=>k.startsWith("cast:"))).toHaveLength(players===2?4:3);
    expect(commands).not.toContain("concede");
  } catch(error) {
    await capture("problem");
    console.log("progress",commands,await page.locator(".live-lesson").innerText({timeout:1500}).catch(()=>"no lesson"));
    throw error;
  }
});

test.describe("touch lesson", () => {
  test.use({ hasTouch: true, reducedMotion: "reduce", viewport: { width: 568, height: 320 } });
  test("@browser-lifecycle keeps a short landscape hand playable through manual mana", async ({page}) => {
    test.setTimeout(175_000);
    const posted: string[] = [];
    page.on("request", request => {
      if (request.method() === "POST" && request.url().endsWith("/commands")) posted.push(request.postDataJSON().action_id);
    });
    await page.goto("/tabletop#/tutorials");
    await page.getByTestId("display-name").fill("Touch practice");
    await page.getByTestId("create-guest").tap();
    await page.getByRole("link", { name: "Learn to play", exact: true }).tap();
    await page.getByRole("button", { name: "Start four-player lesson" }).tap();
    const lesson = page.getByRole("complementary", { name: "Lesson" });
    const stage = (value: string) => expect(lesson).toHaveAttribute("data-guide", value, { timeout: 60_000 });
    const forest = page.locator('[data-fan-entry][aria-label^="Forest,"]').first();
    await stage("forest");
    const height = (await lesson.boundingBox())!.height;
    const hand = page.getByTestId("tabletop-hand");
    await expect(hand).toHaveAttribute("data-command-offers", "true");
    await expect(hand.locator("[data-fan-entry]")).toHaveCount(7);
    await expect(forest).toBeInViewport();
    await lesson.getByRole("button", { name: "Explain" }).tap();
    await lesson.getByRole("button", { name: "Back to the table" }).tap();
    await forest.tap({timeout:8000});
    await stage("elf");
    await page.locator('[data-fan-entry][aria-label^="Llanowar Elves,"]').first().tap({timeout:8000});
    await stage("keep");
    expect(posted).toEqual([]);
    await page.getByTestId("action-keep").tap();
    await stage("pass");
    await expect(lesson).toHaveAttribute("data-lesson-cue", "A5",{timeout:35000});
    await stage("land");
    await forest.tap({timeout:8000});
    await expect(forest).toHaveAttribute("data-latched","true");
    await forest.tap({timeout:8000});
    await stage("auto");
    const mana = page.getByTestId("auto-mana-top-toggle");
    await expect(mana).toBeInViewport({ ratio: .95 });
    await mana.tap();
    await stage("tap");
    const land = page.locator('[data-local-seat] [data-playable][data-scene-key]:not([data-zone-well])').first();
    const commands = posted.length;
    const pausedAt = Date.now();
    await page.clock.install({time: pausedAt - 60_000});
    await page.clock.pauseAt(pausedAt);
    const box = (await land.boundingBox())!;
    const tapSource = () => page.touchscreen.tap(box.x + box.width/2, box.y + box.height/2);
    await tapSource();
    await expect(page.locator('[data-meridian-sheet="viewer"]')).toHaveCount(0);
    expect(posted).toHaveLength(commands);
    await page.clock.runFor(90);
    await tapSource();
    await page.clock.resume();
    await stage("cast");
    expect(posted).toHaveLength(commands + 1);
    expect((await lesson.boundingBox())!.height).toBe(height);
  });
});
