"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-196``
(``p2-b5-16``).

1. ``HelicarrierStrikeChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to pick target attacking or blocking creature on the battlefield. Deals 2
   damage, or 4 damage instead if the spell was cast using teamwork.
2. ``MisterHydeUpkeepChoiceHandler`` — Prompts controller via ``ScalarChoice``
   at upkeep to choose between putting a +1/+1 counter on Mister Hyde or
   removing a counter from a creature they control to draw a card.
3. ``MisterHydeRemoveCounterChoiceHandler`` — Follow-up ``ObjectChoice`` to
   select the creature (and optional counter type) to remove a counter from.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_16_runtime import (
    HELICARRIER_STRIKE_CAPABILITY,
    HELICARRIER_STRIKE_HANDLER_ID,
    HELICARRIER_STRIKE_NAME,
    HELICARRIER_STRIKE_OP,
    HELICARRIER_STRIKE_TEAMWORK_CAPABILITY,
    HELICARRIER_STRIKE_THRESHOLD,
    MISTER_HYDE_CAPABILITY,
    MISTER_HYDE_MODE_ADD,
    MISTER_HYDE_MODE_REMOVE_DRAW,
    MISTER_HYDE_MODES,
    MISTER_HYDE_NAME,
    MISTER_HYDE_REMOVE_HANDLER_ID,
    MISTER_HYDE_REMOVE_OP,
    MISTER_HYDE_UPKEEP_HANDLER_ID,
    MISTER_HYDE_UPKEEP_OP,
    HelicarrierStrikeIntent,
    MisterHydeUpkeepIntent,
    _current_turn_sequence,
    _positive_counter_types,
    legal_attacking_or_blocking_creatures,
    legal_creatures_with_counters,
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


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "creature_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_mode(response: Any) -> str:
    if isinstance(response, str):
        val = response.strip()
        if val in MISTER_HYDE_MODES:
            return val
    if isinstance(response, Mapping):
        for key in ("mode", "choice", "value", "selected"):
            if key in response:
                val = str(response[key]).strip()
                if val in MISTER_HYDE_MODES:
                    return val
    raise SemanticChoiceError(f"Unsupported Mister Hyde mode response: {response!r}")


# ---------------------------------------------------------------------------
# 1. Helicarrier Strike — Teamwork 2 + combat damage to attacking/blocking creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HelicarrierStrikeChoiceHandler:
    operation: str = HELICARRIER_STRIKE_OP
    handler_id: str = HELICARRIER_STRIKE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.teamwork_combat_damage"
    rule_references: tuple[str, ...] = ("115.1", "118.8", "120.3", "601.2b", "608.2b")
    capability_dependencies: tuple[str, ...] = (
        HELICARRIER_STRIKE_TEAMWORK_CAPABILITY,
        HELICARRIER_STRIKE_CAPABILITY,
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_16_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "_used_teamwork",
        "_teamwork_threshold",
        "_tapped_refs",
    )
    replay_fixture: str = "helicarrier_strike_teamwork_damage"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_16_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_16_version for {HELICARRIER_STRIKE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        used_teamwork = bool(effect.get("_used_teamwork", False))
        threshold = int(effect.get("_teamwork_threshold", HELICARRIER_STRIKE_THRESHOLD))
        tapped_refs = tuple(str(r) for r in (effect.get("_tapped_refs") or ()))
        turn_seq = _current_turn_sequence(context)

        candidates = legal_attacking_or_blocking_creatures(context)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_legal_attacking_or_blocking_creature",
                    prepend_effects=(),
                ),
            )

        legal_refs = tuple(str(getattr(c, "ref", "")) for c in candidates)
        prebound_target = effect.get("target_ref")
        if isinstance(prebound_target, str) and prebound_target in legal_refs:
            intent = HelicarrierStrikeIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=prebound_target,
                used_teamwork=used_teamwork,
                teamwork_threshold=threshold,
                tapped_refs=tapped_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="prebound_combat_target",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{HELICARRIER_STRIKE_NAME}: choose target attacking or blocking creature"
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "actor": actor,
                    "source_ref": source_ref,
                    "used_teamwork": used_teamwork,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": HELICARRIER_STRIKE_OP,
                    "p2_b5_16_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "_used_teamwork": used_teamwork,
                    "_teamwork_threshold": threshold,
                    "_tapped_refs": tapped_refs,
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_16_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_16_version for {HELICARRIER_STRIKE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        used_teamwork = bool(effect.get("_used_teamwork", False))
        threshold = int(effect.get("_teamwork_threshold", HELICARRIER_STRIKE_THRESHOLD))
        tapped_refs = tuple(str(r) for r in (effect.get("_tapped_refs") or ()))
        turn_seq = _current_turn_sequence(context)

        target_ref = _extract_optional_ref(response, "target_ref")
        if not target_ref:
            raise SemanticChoiceError(
                f"{HELICARRIER_STRIKE_NAME}: target attacking or blocking creature is required"
            )
        legal_refs = {
            str(getattr(c, "ref", "")) for c in legal_attacking_or_blocking_creatures(context)
        }
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{HELICARRIER_STRIKE_NAME}: {target_ref!r} is not a legal attacking or blocking creature"
            )

        intent = HelicarrierStrikeIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            used_teamwork=used_teamwork,
            teamwork_threshold=threshold,
            tapped_refs=tapped_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Mister Hyde, Monster Within — Upkeep modal trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MisterHydeUpkeepChoiceHandler:
    operation: str = MISTER_HYDE_UPKEEP_OP
    handler_id: str = MISTER_HYDE_UPKEEP_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_counter_or_draw"
    rule_references: tuple[str, ...] = ("122.1", "603.3", "700.2")
    capability_dependencies: tuple[str, ...] = (MISTER_HYDE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_16_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
    )
    replay_fixture: str = "mister_hyde_upkeep_modal"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_16_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_16_version for {MISTER_HYDE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)

        prebound_mode = effect.get("mode")
        if prebound_mode == MISTER_HYDE_MODE_ADD:
            intent = MisterHydeUpkeepIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                mode=MISTER_HYDE_MODE_ADD,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="prebound_mister_hyde_add_counter",
                    prepend_effects=(),
                ),
            )
        if prebound_mode == MISTER_HYDE_MODE_REMOVE_DRAW:
            creature_ref = effect.get("creature_ref")
            if isinstance(creature_ref, str) and creature_ref:
                intent = MisterHydeUpkeepIntent(
                    actor=actor,
                    source_ref=source_ref,
                    source_object_id=source_oid,
                    mode=MISTER_HYDE_MODE_REMOVE_DRAW,
                    creature_ref=creature_ref,
                    counter_type=(
                        str(effect["counter_type"])
                        if effect.get("counter_type")
                        else None
                    ),
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="prebound_mister_hyde_remove_counter",
                        prepend_effects=(),
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="select_creature_for_counter_removal",
                    prepend_effects=(
                        FrozenMap(
                            {
                                "op": MISTER_HYDE_REMOVE_OP,
                                "p2_b5_16_version": 1,
                                "_actor": actor,
                                "_source_ref": source_ref,
                                "_source_object_id": source_oid,
                            }
                        ),
                    ),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{MISTER_HYDE_NAME}: choose one upkeep mode",
            choice=ScalarChoice(
                field_name="mode",
                value_type="str",
                legal_values=MISTER_HYDE_MODES,
            ),
            public_context=FrozenMap(
                {
                    "actor": actor,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MISTER_HYDE_UPKEEP_OP,
                    "p2_b5_16_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_16_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_16_version for {MISTER_HYDE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)

        mode = _extract_mode(response)
        if mode == MISTER_HYDE_MODE_ADD:
            intent = MisterHydeUpkeepIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                mode=MISTER_HYDE_MODE_ADD,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        # Mode == remove_counter_draw
        creature_ref = _extract_optional_ref(response, "creature_ref")
        if creature_ref:
            counter_type = None
            if isinstance(response, Mapping) and response.get("counter_type"):
                counter_type = str(response["counter_type"])
            intent = MisterHydeUpkeepIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                mode=MISTER_HYDE_MODE_REMOVE_DRAW,
                creature_ref=creature_ref,
                counter_type=counter_type,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": MISTER_HYDE_REMOVE_OP,
                        "p2_b5_16_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                    }
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Mister Hyde follow-up: select creature to remove a counter from
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MisterHydeRemoveCounterChoiceHandler:
    operation: str = MISTER_HYDE_REMOVE_OP
    handler_id: str = MISTER_HYDE_REMOVE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.remove_counter_draw"
    rule_references: tuple[str, ...] = ("122.1", "608.2")
    capability_dependencies: tuple[str, ...] = (MISTER_HYDE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_16_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
    )
    replay_fixture: str = "mister_hyde_remove_counter_draw"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_16_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_16_version for {MISTER_HYDE_NAME} (remove counter)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)

        candidates = legal_creatures_with_counters(context, actor)
        if not candidates:
            intent = MisterHydeUpkeepIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                mode=MISTER_HYDE_MODE_REMOVE_DRAW,
                creature_ref=None,
                counter_type=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_creature_with_counters",
                    prepend_effects=(),
                ),
            )

        legal_refs = tuple(str(getattr(c, "ref", "")) for c in candidates)
        request = SemanticChoiceRequest(
            prompt=f"{MISTER_HYDE_NAME}: choose a creature you control to remove a counter from",
            choice=ObjectChoice(
                field_name="creature_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "actor": actor,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MISTER_HYDE_REMOVE_OP,
                    "p2_b5_16_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_16_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_16_version for {MISTER_HYDE_NAME} (remove counter)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)

        creature_ref = _extract_optional_ref(response, "creature_ref")
        if not creature_ref:
            raise SemanticChoiceError(
                f"{MISTER_HYDE_NAME}: creature with a counter is required"
            )
        candidates = {
            str(getattr(c, "ref", "")): c
            for c in legal_creatures_with_counters(context, actor)
        }
        creature = candidates.get(creature_ref)
        if creature is None:
            raise SemanticChoiceError(
                f"{MISTER_HYDE_NAME}: {creature_ref!r} is not a creature you control with a counter"
            )
        pos_types = _positive_counter_types(creature)
        counter_type = None
        if isinstance(response, Mapping) and response.get("counter_type"):
            requested = str(response["counter_type"])
            if requested not in pos_types:
                raise SemanticChoiceError(
                    f"{MISTER_HYDE_NAME}: {creature_ref!r} has no {requested!r} counter"
                )
            counter_type = requested
        else:
            counter_type = pos_types[0]

        intent = MisterHydeUpkeepIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            mode=MISTER_HYDE_MODE_REMOVE_DRAW,
            creature_ref=creature_ref,
            counter_type=counter_type,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_16_CHOICE_HANDLERS = (
    HelicarrierStrikeChoiceHandler(),
    MisterHydeUpkeepChoiceHandler(),
    MisterHydeRemoveCounterChoiceHandler(),
)
