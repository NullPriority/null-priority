"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-302``
(``p2-b7-02``).

1. ``VenomConnoisseurChoiceHandler`` — Mandatory Alliance triggered ability
   (no target or modal choice). Auto-continues and emits
   ``VenomConnoisseurIntent`` to grant deathtouch until end of turn to
   Venom Connoisseur (and to all creatures you control on the second
   resolution this turn).
2. ``BurnTheAccursedChoiceHandler`` — Targets any creature on the battlefield.
   On resolution, deals 5 damage to that creature and 2 damage to its
   controller, and installs a CR 614.1a / CR 400.7 replacement rider to exile
   that creature instead if it would die this turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_02_runtime import (
    BURN_CAPABILITY,
    BURN_CONTROLLER_DAMAGE,
    BURN_CREATURE_DAMAGE,
    BURN_HANDLER_ID,
    BURN_NAME,
    BURN_OP,
    VENOM_CAPABILITY,
    VENOM_HANDLER_ID,
    VENOM_NAME,
    VENOM_OP,
    BurnTheAccursedIntent,
    VenomConnoisseurIntent,
    legal_burn_the_accursed_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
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
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class VenomConnoisseurChoiceHandler:
    handler_id: str = VENOM_HANDLER_ID
    operation: str = VENOM_OP
    capability: str = VENOM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 608.2",
        "CR 613.1f",
        "CR 702.2",
    )
    capability_dependencies: tuple[str, ...] = (VENOM_CAPABILITY,)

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
        intent = VenomConnoisseurIntent(
            controller=controller,
            source_ref=source_ref,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="venom_connoisseur_mandatory_trigger"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{VENOM_NAME} requires no player choice and should not reach complete()"
        )


@dataclass(frozen=True)
class BurnTheAccursedChoiceHandler:
    handler_id: str = BURN_HANDLER_ID
    operation: str = BURN_OP
    capability: str = BURN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 120.3",
        "CR 400.7",
        "CR 608.2",
        "CR 614.1a",
    )
    capability_dependencies: tuple[str, ...] = (BURN_CAPABILITY,)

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
        legal_refs = legal_burn_the_accursed_targets(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BURN_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BURN_NAME,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {BURN_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BurnTheAccursedIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    creature_damage=BURN_CREATURE_DAMAGE,
                    controller_damage=BURN_CONTROLLER_DAMAGE,
                ),
            ),
        )


P2_B7_02_CHOICE_HANDLERS = (
    VenomConnoisseurChoiceHandler(),
    BurnTheAccursedChoiceHandler(),
)
