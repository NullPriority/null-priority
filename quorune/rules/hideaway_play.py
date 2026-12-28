"""Exact permission to play the original Hideaway-linked exile objects."""

from ..continuous_effect_model import ContinuousObjectIdentity
from ..hideaway_model import (
    HIDEAWAY_DAMAGE_CAPABILITY, HIDEAWAY_DAMAGE_TEMPLATE, HIDEAWAY_DAMAGE_MECHANIC,
    HIDEAWAY_GRAVEYARD_CAPABILITY, HIDEAWAY_GRAVEYARD_MECHANIC, HIDEAWAY_GRAVEYARD_TEMPLATE,
    HIDEAWAY_LEGENDARY_CREATURES_TEMPLATE, HIDEAWAY_NONLAND_CAPABILITY, HIDEAWAY_NUMBERED_CAPABILITY,
    HIDEAWAY_ATTACK_CAPABILITY, HIDEAWAY_ATTACK_MECHANIC, HIDEAWAY_ATTACK_TEMPLATE, hideaway_attack_condition,
    HIDEAWAY_CAPABILITY, HIDEAWAY_PAIR, HIDEAWAY_PLAY_CAPABILITY, HIDEAWAY_PLAY_MECHANIC,
    HIDEAWAY_PLAY_OPERATION, HIDEAWAY_PLAY_TEMPLATE, HIDEAWAY_REQUIRED_POWER, validate_hideaway_play_effect,
)
from ..linked_ability_exile_state import current_linked_ability_exile
from ..hideaway_model import LINKED_SPELL_CAPABILITY, LINKED_SPELL_PAIR, LINKED_SPELL_TEMPLATE
from ..replacement.immutable import thaw_value
from ..public_characteristic_aggregate_model import CONTROLLED_CREATURES_POWER_QUERY, PublicCharacteristicAggregateSpec
from ..public_characteristic_aggregates import current_public_characteristic_aggregate
from ..zone_object_state import face_down_exile_viewers
from .effect_shape_walkers import nested_effects
from .rdup_5_common import controller_upkeep_condition, is_closed_typed_program


def linked_spell_producer(program, *, marked):
    from .graveyard_card_targets import targeted_graveyard_cast_schema

    cost = getattr(program, "cost_schema", getattr(program, "cost", None))
    expected = {"op": "exile_public_graveyard_card", "card": "$target.0"}
    if marked:
        expected["spell_pair"] = LINKED_SPELL_PAIR
    return (program.event == "activate" and program.active_zone == "battlefield"
            and program.event_condition is None and cost is not None
            and "".join(cost.get("text", "").split()) == "{R},{T}"
            and thaw_value(program.target_schema) == targeted_graveyard_cast_schema("you")
            and tuple(map(thaw_value, program.effects)) == (expected,))



HIDEAWAY_PLAY_CAPABILITIES = (
    HIDEAWAY_PLAY_CAPABILITY, HIDEAWAY_CAPABILITY, "zone.exile.linked_ability_pair",
    "quantity_expression.public_characteristic_aggregate", "zone.exile.fixed_top_resolving_play",
)


HIDEAWAY_DAMAGE_CAPABILITIES = (
    HIDEAWAY_DAMAGE_CAPABILITY, HIDEAWAY_PLAY_CAPABILITY, HIDEAWAY_CAPABILITY,
    "zone.exile.linked_ability_pair", "zone.exile.fixed_top_resolving_play",
)


HIDEAWAY_ATTACK_CAPABILITIES = (
    HIDEAWAY_ATTACK_CAPABILITY, HIDEAWAY_PLAY_CAPABILITY, HIDEAWAY_CAPABILITY,
    "zone.exile.linked_ability_pair", "zone.exile.fixed_top_resolving_play",
)


HIDEAWAY_LEGENDARY_CREATURES_CAPABILITIES = (
    HIDEAWAY_PLAY_CAPABILITY, HIDEAWAY_CAPABILITY,
    "zone.exile.linked_ability_pair", "zone.exile.fixed_top_resolving_play",
)

HIDEAWAY_GRAVEYARD_CAPABILITIES = (
    HIDEAWAY_GRAVEYARD_CAPABILITY, HIDEAWAY_PLAY_CAPABILITY,
    HIDEAWAY_NONLAND_CAPABILITY, HIDEAWAY_NUMBERED_CAPABILITY,
    "zone.exile.linked_ability_pair", "zone.exile.fixed_top_resolving_play",
    "effect.choice.optional_fixed", "zone.mill.fixed",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)

_GRAVEYARD_MILL_EFFECT = {"op": "offer_optional_effect", "player": "$controller",
                          "effects": [{"op": "mill", "player": "$controller", "count": 3}]}
_GRAVEYARD_UPKEEP_CONDITION = controller_upkeep_condition()


def hideaway_graveyard_trigger_capabilities(*, effects, target_schema, active_zone, event, event_condition):
    if (len(effects) != 2 or target_schema is not None or active_zone != "battlefield"
            or event != "step.begin" or thaw_value(event_condition or {}) != _GRAVEYARD_UPKEEP_CONDITION
            or thaw_value(effects[0]) != _GRAVEYARD_MILL_EFFECT):
        return ()
    try:
        validate_hideaway_play_effect(effects[1], player="$controller")
    except (TypeError, ValueError):
        return ()
    return HIDEAWAY_GRAVEYARD_CAPABILITIES if "minimum_graveyard_cards" in effects[1] else ()


def hideaway_play_activation_capabilities(*, effects, target_schema, active_zone, cost_schema):
    if (len(effects) != 1 or target_schema is not None or active_zone != "battlefield"
            or cost_schema is None):
        return ()
    try:
        validate_hideaway_play_effect(effects[0], player="$controller")
    except (TypeError, ValueError):
        return ()
    cost = "".join(str(cost_schema.get("text", "")).split())
    if "minimum_legendary_creatures" in effects[0]:
        return HIDEAWAY_LEGENDARY_CREATURES_CAPABILITIES if cost == "{2},{T}" else ()
    if "minimum_opponent_damage_this_turn" in effects[0]:
        return HIDEAWAY_DAMAGE_CAPABILITIES if cost == "{R},{T}" else ()
    if "spell_pair" in effects[0]:
        if cost.casefold() != "{1}{r},{t},sacrificethiscreature":
            return ()
        return (LINKED_SPELL_CAPABILITY, HIDEAWAY_PLAY_CAPABILITY, "zone.exile.linked_ability_pair",
                "zone.exile.fixed_top_resolving_play")
    if "turn_condition" in effects[0]:
        return HIDEAWAY_ATTACK_CAPABILITIES if cost == "{W},{T}" else ()
    return HIDEAWAY_PLAY_CAPABILITIES if cost == "{G},{T}" else ()


def hideaway_play_program_dependencies(program):
    from .concealed_linked_cast import dependencies

    if required := dependencies(program):
        return required
    effects = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                    if effect.get("op") == HIDEAWAY_PLAY_OPERATION)
    if not effects and HIDEAWAY_DAMAGE_MECHANIC in program.coverage:
        raise ValueError("Missing Hideaway damage play effect")
    if not effects and HIDEAWAY_GRAVEYARD_MECHANIC in program.coverage:
        raise ValueError("Missing Hideaway graveyard play effect")
    if not effects and not {HIDEAWAY_PLAY_MECHANIC, HIDEAWAY_ATTACK_MECHANIC}.intersection(program.coverage):
        return ()
    if "minimum_graveyard_cards" in effects[0]:
        required = hideaway_graveyard_trigger_capabilities(
            effects=program.effects, target_schema=program.target_schema,
            active_zone=program.active_zone, event=program.event, event_condition=program.event_condition,
        )
        if (not required or len(effects) != 1 or program.cost_schema is not None or program.handlers
                or getattr(program, "trigger_limit", None) is not None
                or program.provenance.get("template_id") != HIDEAWAY_GRAVEYARD_TEMPLATE):
            raise ValueError("Hideaway graveyard play requires the original upkeep mill trigger")
        return required
    required = hideaway_play_activation_capabilities(
        effects=effects, target_schema=program.target_schema, active_zone=program.active_zone,
        cost_schema=program.cost_schema,
    )
    template = HIDEAWAY_ATTACK_TEMPLATE if required == HIDEAWAY_ATTACK_CAPABILITIES else HIDEAWAY_PLAY_TEMPLATE
    if LINKED_SPELL_CAPABILITY in required:
        template = LINKED_SPELL_TEMPLATE
    if required == HIDEAWAY_DAMAGE_CAPABILITIES:
        template = HIDEAWAY_DAMAGE_TEMPLATE
    if "minimum_legendary_creatures" in effects[0]:
        template = HIDEAWAY_LEGENDARY_CREATURES_TEMPLATE
    if (not required or program.event != "activate" or program.event_condition is not None
            or tuple(program.effects) != effects
            or program.provenance.get("template_id") != template
            or tuple(handler.get("handler_id") for handler in program.handlers) != ("activation.catalog.pinned.v1",)):
        raise ValueError("Hideaway play requires the original untargeted battlefield activation")
    return required


def is_closed_hideaway_play_program(program):
    return is_closed_typed_program(hideaway_play_program_dependencies, program)


def validate_hideaway_card_pair(abilities):
    from .hideaway_library import hideaway_selection_program_dependencies

    producers = [p for p in abilities if any("spell_pair" in e and e.get("op") != HIDEAWAY_PLAY_OPERATION
                                            for e in p.effects)]
    consumers = [p for p in abilities if LINKED_SPELL_CAPABILITY in hideaway_play_program_dependencies(p)]
    if producers or consumers:
        if (len(producers) != 1 or len(consumers) != 1 or not linked_spell_producer(producers[0], marked=True)
                or LINKED_SPELL_CAPABILITY not in producers[0].capability_dependencies
                or not is_closed_hideaway_play_program(consumers[0])
                or any(hideaway_play_program_dependencies(p) for p in abilities if p not in consumers)):
            raise ValueError("Free casts require one matching graveyard exile activation")
        return
    from ..concealed_linked_cast_model import CONCEALED_CAPABILITY

    if not any(required and CONCEALED_CAPABILITY not in required
               for required in map(hideaway_play_program_dependencies, abilities)):
        return
    if sum(bool(hideaway_selection_program_dependencies(program)) for program in abilities) != 1:
        raise ValueError("The linked play requires the original single Hideaway keyword")


def _resolving_hideaway_source(host, item, actor):
    if (item is None or item.controller != actor
            or item.context.get("currently_resolving") is not True):
        return None
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_hideaway_play_program(program)):
        return None
    from ..concealed_linked_cast_model import CONCEALED_CAPABILITY

    if CONCEALED_CAPABILITY in program.capability_dependencies:
        return None
    is_graveyard_trigger = program.provenance.get("template_id") == HIDEAWAY_GRAVEYARD_TEMPLATE
    allowed_kinds = {"triggered_ability", "triggered_ability_copy"} if is_graveyard_trigger else {"activated_ability"}
    if item.kind not in allowed_kinds:
        return None
    return ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))


def authorized_hideaway_exile(host, *, item, actor, card):
    """Authorize only a currently available card in this original printed pair."""
    from ..linked_ability_exile_state import card_has_current_exile_link

    if card.zone != "exile" or not card.is_card_object:
        return False
    source = _resolving_hideaway_source(host, item, actor)
    if source is not None and "spell_pair" in _hideaway_effect(host.semantics.get(item.semantic_key)):
        return False
    return bool(
        source is not None and (not card.face_down or actor in face_down_exile_viewers(host.state, card))
        and card_has_current_exile_link(card, source_incarnation=source.logical_object_id, ability_pair=HIDEAWAY_PAIR)
    )


def _hideaway_effect(program):
    return next(effect for effect in program.effects if effect.get("op") == HIDEAWAY_PLAY_OPERATION)


def _hideaway_qualified(host, item):
    effect = _hideaway_effect(host.semantics.get(item.semantic_key))
    if "minimum_graveyard_cards" in effect:
        return len(host.state.players[item.controller].zones["graveyard"]) >= effect["minimum_graveyard_cards"]
    if "minimum_legendary_creatures" in effect:
        from ..continuous_effect_state import matching_battlefield_objects
        from ..object_predicate import ObjectQuerySpec

        query = ObjectQuerySpec(
            zones=("battlefield",), controller=item.controller,
            types_all=("creature",), supertypes_all=("legendary",),
        )
        return len(matching_battlefield_objects(host, query)) >= effect["minimum_legendary_creatures"]
    if "minimum_opponent_damage_this_turn" in effect:
        from ..damage_turn_history import committed_damage_to_player_this_turn

        # All original FFA seats count, including opponents eliminated this turn.
        return any(
            (committed_damage_to_player_this_turn(host.state, seat) or 0)
            >= effect["minimum_opponent_damage_this_turn"]
            for seat in host.state.players if seat != item.controller
        )
    if "turn_condition" in host.semantics.get(item.semantic_key).effects[0]:
        from types import SimpleNamespace
        from ..card_programs.runtime import fixed_public_state_condition_matches

        return fixed_public_state_condition_matches(
            host.state, SimpleNamespace(controller=item.controller, counters={}), hideaway_attack_condition(),
            public_object_resolver=None, quantity_resolver=None,
        )
    aggregate = PublicCharacteristicAggregateSpec("power", "sum", "source_controller", CONTROLLED_CREATURES_POWER_QUERY)
    return current_public_characteristic_aggregate(host, item.controller, aggregate) >= HIDEAWAY_REQUIRED_POWER


def hideaway_play_options(host, *, item, actor, qualified):
    source = _resolving_hideaway_source(host, item, actor)
    if source is None or actor not in host.active_seats:
        return ()
    spells = "spell_pair" in _hideaway_effect(host.semantics.get(item.semantic_key))
    if spells:
        qualified = True
    if not qualified and not _hideaway_qualified(host, item):
        return ()

    from ..discover_casting import _fixed_top_cast_option_pairs
    from ..discover_model import ExileCastProgress
    from .land_play_permissions import resolving_exile_land_play_options
    from .library_selection import LibrarySelectionObjectIdentity

    options = []
    pair = LINKED_SPELL_PAIR if spells else HIDEAWAY_PAIR
    for link in current_linked_ability_exile(host, source=source, ability_pair=pair):
        card = host.state.cards[link.object_id]
        if spells:
            if card.face_down or not card.is_card_object:
                continue
        elif not authorized_hideaway_exile(host, item=item, actor=actor, card=card):
            continue
        identity = LibrarySelectionObjectIdentity(link.object_id, link.logical_object_id, link.ref)
        progress = ExileCastProgress(None, (identity,), identity.ref, card.owner, "free")
        options.extend(public for public, _ in _fixed_top_cast_option_pairs(
            host, actor=actor, card=card, progress=progress, authorized_face_down=not spells,
        ))
        if not spells:
            options.extend(resolving_exile_land_play_options(host, actor, card, hideaway=True))
    return tuple(options)
