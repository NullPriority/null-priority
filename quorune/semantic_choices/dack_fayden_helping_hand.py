"""Reveal X creature cards (X = #opponents), enter, shuffle, permanent goad, bijective opponent control."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..object_predicate import ObjectQuerySpec
from ..public_zone_moves import PublicBattlefieldController
from ..replacement.immutable import FrozenMap
from ..reveal_until_library_selection_model import read_reveal_until_prefix
from ..rules.dack_fayden_helping_hand import CAPABILITY, OPERATION
from ..rules.library_selection import LibrarySelectionObjectIdentity
from ..semantic_runtime.intents import RevealLibraryCardsIntent, ShuffleLibraryIntent
from ..semantic_runtime.permanent_goad_control import PermanentGoadControlIntent
from ..semantic_runtime.revealed_remainder_intent import RevealedBattlefieldMoveIntent
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .revealed_entry_choices import (
    ENTRY_INPUTS,
    PENDING_ENTRY_CHOICE,
    complete_revealed_entry_choice,
    revealed_entry_inputs,
)

_CREATURE_QUERY = ObjectQuerySpec(zones=("library",), types_any=("creature",))


def _identity_dict(row) -> dict[str, str]:
    return LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref).to_dict()


def _shuffle_intent(actor: str, label: str) -> ShuffleLibraryIntent:
    return ShuffleLibraryIntent(actor, actor, label)


def _entry_intent(effect, query, actor: str, selected_refs: tuple[str, ...], reason: str) -> RevealedBattlefieldMoveIntent:
    retained = revealed_entry_inputs(effect, selected_refs)
    orders = retained.get("timestamp_orders", ())
    if not isinstance(orders, (tuple, list)) or any(
        not isinstance(row, (tuple, list)) or len(row) != 2 or not isinstance(row[1], (tuple, list))
        for row in orders
    ):
        raise SemanticChoiceError("Invalid entry timestamp order")
    return RevealedBattlefieldMoveIntent(
        actor=actor,
        object_refs=selected_refs,
        expected_zones=("library",),
        destination="battlefield",
        reason=reason,
        owned_only=True,
        battlefield_controller=PublicBattlefieldController.ACTOR,
        timestamp_orders=tuple((seat, tuple(refs)) for seat, refs in orders),
        aura_targets=FrozenMap(retained["aura_targets"]),
        battle_protectors=FrozenMap(retained["battle_protectors"]),
        replacement_selections=tuple(retained["replacement_selections"]),
    )


def _goad_control_intent(actor: str, context, assignments: list[dict[str, str]]) -> PermanentGoadControlIntent:
    return PermanentGoadControlIntent(
        actor=actor,
        assignments=tuple(
            (a["object_id"], a["logical_object_id"], a["ref"], a["opponent"])
            for a in assignments
        ),
        stack_ref=context.stack_ref,
        source_object_id=getattr(context, "source_object_id", None),
        source_logical_object_id=getattr(context, "source_logical_object_id", None),
        reason=context.stack_label,
    )


@dataclass(frozen=True, slots=True)
class DackFaydenHelpingHandChoice:
    operation: str = OPERATION
    handler_id: str = "choice.library.dack-fayden-helping-hand.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("110.4a", "400.7", "401.4", "608.2", "613.1b", "701.15a", "701.15b", "701.20a", "701.24a")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version",
        "player",
        "_phase",
        "_stack_ref",
        "_selected",
        "_pending",
        "_remaining_opponents",
        "_assignments",
        ENTRY_INPUTS,
        PENDING_ENTRY_CHOICE,
    )
    private_data: tuple[str, ...] = ("library prefix prior to public reveal", "shuffled library order")
    projected_fields: tuple[str, ...] = ("prompt", "operation", "permanent", "remaining_opponents", "legal_actions")
    mutation_path: tuple[str, ...] = (
        "RevealLibraryCardsIntent",
        "RevealedBattlefieldMoveIntent",
        "ShuffleLibraryIntent",
        "PermanentGoadControlIntent",
    )
    replay_fixture: str = "dack-fayden-helping-hand"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_dack_aurora",)

    def prepare(self, effect, context):
        actor = context.actor
        if (
            effect.get("op") != OPERATION
            or effect.get("schema_version") != 1
            or effect.get("player") != actor
            or context.stack_controller != actor
            or actor not in context.query.active_seats
        ):
            raise SemanticChoiceError("Dack Fayden reveal lost its resolving controller")

        phase = effect.get("_phase")
        if phase is None:
            opponents = tuple(seat for seat in context.query.active_seats if seat != actor)
            if not opponents or not context.query.library_refs(actor, top_first=True):
                return SemanticChoicePreparation(
                    None,
                    FrozenMap(effect),
                    preparation_intents=(_shuffle_intent(actor, context.stack_label),),
                    auto_continue=AutoContinue("Shuffle library (no opponents or empty library)."),
                )
            rows, matched_refs = read_reveal_until_prefix(
                context.query,
                player=actor,
                predicates=(_CREATURE_QUERY,),
                stop_count=len(opponents),
            )
            reveal = RevealLibraryCardsIntent(
                actor=actor,
                player=actor,
                viewer=actor,
                refs_top_first=tuple(row.ref for row in rows),
                reason=context.stack_label,
                public=True,
                announce_public_prefix=True,
            )
            if not matched_refs:
                return SemanticChoicePreparation(
                    None,
                    FrozenMap(effect),
                    preparation_intents=(reveal, _shuffle_intent(actor, context.stack_label)),
                    auto_continue=AutoContinue("No creature cards revealed; shuffle library."),
                )
            selected_identities = tuple(_identity_dict(row) for row in rows if row.ref in matched_refs)
            next_effect = FrozenMap({
                "op": OPERATION,
                "schema_version": 1,
                "player": actor,
                "_phase": "enter",
                "_stack_ref": context.stack_ref,
                "_selected": selected_identities,
            })
            return SemanticChoicePreparation(
                None,
                FrozenMap(effect),
                preparation_intents=(reveal,),
                auto_continue=AutoContinue(
                    "Put the revealed creature cards onto the battlefield.",
                    (next_effect,),
                ),
            )

        if phase == "enter":
            if effect.get("_stack_ref") != context.stack_ref:
                raise SemanticChoiceError("Dack Fayden entry continuation changed stack item")
            selected = tuple(effect.get("_selected") or ())
            if not selected:
                return SemanticChoicePreparation(
                    None,
                    FrozenMap(effect),
                    preparation_intents=(_shuffle_intent(actor, context.stack_label),),
                    auto_continue=AutoContinue("Shuffle library."),
                )
            selected_refs = tuple(item["ref"] for item in selected)
            for item in selected:
                row = context.query.object(item["ref"], zones=("library",))
                if (
                    row is None
                    or row.owner != actor
                    or row.object_id != item["object_id"]
                    or row.logical_object_id != item["logical_object_id"]
                ):
                    raise SemanticChoiceError("A revealed creature card changed before entering the battlefield")
            intent = _entry_intent(effect, context.query, actor, selected_refs, context.stack_label)
            next_effect = FrozenMap({
                "op": OPERATION,
                "schema_version": 1,
                "player": actor,
                "_phase": "shuffle_and_assign",
                "_stack_ref": context.stack_ref,
                "_selected": selected,
            })
            return SemanticChoicePreparation(
                None,
                FrozenMap(effect),
                preparation_intents=(intent,),
                auto_continue=AutoContinue("Shuffle after putting revealed creatures onto the battlefield.", (next_effect,)),
            )

        if phase == "shuffle_and_assign":
            if effect.get("_stack_ref") != context.stack_ref:
                raise SemanticChoiceError("Dack Fayden shuffle continuation changed stack item")
            selected = tuple(effect.get("_selected") or ())
            shuffle = _shuffle_intent(actor, context.stack_label)
            opponents = tuple(seat for seat in context.query.active_seats if seat != actor)
            pending: list[dict[str, str]] = []
            for item in selected:
                # Find the entered permanent on the battlefield matching its physical card object_id
                # (CR 400.7 changes logical_object_id when moving from library to battlefield).
                row = context.query.object(item["ref"], zones=("battlefield",))
                if row is None or row.object_id != item["object_id"] or row.owner != actor:
                    continue
                pending.append({
                    "object_id": row.object_id,
                    "logical_object_id": row.logical_object_id,
                    "ref": row.ref,
                    "name": row.printed_name,
                })
            if not pending or not opponents:
                return SemanticChoicePreparation(
                    None,
                    FrozenMap(effect),
                    preparation_intents=(shuffle,),
                    auto_continue=AutoContinue("No entered permanents or opponents remain for assignment."),
                )
            next_effect = FrozenMap({
                "op": OPERATION,
                "schema_version": 1,
                "player": actor,
                "_phase": "assign",
                "_stack_ref": context.stack_ref,
                "_pending": tuple(pending),
                "_remaining_opponents": opponents,
                "_assignments": (),
            })
            return SemanticChoicePreparation(
                None,
                FrozenMap(effect),
                preparation_intents=(shuffle,),
                auto_continue=AutoContinue("Assign each entered permanent to a different opponent.", (next_effect,)),
            )

        if phase == "assign":
            if effect.get("_stack_ref") != context.stack_ref:
                raise SemanticChoiceError("Dack Fayden assignment continuation changed stack item")
            pending = list(effect.get("_pending") or ())
            remaining = tuple(
                seat for seat in (effect.get("_remaining_opponents") or ())
                if seat in context.query.active_seats and seat != actor
            )
            assignments = list(effect.get("_assignments") or ())
            if not pending or not remaining:
                if not assignments:
                    return SemanticChoicePreparation(
                        None,
                        FrozenMap(effect),
                        auto_continue=AutoContinue("All assignments complete."),
                    )
                return SemanticChoicePreparation(
                    None,
                    FrozenMap(effect),
                    preparation_intents=(_goad_control_intent(actor, context, assignments),),
                    auto_continue=AutoContinue("Goad assigned permanents and transfer control."),
                )
            if len(pending) == 1 and len(remaining) == 1:
                current = pending[0]
                assignments.append({
                    "object_id": current["object_id"],
                    "logical_object_id": current["logical_object_id"],
                    "ref": current["ref"],
                    "opponent": remaining[0],
                })
                return SemanticChoicePreparation(
                    None,
                    FrozenMap(effect),
                    preparation_intents=(_goad_control_intent(actor, context, assignments),),
                    auto_continue=AutoContinue("Assign the final permanent, goad, and transfer control."),
                )
            current = pending[0]
            return SemanticChoicePreparation(
                SemanticChoiceRequest(
                    f"Choose a different opponent to gain control of {current.get('name') or current['ref']}.",
                    ScalarChoice(field_name="opponent", legal_values=remaining),
                    FrozenMap({
                        "operation": OPERATION,
                        "stack": context.stack_ref,
                        "permanent": current["ref"],
                        "permanent_name": current.get("name") or current["ref"],
                        "remaining_opponents": remaining,
                    }),
                ),
                FrozenMap(effect),
            )

        raise SemanticChoiceError(f"Unknown Dack Fayden continuation phase: {phase!r}")

    def complete(self, continuation, response, query):
        effect = continuation.effect
        if effect.get("op") != OPERATION or effect.get("schema_version") != 1:
            raise SemanticChoiceError("Dack Fayden continuation changed operation")
        if PENDING_ENTRY_CHOICE in effect:
            selected = tuple(effect.get("_selected") or ())
            return complete_revealed_entry_choice(continuation, response, query, tuple(item["ref"] for item in selected))
        if effect.get("_phase") != "assign" or effect.get("_stack_ref") != continuation.stack_ref:
            raise SemanticChoiceError("Dack Fayden assignment response lost its continuation")
        if not isinstance(response, Mapping) or set(response) - {"action", "action_id", "choice_schema", "opponent"}:
            raise SemanticChoiceError("Submit only the offered opponent choice")
        opponent = response.get("opponent")
        pending = list(effect.get("_pending") or ())
        remaining = tuple(effect.get("_remaining_opponents") or ())
        assignments = list(effect.get("_assignments") or ())
        if (
            not pending
            or type(opponent) is not str
            or opponent not in remaining
            or opponent not in query.active_seats
            or opponent == effect.get("player")
        ):
            raise SemanticChoiceError("Choose a valid remaining opponent")
        current = pending.pop(0)
        new_remaining = tuple(seat for seat in remaining if seat != opponent)
        assignments.append({
            "object_id": current["object_id"],
            "logical_object_id": current["logical_object_id"],
            "ref": current["ref"],
            "opponent": opponent,
        })
        next_effect = FrozenMap({
            "op": OPERATION,
            "schema_version": 1,
            "player": effect["player"],
            "_phase": "assign",
            "_stack_ref": continuation.stack_ref,
            "_pending": tuple(pending),
            "_remaining_opponents": new_remaining,
            "_assignments": tuple(assignments),
        })
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))
