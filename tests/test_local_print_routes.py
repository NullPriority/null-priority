from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import local_print_routes as printing

_ORIGIN = "http://127.0.0.1:8000"
_HEADERS = {"Origin": _ORIGIN}
_ROOT = "/api/v1/local-print"
_PDF = b"%PDF-1.7\n%%EOF\n"
_PROFILE = printing.PrintProfile(Path("SumatraPDF.exe"), "Test Epson queue", 261)


class LocalPrintRouteTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.dependency_overrides[printing._guest] = lambda: {"guest_id": "print-owner"}
        app.dependency_overrides[printing._csrf] = lambda: None
        self.output = []
        self.enterContext(patch.object(printing, "configured_print_profile", return_value=_PROFILE))
        self.printer_status = self.enterContext(
            patch.object(printing, "_printer_status", return_value="Normal")
        )
        self.spool = self.enterContext(
            patch.object(
                printing, "_spool_side",
                side_effect=lambda profile, path, paper: self.output.append(
                    (profile, path.name, path.read_bytes(), paper)
                ),
            )
        )
        printing.register_local_print_routes(app)
        self.client = self.enterContext(
            TestClient(app, base_url=_ORIGIN, client=("127.0.0.1", 9090))
        )

    def _authorize(self, sheets):
        response = self.client.post(_ROOT + "/authorize", headers=_HEADERS, json={"sheets": sheets})
        self.assertEqual(response.status_code, 200)
        return {**_HEADERS, "X-Print-Token": response.json()["token"]}

    def _submit_side(self, page, headers, body=_PDF):
        return self.client.post(
            _ROOT + "/side",
            headers={**headers, "X-Print-Page": str(page), "Content-Type": "application/pdf"},
            content=body,
        )

    def test_manual_duplex_waits_for_test_sheet_and_guards_each_side(self):
        token = self._authorize(sheets=2)
        self.assertFalse(self.output)
        self.assertEqual(self._submit_side(1, {**token, "X-Print-Token": "wrong"}).status_code, 403)
        self.assertEqual(self._submit_side(2, token).status_code, 409)
        self.assertEqual(self._submit_side(1, token, b"%PDF-1.7").status_code, 422)
        self.assertEqual(self._submit_side(1, token).json(), {"next_page": 2, "submitted": 1})
        self.assertEqual(self._submit_side(1, token).status_code, 409)
        self.assertEqual(self.client.post(_ROOT + "/continue", headers=token).status_code, 409)
        self.assertEqual(self._submit_side(2, token).json(), {"next_page": 3, "submitted": 2})
        self.assertEqual(self._submit_side(3, token).status_code, 409)
        self.assertEqual(self.client.post(_ROOT + "/continue", headers=token).status_code, 200)
        self.assertEqual(self._submit_side(3, token).status_code, 200)
        self.assertEqual(self._submit_side(4, token).status_code, 200)
        self.assertEqual(self._submit_side(5, token).status_code, 409)
        self.assertEqual(self.output, [
            (_PROFILE, f"Null-Priority-page-{page}.pdf", _PDF, "letter") for page in (1, 2, 3, 4)
        ])

    def test_sheet_limit_and_paper_are_bound_at_authorization(self):
        for invalid in ({"sheets": 57}, {"layout": "2x4", "sheets": 64},
                        {"paper": "a4,duplex"}, {"layout": "4x2"}):
            response = self.client.post(
                _ROOT + "/authorize", headers=_HEADERS, json={"sheets": 1, **invalid}
            )
            self.assertEqual(response.status_code, 422)
        response = self.client.post(
            _ROOT + "/authorize", headers=_HEADERS, json={"layout": "2x4", "paper": "a4", "sheets": 63}
        )
        self.assertEqual(response.status_code, 200)
        token = {**_HEADERS, "X-Print-Token": response.json()["token"]}
        self.assertEqual(self._submit_side(1, token).status_code, 200)
        self.assertEqual(self.output[0][-1], "a4")

    def test_print_permission_is_limited_to_the_configured_loopback_address(self):
        self.assertEqual(self.client.get(_ROOT).json(), {"printer": "Test Epson queue"})
        response = self.client.post(
            _ROOT + "/authorize", headers={"Origin": "https://example.com"}, json={"sheets": 2}
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.get("http://127.0.0.1:9000" + _ROOT).json(), {"printer": None})
        self.assertEqual(self.client.get("https://example.com" + _ROOT).json(), {"printer": None})
        self.assertFalse(self.output)

    def test_ending_a_print_session_revokes_its_permission(self):
        token = self._authorize(sheets=1)
        self.assertEqual(self.client.post(_ROOT + "/end", headers=token).json(), {"closed": True})
        self.assertEqual(self._submit_side(1, token).status_code, 403)
        self.assertFalse(self.output)

    def test_jammed_printer_never_accepts_a_pending_side(self):
        token = self._authorize(sheets=1)
        self.printer_status.return_value = "Error, PaperJam, Offline"
        self.assertEqual(self._submit_side(1, token).status_code, 409)
        self.assertFalse(self.output)
        self.printer_status.return_value = "Normal"
        self.assertEqual(self._submit_side(1, token).status_code, 200)
        self.assertEqual(len(self.output), 1)

    def test_unknown_spool_result_requires_a_new_confirmed_session(self):
        self.spool.side_effect = subprocess.TimeoutExpired("SumatraPDF", 120)
        token = self._authorize(sheets=1)
        self.assertEqual(self._submit_side(1, token).status_code, 503)
        self.assertEqual(self._submit_side(1, token).status_code, 409)
        self.assertFalse(self.output)


class LocalPrintCommandTests(unittest.TestCase):
    def test_spool_commands_keep_letter_actual_size_and_disable_hardware_duplex(self):
        with patch.object(printing.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            printing._spool_side(_PROFILE, Path("side.pdf"))
        run.assert_called_once()
        args = run.call_args.args[0]
        self.assertEqual(args[1:3], ["-print-to", "Test Epson queue"])
        self.assertEqual(args[3:5], ["-print-settings", "1,1x,noscale,simplex,color,paper=letter,bin=261"])

    def test_spool_uses_selected_a4_at_actual_size(self):
        with patch.object(printing.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            printing._spool_side(_PROFILE, Path("side.pdf"), "a4")
        self.assertEqual(run.call_args.args[0][4], "1,1x,noscale,simplex,color,paper=a4,bin=261")
