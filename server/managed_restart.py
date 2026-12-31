"""Operator-supervised, graceful restarts of a single server process."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
from typing import Callable

from fastapi import FastAPI, HTTPException, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send
import uvicorn


RESTART_PATH = "/api/v1/system/restart"
SUPERVISED = "NULL_PRIORITY_SUPERVISED_WORKER"
RESTART_EXIT = 75
LOG = logging.getLogger(__name__)


class RestartControl:
    def __init__(self, token: str, stop: Callable[[], None]) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
            raise ValueError("MTG_SERVER_RESTART_TOKEN must be 32 to 128 URL-safe characters")
        self._token = token.encode("ascii")
        self._stop = stop
        self.generation = secrets.token_hex(16)
        self.draining = False
        self.writers = 0

    def _authorize(self, request: Request) -> None:
        values = request.headers.getlist("authorization")
        scheme, _, credential = values[0].partition(" ") if len(values) == 1 else ("", "", "")
        if scheme.lower() != "bearer" or not secrets.compare_digest(credential.encode("utf-8"), self._token):
            raise HTTPException(403, "Operator authorization required")

    def install(self, app: FastAPI) -> None:
        app.add_middleware(RestartAdmission, control=self)
        app.add_api_route(RESTART_PATH, self.status, methods=["GET"])
        app.add_api_route(RESTART_PATH, self.restart, methods=["POST"], status_code=202)

    def _response(self, status: int = 200) -> JSONResponse:
        # Only a serving worker needs the store-backed request helpers.
        from .request_auth import NO_STORE

        return JSONResponse(
            {"generation": self.generation, "status": "restarting" if self.draining else "running"},
            status_code=status, headers={"ETag": f'"{self.generation}"', "Cache-Control": NO_STORE},
        )

    async def status(self, request: Request) -> JSONResponse:
        self._authorize(request)
        return self._response()

    async def restart(self, request: Request) -> JSONResponse:
        self._authorize(request)
        if request.headers.getlist("if-match") != [f'"{self.generation}"']:
            raise HTTPException(412, "Read the current server generation before requesting a restart")
        if request.query_params:
            raise HTTPException(400, "The restart request takes no parameters")
        async for chunk in request.stream():
            if chunk:
                raise HTTPException(400, "The restart request takes no body")
        if self.draining:
            return self._response(202)
        runtime = request.app.state.runtime
        if self.writers or runtime is None or not runtime.can_restart():
            raise HTTPException(409, "Wait for writes and new room starts to finish before restarting")
        # Admission and this transition run on the same ASGI event loop.
        self.draining = True
        LOG.info("Operator requested a graceful restart of generation %s", self.generation)
        # Uvicorn drains accepted responses and runs lifespan shutdown. A caller
        # that disconnects while receiving its receipt cannot strand admission.
        asyncio.get_running_loop().call_soon(self._stop)
        return self._response(202)


class RestartAdmission:
    """Let accepted mutations finish and close admission during a restart."""

    def __init__(self, app: ASGIApp, control: RestartControl) -> None:
        self.app = app
        self.control = control

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (scope["type"] != "http" or scope["method"] in {"GET", "HEAD", "OPTIONS"}
                or scope["path"] == RESTART_PATH):
            await self.app(scope, receive, send)
            return
        if self.control.draining:
            response = JSONResponse({"detail": "Server is restarting"}, status_code=503, headers={"Retry-After": "1"})
            await response(scope, receive, send)
            return
        self.control.writers += 1
        try:
            await self.app(scope, receive, send)
        finally:
            self.control.writers -= 1


def serve_worker(receipt: Path, **options) -> int:
    from .app import create_app

    def start_shutdown() -> None:
        server.should_exit = True

    control = RestartControl(os.environ.get("MTG_SERVER_RESTART_TOKEN", ""), start_shutdown)
    server = uvicorn.Server(uvicorn.Config(create_app(restart_control=control), **options))
    # The supervisor owns the write end. EOF also drains the worker if its
    # parent disappears. A raw pipe read avoids locking Python's stdin buffer.
    def observe_supervisor() -> None:
        os.read(sys.stdin.fileno(), 1)
        start_shutdown()

    threading.Thread(target=observe_supervisor, name="restart-supervisor-pipe", daemon=True).start()
    server.run()
    if not server.started or server.force_exit or server.lifespan.shutdown_failed:
        return 1
    if control.draining:
        with receipt.open("x", encoding="ascii") as stream:
            stream.write("drained\n")
        return RESTART_EXIT
    return 0


def _run_generation(command: list[str], directory: Path, receipt: Path) -> int:
    with subprocess.Popen(command, cwd=directory, env={**os.environ, SUPERVISED: str(receipt)},
                          stdin=subprocess.PIPE) as child:
        try:
            return child.wait()
        except KeyboardInterrupt:
            assert child.stdin is not None
            child.stdin.close()
            child.wait()
            return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", type=Path, help="Trusted Python launcher to rerun for each generation")
    parser.add_argument("arguments", nargs=argparse.REMAINDER, help="Arguments after -- go to the launcher or server")
    args = parser.parse_args()
    arguments = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
    command = []
    directory = Path.cwd()
    if args.launcher is None:
        command.extend(["-m", "server"])
    else:
        launcher = args.launcher.resolve(strict=True)
        if not launcher.is_file():
            parser.error("The configured launcher must be a file")
        directory = launcher.parent
        command.append(str(launcher))
    command.extend(arguments)
    previous = signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        with tempfile.TemporaryDirectory(prefix="null-priority-supervisor-") as temp:
            # Do not reuse stale application bytecode if a deployment preserved timestamps.
            interpreter = [sys.executable, "-B", "-X", f"pycache_prefix={temp}"]
            while True:
                receipt = Path(temp) / secrets.token_hex(16)
                code = _run_generation([*interpreter, *command], directory, receipt)
                if code != RESTART_EXIT or not receipt.is_file():
                    return code
                if receipt.read_text(encoding="ascii") != "drained\n":
                    return 1
                receipt.unlink()
    finally:
        signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":
    raise SystemExit(main())


def serve_local_release(server, directory: Path) -> None:
    """Use a process-specific control file accessible only to the local operator.

    Import the next release before asking the incumbent to drain. Never
    enter the new application lifespan while the previous owner can write.
    """
    from time import monotonic, sleep

    pid = os.getpid()
    ready = directory / f"standby-{pid}"
    gate = directory / f"activate-{pid}"
    drain = directory / f"drain-{pid}"
    stopped = directory / f"drained-{pid}"
    # A reused pid must not consume an old command.
    for path in (ready, gate, drain, stopped):
        path.unlink(missing_ok=True)
    if os.environ.get("NULL_PRIORITY_STANDBY") == "1":
        ready.touch(exist_ok=False)
        try:
            deadline = monotonic() + 180
            while not gate.exists():
                if monotonic() >= deadline:
                    raise SystemExit("Release activation timed out")
                sleep(.05)
            gate.unlink()
        finally:
            ready.unlink(missing_ok=True)

    requested = threading.Event()

    def watch():
        while not server.should_exit:
            if server.started and drain.is_file():
                drain.unlink()
                requested.set()
                server.should_exit = True
                return
            sleep(.1)

    threading.Thread(target=watch, daemon=True, name="release-handoff").start()
    server.run()
    if requested.is_set() and server.started and not server.force_exit and not server.lifespan.shutdown_failed:
        stopped.touch(exist_ok=False)
