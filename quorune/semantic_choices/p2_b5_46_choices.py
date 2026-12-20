"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-226``
(``p2-b5-46``).

1. ``RokusMasteryChoiceHandler`` — Targets a creature, deals X damage to it,
   and scries 2 if X is 4 or more.
2. ``StandUnitedChoiceHandler`` — Targets a creature, gives it +2/+2 until end
   of turn, and scries 2 if it is an Ally.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_46_runtime import (
    ROKUS_MASTERY_CAPABILITY,
    ROKUS_MASTERY_HANDLER_ID,
    ROKUS_MASTERY_NAME,
    ROKUS_MASTERY_OP,
    ROKUS_MASTERY_SCRY_AMOUNT,
    ROKUS_MASTERY_SCRY_THRESHOLD,
    STAND_UNITED_CAPABILITY,
    STAND_UNITED_HANDLER_ID,
    STAND_UNITED_NAME,
    STAND_UNITED_OP,
    STAND_UNITED_POWER_DELTA,
    STAND_UNITED_SCRY_AMOUNT,
    STAND_UNITED_SUBTYPE,
    STAND_UNITED_TOUGHNESS_DELTA,
    RokusMasteryIntent,
    StandUnitedIntent,
    _current_turn_sequence,
    _extract_x_value,
    legal_creature_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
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


def _extract_str_tuple(mapping: Mapping[str, Any], key: str) -> tuple[str, ...]:
    raw = mapping.get(key)
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(x) for x in raw if x is not None and str(x))
    return ()


# ---------------------------------------------------------------------------
# 1. Roku's Mastery — X damage to target creature; if X >= 4, scry 2
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RokusMasteryChoiceHandler:
    operation: str = ROKUS_MASTERY_OP
    handler_id: str = ROKUS_MASTERY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.x_damage_target_creature_conditional_scry"
    rule_references: tuple[str, ...] = ("107.3a", "115.1", "120.3", "608.2", "701.18")
    capability_dependencies: tuple[str, ...] = (ROKUS_MASTERY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_46_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "x_value",
        "scry_threshold",
        "scry_amount",
        "scry_top_order",
        "scry_bottom_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "scry_threshold",
        "scry_amount",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "players.zones.library",
    )
    replay_fixture: str = "rokus_mastery_x_damage_conditional_scry"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_46_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_46_version for {ROKUS_MASTERY_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = _extract_x_value(effect)
        scry_threshold = int(effect.get("scry_threshold", ROKUS_MASTERY_SCRY_THRESHOLD))
        scry_amount = int(effect.get("scry_amount", ROKUS_MASTERY_SCRY_AMOUNT))
        scry_top = _extract_str_tuple(effect, "scry_top_order")
        scry_bottom = _extract_str_tuple(effect, "scry_bottom_refs")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creature_targets(context)

        if "target_ref" in effect:
            target_ref = _extract_str(effect, "target_ref")
            if target_ref and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {ROKUS_MASTERY_NAME}: {target_ref}"
                )
            intent = RokusMasteryIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                x_value=x_value,
                scry_threshold=scry_threshold,
                scry_amount=scry_amount,
                scry_top_order=scry_top,
                scry_bottom_refs=scry_bottom,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ROKUS_MASTERY_OP,
                        "p2_b5_46_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "x_value": x_value,
                        "scry_threshold": scry_threshold,
                        "scry_amount": scry_amount,
                        "scry_top_order": scry_top,
                        "scry_bottom_refs": scry_bottom,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target_choice",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = RokusMasteryIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                x_value=x_value,
                scry_threshold=scry_threshold,
                scry_amount=scry_amount,
                scry_top_order=scry_top,
                scry_bottom_refs=scry_bottom,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ROKUS_MASTERY_OP,
                        "p2_b5_46_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": "",
                        "x_value": x_value,
                        "scry_threshold": scry_threshold,
                        "scry_amount": scry_amount,
                        "scry_top_order": scry_top,
                        "scry_bottom_refs": scry_bottom,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature for {ROKUS_MASTERY_NAME} "
                f"(deals {x_value} damage; scry {scry_amount} if X >= {scry_threshold})."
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
                    "card_name": ROKUS_MASTERY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_value,
                    "scry_threshold": scry_threshold,
                    "scry_amount": scry_amount,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ROKUS_MASTERY_OP,
                    "p2_b5_46_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_value,
                    "scry_threshold": scry_threshold,
                    "scry_amount": scry_amount,
                    "scry_top_order": scry_top,
                    "scry_bottom_refs": scry_bottom,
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
        if effect.get("p2_b5_46_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_46_version for {ROKUS_MASTERY_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = _extract_x_value(effect)
        scry_threshold = int(effect.get("scry_threshold", ROKUS_MASTERY_SCRY_THRESHOLD))
        scry_amount = int(effect.get("scry_amount", ROKUS_MASTERY_SCRY_AMOUNT))
        turn_seq = _current_turn_sequence(context)
        legal = legal_creature_targets(context)

        target_ref = _extract_str(response, "target_ref", "selected_refs", "refs")
        if not target_ref or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {ROKUS_MASTERY_NAME}: {target_ref}"
            )
        scry_top = (
            _extract_str_tuple(response, "scry_top_order")
            if isinstance(response, Mapping) and "scry_top_order" in response
            else _extract_str_tuple(effect, "scry_top_order")
        )
        scry_bottom = (
            _extract_str_tuple(response, "scry_bottom_refs")
            if isinstance(response, Mapping) and "scry_bottom_refs" in response
            else _extract_str_tuple(effect, "scry_bottom_refs")
        )
        intent = RokusMasteryIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            x_value=x_value,
            scry_threshold=scry_threshold,
            scry_amount=scry_amount,
            scry_top_order=scry_top,
            scry_bottom_refs=scry_bottom,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Stand United — +2/+2 until end of turn; if it's an Ally, scry 2
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StandUnitedChoiceHandler:
    operation: str = STAND_UNITED_OP
    handler_id: str = STAND_UNITED_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.pump_creature_conditional_subtype_scry"
    rule_references: tuple[str, ...] = ("115.1", "608.2", "613.4c", "701.18")
    capability_dependencies: tuple[str, ...] = (STAND_UNITED_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_46_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "power_delta",
        "toughness_delta",
        "subtype",
        "scry_amount",
        "scry_top_order",
        "scry_bottom_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "power_delta",
        "toughness_delta",
        "subtype",
        "scry_amount",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations.pt_modifiers",
        "players.zones.library",
    )
    replay_fixture: str = "stand_united_pump_ally_conditional_scry"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_46_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_46_version for {STAND_UNITED_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        power_delta = int(effect.get("power_delta", STAND_UNITED_POWER_DELTA))
        toughness_delta = int(effect.get("toughness_delta", STAND_UNITED_TOUGHNESS_DELTA))
        subtype = str(effect.get("subtype", STAND_UNITED_SUBTYPE) or STAND_UNITED_SUBTYPE)
        scry_amount = int(effect.get("scry_amount", STAND_UNITED_SCRY_AMOUNT))
        scry_top = _extract_str_tuple(effect, "scry_top_order")
        scry_bottom = _extract_str_tuple(effect, "scry_bottom_refs")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creature_targets(context)

        if "target_ref" in effect:
            target_ref = _extract_str(effect, "target_ref")
            if target_ref and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {STAND_UNITED_NAME}: {target_ref}"
                )
            intent = StandUnitedIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                power_delta=power_delta,
                toughness_delta=toughness_delta,
                required_subtype=subtype,
                scry_amount=scry_amount,
                scry_top_order=scry_top,
                scry_bottom_refs=scry_bottom,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": STAND_UNITED_OP,
                        "p2_b5_46_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "power_delta": power_delta,
                        "toughness_delta": toughness_delta,
                        "subtype": subtype,
                        "scry_amount": scry_amount,
                        "scry_top_order": scry_top,
                        "scry_bottom_refs": scry_bottom,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target_choice",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = StandUnitedIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                power_delta=power_delta,
                toughness_delta=toughness_delta,
                required_subtype=subtype,
                scry_amount=scry_amount,
                scry_top_order=scry_top,
                scry_bottom_refs=scry_bottom,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": STAND_UNITED_OP,
                        "p2_b5_46_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": "",
                        "power_delta": power_delta,
                        "toughness_delta": toughness_delta,
                        "subtype": subtype,
                        "scry_amount": scry_amount,
                        "scry_top_order": scry_top,
                        "scry_bottom_refs": scry_bottom,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature for {STAND_UNITED_NAME} "
                f"(gets +{power_delta}/+{toughness_delta} until end of turn; "
                f"scry {scry_amount} if it's an {subtype.title()})."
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
                    "card_name": STAND_UNITED_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "power_delta": power_delta,
                    "toughness_delta": toughness_delta,
                    "subtype": subtype,
                    "scry_amount": scry_amount,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": STAND_UNITED_OP,
                    "p2_b5_46_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "power_delta": power_delta,
                    "toughness_delta": toughness_delta,
                    "subtype": subtype,
                    "scry_amount": scry_amount,
                    "scry_top_order": scry_top,
                    "scry_bottom_refs": scry_bottom,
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
        if effect.get("p2_b5_46_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_46_version for {STAND_UNITED_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        power_delta = int(effect.get("power_delta", STAND_UNITED_POWER_DELTA))
        toughness_delta = int(effect.get("toughness_delta", STAND_UNITED_TOUGHNESS_DELTA))
        subtype = str(effect.get("subtype", STAND_UNITED_SUBTYPE) or STAND_UNITED_SUBTYPE)
        scry_amount = int(effect.get("scry_amount", STAND_UNITED_SCRY_AMOUNT))
        turn_seq = _current_turn_sequence(context)
        legal = legal_creature_targets(context)

        target_ref = _extract_str(response, "target_ref", "selected_refs", "refs")
        if not target_ref or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {STAND_UNITED_NAME}: {target_ref}"
            )
        scry_top = (
            _extract_str_tuple(response, "scry_top_order")
            if isinstance(response, Mapping) and "scry_top_order" in response
            else _extract_str_tuple(effect, "scry_top_order")
        )
        scry_bottom = (
            _extract_str_tuple(response, "scry_bottom_refs")
            if isinstance(response, Mapping) and "scry_bottom_refs" in response
            else _extract_str_tuple(effect, "scry_bottom_refs")
        )
        intent = StandUnitedIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            power_delta=power_delta,
            toughness_delta=toughness_delta,
            required_subtype=subtype,
            scry_amount=scry_amount,
            scry_top_order=scry_top,
            scry_bottom_refs=scry_bottom,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_46_CHOICE_HANDLERS = (
    RokusMasteryChoiceHandler(),
    StandUnitedChoiceHandler(),
)
