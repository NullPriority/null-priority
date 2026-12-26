"""Inspect trigger conditions and capture public facts before event matching."""

from collections.abc import Mapping, Sequence
from typing import Any

from .errors import GameRuleError


def condition_mentions_field(
    condition: Mapping[str, Any] | None,
    field: str,
) -> bool:
    if not isinstance(condition, Mapping):
        return False
    if condition.get("field") == field:
        return True
    for key in ("all", "any"):
        values = condition.get(key)
        if isinstance(values, Sequence) and not isinstance(values, (str, bytes)):
            if any(
                condition_mentions_field(value, field)
                for value in values
                if isinstance(value, Mapping)
            ):
                return True
    nested = condition.get("not")
    return isinstance(nested, Mapping) and condition_mentions_field(
        nested, field
    )


def public_action_trigger_context(host, source, program, event, context, discovery_context):
    """Keep the match facts separate from the context saved on the stack."""
    if event == "damage.dealt":
        if not condition_mentions_field(program.event_condition, "goaded_creature_hit_opponent"):
            return discovery_context, context
        from .semantic_runtime.combat_triggers_06_runtime import goaded_combat_hit

        if not goaded_combat_hit(host, source.controller, context):
            return None
        fact = {"goaded_creature_hit_opponent": True}
        return {**discovery_context, **fact}, {**context, **fact}

    from .rules.linked_play_damage import play_trigger_context

    return play_trigger_context(host, source, program, event, context, discovery_context)


def match_trigger_source(
    host, program, source, event, context, *, self_event: bool, departure_events: frozenset[str],
) -> bool | None:
    """Return a source-specific decision, or None to continue normal condition evaluation."""
    if program.active_zone == "exile" and event in {"spell.cast", "card.enter_graveyard"}:
        from .rules.suspended_time_triggers import COVERAGE as SUSPENDED_TIME, observes

        if SUSPENDED_TIME in program.coverage:
            return observes(host, source, program, event, context)
    provenance = getattr(program, "provenance", None)
    linked_paragraph = provenance.get("linked_static_paragraph") if isinstance(provenance, Mapping) else None
    if linked_paragraph is not None:
        authorizing_paragraph = context.get("authorizing_paragraph")
        if (
            type(linked_paragraph) is not str
            or not linked_paragraph.strip()
            or type(authorizing_paragraph) is not str
            or authorizing_paragraph != linked_paragraph
        ):
            return False
    from .rules.event_subscriptions import GRAVEYARD_DEPARTURE_LOOKBACK_EVENT
    if event == GRAVEYARD_DEPARTURE_LOOKBACK_EVENT and context.get("to") == "stack":
        from .rules.grouped_graveyard_departure import COVERAGE, DEPARTURE_DRAW_COVERAGE
        from .rules.modal_selection import uses_distinct_turn_graveyard_modes

        if (not {COVERAGE, DEPARTURE_DRAW_COVERAGE}.intersection(program.coverage)
                and not uses_distinct_turn_graveyard_modes(program.target_schema)):
            return False
    if self_event and event == "permanent.enter" and (
        "combat.attack.reselect_recipient" in program.capability_dependencies
        or "combat.attack.reselect_batch_recipients" in program.capability_dependencies
    ):
        if host.state.step != "declare_attackers":
            return False
    if self_event and str(context.get("card") or "") != source.ref:
        return False
    trigger_controller = source.controller
    if self_event and context.get("previous_controller") is not None and event in departure_events:
        trigger_controller = str(context["previous_controller"])
    if trigger_controller not in host.active_seats:
        return False
    from .rules.eminence_event_sources import CAPABILITY as DUAL_ZONE_EVENT, matches_occurrence

    if DUAL_ZONE_EVENT in getattr(program, "capability_dependencies", ()):
        try:
            if not matches_occurrence(host, source, program, context):
                return False
        except (ValueError, KeyError, TypeError) as exc:
            raise GameRuleError(str(exc)) from exc
    if "historic-entry-other-controlled-minimum-mana-value" in getattr(program, "coverage", ()):
        from .rules.historic_entry import matches_historic_entry
        return matches_historic_entry(host, source, event, context)
    if event == "damage.dealt" and self_event:
        from .rules.combat_return_search import FIELD, qualifies
        if any(FIELD in effect for effect in getattr(program, "effects", ())) and not qualifies(host, context, trigger_controller):
            return False
    return None
