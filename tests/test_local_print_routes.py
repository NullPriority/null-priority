from pathlib import Path
import subprocess

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from server import local_print_routes as printing

_ORIGIN = "http://127.0.0.1:8000"
_HEADERS = {"Origin": _ORIGIN}
_ROOT = "/api/v1/local-print"
_PDF = b"%PDF-1.7\n%%EOF\n"


@pytest.fixture
def configured_print(monkeypatch):
    app = FastAPI()
    app.dependency_overrides[printing._guest] = lambda: {"guest_id": "print-owner"}
    app.dependency_overrides[printing._csrf] = lambda: None
    profile = printing.PrintProfile(Path("SumatraPDF.exe"), "Test Epson queue", 261)
    submissions = []
    monkeypatch.setattr(printing, "configured_print_profile", lambda: profile)
    monkeypatch.setattr(printing, "_printer_status", lambda _: "Normal")
    monkeypatch.setattr(printing, "_spool_side",
                        lambda target, path: submissions.append((target, path.name, path.read_bytes())))
    printing.register_local_print_routes(app)
    return TestClient(app, base_url=_ORIGIN, client=("127.0.0.1", 9090)), submissions


def test_manual_duplex_waits_for_test_sheet_and_guards_each_side(configured_print):
    client, output = configured_print
    authorize = client.post(_ROOT + "/authorize", headers=_HEADERS, json={"sheets": 2})
    assert authorize.status_code == 200
    assert not output
    token = {**_HEADERS, "X-Print-Token": authorize.json()["token"]}

    def side(page, headers=token, body=_PDF):
        return client.post(_ROOT + "/side", headers={
            **headers, "X-Print-Page": str(page), "Content-Type": "application/pdf",
        }, content=body)

    assert side(1, {**token, "X-Print-Token": "wrong"}).status_code == 403
    assert side(2).status_code == 409
    assert side(1, body=b"%PDF-1.7").status_code == 422
    assert side(1).json() == {"next_page": 2, "submitted": 1}
    assert side(1).status_code == 409
    assert client.post(_ROOT + "/continue", headers=token).status_code == 409
    assert side(2).json() == {"next_page": 3, "submitted": 2}
    assert side(3).status_code == 409
    assert client.post(_ROOT + "/continue", headers=token).status_code == 200
    assert side(3).status_code == 200
    assert side(4).status_code == 200
    assert side(5).status_code == 409
    assert [row[1] for row in output] == [f"Null-Priority-page-{n}.pdf" for n in (1, 2, 3, 4)]


def test_print_permission_is_limited_to_the_configured_loopback_address(configured_print):
    client, output = configured_print
    assert client.get(_ROOT).json() == {"printer": "Test Epson queue"}
    assert client.post(_ROOT + "/authorize", headers={"Origin": "https://example.com"},
                       json={"sheets": 2}).status_code == 404
    assert client.get("http://127.0.0.1:9000" + _ROOT).json() == {"printer": None}
    assert client.get("https://example.com" + _ROOT).json() == {"printer": None}
    assert not output


def test_ending_a_print_session_revokes_its_permission(configured_print):
    client, output = configured_print
    token = client.post(_ROOT + "/authorize", headers=_HEADERS, json={"sheets": 1}).json()["token"]
    headers = {**_HEADERS, "X-Print-Token": token}
    assert client.post(_ROOT + "/end", headers=headers).json() == {"closed": True}
    assert client.post(_ROOT + "/side", headers={
        **headers, "X-Print-Page": "1", "Content-Type": "application/pdf",
    }, content=_PDF).status_code == 403
    assert not output


def test_jammed_printer_never_accepts_a_pending_side(configured_print, monkeypatch):
    client, output = configured_print
    authorize = client.post(_ROOT + "/authorize", headers=_HEADERS, json={"sheets": 1})
    headers = {**_HEADERS, "X-Print-Token": authorize.json()["token"], "X-Print-Page": "1",
               "Content-Type": "application/pdf"}
    monkeypatch.setattr(printing, "_printer_status", lambda _: "Error, PaperJam, Offline")
    assert client.post(_ROOT + "/side", headers=headers, content=_PDF).status_code == 409
    assert not output
    monkeypatch.setattr(printing, "_printer_status", lambda _: "Normal")
    assert client.post(_ROOT + "/side", headers=headers, content=_PDF).status_code == 200
    assert len(output) == 1


def test_unknown_spool_result_requires_a_new_confirmed_session(configured_print, monkeypatch):
    client, output = configured_print
    def timeout(*_):
        raise subprocess.TimeoutExpired("SumatraPDF", 120)
    monkeypatch.setattr(printing, "_spool_side", timeout)
    token = client.post(_ROOT + "/authorize", headers=_HEADERS, json={"sheets": 1}).json()["token"]
    headers = {**_HEADERS, "X-Print-Token": token, "X-Print-Page": "1", "Content-Type": "application/pdf"}
    assert client.post(_ROOT + "/side", headers=headers, content=_PDF).status_code == 503
    assert client.post(_ROOT + "/side", headers=headers, content=_PDF).status_code == 409
    assert not output


def test_spool_commands_keep_letter_actual_size_and_disable_hardware_duplex(tmp_path, monkeypatch):
    sent = []
    def run(args, **_):
        sent.append(args)
        return subprocess.CompletedProcess(args, 0)
    monkeypatch.setattr(printing.subprocess, "run", run)
    printing._spool_side(printing.PrintProfile(Path("SumatraPDF.exe"), "Test Epson queue", 261), tmp_path / "side.pdf")
    args, = sent
    assert args[1:3] == ["-print-to", "Test Epson queue"]
    assert args[3:5] == ["-print-settings", "1,1x,noscale,simplex,color,paper=letter,bin=261"]
