import { createHash } from "node:crypto";
import { mkdir, readFile, readdir, writeFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";
import path from "node:path";

// One local file per environment. The review loads just the chosen recording.
// Exclude these rebuildable local caches from the application distribution.
export async function localMusic(web, output) {
  const folder = path.join(output, "sound");
  const recordings = path.join(web, "src/tabletop/audio/recordings");
  await mkdir(folder, { recursive: true });
  const files = {};
  for (const entry of await readdir(recordings)) {
    if (!/^[a-z]+\.json$/.test(entry)) continue;
    const meta = JSON.parse(await readFile(path.join(recordings, entry), "utf8"));
    if (entry !== meta.world+".json" || !/^[a-f0-9]{16}$/.test(meta.release)
      || !Array.isArray(meta.parts) || meta.parts.length > 48) throw Error("Unexpected recording descriptor");
    const key = meta.world + "/" + meta.release;
    const parts = [];
    for (let n = 0; n < meta.parts.length; n++) {
      const bytes = await readFile(path.join(web, "public/assets/score", key, n+".mp3"));
      if (!bytes.length || bytes.length > 1200000) throw Error("Invalid music segment");
      parts.push(bytes.toString("base64"));
    }
    const content = "window.__tableTracks.set(" + JSON.stringify(key) + "," + JSON.stringify(parts) + ");";
    const hash = createHash("sha256").update(content).digest("hex");
    const file = path.join(folder, meta.world + "-" + hash.slice(0,16) + ".js");
    try { await writeFile(file, content, { flag:"wx" }); }
    catch (e) {
      if (e.code !== "EEXIST" || createHash("sha256").update(await readFile(file)).digest("hex") !== hash) throw e;
    }
    files[key] = pathToFileURL(file).href;
  }
  return files;
}

export function inlineTakes(web) {
  return {
    name:"local-foley",
    enforce:"pre",
    async transform(text, id) {
      if (id.endsWith("/audio/fetchAudioBytes.ts")) {
        const source = "const response = await fetch(url, init);";
        if (!text.includes(source)) throw Error("Review audio transport changed");
        return 'import { fromReviewCache } from "../dev/animationSound";\n' +
          text.replace(source, "const cached = await fromReviewCache(url, init); if (cached) return cached; " + source);
      }
      if (!/\/audio\/(takeBank|mapFoley)\.ts$/.test(id)) return;
      for (const match of [...text.matchAll(/new URL\("\.\/([a-z-]+\.wav)",\s*import\.meta\.url\)/g)]) {
        const bytes = await readFile(path.join(web, "src/tabletop/audio", match[1]));
        text=text.replace(match[0], "new URL(" + JSON.stringify("data:audio/wav;base64,"+bytes.toString("base64")) + ")");
      }
      return text;
    }
  };
}
