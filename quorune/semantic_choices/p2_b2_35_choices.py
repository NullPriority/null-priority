"""Stage B semantic choice handlers for P2 Batch 2 ``p2-sb-50`` (``p2-b2-35``).

Covers:
1. Thrill-Kill Disciple — ``ThrillKillSquadDiscardChoiceHandler`` (actor-private hand discard
   for paying ``Squad—{1}, Discard a card``).
2. Kate Stewart — ``KateStewartAttackChoiceHandler`` (optional ``{8}`` payment when Kate Stewart
   attacks to give attacking creatures +X/+X until end of turn).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_35_runtime import (
    KATE_STEWART_ATTACK_HANDLER_ID,
    KATE_STEWART_ATTACK_OP,
    KATE_STEWART_NAME,
    KATE_STEWART_RUNTIME_DEPS,
    KateStewartPayAndPumpIntent,
    THRILL_KILL_DISCARD_HANDLER_ID,
    THRILL_KILL_DISCARD_OP,
    THRILL_KILL_NAME,
    THRILL_KILL_RUNTIME_DEPS,
    ThrillKillPaySquadCostIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class ThrillKillSquadDiscardChoiceHandler:
    operation: str = THRILL_KILL_DISCARD_OP
    handler_id: str = THRILL_KILL_DISCARD_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("601.2f", "601.2h", "701.9a", "702.157a")
    capability_dependencies: tuple[str, ...] = THRILL_KILL_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_35_version",
        "player",
        "squad_count",
        "_spell_ref",
        "_legal_discard_refs",
        "_can_pay_mana",
    )
    private_data: tuple[str, ...] = ("_legal_discard_refs",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ThrillKillPaySquadCostIntent",)
    replay_fixture: str = "thrill-kill-disciple"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_50",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        squad_count = effect.get("squad_count")
        legal_refs = effect.get("_legal_discard_refs")
        can_pay = bool(effect.get("_can_pay_mana"))
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(squad_count) is not int
            or squad_count < 0
            or not isinstance(legal_refs, (list, tuple))
        ):
            raise SemanticChoiceError("Thrill-Kill Disciple Squad discard effect is malformed")
        if squad_count == 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Squad paid 0 times."),
            )
        legal_tuple = tuple(str(ref) for ref in legal_refs if type(ref) is str and ref)
        if not can_pay or len(legal_tuple) < squad_count:
            reason = (
                f"Cannot pay {{{squad_count}}} for {THRILL_KILL_NAME} Squad."
                if not can_pay
                else f"Not enough cards in hand to discard {squad_count} for {THRILL_KILL_NAME} Squad."
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=reason),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{THRILL_KILL_NAME}: Discard {squad_count} card(s) to pay Squad "
                    f"({squad_count}x {{1}}, Discard a card)."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(legal_tuple)),
                    ("hand",),
                    minimum=squad_count,
                    maximum=squad_count,
                    optional=False,
                    visibility="actor_private",
                    owner_relation="you",
                ),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        squad_count = effect.get("squad_count")
        legal_refs = effect.get("_legal_discard_refs")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(squad_count) is not int
            or not isinstance(legal_refs, (list, tuple))
        ):
            raise SemanticChoiceError("Thrill-Kill Disciple Squad continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != squad_count:
            raise SemanticChoiceError(f"Choose exactly {squad_count} card(s) to discard for Squad")
        legal_set = {str(ref) for ref in legal_refs if type(ref) is str and ref}
        if len(set(selected)) != len(selected) or any(
            type(ref) is not str or ref not in legal_set for ref in selected
        ):
            raise SemanticChoiceError("Squad discard selection contains invalid or duplicate cards")
        intent = ThrillKillPaySquadCostIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            spell_ref=str(effect.get("_spell_ref") or ""),
            squad_count=squad_count,
            discard_refs=tuple(selected),
            reason=THRILL_KILL_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class KateStewartAttackChoiceHandler:
    operation: str = KATE_STEWART_ATTACK_OP
    handler_id: str = KATE_STEWART_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.1", "508.3a", "603.2", "118.12", "611.2c", "613.4c", "122.1")
    capability_dependencies: tuple[str, ...] = KATE_STEWART_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_35_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
        "_source_ref",
        "_can_pay_eight",
        "_current_x",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("KateStewartPayAndPumpIntent",)
    replay_fixture: str = "kate-stewart"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_50",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        can_pay = bool(effect.get("_can_pay_eight"))
        current_x = effect.get("_current_x", 0)
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Kate Stewart attack effect is malformed")
        if not can_pay:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=f"Cannot pay {{8}} for {KATE_STEWART_NAME}."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{KATE_STEWART_NAME}: You may pay {{8}}. If you do, attacking creatures get "
                    f"+{current_x}/+{current_x} until end of turn (X = time counters among permanents you control)."
                ),
                choice=ScalarChoice("decision", legal_values=("pay", "decline")),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Kate Stewart attack continuation is invalid")
        decision = response.get("decision")
        if decision not in ("pay", "decline"):
            raise SemanticChoiceError(f"Invalid Kate Stewart choice {decision!r}; expected 'pay' or 'decline'")
        if decision == "decline":
            return SemanticChoiceCompletion()
        intent = KateStewartPayAndPumpIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            source_ref=str(effect.get("_source_ref") or ""),
            reason=KATE_STEWART_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_35_CHOICE_HANDLERS = (
    ThrillKillSquadDiscardChoiceHandler(),
    KateStewartAttackChoiceHandler(),
)

__all__ = [
    "KateStewartAttackChoiceHandler",
    "P2_B2_35_CHOICE_HANDLERS",
    "ThrillKillSquadDiscardChoiceHandler",
]
