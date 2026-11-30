from __future__ import annotations

from importlib import import_module
import logging
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

from uvicorn.logging import AccessFormatter

from server import ServerSettings, __main__ as launcher
from server.discord_auth import CALLBACK_PATH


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
