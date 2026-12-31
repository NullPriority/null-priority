"""Compose modal spell results and target counts with the spell's announced X."""

from ..query_effect_amount_model import CastXAmountSpec
from ..rules.announced_x_modal import (
    ANNOUNCED_X_MODAL_MECHANIC, DESTROY_MODE, LIFE_MODE, validate_announced_x_modal_schema,
)
from ..rules.source_references import SourceReferenceSpec
from ..util import ORDINARY_VARIABLE_MANA_PATTERN, parse_mana_symbols
from . import regex_working_set as re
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
_X_AMOUNT_RESULTS = {
    "draw x cards.": ("draw", "count"),
    "each player draws x cards.": ("draw_each_player", "count"),
    "each player mills x cards.": ("mill", "count"),
    "target player gains x life.": ("life", "delta"),
}
_X_DAMAGE = re.compile(r"(?P<source>.+?) deals X damage to (?:any target|target player or planeswalker)\.", re.I)
_TWICE_X_DAMAGE = re.compile(r"(?P<source>.+?) deals twice X damage to target creature or planeswalker\.", re.I)
_TEMPORARY_X_TOKEN = (
    "create an x/1 red elemental creature token with trample and haste. "
    "sacrifice it at the beginning of the next end step."
)


def _compile_fixed_life(text):
    leaf = fixed_life_effect_template(text)
    return leaf.compiled() if leaf is not None else (None, (), None, ())


def _ordinary_x_result(line, *, source_name):
    """Only a single, unscaled stack-X result may occupy this mode."""
    if not line.startswith("• "):
        return None
    body = line[2:]
    expected = _X_AMOUNT_RESULTS.get(body.casefold())
    if expected is None:
        damage = _X_DAMAGE.fullmatch(body)
        if damage is None:
            return None
        source = damage["source"]
        if source.casefold() != "this spell" and not SourceReferenceSpec(source_name).matches(source):
            return None
        expected = ("damage", "amount")

    from .damage_templates import fixed_damage_effect_template
    from .draw_templates import fixed_draw_effect_template
    from .mill_templates import fixed_mill_effect_template

    def compile_fixed(text):
        draw = fixed_draw_effect_template(text)
        if draw is not None:
            return draw
        leaf = fixed_mill_effect_template(text) or fixed_damage_effect_template(text, card_name=source_name)
        return leaf.compiled() if leaf is not None else _compile_fixed_life(text)

    branch = declared_effect_amount_template(
        body, source_name=source_name, compile_fixed=compile_fixed,
        cast_x_available=True, forbid_public_x=True,
    )
    if branch is None or len(branch[1]) != 1:
        return None
    effect, = branch[1]
    op, field = expected
    if effect.get("op") != op:
        return None
    try:
        amount = CastXAmountSpec.from_dict(effect.get(field))
    except (TypeError, ValueError):
        return None
    return branch if amount == CastXAmountSpec() else None


def _scaled_x_mode_pair(first, second, *, source_name):
    """Pair one ordinary X result with its independently closed doubled result."""
    if not first.startswith("• ") or not second.startswith("• "):
        return None
    ordinary, doubled = first[2:], second[2:]
    if doubled.casefold() == "counter target spell unless its controller pays twice {x}.":
        from .variable_library_selection_templates import variable_up_to_two_hand_selection_template
        from .counter_templates import CounterTarget, TargetedControllerPaymentTemplate, TargetedCounterEffectTemplate
        from ..rules.stack_controller_payment_cost import StackControllerPaymentCost, TWICE_CAST_X_PAYMENT

        selection = variable_up_to_two_hand_selection_template(
            ordinary, source_name=source_name, cast_x_available=True, forbid_public_x=True,
        )
        if selection is None:
            return None
        payment = TargetedControllerPaymentTemplate(
            TargetedCounterEffectTemplate(CounterTarget.SPELL), StackControllerPaymentCost(TWICE_CAST_X_PAYMENT),
        )
        return selection, payment.compiled()

    damage = _TWICE_X_DAMAGE.fullmatch(doubled)
    if (ordinary.casefold() != _TEMPORARY_X_TOKEN or damage is None
            or not SourceReferenceSpec(source_name).matches(damage["source"])):
        return None
    from .damage_templates import fixed_damage_effect_template
    from .token_templates import fixed_token_creation_effect_template

    def compile_fixed(text):
        leaf = fixed_token_creation_effect_template(text) or fixed_damage_effect_template(text, card_name=source_name)
        return leaf.compiled() if leaf is not None else (None, (), None, ())

    return tuple(declared_effect_amount_template(
        body, source_name=source_name, compile_fixed=compile_fixed, cast_x_available=True, forbid_public_x=True,
    ) for body in (ordinary, doubled))


def _ordinary_x_amount_modes(record, first, second):
    """Each mode reads the same stack X. Neither mode varies its target count."""
    if not re.fullmatch(ORDINARY_VARIABLE_MANA_PATTERN, record.mana_cost):
        return None
    modes = {}
    components = []
    mechanics = [FIXED_CHOOSE_ONE_MODAL_MECHANIC]
    from .adjust_time_counters_templates import time_counter_x_mode_pair

    branches = (
        _scaled_x_mode_pair(first, second, source_name=record.name)
        or time_counter_x_mode_pair(first, second)
        or (_ordinary_x_result(first, source_name=record.name), _ordinary_x_result(second, source_name=record.name))
    )
    for index, branch in enumerate(branches, 1):
        if branch is None:
            return None
        template, effects, target, child_mechanics = branch
        modes[f"mode_{index}"] = {
            **(target if target is not None else {"groups": []}),
            "effects": list(effects),
            "mechanics": list(child_mechanics),
        }
        components.append(template)
        mechanics.extend(child_mechanics)
    return FixedChooseOneModalSpellTemplate(
        component_template_ids=tuple(components), _target_schema={"mode_count": 1, "modes": modes},
        mechanic_ids=tuple(dict.fromkeys(mechanics)),
    )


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
        from .modal_command_leaves_templates import shared_x_command_modal_template

        return _ordered_x_modal_template(material_rows) or shared_x_command_modal_template(record, material_rows)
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
        return _ordinary_x_amount_modes(record, first, second)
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
