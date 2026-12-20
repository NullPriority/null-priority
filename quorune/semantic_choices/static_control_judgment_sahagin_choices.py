"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-238``
(``p2-b5-58``).

1. ``JudgmentBoltChoiceHandler`` — Targets a creature on the battlefield; on
   completion emits ``JudgmentBoltIntent`` which deals 5 damage to that creature
   and X damage to its controller, where X is the number of Equipment you
   control at resolution time.
2. ``SahaginTriggerChoiceHandler`` — Deterministic triggered ability with no
   player choice. Evaluates the CR 603.4 intervening-if condition (noncreature
   spell cast by controller with at least four mana spent) and either
   auto-continues with reason or emits ``SahaginTriggerIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_judgment_sahagin_runtime import (
    JUDGMENT_BOLT_CAPABILITY,
    JUDGMENT_BOLT_HANDLER_ID,
    JUDGMENT_BOLT_NAME,
    JUDGMENT_BOLT_OP,
    SAHAGIN_CAPABILITY,
    SAHAGIN_HANDLER_ID,
    SAHAGIN_NAME,
    SAHAGIN_OP,
    JudgmentBoltIntent,
    SahaginTriggerIntent,
    _current_turn_sequence,
    _extract_mana_spent,
    legal_creature_targets,
    sahagin_trigger_qualifies,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_creature_ref",
            "target_ref",
            "object_ref",
            "creature_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class JudgmentBoltChoiceHandler:
    handler_id: str = JUDGMENT_BOLT_HANDLER_ID
    operation: str = JUDGMENT_BOLT_OP
    capability: str = JUDGMENT_BOLT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3",
        "CR 120.3e",
        "CR 301.5",
        "CR 608.2",
        "CR 608.2h",
    )
    capability_dependencies: tuple[str, ...] = (JUDGMENT_BOLT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_creature_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{JUDGMENT_BOLT_NAME}: Choose target creature.",
            choice=ScalarChoice(
                field_name="target_creature_ref",
                legal_values=targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": JUDGMENT_BOLT_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_single_ref(response, "target_creature_ref")
        legal = set(legal_creature_targets(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {JUDGMENT_BOLT_NAME}: {target_ref}"
            )
        return SemanticChoiceCompletion(
            intents=(
                JudgmentBoltIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_creature_ref=target_ref,
                ),
            )
        )


@dataclass(frozen=True)
class SahaginTriggerChoiceHandler:
    handler_id: str = SAHAGIN_HANDLER_ID
    operation: str = SAHAGIN_OP
    capability: str = SAHAGIN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 400.7",
        "CR 509.1b",
        "CR 603.4",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (SAHAGIN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        if not sahagin_trigger_qualifies(host_or_query, controller, effect, item):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="intervening_if_not_met"),
                continuation_effect=None,
            )
        mana_spent = _extract_mana_spent(effect, item)
        spell_ref = str(effect.get("spell_ref") or "")
        spell_type_line = str(effect.get("spell_type_line") or "")
        request = SemanticChoiceRequest(
            prompt=f"{SAHAGIN_NAME}: Resolve trigger (+1/+1 counter and can't be blocked this turn).",
            choice=ScalarChoice(
                field_name="confirm",
                legal_values=("resolve",),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SAHAGIN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mana_spent": mana_spent,
                    "spell_ref": spell_ref,
                    "spell_type_line": spell_type_line,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        if not sahagin_trigger_qualifies(host_or_query, controller, effect, item):
            return SemanticChoiceCompletion(intents=())
        mana_spent = _extract_mana_spent(effect, item)
        spell_ref = str(effect.get("spell_ref") or "")
        spell_type_line = str(effect.get("spell_type_line") or "")
        return SemanticChoiceCompletion(
            intents=(
                SahaginTriggerIntent(
                    controller=controller,
                    source_ref=source_ref,
                    turn_sequence=_current_turn_sequence(host_or_query),
                    mana_spent=mana_spent,
                    spell_ref=spell_ref,
                    spell_type_line=spell_type_line,
                ),
            )
        )


P2_B5_58_CHOICE_HANDLERS: tuple[Any, ...] = (
    JudgmentBoltChoiceHandler(),
    SahaginTriggerChoiceHandler(),
)
