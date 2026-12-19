"""Recycle public graveyards through canonical movement and library ordering."""
from collections.abc import Mapping
from random import Random

from ..graveyard_recycling_model import (
    GraveyardRecyclingSpec, GRAVEYARD_RECYCLING_OPERATION, GRAVEYARD_RECYCLING_CAPABILITY,
    HAND_GRAVEYARD_RECYCLING_CAPABILITY, RANDOM_GRAVEYARD_BOTTOM_CAPABILITY,
    ARRIVAL_OWNER_GRAVEYARD_RECYCLING_CAPABILITY, NONLAND_GRAVEYARD_RECYCLING_LIFE_CAPABILITY,
    COMMANDERS_TO_HAND_GRAVEYARD_RECYCLING_CAPABILITY,
    random_graveyard_bottom_target_schema, uses_source_graveyard_recycling,
)

_PLAYER_SCHEMA = {'zones': ['player'], 'categories': ['player'], 'player_relation': 'any', 'count': 1}


def _target_schema_matches(schema, spec):
    if spec.random_bottom:
        return (isinstance(schema, Mapping) and dict(schema) == random_graveyard_bottom_target_schema()
                and type(schema['groups'][0]['min']) is int and type(schema['groups'][0]['max']) is int)
    if spec.scope == 'target_player':
        return isinstance(schema, Mapping) and type(schema.get('count')) is int and dict(schema) == _PLAYER_SCHEMA
    return schema is None or isinstance(schema, Mapping) and not schema


def _compiled_recycling_dependencies(value):
    if (not isinstance(value, Mapping) or set(value) != {'op', 'recycling', 'player'}
            or value.get('op') != GRAVEYARD_RECYCLING_OPERATION):
        raise ValueError('Compiled recycling fields are incomplete or unknown')
    spec = GraveyardRecyclingSpec.from_dict(value['recycling'])
    player = {
        'controller': '$controller', 'target_player': '$target.0', 'all_players': 'all',
        'arrival_owner': '$context.owner',
    }[spec.scope]
    if value['player'] != player:
        raise ValueError('Compiled recycling recipient differs from its declared scope')
    if spec.random_bottom:
        return spec, (GRAVEYARD_RECYCLING_CAPABILITY, RANDOM_GRAVEYARD_BOTTOM_CAPABILITY, 'zone.change.destination_replacement',
                      'target.revalidate_resolution')
    if spec.gain_life_for_nonlands:
        return spec, (GRAVEYARD_RECYCLING_CAPABILITY, NONLAND_GRAVEYARD_RECYCLING_LIFE_CAPABILITY,
                      'zone.change.destination_replacement', 'life.change.effect')
    if spec.return_owned_commanders:
        return spec, (GRAVEYARD_RECYCLING_CAPABILITY, COMMANDERS_TO_HAND_GRAVEYARD_RECYCLING_CAPABILITY,
                      'zone.change.destination_replacement')
    return spec, (GRAVEYARD_RECYCLING_CAPABILITY, 'zone.change.destination_replacement',
        *(('target.revalidate_resolution',) if spec.scope == 'target_player' else ()),
        *((HAND_GRAVEYARD_RECYCLING_CAPABILITY,) if spec.include_hand else ()),
        *((ARRIVAL_OWNER_GRAVEYARD_RECYCLING_CAPABILITY,) if spec.arrival_owner else ()))


def graveyard_recycling_node_capabilities(*, effects, target_schema, mechanic_ids):
    if len(effects) not in (1, 2):
        return ()
    try:
        spec, dependencies = _compiled_recycling_dependencies(effects[-1])
    except (TypeError, ValueError):
        return ()
    if (not _target_schema_matches(target_schema, spec)
            or 'fixed-owner-zone-move' not in mechanic_ids
            or spec.scope == 'target_player' and 'cr-115-targets' not in mechanic_ids):
        return ()
    if spec.include_source:
        if (len(effects) != 2 or target_schema is not None or 'cr-119-life' not in mechanic_ids
                or effects[0] != {"op": "life", "player": "$controller", "delta": 5}
                or type(effects[0]["delta"]) is not int):
            return ()
        return (*dependencies, "life.change.effect")
    if spec.gain_life_for_nonlands and 'cr-119-life' not in mechanic_ids:
        return ()
    return dependencies if len(effects) == 1 else ()


def source_graveyard_recycling_node_capabilities(*, effects, target_schema, mechanic_ids):
    if not effects or not uses_source_graveyard_recycling(effects[-1]):
        return ()
    return graveyard_recycling_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
    )


def is_closed_graveyard_recycling_program(program):
    required = graveyard_recycling_node_capabilities(effects=program.effects,
        target_schema=program.target_schema, mechanic_ids=program.coverage)
    return bool(required) and set(required) <= set(program.capability_dependencies)


def graveyard_recycling_runtime_dependencies(program):
    required = set()
    def visit(value):
        if isinstance(value, Mapping):
            if value.get('op') == GRAVEYARD_RECYCLING_OPERATION:
                spec, dependencies = _compiled_recycling_dependencies(value)
                if not _target_schema_matches(program.target_schema, spec):
                    raise ValueError('Recycling requires its exact complete player-target declaration')
                if spec.arrival_owner:
                    from ..event_card_return import _graveyard_source_shuffle_dependencies

                    dependencies = _graveyard_source_shuffle_dependencies(program, whole_graveyard=True)
                if spec.include_source or spec.gain_life_for_nonlands:
                    dependencies = graveyard_recycling_node_capabilities(
                        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
                    )
                    from ..semantic_runtime.activated_abilities import ACTIVATED_ABILITY_CATALOG_HANDLER_ID

                    if (not dependencies or (program.event, program.active_zone) != ("activate", "battlefield")
                            or len(program.handlers) != 1
                            or program.handlers[0].get("handler_id") != ACTIVATED_ABILITY_CATALOG_HANDLER_ID
                            or program.event_condition is not None or program.cost_schema is None):
                        raise ValueError("Source recycling requires the original activation and complete results")
                required.update(dependencies)
            for child in value.values(): visit(child)
        elif isinstance(value, (tuple, list)):
            for child in value: visit(child)
    visit((program.effects, program.handlers))
    return tuple(sorted(required))


def _recycling_players(host, spec, player, actor):
    active = tuple(host.public_zone_move_active_seats())
    if actor not in active:
        raise ValueError('Graveyard recycling requires the actual active resolving controller')
    if spec.random_bottom and player is None:
        return ()
    if spec.scope == 'all_players':
        if player != 'all': raise ValueError('All-player recycling has no individual player operand')
        order = tuple(host.public_zone_move_apnap_order())
        if len(order) != len(set(order)) or set(order) != set(active):
            raise ValueError('Graveyard recycling requires the complete current participant order')
        return order
    if spec.arrival_owner and player not in active:
        return ()
    if type(player) is not str or player not in active:
        raise ValueError('Graveyard recycling player is unavailable')
    if spec.scope == 'controller' and player != actor:
        raise ValueError('Controller recycling cannot redirect its graveyard')
    return (player,)


def _present_recycling_source(host, source_context):
    card = host.state.cards.get(source_context.object_id)
    if (card is not None and card.zone == "battlefield" and not card.phased_out
            and card.logical_object_id == source_context.logical_object_id):
        return card
    return None


def _resolve_random_graveyard_bottom(host, player, *, actor, reason, selections, source_context):
    from ..library_order_model import RandomGraveyardBottomOrder
    from ..zone_transitions import ZoneTransitionOwner

    members = tuple(host.state.players[player].zones['graveyard'])
    cards = tuple(host.state.cards.get(member) for member in members)
    if (len(set(members)) != len(members)
            or any(card is None or card.owner != player or card.zone != 'graveyard' for card in cards)):
        raise ValueError('Whole graveyard membership changed before random-bottom movement')
    card_ids = tuple(card.object_id for card in cards if card.is_card_object)
    if not card_ids:
        if selections:
            raise ValueError('Empty graveyards have no per-object replacement selections')
        return ()

    private_order = list(card_ids)
    Random(f'{host.state.config.seed}|{player}|graveyard-bottom-v1|{source_context.stack_ref}').shuffle(private_order)
    order = RandomGraveyardBottomOrder(player, 'bottom', tuple(private_order))
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((object_id, 'library') for object_id in card_ids), reason=reason, log=False,
        replacement_selections=selections, library_order=order,
    )
    arrivals = tuple(card for card in moved if card.zone == 'library' and card.owner == player)
    host._log(actor, 'graveyard.bottom',
              f'{player} put {len(arrivals)} graveyard card(s) on the bottom in a random order.',
              {'player': player, 'count': len(arrivals), 'reason': reason}, importance=2,
              changed_objects=[card.object_id for card in arrivals], changed_players=[player])
    return arrivals


def _require_graveyard_arrival_owner(host, source_context, *, actor, player):
    from ..event_card_return import (
        GRAVEYARD_SOURCE_ARRIVAL_EVENT, _graveyard_source_shuffle_dependencies, is_library_graveyard_shuffle,
    )

    item = host.state.stack[-1] if host.state.stack else None
    if (item is None or item.ref != source_context.stack_ref or item.controller != actor
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True):
        raise ValueError("The owner's shuffle requires its current resolving arrival trigger")
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise ValueError("The owner's shuffle requires its trusted original arrival ability")
    _graveyard_source_shuffle_dependencies(program, whole_graveyard=True)
    facts = item.context
    identity = facts.get("card_object_identity")
    if (facts.get("event") != GRAVEYARD_SOURCE_ARRIVAL_EVENT or facts.get("to") != "graveyard"
            or is_library_graveyard_shuffle(program) and facts.get("from") != "library"
            or type(identity) is not str or not identity or identity != facts.get("source_logical_object_id")
            or facts.get("owner") != player or player not in host.state.players):
        raise ValueError("The owner's shuffle requires the sealed arriving source and owner")


def resolve_graveyard_recycling(host, effect, *, actor, reason, source_context=None):
    if (not isinstance(effect, Mapping) or effect.get('op') != GRAVEYARD_RECYCLING_OPERATION
            or set(effect) - {'op', 'recycling', 'player', 'reason', '_runtime_source', '_replacement_selections'}
            or not {'op', 'recycling', 'player'} <= set(effect)):
        raise ValueError('Graveyard recycling instruction fields are incomplete or unknown')
    spec = GraveyardRecyclingSpec.from_dict(effect['recycling'])
    if spec.requires_source_context:
        from ..semantic_runtime.context import SemanticSourceContext

        if not isinstance(source_context, SemanticSourceContext):
            raise ValueError('This recycling instruction requires its original resolution frame')
    elif source_context is not None:
        raise ValueError("This recycling instruction cannot carry a source object")
    if spec.arrival_owner:
        _require_graveyard_arrival_owner(host, source_context, actor=actor, player=effect['player'])
    players = _recycling_players(host, spec, effect['player'], actor)
    selections = tuple(effect.get('_replacement_selections') or ())
    if spec.random_bottom:
        if players:
            return _resolve_random_graveyard_bottom(
                host, players[0], actor=actor, reason=reason, selections=selections, source_context=source_context,
            )
        if selections:
            raise ValueError('Omitted targets have no per-object replacement selections')
        return ()
    commanders_moved = ()
    if spec.return_owned_commanders:
        commander_refs = []
        seen_cmd = set()
        for origin in ('command', 'graveyard'):
            for object_id in tuple(host.state.players[actor].zones[origin]):
                card = host.state.cards.get(object_id)
                if (card is None or card.zone != origin or card.owner != actor or object_id in seen_cmd):
                    continue
                if card.is_card_object and card.is_commander:
                    seen_cmd.add(object_id)
                    commander_refs.append(card.ref)
        if commander_refs:
            from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent

            commanders_moved = host.move_objects_simultaneously_intent(MoveObjectsSimultaneouslyIntent(
                actor=actor, object_refs=tuple(commander_refs), expected_zones=('command', 'graveyard'),
                destination='hand', reason=reason, replacement_selections=selections,
            ))
            selections = ()
    references = []
    nonland_incarnations = {}
    seen = set()
    for player in players:
        for origin in spec.origins:
            for object_id in tuple(host.state.players[player].zones[origin]):
                card = host.state.cards.get(object_id)
                if (card is None or card.zone != origin or card.owner != player or object_id in seen):
                    raise ValueError('Whole collection membership changed before recycling')
                seen.add(object_id)
                if spec.gain_life_for_nonlands:
                    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
                    if not card.is_card_object or "land" in types:
                        continue
                    nonland_incarnations[object_id] = card.logical_object_id
                if not spec.arrival_owner or card.is_card_object:
                    references.append(card.ref)
    shuffle_players = set(players)
    origins = spec.origins
    if spec.include_source:
        original = _present_recycling_source(host, source_context)
        if original is not None:
            if original.object_id in seen or original.owner not in host.public_zone_move_active_seats():
                raise ValueError("The original recycling source lost its distinct owner or incarnation")
            references.append(original.ref)
            origins = (*origins, "battlefield")
            shuffle_players.add(original.owner)
    if not references and selections:
        raise ValueError('Empty graveyards have no per-object replacement selections')
    moved = ()
    if references:
        from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent
        # The canonical replacement exception suspends before any move. No
        # shuffle occurs until all destination choices have actually committed.
        moved = host.move_objects_simultaneously_intent(MoveObjectsSimultaneouslyIntent(
            actor=actor, object_refs=tuple(references), expected_zones=origins,
            destination='library', reason=reason, replacement_selections=selections))
    if spec.gain_life_for_nonlands:
        from .committed_quantity_followups import fixed_quantity_effect, quantity_followup_from_count

        arrived = sum(
            current.zone == "library" and current.owner == actor and current.logical_object_id != prior
            for object_id, prior in nonland_incarnations.items()
            if (current := host.state.cards.get(object_id)) is not None
        )
        host.shuffle_library(actor, reason=reason)
        life = fixed_quantity_effect({"op": "life", "player": "$controller", "delta": 1})
        return quantity_followup_from_count(life, arrived)
    if spec.include_source:
        from ..zone_transitions import ZoneTransitionOwner

        zone_owner = ZoneTransitionOwner(host)
        for player in host.public_zone_move_apnap_order():
            if player in shuffle_players:
                zone_owner.shuffle_library(player, reason=reason, actor=actor)
    else:
        for player in players:
            host.shuffle_library(player, reason=reason)
    return (*commanders_moved, *moved) if commanders_moved else moved


def execute_graveyard_recycling(host, intent):
    return resolve_graveyard_recycling(host, {
        'op': GRAVEYARD_RECYCLING_OPERATION, 'recycling': intent.recycling.to_dict(),
        'player': intent.player, '_replacement_selections': intent.replacement_selections,
    }, actor=intent.actor, reason=intent.reason, source_context=intent.source_context)
