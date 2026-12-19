"""Semantic choice handler for Redoubled Stormsinger per-token attacking destinations."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.redoubled_stormsinger import (
    CAPABILITY,
    CHOICE_HANDLER_ID,
    CHOICE_OPERATION,
    MARKER_FIELD,
    OPERATION,
)
from .model import (
    AutoContinue,
    DecisionMapChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .token_destination_plans import legal_attacking_destinations


@dataclass(frozen=True, slots=True)
class RedoubledStormsingerChoiceHandler:
    operation: str = CHOICE_OPERATION
    handler_id: str = CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.4", "603.7b", "707.2")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version",
        "player",
        "batch",
        "slot_counts",
        "destinations",
        "replacement_selections",
        "_token_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("destinations", "token_ids")
    mutation_path: tuple[str, ...] = ("create_token", "schedule_delayed_trigger")
    replay_fixture: str = "redoubled-stormsinger-attack-copy-tokens"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_mishra_storm",)

    def prepare(self, effect, context):
        actor = effect.get("player")
        if type(actor) is not str or not actor or actor != context.actor:
            raise SemanticChoiceError("Redoubled Stormsinger choice belongs to the trigger controller")
        batch = tuple(thaw_value(entry) for entry in effect.get("batch") or ())
        slot_counts = tuple(int(c) for c in effect.get("slot_counts") or ())
        replacements = tuple(thaw_value(r) for r in effect.get("replacement_selections") or ())
        if not batch or len(batch) != len(slot_counts):
            raise SemanticChoiceError("Redoubled Stormsinger choice batch is malformed")
        total_slots = sum(slot_counts)
        if total_slots <= 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="No token copies to create"),
            )
        destinations = legal_attacking_destinations(context.query, actor)
        if len(destinations) <= 1:
            assigned = (destinations[0],) * total_slots if destinations else ()
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="Single or no defending recipient",
                    prepend_effects=(FrozenMap({
                        "op": OPERATION,
                        MARKER_FIELD: 1,
                        "stage": "commit",
                        "batch": batch,
                        "slot_counts": slot_counts,
                        "destinations": assigned,
                        "replacement_selections": replacements,
                    }),),
                ),
            )
        token_ids = tuple(f"stormsinger:{idx}" for idx in range(total_slots))
        continuation = FrozenMap({
            "op": CHOICE_OPERATION,
            "schema_version": 1,
            "player": actor,
            "batch": batch,
            "slot_counts": slot_counts,
            "destinations": destinations,
            "replacement_selections": replacements,
            "_token_ids": token_ids,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose what each Redoubled Stormsinger token copy is attacking.",
                choice=DecisionMapChoice(
                    field_name="attacking",
                    legal_refs=token_ids,
                    required=len(token_ids),
                    legal_values=destinations,
                ),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "operation": CHOICE_OPERATION,
                    "destinations": destinations,
                    "token_ids": token_ids,
                }),
            ),
            continuation_effect=continuation,
        )

    def complete(self, continuation, response, query):
        eff = continuation.effect
        actor = eff["player"]
        if continuation.semantic_frame.controller != actor:
            raise SemanticChoiceError("Only the trigger controller may assign Redoubled Stormsinger tokens")
        raw = response.get("attacking")
        if not isinstance(raw, Mapping):
            raise SemanticChoiceError("Redoubled Stormsinger assignments must be an object map")
        token_ids = tuple(str(v) for v in eff.get("_token_ids") or ())
        offered = set(str(v) for v in eff.get("destinations") or ())
        live = set(legal_attacking_destinations(query, actor))
        decisions = {str(k): str(v) for k, v in raw.items()}
        if (
            set(decisions) != set(token_ids)
            or any(val not in offered or val not in live for val in decisions.values())
        ):
            raise SemanticChoiceError("Redoubled Stormsinger attacking assignments are stale or illegal")
        assigned = tuple(decisions[tid] for tid in token_ids)
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap({
                "op": OPERATION,
                MARKER_FIELD: 1,
                "stage": "commit",
                "batch": thaw_value(eff["batch"]),
                "slot_counts": tuple(int(c) for c in eff["slot_counts"]),
                "destinations": assigned,
                "replacement_selections": thaw_value(eff.get("replacement_selections") or ()),
            }),)
        )
