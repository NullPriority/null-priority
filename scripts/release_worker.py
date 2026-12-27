"""Worker entry point for the stable local release supervisor, never invoked by a client."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import sqlite3
import runpy
import sys
import threading
from time import sleep

# Isolated mode omits even the directory of this trusted, operator-installed script.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_slots import data_path, Lease, Refused, atomic, direct, inventory, key, read, require, sha, simple
from release_contract import check_store


class Admission:
    """Perform the last restart check on the ASGI loop, then close write admission."""

    def __init__(self, app, generation: Path):
        self.app = app
        self.generation = generation
        self.writers = 0
        self.accepting = False
        self.draining = False

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        writing = kind == "http" and scope["method"] not in {"GET", "HEAD", "OPTIONS"}
        if (not self.accepting or self.draining) and kind != "lifespan":
            if kind == "websocket":
                await send({"type": "websocket.close", "code": 1012})
                return
            path = scope["path"]
            if writing or not (path in {"/", "/api/v1/health"} or path.startswith("/assets/")):
                from starlette.responses import Response
                await Response(status_code=503, headers={"Retry-After": "1"})(scope, receive, send)
                return
        self.writers += int(writing)
        try:
            await self.app(scope, receive, send)
        finally:
            self.writers -= int(writing)

    def drain(self, *, abandoned: bool = False) -> bool:
        runtime = self.app.state.runtime
        if not abandoned and (self.writers or runtime is None or not runtime.can_restart()):
            return False
        self.draining = True
        return True


def preserve_lobbies(database: Path) -> bool:
    """Refresh only still-open, unexpired lobby leases at the last admission check."""
    from contextlib import closing
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    try:
        with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True, timeout=.05)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM release_handoff WHERE expires_at > unixepoch()").fetchone():
                return False
            db.execute("""
                UPDATE room_lobby_leases SET expires_at = max(expires_at, ?)
                 WHERE expires_at > ? AND room_id IN (
                     SELECT room_id FROM rooms WHERE status = 'open' AND game_id IS NULL
                 )
            """, ((now + timedelta(minutes=2)).isoformat(), now.isoformat()))
        return True
    except sqlite3.Error:
        return False


def pilot() -> None:
    home = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex").resolve(strict=True)
    source = home / "AGENTS.md"
    pin = os.getenv("QUORUNE_CODEX_PILOT_AGENTS_SHA256")
    if os.path.lexists(source):
        from server.codex_pilot_provider import _approved_instructions
        require(direct(source).stat().st_size <= 32768 and sha(source) == pin
                and _approved_instructions(home) == source, "Pilot instruction approval changed")
    else:
        require(not pin, "Approved pilot instructions missing")
    binary = os.getenv("QUORUNE_CODEX_PILOT_EXECUTABLE")
    require(not binary or Path(binary).is_file(), "Pilot runtime is missing")


async def serve(root: Path, run: Path, settings, owner, abandoned, port: int) -> None:
    import uvicorn
    from server.__main__ import MAX_INBOUND_WEBSOCKET_MESSAGE_BYTES, _access_log_config
    from server.app import create_app

    app = Admission(create_app(settings), run)
    # Uvicorn cannot safely infer a callable instance's ASGI version in every version.
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=port, interface="asgi3", lifespan="on",
        ws_max_size=MAX_INBOUND_WEBSOCKET_MESSAGE_BYTES, log_config=_access_log_config(),
    ))

    async def control():
        seen = None
        while not server.should_exit:
            if (run / "browser.json").is_file():
                selection = read(run / "browser.json")
                if selection["id"] != seen:
                    roots = tuple(direct(root / "releases" / simple(slot) / "app/web/dist", directory=True)
                                  for slot in selection["slots"])
                    owner.browser_roots = roots
                    seen = selection["id"]
                    atomic(run / f"browser-{simple(seen)}", True)
                (run / "browser.json").unlink()
            owner.try_artwork()
            if server.started:
                if not (run / "listening").exists():
                    atomic(run / "listening", os.getpid())
                if abandoned.is_set() or (run / "abort").is_file():
                    app.drain(abandoned=True)
                    server.should_exit = True
                elif (run / "drain").is_file():
                    (run / "drain").unlink()
                    if app.drain() and preserve_lobbies(settings.database):
                        server.should_exit = True
                    else:
                        app.draining = False
                        atomic(run / "busy", True)
                elif not app.accepting and (run / "commit").is_file():
                    owner.admitted.set()
                    app.accepting = True
                    atomic(run / "serving", True)
            await asyncio.sleep(.05)

    watcher = asyncio.create_task(control())
    watcher.add_done_callback(lambda task: setattr(server, "should_exit", True))
    try:
        await server.serve()
    finally:
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)
    require(server.started and app.draining and not server.force_exit and not server.lifespan.shutdown_failed,
            "Incomplete gameplay drain")


def worker(root: Path, generation: str) -> None:
    direct(root, directory=True)
    control = direct(root / "control", directory=True)
    run = direct(control / simple(generation), directory=True)
    request = read(run / "worker.json")
    target = request["candidate"]
    slot = simple(target["slot"])
    package = direct(root / "releases" / slot, directory=True)
    app = direct(package / "app", directory=True)
    require(Path.cwd() == app and sha(package / "verified-release-candidate.json") == target["receipt"],
            "Worker package changed")
    store = data_path(root, request)
    configure = direct(root / "private" / "settings.py")
    require(sha(configure) == request["settings"], "Private configuration adapter changed")
    runpy.run_path(str(configure))["configure"](root, package)
    os.environ.update(MTG_SERVER_DATA=str(store), MTG_WEB_DIST=str(app / "web/dist"),
                      MTG_AUTO_UPDATE_CARDS="0", QUORUNE_BUILD_ID=target["build"])
    sys.path.insert(0, str(app))
    from server import release_runtime
    from server.app import ServerSettings
    # Load protocol support while the incumbent still serves. App creation and
    # the lifespan remain behind the writer lock and activation check.
    import uvicorn
    from server import __main__ as launcher
    require(uvicorn.Server and launcher.MAX_INBOUND_WEBSOCKET_MESSAGE_BYTES > 0, "Invalid launcher")
    pilot()
    settings = ServerSettings.from_environment()
    require(settings.database == store / "server.sqlite3" and settings.game_root == store / "games"
            and settings.build_id == target["build"] and not settings.auto_update_cards,
            "Unexpected startup bindings")
    for path in (settings.card_db, settings.image_cache, settings.card_snapshot_dir, settings.bulk_dir,
                 settings.precon_cache):
        require(path is not None and path.is_absolute() and not path.resolve().is_relative_to(root / "releases"),
                "Managed data must be outside builds")
    require(sha(settings.card_db) == request["catalog"], "Installed catalog differs from release contract")
    require(key(inventory(settings.precon_cache)) == request["precons"], "Enrolled precon content changed")
    require(not settings.card_db.with_suffix(".next.sqlite3").exists(), "Pending catalog swap")
    for name in ("server", "deck-artwork", "game-performance", "coverage-requests"):
        with direct(store / f"{name}.sqlite3").open("r+b"):
            pass  # Test the worker ACL without modifying application content.
    abandoned = threading.Event()

    def watch_supervisor():
        try:
            os.read(sys.stdin.fileno(), 1)
        finally:
            abandoned.set()

    threading.Thread(target=watch_supervisor, daemon=True, name="supervisor-pipe").start()
    atomic(run / "ready", os.getpid())
    # The private parent pipe owns the standby lifetime. A backup timer must
    # never expire underneath a verified, still-supervised fallback.
    while not (run / "activate").is_file():
        if abandoned.is_set() or (run / "abort").is_file():
            return
        sleep(.05)

    def acquire_artwork():
        try:
            return Lease(control / "artwork.lock")
        except Refused:
            return None

    async def active():
        from concurrent.futures import ThreadPoolExecutor
        loop = asyncio.get_running_loop()
        gameplay_pool = ThreadPoolExecutor(thread_name_prefix="gameplay")
        loop.set_default_executor(gameplay_pool)
        with Lease(control / "writer.lock") as game, Lease(control / f"use-{slot}.lock") as use:
            require(not abandoned.is_set() and not (run / "abort").is_file(), "Activation withdrawn")
            pilot()
            check_store(store, request["storage"])
            require(data_path(root, request) == store, "Changed data anchor")
            require(not settings.card_db.with_suffix(".next.sqlite3").exists(), "Pending catalog swap")
            owner = release_runtime.Generation(store, acquire_artwork)
            owner.try_artwork()
            release_runtime.current = owner
            await serve(root, run, settings, owner, abandoned, request["port"])
            # Cancellation of asyncio.to_thread does not stop the underlying write.
            # Drain that executor before transferring the writer lease. Artwork
            # providers retain their independent AnyIO threads and original leases.
            loop.set_default_executor(ThreadPoolExecutor(thread_name_prefix="retired-artwork"))
            await asyncio.to_thread(gameplay_pool.shutdown)
            # A retiring worker never owns the game listener or game DB again.
            # Keep its slot protected until the last original artwork lease settles.
            archive = Lease(control / f"render-{slot}.lock") if owner.tasks else None

            def acknowledge():
                use.close()
                game.close()
                atomic(run / "drained", {"renders": len(owner.tasks)})

            try:
                await owner.retire(acknowledge)
            finally:
                if archive:
                    archive.close()

    asyncio.run(active())


if __name__ == "__main__":
    worker(Path(sys.argv[1]), sys.argv[2])
