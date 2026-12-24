"""Combat-damage self-sacrifice revealing the top creature card to battlefield, shuffling, and dealing Demon power damage."""

from __future__ import annotations

from collections.abc import Mapping
import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..sacrifice_prohibition_model import sacrifice_is_prohibited
from ..zone_trigger_events import ZoneTransitionKind
from .effect_shape_walkers import nested_effects
from .source_references import SourceReferenceSpec


OPERATION = "sacrifice"
FIELD = "sacrifice_reveal_creature_demon"
TEMPLATE = "combat-damage-sacrifice-reveal-creature-demon-damage-v1"
EVENT = "damage.dealt.self"
EVENT_CONDITION = {
    "all": [
        {"field": "combat", "op": "truthy", "value": True},
        {"field": "target_kind", "op": "eq", "value": "player"},
    ]
}
DEPENDENCIES = (
    "trigger.event.normalized_damage",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "library.select.reveal_until_controller",
    "library.select.battlefield_controller",
    "library.shuffle.fixed_controller",
    "damage.amount.positive",
    "damage.result.player_life",
)


def instruction() -> dict:
    return {"op": OPERATION, "card": "$source.zone_object", FIELD: 1}


def matches_clause(text: str, *, card_name: str) -> bool:
    normalized = " ".join(text.replace("’", "'").split())
    normalized = re.sub(r"^[A-Z][A-Za-z' ]{0,40} [—-] ", "", normalized)
    match = re.fullmatch(
        r"when (?P<source>.+?) deals combat damage to a player, sacrifice it\. if you do, "
        r"reveal cards from the top of your library until you reveal a creature card\. "
        r"put that card onto the battlefield, then shuffle the rest into your library\. "
        r"if that creature is a demon, it deals damage equal to its power to each opponent\.",
        normalized,
        re.IGNORECASE,
    )
    return (
        match is not None
        and (
            match.group("source").casefold() == "this creature"
            or SourceReferenceSpec(card_name).matches(match.group("source"))
        )
    )


def program_dependencies(program) -> tuple[str, ...]:
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or FrozenMap(program.event_condition or {}) != FrozenMap(EVENT_CONDITION)
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or len(program.effects) != 1
        or type(program.effects[0].get(FIELD)) is not int
        or thaw_value(FrozenMap(program.effects[0])) != instruction()
    ):
        raise ValueError("Sacrifice reveal creature Demon damage requires its exact combat damage trigger")
    return DEPENDENCIES


def apply_sacrifice_reveal_creature_demon(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from ..continuous_effect_state import ResolutionEffectSource
    from ..zone_transitions import ZoneTransitionOwner

    del operation
    clean = {k: v for k, v in effect.items() if k not in ("_runtime_source", "reason", "_replacement_selections")}
    try:
        if type(clean.get(FIELD)) is not int or thaw_value(FrozenMap(clean)) != instruction():
            raise ValueError("Sacrifice reveal creature Demon instruction is malformed")
        source_meta = ResolutionEffectSource.from_effect(effect)
        item = next((entry for entry in host.state.stack if entry.ref == source_meta.stack_ref), None)
        program = host.semantics.get(item.semantic_key) if item is not None else None
        if (
            item is None
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor
            or actor not in host.active_seats
            or item.context.get("currently_resolving") is not True
            or item.context.get("event") != "damage.dealt.self"
            or item.context.get("combat") is not True
            or item.context.get("target_kind") != "player"
            or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not program_dependencies(program)
            or not set(DEPENDENCIES).issubset(program.capability_dependencies)
        ):
            raise ValueError("Sacrifice reveal creature Demon lost its trusted resolving trigger")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    source = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    expected_identity = item.context.get("source_logical_object_id")
    if (
        source is None
        or source.zone != "battlefield"
        or source.phased_out
        or source.controller != actor
        or (expected_identity and source.logical_object_id != expected_identity)
        or sacrifice_is_prohibited(host.state, source)
    ):
        return None
    prior_identity = source.logical_object_id
    ZoneTransitionOwner(host).move_card(
        source.object_id, "graveyard", reason=reason or "Ruinous Ascension sacrifice",
        semantic_events=True, transition_kind=ZoneTransitionKind.SACRIFICE,
        replacement_selections=effect.get("_replacement_selections", ()),
    )
    after = host.state.cards.get(source.object_id)
    # CR 701.17a: sacrifice succeeded once the original permanent left the battlefield.
    if after is not None and after.zone == "battlefield" and after.logical_object_id == prior_identity:
        return None

    library = host.state.players[actor].zones["library"]
    found = None
    for object_id in reversed(list(library)):
        card = host.state.cards.get(object_id)
        if card is None:
            continue
        data = host._effective_card_data(card)
        types, _, _ = host._type_parts(str(data.get("type_line") or ""))
        if "creature" in types:
            found = card
            break
    if found is not None:
        ZoneTransitionOwner(host).move_card(
            found.object_id, "battlefield", controller=actor, putting_player=actor,
            reason=reason or "Ruinous Ascension creature entry", semantic_events=True,
        )
    host.shuffle_library(actor, reason=reason or "Ruinous Ascension shuffle", actor=actor)
    if found is None or found.zone != "battlefield" or found.phased_out:
        return None
    row = host._public_object_query_result(found, _maximum_layer=None)
    if "demon" in row.subtypes and type(row.effective_power) is int and row.effective_power > 0:
        host.apply_effect(
            {"op": "damage_each_opponent", "source": found.ref, "amount": row.effective_power},
            actor=actor,
        )
    return found.ref
