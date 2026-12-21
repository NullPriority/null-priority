// Run from web with node render-table-previews.mjs. No server or player data needed.
import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { createServer } from "vite";

const entry = `
  import { createElement } from "react";
  import { createRoot } from "react-dom/client";
  import BoardCanvas from "/src/tabletop/scene/BoardCanvas";
  import { worldIds } from "/src/tabletop/scene/worlds";
  window.maps = [...worldIds, "quiet"];
  const name = location.search.slice(1);
  const noop = () => {};
  if (name !== "index") createRoot(document.querySelector("main")).render(createElement(BoardCanvas, {
    world: name === "quiet" ? undefined : name,
    size: { width: 960, height: 600 }, perspective: true,
    layout: { guides: [], seats: [], cards: [], lanes: [] },
    sleeves: new Map(), arrivals: [], arrivalStyle: "neutral", ready: () => window.painted = true,
    inspect: noop, activate: noop, unavailable: noop, onArtworkFallbacks: noop,
  }));
`;
const server = await createServer({
  configFile: false, cacheDir: "node_modules/.vite-previews", optimizeDeps: { include: ["react", "react-dom/client", "three", "@react-three/fiber"] }, server: { host: "127.0.0.1", port: 0, hmr: false },
  plugins: [{
    name: "empty-table", resolveId: id => id === "/empty.jsx" ? id : null,
    load: id => id === "/empty.jsx" ? entry : null,
  }],
  esbuild: { jsx: "automatic" },
});
await server.listen();
const browser = await chromium.launch({ args: ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"] });
try {
  const page = await browser.newPage({ viewport: { width: 960, height: 600 } });
  page.on("pageerror", e => console.error(e.stack));
  await page.route("**/render?*", route => route.fulfill({ contentType: "text/html", body:
    '<style>body{margin:0}main{height:600px}</style><main></main><script type="module" src="/empty.jsx"></script>' }));
  const url = server.resolvedUrls.local[0] + "render?";
  await page.goto(url + "index");
  await page.waitForFunction(() => window.maps);
  await mkdir("public/assets/table-previews", { recursive: true });
  for (const id of await page.evaluate(() => window.maps)) {
    await page.goto(url + id);
    await page.waitForFunction(() => window.painted);
    const png = await page.screenshot();
    const data = await page.evaluate(async bytes => {
      const image = new Image();
      image.src = "data:image/png;base64," + bytes;
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = 320;
      canvas.height = 200;
      const ctx = canvas.getContext("2d");
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL("image/webp", .87).split(",")[1];
    }, png.toString("base64"));
    await writeFile("public/assets/table-previews/" + id + ".webp", Buffer.from(data, "base64"));
    console.log(id);
  }
} finally {
  await browser.close();
  await server.close();
}
