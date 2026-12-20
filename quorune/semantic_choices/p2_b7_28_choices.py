"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-328``
(``p2-b7-28``).

1. ``MassManipulationChoiceHandler`` — Lets the controller choose X target
   creatures and/or planeswalkers on the battlefield and gain control of them.
2. ``CavalcadeOfCalamityChoiceHandler`` — Auto-continues Cavalcade of
   Calamity's attack trigger to deal 1 damage to the attacked player or
   planeswalker when an attacking creature you control has power 1 or less.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_28_runtime import (
    CAVALCADE_OF_CALAMITY_CAPABILITY,
    CAVALCADE_OF_CALAMITY_DAMAGE,
    CAVALCADE_OF_CALAMITY_HANDLER_ID,
    CAVALCADE_OF_CALAMITY_NAME,
    CAVALCADE_OF_CALAMITY_OP,
    MASS_MANIPULATION_CAPABILITY,
    MASS_MANIPULATION_HANDLER_ID,
    MASS_MANIPULATION_NAME,
    MASS_MANIPULATION_OP,
    CavalcadeOfCalamityDamageIntent,
    MassManipulationResolveIntent,
    _card_power,
    _legal_mass_manipulation_refs,
    _resolve_attacked_defender,
    _resolve_attacker_card,
    _resolve_x_value,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(
                f"Expected string refs for '{field_name}', got {response!r}"
            )
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_ref_tuple(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


class MassManipulationChoiceHandler:
    handler_id: str = MASS_MANIPULATION_HANDLER_ID
    operation: str = MASS_MANIPULATION_OP
    capability: str = MASS_MANIPULATION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.3a", "CR 608.2", "CR 613.1b", "CR 701.10")
    capability_dependencies: tuple[str, ...] = (MASS_MANIPULATION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _resolve_x_value(effect, item)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        cont["x_value"] = x_value

        if x_value <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="x_is_zero"),
                continuation_effect=FrozenMap(cont),
            )

        legal_refs = _legal_mass_manipulation_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap(cont),
            )

        target_count = min(x_value, len(legal_refs))
        request = SemanticChoiceRequest(
            prompt=(
                f"{MASS_MANIPULATION_NAME}: choose {target_count} target "
                "creature(s) and/or planeswalker(s) to gain control of."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=target_count,
                maximum=target_count,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MASS_MANIPULATION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _resolve_x_value(effect, item)
        if request is None:
            return SemanticChoiceCompletion(
                intents=(
                    MassManipulationResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        x_value=x_value,
                        target_refs=(),
                    ),
                ),
                prepend_effects=(),
            )
        legal_refs = tuple(request.choice.legal_refs)
        selected = _extract_ref_tuple(response, "target_refs")
        if len(set(selected)) != len(selected):
            raise SemanticChoiceError(
                f"Duplicate target refs for {MASS_MANIPULATION_NAME}: {selected!r}"
            )
        for ref in selected:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target ref for {MASS_MANIPULATION_NAME}: {ref!r}"
                )
        expected = int(request.choice.minimum)
        if len(selected) != expected:
            raise SemanticChoiceError(
                f"{MASS_MANIPULATION_NAME} requires {expected} target(s), got {len(selected)}"
            )
        return SemanticChoiceCompletion(
            intents=(
                MassManipulationResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    x_value=x_value,
                    target_refs=selected,
                ),
            ),
            prepend_effects=(),
        )


class CavalcadeOfCalamityChoiceHandler:
    handler_id: str = CAVALCADE_OF_CALAMITY_HANDLER_ID
    operation: str = CAVALCADE_OF_CALAMITY_OP
    capability: str = CAVALCADE_OF_CALAMITY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3a", "CR 120.3c", "CR 508.1", "CR 603.2")
    capability_dependencies: tuple[str, ...] = (CAVALCADE_OF_CALAMITY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        attacker = _resolve_attacker_card(host_or_query, effect, item)
        attacker_ref = str(
            effect.get("attacker_ref")
            or (getattr(attacker, "ref", "") if attacker is not None else "")
            or ""
        )
        defender_kind = str(effect.get("defender_kind") or "")
        defender_id = str(effect.get("defender_id") or "")
        if not (defender_kind and defender_id):
            defender_kind, defender_id = _resolve_attacked_defender(host_or_query, effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        cont["attacker_ref"] = attacker_ref
        cont["defender_kind"] = defender_kind
        cont["defender_id"] = defender_id

        if attacker is not None and getattr(attacker, "controller", None) != controller:
            cont["trigger_valid"] = False
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="attacker_not_controlled"),
                continuation_effect=FrozenMap(cont),
            )

        power = _card_power(host_or_query, attacker, effect, item)
        if power is None or power > 1:
            cont["trigger_valid"] = False
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="attacker_power_above_one"),
                continuation_effect=FrozenMap(cont),
            )

        if not (defender_kind and defender_id):
            cont["trigger_valid"] = False
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_attacked_defender"),
                continuation_effect=FrozenMap(cont),
            )

        cont["trigger_valid"] = True
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="cavalcade_damage_auto_resolve"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("trigger_valid") is False:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        attacker_ref = str(effect.get("attacker_ref") or "")
        defender_kind = str(effect.get("defender_kind") or "")
        defender_id = str(effect.get("defender_id") or "")
        if not (defender_kind and defender_id):
            defender_kind, defender_id = _resolve_attacked_defender(host_or_query, effect, item)
        if not (defender_kind and defender_id):
            return SemanticChoiceCompletion(intents=(), prepend_effects=())
        return SemanticChoiceCompletion(
            intents=(
                CavalcadeOfCalamityDamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    attacker_ref=attacker_ref,
                    defender_kind=defender_kind,
                    defender_id=defender_id,
                    amount=CAVALCADE_OF_CALAMITY_DAMAGE,
                ),
            ),
            prepend_effects=(),
        )


P2_B7_28_CHOICE_HANDLERS: tuple[Any, ...] = (
    MassManipulationChoiceHandler(),
    CavalcadeOfCalamityChoiceHandler(),
)
