import { defineConfig, searchForWorkspaceRoot, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { brotliCompressSync, constants, gzipSync } from "node:zlib";
import { fileURLToPath } from "node:url";

const apiPort = Number(process.env.MTG_E2E_SERVER_PORT ?? "8000");
const webPort = Number(process.env.MTG_E2E_WEB_PORT ?? "5173");
const designAssets = ["avatars.webp", "null-mark.svg"].map(asset =>
  fileURLToPath(new URL("../docs/design/tabletop-ui-v2/" + asset, import.meta.url)));
function sourceBuild(): string {
  try {
    const stamp = process.env.QUORUNE_BUILD_ID
      ?? readFileSync(new URL("../.quorune-build", import.meta.url), "ascii").trim();
    return /^[a-f0-9]{40}$/i.test(stamp) ? stamp.toLowerCase() : "development";
  } catch {
    return "development";
  }
}

const manaFontAssets: Plugin = {
  name: "mana-font-assets",
  enforce: "pre",
  transform(source, id) {
    if (!id.split("?")[0].replaceAll("\\", "/").endsWith("/mana-font/css/mana.min.css")) return;
    return source.replace(/@font-face\s*\{\s*font-family:\s*["']?(Mana|MPlantin)["']?;[^}]*\}/g, (_face, family) =>
      family === "Mana"
        ? '@font-face{font-family:Mana;src:url("../fonts/mana.woff2") format("woff2");font-style:normal;font-weight:normal;font-display:swap}'
        : "");
  },
};

// Fiber 9.8 constructs a deprecated Clock before Canvas.onCreated. Replace
// only that store initializer, in both optimized dev dependencies and builds.
// Remove this adapter once Fiber itself uses Timer.
const fiberTimer = {
  name: "fiber-frame-timer",
  transform(source: string, id: string) {
    if (!id.replaceAll("\\", "/").includes("/@react-three/fiber/dist/") ||
        !source.includes("clock: new THREE.Clock()")) return;
    const timer = fileURLToPath(new URL("./src/tabletop/scene/fiberTimer.ts", import.meta.url)).replaceAll("\\", "/");
    return `import { FiberTimer } from ${JSON.stringify(timer)};\n` +
      source.replace("clock: new THREE.Clock()", "clock: new FiberTimer()");
  },
};

// Precompress the files actually emitted by this build. Keep originals for
// identity clients, range requests, and exact-byte release verification.
const browserEncodings: Plugin = {
  name: "browser-encodings",
  apply: "build",
  enforce: "post",
  writeBundle(options, bundle) {
    if (!options.dir) return;
    for (const name of Object.keys(bundle)) {
      if (!/\.(?:js|mjs|css|html|json|svg|txt|xml|wasm)$/i.test(name)) continue;
      const path = join(options.dir, name);
      const bytes = readFileSync(path);
      if (bytes.length < 1024) continue;
      const br = brotliCompressSync(bytes, { params: { [constants.BROTLI_PARAM_QUALITY]: 9 } });
      const gz = gzipSync(bytes, { level: 6 });
      if (br.length < bytes.length) writeFileSync(path + ".br", br);
      if (gz.length < bytes.length) writeFileSync(path + ".gz", gz);
    }
  },
};

export default defineConfig({
  plugins: [manaFontAssets, fiberTimer, react(), browserEncodings],
  optimizeDeps: { rolldownOptions: { plugins: [fiberTimer] } },
  define: { __QUORUNE_CLIENT_BUILD__: JSON.stringify(sourceBuild()) },
  server: {
    port: webPort,
    strictPort: true,
    open: false,
    fs: {
      allow: [searchForWorkspaceRoot(fileURLToPath(new URL(".", import.meta.url))), ...designAssets,
        fileURLToPath(new URL("../server/commander-brackets.json", import.meta.url)),
        ...["ui-interactions", "ui-object-families", "ui-scalar-families", "ui-automatic-families"]
          .map(name => fileURLToPath(new URL("../platform/" + name + ".json", import.meta.url)))],
    },
    proxy: {
      "/api": {
        target: `http://127.0.0.1:${apiPort}`,
        changeOrigin: false,
        ws: true,
      },
      "/shared-deck": `http://127.0.0.1:${apiPort}`,
    },
  },
});
