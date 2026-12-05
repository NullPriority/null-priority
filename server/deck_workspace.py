"""Owner-only library editing against the active, pinned card catalog."""

import asyncio
from datetime import date
import json
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response
from pydantic import Field, ValidationError, model_validator

from quorune import DeckLoader, deck_list_fingerprint, parse_deck_text
from quorune import deck as deck_sources
from quorune.deck import (
    DeckBoard, DeckDefinition, DeckEntry, DeckParseError, MoxfieldFetchError, QUANTITY_RE,
    is_moxfield_source,
)
from quorune.deck_imports import DeckImportError, fetch_public_deck, public_deck_source
from quorune.record import database_fingerprint

from .codex_deck_review import deck_advice_prompt, resolve_deck_review
from .deck_artwork import ArtworkCarry, ArtworkConflict, ArtworkNotFound
from .deck_discovery import (
    PORTABLE_DECK_MAX_BYTES, PUBLIC_DECK_MAX_PAGE, PUBLICATION_NOTE_LIMIT, DeckPublicationKind, add_commander_art,
)
from .deck_primers import PrimerVisibility
from .deck_readiness import assess_deck, compact_deck_preflight
from .deck_tokens import deck_tokens
from .deck_share import register_deck_share_routes
from .permissions import has_permission, require_live_permission
from .profile_metrics import DeckPerformance
from .request_auth import StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .store import StoreConflict, StoreForbidden, StoreNotFound


class WorkspaceEntry(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(ge=1, le=2**31 - 1, strict=True)
    board: DeckBoard
    tags: list[str] = Field(default_factory=list)
    printing: dict[str, Any] | None = None
    token_oracle_id: str | None = Field(default=None, pattern=r"^[0-9a-f-]{36}$")


class WorkspaceTokenList(StrictModel):
    names: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(max_length=2000)


class WorkspaceOrigin(StrictModel):
    source_url: str | None = Field(default=None, max_length=500)
    format: str | None = Field(default=None, max_length=40)


class WorkspaceDraft(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    entries: list[WorkspaceEntry] = Field(max_length=2000)
    previous_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    origin: WorkspaceOrigin | None = None


class WorkspaceArtworkSelection(StrictModel):
    deck_revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    artwork_revision: str = Field(pattern=r"^[0-9a-f]{32}$")


class WorkspacePublication(StrictModel):
    kind: DeckPublicationKind | None
    note: str = Field(default="", max_length=PUBLICATION_NOTE_LIMIT)


class WorkspacePrimerUpdate(StrictModel):
    markdown: str = Field(max_length=24000)
    visibility: PrimerVisibility = "public"


class WorkspaceSave(WorkspaceDraft):
    public: bool | None = Field(default=None, strict=True)
    publication: WorkspacePublication | None = None
    bracket: int | None = Field(default=None, strict=True, ge=1, le=5)
    primer: WorkspacePrimerUpdate | None = None
    carry_artwork: WorkspaceArtworkSelection | None = None

    @model_validator(mode="after")
    def artwork_source_required(self):
        if self.carry_artwork is not None and self.previous_id is None:
            raise ValueError("Carry artwork from an existing saved revision")
        return self


class WorkspacePrimer(StrictModel):
    markdown: str = Field(max_length=24000)


class WorkspaceCodexRequest(WorkspaceDraft):
    brief: str = Field(default="", max_length=2000)


class WorkspaceImport(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    text: str = Field(default="", max_length=100_000)
    source_url: str = Field(default="", max_length=500)
    entries: list[WorkspaceEntry] | None = Field(default=None, max_length=2000)
    origin: WorkspaceOrigin | None = None

    @model_validator(mode="after")
    def exactly_one_source(self):
        if sum((bool(self.text.strip()), bool(self.source_url.strip()), self.entries is not None)) != 1:
            raise ValueError("Provide a pasted list, a public deck link, or a Null Priority deck file")
        if self.origin is not None and self.entries is None:
            raise ValueError("Deck file metadata requires structured entries")
        return self


def _loader(runtime):
    return DeckLoader(runtime.card_db, cache_dir=runtime.settings.game_root.parent / "deck-cache")


def _draft_definition(
    runtime, owner: str, body: WorkspaceDraft, *, prior: DeckDefinition | None = None,
) -> tuple[DeckDefinition, DeckDefinition | None]:
    name = body.name.strip()
    if not name:
        raise ValueError("Enter a deck name")
    if body.previous_id and prior is None:
        prior = runtime.store.saved_deck(owner, body.previous_id)
    entries = []
    for row in body.entries:
        entry = DeckEntry.from_dict(row.model_dump(exclude_none=True))
        entry.name = entry.name.strip()
        if not entry.name:
            raise ValueError("Enter a name for every card before saving")
        entry.tags = list(dict.fromkeys(tag.strip() for tag in entry.tags if tag.strip()))
        if entry.token_oracle_id:
            try:
                token = runtime.card_db.by_oracle_id(entry.token_oracle_id)
            except KeyError as exc:
                raise ValueError("Unknown token variant") from exc
            if entry.board != "tokens" or token.layout not in {"token", "double_faced_token"} or token.name != entry.name:
                raise ValueError("The selected token variant does not match this entry")
        entries.append(entry)
    metadata = dict(prior.metadata) if prior else {}
    metadata.pop("format_legality", None)
    source = prior.source if prior else "browser-editor"
    if body.origin is not None:
        source = _import_origin(body.origin, metadata)
    deck = DeckDefinition(name, entries, list(dict.fromkeys(row.name for row in entries if row.board == "commander")),
                          source=source, metadata=metadata)
    return deck, prior


def _import_origin(origin: WorkspaceOrigin, metadata: dict) -> str:
    source = (origin.source_url or "").strip()
    metadata.pop("import_provider", None)
    metadata.pop("format", None)
    if source:
        provider = ("moxfield", "") if is_moxfield_source(source) else public_deck_source(source)
        if provider is None:
            raise ValueError("Deck file source must be a public Moxfield, Archidekt, or TappedOut link")
        metadata["import_provider"] = provider[0]
    if format_name := (origin.format or "").strip():
        metadata["format"] = format_name.casefold()
    return source or "browser-editor"


def _import_definition(runtime, body: WorkspaceImport) -> DeckDefinition:
    if body.entries is not None:
        deck, _ = _draft_definition(runtime, "", WorkspaceDraft(name=body.name, entries=body.entries, origin=body.origin))
        return deck
    loader = _loader(runtime)
    name, url = body.name.strip(), body.source_url.strip()
    if url:
        if is_moxfield_source(url):
            deck = deck_sources.fetch_moxfield_deck(url, cache_dir=loader.cache_dir)
        elif public_deck_source(url):
            deck = fetch_public_deck(url, cache_dir=loader.cache_dir)
        else:
            raise ValueError("Enter a public Moxfield, Archidekt, or TappedOut deck link")
        deck.name = deck.name.strip()[:100] or name
        try:
            loader.resolve_names(deck)
        except DeckParseError:
            # Keep unresolved URLs editable. The coverage request identifies missing cards.
            pass
        return deck
    quantities = [int(match["qty"]) for line in body.text.splitlines() if (match := QUANTITY_RE.match(line))]
    if sum(quantities) > 10000:
        raise ValueError("The pasted list exceeds the supported import size")
    definition = parse_deck_text(body.text, name=name or "Imported deck", source="browser-editor")
    loader.resolve_names(definition)
    return definition


def _validate_commander(
    loader: DeckLoader, deck: DeckDefinition, *, as_of: date | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    loader.resolve_names(deck)
    return (
        loader.validate_commander_deck(deck, check_legality=False),
        loader.commander_legality_issues(deck, as_of=as_of),
    )


def _revision_view(revision: int, deck: DeckDefinition) -> dict[str, Any]:
    return {
        "revision": revision,
        "deck": {
            "name": deck.name,
            "commanders": deck.commanders,
            "entries": [entry.to_dict() for entry in deck.entries],
        },
    }


def _revision_legality(loader: DeckLoader, deck: DeckDefinition, revision: int, checked_on: date) -> dict[str, Any]:
    try:
        construction, legality = _validate_commander(loader, deck, as_of=checked_on)
    except (KeyError, ValueError) as exc:
        return {"revision": revision, "available": False, "issues": [], "problem": str(exc)}
    return {
        "revision": revision,
        "available": True,
        "issues": [*construction, *(issue["message"] for issue in legality)],
    }


def _check_definition(runtime, owner: str, body: WorkspaceDraft, *, coverage: bool = False):
    deck, prior = _draft_definition(runtime, owner, body)
    checked_revision = None
    if prior is not None and body.previous_id is not None:
        prior.metadata.pop("format_legality", None)
        if prior.to_dict() == deck.to_dict():
            checked_revision = (owner, body.previous_id)
    try:
        issues, legality = _validate_commander(_loader(runtime), deck)
    except DeckParseError as exc:
        if not coverage:
            raise
        return {"issues": [str(exc)], "legality_issues": [], "preflight": None}
    if issues or legality:
        preflight = None
        if coverage:
            report = assess_deck(runtime.card_db, deck, retained_snapshots=runtime.retained_card_databases)
            preflight = compact_deck_preflight(report, workspace_entries=deck.entries)
        return {"issues": issues, "legality_issues": legality, "preflight": preflight}
    if checked_revision is not None:
        preflight = runtime.room_rules.check_saved_deck(
            checked_revision, deck, retained_snapshots=runtime.retained_card_databases,
        )
    else:
        preflight, _prepared = runtime.room_rules.review_deck(deck, retained_snapshots=runtime.retained_card_databases)
    return {
        "issues": [],
        "legality_issues": [],
        "preflight": compact_deck_preflight(preflight, workspace_entries=deck.entries),
    }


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


def register_deck_workspace_routes(app: FastAPI, card_summary) -> None:
    def catalog_card_details(card_db, names):
        details = {}
        for name in dict.fromkeys(names):
            try:
                details[name] = card_summary(card_db.lookup(name, fuzzy=False))
            except KeyError:
                # A draft may contain a name the catalog cannot resolve.
                pass
        return details

    register_deck_share_routes(app)

    @app.get("/api/v1/me/decks/{deck_id}/primer")
    def saved_primer(deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"), guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            return runtime.store.saved_deck_primer(guest["guest_id"], deck_id)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    @app.put("/api/v1/me/decks/{deck_id}/primer", dependencies=[Depends(_csrf)])
    def save_primer(body: WorkspacePrimerUpdate, deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"),
                    guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            return runtime.store.saved_deck_primer(guest["guest_id"], deck_id, {
                "markdown": body.markdown.rstrip(), "visibility": body.visibility,
            })
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    @app.get("/api/v1/me/deck-editor/codex")
    def codex_options(guest=Depends(_guest), runtime=Depends(_runtime)):
        enabled = runtime.codex_lobby.provider is not None
        guest_id = guest["guest_id"]
        return {
            "review": enabled and has_permission(runtime.store, guest_id, "deck.codex_review"),
            "primer": enabled and has_permission(runtime.store, guest_id, "deck.codex_primer"),
        }

    @app.post("/api/v1/me/deck-editor/codex/{purpose}", dependencies=[Depends(_csrf)])
    async def codex_advice(purpose: Literal["review", "primer"], body: WorkspaceCodexRequest, request: Request,
                           guest=Depends(_guest), runtime=Depends(_runtime)):
        owner = guest["guest_id"]
        token = _bearer(request) or ""
        permission = "deck.codex_review" if purpose == "review" else "deck.codex_primer"

        def authorize():
            require_live_permission(runtime.store, owner, token, permission)

        def prompt_for_deck():
            authorize()
            saved_bracket = None
            previous = None
            if body.previous_id:
                summary, previous, _primer = runtime.store.saved_deck_workspace(owner, body.previous_id)
                if summary.get("archived"):
                    raise StoreNotFound("Saved deck not found")
                saved_bracket = summary.get("bracket")
            deck, _ = _draft_definition(runtime, owner, body, prior=previous)
            loader = _loader(runtime)
            return deck, deck_advice_prompt(loader, deck, body.brief.strip(), purpose, saved_bracket)

        try:
            deck, prompt = await asyncio.to_thread(prompt_for_deck)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        field = "review" if purpose == "review" else "markdown"
        schema = {"type": "object", "properties": {field: {"type": "string"}},
                  "required": [field], "additionalProperties": False}
        result = await runtime.codex_lobby.deck_advice(prompt=prompt, schema=schema, authorize=authorize)
        await asyncio.to_thread(authorize)
        try:
            if purpose == "review":
                return await asyncio.to_thread(resolve_deck_review, result, _loader(runtime), deck)
            primer = WorkspacePrimer.model_validate(result)
            if not primer.markdown.strip():
                raise ValueError("Empty primer")
            return primer
        except (ValidationError, ValueError) as exc:
            raise HTTPException(502, "Codex returned an unusable deck result. Try again.") from exc

    _register_public_deck_routes(app, catalog_card_details)

    @app.get("/api/v1/me/decks/{deck_id}/performance")
    def deck_performance(
        deck_id: str, response: Response, guest=Depends(_guest), runtime=Depends(_runtime),
    ) -> DeckPerformance:
        response.headers["Cache-Control"] = "no-store"
        try:
            return runtime.profile_metrics.deck_performance(guest["guest_id"], deck_id)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    @app.get("/api/v1/me/deck-editor/search")
    def search_cards(
        query: str = Query(min_length=2, max_length=200),
        _guest_session=Depends(_guest),
        runtime=Depends(_runtime),
    ):
        return {"cards": [{"name": card.name, **card_summary(card)}
                          for card in runtime.card_db.search_card_names(query)]}

    @app.get("/api/v1/me/decks/{deck_id}/previous-revision")
    def previous_revision(
        deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"), workspace: bool = False,
        guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            pair = runtime.store.saved_deck_revision_pair(guest["guest_id"], deck_id, include_archived=workspace)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
        if pair is None:
            return {"previous": None}
        revision, previous, current, primer_changed = pair
        return {
            "previous": _revision_view(revision, previous), "current": _revision_view(revision + 1, current),
            **({"primer_changed": primer_changed} if workspace else {}),
        }

    @app.get("/api/v1/me/decks/{deck_id}/previous-revision/legality")
    def previous_revision_legality(
        deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"), guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            pair = runtime.store.saved_deck_revision_pair(guest["guest_id"], deck_id)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
        if pair is None:
            return {"comparison": None}
        revision, previous, current, _ = pair
        loader = _loader(runtime)
        checked_on = date.today()
        return {"comparison": {
            "catalog": database_fingerprint(loader.card_db)["metadata_hash"],
            "checked_on": checked_on.isoformat(),
            "previous": _revision_legality(loader, previous, revision, checked_on),
            "current": _revision_legality(loader, current, revision + 1, checked_on),
        }}

    @app.post("/api/v1/me/decks/draft", dependencies=[Depends(_csrf)])
    def save_draft(body: WorkspaceSave, guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            owner = guest["guest_id"]
            deck, prior = _draft_definition(runtime, owner, body)
            carry = None
            if body.carry_artwork is not None:
                assert prior is not None
                carry = ArtworkCarry.from_decks(
                    body.carry_artwork.deck_revision, body.carry_artwork.artwork_revision, runtime.card_db, prior, deck,
                )
            publication = body.publication
            primer = body.primer
            saved = runtime.store.save_library_deck(
                owner, deck, fingerprint=deck_list_fingerprint(deck), previous_id=body.previous_id, artwork_carry=carry,
                public=True if body.previous_id is None and body.public is None else body.public, publication={"kind": publication.kind, "note": publication.note.strip()}
                if publication is not None else None,
                bracket=body.bracket, update_bracket="bracket" in body.model_fields_set,
                primer={"markdown": primer.markdown.rstrip(), "visibility": primer.visibility}
                if primer is not None else None,
            )
            add_commander_art([saved], runtime.card_db)
            outcome = saved.pop("artwork_carry", None)
            return {
                "deck": saved, "definition": deck.to_dict(),
                **({"artwork_carry": outcome} if outcome is not None else {}),
            }
        except (ArtworkConflict, ArtworkNotFound):
            raise
        except (StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/v1/me/deck-editor/tokens", dependencies=[Depends(_csrf)])
    async def related_tokens(body: WorkspaceTokenList, request: Request, guest=Depends(_guest), runtime=Depends(_runtime)):
        return await deck_tokens(runtime.card_db, request.app.state.images, body.names, card_summary)

    @app.post("/api/v1/me/deck-editor/import", dependencies=[Depends(_csrf)])
    async def import_list(body: WorkspaceImport, _guest_session=Depends(_guest), runtime=Depends(_runtime)):
        try:
            def load():
                deck = _import_definition(runtime, body)
                details = catalog_card_details(runtime.card_db, (entry.name for entry in deck.entries))
                return {"deck": deck.to_dict(), "card_details": details}

            return await asyncio.to_thread(load)
        except (KeyError, ValueError, MoxfieldFetchError, DeckImportError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/v1/me/deck-editor/check", dependencies=[Depends(_csrf)])
    async def check_list(body: WorkspaceDraft, coverage: bool = False, guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            return await asyncio.to_thread(_check_definition, runtime, guest["guest_id"], body, coverage=coverage)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


def _register_public_deck_routes(app: FastAPI, catalog_card_details) -> None:
    @app.get("/api/v1/public/decks", dependencies=[Depends(_uncached_public_deck_response)])
    def public_decks(
        query: str = Query(default="", max_length=200),
        page: int = Query(default=1, ge=1, le=PUBLIC_DECK_MAX_PAGE),
        bracket: int | None = Query(default=None, ge=1, le=5),
        creator: str = Query(default="", max_length=200),
        facets: bool = Query(default=False),
        runtime=Depends(_runtime),
    ):
        result = runtime.store.public_decks(query, page, bracket=bracket, creator=creator, facets=facets)
        add_commander_art(result["decks"], runtime.card_db)
        return result

    @app.get("/api/v1/public/decks/{deck_id}", dependencies=[Depends(_uncached_public_deck_response)])
    def public_deck(
        deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"),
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
    def export_deck(deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"), runtime=Depends(_runtime)) -> Response:
        payload = runtime.store.public_deck_export(deck_id)
        if payload is None:
            raise HTTPException(404, "This deck revision is no longer public.")
        if len(payload) > PORTABLE_DECK_MAX_BYTES:
            raise HTTPException(413, "This revision exceeds the portable deck file size limit.")
        return Response(payload, media_type="application/json", headers={
            "Content-Disposition": f'attachment; filename="null-priority-deck-{deck_id}.json"',
            "X-Content-Type-Options": "nosniff",
        })

    @app.put("/api/v1/public/decks/{deck_id}/follow", dependencies=[Depends(_csrf)])
    def follow_public_deck(
        deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"), guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            return {"following": runtime.store.set_public_deck_follow(guest["guest_id"], deck_id, following=True)}
        except (StoreNotFound, StoreForbidden) as exc:
            raise _translate_store_error(exc) from exc

    @app.delete("/api/v1/public/decks/{deck_id}/follow", dependencies=[Depends(_csrf)])
    def unfollow_public_deck(
        deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"), guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        return {"following": runtime.store.set_public_deck_follow(guest["guest_id"], deck_id, following=False)}

    @app.get("/api/v1/me/deck-follows")
    def followed_decks(guest=Depends(_guest), runtime=Depends(_runtime)):
        decks = runtime.store.followed_decks(guest["guest_id"])
        add_commander_art([entry["deck"] for entry in decks if entry["deck"] is not None], runtime.card_db)
        return {"decks": decks}

    @app.get("/api/v1/me/deck-follows/{lineage_id}/revisions/{revision_id}",
             dependencies=[Depends(_uncached_public_deck_response)])
    def followed_revision(
        lineage_id: str = Path(pattern=r"^[0-9a-f]{32}$"), revision_id: str = Path(pattern=r"^[0-9a-f]{32}$"),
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
        lineage_id: str = Path(pattern=r"^[0-9a-f]{32}$"), revision_id: str = Path(pattern=r"^[0-9a-f]{32}$"),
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
        deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"), guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            deck = runtime.store.copy_public_deck(guest["guest_id"], deck_id)
            add_commander_art([deck], runtime.card_db)
            return {"deck": deck}
        except (StoreNotFound, StoreForbidden) as exc:
            raise _translate_store_error(exc) from exc
