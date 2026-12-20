"""Consolidated P2 Stage B choices module: mana_casting_02_choices.

Bundles: p2_b5_36_choices, p2_b7_09_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..landwalk_vocabulary import BASIC_LAND_TYPES
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.mana_casting_requiting_magical_runtime import (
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
from .semantic_choice_helpers_01 import shared_extract_str_01e289f5 as _extract_str
from ..semantic_runtime.mana_casting_05_runtime import (
    DEMILICH_ATTACK_CAPABILITY,
    DEMILICH_ATTACK_HANDLER_ID,
    DEMILICH_ATTACK_OP,
    DEMILICH_COST_REDUCTION_CAPABILITY,
    DEMILICH_COST_REDUCTION_HANDLER_ID,
    DEMILICH_COST_REDUCTION_OP,
    DEMILICH_GRAVEYARD_CAST_CAPABILITY,
    DEMILICH_GRAVEYARD_CAST_HANDLER_ID,
    DEMILICH_GRAVEYARD_CAST_OP,
    DEMILICH_GRAVEYARD_EXILE_COUNT,
    DEMILICH_NAME,
    DEVOURING_TENDRILS_CAPABILITY,
    DEVOURING_TENDRILS_HANDLER_ID,
    DEVOURING_TENDRILS_NAME,
    DEVOURING_TENDRILS_OP,
    DemilichAttackIntent,
    DemilichCostReductionIntent,
    DemilichGraveyardCastIntent,
    DevouringTendrilsResolveIntent,
    _legal_graveyard_instant_sorcery_refs,
    _legal_tendrils_source_refs,
    _legal_tendrils_victim_refs,
    demilich_blue_cost_reduction,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b5_36_choices ===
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


# === p2_b7_09_choices ===
def _extract_single_ref(response: Any, field_name: str, *, allow_empty: bool = False) -> str:
    if response is None or response == "" or response == [] or response == ():
        if allow_empty:
            return ""
        raise SemanticChoiceError(f"Expected non-empty ref for '{field_name}'")
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0 and allow_empty:
            return ""
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "target_ref", "selected_ref", "ref", "value", "choice"):
            if key not in response:
                continue
            val = response.get(key)
            if val is None or val == "" or val == [] or val == ():
                if allow_empty:
                    return ""
                continue
            if isinstance(val, str):
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
        if allow_empty:
            return ""
    raise SemanticChoiceError(
        f"Expected single ref string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_ref_list(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, (list, tuple)) and all(isinstance(r, str) for r in response):
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "choice"):
            val = response.get(key)
            if isinstance(val, (list, tuple)) and all(isinstance(r, str) for r in val):
                return tuple(val)
    raise SemanticChoiceError(
        f"Expected list of ref strings for '{field_name}', got {type(response).__name__}"
    )


class DemilichCostReductionChoiceHandler:
    handler_id: str = DEMILICH_COST_REDUCTION_HANDLER_ID
    operation: str = DEMILICH_COST_REDUCTION_OP
    capability: str = DEMILICH_COST_REDUCTION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.7", "CR 601.2f")
    capability_dependencies: tuple[str, ...] = (DEMILICH_COST_REDUCTION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        info = demilich_blue_cost_reduction(host_or_query, controller)
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="static_cost_reduction"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                DemilichCostReductionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    instant_sorcery_cast_count=info["instant_sorcery_cast_count"],
                    blue_reduction=info["blue_reduction"],
                    remaining_blue_pips=info["remaining_blue_pips"],
                ),
            ),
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
        info = demilich_blue_cost_reduction(host_or_query, controller)
        return SemanticChoiceCompletion(
            intents=(
                DemilichCostReductionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    instant_sorcery_cast_count=info["instant_sorcery_cast_count"],
                    blue_reduction=info["blue_reduction"],
                    remaining_blue_pips=info["remaining_blue_pips"],
                ),
            ),
        )


class DemilichAttackChoiceHandler:
    handler_id: str = DEMILICH_ATTACK_HANDLER_ID
    operation: str = DEMILICH_ATTACK_OP
    capability: str = DEMILICH_ATTACK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 508.1", "CR 603.1", "CR 707.12")
    capability_dependencies: tuple[str, ...] = (DEMILICH_ATTACK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = _legal_graveyard_instant_sorcery_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{DEMILICH_NAME}: exile up to one target instant or sorcery card from your graveyard.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("graveyard",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap({
                "card_name": DEMILICH_NAME,
                "capability": self.capability,
                "controller": controller,
                "source_ref": source_ref,
            }),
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
        target_ref = _extract_single_ref(response, "target_ref", allow_empty=True)
        cast_copy = bool(response.get("cast_copy", False)) if isinstance(response, Mapping) else False
        if target_ref:
            legal_refs = request.choice.legal_refs
            if target_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target for {DEMILICH_NAME}: {target_ref!r}"
                )
        return SemanticChoiceCompletion(
            intents=(
                DemilichAttackIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    cast_copy=cast_copy and bool(target_ref),
                ),
            ),
        )


class DemilichGraveyardCastChoiceHandler:
    handler_id: str = DEMILICH_GRAVEYARD_CAST_HANDLER_ID
    operation: str = DEMILICH_GRAVEYARD_CAST_OP
    capability: str = DEMILICH_GRAVEYARD_CAST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.8", "CR 601.2", "CR 601.3")
    capability_dependencies: tuple[str, ...] = (DEMILICH_GRAVEYARD_CAST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        legal_refs = _legal_graveyard_instant_sorcery_refs(
            host_or_query,
            controller,
            exclude_object_id=source_object_id,
        )
        if len(legal_refs) < DEMILICH_GRAVEYARD_EXILE_COUNT:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="insufficient_graveyard_cards"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{DEMILICH_NAME}: exile four instant and/or sorcery cards from your graveyard to cast {DEMILICH_NAME}.",
            choice=ObjectChoice(
                field_name="exile_refs",
                zones=("graveyard",),
                legal_refs=legal_refs,
                minimum=DEMILICH_GRAVEYARD_EXILE_COUNT,
                maximum=min(DEMILICH_GRAVEYARD_EXILE_COUNT, len(legal_refs)),
            ),
            public_context=FrozenMap({
                "card_name": DEMILICH_NAME,
                "capability": self.capability,
                "controller": controller,
                "source_ref": source_ref,
                "source_object_id": source_object_id,
                "required_count": DEMILICH_GRAVEYARD_EXILE_COUNT,
            }),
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
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        exile_refs = _extract_ref_list(response, "exile_refs")
        if len(exile_refs) != DEMILICH_GRAVEYARD_EXILE_COUNT:
            raise SemanticChoiceError(
                f"{DEMILICH_NAME}: must exile exactly {DEMILICH_GRAVEYARD_EXILE_COUNT} cards, got {len(exile_refs)}"
            )
        if len(set(exile_refs)) != DEMILICH_GRAVEYARD_EXILE_COUNT:
            raise SemanticChoiceError(
                f"{DEMILICH_NAME}: exiled cards must be distinct"
            )
        legal_refs = request.choice.legal_refs
        for ref in exile_refs:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal graveyard exile cost card for {DEMILICH_NAME}: {ref!r}"
                )
        return SemanticChoiceCompletion(
            intents=(
                DemilichGraveyardCastIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    exile_refs=exile_refs,
                ),
            ),
        )


class DevouringTendrilsChoiceHandler:
    handler_id: str = DEVOURING_TENDRILS_HANDLER_ID
    operation: str = DEVOURING_TENDRILS_OP
    capability: str = DEVOURING_TENDRILS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 120.3", "CR 603.7", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (DEVOURING_TENDRILS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        attacker_ref = str(effect.get("attacker_ref") or "")
        source_refs = _legal_tendrils_source_refs(host_or_query, controller)
        victim_refs = _legal_tendrils_victim_refs(host_or_query, controller)
        if not source_refs or not victim_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        if attacker_ref:
            request = SemanticChoiceRequest(
                prompt=f"{DEVOURING_TENDRILS_NAME}: choose target creature or planeswalker you don't control.",
                choice=ObjectChoice(
                    field_name="victim_ref",
                    zones=("battlefield",),
                    legal_refs=victim_refs,
                    minimum=1,
                    maximum=min(1, len(victim_refs)),
                ),
                public_context=FrozenMap({
                    "card_name": DEVOURING_TENDRILS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "attacker_ref": attacker_ref,
                    "step": 2,
                }),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=f"{DEVOURING_TENDRILS_NAME}: choose target creature you control.",
            choice=ObjectChoice(
                field_name="attacker_ref",
                zones=("battlefield",),
                legal_refs=source_refs,
                minimum=1,
                maximum=min(1, len(source_refs)),
            ),
            public_context=FrozenMap({
                "card_name": DEVOURING_TENDRILS_NAME,
                "capability": self.capability,
                "controller": controller,
                "source_ref": source_ref,
                "victim_refs": victim_refs,
                "step": 1,
            }),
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
        existing_attacker = str(effect.get("attacker_ref") or "")

        if existing_attacker:
            victim_ref = _extract_single_ref(response, "victim_ref")
            if victim_ref not in request.choice.legal_refs:
                raise SemanticChoiceError(
                    f"Illegal victim target for {DEVOURING_TENDRILS_NAME}: {victim_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    DevouringTendrilsResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        attacker_ref=existing_attacker,
                        victim_ref=victim_ref,
                    ),
                ),
            )

        attacker_ref = _extract_single_ref(response, "attacker_ref")
        if attacker_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal creature target for {DEVOURING_TENDRILS_NAME}: {attacker_ref!r}"
            )
        # Allow single-call completion if victim_ref is also supplied in response.
        if isinstance(response, Mapping) and response.get("victim_ref"):
            victim_ref = str(response["victim_ref"])
            victim_refs = _legal_tendrils_victim_refs(host_or_query, controller)
            if victim_ref not in victim_refs:
                raise SemanticChoiceError(
                    f"Illegal victim target for {DEVOURING_TENDRILS_NAME}: {victim_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    DevouringTendrilsResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        attacker_ref=attacker_ref,
                        victim_ref=victim_ref,
                    ),
                ),
            )
        next_effect = dict(effect)
        next_effect["attacker_ref"] = attacker_ref
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(FrozenMap(next_effect),),
        )


P2_B7_09_CHOICE_HANDLERS = (
    DemilichCostReductionChoiceHandler(),
    DemilichAttackChoiceHandler(),
    DemilichGraveyardCastChoiceHandler(),
    DevouringTendrilsChoiceHandler(),
)
