"""Owner-only library editing against the active, pinned card catalog."""

import asyncio
from dataclasses import replace
from datetime import date
import json
import logging
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field, ValidationError, model_validator

from quorune import DeckLoader, deck_list_fingerprint, parse_deck_text
from quorune import deck as deck_sources
from quorune.deck import (
    DeckBoard, DeckDefinition, DeckEntry, DeckParseError, MoxfieldFetchError, QUANTITY_RE,
    is_moxfield_source,
)
from quorune.deck_imports import DeckImportError, fetch_public_deck, public_deck_source
from quorune.record import database_fingerprint

from .card_name_search import suggest_card_names
from .review_brackets import review_target
from .codex_deck_review import (
    commander_build_issues, commander_only_review, complete_deck_primer, deck_advice_prompt, deck_build_prompt,
    resolve_deck_build, resolve_deck_review,
    stage_approved_packages,
)
from .deck_artwork import ArtworkCarry, ArtworkConflict, ArtworkNotFound
from .deck_discovery import (
    PORTABLE_DECK_MAX_BYTES, PUBLIC_DECK_MAX_PAGE, PUBLICATION_NOTE_LIMIT, DeckPublicationKind, add_commander_art,
)
from .deck_import_match import matching_imports
from .deck_primers import PrimerVisibility
from .deck_readiness import assess_deck, compact_deck_preflight, queue_checked_cards
from .deck_tokens import artwork_deck_definition, deck_tokens, resolve_saved_deck_card
from .deck_share import register_deck_share_routes
from .permissions import has_permission, require_live_permission
from .profile_metrics import DeckPerformance
from .request_auth import StrictModel, _bearer, _csrf, _guest, _request_tab_id, _runtime, _translate_store_error
from .store import StoreConflict, StoreForbidden, StoreNotFound

_LOG = logging.getLogger(__name__)
_MAX_PRIMER_CHARS = 64_000
DeckEditorInstance = Annotated[str | None, Header(alias="X-Deck-Editor-Instance", pattern=r"^[0-9a-f]{32}$")]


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
    review_revision: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    primer_draft_key: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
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

    _register_deck_advice_routes(app, catalog_card_details)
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


def _register_deck_advice_routes(app: FastAPI, catalog_card_details) -> None:
    @app.get("/api/v1/me/decks/{deck_id}/reviews")
    def saved_deck_reviews(response: Response, deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"),
                           offset: int = Query(0, ge=0, le=10000),
                           guest=Depends(_guest), runtime=Depends(_runtime)):
        response.headers["Cache-Control"] = "private, no-store"
        try:
            return runtime.store.saved_deck_reviews(guest["guest_id"], deck_id, offset)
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

    @app.put("/api/v1/me/decks/{deck_id}/reviews/{review_id}/decision", dependencies=[Depends(_csrf)])
    def deck_review_decision(body: WorkspaceReviewDecision, deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"),
                             review_id: str = Path(pattern=r"^[0-9a-f]{32}$"),
                             guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            return {"decisions": runtime.store.decide_deck_review(
                guest["guest_id"], deck_id, review_id, body.package, body.decision,
            )}
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    @app.post("/api/v1/me/decks/{deck_id}/reviews/{review_id}/proposal", dependencies=[Depends(_csrf)])
    def staged_review_proposal(deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"), apply_all: bool = Query(False),
                               review_id: str = Path(pattern=r"^[0-9a-f]{32}$"),
                               guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            deck, report, decisions = runtime.store.reviewed_deck_for_staging(guest["guest_id"], deck_id, review_id)
            entries = stage_approved_packages(report, decisions, _loader(runtime), deck, apply_all=apply_all)
            payload = {"entries": entries, "card_details": catalog_card_details(runtime.card_db, [entry["name"] for entry in entries])}
            if report["validation"].get("built_from_commander") and report["validation"].get("target_bracket") is not None:
                payload["target_bracket"] = report["validation"]["target_bracket"]
            return payload
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/v1/me/deck-editor/codex/build", dependencies=[Depends(_csrf)])
    async def codex_build(body: WorkspaceCodexBuild, request: Request, guest=Depends(_guest), runtime=Depends(_runtime)):
        owner, token = guest["guest_id"], _bearer(request) or ""
        loader = _loader(runtime)

        def authorize():
            require_live_permission(runtime.store, owner, token, "deck.codex_review")

        await asyncio.to_thread(authorize)
        try:
            if not body.brief.strip():
                raise ValueError("Describe the deck you want to build.")
            commander, prompt = await asyncio.to_thread(deck_build_prompt, loader, body.commander.strip(),
                                                        body.brief.strip(), body.bracket)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        schema = {"type": "object", "properties": {"proposal": {"type": "string"}},
                  "required": ["proposal"], "additionalProperties": False}
        result = await runtime.codex_lobby.deck_advice(prompt=prompt, schema=schema, authorize=authorize)
        await asyncio.to_thread(authorize)
        try:
            proposal = await asyncio.to_thread(resolve_deck_build, result, loader, commander)
        except (ValidationError, ValueError) as exc:
            feedback = str(exc)[:1000] if not isinstance(exc, ValidationError) else "Follow the exact proposal schema."
            result = await runtime.codex_lobby.deck_advice(
                prompt=prompt + "\n\nRevise the previous attempt in data below. Correct this validation feedback: "
                       + feedback + "\nPrevious attempt (JSON data): " + json.dumps(result, ensure_ascii=False)[:14000],
                schema=schema, authorize=authorize,
            )
            await asyncio.to_thread(authorize)
            try:
                proposal = await asyncio.to_thread(resolve_deck_build, result, loader, commander)
            except (ValidationError, ValueError):
                raise HTTPException(502, "Codex did not produce a complete Commander list that passed the pinned catalog checks.") from None
        names = [entry["name"] for entry in proposal["deck"]["entries"]]
        return {**proposal, "card_details": await asyncio.to_thread(catalog_card_details, runtime.card_db, names)}

    _register_deck_advice_job_routes(app, catalog_card_details)


async def _resolve_review_with_completion(
    runtime, body: WorkspaceCodexRequest, deck: DeckDefinition, result: dict, *, target_bracket: int | None,
    prompt: str, schema: dict, authorize, background: bool,
) -> dict:
    loader = _loader(runtime)
    report = await asyncio.to_thread(resolve_deck_review, result, loader, deck, body.replacement_row)
    review_count = report["validation"]
    build = commander_only_review(deck, body.replacement_row)
    issues = commander_build_issues(report, target_bracket) if build else []
    incomplete = (deck.commanders and body.replacement_row is None
                  and review_count["original_starting_count"] < 100 and review_count["starting_count"] < 100)
    if issues or incomplete:
        feedback = {
            "validated_starting_count": review_count["starting_count"],
            "skipped_packages": report["skipped_packages"], "construction_issues": issues,
        }
        try:
            revised = await runtime.codex_lobby.deck_advice(
                prompt=prompt + "\n\nReturn a full replacement review on the original list. Fill every empty "
                       "slot before balanced swaps. Previous validation: " + json.dumps(feedback)
                       + "\nPrevious attempt: " + result["review"][:24000],
                schema=schema, authorize=authorize, background=background, model_id=body.model,
                reasoning_effort=body.reasoning_effort,
            )
            candidate = await asyncio.to_thread(resolve_deck_review, revised, loader, deck)
            if build:
                issues = commander_build_issues(candidate, target_bracket)
                if not issues:
                    report = candidate
            elif candidate["validation"]["starting_count"] > review_count["starting_count"]:
                report = candidate
        except (ValidationError, ValueError):
            pass
        except HTTPException as exc:
            if exc.status_code not in {503, 504}:
                raise
        await asyncio.to_thread(authorize)
    if build:
        if issues:
            raise HTTPException(502, "Codex did not produce a complete deck within the requested constraints. "
                                + issues[0])
        report["validation"].update(built_from_commander=True, target_bracket=target_bracket)
    return report


def _register_deck_advice_job_routes(app: FastAPI, catalog_card_details) -> None:
    @app.get("/api/v1/me/deck-editor/codex/jobs/active")
    async def active_codex_deck_job(
        request: Request, response: Response, instance: DeckEditorInstance = None,
        deck_id: Annotated[str | None, Query(pattern=r"^[0-9a-f]{32}$")] = None,
        guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        response.headers["Cache-Control"] = "private, no-store"
        return runtime.codex_lobby.active_deck_advice((guest["guest_id"], instance or _request_tab_id(request), deck_id))

    @app.get("/api/v1/me/deck-editor/codex/models")
    async def codex_deck_models(response: Response, guest=Depends(_guest), runtime=Depends(_runtime)):
        owner = guest["guest_id"]
        if not any(has_permission(runtime.store, owner, permission)
                   for permission in ("deck.codex_review", "deck.codex_primer")):
            raise HTTPException(403, "Codex deck advice is unavailable for your account.")
        response.headers["Cache-Control"] = "private, no-store"
        return await runtime.codex_lobby.deck_advice_models()

    @app.get("/api/v1/me/deck-editor/codex/jobs/{job_id}")
    async def codex_deck_job_status(request: Request, response: Response, job_id: str = Path(pattern=r"^[0-9a-f]{32}$"),
                                    guest=Depends(_guest), runtime=Depends(_runtime)):
        owner = guest["guest_id"]
        job = runtime.codex_lobby.deck_advice_job(owner, job_id)
        permission = "deck.codex_review" if job.purpose == "review" else "deck.codex_primer"
        await asyncio.to_thread(require_live_permission, runtime.store, owner, _bearer(request) or "", permission)
        response.headers["Cache-Control"] = "private, no-store"
        return runtime.codex_lobby.deck_advice_status(owner, job_id)

    @app.post("/api/v1/me/deck-editor/codex/{purpose}", dependencies=[Depends(_csrf)])
    async def codex_advice(purpose: Literal["review", "primer"], body: WorkspaceCodexRequest, request: Request,
                           instance: DeckEditorInstance = None, guest=Depends(_guest), runtime=Depends(_runtime)):
        owner = guest["guest_id"]
        scope = (owner, instance or _request_tab_id(request), body.previous_id)
        token = _bearer(request) or ""
        permission = "deck.codex_review" if purpose == "review" else "deck.codex_primer"
        if purpose != "primer" and (body.primer_draft_key or body.keep_primer_as_draft):
            raise HTTPException(422, "Only primer generation accepts primer options.")
        if purpose != "review" and (
            body.review_revision or body.replacement_row is not None or body.review_bracket or body.playstyle.strip()
        ):
            raise HTTPException(422, "Only a deck review accepts a review target.")
        if body.review_revision and (body.previous_id != body.review_revision or body.replacement_row is not None):
            raise HTTPException(422, "A saved review must refer to its exact deck revision.")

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
            if purpose == "review" and not deck.commanders:
                raise ValueError("Select a commander in the deck editor to continue.")
            matches_saved = previous is not None and deck.name == previous.name and (
                deck.metadata.get("format") == previous.metadata.get("format")
            )
            if matches_saved:
                prior_entries = previous.entries
                if deck.entries != prior_entries:
                    # Older saved token rows receive a verified Oracle ID on read.
                    prior_entries = [
                        replace(entry, token_oracle_id=token.oracle_id)
                        if entry.board == "tokens" and not entry.token_oracle_id
                        and (token := resolve_saved_deck_card(runtime.card_db, entry)) is not None else entry
                        for entry in prior_entries
                    ]
                matches_saved = deck.entries == prior_entries
            if body.review_revision and not matches_saved:
                raise StoreConflict("Save your changes before attaching a review to this revision.")
            if body.replacement_row is not None and (
                body.replacement_row >= len(deck.entries) or deck.entries[body.replacement_row].board != "mainboard"
            ):
                raise ValueError("Select a mainboard card to get a replacement suggestion.")
            loader = _loader(runtime)
            prompt = deck_advice_prompt(
                loader, deck, body.brief.strip(), purpose, saved_bracket, body.replacement_row,
                review_bracket=body.review_bracket, playstyle=body.playstyle.strip(),
            )
            return deck, prompt, matches_saved, review_target(body.review_bracket, body.brief, saved_bracket)

        try:
            deck, prompt, matches_saved, target_bracket = await asyncio.to_thread(prompt_for_deck)
        except (StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        field = "review" if purpose == "review" else "markdown"
        schema = {"type": "object", "properties": {field: {"type": "string"}},
                  "required": [field], "additionalProperties": False}
        preferences = request.headers.get("Prefer", "").casefold().split(",")
        background = any(value.strip() == "respond-async" for value in preferences)

        async def complete():
            result = await runtime.codex_lobby.deck_advice(prompt=prompt, schema=schema, authorize=authorize,
                                                          background=background, model_id=body.model,
                                                          reasoning_effort=body.reasoning_effort)
            await asyncio.to_thread(authorize)
            try:
                if purpose == "review":
                    report = await _resolve_review_with_completion(
                        runtime, body, deck, result, target_bracket=target_bracket, prompt=prompt, schema=schema,
                        authorize=authorize, background=background,
                    )
                    if body.review_revision:
                        saved = await asyncio.to_thread(runtime.store.save_deck_review, owner, body.review_revision, report)
                        return {**report, "saved_review": saved}
                    if entries := report["proposed_entries"]:
                        report["proposed_card_details"] = await asyncio.to_thread(
                            catalog_card_details, runtime.card_db, [entry["name"] for entry in entries],
                        )
                    return report
                primer = WorkspacePrimer.model_validate(result)
                if not primer.markdown.strip():
                    raise ValueError("Empty primer")
                markdown = await asyncio.to_thread(complete_deck_primer, primer.markdown, _loader(runtime), deck)
                payload = WorkspacePrimer(markdown=markdown.rstrip()).model_dump()
                if matches_saved and body.previous_id and not body.keep_primer_as_draft:
                    saved = await asyncio.to_thread(runtime.store.save_first_generated_primer, owner, body.previous_id,
                                                    payload["markdown"])
                    if saved is not None:
                        return {**payload, "saved_primer": saved}
                return payload
            except StoreNotFound as exc:
                raise _translate_store_error(exc) from exc
            except (ValidationError, ValueError) as exc:
                content = result.get(field)
                codes = [item["type"] for item in exc.errors(include_input=False)] if isinstance(exc, ValidationError) else []
                _LOG.warning("Rejected Codex deck result purpose=%s input_chars=%s validation=%s",
                             purpose, len(content) if isinstance(content, str) else None, codes)
                raise HTTPException(502, "Codex returned an unusable deck result. Try again.") from exc

        if background:
            job_id = runtime.codex_lobby.start_deck_advice(scope, purpose, complete, primer_draft_key=body.primer_draft_key)
            return JSONResponse({"job_id": job_id}, status_code=202, headers={
                "Cache-Control": "private, no-store", "Preference-Applied": "respond-async",
                "Location": "/api/v1/me/deck-editor/codex/jobs/" + job_id,
            })
        return await runtime.codex_lobby.run_deck_advice(scope, purpose, complete)


def _register_public_deck_routes(app: FastAPI, catalog_card_details) -> None:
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

    @app.put("/api/v1/public/decks/{deck_id}/like", dependencies=[Depends(_csrf)])
    def like_public_deck(
        deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"), guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            return {"liked": runtime.store.set_public_deck_like(guest["guest_id"], deck_id, liked=True)}
        except (StoreNotFound, StoreForbidden) as exc:
            raise _translate_store_error(exc) from exc

    @app.delete("/api/v1/public/decks/{deck_id}/like", dependencies=[Depends(_csrf)])
    def unlike_public_deck(
        deck_id: str = Path(pattern=r"^[0-9a-f]{32}$"), guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        return {"liked": runtime.store.set_public_deck_like(guest["guest_id"], deck_id, liked=False)}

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
