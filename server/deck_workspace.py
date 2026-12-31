"""Owner-only library editing against the active, pinned card catalog."""

import asyncio
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request, Response
from pydantic import Field, field_validator, model_validator

from quorune import DeckLoader, deck_list_fingerprint, parse_deck_text
from quorune import deck as deck_sources
from quorune.deck import (
    DeckBoard, DeckDefinition, DeckEntry, DeckParseError, MoxfieldFetchError, QUANTITY_RE,
    is_moxfield_source,
)
from quorune.deck_imports import PUBLIC_DECK_SITES, DeckImportError, fetch_public_deck, public_deck_source
from quorune.record import database_fingerprint

from .card_name_search import card_details, suggest_card_names
from .deck_advice_routes import register_deck_advice_routes
from .deck_artwork import ArtworkCarry, ArtworkConflict, ArtworkNotFound
from .deck_discovery import (
    PORTABLE_DECK_MAX_BYTES, PUBLICATION_NOTE_LIMIT, DeckPublicationKind, add_commander_art,
)
from .deck_import_match import matching_imports
from .deck_primers import PrimerVisibility
from .deck_public_routes import register_public_deck_routes
from .deck_readiness import assess_deck, compact_deck_preflight, queue_checked_cards
from .deck_tokens import artwork_deck_definition, deck_tokens
from .deck_share import register_deck_share_routes
from .profile_metrics import DeckPerformance
from .request_auth import HEX_ID_32_PATTERN, HexId32, OracleUuid, Sha256Hex, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .store import StoreConflict, StoreForbidden, StoreNotFound

_MAX_PRIMER_CHARS = 64_000
DeckEditorInstance = Annotated[str | None, Header(alias="X-Deck-Editor-Instance", pattern=HEX_ID_32_PATTERN)]


class WorkspaceEntry(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(ge=1, le=2**31 - 1, strict=True)
    board: DeckBoard
    tags: list[str] = Field(default_factory=list)
    printing: dict[str, Any] | None = None
    token_oracle_id: OracleUuid | None = None


class WorkspaceTokenList(StrictModel):
    names: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(max_length=2000)


class WorkspaceOrigin(StrictModel):
    source_url: str | None = Field(default=None, max_length=500)
    format: str | None = Field(default=None, max_length=40)


class WorkspaceDraft(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    entries: list[WorkspaceEntry] = Field(max_length=2000)
    previous_id: HexId32 | None = None
    origin: WorkspaceOrigin | None = None


class WorkspaceArtworkSelection(StrictModel):
    deck_revision: Sha256Hex
    artwork_revision: HexId32


class WorkspacePublication(StrictModel):
    kind: DeckPublicationKind | None
    note: str = Field(default="", max_length=PUBLICATION_NOTE_LIMIT)


class WorkspacePrimerUpdate(StrictModel):
    markdown: str = Field(max_length=_MAX_PRIMER_CHARS)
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
    markdown: str = Field(max_length=_MAX_PRIMER_CHARS)


class WorkspaceCodexRequest(WorkspaceDraft):
    brief: str = Field(default="", max_length=2000)
    review_revision: HexId32 | None = None
    primer_draft_key: Sha256Hex | None = None
    keep_primer_as_draft: bool = Field(default=False, strict=True)
    replacement_row: int | None = Field(default=None, ge=0, lt=2000, strict=True)
    review_bracket: int | None = Field(default=None, ge=1, le=5, strict=True)
    playstyle: str = Field(default="", max_length=300)
    model: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
    reasoning_effort: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


class WorkspaceReviewDecision(StrictModel):
    package: int = Field(ge=0, lt=5, strict=True)
    decision: Literal["approved", "rejected"] | None


class WorkspaceCodexBuild(StrictModel):
    commander: str = Field(min_length=1, max_length=200)
    brief: str = Field(min_length=1, max_length=2000)
    bracket: int | None = Field(default=None, ge=1, le=5, strict=True)


_IMPORT_TEXT_LIMIT = 100_000


class WorkspaceImport(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    text: str = Field(default="", max_length=_IMPORT_TEXT_LIMIT)
    source_url: str = Field(default="", max_length=500)
    entries: list[WorkspaceEntry] | None = Field(default=None, max_length=2000)
    origin: WorkspaceOrigin | None = None

    @field_validator("text", mode="before")
    @classmethod
    def protect_oversized_import(cls, value):
        # The default length error includes the entire private export in its response.
        if isinstance(value, str) and len(value) > _IMPORT_TEXT_LIMIT:
            raise HTTPException(status_code=422, detail=f"Use at most {_IMPORT_TEXT_LIMIT:,} characters per import")
        return value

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
            raise ValueError(f"Deck file source must be a public {PUBLIC_DECK_SITES} link")
        metadata["import_provider"] = provider[0]
    if format_name := (origin.format or "").strip():
        metadata["format"] = format_name.casefold()
    return source or "browser-editor"


def _import_definition(runtime, body: WorkspaceImport, *, refresh: bool = False) -> DeckDefinition:
    if body.entries is not None:
        deck, _ = _draft_definition(runtime, "", WorkspaceDraft(name=body.name, entries=body.entries, origin=body.origin))
        return deck
    loader = _loader(runtime)
    name, url = body.name.strip(), body.source_url.strip()
    if url:
        if is_moxfield_source(url):
            deck = deck_sources.fetch_moxfield_deck(url, cache_dir=loader.cache_dir, force_refresh=refresh)
        elif public_deck_source(url):
            deck = fetch_public_deck(url, cache_dir=loader.cache_dir, force_refresh=refresh)
        else:
            raise ValueError(f"Enter a public {PUBLIC_DECK_SITES} deck link")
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
    return loader.check_commander_deck(deck, as_of=as_of)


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
        loader = _loader(runtime)
        loader.resolve_names(deck)
        issues, legality = runtime.room_rules.admission.check(loader, deck, checked_revision)
    except DeckParseError as exc:
        if not coverage:
            raise
        return {"issues": [str(exc)], "legality_issues": [], "preflight": None}
    if issues or legality:
        preflight = None
        if coverage:
            report = assess_deck(runtime.card_db, deck, retained_snapshots=runtime.retained_card_databases)
            queue_checked_cards(runtime.store.path, report)
            preflight = compact_deck_preflight(report, workspace_entries=deck.entries)
        return {"issues": issues, "legality_issues": legality, "preflight": preflight}
    if checked_revision is not None:
        preflight = runtime.room_rules.check_saved_deck(
            checked_revision, deck, retained_snapshots=runtime.retained_card_databases,
        )
    else:
        preflight, _prepared = runtime.room_rules.review_deck(deck, retained_snapshots=runtime.retained_card_databases)
    queue_checked_cards(runtime.store.path, preflight)
    return {
        "issues": [],
        "legality_issues": [],
        "preflight": compact_deck_preflight(preflight, workspace_entries=deck.entries),
    }


def _register_deck_primer_routes(app: FastAPI) -> None:
    @app.get("/api/v1/me/decks/{deck_id}/primer")
    def saved_primer(deck_id: str = Path(pattern=HEX_ID_32_PATTERN), guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            return runtime.store.saved_deck_primer(guest["guest_id"], deck_id)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    @app.put("/api/v1/me/decks/{deck_id}/primer", dependencies=[Depends(_csrf)])
    def save_primer(body: WorkspacePrimerUpdate, deck_id: str = Path(pattern=HEX_ID_32_PATTERN),
                    guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            return runtime.store.saved_deck_primer(guest["guest_id"], deck_id, {
                "markdown": body.markdown.rstrip(), "visibility": body.visibility,
            })
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc


def _register_deck_revision_routes(app: FastAPI, card_summary) -> None:
    @app.get("/api/v1/me/decks/{deck_id}/performance")
    def deck_performance(
        deck_id: str, response: Response, guest=Depends(_guest), runtime=Depends(_runtime),
    ) -> DeckPerformance:
        response.headers["Cache-Control"] = "no-store"
        try:
            return runtime.profile_metrics.deck_performance(guest["guest_id"], deck_id)
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    app.post("/api/v1/me/card-names", dependencies=[Depends(_csrf)])(suggest_card_names)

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
        deck_id: str = Path(pattern=HEX_ID_32_PATTERN), workspace: bool = False,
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
        deck_id: str = Path(pattern=HEX_ID_32_PATTERN), guest=Depends(_guest), runtime=Depends(_runtime),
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


def _register_deck_editor_write_routes(app: FastAPI, card_summary, catalog_card_details) -> None:
    @app.post("/api/v1/me/decks/draft", dependencies=[Depends(_csrf)])
    async def save_draft(body: WorkspaceSave, request: Request, guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            owner = guest["guest_id"]
            deck, prior = await asyncio.to_thread(_draft_definition, runtime, owner, body)
            carry = None
            if body.carry_artwork is not None:
                assert prior is not None
                before, after = prior, deck
                images = getattr(request.app.state, "images", None)
                if images is not None:
                    bulk_dir = getattr(getattr(request.app.state, "data", None), "download_dir", None)
                    before, after = await asyncio.gather(
                        artwork_deck_definition(runtime.card_db, prior, images, bulk_dir),
                        artwork_deck_definition(runtime.card_db, deck, images, bulk_dir),
                    )
                carry = await asyncio.to_thread(
                    ArtworkCarry.from_decks, body.carry_artwork.deck_revision, body.carry_artwork.artwork_revision,
                    runtime.card_db, before, after,
                )
            publication = body.publication
            primer = body.primer
            saved = await asyncio.to_thread(runtime.store.save_library_deck,
                owner, deck, fingerprint=deck_list_fingerprint(deck), previous_id=body.previous_id, artwork_carry=carry,
                public=True if body.previous_id is None and body.public is None else body.public, publication={"kind": publication.kind, "note": publication.note.strip()}
                if publication is not None else None,
                bracket=body.bracket, update_bracket="bracket" in body.model_fields_set,
                primer={"markdown": primer.markdown.rstrip(), "visibility": primer.visibility}
                if primer is not None else None,
            )
            await asyncio.to_thread(add_commander_art, [saved], runtime.card_db)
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
        return await deck_tokens(
            runtime.card_db, request.app.state.images, body.names, card_summary,
            bulk_dir=request.app.state.data.download_dir,
        )

    @app.post("/api/v1/me/deck-editor/import", dependencies=[Depends(_csrf)])
    async def import_list(body: WorkspaceImport, _guest_session=Depends(_guest), runtime=Depends(_runtime)):
        try:
            def load():
                owner = _guest_session["guest_id"]
                source = body.source_url.strip() or (body.origin.source_url if body.origin else None)
                matches = matching_imports(runtime.store, owner, source=source) if source else []
                deck = _import_definition(runtime, body, refresh=bool(matches))
                if not source:
                    matches = matching_imports(runtime.store, owner, deck=deck)
                details = catalog_card_details(runtime.card_db, (entry.name for entry in deck.entries))
                return {"deck": deck.to_dict(), "card_details": details, **({"matches": matches} if matches else {})}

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


def register_deck_workspace_routes(app: FastAPI, card_summary) -> None:
    def catalog_card_details(card_db, names):
        # A draft may contain a name the catalog cannot resolve.
        return card_details(card_db, names, card_summary)

    register_deck_share_routes(app)
    _register_deck_primer_routes(app)
    _register_deck_advice_routes(app, catalog_card_details)
    _register_public_deck_routes(app, catalog_card_details)
    _register_deck_revision_routes(app, card_summary)
    _register_deck_editor_write_routes(app, card_summary, catalog_card_details)


def _register_deck_advice_routes(app: FastAPI, catalog_card_details) -> None:
    register_deck_advice_routes(
        app,
        catalog_card_details,
        loader_fn=_loader,
        draft_definition_fn=_draft_definition,
        editor_instance_type=DeckEditorInstance,
        review_decision_model=WorkspaceReviewDecision,
        codex_build_model=WorkspaceCodexBuild,
        codex_request_model=WorkspaceCodexRequest,
        primer_model=WorkspacePrimer,
    )


def _register_public_deck_routes(app: FastAPI, catalog_card_details) -> None:
    register_public_deck_routes(
        app,
        catalog_card_details,
        max_export_bytes_fn=lambda: PORTABLE_DECK_MAX_BYTES,
    )
