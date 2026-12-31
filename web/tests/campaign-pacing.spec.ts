import { expect, test, type Page } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";

const folder = process.env.MTG_PACK_BENCH;
const native = process.env.MTG_PACK_GPU === "1";
if (native) test.use({ launchOptions: { args: ["--enable-gpu","--use-gl=angle","--use-angle=d3d11"] } });

function statistics(gaps: number[]) {
  const sorted = [...gaps].sort((a,b) => a-b);
  const q = (p:number) => +(sorted[Math.max(0,Math.ceil(p*sorted.length)-1)]??0).toFixed(2);
  return { samples:sorted.length,p50:q(.5),p95:q(.95),p99:q(.99),max:q(1),
    over34:sorted.filter(time=>time>34).length,over50:sorted.filter(time=>time>50).length,
    over100:sorted.filter(time=>time>100).length };
}

async function measure(page: Page) {
  return page.evaluateHandle(() => {
    const marks: { time:number; event:string }[] = [];
    const frames: { now:number; raf:number; draw:number; calls:number }[] = [];
    const construction: { start:number; duration:number; kind:string }[] = [];
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(this:HTMLCanvasElement, type:string,...params:unknown[]) {
      const start = performance.now();
      const result = Reflect.apply(original,this,[type,...params]);
      const duration = performance.now()-start;
      if (duration>=5 || type==="webgl2") construction.push({start,duration,kind:type});
      return result;
    } as typeof original;
    const tasks: { start:number; duration:number }[] = [];
    const scripts: { start:number; duration:number; name:string; file:string }[] = [];
    const blocks = new PerformanceObserver(entries => {
      for (const timing of entries.getEntries() as PerformanceLongAnimationFrameTiming[]) {
        for (const script of timing.scripts) if (script.duration >= 10) {
          scripts.push({ start:script.startTime,duration:script.duration,name:script.sourceFunctionName,
            file:script.sourceURL.split("?")[0].split("/").at(-1) ?? "" });
        }
      }
    });
    if (PerformanceObserver.supportedEntryTypes.includes("long-animation-frame")) {
      blocks.observe({type:"long-animation-frame"});
    }
    const add = (event:string) => marks.push({time:performance.now(),event});
    const long = new PerformanceObserver(entries => {
      for (const entry of entries.getEntries()) tasks.push({start:entry.startTime,duration:entry.duration});
    });
    if (PerformanceObserver.supportedEntryTypes.includes("longtask")) long.observe({type:"longtask"});
    let container: HTMLElement | null = null;
    let canvas: HTMLCanvasElement | null = null;
    const state = new MutationObserver(changes => {
      for (const change of changes) {
        const field = change.attributeName!;
        add(field + "=" + container?.getAttribute(field));
      }
    });
    function click(event: MouseEvent) {
      const button = (event.target as Element).closest("button");
      if (!button) return;
      add(button.classList.contains("ember-open") ? "Open pack" : (button.textContent || "").trim());
    }
    document.addEventListener("click",click,true);
    let id = 0;
    const tick = (raf:number) => {
      if (!container) {
        container = document.querySelector<HTMLElement>("[data-pack-view]");
        if (container) {
          add("mounted");
          state.observe(container,{attributeFilter:["data-pack-view","data-renderer","data-playback"]});
        }
      }
      if (container && !canvas?.isConnected) canvas = container.querySelector("canvas");
      frames.push({ now:performance.now(),raf,draw:Number(canvas?.dataset.frame ?? 0),
        calls:Number(canvas?.dataset.calls ?? 0) });
      id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(id);
      document.removeEventListener("click",click,true);
      state.disconnect();
      HTMLCanvasElement.prototype.getContext = original;
      long.disconnect();
      blocks.disconnect();
      const gl = canvas?.getContext("webgl2");
      const info = gl?.getExtension("WEBGL_debug_renderer_info");
      return { marks,frames,tasks,scripts,construction,pipeline:gl ? "webgl2" : "canvas2d",
        renderer:gl?.getParameter(info?.UNMASKED_RENDERER_WEBGL ?? gl.RENDERER) ?? canvas?.dataset.adapter,
        antialias:gl?.getContextAttributes()?.antialias,
        size:[canvas?.width,canvas?.height], view:[window.innerWidth,window.innerHeight], pixelRatio:devicePixelRatio,
        resources:(performance.getEntriesByType("resource") as PerformanceResourceTiming[])
          .filter(r=>r.startTime>marks[0].time && r.startTime<marks[0].time+4000)
          .map(r=>({path:new URL(r.name).pathname.split("/").at(-1),start:r.startTime,duration:r.duration,bytes:r.encodedBodySize})),
        art:Array.from(document.querySelectorAll<HTMLImageElement>("[data-pack-view] .ember-print img"))
          .filter(image=>image.complete && image.naturalWidth>0).length };
    };
  });
}

test("measure actual campaign preview frame delivery without capture or clock control", async ({ page,browser }) => {
  test.skip(!folder, "Opt-in real catalog benchmark");
  test.setTimeout(180000);
  const posts:string[]=[];
  page.on("request", req => {
    if (req.method()==="POST" && /\/api\/v1\/(campaign|guests)$/.test(req.url())) posts.push(req.url());
  });
  const width = Number(process.env.MTG_PACK_WIDTH || 1440);
  await page.addInitScript(() => performance.setResourceTimingBufferSize(4000));
  await page.setViewportSize({width,height:width>1000 ? 980 : 844});
  await page.goto("/#/campaign");
  const preview = page.getByRole("button",{name:"Preview a pack"});
  await expect(preview).toBeVisible({timeout:60000});
  const stats = await measure(page);
  await preview.click();
  const dialog = page.getByRole("dialog",{name:"Pack preview"});
  const buttons = (name:string) => dialog.getByRole("button",{name,exact:true});
  const pack = dialog.locator("[data-pack-view]");
  const runs = ["defense-cold","defense-warm","boss-switch","boss-warm"];
  for (const name of runs) {
    if (name === "boss-switch") await buttons("Boss").click();
    await buttons(name.endsWith("warm") ? "Watch again" : "Open pack").click();
    await expect(pack).toHaveAttribute("data-pack-view","revealed");
    await expect(pack).toHaveAttribute("data-renderer","ready");
    await expect(pack.getByRole("listitem")).toHaveCount(5);
    await page.evaluate(() => new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
  }
  const data = await stats.evaluate(read=>read());
  const marks = (key:string) => data.marks.filter(m=>m.event===key).map(m=>m.time);
  const open = data.marks.filter(m=>["Open pack","Watch again"].includes(m.event)).map(m=>m.time);
  const overview = marks("data-pack-view=revealed");
  expect(open.length).toBe(4);
  expect(overview.length).toBe(4);
  const start = data.marks[0].time;
  const firstDraw = data.frames.find(f=>f.draw>0)?.now;
  const rows = open.map((click,i)=>{
    const end = overview[i];
    const playing = marks("data-playback=playing").find(t=>t>=click && t<end) ?? click;
    const frames = data.frames.filter(f=>f.now>=click && f.now<end);
    const draws = frames.filter((f,j) => f.draw>0 && f.draw!==(j ? frames[j-1].draw :
      data.frames.filter(prev=>prev.now<click).at(-1)?.draw ?? 0));
    const delivery = (seq:typeof frames) => {
      const stamps = [click,...seq.map(f=>f.now),end];
      return statistics(stamps.slice(1).map((v,j)=>v-stamps[j]));
    };
    const active = frames.filter(frame=>frame.now>=playing);
    const activeGaps = active.slice(1).map((f,j)=>f.now-active[j].now);
    return {run:runs[i],ms:Math.round(end-click),armedMs:Math.round(playing-click),
      raf:delivery(frames),scene:delivery(draws),playing:statistics(activeGaps),
      drawFps:+(draws.length*1000/(end-click)).toFixed(1),
      toFirstDraw:draws.length ? Math.round(draws[0].now-click) : null,
      longTasks:data.tasks.filter(t=>t.start<end && t.start+t.duration>click).map(t=>[Math.round(t.start-click),t.duration])};
  });
  const report = {browser:browser.version(),renderer:data.renderer,pipeline:data.pipeline,antialias:data.antialias,view:data.view,
    buffer:data.size,prints:data.art,firstDrawMs:firstDraw != null ? Math.round(firstDraw-start) : null,
    firstOpenMs:Math.round(open[0]-start),posts:posts.length,rows};
  console.log("PACK PROFILE",JSON.stringify(report));
  await mkdir(folder!,{recursive:true});
  await writeFile(join(folder!,"pacing.json"),JSON.stringify({report,data})+"\n");
  expect(posts).toHaveLength(0);
  expect(data.renderer).toBeTruthy();
});
