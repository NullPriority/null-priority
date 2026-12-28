"""Compile current controller upkeep wins with a represented condition."""

from . import regex_working_set as re
from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE, FixedPublicStateConditionKind
from ..rules.upkeep_game_win import (
    SOURCE_COUNTER_UPKEEP_WIN_COVERAGES,
    UPKEEP_GAME_WIN_TEMPLATE, artifact_count_win_condition, creature_count_win_condition,
    distinct_demon_upkeep_win_condition,
    empty_hand_and_no_other_permanents_condition,
    exact_controller_quantity_win_condition, treasure_count_win_condition, upkeep_game_win_capabilities,
    upkeep_game_win_condition, upkeep_game_win_effect,
)
from .gated_node import build_gated_triggered_node
from .fixed_numbers import fixed_number
from .oracle_source_text import without_ability_word_label
from .public_state_queries import fixed_public_state_condition


_WIN = re.compile(r"At the beginning of your upkeep, if (?P<condition>.+?), you win the game\.?$", re.I)
_CREATURE_COUNT = re.compile(r"you control (?P<count>twenty|[1-9][0-9]*) or more creatures", re.I)
_ARTIFACT_COUNT = re.compile(r"you control (?P<count>twenty|thirty|[1-9][0-9]*) or more artifacts", re.I)
_GRAVE_COUNT = re.compile(
    r"(?P<count>twenty|[1-9][0-9]*) or more creature cards are in your graveyard", re.I,
)
_EXACT_QUANTITY = re.compile(
    r"you have exactly (?P<count>one|thirteen|[1-9][0-9]*) (?P<resource>life|cards in your hand)", re.I,
)


def _current_win_condition(text, card_name):
    if text.casefold() == "you control no permanents other than this enchantment and have no cards in hand":
        return empty_hand_and_no_other_permanents_condition()
    if distinct_demons := distinct_demon_upkeep_win_condition(" ".join(text.split())):
        return distinct_demons
    if text.casefold() in {"you control ten or more treasures", "you control 10 or more treasures"}:
        return treasure_count_win_condition()
    if match := _CREATURE_COUNT.fullmatch(text):
        return creature_count_win_condition("battlefield", fixed_number(match["count"]))
    if match := _ARTIFACT_COUNT.fullmatch(text):
        return artifact_count_win_condition(fixed_number(match["count"]))
    if match := _GRAVE_COUNT.fullmatch(text):
        return creature_count_win_condition("graveyard", fixed_number(match["count"]))
    if match := _EXACT_QUANTITY.fullmatch(text):
        count = 13 if match["count"].casefold() == "thirteen" else fixed_number(match["count"])
        return exact_controller_quantity_win_condition(match["resource"].casefold(), count)
    normalized = re.sub(r"\btwenty(?= or more [A-Za-z0-9+/-]+ counters? on )", "20", text, flags=re.I)
    condition = fixed_public_state_condition(normalized, source_name=card_name)
    if condition is None or not condition.amount:
        return None
    if condition.kind is FixedPublicStateConditionKind.CONTROLLER_LIFE_AT_LEAST or (
            condition.kind is FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST and " or more " in text.casefold()):
        return condition
    return None


def upkeep_game_win_node(*, node_id, line, material_line, span, card_name,
                         capability_registry, capability_profile, residuals):
    body = without_ability_word_label(material_line)
    match = _WIN.fullmatch(body) if body is not None else None
    if match is None or (condition := _current_win_condition(match["condition"], card_name)) is None:
        return None
    source_counter = condition.kind is FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST
    source_coverage = SOURCE_COUNTER_UPKEEP_WIN_COVERAGES if source_counter else ()
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=upkeep_game_win_capabilities(condition),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='step.begin', reason='The upkeep win requires its live intervening condition and outcome owner.',
        template_id=UPKEEP_GAME_WIN_TEMPLATE, effects=(upkeep_game_win_effect(),),
        event_condition=upkeep_game_win_condition(condition),
        runtime_coverage=('intervening_condition', FIXED_PUBLIC_STATE_INTERVENING_COVERAGE, *source_coverage),
        closure_is_not_none=True,
    )
