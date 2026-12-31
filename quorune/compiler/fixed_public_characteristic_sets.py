"""Bind native fixed characteristic expansions to the existing compiler objects."""

from dataclasses import replace

from ..native_rules import native
from ..object_predicate import ObjectQuerySpec
from ..rules.same_name_creature_modifiers import (
    SAME_NAME_STAT_MECHANICS, SameNameCreatureStats, same_name_stat_target_schema,
)
from ..rules.target_player_stat_untap import ControllerSubtypeStatUntapSpec, TargetPlayerStatUntapSpec
from ..target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison
from .continuous_templates import controlled_characteristic_until_end_of_turn_effect
from .descriptor_template_common import player_target_schema
from .fixed_resolution_characteristic_queries import (
    CONTROLLED_FLYING_CREATURES_QUERY, COUNTERLESS_CREATURES_QUERY, NONSNOW_CREATURES_QUERY,
    fixed_resolution_characteristic_query_is_closed,
)
from .public_state_queries import fixed_characteristic_battlefield_query_subject


FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID = "modify-public-creature-set-fixed-characteristics-eot-v1"


def _numeric_stat(stat, greater, amount):
    return TargetNumericCharacteristicSpec(
        TargetNumericCharacteristic(stat),
        TargetNumericComparison.AT_LEAST if greater else TargetNumericComparison.AT_MOST,
        int(amount),
    )


def _supported_resolution_query(query):
    return fixed_resolution_characteristic_query_is_closed(query, target_schema=None)


def _public_query(subject):
    normalized = " ".join(subject.casefold().split())
    if normalized == "creatures with no counters on them":
        return COUNTERLESS_CREATURES_QUERY, None
    if normalized == "all nonsnow creatures":
        return NONSNOW_CREATURES_QUERY, None
    opponent_only = normalized == "creatures target opponent controls"
    qualifier = None
    if opponent_only:
        subject = normalized = "creatures target player controls"
    elif normalized == "each 1/1 creature you control":
        qualifier = {"numeric_characteristic": TargetNumericCharacteristicSpec(
            TargetNumericCharacteristic.POWER_AND_TOUGHNESS, TargetNumericComparison.EQUAL, 1,
        )}
    elif normalized == "snow creatures you control":
        qualifier = {"supertypes_all": ("snow",)}
    if qualifier is not None:
        subject = normalized = "creatures you control"
    scope = native.characteristic_public_receiver(
        subject, normalized, ObjectQuerySpec,
        fixed_characteristic_battlefield_query_subject, _numeric_stat, replace,
        _supported_resolution_query, CONTROLLED_FLYING_CREATURES_QUERY,
    )
    if scope is None:
        return None
    query, target = scope
    if opponent_only:
        return (query, player_target_schema("opponent")) if target == player_target_schema() else None
    if qualifier is None:
        return scope
    qualified = replace(query, **qualifier)
    return (qualified, target) if _supported_resolution_query(qualified) else None


def controller_subtype_stat_untap_template(oracle_line: str, *, spell=False):
    return native.compile_controller_stat_untap(
        " ".join(oracle_line.split()), _public_query, ObjectQuerySpec, ControllerSubtypeStatUntapSpec, int, spell,
    )


def _opponent_set_then_surveil(text):
    """Bind both instructions through the ordered program's independent runtime checks."""
    from .closed_effect_programs import closed_effect_program_template
    from .surveil_templates import fixed_surveil_effect_template

    def component(clause):
        if surveil := fixed_surveil_effect_template(clause):
            return surveil.compiled()
        return _fixed_stat_set(clause, clause) or (None, (), None, ())

    program = closed_effect_program_template(text, compile_component=component)
    if (program is None or program.component_effect_counts != (1, 1)
            or program.component_template_ids[0] != FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID
            or program.effects[1]["op"] != "surveil"
            or program.target_schema != player_target_schema("opponent")):
        return None
    return program.compiled()


def _controlled_stats_then_first_strike(text):
    """Resolve a team bonus and a narrower keyword grant as two ordered sets."""
    from .closed_effect_programs import closed_effect_program_template

    text = text.removesuffix(" (they deal combat damage before creatures without first strike.)")
    bonus, _, grant = text.partition(". ")
    color = {
        "creatures you control get +2/+0 until end of turn": "colorless",
        "creatures you control get +2/+1 until end of turn": "white",
    }.get(bonus)
    if color is None or grant != f"{color} creatures you control also gain first strike until end of turn.":
        return None

    program = closed_effect_program_template(
        text.replace(" also gain ", " gain ", 1),
        compile_component=lambda clause: _fixed_stat_set(clause, clause) or (None, (), None, ()),
    )
    if (program is None or program.target_schema is not None or program.component_effect_counts != (1, 1)
            or any(effect["op"] != "modify_all_matching_permanents_until_end_of_turn" for effect in program.effects)):
        return None
    return program.compiled()


def fixed_public_characteristic_set_effect_template(oracle_line: str):
    normalized = " ".join(oracle_line.split())
    folded = normalized.casefold()
    if folded.startswith("creatures target opponent controls get ") and ". surveil " in folded:
        return _opponent_set_then_surveil(normalized)
    if folded.startswith("creatures you control get +2/+") and " also gain first strike " in folded:
        return _controlled_stats_then_first_strike(folded)
    # The public query grammar distinguishes the nonartifact type filter
    # from hyphenated creature subtype exclusions. Both omit the quantifier.
    if folded.startswith("all nonartifact creatures get ") or (
        folded.startswith("all non-") and " creatures get " in folded
    ):
        normalized = normalized[4:]
        oracle_line = normalized
    return _fixed_stat_set(oracle_line, normalized)


def _fixed_stat_set(oracle_line, normalized):
    return native.compile_fixed_public_stat_set(
        oracle_line, normalized, TargetPlayerStatUntapSpec,
        SameNameCreatureStats, same_name_stat_target_schema, SAME_NAME_STAT_MECHANICS, int,
        controlled_characteristic_until_end_of_turn_effect, _public_query, CONTROLLED_FLYING_CREATURES_QUERY,
    )


__all__ = [
    "FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID",
    "fixed_public_characteristic_set_effect_template",
]
