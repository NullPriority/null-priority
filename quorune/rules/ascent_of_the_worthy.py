"""Ascent of the Worthy Saga chapters: controlled-creature redirection and flying Angel Warrior reanimation."""

from __future__ import annotations

from collections.abc import Mapping

from ..continuous_effect_state import ResolutionEffectSource
from ..damage_modifier_state import DamageModifierDuration, DamageSubject
from ..effect_contracts import REANIMATE_OPERATION
from ..entry_counter_model import EffectEntryCounter
from ..entry_results import EntryCharacteristicAddition
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..zone_transitions import ZoneTransitionOwner

CREATURE_REDIRECTION_NEXT_TURN_CAPABILITY = "damage.redirection.controlled_creatures_until_next_turn"
REANIMATE_FLYING_ANGEL_WARRIOR_CAPABILITY = "zone.reanimate.entry_flying_angel_warrior"

CONTROLLED_CREATURES_REDIRECTION_SCOPE = "controlled_creatures"
REDIRECTION_OP = "choose_creature_damage_redirection_next_turn"
REDIRECTION_CREATE_FIELD = "ascent_creature_redirection_v1"
REDIRECTION_TEMPLATE = "saga-choose-creature-damage-redirection-next-turn-v1"
REDIRECTION_TEXT = (
    "choose a creature you control. until your next turn, all damage that would be dealt "
    "to creatures you control is dealt to that creature instead."
)

REANIMATE_FIELD = "reanimation_flying_angel_warrior"
REANIMATE_VERSION = 121
REANIMATE_TEMPLATE = "saga-reanimate-flying-angel-warrior-v1"
REANIMATE_TEXT = (
    "return target creature card from your graveyard to the battlefield with a flying counter on it. "
    "that creature is an angel warrior in addition to its other types."
)
REANIMATE_TARGET = {
    "zones": ["graveyard"],
    "categories": ["card"],
    "types_any": ["creature"],
    "owner_relation": "you",
    "count": 1,
}

REDIRECTION_DEPENDENCIES = (CREATURE_REDIRECTION_NEXT_TURN_CAPABILITY,)
REANIMATE_DEPENDENCIES = (
    REANIMATE_FLYING_ANGEL_WARRIOR_CAPABILITY,
    "zone.reanimate.fixed_target",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
    "counter.producer.effect_entry",
    "counter.characteristic.keyword",
    "combat.block.flying",
)
_RUNTIME_FIELDS = frozenset({"_runtime_source", "_replacement_selections", "reason"})


def redirection_effect() -> dict:
    return {"op": REDIRECTION_OP, "schema_version": 1}


def redirection_create_effect(row) -> dict:
    return {
        "op": "create_damage_redirection",
        REDIRECTION_CREATE_FIELD: 1,
        "source": "$source",
        "destination": row.ref,
        "destination_object_id": row.object_id,
        "destination_logical_object_id": row.logical_object_id,
        "destination_owner": row.owner,
        "duration": DamageModifierDuration.UNTIL_CONTROLLER_NEXT_TURN.value,
        "consume_on_application": False,
    }


def reanimate_effect(*, card: str = "$target.0", controller: str = "$controller") -> dict:
    return {
        "op": REANIMATE_OPERATION,
        "card": card,
        "controller": controller,
        "tapped": False,
        "schema_version": REANIMATE_VERSION,
        REANIMATE_FIELD: 1,
    }


def uses_creature_redirection_next_turn(effect: object) -> bool:
    return isinstance(effect, Mapping) and (
        effect.get("op") == REDIRECTION_OP or REDIRECTION_CREATE_FIELD in effect
    )


def uses_flying_angel_warrior_reanimation(effect: object) -> bool:
    return isinstance(effect, Mapping) and effect.get("op") == REANIMATE_OPERATION and (
        REANIMATE_FIELD in effect or effect.get("schema_version") == REANIMATE_VERSION
    )


def ascent_chapter_template(chapters: tuple[int, ...], body: str):
    normalized = " ".join(body.replace("\u2019", "'").casefold().split())
    if chapters == (1, 2) and normalized == REDIRECTION_TEXT:
        return (REDIRECTION_TEMPLATE, (redirection_effect(),), None, ()), REDIRECTION_DEPENDENCIES
    if chapters == (3,) and normalized == REANIMATE_TEXT:
        return (
            REANIMATE_TEMPLATE,
            (reanimate_effect(),),
            REANIMATE_TARGET,
            (),
        ), REANIMATE_DEPENDENCIES
    return None


def ascent_runtime_dependencies(program) -> tuple[str, ...]:
    has_redir = any(uses_creature_redirection_next_turn(e) for e in program.effects)
    has_reanim = any(uses_flying_angel_warrior_reanimation(e) for e in program.effects)
    if not has_redir and not has_reanim:
        return ()
    if has_redir and has_reanim:
        raise ValueError("Ascent of the Worthy chapters must be separate abilities")
    if has_redir:
        if (
            program.event not in {"saga.chapter.1", "saga.chapter.2"}
            or program.active_zone != "battlefield"
            or program.target_schema is not None
            or program.cost_schema is not None
            or program.handlers
            or len(program.effects) != 1
            or thaw_value(program.effects[0]) != redirection_effect()
        ):
            raise ValueError("Creature damage redirection requires a Saga chapter I or II trigger")
        return (*REDIRECTION_DEPENDENCIES, "trigger.placement.apnap")
    if (
        program.event != "saga.chapter.3"
        or program.active_zone != "battlefield"
        or thaw_value(program.target_schema) != REANIMATE_TARGET
        or program.cost_schema is not None
        or program.handlers
        or len(program.effects) != 1
        or thaw_value(program.effects[0]) != reanimate_effect()
    ):
        raise ValueError("Flying Angel Warrior reanimation requires a Saga chapter III trigger")
    return (*REANIMATE_DEPENDENCIES, "trigger.placement.apnap")


def ascent_redirection_subjects(host, effect: Mapping, *, actor: str):
    expected = {
        "op", REDIRECTION_CREATE_FIELD, "source", "destination",
        "destination_object_id", "destination_logical_object_id", "destination_owner",
        "duration", "consume_on_application",
    }
    if (
        set(effect) - _RUNTIME_FIELDS != expected
        or effect.get(REDIRECTION_CREATE_FIELD) != 1
        or effect.get("duration") != DamageModifierDuration.UNTIL_CONTROLLER_NEXT_TURN.value
        or effect.get("consume_on_application") is not False
        or actor not in host.active_seats
    ):
        raise GameRuleError("Creature damage redirection payload is malformed")
    card = host.state.cards.get(effect["destination_object_id"])
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.ref != effect["destination"]
        or card.logical_object_id != effect["destination_logical_object_id"]
    ):
        return None
    source = ResolutionEffectSource.from_effect(effect)
    return (
        DamageSubject(actor, "any", actor),
        DamageSubject(
            ref=card.ref,
            kind="permanent",
            controller=card.controller,
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            owner=card.owner,
        ),
        source,
    )


def apply_reanimate_flying_angel_warrior(host, effect: Mapping, *, actor: str, reason: str):
    try:
        descriptor = {key: value for key, value in effect.items() if key not in _RUNTIME_FIELDS}
        expected = reanimate_effect(card=effect.get("card"), controller=actor)
        if thaw_value(descriptor) != expected or type(effect.get("card")) is not str:
            raise ValueError("Flying Angel Warrior reanimation payload mismatch")
        source = ResolutionEffectSource.from_effect(effect)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    item = host.state.stack[-1] if host.state.stack else None
    if (
        item is None
        or item.ref != source.stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
        or item.context.get("targets_revalidated") is not True
        or tuple(item.targets) != (effect["card"],)
    ):
        raise GameRuleError("Flying Angel Warrior reanimation lost its original target")
    card = host._resolve_object(actor, effect["card"], zones={"graveyard"})
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    if "creature" not in types or not card.is_card_object or card.owner != actor:
        raise GameRuleError("Target must be a creature card in your graveyard")
    addition = EntryCharacteristicAddition(
        source, colors=(), creature_subtypes=("angel", "warrior"), prospective=True,
    )
    counter = EffectEntryCounter(
        counter_name="flying",
        amount=1,
        placing_player=actor,
        source_ref=source.stack_ref,
        rule_id="ascent_of_the_worthy.iii",
    )
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        [(card.object_id, "battlefield")],
        reason=reason,
        destination_controllers={card.object_id: actor},
        putting_players={card.object_id: actor},
        entry_characteristic_additions={card.object_id: addition},
        effect_entry_counters={card.object_id: (counter,)},
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    return next((entrant for entrant in moved if entrant.zone == "battlefield"), None)
