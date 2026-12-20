"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-216``
(``p2-b5-36``).

1. ``RequitingHexAdditionalCostChoiceHandler`` — Optional blight 1 additional
   cost when casting Requiting Hex (put a -1/-1 counter on a creature you
   control).
2. ``RequitingHexChoiceHandler`` — Destroys target creature with mana value 2
   or less; if the optional additional cost was paid, controller gains 2 life.
3. ``MagicalHackChoiceHandler`` — Selects target spell or permanent for
   Magical Hack.
4. ``MagicalHackFromTypeChoiceHandler`` — Selects the basic land type to
   replace.
5. ``MagicalHackApplyChoiceHandler`` — Selects the replacement basic land type
   and emits ``MagicalHackIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..landwalk_vocabulary import BASIC_LAND_TYPES
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_36_runtime import (
    BASIC_LAND_TYPE_OPTIONS,
    MAGICAL_HACK_APPLY_HANDLER_ID,
    MAGICAL_HACK_APPLY_OP,
    MAGICAL_HACK_CAPABILITY,
    MAGICAL_HACK_FROM_TYPE_HANDLER_ID,
    MAGICAL_HACK_FROM_TYPE_OP,
    MAGICAL_HACK_HANDLER_ID,
    MAGICAL_HACK_NAME,
    MAGICAL_HACK_OP,
    REQUITING_HEX_ADDITIONAL_COST_CAPABILITY,
    REQUITING_HEX_ADDITIONAL_COST_HANDLER_ID,
    REQUITING_HEX_ADDITIONAL_COST_OP,
    REQUITING_HEX_BLIGHT_AMOUNT,
    REQUITING_HEX_CAPABILITY,
    REQUITING_HEX_HANDLER_ID,
    REQUITING_HEX_LIFE_GAIN,
    REQUITING_HEX_MAX_MV,
    REQUITING_HEX_NAME,
    REQUITING_HEX_OP,
    MagicalHackIntent,
    RequitingHexAdditionalCostIntent,
    RequitingHexIntent,
    _current_turn_sequence,
    legal_blight_creatures,
    legal_magical_hack_targets,
    legal_requiting_hex_targets,
    requiting_hex_additional_cost_was_paid,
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


def _extract_str(response: Any, *field_names: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response else ""
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                if val is None:
                    return ""
                if isinstance(val, (list, tuple)):
                    return str(val[0]) if val else ""
                return str(val)
        return ""
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _validate_land_type(value: str, *, label: str) -> str:
    normalized = value.strip().lower()
    if normalized not in BASIC_LAND_TYPES:
        raise SemanticChoiceError(
            f"Illegal {label} for {MAGICAL_HACK_NAME}: {value!r} "
            f"(expected one of {', '.join(BASIC_LAND_TYPE_OPTIONS)})"
        )
    return normalized


def _magical_hack_from_type_followup(
    *,
    actor: str,
    source_ref: str,
    target_ref: str,
    from_land_type: str | None = None,
    to_land_type: str | None = None,
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": MAGICAL_HACK_FROM_TYPE_OP,
        "p2_b5_36_version": 1,
        "_actor": actor,
        "_source_ref": source_ref,
        "target_ref": target_ref,
    }
    if from_land_type is not None:
        followup["from_land_type"] = from_land_type
    if to_land_type is not None:
        followup["to_land_type"] = to_land_type
    return followup


def _magical_hack_apply_followup(
    *,
    actor: str,
    source_ref: str,
    target_ref: str,
    from_land_type: str,
    to_land_type: str | None = None,
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": MAGICAL_HACK_APPLY_OP,
        "p2_b5_36_version": 1,
        "_actor": actor,
        "_source_ref": source_ref,
        "target_ref": target_ref,
        "from_land_type": from_land_type,
    }
    if to_land_type is not None:
        followup["to_land_type"] = to_land_type
    return followup


# ---------------------------------------------------------------------------
# 1. Requiting Hex — optional blight 1 additional cost
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RequitingHexAdditionalCostChoiceHandler:
    operation: str = REQUITING_HEX_ADDITIONAL_COST_OP
    handler_id: str = REQUITING_HEX_ADDITIONAL_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.additional_cost.optional_blight"
    rule_references: tuple[str, ...] = ("118.8", "122.1", "701.68")
    capability_dependencies: tuple[str, ...] = (REQUITING_HEX_ADDITIONAL_COST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_36_version",
        "_actor",
        "_source_ref",
        "amount",
        "blight_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "amount",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.counters",
        "players.stats",
    )
    replay_fixture: str = "requiting_hex_optional_blight_cost"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_36_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_36_version for {REQUITING_HEX_NAME} (additional cost)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        amount = int(effect.get("amount", REQUITING_HEX_BLIGHT_AMOUNT) or REQUITING_HEX_BLIGHT_AMOUNT)
        turn_seq = _current_turn_sequence(context)
        legal = legal_blight_creatures(context, actor)

        if "blight_ref" in effect or "target_ref" in effect:
            blight_ref = _extract_str(effect, "blight_ref", "target_ref")
            if blight_ref and blight_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal blight target for {REQUITING_HEX_NAME}: {blight_ref}"
                )
            intent = RequitingHexAdditionalCostIntent(
                actor=actor,
                source_ref=source_ref,
                blight_ref=blight_ref,
                amount=amount,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": REQUITING_HEX_ADDITIONAL_COST_OP,
                        "p2_b5_36_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "amount": amount,
                        "blight_ref": blight_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_blight_choice",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = RequitingHexAdditionalCostIntent(
                actor=actor,
                source_ref=source_ref,
                blight_ref="",
                amount=amount,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": REQUITING_HEX_ADDITIONAL_COST_OP,
                        "p2_b5_36_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "amount": amount,
                        "blight_ref": "",
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_creatures_to_blight",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may blight {amount} as an additional cost to cast {REQUITING_HEX_NAME}: "
                f"choose a creature you control to put a -1/-1 counter on."
            ),
            choice=ObjectChoice(
                field_name="blight_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=0,
                maximum=1,
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": REQUITING_HEX_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "amount": amount,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": REQUITING_HEX_ADDITIONAL_COST_OP,
                    "p2_b5_36_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "amount": amount,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_36_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_36_version for {REQUITING_HEX_NAME} (additional cost)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        amount = int(effect.get("amount", REQUITING_HEX_BLIGHT_AMOUNT) or REQUITING_HEX_BLIGHT_AMOUNT)
        turn_seq = _current_turn_sequence(context)
        legal = legal_blight_creatures(context, actor)

        blight_ref = _extract_str(response, "blight_ref", "target_ref", "selected_refs", "refs")
        if blight_ref and blight_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal blight target for {REQUITING_HEX_NAME}: {blight_ref}"
            )
        intent = RequitingHexAdditionalCostIntent(
            actor=actor,
            source_ref=source_ref,
            blight_ref=blight_ref,
            amount=amount,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Requiting Hex — destroy target creature with MV <= 2, optional gain 2
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RequitingHexChoiceHandler:
    operation: str = REQUITING_HEX_OP
    handler_id: str = REQUITING_HEX_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.destroy_mv_le_2_conditional_gain_life"
    rule_references: tuple[str, ...] = ("115.1", "118.8", "608.2", "701.7")
    capability_dependencies: tuple[str, ...] = (REQUITING_HEX_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_36_version",
        "_actor",
        "_source_ref",
        "max_mana_value",
        "life_gain",
        "target_ref",
        "additional_cost_paid",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "max_mana_value",
        "life_gain",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.graveyard",
        "players.life",
    )
    replay_fixture: str = "requiting_hex_resolve"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_36_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_36_version for {REQUITING_HEX_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        max_mv = int(effect.get("max_mana_value", REQUITING_HEX_MAX_MV))
        life_gain = int(effect.get("life_gain", REQUITING_HEX_LIFE_GAIN))
        paid = bool(
            effect.get("additional_cost_paid")
            or requiting_hex_additional_cost_was_paid(context, actor, source_ref)
        )
        turn_seq = _current_turn_sequence(context)
        legal = legal_requiting_hex_targets(context, max_mana_value=max_mv)

        if "target_ref" in effect:
            target_ref = _extract_str(effect, "target_ref")
            if target_ref and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {REQUITING_HEX_NAME}: {target_ref}"
                )
            intent = RequitingHexIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                additional_cost_paid=paid,
                life_gain=life_gain,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": REQUITING_HEX_OP,
                        "p2_b5_36_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "max_mana_value": max_mv,
                        "life_gain": life_gain,
                        "target_ref": target_ref,
                        "additional_cost_paid": paid,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = RequitingHexIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                additional_cost_paid=paid,
                life_gain=life_gain,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": REQUITING_HEX_OP,
                        "p2_b5_36_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "max_mana_value": max_mv,
                        "life_gain": life_gain,
                        "target_ref": "",
                        "additional_cost_paid": paid,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature with mana value {max_mv} or less to destroy "
                f"({REQUITING_HEX_NAME})."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": REQUITING_HEX_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "max_mana_value": max_mv,
                    "life_gain": life_gain,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": REQUITING_HEX_OP,
                    "p2_b5_36_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "max_mana_value": max_mv,
                    "life_gain": life_gain,
                    "additional_cost_paid": paid,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_36_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_36_version for {REQUITING_HEX_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        max_mv = int(effect.get("max_mana_value", REQUITING_HEX_MAX_MV))
        life_gain = int(effect.get("life_gain", REQUITING_HEX_LIFE_GAIN))
        paid = bool(
            effect.get("additional_cost_paid")
            or requiting_hex_additional_cost_was_paid(context, actor, source_ref)
        )
        turn_seq = _current_turn_sequence(context)
        legal = legal_requiting_hex_targets(context, max_mana_value=max_mv)

        target_ref = _extract_str(response, "target_ref", "selected_refs", "refs")
        if not target_ref or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {REQUITING_HEX_NAME}: {target_ref}"
            )
        intent = RequitingHexIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            additional_cost_paid=paid,
            life_gain=life_gain,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Magical Hack — choose target spell or permanent
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MagicalHackChoiceHandler:
    operation: str = MAGICAL_HACK_OP
    handler_id: str = MAGICAL_HACK_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.change_basic_land_type_text"
    rule_references: tuple[str, ...] = ("115.1", "608.2", "612.2", "613.1c")
    capability_dependencies: tuple[str, ...] = (MAGICAL_HACK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_36_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "from_land_type",
        "to_land_type",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations",
        "stack.context",
    )
    replay_fixture: str = "magical_hack_select_target"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_36_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_36_version for {MAGICAL_HACK_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_magical_hack_targets(context)

        if "target_ref" in effect:
            target_ref = _extract_str(effect, "target_ref")
            if not target_ref or target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {MAGICAL_HACK_NAME}: {target_ref}"
                )
            has_from = "from_land_type" in effect
            has_to = "to_land_type" in effect
            if has_from and has_to:
                from_type = _validate_land_type(
                    _extract_str(effect, "from_land_type"), label="from_land_type"
                )
                to_type = _validate_land_type(
                    _extract_str(effect, "to_land_type"), label="to_land_type"
                )
                intent = MagicalHackIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    from_land_type=from_type,
                    to_land_type=to_type,
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": MAGICAL_HACK_OP,
                            "p2_b5_36_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "target_ref": target_ref,
                            "from_land_type": from_type,
                            "to_land_type": to_type,
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="presupplied_text_change",
                        prepend_effects=(),
                    ),
                )
            from_opt = (
                _validate_land_type(_extract_str(effect, "from_land_type"), label="from_land_type")
                if has_from
                else None
            )
            to_opt = (
                _validate_land_type(_extract_str(effect, "to_land_type"), label="to_land_type")
                if has_to
                else None
            )
            followup = _magical_hack_from_type_followup(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                from_land_type=from_opt,
                to_land_type=to_opt,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MAGICAL_HACK_OP,
                        "p2_b5_36_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(followup,),
                ),
            )

        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MAGICAL_HACK_OP,
                        "p2_b5_36_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                    }
                ),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target spell or permanent for {MAGICAL_HACK_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("stack", "battlefield"),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MAGICAL_HACK_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MAGICAL_HACK_OP,
                    "p2_b5_36_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_36_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_36_version for {MAGICAL_HACK_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_magical_hack_targets(context)

        target_ref = _extract_str(response, "target_ref", "selected_refs", "refs")
        if not target_ref or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {MAGICAL_HACK_NAME}: {target_ref}"
            )
        if isinstance(response, Mapping) and "from_land_type" in response and "to_land_type" in response:
            from_type = _validate_land_type(
                _extract_str(response, "from_land_type"), label="from_land_type"
            )
            to_type = _validate_land_type(
                _extract_str(response, "to_land_type"), label="to_land_type"
            )
            intent = MagicalHackIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                from_land_type=from_type,
                to_land_type=to_type,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        followup = _magical_hack_from_type_followup(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 4. Magical Hack — choose basic land type to replace
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MagicalHackFromTypeChoiceHandler:
    operation: str = MAGICAL_HACK_FROM_TYPE_OP
    handler_id: str = MAGICAL_HACK_FROM_TYPE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.change_basic_land_type_text"
    rule_references: tuple[str, ...] = ("612.2", "613.1c")
    capability_dependencies: tuple[str, ...] = (MAGICAL_HACK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_36_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "from_land_type",
        "to_land_type",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_ref",
        "legal_land_types",
    )
    mutation_path: tuple[str, ...] = ("cards.annotations", "stack.context")
    replay_fixture: str = "magical_hack_select_from_land_type"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_36_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_36_version for {MAGICAL_HACK_NAME} (from type)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")

        if "from_land_type" in effect:
            from_type = _validate_land_type(
                _extract_str(effect, "from_land_type"), label="from_land_type"
            )
            to_opt = (
                _validate_land_type(_extract_str(effect, "to_land_type"), label="to_land_type")
                if "to_land_type" in effect
                else None
            )
            followup = _magical_hack_apply_followup(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                from_land_type=from_type,
                to_land_type=to_opt,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MAGICAL_HACK_FROM_TYPE_OP,
                        "p2_b5_36_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "from_land_type": from_type,
                    }
                ),
                auto_continue=AutoContinue(
                    reason="presupplied_from_land_type",
                    prepend_effects=(followup,),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose the basic land type to replace ({MAGICAL_HACK_NAME}).",
            choice=ScalarChoice(
                field_name="from_land_type",
                legal_values=BASIC_LAND_TYPE_OPTIONS,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MAGICAL_HACK_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_ref": target_ref,
                    "legal_land_types": BASIC_LAND_TYPE_OPTIONS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MAGICAL_HACK_FROM_TYPE_OP,
                    "p2_b5_36_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_ref": target_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_36_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_36_version for {MAGICAL_HACK_NAME} (from type)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")
        from_type = _validate_land_type(
            _extract_str(response, "from_land_type", "land_type", "value"),
            label="from_land_type",
        )
        to_opt = (
            _validate_land_type(_extract_str(effect, "to_land_type"), label="to_land_type")
            if "to_land_type" in effect
            else None
        )
        followup = _magical_hack_apply_followup(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            from_land_type=from_type,
            to_land_type=to_opt,
        )
        return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 5. Magical Hack — choose replacement basic land type & apply
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MagicalHackApplyChoiceHandler:
    operation: str = MAGICAL_HACK_APPLY_OP
    handler_id: str = MAGICAL_HACK_APPLY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.change_basic_land_type_text"
    rule_references: tuple[str, ...] = ("612.2", "613.1c")
    capability_dependencies: tuple[str, ...] = (MAGICAL_HACK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_36_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "from_land_type",
        "to_land_type",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_ref",
        "from_land_type",
        "legal_land_types",
    )
    mutation_path: tuple[str, ...] = ("cards.annotations", "stack.context")
    replay_fixture: str = "magical_hack_apply_text_change"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_36_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_36_version for {MAGICAL_HACK_NAME} (apply)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")
        from_type = _validate_land_type(
            _extract_str(effect, "from_land_type"), label="from_land_type"
        )
        turn_seq = _current_turn_sequence(context)

        if "to_land_type" in effect:
            to_type = _validate_land_type(
                _extract_str(effect, "to_land_type"), label="to_land_type"
            )
            intent = MagicalHackIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                from_land_type=from_type,
                to_land_type=to_type,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MAGICAL_HACK_APPLY_OP,
                        "p2_b5_36_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "from_land_type": from_type,
                        "to_land_type": to_type,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_to_land_type",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose the basic land type to replace '{from_type}' with "
                f"({MAGICAL_HACK_NAME})."
            ),
            choice=ScalarChoice(
                field_name="to_land_type",
                legal_values=BASIC_LAND_TYPE_OPTIONS,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MAGICAL_HACK_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_ref": target_ref,
                    "from_land_type": from_type,
                    "legal_land_types": BASIC_LAND_TYPE_OPTIONS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MAGICAL_HACK_APPLY_OP,
                    "p2_b5_36_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_ref": target_ref,
                    "from_land_type": from_type,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_36_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_36_version for {MAGICAL_HACK_NAME} (apply)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")
        from_type = _validate_land_type(
            _extract_str(effect, "from_land_type"), label="from_land_type"
        )
        to_type = _validate_land_type(
            _extract_str(response, "to_land_type", "land_type", "value"),
            label="to_land_type",
        )
        turn_seq = _current_turn_sequence(context)
        intent = MagicalHackIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            from_land_type=from_type,
            to_land_type=to_type,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_36_CHOICE_HANDLERS = (
    RequitingHexAdditionalCostChoiceHandler(),
    RequitingHexChoiceHandler(),
    MagicalHackChoiceHandler(),
    MagicalHackFromTypeChoiceHandler(),
    MagicalHackApplyChoiceHandler(),
)
