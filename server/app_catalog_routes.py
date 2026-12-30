from __future__ import annotations

from functools import partial
from pathlib import Path
import re
import secrets
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.staticfiles import NotModifiedResponse
from .browser_compression import browser_file

from quorune.card_printing import CardPrinting
from quorune.runtime import GameActorClosed, GameActorUnavailable

from .data import CardImageCache, IMAGE_SIZES, ManagedScryfallData
from .request_auth import PrivateResponseHeaders, TAB_HEADER_NAME
from .request_body_limit import RequestBodyLimit


def install_app_middleware_and_handlers(
    app: FastAPI,
    allowed_origins: tuple[str, ...],
) -> None:
    app.add_middleware(PrivateResponseHeaders)
    app.add_middleware(RequestBodyLimit)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(allowed_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-NP-Decision-Timing", "X-Commander-Preload", TAB_HEADER_NAME],
    )

    @app.exception_handler(GameActorUnavailable)
    @app.exception_handler(GameActorClosed)
    async def game_temporarily_unavailable(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": {
            "code": "game_recovery_required",
            "message": "The match is recovering. An unacknowledged move can be retried with the same command ID.",
        }})

    from .site_controls import CreationLimit

    @app.exception_handler(CreationLimit)
    async def creation_limit(request: Request, exc: CreationLimit) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content={"detail": str(exc)},
            headers={"Retry-After": str(exc.seconds), "Cache-Control": "no-store"},
        )


async def _serve_card_image(
    oracle_prefix: str,
    request: Request,
    *,
    face: int,
    size: str,
    printing: str | None,
    edition: str | None,
    collector: str | None,
    language: str | None,
    token_name: str | None,
    token_art: str | None,
    fallback: bool,
    preview: bool,
    preview_width: Literal["488", "976"],
) -> FileResponse:
    if not re.fullmatch(r"[0-9a-fA-F-]{8,36}", oracle_prefix) and not (oracle_prefix == "token" and token_name):
        raise HTTPException(status_code=404, detail="Unknown card image")
    if face < 0 or face > 9 or size not in IMAGE_SIZES:
        raise HTTPException(status_code=422, detail="Unsupported card image variant")
    images: CardImageCache = request.app.state.images
    load_image = images.get_preview if preview else images.get
    if preview and preview_width == "976":
        load_image = partial(images.get_preview, width=976)
    used_default = False
    try:
        printed = CardPrinting.from_dict({
            "scryfall_id": printing, "set_code": edition, "collector_number": collector, "language": language,
        })
        if printed is not None and oracle_prefix == "token":
            raise KeyError("A selected printing requires a card identifier")
        if printed is None and token_name:
            path, media_type = await load_image(
                oracle_prefix, face=face, size=size, token_name=token_name, token_art=token_art,
            )
        elif printed is None:
            path, media_type = await load_image(oracle_prefix, face=face, size=size)
        else:
            try:
                path, media_type = await load_image(oracle_prefix, face=face, size=size, printing=printed)
            except (KeyError, OSError, ValueError):
                if not fallback:
                    raise
                path, media_type = await load_image(oracle_prefix, face=face, size=size)
                used_default = True
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    # A lower-resolution rescue should not pin a transient outage to the
    # full-size request for the rest of the year.
    reduced = preview and preview_width == "976" and size == "png" and bool(
        re.match(r"^[0-9]+-(?:normal|large)[.-]", path.name)
    )
    if used_default or reduced or (preview and CardImageCache.is_legacy_printing(printed)):
        cache_control = "public, max-age=300"
    elif token_name:
        cache_control = "public, max-age=86400"
    else:
        cache_control = "public, max-age=31536000, immutable"
    return FileResponse(
        path,
        media_type=media_type,
        headers={"Cache-Control": cache_control},
    )


def register_catalog_routes(
    app: FastAPI,
    *,
    build_id: str,
    static_dir: Path,
    system_refresh_token: str | None,
    show_campaign: bool = False,
) -> None:
    @app.get("/api/v1/health")
    async def health(request: Request) -> dict[str, str]:
        data: ManagedScryfallData = request.app.state.data
        return {
            "status": "ok" if data.ready else "starting",
            "authority": "server",
            "protocol": "3.0",
            "build": build_id,
        }

    @app.get("/api/v1/system")
    async def system_status(request: Request) -> dict[str, Any]:
        data: ManagedScryfallData = request.app.state.data
        images: CardImageCache = request.app.state.images
        runtime = getattr(request.app.state, "runtime", None)
        native_matches = runtime is not None and await runtime.native_games.profile_available()
        return {
            "server": "ready" if data.ready else "starting",
            "protocol": "3.0",
            "build": build_id,
            "card_data": data.status(),
            "images": {
                "mode": "local_on_demand_cache",
                "downloaded": images.downloaded,
                "ready": data.ready,
            },
            "browser": {
                "served_by_server": (static_dir / "index.html").is_file(),
                "show_campaign": show_campaign,
                **({"native_matches": True} if native_matches else {}),
                **({"native_priority_controls": True}
                   if native_matches and runtime.native_games.priority_controls_available else {}),
            },
        }

    @app.post("/api/v1/system/refresh", status_code=202)
    async def refresh_system(request: Request) -> dict[str, Any]:
        authorization = request.headers.getlist("authorization")
        scheme, _, credential = authorization[0].partition(" ") if len(authorization) == 1 else ("", "", "")
        if system_refresh_token is None or scheme.lower() != "bearer" or not secrets.compare_digest(
            credential.encode("utf-8"), system_refresh_token.encode("ascii"),
        ):
            raise HTTPException(status_code=403, detail="Operator authorization required")
        data: ManagedScryfallData = request.app.state.data
        if not data.enabled:
            raise HTTPException(status_code=409, detail="Automatic card-data updates are disabled")
        data.request_refresh()
        return {"accepted": True, "card_data": data.status()}

    @app.get("/api/v1/cards/{oracle_prefix}/image")
    async def card_image(
        oracle_prefix: str,
        request: Request,
        face: int = 0,
        size: str = "normal",
        printing: str | None = Query(default=None, max_length=36),
        edition: str | None = Query(default=None, max_length=16),
        collector: str | None = Query(default=None, max_length=25),
        language: str | None = Query(default=None, max_length=12),
        token_name: str | None = Query(default=None, min_length=1, max_length=160),
        token_art: str | None = Query(default=None, pattern=r"^[0-9a-f]{24}$"),
        fallback: bool = False,
        preview: bool = False,
        preview_width: Literal["488", "976"] = "488",
    ) -> FileResponse:
        return await _serve_card_image(
            oracle_prefix, request, face=face, size=size, printing=printing, edition=edition,
            collector=collector, language=language, token_name=token_name, token_art=token_art,
            fallback=fallback, preview=preview, preview_width=preview_width,
        )


def register_browser_shell(
    app: FastAPI,
    *,
    static_dir: Path,
    proxy_showcase_dir: Path | None,
) -> None:
    if proxy_showcase_dir is not None:
        app.mount("/proxies", StaticFiles(directory=proxy_showcase_dir, html=True), name="proxy-showcases")

    from . import release_runtime

    def roots() -> tuple[Path, ...]:
        owner = release_runtime.current
        return owner.browser_roots if owner and owner.browser_roots else (static_dir,)

    class BrowserAssets(StaticFiles):
        def file_response(self, full_path, stat_result, scope, status_code=200):
            headers = Headers(scope=scope)
            response = browser_file(full_path, headers, stat_result=stat_result, status_code=status_code)
            if self.is_not_modified(response.headers, headers):
                return NotModifiedResponse(response.headers)
            return response

        def lookup_path(self, path: str):
            # Each lookup sees one immutable tuple. Old lazy imports keep their hashed URLs.
            for root in roots():
                result = StaticFiles(directory=root / "assets", check_dir=False).lookup_path(path)
                if result[1] is not None:
                    return result
            return "", None

    index_path = static_dir / "index.html"
    assets_path = static_dir / "assets"
    if index_path.is_file():
        if assets_path.is_dir():
            app.mount("/assets", BrowserAssets(directory=assets_path), name="browser-assets")

        @app.get("/{browser_path:path}", include_in_schema=False)
        async def browser_application(browser_path: str, request: Request) -> FileResponse:
            if browser_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Unknown API route")
            root = roots()[0].resolve()
            index_path = root / "index.html"
            candidate = (root / browser_path).resolve()
            if candidate != root and root in candidate.parents and candidate.is_file() and candidate != index_path.resolve():
                return browser_file(candidate, request.headers)
            # The static shell contains no user data. Keep the signed browser
            # payload intact through proxies, including the /tabletop fallback.
            headers = {"Cache-Control": "public, no-cache, no-transform"}
            # Only the bare landing URL is a standalone public page. The
            # shell also handles invite links, user routes and unknown paths.
            if browser_path or request.url.query:
                headers["X-Robots-Tag"] = "noindex"
            return browser_file(index_path, request.headers, headers=headers)
