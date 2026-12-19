"""Reuse the exact target-set and life leaves inside one announced-X mode choice."""

from ..rules.announced_x_modal import (
    ANNOUNCED_X_MODAL_MECHANIC, DESTROY_MODE, LIFE_MODE, validate_announced_x_modal_schema,
)
from ..util import parse_mana_symbols
from .announced_target_sets import announced_target_set_effect_template
from .declared_effect_amounts import declared_effect_amount_template
from .life_templates import fixed_life_effect_template
from .modal_templates import (
    FIXED_CHOOSE_ONE_MODAL_MECHANIC, FIXED_NONREPEATING_MODAL_MECHANIC,
    FixedChooseOneModalSpellTemplate, FixedNonrepeatingModalTemplate,
)

_HEADER = "Choose one —"
_DESTRUCTION = "destroy x target artifacts and/or enchantments."
_LIFE_GAIN = "target player gains twice x life."


def _compile_fixed_life(text):
    leaf = fixed_life_effect_template(text)
    return leaf.compiled() if leaf is not None else (None, (), None, ())


def _ordered_x_modal_template(material_rows):
    from ..rules.announced_x_ordered_modes import ordered_x_modal_schema
    from .announced_mana_value_target import announced_mana_value_target_template

    if len(material_rows) != 5 or material_rows[0][1] != "Choose two —":
        return None
    bodies = tuple(row[1].casefold() for row in material_rows[1:])
    if bodies != (
        '• target player creates x 0/1 colorless eldrazi spawn creature tokens with "sacrifice this token: add {c}."',
        "• target player scries x, then draws a card.",
        "• exile target creature with mana value x or less.",
        "• exile up to x target cards from graveyards.",
    ):
        return None
    creature = announced_mana_value_target_template(material_rows[3][1][2:], has_cast_x=True)
    graveyard = announced_target_set_effect_template(material_rows[4][1][2:])
    if creature is None or graveyard is None:
        return None
    schema = ordered_x_modal_schema()
    mechanics = tuple(dict.fromkeys((
        FIXED_NONREPEATING_MODAL_MECHANIC,
        *(mechanic for mode in schema["modes"].values() for mechanic in mode["mechanics"]),
    )))
    return FixedNonrepeatingModalTemplate(
        component_template_ids=("announced-target-player-spawn", "announced-target-player-scry-draw",
                                creature[0], graveyard[0]),
        minimum_modes=2, maximum_modes=2, context_prefix="", _target_schema=schema, mechanic_ids=mechanics,
    )


def announced_x_modal_template(record, material_rows):
    if record.layout != "normal" or record.faces or parse_mana_symbols(record.mana_cost).count("X") != 1:
        return None
    from ..rules.commander_mode_pairs import DAMAGE, DESTROY, x_schema
    from .whole_modal_templates import _COMMANDER_CAST_BOTH_HEADER
    if (len(material_rows) == 3 and material_rows[0][1] == _COMMANDER_CAST_BOTH_HEADER
            and material_rows[1][1].casefold() == f"• breathe flame — {record.name.casefold()} {DAMAGE}"
            and material_rows[2][1].casefold() == "• smash relics — " + DESTROY):
        schema = x_schema()
        mechanics = tuple(dict.fromkeys((FIXED_NONREPEATING_MODAL_MECHANIC,
            *(m for mode in schema["modes"].values() for m in mode["mechanics"]))))
        return FixedNonrepeatingModalTemplate(component_template_ids=("x-ground-damage", "up-to-x-destroy"),
            minimum_modes=1, maximum_modes=2, context_prefix="", _target_schema=schema, mechanic_ids=mechanics)
    if len(material_rows) == 5:
        return _ordered_x_modal_template(material_rows)
    if len(material_rows) != 3 or material_rows[0][1] != _HEADER:
        return None
    first, second = (row[1] for row in material_rows[1:])
    if (first.casefold() == "• target creature gets -x/-x until end of turn. you gain x life."
            and second.casefold() == "• exile up to twice x target cards from graveyards."):
        from ..rules.announced_x_shrink_graveyard_modal import (
            SHRINK_GRAVEYARD_X_MODAL_MECHANIC,
            shrink_graveyard_x_modal_schema,
            validate_shrink_graveyard_x_modal_schema,
        )

        graveyard = announced_target_set_effect_template(second[2:])
        if graveyard is None:
            return None
        schema = shrink_graveyard_x_modal_schema()
        try:
            validate_shrink_graveyard_x_modal_schema(schema)
        except (TypeError, ValueError, KeyError):
            return None
        mechanics = tuple(dict.fromkeys((
            FIXED_CHOOSE_ONE_MODAL_MECHANIC,
            *(m for mode in schema["modes"].values() for m in mode["mechanics"]),
            SHRINK_GRAVEYARD_X_MODAL_MECHANIC,
        )))
        return FixedChooseOneModalSpellTemplate(
            component_template_ids=("declared-shrink-x-and-gain-x-life", graveyard[0]),
            _target_schema=schema,
            mechanic_ids=mechanics,
        )
    if first.casefold() != "• " + _DESTRUCTION or second.casefold() != "• " + _LIFE_GAIN:
        return None
    destroy = announced_target_set_effect_template(first[2:])
    life = declared_effect_amount_template(second[2:], source_name=record.name,
                                          compile_fixed=_compile_fixed_life, cast_x_available=True)
    if destroy is None or life is None:
        return None
    destroy_mechanics = (*destroy[3], ANNOUNCED_X_MODAL_MECHANIC)
    schema = {"mode_count": 1, "modes": {
        DESTROY_MODE: {**destroy[2], "effects": list(destroy[1]), "mechanics": list(destroy_mechanics)},
        LIFE_MODE: {**life[2], "effects": list(life[1]), "mechanics": list(life[3])},
    }}
    try:
        validate_announced_x_modal_schema(schema)
    except (TypeError, ValueError, KeyError):
        return None
    return FixedChooseOneModalSpellTemplate(
        component_template_ids=(destroy[0], life[0]), _target_schema=schema,
        mechanic_ids=tuple(dict.fromkeys((FIXED_CHOOSE_ONE_MODAL_MECHANIC, *destroy_mechanics, *life[3]))),
    )
