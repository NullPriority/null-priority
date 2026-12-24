"""Grouped controlled damage occurrences from the final committed batch."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..creature_subtypes import canonical_creature_subtype
from ..hand_entry_queries import DAMAGE_PERMANENT_HAND_KIND, damage_permanent_hand_query
from ..replacement.immutable import FrozenMap, thaw_value
from .token_creation_capability_shapes import fixed_token_creation_node_capabilities
from . import combat_opponent_count_draw_discard


EVENT = "damage.dealt.controlled_subtype_opponents"
CAPABILITY = "trigger.event.controlled_subtype_damaged_opponents"
MECHANIC = "controlled-subtype-opponents-damage-batch"
TEMPLATE = "controlled-subtype-opponents-damage-batch-v1"
VARIANT = "controlled-subtype-opponents-damage-treasure"
AMOUNT_REFERENCE = "$context.amount"
COMBAT_EVENT = "damage.dealt.controlled_subtype_combat_player"
COMBAT_CAPABILITY = "trigger.event.controlled_subtype_combat_damage_player"
COMBAT_MECHANIC = "controlled-subtype-combat-player-damage-batch"
COMBAT_TEMPLATE = "controlled-subtype-combat-player-damage-v1"
COMBAT_VARIANT = "controlled-subtype-combat-player-permanent-from-hand"
DAMAGED_PLAYER_DESTROY_CAPABILITY = "trigger.event.controlled_cat_combat_player_destroy"
DAMAGED_PLAYER_DESTROY_MECHANIC = "controlled-cat-combat-player-destroy"
DAMAGED_PLAYER_DESTROY_TEMPLATE = "controlled-cat-combat-player-destroy-v1"
DAMAGED_PLAYER_DESTROY_VARIANT = "controlled-cat-combat-player-destroy"
FLYING_EVENT = "damage.dealt.controlled_flying_combat_player"
FLYING_CAPABILITY = "trigger.event.controlled_flying_combat_damage_player_draw"
FLYING_MECHANIC = "controlled-flying-combat-player-damage-draw"
FLYING_TEMPLATE = "controlled-flying-combat-player-draw-v1"
FLYING_VARIANT = "controlled-flying-combat-player-draw"
TRAMPLE_EVENT = "damage.dealt.controlled_trample_combat_player"
TRAMPLE_CAPABILITY = "trigger.event.controlled_trample_combat_damage_player_total"
TRAMPLE_MECHANIC = "controlled-trample-combat-player-damage-total"
TRAMPLE_TEMPLATE = "controlled-trample-combat-player-token-v1"
TRAMPLE_VARIANT = "controlled-trample-combat-player-dinosaur-beast"
TRAMPLE_BODY = (
    "create an X/X green Dinosaur Beast creature token with trample, "
    "where X is the amount of damage those creatures dealt to that player."
)


def controlled_combat_player_condition():
    return {"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
    ]}


def flying_damage_draw_effect():
    return {"op": "draw", "player": "$controller", "count": 1, "private": True}


def trample_damage_token_effect(amount=AMOUNT_REFERENCE):
    return {
        "op": "create_token", "controller": "$controller", "name": "Dinosaur Beast Token", "quantity": 1,
        "characteristics": {
            "type_line": "Token Creature — Dinosaur Beast", "literal_token_name_version": 1,
            "colors": ["G"], "power": amount, "toughness": amount, "keywords": ["Trample"],
        },
    }


def combat_subtype_hand_entry_effect():
    return {"op": "put_card_from_hand", "player": "$controller",
            "query": damage_permanent_hand_query(), "tapped": False}


def damaged_player_destroy_result():
    return (
        {"op": "destroy_targets", "cards": "$targets", "maximum_targets": 1},
        {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["artifact", "enchantment"],
         "up_to": 1, "controller_seat": "$context.target"},
    )


def controlled_subtype_damage_condition(subtype):
    return {"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "source_subtypes", "op": "contains_any", "value": [subtype]},
    ]}


def controlled_subtype_combat_damage_condition(subtype):
    return {"all": [
        *controlled_subtype_damage_condition(subtype)["all"],
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
    ]}


def opposing_subtype_combat_condition(subtype):
    base = controlled_subtype_combat_damage_condition(subtype)
    return {"all": [*base["all"], {"field": "target_is_opponent", "op": "eq", "value": True}]}


def _condition_subtype(condition, *, combat=False):
    condition = thaw_value(condition)
    try:
        subtype = condition["all"][1]["value"][0]
    except (TypeError, ValueError, KeyError, IndexError) as exc:
        raise ValueError("Grouped damage requires its exact controller and subtype") from exc
    expected = controlled_subtype_combat_damage_condition if combat else controlled_subtype_damage_condition
    if combat and condition == opposing_subtype_combat_condition(subtype):
        expected = opposing_subtype_combat_condition
    if (type(subtype) is not str or canonical_creature_subtype(subtype) != subtype
            or condition != expected(subtype)):
        raise ValueError("Grouped damage requires its exact controller and subtype")
    return subtype


def controlled_subtype_damage_node_capabilities(*, effects, target_schema, mechanics):
    if combat_opponent_count_draw_discard.MECHANIC in mechanics:
        return combat_opponent_count_draw_discard.node_dependencies(effects, target_schema, mechanics)
    if DAMAGED_PLAYER_DESTROY_MECHANIC in mechanics:
        from ..compiler.fixed_homogeneous_target_sets import FIXED_HOMOGENEOUS_TARGET_SET_CAPABILITY

        effect, targets = damaged_player_destroy_result()
        if (COMBAT_MECHANIC not in mechanics or len(effects) != 1
                or not isinstance(target_schema, Mapping)
                or FrozenMap(target_schema) != FrozenMap(targets)
                or type(target_schema.get("up_to")) is not int
                or FrozenMap(effects[0]) != FrozenMap(effect)
                or type(effects[0].get("maximum_targets")) is not int):
            return ()
        return (DAMAGED_PLAYER_DESTROY_CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event",
                "trigger.placement.apnap", "target.revalidate_resolution", "permanent.destroy.effect",
                FIXED_HOMOGENEOUS_TARGET_SET_CAPABILITY)
    if FLYING_MECHANIC in mechanics:
        if (target_schema is not None or thaw_value(effects) != [flying_damage_draw_effect()]
                or type(effects[0].get("count")) is not int or effects[0].get("private") is not True):
            return ()
        return (FLYING_CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event",
                "trigger.placement.apnap", "zone.draw.library_to_hand")
    if TRAMPLE_MECHANIC in mechanics:
        if target_schema is not None or thaw_value(effects) != [trample_damage_token_effect()]:
            return ()
        token = fixed_token_creation_node_capabilities(
            effects=(trample_damage_token_effect("1"),), target_schema=None,
            mechanic_ids={"cr-111-tokens", "trample"},
        )
        if not token:
            return ()
        return (TRAMPLE_CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event",
                "trigger.placement.apnap", "combat.damage.assignment.trample", *token)
    if COMBAT_MECHANIC in mechanics:
        if (target_schema is not None or len(effects) != 1
                or thaw_value(effects[0]) != combat_subtype_hand_entry_effect()
                or effects[0].get("tapped") is not False
                or type(effects[0]["query"]["schema_version"]) is not int):
            return ()
        return (COMBAT_CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event",
                "trigger.placement.apnap", "zone.move.fixed_private_hand_choice",
                "zone.change.destination_replacement", "attachment.aura.typed_restriction")
    if MECHANIC not in mechanics:
        return None
    if target_schema is not None or len(effects) != 1 or not isinstance(effects[0], Mapping):
        return ()
    effect = effects[0]
    if (effect.get("op") != "create_token" or effect.get("name") != "Treasure Token"
            or effect.get("controller") != "$controller" or effect.get("quantity") != AMOUNT_REFERENCE):
        return ()
    token = fixed_token_creation_node_capabilities(
        effects=({**thaw_value(effect), "quantity": 1},), target_schema=None,
        mechanic_ids={"cr-111-tokens"},
    )
    if not token:
        return ()
    return (CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event",
            "trigger.placement.apnap", *token)


def controlled_subtype_damage_runtime_dependencies(program):
    if (program.event == combat_opponent_count_draw_discard.EVENT
            or combat_opponent_count_draw_discard.MECHANIC in program.coverage
            or any(combat_opponent_count_draw_discard.uses_result(effect) for effect in program.effects)):
        return combat_opponent_count_draw_discard.runtime_dependencies(program)
    if damaged := damaged_player_destroy_program_dependencies(program):
        return damaged
    if program.event == FLYING_EVENT or FLYING_MECHANIC in program.coverage:
        required = controlled_subtype_damage_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        )
        if (not required or (program.event, program.active_zone) != (FLYING_EVENT, "battlefield")
                or FLYING_MECHANIC not in program.coverage
                or thaw_value(program.event_condition) != controlled_combat_player_condition()
                or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
            raise ValueError("Grouped flying damage requires its closed one-card draw")
        return required
    if program.event == TRAMPLE_EVENT or TRAMPLE_MECHANIC in program.coverage:
        return _controlled_trample_damage_dependencies(program)
    if program.event == COMBAT_EVENT or COMBAT_MECHANIC in program.coverage or any(
        isinstance(effect.get("query"), Mapping) and effect["query"].get("kind") == DAMAGE_PERMANENT_HAND_KIND
        for effect in program.effects
    ):
        event = COMBAT_EVENT
    elif program.event == EVENT or MECHANIC in program.coverage:
        event = EVENT
    else:
        return None
    required = controlled_subtype_damage_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != (event, "battlefield")
            or (COMBAT_MECHANIC in program.coverage) != (event == COMBAT_EVENT)
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("Grouped damage requires its complete battlefield trigger")
    _condition_subtype(program.event_condition, combat=event == COMBAT_EVENT)
    return required


def damaged_player_destroy_program_dependencies(program):
    from .p2_b39 import DRAGON_MODES_CAPABILITY, dragon_mode_dependencies, uses_dragon_combat_modes

    if (DRAGON_MODES_CAPABILITY in getattr(program, "capability_dependencies", ())
            or uses_dragon_combat_modes(getattr(program, "target_schema", None))):
        return dragon_mode_dependencies(program)
    if (DAMAGED_PLAYER_DESTROY_CAPABILITY not in getattr(program, "capability_dependencies", ())
            and DAMAGED_PLAYER_DESTROY_MECHANIC not in program.coverage
            and not (program.event == COMBAT_EVENT and program.target_schema is not None)):
        return ()
    required = controlled_subtype_damage_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != (COMBAT_EVENT, "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(controlled_subtype_combat_damage_condition("cat"))
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("Grouped Cat damage requires its original damaged player's optional artifact or enchantment")
    return required


def _controlled_trample_damage_dependencies(program):
    required = controlled_subtype_damage_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != (TRAMPLE_EVENT, "battlefield")
            or TRAMPLE_MECHANIC not in program.coverage
            or thaw_value(program.event_condition) != controlled_combat_player_condition()
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("A trample damage total requires its complete grouped combat-player token result")
    return required


def is_closed_controlled_subtype_damage_program(program):
    try:
        required = controlled_subtype_damage_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class ControlledSubtypeDamageOccurrence:
    event_id: str
    controller: str
    subtype: str
    hits: tuple[tuple[str, str, int], ...]

    def __post_init__(self):
        if (type(self.event_id) is not str or not self.event_id
                or type(self.controller) is not str or not self.controller
                or type(self.subtype) is not str or canonical_creature_subtype(self.subtype) != self.subtype
                or not isinstance(self.hits, tuple) or not self.hits):
            raise ValueError("Grouped damage requires one qualifying final occurrence")
        for hit in self.hits:
            if (not isinstance(hit, tuple) or len(hit) != 3
                    or any(type(value) is not str or not value for value in hit[:2])
                    or hit[1] == self.controller or type(hit[2]) is not int or hit[2] < 1):
                raise ValueError("Grouped damage requires positive opposing-player damage")

    @property
    def opponents(self):
        return tuple(sorted({hit[1] for hit in self.hits}))

    def semantic_context(self):
        return {
            "event_id": self.event_id, "source_controller": self.controller, "source_subtypes": [self.subtype],
            "amount": len(self.opponents), "damaged_opponents": list(self.opponents),
            "damage_hits": [list(hit) for hit in self.hits],
        }


def controlled_subtype_damage_occurrences(events, *, event_id, active_seats, wanted_subtypes):
    groups = {}
    for event in events:
        if (not event.was_dealt or event.target_kind != "player" or event.source_zone != "battlefield"
                or event.source_controller not in active_seats or event.target not in active_seats
                or event.target == event.source_controller):
            continue
        hit = (event.source_logical_object_id, event.target, event.dealt_amount)
        for subtype in wanted_subtypes.intersection(event.source_subtypes):
            groups.setdefault((event.source_controller, subtype), []).append(hit)
    return tuple(
        ControlledSubtypeDamageOccurrence(event_id, controller, subtype, tuple(sorted(rows)))
        for (controller, subtype), rows in sorted(groups.items())
    )


def _committed_combat_damage_to_players(events, active_seats):
    return (
        event for event in events if event.combat and event.was_dealt and event.target_kind == "player"
        and event.source_zone == "battlefield" and event.source_controller in active_seats
        and event.target in active_seats
    )


def _specified_damage(hits):
    from ..damage_results import damage_dealt_by_sources

    # Historical projection-only callers supply no source identity field.
    # A present but empty identity, or a mixed occurrence, is never a projection.
    if all(not hasattr(hit, "source_logical_object_id") for hit in hits):
        return sum(hit.dealt_amount for hit in hits)
    return damage_dealt_by_sources(
        hits, source_logical_object_ids=tuple(hit.source_logical_object_id for hit in hits),
    )


def controlled_subtype_combat_occurrences(events, *, event_id, active_seats, wanted_subtypes):
    groups = {}
    for event in _committed_combat_damage_to_players(events, active_seats):
        for subtype in wanted_subtypes.intersection(event.source_subtypes):
            key = (event.source_controller, subtype, event.target)
            groups.setdefault(key, []).append(event)
    return tuple(
        {"event_id": f"{event_id}:subtype-combat:{controller}:{subtype}:{defender}",
         "source_controller": controller, "source_subtypes": [subtype], "combat": True,
         "target_kind": "player", "target": defender, "amount": _specified_damage(hits)}
        for (controller, subtype, defender), hits in sorted(groups.items())
    )


def controlled_trample_combat_occurrences(events, *, event_id, active_seats, keyword="trample"):
    groups = {}
    for event in _committed_combat_damage_to_players(events, active_seats):
        if "creature" in event.source_types and keyword in event.source_keywords:
            key = (event.source_controller, event.target)
            groups.setdefault(key, []).append(event)
    return tuple(
        {"event_id": f"{event_id}:{keyword}-combat:{controller}:{player}",
         "source_controller": controller, "combat": True, "target_kind": "player",
         "target": player, "player": player, "amount": _specified_damage(hits)}
        for (controller, player), hits in sorted(groups.items())
    )


def dispatch_controlled_subtype_damage_batches(host, result, *, sources, source_zones, trigger_batch):
    registry = getattr(host, "semantics", None)
    if registry is None:
        return
    for event in (EVENT, COMBAT_EVENT, TRAMPLE_EVENT, FLYING_EVENT, combat_opponent_count_draw_discard.EVENT):
        contexts = _current_grouped_damage_contexts(host, result, registry, event)
        for context in contexts:
            host._dispatch_semantic_event(
                event, context, sources=sources, source_zones=source_zones, trigger_batch=trigger_batch,
            )
    _dispatch_opponent_combat_subtype_batches(
        host, result, registry, sources=sources, source_zones=source_zones, trigger_batch=trigger_batch,
    )
    _dispatch_base_power_zero_combat_batches(
        host, result, registry, sources=sources, source_zones=source_zones, trigger_batch=trigger_batch,
    )


OPPONENT_COMBAT_SUBTYPE_EVENT = "damage.dealt.opponent_combat_by_subtype"
BASE_POWER_ZERO_COMBAT_EVENT = "damage.dealt.controlled_base_power_zero_combat_player"


def _dispatch_opponent_combat_subtype_batches(host, result, registry, *, sources, source_zones, trigger_batch):
    programs = tuple(
        program for program in registry.programs_for_event(OPPONENT_COMBAT_SUBTYPE_EVENT)
        if host.semantic_program_is_current_trusted(program)
    )
    if not programs:
        return
    from ..team import TeamLedger

    active_seats = frozenset(host.active_seats)
    teams = TeamLedger.read(host.state)
    subtypes_wanted = set()
    for program in programs:
        cond = thaw_value(program.event_condition)
        if not isinstance(cond, Mapping) or "all" not in cond:
            continue
        for term in cond["all"]:
            if isinstance(term, Mapping) and term.get("field") == "source_subtypes":
                vals = term.get("value")
                if isinstance(vals, list) and len(vals) == 1 and isinstance(vals[0], str):
                    subtypes_wanted.add(vals[0])
    if not subtypes_wanted:
        return
    observer_controllers = sorted({
        src.controller for src in sources
        if src.controller in active_seats and any(
            host.semantic_program_is_current_trusted(p)
            for p in registry.programs_for_oracle(src.oracle_id)
            if p.event == OPPONENT_COMBAT_SUBTYPE_EVENT
        )
    })
    for subtype in sorted(subtypes_wanted):
        hits = [
            ev for ev in result.events
            if ev.combat and ev.was_dealt and ev.target_kind == "player"
            and ev.target in active_seats and subtype in ev.source_subtypes
        ]
        if not hits:
            continue
        for ctrl in observer_controllers:
            damaged = sorted({ev.target for ev in hits if teams.are_opponents(ctrl, ev.target)})
            if damaged:
                host._dispatch_semantic_event(
                    OPPONENT_COMBAT_SUBTYPE_EVENT,
                    {
                        "event_id": f"{result.event_batch_id}:opp-combat:{subtype}:{ctrl}",
                        "source_controller": ctrl,
                        "source_subtypes": [subtype],
                        "combat": True,
                        "damaged_opponents": damaged,
                    },
                    sources=sources,
                    source_zones=source_zones,
                    trigger_batch=trigger_batch,
                )


def _dispatch_base_power_zero_combat_batches(host, result, registry, *, sources, source_zones, trigger_batch):
    programs = tuple(
        program for program in registry.programs_for_event(BASE_POWER_ZERO_COMBAT_EVENT)
        if host.semantic_program_is_current_trusted(program)
    )
    if not programs:
        return
    active_seats = frozenset(host.active_seats)
    groups = {}
    for ev in _committed_combat_damage_to_players(result.events, active_seats):
        if "creature" not in ev.source_types:
            continue
        card = host.state.cards.get(ev.source_object_id)
        if card is None or card.logical_object_id != ev.source_logical_object_id or card.zone != "battlefield":
            continue
        base_power = host._effective_card_data(card, include_base_power=True).get("base_power")
        if type(base_power) is not int or base_power != 0:
            continue
        groups.setdefault((ev.source_controller, ev.target), []).append(ev)
    for (controller, player), hits in sorted(groups.items()):
        host._dispatch_semantic_event(
            BASE_POWER_ZERO_COMBAT_EVENT,
            {
                "event_id": f"{result.event_batch_id}:base-power-0-combat:{controller}:{player}",
                "source_controller": controller,
                "combat": True,
                "target_kind": "player",
                "target": player,
                "player": player,
                "amount": _specified_damage(hits),
            },
            sources=sources,
            source_zones=source_zones,
            trigger_batch=trigger_batch,
        )


def _current_grouped_damage_contexts(host, result, registry, event):
    programs = (
        program for program in registry.programs_for_event(event)
        if host.semantic_program_is_current_trusted(program) and is_closed_controlled_subtype_damage_program(program)
    )
    if event == combat_opponent_count_draw_discard.EVENT:
        if next(programs, None) is None:
            return ()
        occurrences = controlled_subtype_damage_occurrences(
            (row for row in result.events if row.combat), event_id=result.event_batch_id,
            active_seats=frozenset(host.active_seats), wanted_subtypes=frozenset({"zombie"}),
        )
        return tuple({**occurrence.semantic_context(), "combat": True} for occurrence in occurrences)
    if event in {TRAMPLE_EVENT, FLYING_EVENT}:
        if next(programs, None) is None:
            return ()
        return controlled_trample_combat_occurrences(
            result.events, event_id=result.event_batch_id, active_seats=frozenset(host.active_seats),
            keyword="flying" if event == FLYING_EVENT else "trample",
        )
    programs = tuple(programs)
    wanted = frozenset(
        _condition_subtype(program.event_condition, combat=event == COMBAT_EVENT) for program in programs
    )
    if not wanted:
        return ()
    options = {"event_id": result.event_batch_id, "active_seats": frozenset(host.active_seats),
               "wanted_subtypes": wanted}
    if event == COMBAT_EVENT:
        contexts = controlled_subtype_combat_occurrences(result.events, **options)
        opposing = {
            subtype for program in programs
            if thaw_value(program.event_condition) == opposing_subtype_combat_condition(
                subtype := _condition_subtype(program.event_condition, combat=True))
        }
        if opposing:
            from ..team import TeamLedger

            teams = TeamLedger.read(host.state)
            for context in contexts:
                if context["source_subtypes"][0] in opposing:
                    context["target_is_opponent"] = teams.are_opponents(context["source_controller"], context["target"])
        return contexts
    return tuple(occurrence.semantic_context() for occurrence in controlled_subtype_damage_occurrences(
        result.events, **options,
    ))
