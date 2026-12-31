"""Build in a frozen source checkout and certify the exact production output headlessly."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_contract import production_flags
from release_slots import atomic, direct, inventory, key, read, require, sha


def build(root: Path, output: Path, build_id: str, tree: str, fixture: Path, port: int) -> None:
    root = direct(root, directory=True)
    web = root / "web"
    node = shutil.which("node")
    require(node and 1024 <= port <= 65535 and port != 8000, "Use a disposable test port")
    flags = production_flags(build_id)
    environment = {k: v for k, v in os.environ.items()
                   if not k.upper().startswith(("MTG_", "VITE_", "QUORUNE_", "NULL_PRIORITY_"))}
    environment.update(flags)
    environment.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", PYTHONDONTWRITEBYTECODE="1")

    def source():
        def git(*args):
            return subprocess.check_output(["git", "-C", str(root), *args], env=environment, text=True).strip()
        require(git("rev-parse", "HEAD") == build_id and git("rev-parse", "HEAD^{tree}") == tree
                and not git("status", "--porcelain", "-uall"), "Freeze the exact clean source first")

    source()
    require(output.is_absolute() and not output.resolve().is_relative_to(root), "Use fresh external output")
    output.mkdir()
    direct(output, directory=True)
    dist = output / "dist"
    report = output / "production-results.json"
    environment.update(MTG_E2E_PRODUCTION_ROOT="1", MTG_WEB_DIST=str(dist), MTG_CARD_DB=str(direct(fixture)),
                       MTG_PYTHON_EXECUTABLE=sys.executable, MTG_PLAYWRIGHT_JSON=str(report),
                       MTG_E2E_RUNTIME_DIR=str(output / "isolated"), MTG_E2E_SERVER_PORT=str(port),
                       MTG_AUTO_UPDATE_CARDS="0", QUORUNE_ARTWORK_PROVIDER="off")

    def run(module, *args):
        subprocess.run([node, str(web / "node_modules" / module), *args], check=True, cwd=web, env=environment)

    run("typescript/bin/tsc", "-b", "--pretty", "false")
    run("vite/bin/vite.js", "build", "--outDir", str(dist))
    payload = inventory(dist)
    run("@playwright/test/cli.js", "test", "tests/meridian-lobby.spec.ts", "--grep", "@browser-production-root",
        "--project=chromium", "--workers=1", "--retries=0", "--output", str(output / "results"))
    stats = read(report)["stats"]
    require(stats["expected"] == 1 and not any(stats[k] for k in ("skipped", "unexpected", "flaky")),
            "Production browser certification missing or unsuccessful")
    require(inventory(dist) == payload, "Browser output changed during certification")
    source()
    atomic(output / "production-browser.json", {
        "environment": flags, "suite": "@browser-production-root", "passed": True,
        "distribution": key(payload), "tree": tree, "report_sha256": sha(report),
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("head")
    parser.add_argument("tree")
    parser.add_argument("output", type=Path)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    build(Path.cwd(), args.output, args.head, args.tree, args.fixture, args.port)
