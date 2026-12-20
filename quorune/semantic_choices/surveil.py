from __future__ import annotations

"""Closed fixed-count Surveil choice preparation and completion."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Callable

from ..replacement.immutable import FrozenMap
from ..rules.library_surveillance import (
    SurveilArrangement,
    SurveilError,
    SurveilObjectIdentity,
)
from ..rules.surveil_nonland_return import FIELD as RECOVERY_FIELD, is_recovery_surveil, validate_recovery_surveil
from ..semantic_runtime.intents import SurveilLibraryIntent
from .context import SemanticChoiceContext, SemanticChoiceQuery, SnapshotSemanticChoiceQuery
from .library_and_hand import prepare_private_library_partition
from .scry import private_partition_rows
from .model import (
    AutoContinue, ScalarChoice, SemanticChoiceRequest,
    LibraryPartitionChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


def _optional_grants(query, actor):
    """Only effective optional grants may authorize a pre-look decision."""
    if not isinstance(query, SnapshotSemanticChoiceQuery):
        return ()
    grants = {
        "you may look at an additional card while you surveil": 1,
        "you may look at two additional cards while you surveil": 2,
    }
    sources = []
    for row in query.objects(zones=("battlefield",), controller=actor):
        for keyword in row.keywords:
            amount = grants.get(keyword.casefold())
            if amount:
                if not row.logical_object_id:
                    raise SemanticChoiceError("Surveil grant lacks a source incarnation")
                sources.append((row.logical_object_id, amount))
    return tuple(sorted(sources))


def _optional_amounts(sources):
    # Each permission is indivisible. A single two-card permission cannot grant one.
    totals = {0}
    for _, amount in sources:
        totals |= {total + amount for total in totals}
    return tuple(sorted(totals))


def _check_grants(effect, query, actor, stack):
    # Repeat instructions cross the resolution queue as thawed lists.
    effect = FrozenMap(effect)
    sources = _optional_grants(query, actor)
    if is_recovery_surveil(effect) and (
        type(effect.get("_grant_library_size")) is not int
        or effect["_grant_library_size"] != len(query.library_refs(actor, top_first=True))
    ):
        raise SemanticChoiceError("Surveil recovery library changed before inspection")
    if (not sources or actor not in query.active_seats or effect.get("_grant_stack") != stack
            or effect.get("_grant_sources") != sources or effect.get("_choice_actor") != actor):
        raise SemanticChoiceError("Optional Surveil grants changed before inspection")
    return _optional_amounts(sources)


def _mandatory_looks(query, actor: str) -> int:
    """Only rules may supply extra looks, never the player's response."""
    modifier: Callable[[str], int] | None = getattr(
        query, "additional_surveil_looks", None
    )
    extra = modifier(actor) if modifier is not None else 0
    if type(extra) is not int or extra < 0:
        raise SemanticChoiceError("Invalid additional Surveil look count")
    return extra


def _recovery_amounts(query, actor, mandatory):
    # Only the effective rules snapshot can authorize linked hand returns.
    if not isinstance(query, SnapshotSemanticChoiceQuery):
        raise SemanticChoiceError("Expanded Surveil recovery is unsupported")
    return tuple(mandatory + value for value in _optional_amounts(_optional_grants(query, actor)))


@dataclass(frozen=True, slots=True)
class SurveilChoiceHandler:
    operation: str = "surveil"
    handler_id: str = "choice.library.surveil.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 701.25",
        "CR 701.25a",
        "CR 701.25b",
    )
    capability_dependencies: tuple[str, ...] = (
        "library.surveil.fixed_controller",
    )
    continuation_fields: tuple[str, ...] = (
        "count",
        "player",
        "_choice_actor",
        "_looked_objects",
        "_expanded_look_count",
        "_grant_stack", "_grant_sources", "_accepted_looks", "_grant_library_size", "_recovery_looks",
        "_stack_label",
        RECOVERY_FIELD,
        "surveil_return_version",
    )
    private_data: tuple[str, ...] = (
        "actor library top",
        "looked-at object identities",
    )
    projected_fields: tuple[str, ...] = (
        "prompt",
        "objects",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "RevealLibraryCardsIntent",
        "SurveilLibraryIntent",
        "ZoneTransitionOwner.move_cards_simultaneously",
    )
    replay_fixture: str = "semantic-choice-surveil-partition"
    test_modules: tuple[str, ...] = ("tests.test_surveil_rules",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        optional = 0
        resumed = "_accepted_looks" in effect
        if resumed:
            if "_grant_library_size" in effect and not is_recovery_surveil(effect):
                raise SemanticChoiceError("Unexpected Surveil recovery checkpoint")
            optional = effect["_accepted_looks"]
            amounts = _check_grants(effect, context.query, context.actor, context.stack_ref)
            if (type(optional) is not int or optional not in amounts
                    or type(effect.get("count")) is not int or effect["count"] <= 0):
                raise SemanticChoiceError("Invalid optional Surveil grant")
            effect = {key: value for key, value in effect.items()
                      if key not in {"_accepted_looks", "_grant_stack", "_grant_sources", "_choice_actor", "_grant_library_size"}}
        if "surveil_return_version" in effect:
            from ..rules.surveil_reflexive import matches
            if not matches(effect, context.actor):
                raise SemanticChoiceError("Invalid reflexive surveil instruction")
        elif is_recovery_surveil(effect):
            try:
                validate_recovery_surveil(effect, context.actor)
            except (TypeError, ValueError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
        elif effect.get("op") != self.operation or set(effect) != {"op", "player", "count"}:
            raise SemanticChoiceError("Surveil effects have a closed field set")
        if (
            effect["player"] != context.actor
            or context.stack_controller != context.actor
        ):
            raise SemanticChoiceError(
                "Fixed Surveil can affect only the resolving controller"
            )
        count = effect["count"]
        if type(count) is not int or count < 0:
            raise SemanticChoiceError(
                "Surveil count must be an exact nonnegative integer"
            )
        if count == 0:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="Surveil 0 creates no Surveil event"),
            )
        # Freeze the expanded window as identities. The event keeps the
        # instructed count, even for a short library or an additional look.
        if not resumed and (sources := _optional_grants(context.query, context.actor)):
            # Seal only the library size before consent, never the hidden rows.
            scope = {}
            if is_recovery_surveil(effect):
                scope["_grant_library_size"] = len(context.query.library_refs(context.actor, top_first=True))
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt="How many additional cards will you look at while surveilling?",
                    choice=ScalarChoice(field_name="additional", legal_values=_optional_amounts(sources)),
                    public_context=FrozenMap({"stack": context.stack_ref}),
                ),
                continuation_effect=FrozenMap({
                    **effect, "_choice_actor": context.actor, "_grant_stack": context.stack_ref,
                    "_grant_sources": sources, **scope,
                }),
            )
        mandatory = _mandatory_looks(context.query, context.actor)
        accepted = mandatory + optional
        refs = context.query.library_refs(context.actor, top_first=True)[:count + accepted]
        recovery = {}
        if len(refs) > count and is_recovery_surveil(effect):
            allowed = _recovery_amounts(context.query, context.actor, mandatory)
            if accepted not in allowed:
                raise SemanticChoiceError("Expanded Surveil recovery is unsupported")
            recovery["_recovery_looks"] = (accepted, allowed, _optional_grants(context.query, context.actor))
        if not refs:
            empty = SurveilArrangement(
                looked=(),
                top_top_first=(),
                graveyard_refs=(),
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="Surveil completed with no cards in the library"
                ),
                preparation_intents=(
                    SurveilLibraryIntent(
                        actor=context.actor,
                        player=context.actor,
                        arrangement=empty,
                        requested_count=count,
                        reason=context.stack_label,
                    ),
                ),
            )
        rows = private_partition_rows(context, effect["player"], refs)
        try:
            identities = SurveilArrangement.checked_identities(tuple(
                SurveilObjectIdentity(
                    object_id=row.object_id,
                    logical_object_id=row.logical_object_id,
                    ref=row.ref,
                )
                for row in rows
            ))
        except SurveilError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        continuation = FrozenMap({
            **dict(effect), **recovery,
            "_choice_actor": context.actor,
            "_looked_objects": [identity.to_dict() for identity in identities],
            # Keep ordinary v1 checkpoints byte-compatible, including short
            # libraries. Only a genuinely larger window needs an extra bound.
            **({"_expanded_look_count": len(refs)} if len(refs) > count else {}),
            "_stack_label": context.stack_label,
        })
        return prepare_private_library_partition(
            context,
            operation=self.operation,
            prompt=(
                "Put any number of the looked-at cards into your "
                "graveyard and order the rest on top of your library."
            ),
            choice=LibraryPartitionChoice(
                field_name="cards",
                legal_refs=refs,
                partitions=FrozenMap({
                    "top": {"order": "top_to_bottom", "label": "Top of library"},
                    "graveyard": {"order": "graveyard_top_to_bottom", "label": "Graveyard"},
                }),
                legacy_destination=None,
            ),
            rows=rows,
            continuation=continuation,
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        count = effect.get("count")
        actor = effect.get("_choice_actor")
        if (
            type(count) is not int or count <= 0
            or type(actor) is not str or not actor or actor != effect.get("player")
        ):
            raise SemanticChoiceError("Invalid Surveil continuation")
        if isinstance(continuation, SemanticChoiceContinuation) and (
            actor != continuation.semantic_frame.controller or actor not in query.active_seats
            or continuation.stack_ref != continuation.semantic_frame.stack_object
        ):
            raise SemanticChoiceError("Surveil controller or stack changed")
        if "_grant_sources" in effect:
            amounts = _check_grants(effect, query, actor, continuation.stack_ref)
            value = response.get("additional")
            fields = {"op", "count", "player", "_choice_actor", "_grant_stack", "_grant_sources"}
            if is_recovery_surveil(effect):
                fields.update((RECOVERY_FIELD, "_grant_library_size"))
                try:
                    validate_recovery_surveil(
                        {key: effect.get(key) for key in ("op", "count", "player", RECOVERY_FIELD)}, actor,
                    )
                except ValueError as exc:
                    raise SemanticChoiceError(str(exc)) from exc
            if (set(effect) != fields
                    or effect["op"] != self.operation or type(value) is not int or value not in amounts
                    or set(response) - {"additional", "action_id", "action", "choice_schema"}):
                raise SemanticChoiceError("Invalid optional Surveil response")
            return SemanticChoiceCompletion(repeat_effect=FrozenMap({**effect, "_accepted_looks": value}))
        raw = continuation.effect.get("_looked_objects", ())
        if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
            raise SemanticChoiceError(
                "Surveil continuation identities are malformed"
            )
        try:
            looked = tuple(
                SurveilObjectIdentity.from_dict(value) for value in raw
            )
            arrangement = SurveilArrangement.from_response(looked, response)
            # Validate the whole offered prefix before any replacement prompt.
            # The commit owner still pins incarnations after replacements.
            arrangement.validate_window(
                library_top_first=query.library_refs(actor, top_first=True),
                requested_count=count,
                expanded_count=effect.get("_expanded_look_count", 0),
            )
        except SurveilError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        for identity in looked:
            current = query.object(identity.ref, zones=("library",))
            if (current is None or current.zone != "library" or current.owner != actor
                    or current.ref != identity.ref or current.object_id != identity.object_id
                    or current.logical_object_id != identity.logical_object_id):
                raise SemanticChoiceError("Surveil window incarnation changed before completion")
        if is_recovery_surveil(effect):
            try:
                validate_recovery_surveil(
                    {key: effect.get(key) for key in ("op", "count", "player", RECOVERY_FIELD)}, actor,
                )
            except ValueError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            if len(looked) > count:
                proof = effect.get("_recovery_looks")
                if not isinstance(proof, tuple) or len(proof) not in (2, 3):
                    raise SemanticChoiceError("Expanded Surveil recovery is unsupported")
                accepted, allowed = proof[:2]
                # Older two-field proofs cannot authenticate optional sources.
                sources = proof[2] if len(proof) == 3 else ()
                if sources != _optional_grants(query, actor):
                    raise SemanticChoiceError("Expanded Surveil recovery grant changed")
                if (type(accepted) is not int or accepted <= 0 or not isinstance(allowed, tuple) or accepted not in allowed
                        or any(type(value) is not int for value in allowed)
                        or allowed != _recovery_amounts(query, actor, _mandatory_looks(query, actor))
                        or len(looked) != min(count + accepted, len(query.library_refs(actor, top_first=True)))):
                    raise SemanticChoiceError("Expanded Surveil recovery is unsupported")
            elif "_recovery_looks" in effect:
                raise SemanticChoiceError("Unexpected Surveil recovery permission")
        return SemanticChoiceCompletion(
            intents=(
                SurveilLibraryIntent(
                    actor=actor,
                    player=actor,
                    arrangement=arrangement,
                    requested_count=count,
                    reason=str(continuation.effect["_stack_label"]),
                ),
            )
        )


def can_decline_optional_surveil(effect: Mapping[str, Any]) -> bool:
    """Return True iff an isolated Surveil variant explicitly authorizes declining."""
    if not isinstance(effect, Mapping) or effect.get("op") != "surveil":
        raise SemanticChoiceError("Expected a surveil effect mapping")
    optional = effect.get("optional", False)
    if type(optional) is not bool:
        raise SemanticChoiceError("Surveil optional flag must be an exact bool")
    return optional


def validate_targeted_surveil_actor(
    effect: Mapping[str, Any],
    *,
    chooser: str,
    target_player: str,
) -> None:
    """CR 701.25a: only the surveilling player looks at and arranges their own library."""
    if not isinstance(effect, Mapping) or effect.get("op") != "surveil":
        raise SemanticChoiceError("Expected a surveil effect mapping")
    if type(chooser) is not str or not chooser or type(target_player) is not str or not target_player:
        raise SemanticChoiceError("Targeted Surveil requires exact chooser and target player seats")
    if chooser != target_player:
        raise SemanticChoiceError("Only the surveilling player may look at and partition their library")
    count = effect.get("count")
    if type(count) is not int or count <= 0:
        raise SemanticChoiceError("Targeted Surveil requires a positive exact integer count")


SURVEIL_CHOICE_HANDLERS = (SurveilChoiceHandler(),)


__all__ = [
    "can_decline_optional_surveil",
    "SURVEIL_CHOICE_HANDLERS",
    "SurveilChoiceHandler",
    "validate_targeted_surveil_actor",
]
