"""Read-only Commander precon browsing and Save-as-My-Deck routes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import Depends, FastAPI, Path, Query
from pydantic import Field

from quorune import CardDatabase, deck_list_fingerprint

from .deck_discovery import add_commander_art
from .request_auth import StrictModel, _csrf, _guest, _runtime, _translate_store_error
from .store_errors import StoreForbidden, StoreNotFound


class CopyPreconRequest(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)


def _card_details(
    card_db: CardDatabase,
    names: Any,
    card_summary: Callable[[Any], dict[str, Any]],
) -> dict[str, Any]:
    details: dict[str, Any] = {}
    for name in dict.fromkeys(names):
        try:
            details[name] = card_summary(card_db.lookup(name, fuzzy=False))
        except KeyError:
            continue
    return details


def register_precon_routes(app: FastAPI, card_summary: Callable[[Any], dict[str, Any]]) -> None:
    """Expose immutable MTGJSON Commander precons and personal copy/fork endpoints."""

    @app.get("/api/v1/precons")
    def list_precons(
        query: str = Query(default="", max_length=200),
        set_code: str = Query(default="", max_length=20),
        year: int | None = Query(default=None, ge=1993, le=2100),
        colors: str = Query(default="", max_length=20),
        readiness: str = Query(default="", max_length=32),
        facets: bool = Query(default=False),
        runtime=Depends(_runtime),
    ) -> dict[str, Any]:
        result = runtime.precons.list_precons(
            query=query,
            set_code=set_code,
            year=year,
            colors=colors,
            readiness=readiness,
            facets=facets,
        )
        add_commander_art(result["precons"], runtime.card_db)
        return result

    @app.get("/api/v1/precons/{precon_id}")
    def get_precon(
        precon_id: str = Path(pattern=r"^[A-Za-z0-9_-]{1,120}$"),
        runtime=Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            detail = runtime.precons.precon_detail(precon_id)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
        add_commander_art([detail], runtime.card_db)
        detail["card_details"] = _card_details(
            runtime.card_db,
            (entry["name"] for entry in detail["entries"]),
            card_summary,
        )
        return detail

    @app.post("/api/v1/precons/{precon_id}/copy", status_code=201, dependencies=[Depends(_csrf)])
    def copy_precon(
        precon_id: str = Path(pattern=r"^[A-Za-z0-9_-]{1,120}$"),
        body: CopyPreconRequest | None = None,
        guest: dict[str, Any] = Depends(_guest),
        runtime=Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            cloned = runtime.precons.clone_for_player(
                precon_id,
                name=body.name if body is not None else None,
            )
            saved = runtime.store.save_library_deck(
                guest["guest_id"],
                cloned,
                fingerprint=deck_list_fingerprint(cloned),
                previous_id=None,
                public=False,
            )
        except (StoreNotFound, StoreForbidden) as exc:
            raise _translate_store_error(exc) from exc
        saved["precon_source"] = cloned.metadata.get("precon_source")
        add_commander_art([saved], runtime.card_db)
        return {"deck": saved}
