from __future__ import annotations

"""Choose exact untapped artifacts, creatures, or lands to tap for each fade counter on the source."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.upkeep_fade_counter_tap import (
    UPKEEP_FADE_TAP_CAPABILITY,
    UPKEEP_FADE_TAP_FIELD,
    UPKEEP_FADE_TAP_OPERATION,
    UPKEEP_FADE_TAP_TYPES,
    decode_resolved_upkeep_fade_tap,
    forced_tap_all_eligible_effect,
)
from ..semantic_runtime.intents import RecordChoiceIntent, SetPermanentsTappedIntent
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)

_LOCAL_FIELDS = {"_choice_actor", "_legal_objects", "_stack_label"}
_RESPONSE_FIELDS = {
    "objects",
    "action",
    "action_id",
    "a",
    "cap",
    "reason",
    "plan",
    "next",
    "choice_schema",
}
_ELIGIBLE_TYPES = frozenset(UPKEEP_FADE_TAP_TYPES)


def _eligible(row, actor: str) -> bool:
    return bool(
        row is not None
        and row.zone == "battlefield"
        and not row.phased_out
        and not row.tapped
        and row.controller == actor
        and (_ELIGIBLE_TYPES & set(row.types))
    )


@dataclass(frozen=True, slots=True)
class UpkeepFadeCounterTapChoiceHandler:
    operation: str = UPKEEP_FADE_TAP_OPERATION
    handler_id: str = "choice.public.upkeep-fade-counter-tap.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 101.3", "CR 503.1", "CR 603.3b", "CR 608.2c", "CR 608.2h", "CR 701.26a")
    capability_dependencies: tuple[str, ...] = (
        UPKEEP_FADE_TAP_CAPABILITY,
        "permanent.tap.effect",
        "permanent.tap_state.fixed_set",
    )
    continuation_fields: tuple[str, ...] = (
        "player",
        "counter",
        "count",
        "types_any",
        "schema_version",
        UPKEEP_FADE_TAP_FIELD,
        "_choice_actor",
        "_legal_objects",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "objects", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("SetPermanentsTappedIntent", "tap_state.set_permanent_tapped")
    replay_fixture: str = "upkeep-fade-counter-tap"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_tangle_wars",)

    def prepare(self, effect, context):
        try:
            player, count = decode_resolved_upkeep_fade_tap(effect)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if player != context.actor:
            raise SemanticChoiceError("Upkeep fade-counter tap choice belongs to the active upkeep player")
        rows = tuple(
            sorted(
                (row for row in context.query.objects(zones=("battlefield",), controller=player) if _eligible(row, player)),
                key=lambda row: row.ref,
            )
        )
        if not rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="no eligible untapped permanents"),
            )
        if len(rows) <= count:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="all eligible untapped permanents must be tapped",
                    prepend_effects=(FrozenMap(forced_tap_all_eligible_effect(player)),),
                ),
            )
        if any(not row.logical_object_id for row in rows):
            raise SemanticChoiceError("An eligible permanent lacks a current incarnation")
        refs = tuple(row.ref for row in rows)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Tap {count} untapped artifact, creature, or land permanent(s) you control.",
                choice=ObjectChoice(
                    field_name="objects",
                    legal_refs=refs,
                    zones=("battlefield",),
                    minimum=count,
                    maximum=count,
                    optional=False,
                ),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "count": count,
                    "objects": [{"id": row.ref, "name": row.printed_name} for row in rows],
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_choice_actor": player,
                "_stack_label": context.stack_label,
                "_legal_objects": {row.ref: row.logical_object_id for row in rows},
            }),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        base = {k: v for k, v in effect.items() if k not in _LOCAL_FIELDS}
        try:
            player, count = decode_resolved_upkeep_fade_tap(base)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if set(effect) != set(base) | _LOCAL_FIELDS or player != effect.get("_choice_actor"):
            raise SemanticChoiceError("Upkeep fade-counter tap continuation fields or actor changed")
        raw = response.get("objects")
        if (
            set(response) - _RESPONSE_FIELDS
            or not isinstance(raw, (list, tuple))
            or len(raw) != count
            or any(type(ref) is not str or not ref for ref in raw)
            or len(set(raw)) != len(raw)
        ):
            raise SemanticChoiceError(f"Choose exactly {count} distinct eligible permanents to tap")
        legal = effect["_legal_objects"]
        if not isinstance(legal, Mapping):
            raise SemanticChoiceError("Upkeep fade-counter tap choice has no pinned incarnations")
        for ref in raw:
            row = query.object(ref, zones=("battlefield",))
            if not _eligible(row, player) or row.logical_object_id != legal.get(ref):
                raise SemanticChoiceError("A chosen permanent is stale or ineligible")
        selected = tuple(raw)
        return SemanticChoiceCompletion(
            intents=(
                SetPermanentsTappedIntent(
                    object_refs=selected,
                    actor=player,
                    tapped=True,
                    reason=effect["_stack_label"],
                ),
                RecordChoiceIntent(
                    actor=player,
                    event_code="permanent.tap.choice",
                    message=f"{player} tapped {len(selected)} permanent(s) for upkeep fade counters.",
                    details=FrozenMap({"stack": continuation.stack_ref, "objects": selected}),
                ),
            )
        )


__all__ = ["UpkeepFadeCounterTapChoiceHandler"]
