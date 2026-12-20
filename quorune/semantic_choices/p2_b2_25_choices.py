"""Stage B semantic choice handlers for P2 Bundle ``p2-b2-25`` (``p2-sb-39``).

1. ``SontaranGeneralBattalionChoiceHandler`` — sequential APNAP per-opponent selection
   of up to one target creature controlled by each opponent to goad (until controller's
   next turn) and prevent from blocking this turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_25_runtime import (
    SONTARAN_BATTALION_DEPS,
    SONTARAN_BATTALION_HANDLER_ID,
    SONTARAN_BATTALION_OP,
    SONTARAN_NAME,
    SontaranGeneralBattalionIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _legal_opponent_creature_rows(query: Any, opponent: str) -> list[Any]:
    rows = query.objects(zones=("battlefield",), controller=opponent)
    legal: list[Any] = []
    for row in rows:
        if getattr(row, "phased_out", False):
            continue
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if "creature" not in types:
            continue
        keywords = {str(k).casefold() for k in (getattr(row, "keywords", ()) or ())}
        if "shroud" in keywords or "hexproof" in keywords:
            continue
        legal.append(row)
    return sorted(legal, key=lambda r: r.ref)


def _build_intent(effect: Mapping[str, Any], selected: list[tuple[str, str, str]]) -> SontaranGeneralBattalionIntent:
    return SontaranGeneralBattalionIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        targets=tuple(selected),
        reason=SONTARAN_NAME,
    )


def _parse_selected(raw: Any) -> list[tuple[str, str, str]]:
    result: list[tuple[str, str, str]] = []
    if not raw:
        return result
    for entry in raw:
        if isinstance(entry, (list, tuple)) and len(entry) == 3:
            result.append((str(entry[0]), str(entry[1]), str(entry[2])))
    return result


@dataclass(frozen=True, slots=True)
class SontaranGeneralBattalionChoiceHandler:
    requires_round_responder: bool = False
    operation: str = SONTARAN_BATTALION_OP
    handler_id: str = SONTARAN_BATTALION_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.1a", "608.2b", "701.15a", "701.15b")
    capability_dependencies: tuple[str, ...] = SONTARAN_BATTALION_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_25_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "remaining_opponents",
        "current_opponent",
        "selected_targets",
        "_candidate_pairs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("SontaranGeneralBattalionIntent",)
    replay_fixture: str = "sontaran-general-battalion"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_39",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller chooses Sontaran General targets")

        # Handle direct pre-bound stack targets (if targets were already supplied on the stack item).
        prebound = effect.get("prebound_targets")
        if prebound:
            selected: list[tuple[str, str, str]] = []
            seen_opp: set[str] = set()
            all_rows = {r.ref: r for r in context.query.objects(zones=("battlefield",))}
            for ref in prebound:
                row = all_rows.get(str(ref))
                if row is None or row.controller == controller or row.controller in seen_opp:
                    continue
                seen_opp.add(row.controller)
                selected.append((row.ref, str(row.logical_object_id), str(row.controller)))
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="Resolved Sontaran General pre-bound targets."),
                preparation_intents=(_build_intent({**dict(effect), "controller": controller}, selected),),
            )

        selected = _parse_selected(effect.get("selected_targets"))
        if "remaining_opponents" not in effect:
            remaining = tuple(p for p in context.query.apnap_order if p != controller and p in context.query.active_seats)
        else:
            remaining = tuple(str(p) for p in (effect.get("remaining_opponents") or ()))

        # Advance past departed opponents or opponents with zero legal creature targets.
        while remaining:
            opp = remaining[0]
            rest = remaining[1:]
            if opp not in context.query.active_seats:
                remaining = rest
                continue
            rows = _legal_opponent_creature_rows(context.query, opp)
            if not rows:
                remaining = rest
                continue
            candidate_pairs = tuple((r.ref, str(r.logical_object_id)) for r in rows)
            cont = FrozenMap({
                "op": self.operation,
                "p2_b2_25_version": 1,
                "controller": controller,
                "stack_ref": str(effect["stack_ref"]),
                "source_object_id": str(effect.get("source_object_id") or ""),
                "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                "remaining_opponents": rest,
                "current_opponent": opp,
                "selected_targets": tuple(selected),
                "_candidate_pairs": candidate_pairs,
            })
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{SONTARAN_NAME}: Choose up to one target creature controlled by {opp} to goad (it can't block this turn).",
                    choice=ObjectChoice(
                        "cards",
                        tuple(ref for ref, _ in candidate_pairs),
                        ("battlefield",),
                        minimum=0,
                        maximum=1,
                        optional=True,
                        visibility="public",
                        owner_relation="opponent",
                    ),
                ),
                continuation_effect=cont,
            )

        # All opponents processed: emit the single combined execution intent.
        intent = _build_intent({**dict(effect), "controller": controller}, selected)
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap({**dict(effect), "controller": controller, "selected_targets": tuple(selected)}),
            auto_continue=AutoContinue(reason="All opponents resolved for Sontaran General battalion."),
            preparation_intents=(intent,),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        current_opponent = str(effect["current_opponent"])
        candidate_map = {str(ref): str(lid) for ref, lid in (effect.get("_candidate_pairs") or ())}
        selected = _parse_selected(effect.get("selected_targets"))

        chosen_raw = response.get("cards")
        if chosen_raw is None:
            chosen_raw = response.get("refs")
        if chosen_raw is None:
            chosen_raw = ()
        if not isinstance(chosen_raw, (list, tuple)):
            raise SemanticChoiceError("Sontaran General target response must be a sequence")
        if len(chosen_raw) > 1:
            raise SemanticChoiceError("Sontaran General allows at most one target creature per opponent")
        for ref in chosen_raw:
            ref_s = str(ref)
            if ref_s not in candidate_map:
                raise SemanticChoiceError(f"Illegal Sontaran General target: {ref_s}")
            selected.append((ref_s, candidate_map[ref_s], current_opponent))

        remaining = tuple(str(p) for p in (effect.get("remaining_opponents") or ()))
        if not remaining:
            intent = _build_intent(effect, selected)
            return SemanticChoiceCompletion(intents=(intent,))

        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": self.operation,
                    "p2_b2_25_version": 1,
                    "controller": str(effect["controller"]),
                    "stack_ref": str(effect["stack_ref"]),
                    "source_object_id": str(effect.get("source_object_id") or ""),
                    "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                    "remaining_opponents": remaining,
                    "selected_targets": tuple(selected),
                }),
            )
        )


P2_B2_25_CHOICE_HANDLERS = (
    SontaranGeneralBattalionChoiceHandler(),
)

__all__ = [
    "P2_B2_25_CHOICE_HANDLERS",
    "SontaranGeneralBattalionChoiceHandler",
]
