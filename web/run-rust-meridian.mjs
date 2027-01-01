import { spawnSync } from "node:child_process";
import { readFileSync, realpathSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const require = createRequire(import.meta.url);
const env = { ...process.env, MTG_AUTO_UPDATE_CARDS: "0" };
for (const name of ["MTG_NATIVE_GAME_PACK", "MTG_CARD_DB", "NP_VERIFIED_NATIVE_APP_ADAPTER"]) {
  if (!env[name]) throw new Error("Set " + name + " to the verified local file before running the Rust browser checks.");
  env[name] = realpathSync(env[name]);
}
env.PYTHONPATH = [path.dirname(env.NP_VERIFIED_NATIVE_APP_ADAPTER), env.PYTHONPATH].filter(Boolean).join(path.delimiter);
env.MTG_PLAYWRIGHT_JSON = path.resolve("..", "local", "rust-meridian-" + process.pid + ".json");
const python = env.MTG_PYTHON_EXECUTABLE || (process.platform === "win32" ? path.resolve("../.venv/Scripts/python.exe") : "python");
const check = spawnSync(python, ["-B", "-c", `
import os
from pathlib import Path
import _np_rules_native as native
if not Path(native.__file__).samefile(os.environ["NP_VERIFIED_NATIVE_APP_ADAPTER"]):
    raise SystemExit("Wrong native module loaded")
catalog = native.NativeGameCatalog(Path(os.environ["MTG_NATIVE_GAME_PACK"]).read_bytes())
print("Rust catalog", catalog.schema_version(), catalog.card_snapshot())
`], { cwd: "..", env, stdio: "inherit" });
if (check.error) throw check.error;
if (check.status !== 0) process.exit(check.status ?? 1);

const run = spawnSync(process.execPath, [
  require.resolve("@playwright/test/cli"), "test", "tests/native-game.spec.ts", "--project=chromium",
], { env, stdio: "inherit" });
if (run.error) throw run.error;
if (run.status !== 0) process.exit(run.status ?? 1);
const { stats } = JSON.parse(readFileSync(env.MTG_PLAYWRIGHT_JSON, "utf8"));
if (stats.expected < 3 || stats.skipped || stats.flaky || stats.unexpected) {
  throw new Error("Rust browser checks incomplete: " + JSON.stringify(stats));
}
