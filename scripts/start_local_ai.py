"""Serve the built tabletop on loopback with private demo data and no model providers."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]


def configure(db: Path, port: int, client: Path = ROOT / "web/dist") -> None:
    if not db.is_file():
        raise SystemExit("Pass --db pointing to your installed Commander card database.")
    if not (client / "index.html").is_file():
        raise SystemExit("Build the client with npm --prefix web run build before starting the demo.")
    data = ROOT / "local" / f"commander-ai-{port}"
    home = data / "no-provider"
    show_campaign = os.environ.get("MTG_SHOW_CAMPAIGN") == "1"
    home.mkdir(parents=True, exist_ok=True)
    # This local installation deliberately has no global pilot instructions or pairing.
    # Never change the user's signed-in provider home or pin.
    for key in tuple(os.environ):
        if key.startswith(("QUORUNE_CODEX_", "MTG_", "QUORUNE_ARTWORK_")):
            del os.environ[key]
    os.environ.update(
        CODEX_HOME=str(home), QUORUNE_ARTWORK_PROVIDER="off",
        MTG_SHOW_CAMPAIGN="1" if show_campaign else "0",
        MTG_SERVER_DATA=str(data), MTG_WEB_DIST=str(client.resolve()),
        MTG_CARD_DB=str(db.resolve()), MTG_AUTO_UPDATE_CARDS="0",
        MTG_AUTO_PASS_EMPTY_PRIORITY="1", MTG_LOCAL_AI_PRESETS=str(ROOT / "web/src/localAiDecks.json"),
        MTG_ALLOWED_ORIGINS=f"http://127.0.0.1:{port},http://localhost:{port}",
    )
    installed = Path(os.environ["CODEX_HOME"]).resolve(strict=True)
    if installed != home or getattr(home.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise SystemExit("Expected a dedicated local provider directory.")
    if os.path.lexists(installed / "AGENTS.md") or os.environ.get("QUORUNE_CODEX_PILOT_AGENTS_SHA256"):
        raise SystemExit("The demo requires an empty instruction home and no pilot pin.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=os.getenv("MTG_CARD_DB", ROOT / "data/scryfall-current.sqlite3"))
    parser.add_argument("--port", type=int, default=8131)
    parser.add_argument("--client", type=Path, default=ROOT / "web/dist", help="Built browser directory")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Choose a valid TCP port.")
    configure(args.db, args.port, args.client)
    os.chdir(ROOT)
    from server.__main__ import main as serve

    sys.argv = ["null-priority-server", "--host", "127.0.0.1", "--port", str(args.port),
                "--no-open", "--no-build-browser", "--offline"]
    print(f"Playtest a duel at http://127.0.0.1:{args.port}/duel", flush=True)
    print(f"Four-player and observer tables at http://127.0.0.1:{args.port}/tabletop#/local-ai", flush=True)
    serve()


if __name__ == "__main__":
    main()
