"""Industrial Advancement: end-step optional sacrifice -> look at top X -> put a creature onto battlefield."""

from __future__ import annotations

from collections.abc import Mapping
import re

from ..errors import GameRuleError
from ..public_quantity_reductions import public_mana_value
from ..sacrifice_prohibition_model import sacrifice_is_prohibited
from ..zone_trigger_events import ZoneTransitionKind
from .effect_shape_walkers import nested_effects
from .rdup_2_common import (
    clean_effect,
    move_rest_to_library_bottom,
    normalize_clause,
    validate_resolving_trigger,
    validate_trigger_program,
)


OPERATION = "choose_creature_sacrifice_look_top_x"
SELECT_OPERATION = "choose_looked_creature_to_battlefield"
SACRIFICE_FIELD = "industrial_advancement_sacrifice_mv"
APPLY_FIELD = "industrial_advancement_apply"
CONTEXT_KEY = "_industrial_advancement_sacrificed_mv"
TEMPLATE = "end-step-optional-sacrifice-look-top-x-creature-v1"
EVENT = "step.begin"
EVENT_CONDITION = {
    "all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "end_step"},
    ]
}
DEPENDENCIES = (
    "effect.choice.optional_fixed",
    "zone.change.destination_replacement",
    "library.select.battlefield_controller",
    "library.select.fixed_controller",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def instruction(player: str = "$controller") -> dict:
    return {"op": OPERATION, "schema_version": 1, "player": player}


def matches_clause(text: str) -> bool:
    normalized = normalize_clause(text)
    return re.fullmatch(
        r"at the beginning of your end step, you may sacrifice a creature\. if you do, "
        r"look at the top x cards of your library, where x is that creature's mana value\. "
        r"you may put a creature card from among them onto the battlefield\. "
        r"put the rest on the bottom of your library in a random order\.",
        normalized,
        re.IGNORECASE,
    ) is not None


def program_dependencies(program) -> tuple[str, ...]:
    if not any(
        effect.get("op") in {OPERATION, SELECT_OPERATION}
        or SACRIFICE_FIELD in effect
        or APPLY_FIELD in effect
        for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    return validate_trigger_program(
        program,
        event=EVENT,
        event_condition=EVENT_CONDITION,
        expected_effects=(instruction(),),
        dependencies=DEPENDENCIES,
        error="Industrial Advancement requires its exact own end-step trigger",
        check_schema_version_index=0,
    )


def _validate_resolving_trigger(host, effect: Mapping, *, actor: str):
    return validate_resolving_trigger(
        host,
        effect,
        actor=actor,
        event=EVENT,
        step="end_step",
        program_dependencies=program_dependencies,
        dependencies=DEPENDENCIES,
        error="Industrial Advancement lost its trusted resolving end-step trigger",
    )


def apply_sacrifice(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from ..zone_transitions import ZoneTransitionOwner

    del operation
    clean = clean_effect(effect)
    if (
        set(clean) != {"op", "card", SACRIFICE_FIELD}
        or clean.get("op") != "sacrifice"
        or type(clean.get("card")) is not str
        or not clean["card"]
        or type(clean.get(SACRIFICE_FIELD)) is not int
        or clean[SACRIFICE_FIELD] < 0
    ):
        raise GameRuleError("Industrial Advancement sacrifice instruction is malformed")
    try:
        item = _validate_resolving_trigger(host, effect, actor=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    item.context[CONTEXT_KEY] = None
    target = host._resolve_object(actor, clean["card"], zones={"battlefield"})
    if (
        target.phased_out
        or target.controller != actor
        or "creature" not in host._type_parts(str(host._effective_card_data(target).get("type_line") or ""))[0]
        or sacrifice_is_prohibited(host.state, target)
    ):
        return None
    sacrificed_data = host._effective_card_data(target)
    sacrificed_mv = public_mana_value(sacrificed_data)
    prior_identity = target.logical_object_id
    owner_transitions = ZoneTransitionOwner(host)
    owner_transitions.move_card(
        target.object_id, "graveyard", reason=reason or "Industrial Advancement sacrifice",
        semantic_events=True, transition_kind=ZoneTransitionKind.SACRIFICE,
        replacement_selections=effect.get("_replacement_selections", ()),
    )
    after = host.state.cards.get(target.object_id)
    # CR 701.17a: sacrifice succeeded once the original permanent left the battlefield.
    if after is not None and after.zone == "battlefield" and after.logical_object_id == prior_identity:
        return None
    item.context[CONTEXT_KEY] = sacrificed_mv
    return sacrificed_mv


def apply_select(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from ..zone_transitions import ZoneTransitionOwner

    del operation
    clean = clean_effect(effect)
    if (
        set(clean) != {"op", APPLY_FIELD, "player", "card", "looked"}
        or clean.get("op") != "move"
        or type(clean.get(APPLY_FIELD)) is not int
        or clean.get("player") != actor
        or (clean.get("card") is not None and (type(clean["card"]) is not str or not clean["card"]))
        or not isinstance(clean.get("looked"), (list, tuple))
        or any(
            not isinstance(row, (list, tuple)) or len(row) != 2
            or any(type(v) is not str or not v for v in row)
            for row in clean["looked"]
        )
    ):
        raise GameRuleError("Industrial Advancement selection instruction is malformed")
    try:
        item = _validate_resolving_trigger(host, effect, actor=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    item.context.pop(CONTEXT_KEY, None)
    library = host.state.players[actor].zones["library"]
    looked_entries = [(oid, lid) for oid, lid in clean["looked"]]
    chosen_ref = clean["card"]
    entered_ref = None
    owner_transitions = ZoneTransitionOwner(host)

    if chosen_ref is not None:
        chosen = next(
            (
                card for card in host.state.cards.values()
                if card.ref == chosen_ref and card.zone == "library" and card.owner == actor
            ),
            None,
        )
        expected_ids = {oid: lid for oid, lid in looked_entries}
        if (
            chosen is not None
            and chosen.object_id in expected_ids
            and chosen.logical_object_id == expected_ids[chosen.object_id]
        ):
            data = host._effective_card_data(chosen)
            types, _subtypes, _supertypes = host._type_parts(str(data.get("type_line") or ""))
            if "creature" in types:
                owner_transitions.move_card(
                    chosen.object_id, "battlefield", controller=actor, putting_player=actor,
                    reason=reason or "Industrial Advancement creature entry", semantic_events=True,
                )
                entered_ref = chosen.ref

    expected_set = {oid for oid, _lid in looked_entries}
    rest = [
        oid for oid, lid in looked_entries
        if oid in library
        and oid in expected_set
        and host.state.cards.get(oid) is not None
        and host.state.cards[oid].logical_object_id == lid
    ]
    if rest:
        move_rest_to_library_bottom(
            owner_transitions,
            host.state.cards,
            library,
            rest,
            f"{item.ref}|industrial-advancement-bottom|{host.state.event_sequence}",
        )
    return entered_ref
