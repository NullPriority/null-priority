"""End-step optional sacrifice of another creature revealing a lesser-MV nonlegendary creature to battlefield."""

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


OPERATION = "choose_other_creature_sacrifice_reveal_lesser"
REVEAL_FIELD = "kethek_sacrifice_reveal_lesser_mv"
TEMPLATE = "end-step-optional-sacrifice-reveal-lesser-nonlegendary-v1"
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
    "library.select.reveal_until_controller",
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
        r"at the beginning of your end step, you may sacrifice another creature\. if you do, "
        r"reveal cards from the top of your library until you reveal a nonlegendary creature card with lesser mana value, "
        r"put it onto the battlefield, then put the rest on the bottom of your library in a random order\.",
        normalized,
        re.IGNORECASE,
    ) is not None


def program_dependencies(program) -> tuple[str, ...]:
    if not any(
        effect.get("op") == OPERATION or REVEAL_FIELD in effect
        for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    return validate_trigger_program(
        program,
        event=EVENT,
        event_condition=EVENT_CONDITION,
        expected_effects=(instruction(),),
        dependencies=DEPENDENCIES,
        error="End-step sacrifice reveal lesser requires its exact own end-step trigger",
        check_schema_version_index=0,
    )


def apply_sacrifice_reveal_lesser(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from ..zone_transitions import ZoneTransitionOwner

    del operation
    clean = clean_effect(effect)
    if (
        set(clean) != {"op", "card", REVEAL_FIELD}
        or clean.get("op") != "sacrifice"
        or type(clean.get("card")) is not str
        or not clean["card"]
        or type(clean.get(REVEAL_FIELD)) is not int
        or clean[REVEAL_FIELD] < 0
    ):
        raise GameRuleError("Sacrifice reveal lesser instruction is malformed")
    try:
        item = validate_resolving_trigger(
            host,
            effect,
            actor=actor,
            event=EVENT,
            step="end_step",
            program_dependencies=program_dependencies,
            dependencies=DEPENDENCIES,
            error="Sacrifice reveal lesser lost its trusted resolving end-step trigger",
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    target = host._resolve_object(actor, clean["card"], zones={"battlefield"})
    if (
        target.phased_out
        or target.controller != actor
        or target.object_id == item.source_object_id
        or sacrifice_is_prohibited(host.state, target)
    ):
        return None
    sacrificed_data = host._effective_card_data(target)
    sacrificed_mv = public_mana_value(sacrificed_data)
    prior_identity = target.logical_object_id
    owner_transitions = ZoneTransitionOwner(host)
    owner_transitions.move_card(
        target.object_id, "graveyard", reason=reason or "Kethek sacrifice",
        semantic_events=True, transition_kind=ZoneTransitionKind.SACRIFICE,
        replacement_selections=effect.get("_replacement_selections", ()),
    )
    after = host.state.cards.get(target.object_id)
    # CR 701.17a: sacrifice succeeded once the original permanent left the battlefield.
    if after is not None and after.zone == "battlefield" and after.logical_object_id == prior_identity:
        return None

    library = host.state.players[actor].zones["library"]
    revealed: list[str] = []
    found = None
    for object_id in reversed(list(library)):
        card = host.state.cards.get(object_id)
        if card is None:
            continue
        data = host._effective_card_data(card)
        types, _subtypes, supertypes = host._type_parts(str(data.get("type_line") or ""))
        if "creature" in types and "legendary" not in supertypes and public_mana_value(data) < sacrificed_mv:
            found = card
            break
        revealed.append(object_id)
    if found is not None:
        owner_transitions.move_card(
            found.object_id, "battlefield", controller=actor, putting_player=actor,
            reason=reason or "Kethek creature entry", semantic_events=True,
        )
    if revealed:
        rest = [oid for oid in revealed if oid in library]
        move_rest_to_library_bottom(
            owner_transitions,
            host.state.cards,
            library,
            rest,
            f"{item.ref}|kethek-bottom|{host.state.event_sequence}",
        )
    return found.ref if found is not None else None
