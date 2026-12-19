from __future__ import annotations

"""Closed rules owners for The Legend of Yangchen // Avatar Yangchen."""

from collections.abc import Mapping

from ..compiler.optional_effect_templates import (
    FIXED_OPTIONAL_EFFECT_CAPABILITY,
    FIXED_OPTIONAL_EFFECT_MECHANIC,
    OPTIONAL_EFFECT_OPERATION,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from .airbend import CAST_CAPABILITY, AirbendBatch


# --- Chapter I: Starting with you, each player chooses up to one permanent MV >= 3 from opponents of controller; exile them. ---
YANGCHEN_CH1_OPERATION = "yangchen_chapter_one_exile"
YANGCHEN_CH1_CAPABILITY = "choice.apnap.exile_opponent_mv_permanents"
YANGCHEN_CH1_MECHANIC = "yangchen-chapter-one-exile"
YANGCHEN_CH1_TEMPLATE = "yangchen-chapter-one-exile-v1"
YANGCHEN_CH1_MIN_MANA_VALUE = 3

# --- Chapter II: You may have target opponent draw three cards. If you do, draw three cards. ---
YANGCHEN_CH2_CAPABILITY = "resolution.effect.optional_opponent_and_self_draw"
YANGCHEN_CH2_MECHANIC = "optional-opponent-and-self-draw"
YANGCHEN_CH2_TEMPLATE = "optional-opponent-draw-three-then-self-v1"

# --- Back face (Avatar Yangchen): second spell each turn -> airbend up to one other target nonland permanent. ---
AIRBEND_OTHER_NONLAND_FIELD = "airbend_other_nonland"
AIRBEND_OTHER_NONLAND_CAPABILITY = "keyword_action.airbend_other_nonland_trigger"
AIRBEND_OTHER_NONLAND_MECHANIC = "airbend-other-nonland-trigger"
AIRBEND_OTHER_NONLAND_TEMPLATE = "second-spell-airbend-other-nonland-v1"


def yangchen_ch1_effect() -> dict[str, object]:
    return {
        "op": YANGCHEN_CH1_OPERATION,
        "schema_version": 1,
        "player": "$controller",
        "min_mana_value": YANGCHEN_CH1_MIN_MANA_VALUE,
    }


def yangchen_ch1_dependencies(effects: object, target_schema: object) -> tuple[str, ...]:
    if (
        target_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or FrozenMap(effects[0]) != FrozenMap(yangchen_ch1_effect())
    ):
        return ()
    return (
        YANGCHEN_CH1_CAPABILITY,
        "permanent.exile.effect",
        "zone.change.destination_replacement",
    )


def yangchen_ch2_target_schema() -> dict[str, object]:
    return {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "opponent",
        "count": 1,
    }


def yangchen_ch2_effect() -> dict[str, object]:
    return {
        "op": OPTIONAL_EFFECT_OPERATION,
        "player": "$controller",
        "effects": [
            {"op": "draw", "player": "$target.0", "count": 3, "private": True},
            {"op": "draw", "player": "$controller", "count": 3, "private": True},
        ],
    }


def yangchen_ch2_dependencies(effects: object, target_schema: object) -> tuple[str, ...]:
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(target_schema, Mapping)
        or FrozenMap(effects[0]) != FrozenMap(yangchen_ch2_effect())
        or FrozenMap(target_schema) != FrozenMap(yangchen_ch2_target_schema())
    ):
        return ()
    return (
        YANGCHEN_CH2_CAPABILITY,
        FIXED_OPTIONAL_EFFECT_CAPABILITY,
        "zone.draw.library_to_hand",
        "target.revalidate_resolution",
    )


def yangchen_ch2_program_dependencies(program: object) -> tuple[str, ...]:
    effects = getattr(program, "effects", ())
    if not effects or not isinstance(effects[0], Mapping):
        return ()
    if FrozenMap(effects[0]) != FrozenMap(yangchen_ch2_effect()):
        return ()
    required = yangchen_ch2_dependencies(effects, getattr(program, "target_schema", None))
    if not required:
        raise ValueError("Optional opponent-and-self draw requires its exact target and draw sequence")
    return required


def second_spell_event_condition() -> dict[str, object]:
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "caster_spell_number", "op": "eq", "value": 2},
        ]
    }


def airbend_other_nonland_schema() -> dict[str, object]:
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_none": ["land"],
        "source_exclusion": True,
        "up_to": 1,
    }


def airbend_other_nonland_effect() -> dict[str, object]:
    return {
        "op": "exile_all",
        AIRBEND_OTHER_NONLAND_FIELD: 1,
        "cards": "$targets",
    }


def uses_airbend_other_nonland(effect: object) -> bool:
    return (
        isinstance(effect, Mapping)
        and effect.get("op") == "exile_all"
        and AIRBEND_OTHER_NONLAND_FIELD in effect
    )


def airbend_other_nonland_dependencies(effects: object, target_schema: object) -> tuple[str, ...]:
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or not isinstance(target_schema, Mapping)
        or FrozenMap(effects[0]) != FrozenMap(airbend_other_nonland_effect())
        or FrozenMap(target_schema) != FrozenMap(airbend_other_nonland_schema())
    ):
        return ()
    return (
        AIRBEND_OTHER_NONLAND_CAPABILITY,
        CAST_CAPABILITY,
        "zone.change.destination_replacement",
        "target.revalidate_resolution",
        "trigger.placement.apnap",
        "trigger.effect.fixed_event",
    )


def airbend_other_nonland_program_dependencies(program: object) -> tuple[str, ...]:
    effects = getattr(program, "effects", ())
    if not effects or not any(uses_airbend_other_nonland(effect) for effect in effects):
        return ()
    required = airbend_other_nonland_dependencies(effects, getattr(program, "target_schema", None))
    if (
        not required
        or getattr(program, "event", None) != "spell.cast"
        or getattr(program, "active_zone", None) != "battlefield"
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "handlers", ())
        or FrozenMap(getattr(program, "event_condition", None) or {}) != FrozenMap(second_spell_event_condition())
    ):
        raise ValueError("Second-spell Airbend requires its exact controlled second-spell trigger")
    return required


def apply_airbend_other_nonland(host, effect: Mapping[str, object], *, actor: str, reason: str):
    if not isinstance(effect, Mapping):
        raise GameRuleError("Malformed second-spell Airbend effect")
    item = host.state.stack[-1] if host.state.stack else None
    runtime_source = effect.get("_runtime_source")
    if (
        isinstance(runtime_source, Mapping)
        and item is not None
        and runtime_source.get("stack_ref") not in (None, item.ref)
    ):
        raise GameRuleError("Second-spell Airbend lost its resolving stack frame")
    if (
        item is None
        or item.kind != "triggered_ability"
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
        or len(item.targets) > 1
    ):
        raise GameRuleError("Second-spell Airbend requires its original resolving trigger")
    program = host.semantics.get(item.semantic_key)
    if (
        program is None
        or not host.semantic_program_is_current_trusted(program)
        or not airbend_other_nonland_program_dependencies(program)
    ):
        raise GameRuleError("Second-spell Airbend requires its admitted trusted trigger")
    raw_cards = effect.get("cards")
    if not isinstance(raw_cards, (list, tuple)):
        raise GameRuleError("Second-spell Airbend requires resolved target list")
    if not raw_cards:
        return ()
    cards = []
    for ref in raw_cards:
        try:
            card = host._resolve_object(actor, ref, zones={"battlefield"})
        except GameRuleError:
            continue
        if card.object_id == item.source_object_id or card.phased_out:
            continue
        effective = host._effective_card_data(card)
        types, _subtypes, _supertypes = host._type_parts(str(effective.get("type_line") or ""))
        if "land" in types:
            continue
        cards.append(card)
    if not cards:
        return ()
    batch = AirbendBatch.select(host.state, actor=actor, permanents=tuple(cards))
    return batch.resolve(
        host,
        item=item,
        reason=reason,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )


def yangchen_chapter_template(body: str):
    normalized = " ".join(body.strip().casefold().replace("’", "'").split())
    if normalized == (
        "starting with you, each player chooses up to one permanent with mana value 3 or greater "
        "from among permanents your opponents control. exile those permanents."
    ):
        return (
            YANGCHEN_CH1_TEMPLATE,
            (yangchen_ch1_effect(),),
            None,
            (YANGCHEN_CH1_MECHANIC, "exile"),
        )
    if normalized == "you may have target opponent draw three cards. if you do, draw three cards.":
        return (
            YANGCHEN_CH2_TEMPLATE,
            (yangchen_ch2_effect(),),
            yangchen_ch2_target_schema(),
            (
                YANGCHEN_CH2_MECHANIC,
                FIXED_OPTIONAL_EFFECT_MECHANIC,
                "cr-115-targets",
                "cr-121-drawing-a-card",
            ),
        )
    return None


def yangchen_second_spell_airbend_result(binding, body: str):
    from ..compiler.oracle_source_text import without_parenthetical_reminder
    normalized = " ".join(without_parenthetical_reminder(body).strip().casefold().replace("’", "'").split())
    if (
        binding.event.value != "spell.cast"
        or binding.active_zone != "battlefield"
        or FrozenMap(binding.event_condition or {}) != FrozenMap(second_spell_event_condition())
        or normalized != "airbend up to one other target nonland permanent."
    ):
        return None
    return (
        AIRBEND_OTHER_NONLAND_TEMPLATE,
        (airbend_other_nonland_effect(),),
        airbend_other_nonland_schema(),
        (AIRBEND_OTHER_NONLAND_MECHANIC, "cr-115-targets"),
    )


__all__ = [
    "AIRBEND_OTHER_NONLAND_CAPABILITY",
    "AIRBEND_OTHER_NONLAND_FIELD",
    "AIRBEND_OTHER_NONLAND_MECHANIC",
    "AIRBEND_OTHER_NONLAND_TEMPLATE",
    "YANGCHEN_CH1_CAPABILITY",
    "YANGCHEN_CH1_MECHANIC",
    "YANGCHEN_CH1_MIN_MANA_VALUE",
    "YANGCHEN_CH1_OPERATION",
    "YANGCHEN_CH1_TEMPLATE",
    "YANGCHEN_CH2_CAPABILITY",
    "YANGCHEN_CH2_MECHANIC",
    "YANGCHEN_CH2_TEMPLATE",
    "airbend_other_nonland_dependencies",
    "airbend_other_nonland_effect",
    "airbend_other_nonland_program_dependencies",
    "airbend_other_nonland_schema",
    "apply_airbend_other_nonland",
    "second_spell_event_condition",
    "uses_airbend_other_nonland",
    "yangchen_ch1_dependencies",
    "yangchen_ch1_effect",
    "yangchen_ch2_dependencies",
    "yangchen_ch2_effect",
    "yangchen_ch2_program_dependencies",
    "yangchen_ch2_target_schema",
    "yangchen_chapter_template",
    "yangchen_second_spell_airbend_result",
]
