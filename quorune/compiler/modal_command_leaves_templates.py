"""Neutral compiler templates for nonrepeating command modal mode leaves.

Covers all six reusable mode leaves and the shared-X choose-two modal spell:
1. Target player mills N cards, then you return a matching permanent card from your graveyard to your hand.
2. Destroy target noncreature, nonland permanent with mana value N or less.
3. Target creature you control deals damage equal to its power to any other target. Then sacrifice it.
4. Target player loses X life.
5. Return target creature card with mana value X or less from your graveyard to the battlefield.
6. Up to X target creatures gain fear until end of turn.
Plus the complete shared-X ``Choose two —`` modal composition combining (4), (5),
``Target creature gets -X/-X until end of turn.``, and (6).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from ..rules.modal_command_leaves import (
    MILL_THEN_RETURN_MECHANICS,
    MILL_THEN_RETURN_TEMPLATE,
    POWER_DAMAGE_THEN_SACRIFICE_MECHANICS,
    POWER_DAMAGE_THEN_SACRIFICE_TEMPLATE,
    SHARED_X_COMMAND_MODAL_MECHANIC,
    mill_then_return_graveyard_card_effects,
    mill_then_return_graveyard_card_target_schema,
    power_damage_then_sacrifice_effects,
    power_damage_then_sacrifice_target_schema,
    shared_x_command_modal_schema,
    validate_shared_x_command_modal_schema,
)
from ..util import parse_mana_symbols
from . import regex_working_set as re
from .announced_mana_value_target import announced_mana_value_target_template
from .announced_target_sets import announced_target_set_effect_template
from .creature_power_damage_templates import fixed_creature_power_damage_effect_template
from .declared_effect_amounts import declared_effect_amount_template
from .destruction_templates import TargetedDestructionEffectTemplate
from .direct_target import DirectPermanentTargetSpec
from .effect_template_result import CompiledEffectTemplate
from .fixed_target_effect_sequences import fixed_target_characteristics_effect_template
from .life_templates import fixed_life_effect_template
from .mill_templates import fixed_mill_effect_template
from .modal_templates import (
    FIXED_NONREPEATING_MODAL_MECHANIC,
    FixedNonrepeatingModalTemplate,
)
from .oracle_source_text import without_parenthetical_reminder


_MILL_THEN_RETURN = re.compile(
    r"^(?P<mill>Target player mills [^.,]+ cards?), "
    r"then you return a (?P<card_type>artifact|creature|enchantment|land|planeswalker) "
    r"card from your graveyard to your hand\.$",
    re.IGNORECASE,
)

_DESTROY_NONCREATURE_NONLAND_MV = re.compile(
    r"^Destroy target noncreature, nonland permanent with mana value (?P<mv>0|[1-9][0-9]*) or less\.$",
    re.IGNORECASE,
)

_POWER_DAMAGE_THEN_SACRIFICE = re.compile(
    r"^(?P<bite>Target creature you control deals damage equal to its power to any other target\.) "
    r"Then sacrifice it\.$",
    re.IGNORECASE,
)

_SHARED_X_HEADER = "Choose two —"
_SHARED_X_EXPECTED_MODES = (
    "target player loses x life.",
    "return target creature card with mana value x or less from your graveyard to the battlefield.",
    "target creature gets -x/-x until end of turn.",
    "up to x target creatures gain fear until end of turn.",
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _compile_fixed_life(text: str) -> CompiledEffectTemplate:
    leaf = fixed_life_effect_template(text)
    return leaf.compiled() if leaf is not None else (None, (), None, ())


def _compile_fixed_characteristics(text: str) -> CompiledEffectTemplate:
    leaf = fixed_target_characteristics_effect_template(text, extended=True)
    return leaf.compiled() if leaf is not None else (None, (), None, ())


def mill_then_return_graveyard_card_template(text: str) -> CompiledEffectTemplate | None:
    """Compile 'Target player mills N cards, then you return a <type> card from your graveyard to your hand.'"""
    if type(text) is not str:
        return None
    normalized = _normalize(without_parenthetical_reminder(text))
    match = _MILL_THEN_RETURN.fullmatch(normalized)
    if match is None:
        return None
    mill_leaf = fixed_mill_effect_template(match["mill"] + ".")
    if mill_leaf is None or mill_leaf.target_schema is None:
        return None
    count = mill_leaf.effect.get("count")
    if (
        mill_leaf.effect.get("player") != "$target.0"
        or type(count) is not int
        or not 1 <= count <= 20
    ):
        return None
    card_type = match["card_type"].casefold()
    return (
        MILL_THEN_RETURN_TEMPLATE,
        mill_then_return_graveyard_card_effects(count=count, card_types=(card_type,)),
        mill_then_return_graveyard_card_target_schema(),
        MILL_THEN_RETURN_MECHANICS,
    )


def noncreature_nonland_destroy_template(text: str) -> CompiledEffectTemplate | None:
    """Compile 'Destroy target noncreature, nonland permanent with mana value N or less.'"""
    if type(text) is not str:
        return None
    normalized = _normalize(without_parenthetical_reminder(text))
    match = _DESTROY_NONCREATURE_NONLAND_MV.fullmatch(normalized)
    if match is None:
        return None
    mv = int(match["mv"])
    spec = DirectPermanentTargetSpec(types_none=("creature", "land"), mana_value_max=mv)
    return TargetedDestructionEffectTemplate(target_spec=spec).compiled()


def power_damage_then_sacrifice_template(
    text: str,
    *,
    card_name: str = "command",
) -> CompiledEffectTemplate | None:
    """Compile 'Target creature you control deals damage equal to its power to any other target. Then sacrifice it.'"""
    if type(text) is not str:
        return None
    normalized = _normalize(without_parenthetical_reminder(text))
    match = _POWER_DAMAGE_THEN_SACRIFICE.fullmatch(normalized)
    if match is None:
        return None
    bite = fixed_creature_power_damage_effect_template(
        match["bite"], card_name=card_name
    )
    if bite is None or bite.target_schema is None:
        return None
    if bite.target_schema != power_damage_then_sacrifice_target_schema():
        return None
    return (
        POWER_DAMAGE_THEN_SACRIFICE_TEMPLATE,
        power_damage_then_sacrifice_effects(),
        power_damage_then_sacrifice_target_schema(),
        POWER_DAMAGE_THEN_SACRIFICE_MECHANICS,
    )


def lose_x_life_target_player_template(
    text: str,
    *,
    source_name: str = "command",
) -> CompiledEffectTemplate | None:
    """Compile 'Target player loses X life.' for an announced-X spell."""
    if type(text) is not str:
        return None
    normalized = _normalize(without_parenthetical_reminder(text))
    if normalized.casefold() != "target player loses x life.":
        return None
    return declared_effect_amount_template(
        normalized,
        source_name=source_name,
        compile_fixed=_compile_fixed_life,
        cast_x_available=True,
        forbid_public_x=True,
    )


def reanimate_own_graveyard_mana_value_x_template(
    text: str,
    *,
    has_cast_x: bool = True,
) -> CompiledEffectTemplate | None:
    """Compile 'Return target creature card with mana value X or less from your graveyard to the battlefield.'"""
    if type(text) is not str or not has_cast_x:
        return None
    normalized = _normalize(without_parenthetical_reminder(text))
    if (
        normalized.casefold()
        != "return target creature card with mana value x or less from your graveyard to the battlefield."
    ):
        return None
    return announced_mana_value_target_template(normalized, has_cast_x=True)


def up_to_x_creatures_gain_fear_template(text: str) -> CompiledEffectTemplate | None:
    """Compile 'Up to X target creatures gain fear until end of turn.'"""
    if type(text) is not str:
        return None
    normalized = _normalize(without_parenthetical_reminder(text))
    if normalized.casefold() != "up to x target creatures gain fear until end of turn.":
        return None
    return announced_target_set_effect_template(normalized)


def shared_x_command_modal_template(
    record: Any,
    material_rows: Sequence[tuple[str, str, Any]],
) -> FixedNonrepeatingModalTemplate | None:
    """Compile a choose-two shared-X four-mode command spell using existing leaf compilers."""
    if (
        record.layout != "normal"
        or getattr(record, "faces", ())
        or parse_mana_symbols(record.mana_cost).count("X") != 1
        or len(material_rows) != 5
        or material_rows[0][1] != _SHARED_X_HEADER
    ):
        return None
    raw_modes = []
    for row in material_rows[1:]:
        line = row[1]
        if not line.startswith("\u2022 "):
            return None
        raw_modes.append(_normalize(without_parenthetical_reminder(line[2:])))
    if tuple(mode.casefold() for mode in raw_modes) != _SHARED_X_EXPECTED_MODES:
        return None

    life = lose_x_life_target_player_template(raw_modes[0], source_name=record.name)
    reanimate = reanimate_own_graveyard_mana_value_x_template(raw_modes[1], has_cast_x=True)
    shrink = declared_effect_amount_template(
        raw_modes[2],
        source_name=record.name,
        compile_fixed=_compile_fixed_characteristics,
        cast_x_available=True,
        forbid_public_x=True,
    )
    fear = up_to_x_creatures_gain_fear_template(raw_modes[3])
    if any(branch is None or branch[0] is None for branch in (life, reanimate, shrink, fear)):
        return None

    schema = shared_x_command_modal_schema()
    validate_shared_x_command_modal_schema(schema)
    mechanics = tuple(
        dict.fromkeys(
            (
                FIXED_NONREPEATING_MODAL_MECHANIC,
                *(
                    mechanic
                    for mode in schema["modes"].values()
                    for mechanic in mode["mechanics"]
                ),
                SHARED_X_COMMAND_MODAL_MECHANIC,
            )
        )
    )
    return FixedNonrepeatingModalTemplate(
        component_template_ids=(life[0], reanimate[0], shrink[0], fear[0]),
        minimum_modes=2,
        maximum_modes=2,
        context_prefix="",
        _target_schema=schema,
        mechanic_ids=mechanics,
    )


def compile_modal_command_leaf(
    text: str,
    *,
    card_name: str = "command",
    has_cast_x: bool = False,
) -> CompiledEffectTemplate | None:
    """Dispatch one command mode body to its exact neutral leaf template."""
    result = (
        mill_then_return_graveyard_card_template(text)
        or noncreature_nonland_destroy_template(text)
        or power_damage_then_sacrifice_template(text, card_name=card_name)
    )
    if result is not None:
        return result
    if has_cast_x:
        return (
            lose_x_life_target_player_template(text, source_name=card_name)
            or reanimate_own_graveyard_mana_value_x_template(text, has_cast_x=True)
            or up_to_x_creatures_gain_fear_template(text)
        )
    return None


__all__ = [
    "compile_modal_command_leaf",
    "lose_x_life_target_player_template",
    "mill_then_return_graveyard_card_template",
    "noncreature_nonland_destroy_template",
    "power_damage_then_sacrifice_template",
    "reanimate_own_graveyard_mana_value_x_template",
    "shared_x_command_modal_template",
    "up_to_x_creatures_gain_fear_template",
]
