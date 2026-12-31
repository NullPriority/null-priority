"""Codex deck-advice, review, and background job routes for the deck workspace."""

import asyncio
from dataclasses import replace
import json
import logging
from typing import Any, Callable, Literal

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from quorune.deck import DeckDefinition

from .codex_deck_review import (
    commander_build_issues,
    commander_only_review,
    complete_deck_primer,
    deck_advice_prompt,
    deck_build_prompt,
    resolve_deck_build,
    resolve_deck_review,
    stage_approved_packages,
)
from .deck_tokens import resolve_saved_deck_card
from .permissions import has_permission, require_live_permission
from .request_auth import (
    HEX_ID_32_PATTERN,
    _bearer,
    _csrf,
    _guest,
    _request_tab_id,
    _runtime,
    _translate_store_error,
    private_no_store,
)
from .review_brackets import review_target
from .store import StoreConflict, StoreNotFound

_LOG = logging.getLogger(__name__)


async def _resolve_review_with_completion(
    runtime: Any,
    body: Any,
    deck: DeckDefinition,
    result: dict,
    *,
    loader_fn: Callable[[Any], Any],
    target_bracket: int | None,
    prompt: str,
    schema: dict,
    authorize: Callable[[], None],
    background: bool,
) -> dict:
    loader = loader_fn(runtime)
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


def _validate_codex_advice_options(purpose: str, body: Any) -> None:
    if purpose != "primer" and (body.primer_draft_key or body.keep_primer_as_draft):
        raise HTTPException(422, "Only primer generation accepts primer options.")
    if purpose != "review" and (
        body.review_revision or body.replacement_row is not None or body.review_bracket or body.playstyle.strip()
    ):
        raise HTTPException(422, "Only a deck review accepts a review target.")
    if body.review_revision and (body.previous_id != body.review_revision or body.replacement_row is not None):
        raise HTTPException(422, "A saved review must refer to its exact deck revision.")


def _build_codex_advice_prompt(
    runtime: Any,
    owner: str,
    body: Any,
    purpose: str,
    *,
    loader_fn: Callable[[Any], Any],
    draft_definition_fn: Callable[..., Any],
    authorize: Callable[[], None],
) -> tuple[DeckDefinition, str, bool, int | None]:
    authorize()
    saved_bracket = None
    previous = None
    if body.previous_id:
        summary, previous, _primer = runtime.store.saved_deck_workspace(owner, body.previous_id)
        if summary.get("archived"):
            raise StoreNotFound("Saved deck not found")
        saved_bracket = summary.get("bracket")
    deck, _ = draft_definition_fn(runtime, owner, body, prior=previous)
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
    loader = loader_fn(runtime)
    prompt = deck_advice_prompt(
        loader, deck, body.brief.strip(), purpose, saved_bracket, body.replacement_row,
        review_bracket=body.review_bracket, playstyle=body.playstyle.strip(),
    )
    return deck, prompt, matches_saved, review_target(body.review_bracket, body.brief, saved_bracket)


async def _complete_codex_advice(
    runtime: Any,
    owner: str,
    body: Any,
    purpose: str,
    deck: DeckDefinition,
    matches_saved: bool,
    target_bracket: int | None,
    prompt: str,
    schema: dict,
    field: str,
    background: bool,
    *,
    catalog_card_details: Callable[[Any, Any], Any],
    loader_fn: Callable[[Any], Any],
    primer_model: Any,
    authorize: Callable[[], None],
) -> dict:
    result = await runtime.codex_lobby.deck_advice(prompt=prompt, schema=schema, authorize=authorize,
                                                  background=background, model_id=body.model,
                                                  reasoning_effort=body.reasoning_effort)
    await asyncio.to_thread(authorize)
    try:
        if purpose == "review":
            report = await _resolve_review_with_completion(
                runtime, body, deck, result, loader_fn=loader_fn, target_bracket=target_bracket,
                prompt=prompt, schema=schema, authorize=authorize, background=background,
            )
            if body.review_revision:
                saved = await asyncio.to_thread(runtime.store.save_deck_review, owner, body.review_revision, report)
                return {**report, "saved_review": saved}
            if entries := report["proposed_entries"]:
                report["proposed_card_details"] = await asyncio.to_thread(
                    catalog_card_details, runtime.card_db, [entry["name"] for entry in entries],
                )
            return report
        primer = primer_model.model_validate(result)
        if not primer.markdown.strip():
            raise ValueError("Empty primer")
        markdown = await asyncio.to_thread(complete_deck_primer, primer.markdown, loader_fn(runtime), deck)
        payload = primer_model(markdown=markdown.rstrip()).model_dump()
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


def _register_codex_build_route(
    app: FastAPI,
    catalog_card_details: Callable[[Any, Any], Any],
    *,
    loader_fn: Callable[[Any], Any],
    codex_build_model: Any,
) -> None:
    @app.post("/api/v1/me/deck-editor/codex/build", dependencies=[Depends(_csrf)])
    async def codex_build(body: codex_build_model, request: Request, guest=Depends(_guest), runtime=Depends(_runtime)):
        owner, token = guest["guest_id"], _bearer(request) or ""
        loader = loader_fn(runtime)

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


def register_deck_advice_routes(
    app: FastAPI,
    catalog_card_details: Callable[[Any, Any], Any],
    *,
    loader_fn: Callable[[Any], Any],
    draft_definition_fn: Callable[..., Any],
    editor_instance_type: Any,
    review_decision_model: Any,
    codex_build_model: Any,
    codex_request_model: Any,
    primer_model: Any,
) -> None:
    """Register Codex deck-review, build, and background job routes."""

    @app.get("/api/v1/me/decks/{deck_id}/reviews")
    def saved_deck_reviews(response: Response, deck_id: str = Path(pattern=HEX_ID_32_PATTERN),
                           offset: int = Query(0, ge=0, le=10000),
                           guest=Depends(_guest), runtime=Depends(_runtime)):
        private_no_store(response)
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
    def deck_review_decision(body: review_decision_model, deck_id: str = Path(pattern=HEX_ID_32_PATTERN),
                             review_id: str = Path(pattern=HEX_ID_32_PATTERN),
                             guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            return {"decisions": runtime.store.decide_deck_review(
                guest["guest_id"], deck_id, review_id, body.package, body.decision,
            )}
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    @app.post("/api/v1/me/decks/{deck_id}/reviews/{review_id}/proposal", dependencies=[Depends(_csrf)])
    def staged_review_proposal(deck_id: str = Path(pattern=HEX_ID_32_PATTERN), apply_all: bool = Query(False),
                               review_id: str = Path(pattern=HEX_ID_32_PATTERN),
                               guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            deck, report, decisions = runtime.store.reviewed_deck_for_staging(guest["guest_id"], deck_id, review_id)
            entries = stage_approved_packages(report, decisions, loader_fn(runtime), deck, apply_all=apply_all)
            payload = {"entries": entries, "card_details": catalog_card_details(runtime.card_db, [entry["name"] for entry in entries])}
            if report["validation"].get("built_from_commander") and report["validation"].get("target_bracket") is not None:
                payload["target_bracket"] = report["validation"]["target_bracket"]
            return payload
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    _register_codex_build_route(
        app,
        catalog_card_details,
        loader_fn=loader_fn,
        codex_build_model=codex_build_model,
    )
    _register_deck_advice_job_routes(
        app,
        catalog_card_details,
        loader_fn=loader_fn,
        draft_definition_fn=draft_definition_fn,
        editor_instance_type=editor_instance_type,
        codex_request_model=codex_request_model,
        primer_model=primer_model,
    )


def _register_codex_advice_route(
    app: FastAPI,
    catalog_card_details: Callable[[Any, Any], Any],
    *,
    loader_fn: Callable[[Any], Any],
    draft_definition_fn: Callable[..., Any],
    editor_instance_type: Any,
    codex_request_model: Any,
    primer_model: Any,
) -> None:
    @app.post("/api/v1/me/deck-editor/codex/{purpose}", dependencies=[Depends(_csrf)])
    async def codex_advice(purpose: Literal["review", "primer"], body: codex_request_model, request: Request,
                           instance: editor_instance_type = None, guest=Depends(_guest), runtime=Depends(_runtime)):
        owner = guest["guest_id"]
        scope = (owner, instance or _request_tab_id(request), body.previous_id)
        token = _bearer(request) or ""
        permission = "deck.codex_review" if purpose == "review" else "deck.codex_primer"
        _validate_codex_advice_options(purpose, body)

        def authorize():
            require_live_permission(runtime.store, owner, token, permission)

        try:
            deck, prompt, matches_saved, target_bracket = await asyncio.to_thread(
                _build_codex_advice_prompt,
                runtime, owner, body, purpose,
                loader_fn=loader_fn, draft_definition_fn=draft_definition_fn, authorize=authorize,
            )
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
            return await _complete_codex_advice(
                runtime, owner, body, purpose, deck, matches_saved, target_bracket,
                prompt, schema, field, background,
                catalog_card_details=catalog_card_details, loader_fn=loader_fn,
                primer_model=primer_model, authorize=authorize,
            )

        if background:
            job_id = runtime.codex_lobby.start_deck_advice(scope, purpose, complete, primer_draft_key=body.primer_draft_key)
            return JSONResponse({"job_id": job_id}, status_code=202, headers={
                "Cache-Control": "private, no-store", "Preference-Applied": "respond-async",
                "Location": "/api/v1/me/deck-editor/codex/jobs/" + job_id,
            })
        return await runtime.codex_lobby.run_deck_advice(scope, purpose, complete)


def _register_deck_advice_job_routes(
    app: FastAPI,
    catalog_card_details: Callable[[Any, Any], Any],
    *,
    loader_fn: Callable[[Any], Any],
    draft_definition_fn: Callable[..., Any],
    editor_instance_type: Any,
    codex_request_model: Any,
    primer_model: Any,
) -> None:
    @app.get("/api/v1/me/deck-editor/codex/jobs/active")
    async def active_codex_deck_job(
        request: Request, response: Response, instance: editor_instance_type = None,
        deck_id: str | None = Query(default=None, pattern=HEX_ID_32_PATTERN),
        guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        private_no_store(response)
        return runtime.codex_lobby.active_deck_advice((guest["guest_id"], instance or _request_tab_id(request), deck_id))

    @app.get("/api/v1/me/deck-editor/codex/models")
    async def codex_deck_models(response: Response, guest=Depends(_guest), runtime=Depends(_runtime)):
        owner = guest["guest_id"]
        if not any(has_permission(runtime.store, owner, permission)
                   for permission in ("deck.codex_review", "deck.codex_primer")):
            raise HTTPException(403, "Codex deck advice is unavailable for your account.")
        private_no_store(response)
        return await runtime.codex_lobby.deck_advice_models()

    @app.get("/api/v1/me/deck-editor/codex/jobs/{job_id}")
    async def codex_deck_job_status(request: Request, response: Response, job_id: str = Path(pattern=HEX_ID_32_PATTERN),
                                    guest=Depends(_guest), runtime=Depends(_runtime)):
        owner = guest["guest_id"]
        job = runtime.codex_lobby.deck_advice_job(owner, job_id)
        permission = "deck.codex_review" if job.purpose == "review" else "deck.codex_primer"
        await asyncio.to_thread(require_live_permission, runtime.store, owner, _bearer(request) or "", permission)
        private_no_store(response)
        return runtime.codex_lobby.deck_advice_status(owner, job_id)

    _register_codex_advice_route(
        app,
        catalog_card_details,
        loader_fn=loader_fn,
        draft_definition_fn=draft_definition_fn,
        editor_instance_type=editor_instance_type,
        codex_request_model=codex_request_model,
        primer_model=primer_model,
    )
