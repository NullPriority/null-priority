"""Boonweaver Giant: ETB optional search graveyard, hand, and/or library for an Aura card attached to source."""

from __future__ import annotations

from collections.abc import Mapping
import re

from ..errors import GameRuleError
from .effect_shape_walkers import nested_effects
from .rdup_2_common import (
    clean_effect,
    normalize_clause,
    shuffle_and_clear_knowledge,
    validate_resolving_trigger,
    validate_trigger_program,
)


OPERATION = "boonweaver_search_aura_attach"
APPLY_FIELD = "boonweaver_apply_aura_attach"
TEMPLATE = "etb-search-gy-hand-library-aura-attach-v1"
EVENT = "permanent.enter"
EVENT_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}
SEARCH_ZONES = ("graveyard", "hand", "library")
DEPENDENCIES = (
    "attachment.aura.simple_object",
    "effect.choice.optional_fixed",
    "library.select.battlefield_controller",
    "library.select.fixed_controller",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)


def instruction(player: str = "$controller") -> dict:
    return {"op": OPERATION, "schema_version": 1, "player": player}


def matches_clause(text: str) -> bool:
    normalized = normalize_clause(text)
    return re.fullmatch(
        r"when this creature enters, you may search your graveyard, hand, and/or library "
        r"for an aura card and put it onto the battlefield attached to this creature\. "
        r"if you search your library this way, shuffle\.",
        normalized,
        re.IGNORECASE,
    ) is not None


def program_dependencies(program) -> tuple[str, ...]:
    if not any(
        effect.get("op") == OPERATION or APPLY_FIELD in effect
        for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    return validate_trigger_program(
        program,
        event=EVENT,
        event_condition=EVENT_CONDITION,
        expected_effects=(instruction(),),
        dependencies=DEPENDENCIES,
        error="Boonweaver Giant requires its exact ETB Aura search trigger",
        check_schema_version_index=0,
    )


def apply_aura_attach(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from ..zone_transitions import ZoneTransitionOwner

    del operation
    clean = clean_effect(effect)
    if (
        set(clean) != {"op", APPLY_FIELD, "player", "card", "origin", "logical_object_id", "shuffle_library"}
        or clean.get("op") != "move"
        or type(clean.get(APPLY_FIELD)) is not int
        or clean.get("player") != actor
        or type(clean.get("shuffle_library")) is not bool
        or (clean.get("card") is not None and (type(clean["card"]) is not str or not clean["card"]))
        or (clean.get("origin") is not None and clean["origin"] not in SEARCH_ZONES)
        or (clean.get("logical_object_id") is not None and (type(clean["logical_object_id"]) is not str or not clean["logical_object_id"]))
    ):
        raise GameRuleError("Boonweaver Giant Aura move instruction is malformed")
    try:
        item = validate_resolving_trigger(
            host,
            effect,
            actor=actor,
            event=EVENT,
            program_dependencies=program_dependencies,
            dependencies=DEPENDENCIES,
            error="Boonweaver Giant lost its trusted resolving ETB trigger",
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    owner_transitions = ZoneTransitionOwner(host)
    attached_ref = None
    chosen_ref = clean["card"]
    origin = clean["origin"]
    expected_identity = clean["logical_object_id"]

    if chosen_ref is not None and origin is not None and expected_identity is not None:
        source = host.state.cards.get(item.source_object_id) if item.source_object_id else None
        source_valid = (
            source is not None
            and source.zone == "battlefield"
            and not source.phased_out
            and (
                item.context.get("source_logical_object_id") is None
                or source.logical_object_id == item.context.get("source_logical_object_id")
            )
        )
        chosen = next(
            (
                card for card in host.state.cards.values()
                if card.ref == chosen_ref
                and card.owner == actor
                and card.zone == origin
                and card.logical_object_id == expected_identity
            ),
            None,
        )
        if chosen is not None and source_valid:
            data = host._effective_card_data(chosen)
            types, subtypes, _supertypes = host._type_parts(str(data.get("type_line") or ""))
            if "aura" in subtypes and "enchantment" in types:
                owner_transitions.move_card(
                    chosen.object_id,
                    "battlefield",
                    controller=actor,
                    putting_player=actor,
                    aura_target_ref=source.ref,
                    reason=reason or "Boonweaver Giant Aura entry",
                    semantic_events=True,
                )
                after = host.state.cards.get(chosen.object_id)
                if after is not None and after.zone == "battlefield":
                    attached_ref = after.ref

    if clean["shuffle_library"]:
        library = host.state.players[actor].zones["library"]
        if library:
            shuffle_and_clear_knowledge(
                owner_transitions,
                host.state.cards,
                library,
                f"{item.ref}|boonweaver-shuffle|{host.state.event_sequence}",
            )
    return attached_ref
