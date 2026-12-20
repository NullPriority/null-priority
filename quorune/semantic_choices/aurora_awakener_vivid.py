"""Vivid — reveal X permanent cards, optionally enter any number (CR 303.4f/g via RevealedBattlefieldMoveIntent), rest random bottom."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..object_predicate import ObjectQuerySpec
from ..public_zone_moves import PublicBattlefieldController
from ..replacement.immutable import FrozenMap
from ..reveal_until_library_selection_model import read_reveal_until_prefix
from ..rules.aurora_awakener_vivid import CAPABILITY, OPERATION, PERMANENT_TYPES
from ..rules.library_selection import LibrarySelectionArrangement, LibrarySelectionObjectIdentity
from ..semantic_runtime.intents import LibrarySelectionIntent, RevealLibraryCardsIntent
from ..semantic_runtime.revealed_remainder_intent import RevealedBattlefieldMoveIntent
from .model import (
    AutoContinue,
    ObjectChoice,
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

_PERMANENT_QUERY = ObjectQuerySpec(zones=("library",), types_any=PERMANENT_TYPES)
_WUBRG = frozenset({"W", "U", "B", "R", "G"})


def _vivid_color_count(query, actor: str) -> int:
    colors: set[str] = set()
    for row in query.objects(zones=("battlefield",), controller=actor):
        colors.update(c for c in row.colors if c in _WUBRG)
    return len(colors)


def _identity_dict(row) -> dict[str, str]:
    return LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref).to_dict()


def _entry_intent(effect, actor: str, selected_refs: tuple[str, ...], reason: str) -> RevealedBattlefieldMoveIntent:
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


def _bottom_remainder_intent(query, actor: str, looked: tuple[Mapping, ...], context) -> LibrarySelectionIntent | None:
    identities: list[LibrarySelectionObjectIdentity] = []
    remaining_refs: list[str] = []
    for item in looked:
        row = query.object(item["ref"], zones=("library",))
        if (
            row is not None
            and row.owner == actor
            and row.object_id == item["object_id"]
            and row.logical_object_id == item["logical_object_id"]
        ):
            identities.append(LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref))
            remaining_refs.append(row.ref)
    if not remaining_refs:
        return None
    arrangement = LibrarySelectionArrangement(
        looked=tuple(identities),
        selected_refs=(),
        remainder_refs=tuple(remaining_refs),
        remainder_destination="library_bottom",
        remainder_order="random",
    )
    return LibrarySelectionIntent(
        actor=actor,
        player=actor,
        arrangement=arrangement,
        reason=context.stack_label,
        source_stack_ref=context.stack_ref,
        looked_are_public=True,
        selected_are_public=True,
    )


@dataclass(frozen=True, slots=True)
class AuroraAwakenerVividChoice:
    operation: str = OPERATION
    handler_id: str = "choice.library.aurora-awakener-vivid.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("110.4a", "303.4f", "303.4g", "400.7", "401.4", "608.2", "614.6", "701.20a")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version",
        "player",
        "_phase",
        "_stack_ref",
        "_looked",
        "_matched",
        "_selected",
        ENTRY_INPUTS,
        PENDING_ENTRY_CHOICE,
    )
    private_data: tuple[str, ...] = ("library prefix prior to public reveal", "randomized bottom order")
    projected_fields: tuple[str, ...] = ("prompt", "operation", "revealed", "objects", "legal_actions")
    mutation_path: tuple[str, ...] = (
        "RevealLibraryCardsIntent",
        "RevealedBattlefieldMoveIntent",
        "LibrarySelectionIntent",
    )
    replay_fixture: str = "aurora-awakener-vivid"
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
            raise SemanticChoiceError("Aurora Awakener reveal lost its resolving controller")

        phase = effect.get("_phase")
        if phase is None:
            color_count = _vivid_color_count(context.query, actor)
            if color_count <= 0 or not context.query.library_refs(actor, top_first=True):
                return SemanticChoicePreparation(
                    None,
                    FrozenMap(effect),
                    auto_continue=AutoContinue("Vivid color count is zero or library is empty."),
                )
            rows, matched_refs = read_reveal_until_prefix(
                context.query,
                player=actor,
                predicates=(_PERMANENT_QUERY,),
                stop_count=color_count,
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
            looked = tuple(_identity_dict(row) for row in rows)
            if not matched_refs:
                next_effect = FrozenMap({
                    "op": OPERATION,
                    "schema_version": 1,
                    "player": actor,
                    "_phase": "remainder",
                    "_stack_ref": context.stack_ref,
                    "_looked": looked,
                })
                return SemanticChoicePreparation(
                    None,
                    FrozenMap(effect),
                    preparation_intents=(reveal,),
                    auto_continue=AutoContinue(
                        "No permanent cards revealed; put the revealed cards on the bottom in a random order.",
                        (next_effect,),
                    ),
                )
            next_effect = FrozenMap({
                "op": OPERATION,
                "schema_version": 1,
                "player": actor,
                "_phase": "select",
                "_stack_ref": context.stack_ref,
                "_looked": looked,
                "_matched": matched_refs,
            })
            return SemanticChoicePreparation(
                SemanticChoiceRequest(
                    "Choose any number of the revealed permanent cards to put onto the battlefield.",
                    ObjectChoice(
                        field_name="cards",
                        legal_refs=matched_refs,
                        zones=("library",),
                        minimum=0,
                        maximum=len(matched_refs),
                        optional=True,
                        visibility="public",
                        owner_relation="actor",
                    ),
                    FrozenMap({
                        "operation": OPERATION,
                        "stack": context.stack_ref,
                        "revealed": tuple(row.ref for row in rows),
                        "objects": tuple({"id": row.ref, "name": row.printed_name} for row in rows),
                    }),
                ),
                next_effect,
                preparation_intents=(reveal,),
            )

        if phase == "enter":
            if effect.get("_stack_ref") != context.stack_ref:
                raise SemanticChoiceError("Aurora Awakener entry continuation changed stack item")
            looked = tuple(effect.get("_looked") or ())
            selected = tuple(effect.get("_selected") or ())
            remainder_effect = FrozenMap({
                "op": OPERATION,
                "schema_version": 1,
                "player": actor,
                "_phase": "remainder",
                "_stack_ref": context.stack_ref,
                "_looked": looked,
            })
            if not selected:
                return SemanticChoicePreparation(
                    None,
                    FrozenMap(effect),
                    auto_continue=AutoContinue("Put the revealed cards on the bottom in a random order.", (remainder_effect,)),
                )
            intent = _entry_intent(effect, actor, selected, context.stack_label)
            return SemanticChoicePreparation(
                None,
                FrozenMap(effect),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    "Put the remaining revealed cards on the bottom in a random order.",
                    (remainder_effect,),
                ),
            )

        if phase == "remainder":
            if effect.get("_stack_ref") != context.stack_ref:
                raise SemanticChoiceError("Aurora Awakener remainder continuation changed stack item")
            looked = tuple(effect.get("_looked") or ())
            intent = _bottom_remainder_intent(context.query, actor, looked, context)
            return SemanticChoicePreparation(
                None,
                FrozenMap(effect),
                preparation_intents=(intent,) if intent is not None else (),
                auto_continue=AutoContinue("Finish Aurora Awakener vivid reveal."),
            )

        raise SemanticChoiceError(f"Unknown Aurora Awakener continuation phase: {phase!r}")

    def complete(self, continuation, response, query):
        effect = continuation.effect
        if effect.get("op") != OPERATION or effect.get("schema_version") != 1:
            raise SemanticChoiceError("Aurora Awakener continuation changed operation")
        if PENDING_ENTRY_CHOICE in effect:
            selected = tuple(effect.get("_selected") or ())
            return complete_revealed_entry_choice(continuation, response, query, selected)
        if effect.get("_phase") != "select" or effect.get("_stack_ref") != continuation.stack_ref:
            raise SemanticChoiceError("Aurora Awakener selection response lost its continuation")
        if not isinstance(response, Mapping) or set(response) - {"action", "action_id", "choice_schema", "cards"}:
            raise SemanticChoiceError("Submit precisely the offered permanent card selection")
        raw_cards = response.get("cards")
        if not isinstance(raw_cards, (list, tuple)) or any(type(ref) is not str or not ref for ref in raw_cards):
            raise SemanticChoiceError("Selected permanent cards must be object refs")
        selected = tuple(raw_cards)
        matched = tuple(effect.get("_matched") or ())
        if len(selected) != len(set(selected)) or any(ref not in matched for ref in selected):
            raise SemanticChoiceError("Choose distinct cards from the revealed permanent cards")
        looked = tuple(effect.get("_looked") or ())
        next_phase = "enter" if selected else "remainder"
        next_effect = FrozenMap({
            "op": OPERATION,
            "schema_version": 1,
            "player": effect["player"],
            "_phase": next_phase,
            "_stack_ref": continuation.stack_ref,
            "_looked": looked,
            **({"_selected": selected} if selected else {}),
        })
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))
