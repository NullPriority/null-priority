"""Single-sided deck printing through an explicitly configured local Windows queue."""

from dataclasses import dataclass
from ipaddress import ip_address
import os
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field, model_validator
from starlette.concurrency import run_in_threadpool

from .request_auth import _csrf, _guest

_MAX_PDF_BYTES = 96 * 1024 * 1024
_PRINT_TTL = 2 * 60 * 60
Paper = Literal["letter", "a4"]


@dataclass(frozen=True)
class PrintProfile:
    executable: Path
    printer: str
    tray: int
    port: int = 8000


@dataclass
class PrintSession:
    token: str
    profile: PrintProfile
    sheets: int
    expires: float
    paper: Paper
    next_page: int = 1
    checked_test: bool = False
    busy: bool = False
    uncertain: bool = False
    closed: bool = False


class ConfirmPrinter(BaseModel):
    sheets: Annotated[int, Field(ge=1, le=63, strict=True)]
    paper: Paper = "letter"
    layout: Literal["3x3", "2x4"] = "3x3"

    @model_validator(mode="after")
    def check_sheet_limit(self):
        capacity = 8 if self.layout == "2x4" else 9
        if (self.sheets - 1) * capacity >= 500:
            raise ValueError("Export up to 500 cards at once.")
        return self


def configured_print_profile() -> PrintProfile | None:
    local = os.environ.get("LOCALAPPDATA")
    if os.name != "nt" or not local:
        return None
    config = Path(local) / "NullPriority" / "local-print.json"
    try:
        from .json_io import read_json
        raw = read_json(config)
        executable = Path(raw["executable"])
        printer, tray, port = raw["printer"], raw["tray"], raw.get("port", 8000)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    if (not executable.is_absolute() or executable.name.lower() != "sumatrapdf.exe"
            or not executable.is_file() or not isinstance(printer, str) or not printer.strip()
            or type(tray) is not int or not 0 < tray < 65536
            or type(port) is not int or not 0 < port < 65536):
        return None
    return PrintProfile(executable, printer, tray, port)


def _loopback_browser(request: Request) -> bool:
    if request.client is None or request.url.hostname not in {"localhost", "127.0.0.1", "::1"}:
        return False
    try:
        if not ip_address(request.client.host).is_loopback:
            return False
    except ValueError:
        return False
    origin = request.headers.get("origin")
    expected = f"{request.url.scheme}://{request.url.netloc}"
    return (origin == expected if request.method == "POST" else origin in {None, expected})


def _profile_for(request: Request) -> PrintProfile | None:
    profile = configured_print_profile() if _loopback_browser(request) else None
    return profile if profile and request.url.port == profile.port else None


def _required_profile(request: Request) -> PrintProfile:
    profile = _profile_for(request)
    if profile is None:
        raise HTTPException(404, "Direct printing is unavailable from this address.")
    return profile


async def _receive_pdf(request: Request) -> bytearray:
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/pdf":
        raise HTTPException(415, "Send one printable PDF page.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > _MAX_PDF_BYTES:
            raise HTTPException(413, "The printable side exceeds 96 MiB.")
        data.extend(chunk)
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
        raise HTTPException(422, "The printable side is not a complete PDF.")
    return data


def _printer_status(profile: PrintProfile) -> str:
    root = Path(os.environ.get("SystemRoot", "C:/Windows"))
    shell = root / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    result = subprocess.run(
        [str(shell), "-NoProfile", "-NonInteractive", "-Command",
         "[string](Get-Printer -Name $env:QUORUNE_CHECK_PRINT_QUEUE -ErrorAction Stop).PrinterStatus"],
        env={**os.environ, "QUORUNE_CHECK_PRINT_QUEUE": profile.printer},
        text=True, capture_output=True, timeout=12, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return result.stdout.strip()


def _require_ready_printer(profile: PrintProfile) -> None:
    try:
        status = _printer_status(profile)
    except (OSError, subprocess.SubprocessError) as error:
        raise HTTPException(503, "Windows could not check the printer. Verify its connection before continuing.") from error
    flags = {part.strip().lower() for part in status.split(",")}
    if not status or flags.intersection({
        "error", "paperjam", "paperout", "offline", "dooropen", "notavailable", "userintervention",
    }):
        message = f"Windows reports the printer status as {status or 'unavailable'}. Clear the printer alert and try again."
        raise HTTPException(409, message)


def _spool_side(profile: PrintProfile, path: Path, paper: Paper = "letter") -> None:
    # One page and one copy. Driver color and matte-paper settings are kept on
    # the named queue. The browser supplies no executable or driver arguments.
    settings = f"1,1x,noscale,simplex,color,paper={paper},bin={profile.tray}"
    result = subprocess.run(
        [str(profile.executable), "-print-to", profile.printer, "-print-settings", settings, "-silent", str(path)],
        check=False, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        raise subprocess.CalledProcessError(result.returncode, "SumatraPDF")


def register_local_print_routes(app: FastAPI) -> None:
    sessions: dict[str, PrintSession] = {}
    write = [Depends(_csrf)]

    def existing(request: Request, guest: dict, token: str | None) -> PrintSession:
        profile = _required_profile(request)
        session = sessions.get(guest["guest_id"])
        if (session is None or not token or not secrets.compare_digest(session.token, token)
                or session.profile != profile or session.closed or session.expires <= monotonic()):
            raise HTTPException(403, "Start a new print session to authorize this printer.")
        if session.busy or session.uncertain:
            raise HTTPException(409, "Check the printer queue before starting another job.")
        return session

    @app.get("/api/v1/local-print")
    async def local_print_status(request: Request) -> dict:
        profile = _profile_for(request)
        return {"printer": profile.printer if profile else None}

    @app.post("/api/v1/local-print/authorize", dependencies=write)
    async def authorize_local_print(body: ConfirmPrinter, request: Request, guest: dict = Depends(_guest)) -> dict:
        profile = _required_profile(request)
        now = monotonic()
        for owner, session in tuple(sessions.items()):
            if session.expires <= now and not session.busy:
                del sessions[owner]
        owner = guest["guest_id"]
        prior = sessions.get(owner)
        if prior and prior.busy:
            raise HTTPException(409, "Wait for the current print job to finish submitting.")
        await run_in_threadpool(_require_ready_printer, profile)
        if (prior := sessions.get(owner)) is not None and prior.busy:
            raise HTTPException(409, "Wait for the current print job to finish submitting.")
        session = PrintSession(secrets.token_urlsafe(24), profile, body.sheets, now + _PRINT_TTL, body.paper)
        sessions[owner] = session
        return {"token": session.token, "printer": profile.printer}

    @app.post("/api/v1/local-print/continue", dependencies=write)
    async def confirm_test_sheet(
        request: Request, guest: dict = Depends(_guest), x_print_token: str | None = Header(default=None),
    ) -> dict:
        session = existing(request, guest, x_print_token)
        if session.next_page != 3 or session.sheets <= 1:
            raise HTTPException(409, "Print and check both sides of the test sheet first.")
        session.checked_test = True
        return {"next_page": session.next_page}

    @app.post("/api/v1/local-print/end", dependencies=write)
    async def end_local_print(
        request: Request, guest: dict = Depends(_guest), x_print_token: str | None = Header(default=None),
    ) -> dict:
        _required_profile(request)
        owner = guest["guest_id"]
        session = sessions.get(owner)
        if session and x_print_token and secrets.compare_digest(session.token, x_print_token):
            if session.busy:
                session.closed = True
            else:
                del sessions[owner]
        return {"closed": True}

    @app.post("/api/v1/local-print/side", dependencies=write)
    async def print_side(
        request: Request, guest: dict = Depends(_guest), x_print_token: str | None = Header(default=None),
        x_print_page: int = Header(),
    ) -> dict:
        session = existing(request, guest, x_print_token)
        if x_print_page != session.next_page or session.next_page > 2 * session.sheets:
            raise HTTPException(409, "The next printable side has changed.")
        if session.next_page == 3 and not session.checked_test:
            raise HTTPException(409, "Confirm that the test sheet is aligned before continuing.")
        if any(job.busy for job in sessions.values()):
            raise HTTPException(409, "Wait for the other local print job to finish submitting.")
        session.busy = True
        try:
            data = await _receive_pdf(request)
            with TemporaryDirectory(prefix="null-priority-print-") as directory:
                path = Path(directory) / f"Null-Priority-page-{session.next_page}.pdf"
                path.write_bytes(data)
                await run_in_threadpool(_require_ready_printer, session.profile)
                if session.closed:
                    raise HTTPException(409, "The print session ended before the job was submitted.")
                await run_in_threadpool(_spool_side, session.profile, path, session.paper)
            session.next_page += 1
            session.expires = monotonic() + _PRINT_TTL
        except (OSError, subprocess.SubprocessError) as error:
            session.uncertain = True
            raise HTTPException(503, "The print result is uncertain. Check the Windows print queue before retrying.") from error
        finally:
            session.busy = False
        return {"next_page": session.next_page, "submitted": x_print_page}
