"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-232``
(``p2-b5-52``).

1. ``TheBlueSpiritFlashChoiceHandler`` — Static permission granting flash for
   the first creature spell its controller casts each turn.
2. ``TheBlueSpiritDrawChoiceHandler`` — Triggered ability drawing a card
   whenever a nontoken creature you control enters during combat.
3. ``AnimalAttendantChoiceHandler`` — Activated mana ability adding one mana
   of any color with a CR 400.7 rider granting an additional +1/+1 counter
   if spent to cast a non-Human creature spell.
4. ``AnimalAttendantSpendChoiceHandler`` — Applies the pending Animal
   Attendant rider when the mana is spent to cast a non-Human creature spell.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_52_runtime import (
    ANIMAL_ATTENDANT_CAPABILITY,
    ANIMAL_ATTENDANT_HANDLER_ID,
    ANIMAL_ATTENDANT_NAME,
    ANIMAL_ATTENDANT_OP,
    ANIMAL_ATTENDANT_SPEND_HANDLER_ID,
    ANIMAL_ATTENDANT_SPEND_OP,
    MANA_COLOR_OPTIONS,
    THE_BLUE_SPIRIT_DRAW_CAPABILITY,
    THE_BLUE_SPIRIT_DRAW_HANDLER_ID,
    THE_BLUE_SPIRIT_DRAW_OP,
    THE_BLUE_SPIRIT_FLASH_CAPABILITY,
    THE_BLUE_SPIRIT_FLASH_HANDLER_ID,
    THE_BLUE_SPIRIT_FLASH_OP,
    THE_BLUE_SPIRIT_NAME,
    AnimalAttendantManaIntent,
    AnimalAttendantSpendIntent,
    TheBlueSpiritDrawIntent,
    TheBlueSpiritFlashIntent,
    _card_by_object_id_or_ref,
    _card_controller,
    _current_turn_sequence,
    can_cast_creature_as_though_flash,
    creature_spells_cast_this_turn,
    is_combat_phase,
    is_nontoken_creature,
)
from .model import (
    AutoContinue,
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


def _validate_color(value: str) -> str:
    normalized = value.strip().upper()
    if normalized not in MANA_COLOR_OPTIONS:
        raise SemanticChoiceError(
            f"Illegal mana color for {ANIMAL_ATTENDANT_NAME}: {value!r} "
            f"(expected one of {', '.join(MANA_COLOR_OPTIONS)})"
        )
    return normalized


# ---------------------------------------------------------------------------
# 1. The Blue Spirit — first creature spell as though it had flash
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheBlueSpiritFlashChoiceHandler:
    operation: str = THE_BLUE_SPIRIT_FLASH_OP
    handler_id: str = THE_BLUE_SPIRIT_FLASH_HANDLER_ID
    schema_version: int = 1
    family: str = "static.cast_first_creature_spell_as_though_flash"
    rule_references: tuple[str, ...] = ("601.3b", "604.2", "702.8")
    capability_dependencies: tuple[str, ...] = (THE_BLUE_SPIRIT_FLASH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_52_version",
        "_actor",
        "_source_ref",
        "creature_spells_cast",
        "granted",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "granted",
        "creature_spells_cast",
    )
    mutation_path: tuple[str, ...] = ("players.stats",)
    replay_fixture: str = "the_blue_spirit_flash_permission"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {THE_BLUE_SPIRIT_NAME} (flash)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        if "creature_spells_cast" in effect:
            cast_count = int(effect["creature_spells_cast"])
        else:
            cast_count = creature_spells_cast_this_turn(context, actor, turn_sequence=turn_seq)
        granted = can_cast_creature_as_though_flash(
            context,
            actor,
            creature_spells_cast=cast_count,
            turn_sequence=turn_seq,
        )
        intent = TheBlueSpiritFlashIntent(
            actor=actor,
            source_ref=source_ref,
            granted=granted,
            creature_spells_cast=cast_count,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": THE_BLUE_SPIRIT_FLASH_OP,
                    "p2_b5_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "creature_spells_cast": cast_count,
                    "granted": granted,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="static_first_creature_flash_evaluated",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {THE_BLUE_SPIRIT_NAME} (flash)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        cast_count = int(
            effect.get(
                "creature_spells_cast",
                creature_spells_cast_this_turn(context, actor, turn_sequence=turn_seq),
            )
        )
        granted = can_cast_creature_as_though_flash(
            context,
            actor,
            creature_spells_cast=cast_count,
            turn_sequence=turn_seq,
        )
        intent = TheBlueSpiritFlashIntent(
            actor=actor,
            source_ref=source_ref,
            granted=granted,
            creature_spells_cast=cast_count,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. The Blue Spirit — draw on nontoken creature ETB during combat
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheBlueSpiritDrawChoiceHandler:
    operation: str = THE_BLUE_SPIRIT_DRAW_OP
    handler_id: str = THE_BLUE_SPIRIT_DRAW_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.nontoken_creature_during_combat_draw"
    rule_references: tuple[str, ...] = ("111.6", "121.1", "506.1", "603.2")
    capability_dependencies: tuple[str, ...] = (THE_BLUE_SPIRIT_DRAW_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_52_version",
        "_actor",
        "_source_ref",
        "entering_ref",
        "is_combat",
        "is_nontoken",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "entering_ref",
        "is_combat",
        "is_nontoken",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
    )
    replay_fixture: str = "the_blue_spirit_combat_etb_draw"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {THE_BLUE_SPIRIT_NAME} (draw)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        turn_seq = _current_turn_sequence(context)

        in_combat = (
            bool(effect["is_combat"])
            if "is_combat" in effect
            else is_combat_phase(context)
        )
        nontoken = (
            bool(effect["is_nontoken"])
            if "is_nontoken" in effect
            else True
        )
        if entering_ref and "is_nontoken" not in effect:
            card = _card_by_object_id_or_ref(context, entering_ref)
            if card is not None:
                nontoken = (
                    _card_controller(card) == actor
                    and is_nontoken_creature(context, card)
                )

        intent = TheBlueSpiritDrawIntent(
            actor=actor,
            source_ref=source_ref,
            entering_ref=entering_ref,
            is_combat=in_combat,
            is_nontoken=nontoken,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": THE_BLUE_SPIRIT_DRAW_OP,
                    "p2_b5_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "entering_ref": entering_ref,
                    "is_combat": in_combat,
                    "is_nontoken": nontoken,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="combat_nontoken_etb_draw_resolved",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {THE_BLUE_SPIRIT_NAME} (draw)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        turn_seq = _current_turn_sequence(context)
        in_combat = (
            bool(effect["is_combat"])
            if "is_combat" in effect
            else is_combat_phase(context)
        )
        nontoken = (
            bool(effect["is_nontoken"])
            if "is_nontoken" in effect
            else True
        )
        intent = TheBlueSpiritDrawIntent(
            actor=actor,
            source_ref=source_ref,
            entering_ref=entering_ref,
            is_combat=in_combat,
            is_nontoken=nontoken,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Animal Attendant — {T}: add one mana of any color with rider
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AnimalAttendantChoiceHandler:
    operation: str = ANIMAL_ATTENDANT_OP
    handler_id: str = ANIMAL_ATTENDANT_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.mana.any_color_non_human_creature_plus_one_counter"
    rule_references: tuple[str, ...] = ("106.1", "122.1a", "400.7", "605.1a", "614.1c")
    capability_dependencies: tuple[str, ...] = (ANIMAL_ATTENDANT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_52_version",
        "_actor",
        "_source_ref",
        "color",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_colors",
    )
    mutation_path: tuple[str, ...] = (
        "cards.tapped",
        "players.mana_pool",
        "players.stats",
    )
    replay_fixture: str = "animal_attendant_add_mana"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {ANIMAL_ATTENDANT_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "color" in effect:
            color = _validate_color(_extract_str(effect, "color"))
            intent = AnimalAttendantManaIntent(
                actor=actor,
                source_ref=source_ref,
                color=color,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ANIMAL_ATTENDANT_OP,
                        "p2_b5_52_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "color": color,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_mana_color",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a color of mana to add ({ANIMAL_ATTENDANT_NAME}).",
            choice=ScalarChoice(
                field_name="color",
                legal_values=MANA_COLOR_OPTIONS,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ANIMAL_ATTENDANT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_colors": MANA_COLOR_OPTIONS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ANIMAL_ATTENDANT_OP,
                    "p2_b5_52_version": 1,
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
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {ANIMAL_ATTENDANT_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        color = _validate_color(_extract_str(response, "color", "value"))
        intent = AnimalAttendantManaIntent(
            actor=actor,
            source_ref=source_ref,
            color=color,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. Animal Attendant — spend rider on non-Human creature spell
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AnimalAttendantSpendChoiceHandler:
    operation: str = ANIMAL_ATTENDANT_SPEND_OP
    handler_id: str = ANIMAL_ATTENDANT_SPEND_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.mana.any_color_non_human_creature_plus_one_counter"
    rule_references: tuple[str, ...] = ("122.1a", "400.7", "614.1c")
    capability_dependencies: tuple[str, ...] = (ANIMAL_ATTENDANT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_52_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_ref",
    )
    mutation_path: tuple[str, ...] = (
        "cards.counters",
        "players.stats",
    )
    replay_fixture: str = "animal_attendant_spend_rider"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {ANIMAL_ATTENDANT_NAME} (spend)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = AnimalAttendantSpendIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": ANIMAL_ATTENDANT_SPEND_OP,
                    "p2_b5_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_ref": target_ref,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="animal_attendant_rider_evaluated",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_52_version for {ANIMAL_ATTENDANT_NAME} (spend)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = _extract_str(response, "target_ref") or str(effect.get("target_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = AnimalAttendantSpendIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_52_CHOICE_HANDLERS = (
    TheBlueSpiritFlashChoiceHandler(),
    TheBlueSpiritDrawChoiceHandler(),
    AnimalAttendantChoiceHandler(),
    AnimalAttendantSpendChoiceHandler(),
)
