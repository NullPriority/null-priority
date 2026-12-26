"""Public deck browsing, export, follow, like, and copy routes."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response

from .deck_discovery import PORTABLE_DECK_MAX_BYTES, PUBLIC_DECK_MAX_PAGE, add_commander_art
from .request_auth import HEX_ID_32_PATTERN, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .store import StoreForbidden, StoreNotFound


def _uncached_public_deck_response(request: Request) -> None:
    request.state.private_response = True


def _public_deck_viewer(request: Request, runtime=Depends(_runtime)) -> str | None:
    token = _bearer(request)
    if not token:
        return None
    try:
        return runtime.store.authenticate(token)["guest_id"]
    except StoreForbidden:
        return None


def _register_public_deck_browse_routes(
    app: FastAPI,
    catalog_card_details: Callable[[Any, Any], Any],
    limit_fn: Callable[[], int],
) -> None:
    @app.get("/api/v1/public/decks", dependencies=[Depends(_uncached_public_deck_response)])
    def public_decks(
        query: str = Query(default="", max_length=200),
        page: int = Query(default=1, ge=1, le=PUBLIC_DECK_MAX_PAGE),
        bracket: int | None = Query(default=None, ge=1, le=5),
        creator: str = Query(default="", max_length=200),
        facets: bool = Query(default=False),
        commander: str = Query(default="", max_length=200),
        alphabetical: bool = Query(default=False),
        most_liked: bool = Query(default=False),
        runtime=Depends(_runtime),
    ):
        result = runtime.store.public_decks(
            query, page, bracket=bracket, creator=creator, facets=facets, commander=commander,
            alphabetical=alphabetical, most_liked=most_liked,
        )
        add_commander_art(result["decks"], runtime.card_db)
        return result

    @app.get("/api/v1/public/decks/{deck_id}", dependencies=[Depends(_uncached_public_deck_response)])
    def public_deck(
        deck_id: str = Path(pattern=HEX_ID_32_PATTERN),
        workspace: bool = Query(default=False),
        viewer_id: str | None = Depends(_public_deck_viewer),
        runtime=Depends(_runtime),
    ):
        try:
            result = runtime.store.public_deck(
                deck_id, viewer_id=viewer_id, include_revisions=workspace,
                token_catalog=runtime.card_db if workspace else None,
            )
            if workspace and (deck := result["deck"]):
                result["card_details"] = catalog_card_details(
                    runtime.card_db, (entry["name"] for entry in deck["entries"]),
                )
            return result
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    @app.get("/api/v1/public/decks/{deck_id}/export", dependencies=[Depends(_uncached_public_deck_response)])
    def export_deck(deck_id: str = Path(pattern=HEX_ID_32_PATTERN), runtime=Depends(_runtime)) -> Response:
        payload = runtime.store.public_deck_export(deck_id)
        if payload is None:
            raise HTTPException(404, "This deck revision is no longer public.")
        if len(payload) > limit_fn():
            raise HTTPException(413, "This revision exceeds the portable deck file size limit.")
        return Response(payload, media_type="application/json", headers={
            "Content-Disposition": f'attachment; filename="null-priority-deck-{deck_id}.json"',
            "X-Content-Type-Options": "nosniff",
        })


def _register_public_deck_social_routes(app: FastAPI) -> None:
    @app.put("/api/v1/public/decks/{deck_id}/follow", dependencies=[Depends(_csrf)])
    def follow_public_deck(
        deck_id: str = Path(pattern=HEX_ID_32_PATTERN), guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            return {"following": runtime.store.set_public_deck_follow(guest["guest_id"], deck_id, following=True)}
        except (StoreNotFound, StoreForbidden) as exc:
            raise _translate_store_error(exc) from exc

    @app.delete("/api/v1/public/decks/{deck_id}/follow", dependencies=[Depends(_csrf)])
    def unfollow_public_deck(
        deck_id: str = Path(pattern=HEX_ID_32_PATTERN), guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        return {"following": runtime.store.set_public_deck_follow(guest["guest_id"], deck_id, following=False)}

    @app.put("/api/v1/public/decks/{deck_id}/like", dependencies=[Depends(_csrf)])
    def like_public_deck(
        deck_id: str = Path(pattern=HEX_ID_32_PATTERN), guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            return {"liked": runtime.store.set_public_deck_like(guest["guest_id"], deck_id, liked=True)}
        except (StoreNotFound, StoreForbidden) as exc:
            raise _translate_store_error(exc) from exc

    @app.delete("/api/v1/public/decks/{deck_id}/like", dependencies=[Depends(_csrf)])
    def unlike_public_deck(
        deck_id: str = Path(pattern=HEX_ID_32_PATTERN), guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        return {"liked": runtime.store.set_public_deck_like(guest["guest_id"], deck_id, liked=False)}


def _register_followed_deck_routes(
    app: FastAPI,
    catalog_card_details: Callable[[Any, Any], Any],
) -> None:
    @app.get("/api/v1/me/deck-likes", dependencies=[Depends(_uncached_public_deck_response)])
    def liked_decks(guest=Depends(_guest), runtime=Depends(_runtime)):
        decks = runtime.store.followed_decks(guest["guest_id"], liked=True)
        add_commander_art([entry["deck"] for entry in decks if entry["deck"] is not None], runtime.card_db)
        return {"decks": decks}

    @app.get("/api/v1/me/deck-follows")
    def followed_decks(guest=Depends(_guest), runtime=Depends(_runtime)):
        decks = runtime.store.followed_decks(guest["guest_id"])
        add_commander_art([entry["deck"] for entry in decks if entry["deck"] is not None], runtime.card_db)
        return {"decks": decks}

    @app.get("/api/v1/me/deck-follows/{lineage_id}/revisions/{revision_id}",
             dependencies=[Depends(_uncached_public_deck_response)])
    def followed_revision(
        lineage_id: str = Path(pattern=HEX_ID_32_PATTERN), revision_id: str = Path(pattern=HEX_ID_32_PATTERN),
        guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            deck = runtime.store.followed_deck_revision(guest["guest_id"], lineage_id, revision_id)
            return {"deck": deck, "card_details": catalog_card_details(
                runtime.card_db, (entry["name"] for entry in deck["entries"]),
            )}
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    @app.post("/api/v1/me/deck-follows/{lineage_id}/revisions/{revision_id}/copy", status_code=201,
              dependencies=[Depends(_csrf)])
    def copy_followed_revision(
        lineage_id: str = Path(pattern=HEX_ID_32_PATTERN), revision_id: str = Path(pattern=HEX_ID_32_PATTERN),
        guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            deck = runtime.store.copy_followed_deck_revision(guest["guest_id"], lineage_id, revision_id)
            add_commander_art([deck], runtime.card_db)
            return {"deck": deck}
        except (StoreNotFound, StoreForbidden) as exc:
            raise _translate_store_error(exc) from exc

    @app.post("/api/v1/public/decks/{deck_id}/copy", status_code=201, dependencies=[Depends(_csrf)])
    def copy_public_deck(
        deck_id: str = Path(pattern=HEX_ID_32_PATTERN), guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            deck = runtime.store.copy_public_deck(guest["guest_id"], deck_id)
            add_commander_art([deck], runtime.card_db)
            return {"deck": deck}
        except (StoreNotFound, StoreForbidden) as exc:
            raise _translate_store_error(exc) from exc


def register_public_deck_routes(
    app: FastAPI,
    catalog_card_details: Callable[[Any, Any], Any],
    *,
    max_export_bytes_fn: Callable[[], int] | None = None,
) -> None:
    """Register public deck discovery, export, follow, like, and copy routes."""
    limit_fn = max_export_bytes_fn or (lambda: PORTABLE_DECK_MAX_BYTES)
    _register_public_deck_browse_routes(app, catalog_card_details, limit_fn)
    _register_public_deck_social_routes(app)
    _register_followed_deck_routes(app, catalog_card_details)
