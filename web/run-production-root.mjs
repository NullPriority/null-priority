import { spawnSync } from "node:child_process";
import { readFileSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";

const require = createRequire(import.meta.url);
const report = path.resolve("..", "local", "playwright-production-root.json");
const runtime = process.env.MTG_E2E_RUNTIME_DIR ?? `../local/playwright-${process.pid}`;
rmSync(report, { force: true });

const result = spawnSync(process.execPath, [
  require.resolve("@playwright/test/cli"),
  "test",
  "--project=chromium",
  "--grep", "@browser-production-root\\b",
], {
  stdio: "inherit",
  env: {
    ...process.env,
    MTG_E2E_PRODUCTION_ROOT: "1",
    MTG_E2E_RUNTIME_DIR: `${runtime}-production-root`,
    MTG_PLAYWRIGHT_JSON: report,
    MTG_AUTO_UPDATE_CARDS: "0",
    MTG_WEB_DIST: path.resolve("dist"),
  },
});

if (result.error) throw result.error;
if (result.status !== 0) process.exit(result.status ?? 1);

function testsIn(suites) {
  return suites.flatMap(suite => [
    ...suite.specs.flatMap(spec => spec.tests),
    ...testsIn(suite.suites ?? []),
  ]);
}

// Playwright considers skips and expected failures successful runs.
const { suites } = JSON.parse(readFileSync(report, "utf8"));
const tests = testsIn(suites);
const [journey] = tests;
if (tests.length !== 1 || journey.expectedStatus !== "passed"
    || journey.results.length !== 1 || journey.results[0].status !== "passed") {
  throw new Error("Production-root certification requires exactly one passing Chromium test.");
}
