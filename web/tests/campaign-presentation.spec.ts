import { expect, test, type Locator, type Page } from "@playwright/test";
import { join } from "node:path";
import { freemem } from "node:os";
import { writeFile } from "node:fs/promises";

const shots = process.env.MTG_CAMPAIGN_SHOTS;
if (process.env.MTG_PACK_GPU === "1") {
  test.use({ launchOptions: { args:["--enable-gpu","--use-gl=angle","--use-angle=d3d11"] } });
}
const rewards = (page: Page) => page.getByRole("list", { name: "Cards in this pack" });
const open = (page: Page) => page.getByRole("button", { name: "Open pack", exact: true });
const advance = (page: Page) => page.getByRole("button", { name: "Continue", exact: true });
const skip = (page: Page) => page.getByRole("button", { name: "Skip animation" });
const scene = (page: Page) => page.locator("[data-renderer]");
const art = ["#205764","#725236","#4e3e70","#243d78","#8f3b34"];

async function capture(node: Locator, name: string) {
  if (shots) await node.screenshot({ path: join(shots, name+".png") });
}

async function show(page: Page, view: "chart" | "pack" | "boss" | "entry") {
  await page.route("**/api/v1/system", route => route.fulfill({ json: { card_data: { ready: false } } }));
  await page.route("**/api/v1/cards/*/image**", route => {
    const id = Number(new URL(route.request().url()).pathname.split("/").at(-2)?.slice(-6)) % 5;
    if (id === 4) return route.fulfill({ status: 404 });
    // Keep this renderer test deterministic and independent of remote artwork.
    const title = ["Hearth Warden","Sanctuary Bell","Sunken Observatory","Amber Well"][id];
    const body = '<svg xmlns="http://www.w3.org/2000/svg" width="360" height="504">'
      + '<rect width="360" height="504" rx="19" fill="#181412"/>'
      + '<rect x="14" y="14" width="332" height="476" rx="12" fill="'+art[id]+'"/>'
      + '<rect x="24" y="28" width="312" height="43" rx="5" fill="#f8edd6"/>'
      + '<text x="39" y="57" font-family="serif" font-size="24">'+title+'</text>'
      + '<circle cx="180" cy="185" r="70" fill="#ffe694"/>'
      + '<path d="M25 261l78-110 45 44 63-75 124 134v43H25Z" fill="#182129"/>'
      + '<rect x="25" y="301" width="310" height="167" fill="#f4e5ca"/>'
      + '<text x="44" y="336" font-family="serif" font-size="21">Artifact</text></svg>';
    return route.fulfill({ contentType: "image/svg+xml", body });
  });
  await page.goto("/");
  await page.evaluate(async input => {
    const support = "/tests/support/campaign-presentation.tsx";
    (await import(support)).mount(input);
  }, view);
}

async function dimensions(page: Page) {
  return page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
}

async function profileOpening(page: Page) {
  return scene(page).evaluateHandle(shell => {
    const canvas = shell.querySelector("canvas")!;
    const profile = { ms: 0, frames: 0, width: canvas.width, height: canvas.height,
      software: canvas.dataset.softwareRasterizer === "true", pixelRatio: devicePixelRatio };
    let start=0, count=0;
    const observer = new MutationObserver(() => {
      const phase = shell.getAttribute("data-pack-view");
      if (phase === "opening") {
        start = performance.now();
        count = Number(canvas.dataset.frame);
      } else if (phase === "revealed") {
        profile.ms = Math.round(performance.now()-start);
        profile.frames = Number(canvas.dataset.frame)-count;
        observer.disconnect();
      }
    });
    observer.observe(shell,{attributeFilter:["data-pack-view"]});
    return profile;
  });
}

test("the four landmarks expose their status and retain a native keyboard target", async ({ page }) => {
  await show(page, "chart");
  await expect(scene(page)).toHaveAttribute("data-renderer","ready");
  const map = page.getByRole("region", { name: "The Ember March" });
  await expect(map.locator("[data-town]")).toHaveCount(4);
  const boss = map.getByRole("button",{ name: /Inspect boss commander/ });
  await boss.click();
  await expect(page.getByRole("dialog")).toHaveAccessibleName("Ayara, First of Locthwain");
  await page.keyboard.press("Escape");
  await expect(boss).toBeFocused();
  const archive = map.getByRole("button", { name: /Glass Archive.*Liberate/ });
  await archive.focus();
  await page.keyboard.press("Enter");
  await expect(archive).toHaveAttribute("aria-pressed","true");
  await expect(page.locator("[data-log]")).toHaveText("0 / map / archive");
  await expect(map.getByRole("button", { name: /Cinderforge.*Occupied/ })).toBeVisible();
  await expect(map.getByRole("button", { name: /Thornveil.*Protected/ })).toBeVisible();
  await capture(map,"map");
  await page.setViewportSize({ width: 360, height: 760 });
  await expect(archive).toBeInViewport();
  const [content,viewport] = await dimensions(page);
  expect(content).toBeLessThanOrEqual(viewport);
  await capture(map,"map-small");
  await map.locator("canvas").evaluate(canvas => canvas.dispatchEvent(new Event("webglcontextlost")));
  await expect(map).toHaveAttribute("data-renderer","flat");
  await map.getByRole("button", { name: /Stonebridge.*Defend/ }).click();
  await expect(page.locator("[data-log]")).toHaveText("0 / map / crossroads");
  await capture(map,"map-flat");
});

test("the ordinary wrapper opens from the keyboard and the receipt stays unchanged until Continue", async ({ page }) => {
  await show(page, "pack");
  await expect(scene(page)).toHaveAttribute("data-renderer","ready");
  await expect(rewards(page)).toHaveCount(0);
  await expect(scene(page).locator("canvas")).toHaveAttribute("data-frame",/\d+/);
  await page.waitForFunction(() => Number(document.querySelector("canvas[data-frame]")?.getAttribute("data-frame")) >= 2);
  await open(page).focus();
  const timing = await profileOpening(page);
  await page.keyboard.press("Enter");
  await expect(skip(page)).toBeVisible();
  await expect(rewards(page)).toBeVisible();
  const profile = await timing.jsonValue();
  expect(profile.ms).toBeGreaterThan(2800);
  expect(profile.ms).toBeLessThan(9000);
  expect(profile.frames).toBeGreaterThan(1);
  await expect(rewards(page).getByRole("button")).toHaveCount(5);
  await expect(rewards(page).getByText("Duplicate · +10 gold")).toBeVisible();
  await expect(rewards(page).getByText("Compatible", {exact:true})).toHaveCount(4);
  await expect(page.locator("[data-log]")).toHaveText("0 / map / crossroads");
  await expect(rewards(page).getByRole("button").first()).toBeFocused();
  await capture(scene(page),"revealed");
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  await expect(dialog).toHaveAccessibleName("Hearth Warden");
  await page.keyboard.press("ArrowRight");
  await expect(dialog).toHaveAccessibleName("Sanctuary Bell");
  await expect(dialog).toContainText("The extra copy became 10 gold");
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await advance(page).click();
  await expect(page.locator("[data-log]")).toHaveText("1 / map / crossroads");
  await expect(open(page)).toBeVisible();
  console.log("Ordinary pack", JSON.stringify(profile));
});

test("boss flight, skip, fast reveal and repeated receipts share a bounded renderer", async ({ page }) => {
  await show(page, "boss");
  await expect(scene(page)).toHaveAttribute("data-renderer","ready");
  const canvas = scene(page).locator("canvas");
  const original = await canvas.elementHandle();
  const timing = await profileOpening(page);
  await open(page).click();
  await expect(rewards(page)).toBeVisible();
  const profile = await timing.jsonValue();
  expect(profile.ms).toBeGreaterThan(5450);
  expect(profile.ms).toBeLessThan(11000);
  expect(profile.frames).toBeGreaterThan(1);
  await expect(rewards(page).getByText("Signature")).toBeVisible();
  const samples: number[][] = [];
  for (let i=0; i<7; i++) {
    await advance(page).click();
    await expect(open(page)).toBeVisible();
    if (i === 1) await page.getByLabel("Reveal speed").selectOption("fast");
    if (i === 0) {
      await open(page).focus();
      await page.keyboard.press("Enter");
      await expect(skip(page)).toBeFocused();
      await page.keyboard.press("Space");
    } else await open(page).click();
    await expect(rewards(page)).toBeVisible({ timeout: 3100 });
    await expect(page.locator("[data-log]")).toHaveText((i+1)+" / map / crossroads");
    const sample = await canvas.evaluate((node, first) => {
      if (node !== first) throw Error("A pack created a replacement context");
      const stats = (node as HTMLCanvasElement).dataset;
      if (stats.adapter) return [Number(stats.images)];
      return [Number(stats.textures),Number(stats.geometries),Number(stats.programs)];
    }, original);
    samples.push(sample);
  }
  for (let i=0; i<samples[0].length; i++) {
    expect(samples.at(-1)![i]).toBeGreaterThan(0);
    expect(samples.at(-1)![i]).toBeLessThanOrEqual(samples[2][i]+2);
  }
  console.log("Boss pack",JSON.stringify(profile),
    samples[0].length===1 ? "CPU canvas image count" : "GPU textures, geometries, programs",JSON.stringify(samples));
  await page.getByRole("button",{name:"Toggle route"}).click();
  await expect(canvas).toHaveCount(0);
  await expect.poll(() => original!.evaluate(node => (node as HTMLCanvasElement).getContext("webgl2")?.isContextLost() ?? true)).toBe(true);
});

test("a lost context or hidden tab ends only the presentation", async ({ page }) => {
  await show(page,"pack");
  await expect(scene(page)).toHaveAttribute("data-renderer","ready");
  await open(page).click();
  await page.evaluate(() => {
    Object.defineProperty(document,"hidden",{value:true,configurable:true});
    document.dispatchEvent(new Event("visibilitychange"));
    delete (document as Partial<Document>).hidden;
  });
  await expect(rewards(page)).toBeVisible();
  await expect(page.locator("[data-log]")).toHaveText("0 / map / crossroads");
  await advance(page).click();
  await open(page).click();
  await scene(page).locator("canvas").evaluate(node => {
    const gl = (node as HTMLCanvasElement).getContext("webgl2");
    const ext = gl?.getExtension("WEBGL_lose_context");
    if (ext) ext.loseContext();
    else node.dispatchEvent(new Event("webglcontextlost"));
  });
  await expect(scene(page)).toHaveAttribute("data-renderer","flat");
  await expect(rewards(page).getByRole("button")).toHaveCount(5);
  await expect(page.locator("[data-log]")).toHaveText("1 / map / crossroads");
  await page.getByRole("button",{ name:"Edit deck" }).click();
  await expect(page.locator("[data-log]")).toHaveText("1 / edit / crossroads");
});

test("pulling the seal and watching the opening again never call the receipt handlers", async ({ page }) => {
  await show(page,"pack");
  await expect(scene(page)).toHaveAttribute("data-renderer","ready");
  const box = (await open(page).boundingBox())!;
  const x=box.x+box.width/2-66, y=box.y+box.height*.36;
  await page.mouse.move(x,y);
  await page.mouse.down();
  await page.mouse.move(x+118,y,{steps:5});
  await page.mouse.up();
  await expect(skip(page)).toBeVisible();
  await page.keyboard.press("Space");
  await expect(rewards(page)).toBeVisible();
  const names = await rewards(page).locator("strong").allTextContents();
  await page.getByRole("button",{ name:"Watch again" }).click();
  await expect(skip(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(rewards(page).locator("strong")).toHaveText(names);
  await expect(page.locator("[data-log]")).toHaveText("0 / map / crossroads");
});

test("missing WebGL can still reveal and inspect all saved cards", async ({ page }) => {
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(this: HTMLCanvasElement, kind: string, props: unknown) {
      if (kind === "webgl2") return null;
      return Reflect.apply(original,this,[kind,props]);
    } as typeof original;
  });
  await show(page,"pack");
  await expect(scene(page)).toHaveAttribute("data-renderer","flat");
  await open(page).click();
  await expect(rewards(page)).toBeVisible();
  await expect(rewards(page).locator("img")).toHaveCount(4);
  const fallback = rewards(page).locator(".ember-print-fallback").last();
  expect(await fallback.evaluate(async element => {
    const src = getComputedStyle(element).backgroundImage.slice(5,-2);
    const image = new Image();
    image.src = src;
    await image.decode();
    return [image.naturalWidth,image.naturalHeight];
  })).toEqual([432,604]);
  await rewards(page).getByRole("button").last().click();
  await expect(page.getByRole("dialog")).toHaveAccessibleName("Spire of the East");
});

test("leaving mid-opening and reloading retain a sealed receipt with an immediate review option", async ({ page }) => {
  await show(page,"pack");
  await expect(scene(page)).toHaveAttribute("data-renderer","ready");
  await open(page).focus();
  await page.keyboard.press("Enter");
  await expect(skip(page)).toBeFocused();
  const toggle = page.getByRole("button",{ name:"Toggle route" });
  await toggle.focus();
  await page.keyboard.press("Enter");
  await expect(scene(page)).toHaveCount(0);
  await toggle.click();
  await expect(open(page)).toBeVisible();
  await page.getByLabel("Reveal speed").selectOption("still");
  await open(page).click();
  await expect(rewards(page)).toBeVisible();
  await expect(page.locator("[data-log]")).toHaveText("0 / map / crossroads");
  const names = await rewards(page).locator("strong").allTextContents();
  await page.reload();
  await page.evaluate(async () => {
    const module = "/tests/support/campaign-presentation.tsx";
    (await import(module)).mount("pack");
  });
  await expect(page.getByLabel("Reveal speed")).toHaveValue("still");
  await page.getByRole("button",{ name:"Show cards now" }).click();
  await expect(rewards(page).locator("strong")).toHaveText(names);
  await expect(page.locator("[data-log]")).toHaveText("0 / map / crossroads");
});

test.describe("compact touch layouts", () => {
  test.use({ viewport:{ width:360,height:780 }, hasTouch:true });
  test("motion preference permits immediate inspection with broken art and no 3D", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await show(page,"boss");
    await expect(scene(page)).toHaveAttribute("data-renderer","flat");
    await expect(page.locator("[data-pack-view] canvas")).toHaveCount(0);
    await open(page).tap();
    await expect(rewards(page)).toBeVisible({timeout:1000});
    await capture(scene(page),"mobile-pack");
    await rewards(page).getByRole("button").last().tap();
    await expect(page.getByRole("dialog")).toHaveAccessibleName("Spire of the East");
    await capture(page.getByRole("dialog"),"mobile-inspection");
    const [content,width] = await dimensions(page);
    expect(content).toBeLessThanOrEqual(width);
    await page.getByRole("button",{name:"Close",exact:true}).tap();
    await advance(page).tap();
    await expect(open(page)).toBeVisible();
  });
});

test("chapter key art loads locally", async ({ page }) => {
  await show(page,"entry");
  const image = page.getByRole("img",{name:"Emberwatch"});
  await expect(image).toBeVisible();
  await expect.poll(() => image.evaluate(node => (node as HTMLImageElement).naturalWidth)).toBeGreaterThan(500);
  await capture(image,"key-art");
});

const reel = process.env.MTG_CAMPAIGN_REEL_DIR;
// Record an ordinary public visit without synthesizing card data or sending a claim.
if (reel && !process.env.MTG_CAMPAIGN_REEL_FPS) {
  test("record the free campaign preview on the real browser clock", async ({ browser, baseURL }) => {
    test.setTimeout(180000);
    const viewport = { width:1440, height:980 };
    const context = await browser.newContext({ baseURL, viewport, recordVideo:{ dir:reel, size:viewport } });
    try {
      const page = await context.newPage();
      const began = performance.now();
      let free = freemem();
      const hold = async (ms: number) => {
        // Deliberate pauses at the ends of the two shots give the viewer time to read.
        const deadline = performance.now()+ms;
        while (performance.now()<deadline) {
          free = Math.min(free,freemem());
          if (free < 3 * 1024**3) throw Error("Capture suspended under shared memory pressure.");
          await page.waitForTimeout(Math.min(250,Math.max(1,deadline-performance.now())));
        }
      };
      const writes: string[] = [];
      page.on("request", request => {
        const path = new URL(request.url()).pathname;
        if (request.method()==="POST" && ["/api/v1/guests","/api/v1/campaign"].includes(path)) writes.push(path);
      });
      await page.goto("/#/campaign");
      const trigger = page.getByRole("button",{ name:"Preview a pack" });
      await expect(trigger).toBeVisible({timeout:45000});
      await trigger.click();
      const dialog = page.getByRole("dialog",{ name:"Pack preview" });
      const pack = dialog.locator("[data-pack-view]");
      await expect(pack).toHaveAttribute("data-renderer","ready",{timeout:32000});
      const variant = (name: string) => dialog.getByRole("button",{name,exact:true});
      // Changing the sample while the old packet is in flight must retire its timer.
      await open(page).click();
      await expect(skip(page)).toBeVisible();
      await variant("Boss").click();
      await hold(3850);
      await expect(open(page)).toBeVisible();
      await expect(rewards(page)).toHaveCount(0);
      await variant("Defense").click();
      // Let both real receipts and their original images load before shooting the two openings.
      for (const kind of ["Defense","Boss"]) {
        if (kind === "Boss") await variant(kind).click();
        await variant("Show cards now").click();
        await expect(rewards(page).getByRole("button")).toHaveCount(5);
        await page.waitForFunction(() => Array.from(
          document.querySelectorAll<HTMLImageElement>("[data-pack-view] .ember-print img")
        ).every(image=>image.complete), undefined, {timeout:12500}).catch(()=>{});
      }
      const offset = () => Math.round(performance.now()-began);
      for (const kind of ["Defense","Boss"]) {
        const start = offset();
        await variant(kind).click();
        await expect(open(page)).toBeVisible();
        await hold(1340);
        const box = await pack.boundingBox();
        const profile = await profileOpening(page);
        const play = offset();
        await open(page).click();
        await page.mouse.move(10,10);
        await hold(kind === "Boss" ? 6000 : 3450);
        await expect(rewards(page).getByRole("button")).toHaveCount(5);
        const end = offset();
        await hold(1750);
        const loaded = await rewards(page).locator("img").evaluateAll(items =>
          items.filter(image=>(image as HTMLImageElement).naturalWidth>0).length);
        await expect(pack).toHaveAttribute("data-renderer","ready");
        await expect(pack).toHaveAttribute("data-preview","true");
        console.log("Public opening",JSON.stringify({kind,start,play,end,hold:offset(),box,loaded,
          minFreeMiB:Math.floor(free/1048576),...await profile.jsonValue()}));
        expect(loaded).toBe(5);
        await pack.screenshot({path:join(reel,kind+".png")});
      }
      expect(writes).toEqual([]);
      console.log("Public recording",await page.video()!.path());
    } finally { await context.close(); }
  });
}

if (reel && process.env.MTG_CAMPAIGN_REEL_FPS) for (const boss of [false,true]) {
  test("record the public campaign " + (boss ? "boss" : "defense") + " preview", async ({ page }) => {
    test.setTimeout(600_000);
    const fps = Number(process.env.MTG_CAMPAIGN_REEL_FPS ?? "50");
    if (!Number.isInteger(fps) || fps < 12 || fps > 60) throw Error("Choose 12–60 fixed samples per second");
    const label = boss ? "boss" : "defense";
    const writes: string[] = [];
    page.on("request", request => {
      const path = new URL(request.url()).pathname;
      if (request.method() === "POST" && ["/api/v1/guests","/api/v1/campaign"].includes(path)) writes.push(path);
    });
    await page.setViewportSize({ width:1440, height:980 });
    const start = new Date("2026-01-01T00:00:00Z");
    await page.clock.install({time:start});
    await page.goto("/#/campaign");
    const trigger = page.getByRole("button",{name:"Preview a pack"});
    await expect(trigger).toBeVisible({ timeout:45000 });
    await trigger.click();
    const outer = page.getByRole("dialog",{name:"Pack preview"});
    const pack = outer.locator("[data-pack-view]");
    await expect(pack).toHaveAttribute("data-renderer","ready",{timeout:32000});
    const defense = outer.getByRole("button",{name:"Defense",exact:true});
    const siege = outer.getByRole("button",{name:"Boss",exact:true});
    await siege.click();
    await expect(siege).toHaveAttribute("aria-pressed","true");
    if (boss) await defense.click();
    await page.waitForLoadState("networkidle",{timeout:16000}).catch(() => {});
    await page.clock.pauseAt(new Date(+start+180_000));
    const target = boss ? siege : defense;
    await target.focus();
    await page.keyboard.press("Enter");
    await expect(target).toHaveAttribute("aria-pressed","true");
    await page.clock.runFor(40);
    const rect = await pack.boundingBox();
    if (!rect) throw Error("The public preview did not mount");
    const width = 16 * Math.ceil(Math.max(rect.width/16,rect.height/9));
    const height = 9 * width / 16;
    const clip = { width, height, x:Math.floor(rect.x+(rect.width-width)/2),y:Math.floor(rect.y+(rect.height-height)/2) };
    const action = outer.getByRole("button",{name:"Open pack"});
    const point = await action.boundingBox();
    if (!point) throw Error("No opening action");
    const cx = point.x+point.width/2, cy = point.y+point.height*.46;
    const lead = Math.round(1.1*fps);
    const frames = lead + Math.round(((boss ? 6.2 : 3.65)+1.37)*fps);
    const samples: { index:number; at:number; tick:number; draw:number; state:string }[] = [];
    const canvas = pack.locator("canvas");
    const adapter = await canvas.evaluate(node => {
      const gl=(node as HTMLCanvasElement).getContext("webgl2");
      const info=gl?.getExtension("WEBGL_debug_renderer_info");
      return gl?.getParameter(info?.UNMASKED_RENDERER_WEBGL ?? gl.RENDERER) ?? (node as HTMLCanvasElement).dataset.adapter;
    });
    console.log("Sampling",label,"at",fps,"fps",adapter);
    let last=0;
    let free = freemem();
    for (let i=0; i<frames; i++) {
      free = Math.min(free,freemem());
      if (free < 3 * 1024**3) throw Error("Capture suspended under shared memory pressure.");
      if (i <= lead) await page.mouse.move(cx+Math.sin(i/lead*Math.PI*1.97)*71,cy);
      if (i === lead) await page.mouse.click(cx,cy);
      const time = Math.round(1000*(i+1)/fps);
      await page.clock.fastForward(time-last);
      last = time;
      const sample = await page.evaluate(() => {
        const section = document.querySelector<HTMLElement>("[data-pack-view]")!;
        const stage = section.querySelector("canvas")!;
        return {tick:performance.now(),draw:Number(stage.dataset.frame),state:section.dataset.packView!};
      });
      samples.push({ index:i, at:time, ...sample });
      await page.screenshot({path:join(reel,label+"-"+String(i).padStart(4,"0")+".jpg"),
        type:"jpeg", quality:97, clip});
      if (i%100===99) console.log("Sampled",label,i+1,"of",frames);
    }
    await writeFile(join(reel,label+"-timing.json"),JSON.stringify({fps,adapter,samples}));
    const moving = samples.filter(row=>row.state==="opening");
    expect(new Set(moving.map(row=>row.draw)).size).toBe(moving.length);
    expect(moving.length).toBeGreaterThan((boss ? 6 : 3.45)*fps);
    await expect(rewards(page).getByRole("button")).toHaveCount(5);
    const loaded = await rewards(page).locator("img").evaluateAll(images =>
      images.filter(image => (image as HTMLImageElement).naturalWidth > 0).length);
    console.log(label,frames,"frames at",fps,"fps",width,height,"prints loaded",loaded,
      "min free MiB",Math.floor(free / 1048576));
    await expect(pack).toHaveAttribute("data-renderer","ready");
    await expect(pack).toHaveAttribute("data-preview","true");
    await expect(pack).toContainText("Your collection stays unchanged");
    expect(writes).toEqual([]);
  });
}

// Pause the scene clock for visual review only. Timing and renderer accounting use ordinary playback above.
if (shots) for (const view of ["pack","boss"] as const) {
  test("review motion frames for " + view, async ({ page }) => {
    const at = new Date("2026-01-01T00:00:00Z");
    await page.clock.install({ time: at });
    await show(page,view);
    await expect(scene(page)).toHaveAttribute("data-renderer","ready");
    await page.clock.pauseAt(new Date(+at + 120_000));
    await page.clock.fastForward(1000);
    await open(page).focus();
    const snap = async (name: string) => page.screenshot({ path: join(shots,view+"-"+name+".png"),
      clip:(await scene(page).boundingBox())! });
    await snap("sealed");
    await page.keyboard.press("Enter");
    await expect(skip(page)).toBeVisible();
    let previous = 0;
    for (const [part, label] of [[.125,"seal"],[.255,"tear"],[.37,"peel"],[.53,"flight"],
      [.657,"featured"],[.785,"fan"],[.955,"table"]] as const) {
      const t = Math.round(part * (view === "boss" ? 6200 : 3650));
      await page.clock.fastForward(t-previous);
      await page.clock.runFor(30);
      previous = t + 30;
      await snap(label);
    }
    await page.clock.fastForward(1000);
    await expect(rewards(page)).toBeVisible();
  });
}
