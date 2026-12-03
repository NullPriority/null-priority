"""Compile current controller upkeep wins with a represented condition."""

from . import regex_working_set as re
from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE, FixedPublicStateConditionKind
from ..rules.upkeep_game_win import (
    SOURCE_COUNTER_UPKEEP_WIN_COVERAGES,
    UPKEEP_GAME_WIN_TEMPLATE, artifact_count_win_condition, creature_count_win_condition,
    distinct_subtype_names_win_condition, exact_controller_quantity_win_condition,
    treasure_count_win_condition, upkeep_game_win_capabilities,
    upkeep_game_win_condition, upkeep_game_win_effect,
)
from .dependency_gate import explicit_capabilities_gate
from .creature_subtypes import canonical_creature_subtype_surface
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .ir_model import OracleNode, append_residual
from .oracle_source_text import without_ability_word_label
from .public_state_queries import fixed_public_state_condition


_WIN = re.compile(r"At the beginning of your upkeep, if (?P<condition>.+?), you win the game\.?$", re.I)
_CREATURE_COUNT = re.compile(r"you control (?P<count>twenty|[1-9][0-9]*) or more creatures", re.I)
_ARTIFACT_COUNT = re.compile(r"you control (?P<count>twenty|thirty|[1-9][0-9]*) or more artifacts", re.I)
_GRAVE_COUNT = re.compile(
    r"(?P<count>twenty|[1-9][0-9]*) or more creature cards are in your graveyard", re.I,
)
_DISTINCT_SUBTYPE_NAMES = re.compile(
    rf"you control (?P<count>{FIXED_COUNT_PATTERN}) or more (?P<subtype>.+?) with different names", re.I,
)
_EXACT_QUANTITY = re.compile(
    r"you have exactly (?P<count>one|thirteen|[1-9][0-9]*) (?P<resource>life|cards in your hand)", re.I,
)


def _current_win_condition(text, card_name):
    if text.casefold() in {"you control ten or more treasures", "you control 10 or more treasures"}:
        return treasure_count_win_condition()
    if match := _CREATURE_COUNT.fullmatch(text):
        return creature_count_win_condition("battlefield", fixed_number(match["count"]))
    if match := _ARTIFACT_COUNT.fullmatch(text):
        return artifact_count_win_condition(fixed_number(match["count"]))
    if match := _GRAVE_COUNT.fullmatch(text):
        return creature_count_win_condition("graveyard", fixed_number(match["count"]))
    if match := _DISTINCT_SUBTYPE_NAMES.fullmatch(text):
        count = fixed_number(match["count"])
        subtype = canonical_creature_subtype_surface(match["subtype"])
        if subtype is not None and 2 <= count <= 10:
            return distinct_subtype_names_win_condition(subtype, count)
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
    gate = explicit_capabilities_gate(
        upkeep_game_win_capabilities(condition),
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    residual_ids = ()
    if gate.blockers:
        residual_ids = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
                                        reason="The upkeep win requires its live intervening condition and outcome owner.",
                                        blockers=gate.blockers),)
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event="step.begin", lowerable=True, exact=not gate.blockers,
        template_id=UPKEEP_GAME_WIN_TEMPLATE, event_condition=upkeep_game_win_condition(condition),
        effects=(upkeep_game_win_effect(),),
        runtime_coverage=("intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE, *source_coverage),
        residual_ids=residual_ids, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure is not None else (),
        capability_profile=closure.profile if closure is not None else None,
        capability_fingerprint=closure.fingerprint if closure is not None else None,
    )
