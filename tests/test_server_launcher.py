from __future__ import annotations

from importlib import import_module
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
import json
import logging
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
import time
import unittest
import urllib.error
import urllib.request
from threading import Event
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from uvicorn.logging import AccessFormatter
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import ServerSettings, __main__ as launcher, create_app, managed_restart
from server.discord_auth import CALLBACK_PATH
from server.app import ServerRuntime
from server.managed_restart import RESTART_PATH, RestartControl


class ManagedRestartTests(unittest.TestCase):
    def test_restart_requires_operator_and_current_generation_and_drains_once(self):
        token = "r" * 40
        stopped = Event()
        release_write = Event()
        writing = Event()
        app = FastAPI()
        runtime = SimpleNamespace(can_restart=MagicMock(return_value=True))
        app.state.runtime = runtime
        control = RestartControl(token, stopped.set)
        control.install(app)

        @app.post("/write")
        async def write():
            writing.set()
            await asyncio.to_thread(release_write.wait, 5)
            return {"saved": True}

        bearer = {"Authorization": "Bearer " + token}
        with TestClient(app) as client:
            self.assertEqual(403, client.get(RESTART_PATH).status_code)
            self.assertEqual(403, client.post(RESTART_PATH).status_code)
            self.assertEqual(403, client.get(RESTART_PATH, headers=[
                ("Authorization", "Bearer " + token), ("Authorization", "Bearer " + token)
            ]).status_code)
            status = client.get(RESTART_PATH, headers=bearer)
            self.assertEqual("no-store", status.headers["cache-control"])
            headers = {**bearer, "If-Match": status.headers["etag"]}
            self.assertEqual(412, client.post(RESTART_PATH, headers=bearer).status_code)
            self.assertEqual(412, client.post(RESTART_PATH, headers={**bearer, "If-Match": '"old"'}).status_code)
            self.assertEqual(400, client.post(RESTART_PATH, headers=headers, json={"path": "other"}).status_code)
            self.assertEqual(400, client.post(RESTART_PATH + "?path=other", headers=headers).status_code)
            runtime.can_restart.return_value = False
            self.assertEqual(409, client.post(RESTART_PATH, headers=headers).status_code)
            runtime.can_restart.return_value = True
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(client.post, "/write")
                try:
                    self.assertTrue(writing.wait(5))
                    self.assertEqual(409, client.post(RESTART_PATH, headers=headers).status_code)
                finally:
                    release_write.set()
                self.assertEqual({"saved": True}, pending.result(timeout=5).json())
            self.assertFalse(stopped.is_set())
            self.assertEqual(202, client.post(RESTART_PATH, headers=headers).status_code)
            self.assertTrue(stopped.wait(2))
            stopped.clear()
            self.assertEqual(202, client.post(RESTART_PATH, headers=headers).status_code)
            self.assertFalse(stopped.is_set())
            self.assertEqual(503, client.post("/write").status_code)
            self.assertEqual("restarting", client.get(RESTART_PATH, headers=bearer).json()["status"])

    def test_restart_supervisor_does_not_import_the_worker_application(self):
        root = Path(__file__).resolve().parents[1]
        script = (
            "import sys\n"
            "from server import managed_restart\n"
            "assert 'server.app' not in sys.modules\n"
            "assert 'quorune.engine' not in sys.modules\n"
        )
        env = {k: v for k, v in os.environ.items() if k != "QUORUNE_RUST_MIGRATION_PACK"}
        subprocess.run([sys.executable, "-B", "-c", script], cwd=root, env=env, check=True, timeout=60)
        from server import app

        self.assertIs(ServerSettings, app.ServerSettings)
        self.assertIs(create_app, app.create_app)

    def test_weak_operator_secret_is_rejected(self):
        with self.assertRaises(ValueError):
            RestartControl("short", lambda: None)

    def test_active_matches_allow_restart_but_in_flight_room_starts_wait(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE games(status TEXT NOT NULL)")
            runtime = SimpleNamespace(store=SimpleNamespace(_connection=lambda: nullcontext(db)), _starting_games=set())
            self.assertTrue(ServerRuntime.can_restart(runtime))
            db.executemany("INSERT INTO games VALUES (?)", [("complete",), ("paused",), ("aborted",)])
            self.assertTrue(ServerRuntime.can_restart(runtime))
            db.execute("INSERT INTO games VALUES ('in_progress')")
            self.assertTrue(ServerRuntime.can_restart(runtime))
            db.execute("UPDATE games SET status='paused' WHERE status='in_progress'")
            runtime._starting_games.add(object())
            self.assertFalse(ServerRuntime.can_restart(runtime))

    def test_unmanaged_server_has_no_restart_route_and_a_failed_launch_is_not_retried(self):
        self.assertNotIn(RESTART_PATH, create_app().openapi()["paths"])
        for exit_code in (0, 1, managed_restart.RESTART_EXIT):
            with (
                self.subTest(exit_code=exit_code),
                patch.object(sys, "argv", ["supervisor", "--", "--offline"]),
                patch.object(managed_restart, "_run_generation", return_value=exit_code) as run,
            ):
                self.assertEqual(exit_code, managed_restart.main())
                run.assert_called_once()

    def test_supervisor_reimports_configured_code_and_reopens_the_same_store(self):
        from scripts.build_test_database import build_fixture_database

        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(prefix="restart-process-") as folder:
            scratch = Path(folder)
            db = scratch / "cards.sqlite3"
            build_fixture_database([root / "tests/fixtures/intrinsic-basic-land-mana-cards.json"], db)
            with socket.socket() as lease:
                lease.bind(("127.0.0.1", 0))
                port = lease.getsockname()[1]
            token = secrets.token_urlsafe(32)
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith(("MTG_", "QUORUNE_", "NULL_PRIORITY_"))}
            env.update(PYTHONPATH=str(root), MTG_CARD_DB=str(db), MTG_SERVER_DATA=str(scratch / "store"),
                       MTG_DATA_ROOT=str(scratch / "data"), MTG_SERVER_RESTART_TOKEN=token,
                       MTG_WEB_DIST=str(scratch / "web"))
            (scratch / "web").mkdir()
            (scratch / "web/index.html").write_text("Browser shell", encoding="utf-8")
            launcher_file = scratch / "launch.py"
            launcher_file.write_text(dedent("""\
                import os
                from pathlib import Path
                import runpy
                import sys
                if Path("done").exists():
                    raise SystemExit(0)
                from operator_build import BUILD
                os.environ["QUORUNE_BUILD_ID"] = BUILD
                os.environ["MTG_IMAGE_CACHE"] = str(Path("image-root").read_text())
                sys.argv = ["server", "--offline", "--no-build-browser", "--no-open", "--port", sys.argv[1]]
                runpy.run_module("server", run_name="__main__")
                """), encoding="utf-8")
            code = scratch / "operator_build.py"
            first_build, next_build = "a" * 40, "b" * 40
            code.write_text(f"BUILD = '{first_build}'\n", encoding="utf-8")
            original_stat = code.stat()
            (scratch / "image-root").write_text(str(scratch / "images-a"))
            base = f"http://127.0.0.1:{port}"

            def call(path, *, method="GET", headers=None, body=None):
                req = urllib.request.Request(base + path, method=method, headers=headers or {}, data=body)
                with urllib.request.urlopen(req, timeout=4) as response:
                    return response.status, response.headers, json.load(response)

            def await_build(build):
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline and proc.poll() is None:
                    try:
                        _, _, health = call("/api/v1/health")
                        if health["build"] == build and health["status"] == "ok":
                            return
                    except (OSError, ValueError):
                        pass
                    time.sleep(.1)
                self.fail(f"Worker did not become healthy on build {build}")

            auth = {"Authorization": "Bearer " + token}
            command = [sys.executable, "-B", "-m", "server.managed_restart", "--launcher",
                       str(launcher_file), "--", str(port)]
            with (scratch / "server.log").open("wb") as log:
                proc = subprocess.Popen(command, cwd=root, env=env, stdout=log, stderr=log)
                try:
                    await_build(first_build)
                    status, headers, _ = call(RESTART_PATH, headers=auth)
                    self.assertEqual(200, status)
                    old = {**auth, "If-Match": headers["ETag"]}
                    self.assertEqual(201, call("/api/v1/guests", method="POST",
                        headers={"Content-Type": "application/json"}, body=b'{"display_name":"Restart witness"}')[0])
                    code.write_text(f"BUILD = '{next_build}'\n", encoding="utf-8")
                    os.utime(code, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
                    image_dir = scratch / "images-b"
                    image_dir.mkdir()
                    (image_dir / "cached-example").write_bytes(b"fixture")
                    (scratch / "image-root").write_text(str(image_dir))
                    self.assertEqual(202, call(RESTART_PATH, method="POST", headers=old)[0])
                    await_build(next_build)
                    self.assertEqual(1, call("/api/v1/system")[2]["images"]["downloaded"])
                    with closing(sqlite3.connect(scratch / "store/server.sqlite3")) as persisted:
                        self.assertEqual(1, persisted.execute(
                            "SELECT COUNT(*) FROM guest_sessions WHERE display_name=?", ("Restart witness",)
                        ).fetchone()[0])
                    with self.assertRaises(urllib.error.HTTPError) as stale:
                        call(RESTART_PATH, method="POST", headers=old)
                    self.assertEqual(412, stale.exception.code)
                finally:
                    (scratch / "done").touch()
                    if proc.poll() is None:
                        _, headers, _ = call(RESTART_PATH, headers=auth)
                        call(RESTART_PATH, method="POST", headers={**auth, "If-Match": headers["ETag"]})
                    self.assertEqual(0, proc.wait(timeout=30))
            self.assertNotIn(token, (scratch / "server.log").read_text(encoding="utf-8"))


class ServerLauncherTests(unittest.TestCase):
    def _run_launcher(
        self, *arguments: str, executable: str = "quorune-server",
    ) -> tuple[MagicMock, MagicMock]:
        timer = MagicMock()
        with (
            patch.object(sys, "argv", [executable, *arguments]),
            patch.object(launcher, "_prepare_browser"),
            patch.object(launcher.uvicorn, "run"),
            patch.object(launcher.threading, "Timer", return_value=timer) as timer_factory,
        ):
            launcher.main()
        return timer, timer_factory

    def test_default_startup_does_not_open_browser(self) -> None:
        timer, timer_factory = self._run_launcher("--no-build-browser", "--offline")

        timer_factory.assert_not_called()
        timer.start.assert_not_called()

    def test_engine_managed_empty_priority_defaults_on_and_honors_opt_out(self) -> None:
        cases = (
            ({}, (), True),
            ({"MTG_AUTO_PASS_EMPTY_PRIORITY": "0"}, (), False),
            ({"MTG_AUTO_PASS_EMPTY_PRIORITY": "0"}, ("--auto-pass-empty-priority",), True),
            ({"MTG_AUTO_PASS_EMPTY_PRIORITY": "1"}, ("--full-priority-windows",), False),
            ({}, ("--auto-pass-empty-priority", "--full-priority-windows"), False),
        )
        for executable in ("quorune-server", "null-priority-server"):
            for environment, flags, expected in cases:
                with (
                    self.subTest(executable=executable, environment=environment, flags=flags),
                    patch.dict(os.environ, environment, clear=True),
                ):
                    self._run_launcher("--no-build-browser", "--offline", *flags, executable=executable)
                    self.assertEqual(expected, ServerSettings.from_environment().auto_pass_empty_priority)

    def test_open_flag_explicitly_schedules_browser(self) -> None:
        timer, timer_factory = self._run_launcher(
            "--no-build-browser",
            "--offline",
            "--open",
        )

        timer_factory.assert_called_once()
        timer.start.assert_called_once_with()

    def test_legacy_no_open_flag_remains_non_opening(self) -> None:
        _, timer_factory = self._run_launcher(
            "--no-build-browser",
            "--offline",
            "--no-open",
        )

        timer_factory.assert_not_called()


    def test_launcher_limits_inbound_websocket_message_size(self) -> None:
        with (
            patch.object(sys, "argv", ["null-priority-server", "--no-build-browser"]),
            patch.object(launcher.uvicorn, "run") as run,
        ):
            launcher.main()
        self.assertEqual(64 * 1024, run.call_args.kwargs["ws_max_size"])

    def test_launcher_access_logs_redact_callback_queries_and_bearer_share_paths(self) -> None:
        with (
            patch.object(sys, "argv", ["null-priority-server", "--no-build-browser"]),
            patch.object(launcher.uvicorn, "run") as run,
        ):
            launcher.main()

        config = run.call_args.kwargs["log_config"]
        filter_name, = config["handlers"]["access"]["filters"]
        import_name, _, class_name = config["filters"][filter_name]["()"].rpartition(".")
        access_filter = getattr(import_module(import_name), class_name)()
        formatter = AccessFormatter(config["formatters"]["access"]["fmt"], use_colors=False)

        share_token = "s" * 32
        link = f"/shared-deck/{share_token}"
        redacted_link = "/shared-deck/[redacted]"
        management_path = "/api/v1/me/deck-editor/share/" + "d" * 32
        for method, request_target, status, expected_target in (
            ("GET", CALLBACK_PATH + "?code=fixture-code&state=fixture-state", 303, CALLBACK_PATH),
            ("GET", CALLBACK_PATH + "/?code=fixture-code", 307, CALLBACK_PATH + "/"),
            ("GET", link, 200, redacted_link),
            ("GET", link + "?download=true", 200, redacted_link),
            ("GET", link + "/", 307, redacted_link),
            ("GET", "/shared-deck/", 404, "/shared-deck/"),
            ("GET", "/api/v1/health?probe=1", 200, "/api/v1/health?probe=1"),
            ("POST", management_path, 200, management_path),
        ):
            with self.subTest(status=status, target=expected_target):
                record = logging.LogRecord(
                    "uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                    ("127.0.0.1:12345", method, request_target, "1.1", status), None,
                )
                self.assertTrue(access_filter.filter(record))
                rendered = formatter.format(record)
                self.assertIn(f'"{method} {expected_target} HTTP/1.1"', rendered)
                self.assertIn(str(status), rendered)
                self.assertNotIn("fixture-code", rendered)
                self.assertNotIn("fixture-state", rendered)
                self.assertNotIn(share_token, rendered)


if __name__ == "__main__":
    unittest.main()
