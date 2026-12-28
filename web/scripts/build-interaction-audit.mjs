// Run from web with an output path and the JSON produced by scripts/ui_interactions.py --json.
import { build } from "vite";
import { localMusic, inlineTakes } from "./build-motion-review.mjs";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import react from "@vitejs/plugin-react";
import { readFile, readdir, writeFile } from "node:fs/promises";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const [destination, report] = process.argv.slice(2);
if (!destination || !report) throw Error("Expected output HTML and UI interaction report JSON paths");
const root = fileURLToPath(new URL("../", import.meta.url));
const source = JSON.parse(await readFile(report, "utf8"));
async function optionalInput(name) {
  return readFile(path.resolve(root, "../local/interaction-audit", name), "utf8").then(JSON.parse).catch(error => {
    if (error.code === "ENOENT") return {};
    throw error;
  });
}
const native = await optionalInput("auditNative.json");
const tables = await optionalInput("contexts.json");
if (native.roles) native.roles.title = "Keep one of each permanent type";
if (native["foreign-roles"]) native["foreign-roles"].title = "Choose permanents another player keeps";
const screenshots = await optionalInput("screenshots.json");
const withArt = process.argv.includes("--with-art");
const art = withArt ? await optionalInput("art.json") : {};
const index = withArt ? (await optionalInput("art-index.json")).cards : {};
const adjacentImages = new Set();
const faces = {};
const tokenPrints = {};
const output = path.dirname(path.resolve(destination));
if (withArt) {
  if (!Object.keys(art).length || !index) throw Error("Expected the verified offline artwork export");
  const repo = path.dirname(root);
  const relative = path.relative(repo, output);
  if (!path.isAbsolute(relative) && !relative.startsWith(".." + path.sep)) {
    execFileSync("git", ["check-ignore", "-q", "--", path.join(relative, "card-art/cache.js")], {cwd:repo});
  }
}
for (const [key, url] of Object.entries(art)) {
  if (!/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}\/[0-9]+$/.test(key)) throw Error("Invalid printing / face identifier");
  if (typeof url !== "string") throw Error("Invalid image map value");
  if (url !== "./card-art/" + key.replace("/", "-") + ".webp") throw Error("Card image does not match its printing and face");
  const bytes = await readFile(path.join(output, url));
  if (bytes.toString("ascii",0,4) !== "RIFF" || bytes.toString("ascii",8,12) !== "WEBP" ||
      bytes.readUInt32LE(4) !== bytes.length - 8) throw Error("Invalid image for " + key);
  const evidence = index[key];
  if (!evidence || key !== evidence.scryfall_id + "/" + evidence.face ||
      createHash("sha256").update(bytes).digest("hex") !== evidence.sha256) {
    throw Error("Unverified offline print face " + key);
  }
  faces[key] = bytes.toString("base64");
  const card = tables.cards?.[evidence.name];
  if (card && /\bToken\b/.test(card.t) && card.printing?.scryfall_id === evidence.scryfall_id &&
      card.cid === evidence.oracle_id?.slice(0, 8)) {
    tokenPrints[key] = { cid: card.cid, name: card.n };
  }
}
// file:// images taint WebGL textures. Keep a content-addressed local cache
// beside the runtime images, outside the HTML, Git and application builds.
let cacheScript = "";
let cacheSource = "";
if (Object.keys(faces).length) {
  const contents = "window.__auditFaces=Object.freeze(" + JSON.stringify(faces) + ");";
  const digest = createHash("sha256").update(contents).digest("hex");
  const name = "card-art/cache-" + digest + ".js";
  const dest = path.join(output, name);
  try { await writeFile(dest, contents, {flag:"wx"}); }
  catch (error) {
    if (error.code !== "EEXIST" || await readFile(dest,"utf8") !== contents) throw error;
  }
  cacheSource = "file://*" + pathToFileURL(dest).pathname.replaceAll("'", "%27").replaceAll(";", "%3B");
  cacheScript = '<script src="' + name + '"></script>';
  console.log(Object.keys(faces).length, "offline print faces", name);
}
const descriptions = Object.fromEntries(Object.entries(native).map(([slug, { viewer }]) => {
  const { kind, ctx, legal_actions } = viewer.decision;
  const controls = legal_actions.flatMap(action => action.form?.fields?.map(field => field.control) ?? []);
  return ["scene/" + slug, [kind, ctx.operation, ctx.prompt, ...new Set(controls)].filter(Boolean).join(" · ")];
}));
for (const pictures of Object.values(screenshots)) {
  for (const url of Object.values(pictures)) {
    if (!/^captures\/[a-z0-9_-]+\.(webp|png|jpg)$/i.test(url)) throw Error("Invalid offline screenshot path");
    adjacentImages.add(url);
  }
}
const shapes = Object.create(null);
const numeric = raw => /^\d+$/.test(raw) ? Number(raw) : undefined;
for (const [id, row] of Object.entries(source.signatures)) {
  const variants = row.structure.variants.flatMap(({ site, model, facets = {}, candidate_fields = [] }) =>
    candidate_fields.map(({name, control}) => {
      const raw = facets.legal_values ?? "";
      // Only literal string tuples are safe to display as concrete options.
      const values = /^\((?:'[\w -]+',?\s*)+\)$/.test(raw) ? [...raw.matchAll(/'([^']+)'/g)].map(m => m[1]) : undefined;
      return { name, control, site, model, values, zone: facets.zones?.match(/^\('([\w ]+)',\)$/)?.[1],
        min: numeric(facets.minimum), max: numeric(facets.maximum),
        optional: facets.optional === "True" ? true : facets.optional === "False" ? false : undefined };
    }));
  if (variants.length) shapes[id] = variants;
}
// Seat portraits use a runtime URL template. Resolve the same local art for file://.
const folder = path.join(root, "public/assets/figures");
const portraits = {};
for (const name of await readdir(folder)) {
  if (!name.endsWith(".webp")) continue;
  const bytes = await readFile(path.join(folder, name));
  portraits[name.slice(0, -5)] = "url(data:image/webp;base64," + bytes.toString("base64") + ")";
}
// This helper is injected into the offline bundle only. Missing, hidden,
// generated and unknown cards retain the production no-art presentation.
function auditImage(card, printing, face) {
  if (!card.n || card.n === "?" || card.fd || card.hidden || card.placeholder ||
      !card.cid || /^0+$/.test(String(card.cid).replaceAll("-", "")) || !Number.isSafeInteger(face) || face < 0 ||
      typeof printing.scryfall_id !== "string") return undefined;
  const key = printing.scryfall_id.toLowerCase() + "/" + face;
  if (!__AUDIT_ART__[key]) return undefined;
  // A roster token can have its own verified print. A generated token
  // cannot borrow its creator's printing or look up an image by name.
  if (card.tok) {
    const token = __AUDIT_TOKENS__[key];
    if (!token || token.cid !== card.cid || token.name !== card.n) return undefined;
  }
  const data = window.parent.__auditFaces?.[key];
  if (!data) return undefined;
  if (!auditImageCache.has(key)) {
    const bytes = Uint8Array.from(atob(data), character => character.charCodeAt(0));
    auditImageCache.set(key, URL.createObjectURL(new Blob([bytes], { type: "image/webp" })));
  }
  return auditImageCache.get(key);
}
const inlinePortraits = {
  name: "inline-audit-portraits", enforce: "pre",
  transform(source, id) {
    if (id.endsWith("/scene/terrainPigment.ts")) {
      const constructor = 'new Worker(new URL("./environment.worker.ts", import.meta.url), {type: "module"})';
      if (!source.includes(constructor)) throw Error("Review the offline terrain worker");
      return 'import SurfaceWorker from "./environment.worker.ts?worker&inline";\n' +
        source.replace(constructor, "new SurfaceWorker()");
    }
    // Keep the production labels and card identities, but use the normal
    // no-art state instead of creating an unavailable server image URL.
    if (id.endsWith("/cardSurface/cardSurfaceArtwork.ts")) {
      const template = "return `/api/v1/cards/${cid}/image?${query}`;";
      if (!source.includes(template)) throw Error("Review offline card art handling");
      return "const auditImageCache = new Map();\n" + auditImage.toString() + "\n" +
        source.replace(template, "return auditImage(card, printing, face);");
    }
    if (!id.endsWith("/meridianFrameSeat.tsx")) return;
    const template = "`url(/assets/figures/${model}.webp)`";
    if (!source.includes(template)) throw Error("Review the offline portrait mapping");
    return source.replace(template, "(" + JSON.stringify(portraits) + ")[model]");
  },
};
const animations = process.argv.includes("--animations");
const music = animations ? await localMusic(root, output) : {};
if (animations) {
  cacheSource += " " + Object.values(music).map(url => "file://*" + new URL(url).pathname.replaceAll("'", "%27").replaceAll(";", "%3B")).join(" ");
}
const result = await build({
  root, configFile: false, envDir: false, plugins: [inlinePortraits, ...(animations ? [inlineTakes(root)] : []), react()], base: "./",
  define: {
    __QUORUNE_CLIENT_BUILD__: JSON.stringify("offline-interaction-review"),
    __NP_ANIMATION_REVIEW__: JSON.stringify(animations),
    __NP_LOCAL_MUSIC__: JSON.stringify(music),
    __AUDIT_ART__: JSON.stringify(art), __AUDIT_TOKENS__: JSON.stringify(tokenPrints),
    __AUDIT_TABLES__: JSON.stringify(tables), __AUDIT_NATIVE__: JSON.stringify(native), __AUDIT_SHAPES__: JSON.stringify(shapes),
    __AUDIT_SCREENSHOTS__: JSON.stringify(screenshots), __AUDIT_DESCRIPTIONS__: JSON.stringify(descriptions),
    "process.env.NODE_ENV": JSON.stringify("production"), "import.meta.url": JSON.stringify("file:///offline/preview.html"),
  },
  build: { write: false, copyPublicDir: false, cssCodeSplit: false, assetsInlineLimit: () => true,
    lib: { entry: path.join(root, animations ? "src/tabletop/dev/animationReviewEntry.tsx" : "src/tabletop/dev/interactionAuditEntry.tsx"), name: "InteractionAudit", formats: ["iife"] },
  },
});
const files = (Array.isArray(result) ? result : [result]).flatMap(r => r.output);
const chunks = files.filter(f => f.type === "chunk");
if (chunks.length !== 1) throw Error("The offline explorer requires one script");
const script = chunks[0].code.replace(/<\/script/gi, "<\\/script");
let css = files.filter(f => f.fileName.endsWith(".css")).map(f => f.source).join("\n");
for (const match of [...css.matchAll(/url\(\s*["']?(?:\.\/|\/)(assets\/[\w./-]+\.(webp|png|svg))["']?\s*\)/g)]) {
  const asset = await readFile(path.join(root, "public", match[1]));
  css = css.replace(match[0], "url(data:image/" + (match[2] === "svg" ? "svg+xml" : match[2]) + ";base64," + asset.toString("base64") + ")");
}
// Local file origins do not reliably isolate adjacent files. Permit only the
// exact, validated file paths next to this build, including in its srcdoc.
const imageSources = [...adjacentImages].map(relative => {
  const url = pathToFileURL(path.resolve(path.dirname(destination), relative));
  return "file://*" + url.pathname.replaceAll("'", "%27").replaceAll(";", "%3B");
}).join(" ");
const html = [
  '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
  '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\' ' + cacheSource + '; style-src \'unsafe-inline\'; img-src data: blob: ' + imageSources + '; font-src data:; frame-src \'self\' about:; worker-src blob: data:; media-src data: blob:; connect-src data:; base-uri \'none\'; form-action \'none\'">',
  '<title>' + (animations ? 'Animation studio' : 'Interaction explorer') + ' · Null Priority</title><style>',css,'</style><body><div id="root"></div>',
  cacheScript, '<script id="audit-bundle">',script,'</script></body></html>',
].join("");
await writeFile(destination, html);
console.log("Offline explorer", destination, Buffer.byteLength(html), "bytes,", Object.keys(shapes).length, "field mappings");
