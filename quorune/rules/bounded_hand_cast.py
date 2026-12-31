from __future__ import annotations

"""Enumerate and commit one currently legal hand spell under a fixed free price."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..bounded_hand_cast_model import (
    HIDDEN_HAND_GUESS_OPERATION, HIDDEN_HAND_GUESS_VERSION,
    BOUNDED_HAND_CAST_MECHANIC, NONHAND_PERMANENT_VERSION, BoundedHandCastSpec, LEGENDARY_WIZARD_HAND_CAST_CONDITION,
    LEGENDARY_WIZARD_HAND_CAST_VERSION, bounded_hand_cast_payload_dependencies, is_legendary_wizard_hand_cast_effect,
    DAMAGED_PLAYER_HAND_CAST_VERSION, SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION, is_damaged_player_hand_cast_effect,
    ANNOUNCED_X_HAND_CAST_VERSION, has_announced_x_hand_cast_amount, is_announced_x_hand_cast_effect,
    EQUIPPED_DAMAGE_HAND_CAST_VERSION, EQUIPPED_DAMAGE_HAND_CAST_CAPABILITY,
    EQUIPPED_DAMAGE_HAND_CAST_VERSIONS, EQUIPPED_DAMAGE_INSTANT_SORCERY_VERSION,
    equipped_damage_hand_cast_effect, is_equipped_damage_hand_cast_effect,
    BOUNDED_HAND_CAST_FIELD, COUNTER_ARTIFACT_HAND_CAST_VERSION, is_counter_artifact_hand_cast_effect,
    OWN_COMBAT_HAND_CAST_CAPABILITY, COMBAT_CAST_VERSIONS, COMBAT_COMMANDER_VERSION, is_own_combat_hand_cast_effect,
)
from ..characteristic_evaluation import type_parts
from ..discover_model import discover_options_fingerprint
from ..errors import GameRuleError, StateInvariantError
from ..native_rules import native
from ..public_quantity_reductions import public_mana_value
from ..replacement.immutable import FrozenMap, thaw_value
from .casting.face_queries import prospective_cast_card
from .casting.characteristic_methods import characteristic_cast_view
from .effect_shape_walkers import nested_effects
from .option_pairs_common import fingerprinted_cast_option_pairs
from .resolving_cast_payments import commit_resolving_cast


def legendary_wizard_hand_cast_runtime_dependencies(program):
    effects = tuple(program.effects)
    marked = tuple(effect for effect in nested_effects((*effects, *program.handlers))
                   if is_legendary_wizard_hand_cast_effect(effect))
    if not marked:
        return ()
    if (len(marked) != 1 or effects != marked or program.handlers or program.target_schema is not None
            or program.cost_schema is not None or program.trigger_limit is not None
            or not {BOUNDED_HAND_CAST_MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != LEGENDARY_WIZARD_HAND_CAST_CONDITION):
        raise ValueError("Legendary Wizard hand cast requires its exact own-turn combat trigger")
    return bounded_hand_cast_payload_dependencies(effects[0])


def damaged_player_hand_cast_runtime_dependencies(program):
    effects = tuple(program.effects)
    marked = tuple(effect for effect in nested_effects((*effects, *program.handlers))
                   if is_damaged_player_hand_cast_effect(effect))
    if not marked:
        return ()
    from collections.abc import Mapping
    optional_wrapped = (
        len(effects) == 1
        and isinstance(effects[0], Mapping)
        and set(effects[0]) == {"op", "player", "effects"}
        and effects[0].get("op") == "offer_optional_effect"
        and effects[0].get("player") == "$controller"
        and isinstance(effects[0].get("effects"), (list, tuple))
        and tuple(effects[0]["effects"]) == marked
    )
    if (len(marked) != 1 or (effects != marked and not optional_wrapped)
            or program.handlers or program.target_schema is not None
            or program.cost_schema is not None or program.trigger_limit is not None
            or not {BOUNDED_HAND_CAST_MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or (program.event, program.active_zone) != ("damage.dealt.self", "battlefield")
            or FrozenMap(program.event_condition or {}) != SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION):
        raise ValueError("The inspected hand cast requires the original source's combat damage to a player")
    deps = bounded_hand_cast_payload_dependencies(marked[0])
    if optional_wrapped:
        return ("effect.choice.optional_fixed", *deps)
    return deps


def own_combat_hand_cast_runtime_dependencies(program):
    effects = tuple(program.effects)
    marked = tuple(effect for effect in nested_effects((*effects, *program.handlers))
                   if is_own_combat_hand_cast_effect(effect))
    if not marked and OWN_COMBAT_HAND_CAST_CAPABILITY not in program.capability_dependencies:
        return ()
    if (not native.own_combat_free_cast_program(program) or effects != marked
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or FrozenMap(program.event_condition or {}) != SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION):
        raise ValueError("Controller hand casting requires the original source's committed player combat damage")
    return bounded_hand_cast_payload_dependencies(effects[0])


def _require_own_combat_hand_cast(host, item, spec):
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    try:
        required = own_combat_hand_cast_runtime_dependencies(program) if program is not None else ()
        if (not required or BoundedHandCastSpec.from_effect(program.effects[0]) != spec
                or not set(required) <= set(program.capability_dependencies)
                or not host.semantic_program_is_current_trusted(program)
                or not native.own_combat_free_cast_item(item, host.state.players)):
            raise ValueError("The controller hand cast lost its original committed damage occurrence")
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


EQUIPPED_DAMAGE_HAND_CAST_TEMPLATE = "equipped-player-combat-damage-draw-hand-cast-v1"
EQUIPPED_DAMAGE_INSTANT_SORCERY_TEMPLATE = "equipped-player-combat-damage-instant-sorcery-hand-cast-v1"
EQUIPPED_PLAYER_COMBAT_DAMAGE = FrozenMap({"all": [
    {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
    {"field": "target_kind", "op": "eq", "value": "player"},
    {"field": "combat", "op": "truthy", "value": True},
]})
EQUIPPED_CREATURE_PLAYER_COMBAT_DAMAGE = FrozenMap({
    "all": [*thaw_value(EQUIPPED_PLAYER_COMBAT_DAMAGE)["all"],
            {"field": "source_types", "op": "contains_any", "value": ["creature"]}],
})


def equipped_damage_hand_cast_instructions(version=EQUIPPED_DAMAGE_HAND_CAST_VERSION):
    permission = equipped_damage_hand_cast_effect(version)
    if version == EQUIPPED_DAMAGE_INSTANT_SORCERY_VERSION:
        return (permission,)
    return ({"op": "draw", "player": "$controller", "count": 1, "private": True}, permission)


def equipped_damage_hand_cast_node_capabilities(effects, target_schema, cost_schema):
    marked = tuple(effect for effect in nested_effects(effects) if is_equipped_damage_hand_cast_effect(effect))
    if not marked:
        return None
    if target_schema is not None or cost_schema is not None or len(marked) != 1:
        return ()
    try:
        version = marked[0][BOUNDED_HAND_CAST_FIELD]["schema_version"]
        expected = equipped_damage_hand_cast_instructions(version)
        if tuple(FrozenMap(effect) for effect in effects) != tuple(FrozenMap(effect) for effect in expected):
            return ()
        if version == EQUIPPED_DAMAGE_HAND_CAST_VERSION and (
            type(effects[0].get("count")) is not int or effects[0].get("private") is not True
        ):
            return ()
        return bounded_hand_cast_payload_dependencies(marked[0])
    except (TypeError, ValueError, KeyError):
        return ()


def equipped_damage_hand_cast_runtime_dependencies(program):
    required = equipped_damage_hand_cast_node_capabilities(program.effects, program.target_schema, program.cost_schema)
    if required is None and EQUIPPED_DAMAGE_HAND_CAST_CAPABILITY not in program.capability_dependencies:
        return ()
    if (not required or (program.event, program.active_zone) != ("damage.dealt", "battlefield")
            or program.handlers or program.trigger_limit is not None
            or not {BOUNDED_HAND_CAST_MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or FrozenMap(program.event_condition or {}) != EQUIPPED_CREATURE_PLAYER_COMBAT_DAMAGE):
        raise ValueError("Equipped damage hand cast needs its exact original combat trigger and hand cast instruction")
    return required


def _require_equipped_damage_hand_cast(host, item, spec):
    from ..attachment_references import AttachmentReferenceKind, SourceAttachmentSnapshot

    program = host.semantics.get(item.semantic_key)
    context = item.context
    amount = context.get("amount")
    try:
        required = equipped_damage_hand_cast_runtime_dependencies(program) if program is not None else ()
        snapshot = SourceAttachmentSnapshot.from_dict(context.get("source_attachment_snapshot"))
        attached = snapshot.attached_object
        if (
            not required or not set(required) <= set(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or program.effects[-1][BOUNDED_HAND_CAST_FIELD]["schema_version"] != spec.schema_version
            or item.kind != "triggered_ability" or item.targets or context.get("event") != "damage.dealt"
            or context.get("combat") is not True or context.get("target_kind") != "player"
            or context.get("target") not in host.state.players
            or type(amount) is not int or amount < 1 or spec.mana_value_limit.maximum != amount
            or snapshot.relation is not AttachmentReferenceKind.EQUIPPED or attached is None
            or snapshot.source.object_id != item.source_object_id
            or snapshot.source.logical_object_id != context.get("source_logical_object_id")
            or attached.reference != context.get("source") or attached.object_id != context.get("source_object_id")
            or context.get("source_identity_key") != f"{attached.logical_object_id}|battlefield"
            or "creature" not in context.get("source_types", ())
        ):
            raise ValueError("Equipped damage hand cast lost its committed damage or original attachment")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


def _live_item(host, actor, stack_ref):
    item = next((row for row in host.state.stack if row.ref == stack_ref), None)
    if (item is None or item.controller != actor or actor not in host.active_seats
            or not item.context.get('currently_resolving')):
        raise GameRuleError('The hand free cast lost its original resolution')
    return item


def _permission(effect, actor):
    instruction = {key: value for key, value in effect.items() if key not in {
        "_options_fingerprint", "_inspected_hand_identities",
    }}
    return BoundedHandCastSpec.from_effect(instruction, actor=actor)


def _require_damage_recipient_hand(host, item, spec):
    owner = spec.hand_owner
    program = host.semantics.get(item.semantic_key)
    try:
        required = damaged_player_hand_cast_runtime_dependencies(program) if program is not None else ()
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if (not required or not set(required) <= set(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind != "triggered_ability" or owner not in host.state.players
            or item.context.get("target") != owner or item.context.get("target_kind") != "player"
            or item.context.get("combat") is not True):
        raise GameRuleError("The inspected hand cast lost its original damage recipient")
    return owner


def damaged_player_hand_inspection_owner(host, *, item, actor, effect):
    if not is_damaged_player_hand_cast_effect(effect):
        return None
    if item is None:
        raise GameRuleError("The private hand look requires its resolving stack item")
    _live_item(host, actor, item.ref)
    try:
        spec = _permission(effect, actor)
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    owner = _require_damage_recipient_hand(host, item, spec)
    return owner if owner in host.active_seats else None


def _permits_proposed_spell(spec, effective, *, trigger_value=None):
    if spec.schema_version == NONHAND_PERMANENT_VERSION:
        from .kellan_the_kid import is_castable_permanent_type

        return (is_castable_permanent_type(type_parts(effective["type_line"])[0])
                and public_mana_value(effective) <= trigger_value)
    if spec.schema_version in (DAMAGED_PLAYER_HAND_CAST_VERSION, *COMBAT_CAST_VERSIONS):
        return True
    if spec.schema_version == 2:
        types, _, _ = type_parts(effective["type_line"])
        return bool(types.intersection(spec.shared_card_types))
    if spec.schema_version == COUNTER_ARTIFACT_HAND_CAST_VERSION:
        types, _, _ = type_parts(effective["type_line"])
        if "artifact" not in types:
            return False
    if spec.schema_version in (LEGENDARY_WIZARD_HAND_CAST_VERSION, EQUIPPED_DAMAGE_INSTANT_SORCERY_VERSION):
        types, _, _ = type_parts(effective["type_line"])
        if not native.native_bounded_hand_instant_or_sorcery(tuple(types)):
            return False
    return spec.mana_value_limit.permits(public_mana_value(effective))


def _require_announced_x_cast(host, item, spec):
    from .announced_x_damage_hand_cast import is_closed_announced_x_damage_hand_cast_program

    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind not in {"spell", "spell_copy"} or len(item.targets) != 1
            or item.x_value is not None and type(item.x_value) is not int
            or spec.mana_value_limit.maximum != (item.x_value or 0)
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_announced_x_damage_hand_cast_program(program)):
        raise GameRuleError("The hand cast must retain the original resolving spell and its announced X")


def _require_announced_x_hand_cast(host, item, spec):
    program = host.semantics.get(item.semantic_key) if item is not None else None
    ceilings = tuple(
        effect for effect in nested_effects(program.effects)
        if is_announced_x_hand_cast_effect(effect)
    ) if program is not None else ()
    if any(not has_announced_x_hand_cast_amount(effect) for effect in ceilings):
        _require_announced_x_cast(host, item, spec)
        return

    x = item.x_value if item is not None else None
    error = "The hand cast ceiling changed from its resolving spell's announced X"
    if (not ceilings or (program.event, program.active_zone) != ("resolve", "stack")
            or item.kind not in {"spell", "spell_copy"} or not host.semantic_program_is_current_trusted(program)
            or type(x) is not int or x < 0 or spec.mana_value_limit.maximum != x):
        raise GameRuleError(error)
    try:
        required = {
            capability for effect in ceilings
            for capability in bounded_hand_cast_payload_dependencies(effect)
        }
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(error) from exc
    if not required.issubset(program.capability_dependencies):
        raise GameRuleError(error)


def counter_artifact_hand_cast_runtime_dependencies(program):
    marked = tuple(effect for effect in nested_effects(program.effects) if is_counter_artifact_hand_cast_effect(effect))
    if not marked:
        return ()
    if ((program.event, program.active_zone) != ("activate", "battlefield")
            or tuple(program.effects) != marked or len(marked) != 1 or program.target_schema is not None
            or program.event_condition is not None or (program.cost_schema or {}).get("tap_source") is not True):
        raise ValueError("Counter-bounded artifact casting requires the original tap activation")
    return bounded_hand_cast_payload_dependencies(marked[0])


def _require_counter_artifact_hand_cast(host, item, spec):
    from ..scalar_effect_amounts import resolve_scalar_effect_amount

    program = host.semantics.get(item.semantic_key) if item is not None else None
    try:
        required = counter_artifact_hand_cast_runtime_dependencies(program) if program is not None else ()
        if (not required or not set(required) <= set(program.capability_dependencies)
                or item.kind not in {"activated_ability", "activated_ability_copy"}
                or not host.semantic_program_is_current_trusted(program)):
            raise ValueError("The artifact permission lost its original resolving activation")
        template = program.effects[0][BOUNDED_HAND_CAST_FIELD]["mana_value_limit"]["maximum"]
        if spec.mana_value_limit.maximum != resolve_scalar_effect_amount(host, template, item):
            raise ValueError("The artifact permission changed the original source counter amount")
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


def _require_clash_permission(host, item, spec):
    from .clash import ClashOutcome, clash_runtime_dependencies

    program = host.semantics.get(item.semantic_key)
    context = item.context
    event_id = context.get("clash_event_id")
    try:
        required = clash_runtime_dependencies(program) if program is not None else ()
        if (not required or program.event != "clash.won" or context.get("event") != "clash.won"
                or not set(required) <= set(program.capability_dependencies)
                or not host.semantic_program_is_current_trusted(program)
                or BoundedHandCastSpec.from_effect(program.effects[1]) != spec
                or type(event_id) is not int or item.targets):
            raise ValueError("The clash permission lost its original win trigger")
        event = next((e for e in reversed(host.state.events) if e.event_id == event_id), None)
        if event is None or event.code != "clash.result":
            raise ValueError("The clash permission requires a committed clash")
        result = ClashOutcome.restore(event.to_dict()["details"]["replay"])
        if (result.winner is None or context.get("player") != result.winner
                or event.actor != result.actor or event.details.get("winner") != result.winner
                or not any(row.get("kind") == "clash.win_discovery"
                           and row.get("player") == result.winner and row.get("clash_event_id") == event_id
                           for row in host.state.annotations)
                or item.controller != result.winner and not context.get("copied_from_stack")):
            raise ValueError("The clash permission lost its original winner")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


def _option_pairs(host, actor, spec, *, item=None):
    if (spec.schema_version == HIDDEN_HAND_GUESS_VERSION
            or item is not None and "private_hand_guess_commitment" in item.context):
        raise GameRuleError("A private choice may never enumerate the whole hand for casting")
    pairs = []
    owner = actor
    trigger_value = None
    if item is not None and (item.context.get("event") == "clash.won"
                             or "clash_event_id" in item.context):
        _require_clash_permission(host, item, spec)
    if spec.schema_version == NONHAND_PERMANENT_VERSION:
        from .kellan_the_kid import is_nonhand_origin, kellan_runtime_dependencies

        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not kellan_runtime_dependencies(program)
                or item.context.get("event") != "spell.cast"
                or item.context.get("controller") != actor
                or not is_nonhand_origin(item.context.get("from"))):
            raise GameRuleError("The free permanent requires the original controller's nonhand spell cast")
        trigger_value = public_mana_value(item.context)
    if spec.schema_version == ANNOUNCED_X_HAND_CAST_VERSION:
        _require_announced_x_hand_cast(host, item, spec)
    if spec.schema_version in EQUIPPED_DAMAGE_HAND_CAST_VERSIONS:
        _require_equipped_damage_hand_cast(host, item, spec)
    if spec.schema_version == COUNTER_ARTIFACT_HAND_CAST_VERSION:
        _require_counter_artifact_hand_cast(host, item, spec)
    if spec.schema_version == DAMAGED_PLAYER_HAND_CAST_VERSION:
        owner = _require_damage_recipient_hand(host, item, spec)
        if owner not in host.active_seats:
            return ()
    if spec.schema_version in COMBAT_CAST_VERSIONS:
        _require_own_combat_hand_cast(host, item, spec)
    origin = "command" if spec.schema_version == COMBAT_COMMANDER_VERSION else "hand"
    player = host.state.players[owner]
    for object_id in player.zones[origin]:
        card = host.state.cards[object_id]
        if origin == "command" and (not card.is_commander or card.owner != actor):
            continue
        if card.zone != origin or card.owner != owner:
            raise GameRuleError('The hand free cast contains an invalid owned hand object')
        pairs.extend(fingerprinted_cast_option_pairs(
            host, actor, card, origin=origin, id_prefix="bounded-hand",
            method_filter=lambda method, _face: method is None or (origin == "hand" and method == "fuse" and owner == actor),
            offer_filter=lambda method, face, _card=card: _permits_proposed_spell(
                spec,
                host._effective_card_data(prospective_cast_card(
                    host, characteristic_cast_view(host, _card, host.card_record(_card), method)[0], face,
                )), trigger_value=trigger_value,
            ),
            include_card_ref_in_id=True, label_from_offer=False,
        ))
    return tuple(pairs)


def bounded_hand_cast_options(host, *, item, actor, effect):
    if effect.get("op") == HIDDEN_HAND_GUESS_OPERATION:
        from .hidden_hand_guess import hand_guess_options

        return hand_guess_options(host, item, actor, effect)
    if item is None:
        raise GameRuleError('A hand free cast requires its resolving stack item')
    _live_item(host, actor, item.ref)
    try:
        spec = _permission(effect, actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    return tuple(public for public, _, _ in _option_pairs(host, actor, spec, item=item))


def execute_bounded_hand_cast(host, intent):
    item = _live_item(host, intent.actor, intent.stack_ref)
    if intent.spec.schema_version == HIDDEN_HAND_GUESS_VERSION:
        from .hidden_hand_guess import commit_hand_guess

        pairs = commit_hand_guess(host, item, intent)
        if pairs is None:
            return
    else:
        pairs = _option_pairs(host, intent.actor, intent.spec, item=item)
    if discover_options_fingerprint(tuple(public for public, _, _ in pairs)) != intent.options_fingerprint:
        raise GameRuleError('The hand free cast choices changed before completion')
    if intent.response is None:
        return
    response = thaw_value(intent.response)
    option_id = response.get('cost_option')
    if item.context.get("event") == "clash.won" and (
            type(option_id) is not str or not option_id or type(response.get("card")) is not str
            or any(field in response for field in ("free", "payment_id", "resolving_payment", "mana_cost"))):
        raise GameRuleError("Select an issued clash spell and price")
    matches = [(option, card) for public, option, card in pairs
               if option_id in (None, public['id']) and response.get('card', card.ref) == card.ref
               and response.get('face') in (None, option['face'])
               and response.get('cast_method') in (None, option['cast_method'])]
    origin = "command" if intent.spec.schema_version == COMBAT_COMMANDER_VERSION else "hand"
    if len(matches) != 1 or response.get('from', origin) != origin:
        raise GameRuleError('Select one currently issued hand free cast option')
    option, card = matches[0]
    original = card.logical_object_id
    response.update(card=card.ref, cost_option=option['id'], auto_pay=True)
    response['from'] = origin
    for field in ('face', 'cast_method'):
        if option[field] is not None:
            response[field] = option[field]
    commit_resolving_cast(host, actor=intent.actor, response=response, origin=origin,
        payment_id=f'{item.ref}:bounded-hand:{original}', replacement_selections=intent.replacement_selections,
        authorized_hand_incarnation=original if card.owner != intent.actor else None)
    current = host.state.cards[card.object_id]
    if (current.zone != 'stack' or current.controller != intent.actor or current.logical_object_id == original
            or not any(row.kind == 'spell' and row.card_object_id == current.object_id for row in host.state.stack)):
        raise StateInvariantError('The selected hand card created no spell')
