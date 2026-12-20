"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-284``
(``p2-b6-44``).

1. ``TalonOfPainTriggerChoiceHandler`` — Mandatory triggered ability: when a
   source you control other than Talon of Pain deals damage to an opponent,
   put a charge counter on Talon of Pain.
2. ``TalonOfPainXChoiceHandler`` — Chooses X (0..available charge counters,
   capped by mana if present) for Talon of Pain's activated ability and
   prepends target selection.
3. ``TalonOfPainTargetChoiceHandler`` — Selects any target (player, creature,
   planeswalker, or battle) and emits ``TalonOfPainDamageIntent``.
4. ``CoalbornEntityChoiceHandler`` — Selects target creature token, player, or
   planeswalker and emits ``CoalbornEntityDamageIntent`` for 1 damage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_44_runtime import (
    COALBORN_CAPABILITY,
    COALBORN_ENTITY_NAME,
    COALBORN_HANDLER_ID,
    COALBORN_OP,
    TALON_ACTIVATE_CAPABILITY,
    TALON_ACTIVATE_HANDLER_ID,
    TALON_ACTIVATE_OP,
    TALON_OF_PAIN_NAME,
    TALON_TARGET_HANDLER_ID,
    TALON_TARGET_OP,
    TALON_TRIGGER_CAPABILITY,
    TALON_TRIGGER_HANDLER_ID,
    TALON_TRIGGER_OP,
    CoalbornEntityDamageIntent,
    TalonOfPainDamageIntent,
    TalonOfPainTriggerIntent,
    _card_by_object_id_or_ref,
    _get_mana_pool,
    _resolve_state,
    _total_mana,
    legal_coalborn_entity_targets,
    legal_talon_any_targets,
    parse_target_token,
    talon_of_pain_charge_counters,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, int) and not isinstance(response, bool):
        return str(response)
    if isinstance(response, (list, tuple)) and len(response) == 1:
        return _extract_single_value(response[0], field_name)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target",
            "target_ref",
            "value",
            "choice",
            "x_value",
            "x",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class TalonOfPainTriggerChoiceHandler:
    handler_id: str = TALON_TRIGGER_HANDLER_ID
    operation: str = TALON_TRIGGER_OP
    capability: str = TALON_TRIGGER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 122.1", "CR 603.2")
    capability_dependencies: tuple[str, ...] = (TALON_TRIGGER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="mandatory_trigger"),
            continuation_effect=FrozenMap(dict(effect)),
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        damage_source_ref = str(effect.get("damage_source_ref") or "")
        recipient_seat = str(effect.get("recipient_seat") or "")
        raw_amount = effect.get("damage_amount", 0)
        damage_amount = int(raw_amount) if isinstance(raw_amount, int) and not isinstance(raw_amount, bool) else 0
        intent = TalonOfPainTriggerIntent(
            controller=controller,
            source_ref=source_ref,
            damage_source_ref=damage_source_ref,
            recipient_seat=recipient_seat,
            damage_amount=damage_amount,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class TalonOfPainXChoiceHandler:
    handler_id: str = TALON_ACTIVATE_HANDLER_ID
    operation: str = TALON_ACTIVATE_OP
    capability: str = TALON_ACTIVATE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.3", "CR 118.1", "CR 602.2")
    capability_dependencies: tuple[str, ...] = (TALON_ACTIVATE_CAPABILITY,)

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
        preset_x = effect.get("x_value")
        if isinstance(preset_x, int) and not isinstance(preset_x, bool) and preset_x >= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="preset_x_value"),
                continuation_effect=FrozenMap(dict(effect)),
            )
        source_card = _card_by_object_id_or_ref(host_or_query, source_ref)
        max_charge = talon_of_pain_charge_counters(source_card)
        state = _resolve_state(host_or_query)
        pstate = (getattr(state, "players", None) or {}).get(controller)
        max_mana = _total_mana(_get_mana_pool(pstate)) if pstate is not None else max_charge
        max_x = min(max_charge, max_mana) if effect.get("enforce_mana", True) else max_charge
        legal_values = tuple(str(i) for i in range(0, max(0, max_x) + 1))
        request = SemanticChoiceRequest(
            prompt=f"{TALON_OF_PAIN_NAME}: Choose value of X (0 to {max(0, max_x)}).",
            choice=ScalarChoice(
                field_name="x_value",
                legal_values=legal_values,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TALON_OF_PAIN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "max_x": max(0, max_x),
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
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        preset_x = effect.get("x_value")
        if isinstance(preset_x, int) and not isinstance(preset_x, bool) and preset_x >= 0:
            chosen_x = preset_x
        else:
            raw_x = _extract_single_value(response, "x_value")
            if not raw_x.isdigit():
                raise SemanticChoiceError(f"Illegal X value for {TALON_OF_PAIN_NAME}: {raw_x}")
            chosen_x = int(raw_x)
            if request is not None and raw_x not in set(request.choice.legal_values):
                raise SemanticChoiceError(f"X value {chosen_x} exceeds legal maximum for {TALON_OF_PAIN_NAME}")
        next_effect = FrozenMap(
            {
                "op": TALON_TARGET_OP,
                "controller": controller,
                "source_ref": source_ref,
                "x_value": chosen_x,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class TalonOfPainTargetChoiceHandler:
    handler_id: str = TALON_TARGET_HANDLER_ID
    operation: str = TALON_TARGET_OP
    capability: str = TALON_ACTIVATE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 602.2", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (TALON_ACTIVATE_CAPABILITY,)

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
        x_value = int(effect.get("x_value", 0) or 0)
        targets = legal_talon_any_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TALON_OF_PAIN_NAME}: Choose any target for {x_value} damage.",
            choice=ScalarChoice(
                field_name="target",
                legal_values=targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": TALON_OF_PAIN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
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
        x_value = int(effect.get("x_value", 0) or 0)
        raw_target = _extract_single_value(response, "target")
        legal = set(legal_talon_any_targets(host_or_query))
        target_kind, target_id = parse_target_token(host_or_query, raw_target)
        if raw_target not in legal and f"player:{target_id}" not in legal:
            raise SemanticChoiceError(f"Illegal {TALON_OF_PAIN_NAME} target: {raw_target}")
        intent = TalonOfPainDamageIntent(
            controller=controller,
            source_ref=source_ref,
            x_value=x_value,
            target_kind=target_kind,
            target_id=target_id,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class CoalbornEntityChoiceHandler:
    handler_id: str = COALBORN_HANDLER_ID
    operation: str = COALBORN_OP
    capability: str = COALBORN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.1", "CR 120.3", "CR 602.2", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (COALBORN_CAPABILITY,)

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
        targets = legal_coalborn_entity_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{COALBORN_ENTITY_NAME}: Choose target creature token, player, or planeswalker.",
            choice=ScalarChoice(
                field_name="target",
                legal_values=targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": COALBORN_ENTITY_NAME,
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
        raw_target = _extract_single_value(response, "target")
        legal = set(legal_coalborn_entity_targets(host_or_query))
        target_kind, target_id = parse_target_token(host_or_query, raw_target)
        if raw_target not in legal and f"player:{target_id}" not in legal:
            raise SemanticChoiceError(f"Illegal {COALBORN_ENTITY_NAME} target: {raw_target}")
        intent = CoalbornEntityDamageIntent(
            controller=controller,
            source_ref=source_ref,
            target_kind=target_kind,
            target_id=target_id,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_44_CHOICE_HANDLERS = (
    TalonOfPainTriggerChoiceHandler(),
    TalonOfPainXChoiceHandler(),
    TalonOfPainTargetChoiceHandler(),
    CoalbornEntityChoiceHandler(),
)
