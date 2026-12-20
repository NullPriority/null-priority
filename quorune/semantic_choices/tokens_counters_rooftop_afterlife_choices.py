"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-264``
(``p2-b6-24``).

1. ``RooftopBypassChoiceHandler`` — Auto-continuing trigger handler emitting
   ``RooftopBypassIntent`` to create a 1/1 black Assassin creature token with
   menace when one or more nontoken creatures you control deal combat damage
   to a player.
2. ``AfterlifeInsuranceChoiceHandler`` — Auto-continuing spell handler emitting
   ``AfterlifeInsuranceIntent`` to grant creatures you control afterlife 1
   until end of turn and draw a card.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.tokens_counters_rooftop_afterlife_runtime import (
    AFTERLIFE_INSURANCE_CAPABILITY,
    AFTERLIFE_INSURANCE_HANDLER_ID,
    AFTERLIFE_INSURANCE_OP,
    ROOFTOP_BYPASS_CAPABILITY,
    ROOFTOP_BYPASS_HANDLER_ID,
    ROOFTOP_BYPASS_OP,
    AfterlifeInsuranceIntent,
    RooftopBypassIntent,
    _current_turn_sequence,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoicePreparation,
)


@dataclass(frozen=True)
class RooftopBypassChoiceHandler:
    handler_id: str = ROOFTOP_BYPASS_HANDLER_ID
    operation: str = ROOFTOP_BYPASS_OP
    capability: str = ROOFTOP_BYPASS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("111.1", "510.2", "603.2c", "702.111")
    capability_dependencies: tuple[str, ...] = (ROOFTOP_BYPASS_CAPABILITY,)
    private_data: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("RooftopBypassIntent",)
    replay_fixture: str = "p2_b6_24_rooftop_bypass"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_264",)

    def prepare(
        self,
        query: Any,
        *,
        controller: str,
        stack_ref: str,
        effect: Mapping[str, Any],
        source_ref: str = "",
        **_: Any,
    ) -> SemanticChoicePreparation:
        damaged_player = str(effect.get("damaged_player") or "")
        raw_dealers = effect.get("dealer_refs") or ()
        dealer_refs = tuple(str(r) for r in raw_dealers if r)
        continuation = FrozenMap(
            {
                "op": ROOFTOP_BYPASS_OP,
                "controller": controller,
                "stack_ref": stack_ref,
                "source_ref": source_ref or str(effect.get("source_ref") or ""),
                "damaged_player": damaged_player,
                "dealer_refs": dealer_refs,
            }
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="rooftop_bypass_mandatory_token"),
            continuation_effect=continuation,
        )

    def complete(
        self,
        query: Any,
        *,
        controller: str,
        stack_ref: str,
        effect: Mapping[str, Any],
        response: Any = None,
        source_ref: str = "",
        **_: Any,
    ) -> SemanticChoiceCompletion:
        damaged_player = str(effect.get("damaged_player") or "")
        raw_dealers = effect.get("dealer_refs") or ()
        dealer_refs = tuple(str(r) for r in raw_dealers if r)
        resolved_source = source_ref or str(effect.get("source_ref") or "")
        intent = RooftopBypassIntent(
            controller=controller,
            source_ref=resolved_source,
            stack_ref=stack_ref,
            damaged_player=damaged_player,
            dealer_refs=dealer_refs,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


@dataclass(frozen=True)
class AfterlifeInsuranceChoiceHandler:
    handler_id: str = AFTERLIFE_INSURANCE_HANDLER_ID
    operation: str = AFTERLIFE_INSURANCE_OP
    capability: str = AFTERLIFE_INSURANCE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("111.1", "121.1", "611.2", "702.135")
    capability_dependencies: tuple[str, ...] = (AFTERLIFE_INSURANCE_CAPABILITY,)
    private_data: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("AfterlifeInsuranceIntent",)
    replay_fixture: str = "p2_b6_24_afterlife_insurance"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_264",)

    def prepare(
        self,
        query: Any,
        *,
        controller: str,
        stack_ref: str,
        effect: Mapping[str, Any],
        source_ref: str = "",
        **_: Any,
    ) -> SemanticChoicePreparation:
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(query)
        continuation = FrozenMap(
            {
                "op": AFTERLIFE_INSURANCE_OP,
                "controller": controller,
                "stack_ref": stack_ref,
                "source_ref": source_ref or str(effect.get("source_ref") or ""),
                "turn_sequence": turn_seq,
            }
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="afterlife_insurance_mandatory_resolve"),
            continuation_effect=continuation,
        )

    def complete(
        self,
        query: Any,
        *,
        controller: str,
        stack_ref: str,
        effect: Mapping[str, Any],
        response: Any = None,
        source_ref: str = "",
        **_: Any,
    ) -> SemanticChoiceCompletion:
        turn_seq = effect.get("turn_sequence")
        if not isinstance(turn_seq, int) or isinstance(turn_seq, bool):
            turn_seq = _current_turn_sequence(query)
        resolved_source = source_ref or str(effect.get("source_ref") or "")
        intent = AfterlifeInsuranceIntent(
            controller=controller,
            source_ref=resolved_source,
            stack_ref=stack_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B6_24_CHOICE_HANDLERS = (
    RooftopBypassChoiceHandler(),
    AfterlifeInsuranceChoiceHandler(),
)
