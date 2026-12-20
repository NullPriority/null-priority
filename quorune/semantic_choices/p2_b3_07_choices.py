"""Stage B semantic choice handlers for P2 spoke ``p2-sb-67`` (``p2-b3-07``).

1. ``GylwainRoleChoiceHandler`` — controller chooses Royal, Sorcerer, or Monster
   Role token on Gylwain's ETB trigger (CR 111.10 / 303.4g / 603.2 / 700.2a).
2. ``RetetherAuraAttachChoiceHandler`` — controller chooses which legal creature
   each returning Aura from their graveyard enchants (CR 303.4f / 608.2c).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_07_runtime import (
    GYLWAIN_ETB_DEPS,
    GYLWAIN_ETB_HANDLER_ID,
    GYLWAIN_ETB_OP,
    GYLWAIN_NAME,
    GYLWAIN_ROLE_OPTIONS,
    RETETHER_DEPS,
    RETETHER_HANDLER_ID,
    RETETHER_NAME,
    RETETHER_OP,
    GylwainEtbRoleIntent,
    RetetherReturnAurasIntent,
    is_creature_type_line,
    retether_aura_candidates,
)
from .model import (
    AutoContinue,
    DecisionMapChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _query_type_line(row: Any, query: Any) -> str:
    tl = getattr(row, "type_line", None)
    if tl:
        return str(tl)
    types = getattr(row, "types", None)
    if types:
        return " ".join(str(t) for t in types)
    del query
    return ""


def _build_gylwain_intent(effect: Mapping[str, Any], role_name: str | None) -> GylwainEtbRoleIntent:
    return GylwainEtbRoleIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        entering_ref=str(effect.get("entering_ref") or ""),
        entering_logical_object_id=str(effect.get("entering_logical_object_id") or ""),
        role_name=role_name,
        reason=GYLWAIN_NAME,
    )


def _build_retether_intent(
    effect: Mapping[str, Any],
    assignments: tuple[tuple[str, str], ...],
) -> RetetherReturnAurasIntent:
    return RetetherReturnAurasIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        assignments=assignments,
        reason=RETETHER_NAME,
    )


@dataclass(frozen=True, slots=True)
class GylwainRoleChoiceHandler:
    requires_round_responder: bool = False
    operation: str = GYLWAIN_ETB_OP
    handler_id: str = GYLWAIN_ETB_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("111.10", "303.4g", "603.2", "700.2a", "704.5z")
    capability_dependencies: tuple[str, ...] = GYLWAIN_ETB_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_07_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "entering_ref",
        "entering_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("GylwainEtbRoleIntent",)
    replay_fixture: str = "gylwain-casting-director-etb-role"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_67",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only Gylwain's controller chooses the Role token")

        entering_ref = str(effect.get("entering_ref") or "")
        continuation = FrozenMap({
            "p2_b3_07_version": 1,
            "controller": controller,
            "stack_ref": str(effect["stack_ref"]),
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
            "entering_ref": entering_ref,
            "entering_logical_object_id": str(effect.get("entering_logical_object_id") or ""),
        })

        target = context.query.object(entering_ref, zones=("battlefield",)) if entering_ref else None
        if (
            target is None
            or bool(getattr(target, "phased_out", False))
            or not is_creature_type_line(_query_type_line(target, context.query))
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(_build_gylwain_intent(continuation, None),),
                auto_continue=AutoContinue(reason="Entering creature is no longer on the battlefield"),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose a Role token to create attached to that creature.",
                choice=ScalarChoice(
                    field_name="role",
                    legal_values=GYLWAIN_ROLE_OPTIONS,
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(self, continuation: Any, response: Any, query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        role = response.get("role") if isinstance(response, Mapping) else getattr(response, "value", None)
        if role not in GYLWAIN_ROLE_OPTIONS:
            raise SemanticChoiceError(f"Role choice {role!r} must be one of {GYLWAIN_ROLE_OPTIONS}")
        return SemanticChoiceCompletion(intents=(_build_gylwain_intent(effect, str(role)),))


@dataclass(frozen=True, slots=True)
class RetetherAuraAttachChoiceHandler:
    requires_round_responder: bool = False
    operation: str = RETETHER_OP
    handler_id: str = RETETHER_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("303.4f", "608.2c", "701.3a")
    capability_dependencies: tuple[str, ...] = RETETHER_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_07_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "legal_creatures_by_aura",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("RetetherReturnAurasIntent",)
    replay_fixture: str = "retether-return-auras-to-creatures"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_67",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only Retether's controller chooses which creatures its Auras enchant")

        state = getattr(context.query, "state", None)
        card_db = getattr(context.query, "card_db", None)
        candidates: list[tuple[str, list[str]]] = (
            retether_aura_candidates(state, card_db, controller)
            if state is not None
            else []
        )
        legal_map = FrozenMap({aura_ref: tuple(creatures) for aura_ref, creatures in candidates})
        continuation = FrozenMap({
            "p2_b3_07_version": 1,
            "controller": controller,
            "stack_ref": str(effect["stack_ref"]),
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
            "legal_creatures_by_aura": legal_map,
        })

        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(_build_retether_intent(continuation, ()),),
                auto_continue=AutoContinue(reason="No Aura cards in graveyard can enchant a creature on the battlefield"),
            )

        if all(len(creatures) == 1 for _, creatures in candidates):
            auto_assignments = tuple((aura_ref, creatures[0]) for aura_ref, creatures in candidates)
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(_build_retether_intent(continuation, auto_assignments),),
                auto_continue=AutoContinue(reason="Each returning Aura has a unique legal creature"),
            )

        aura_refs = tuple(aura_ref for aura_ref, _ in candidates)
        all_creatures = tuple(sorted({c for _, creatures in candidates for c in creatures}))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose a creature for each returning Aura card to enchant.",
                choice=DecisionMapChoice(
                    field_name="assignments",
                    legal_refs=aura_refs,
                    required=len(aura_refs),
                    legal_values=all_creatures,
                    companion_schema=FrozenMap({
                        "legal_creatures_by_aura": {a: list(cs) for a, cs in candidates},
                    }),
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(self, continuation: Any, response: Any, query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        legal_map = effect.get("legal_creatures_by_aura") or {}
        raw_map = response.get("assignments") if isinstance(response, Mapping) else getattr(response, "value", None)
        if not isinstance(raw_map, Mapping):
            raise SemanticChoiceError("Retether assignments must be a mapping of aura_ref -> creature_ref")
        if set(raw_map.keys()) != set(legal_map.keys()):
            raise SemanticChoiceError("Retether must assign every returnable Aura card exactly once")
        assignments: list[tuple[str, str]] = []
        for aura_ref in sorted(legal_map.keys()):
            chosen = str(raw_map[aura_ref])
            allowed = set(legal_map[aura_ref])
            if chosen not in allowed:
                raise SemanticChoiceError(f"Aura {aura_ref!r} cannot legally enchant creature {chosen!r}")
            assignments.append((aura_ref, chosen))
        return SemanticChoiceCompletion(intents=(_build_retether_intent(effect, tuple(assignments)),))


P2_B3_07_CHOICE_HANDLERS = (
    GylwainRoleChoiceHandler(),
    RetetherAuraAttachChoiceHandler(),
)
