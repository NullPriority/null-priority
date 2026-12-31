"""Deal fixed source damage to the original attacker's actual recipient."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_transition_model import AttackRecipient, AttackRecipientKind, AttackTransitionEvent
from ..qualified_attack_model import ATTACK_FACT_PREFIX, QUALIFIED_ATTACK_CAPABILITY
from ..replacement.immutable import FrozenMap


FIELD = "declared_attacker_recipient_damage"
RECIPIENT_LKI = "declared_attacker_recipient_last_known"
TEMPLATE = "controlled-small-attacker-recipient-damage-v1"
UNBOUNDED_TEMPLATE = "controlled-attacker-recipient-damage-v2"
SOURCE_TEMPLATE = "source-attacker-recipient-damage-v3"


def condition(version=1):
    if version == 3:
        return {"field": "card", "op": "eq", "value": "$source.ref"}
    if version == 2:
        return {"field": "controller", "op": "eq", "value": "$source.controller"}
    return {"all": [
        {"field": ATTACK_FACT_PREFIX + "version", "op": "eq", "value": 1},
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": ATTACK_FACT_PREFIX + "types", "op": "contains_any", "value": ["creature"]},
        {"field": ATTACK_FACT_PREFIX + "power", "op": "lte", "value": 2},
    ]}


def instruction(version=1):
    return {"op": "damage", "source": "$source", "target": "$context.defender", "amount": 1, FIELD: version}


def node_capabilities(effects, target_schema, mechanics):
    if (target_schema is not None or len(effects) != 1 or "cr-120-damage" not in mechanics
            or effects[0] not in (instruction(), instruction(2), instruction(3))
            or type(effects[0]["amount"]) is not int or type(effects[0][FIELD]) is not int):
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities

    ordinary = fixed_damage_node_capabilities(
        effects=({"op": "damage", "source": "$source", "target": "$controller", "amount": 1},),
        target_schema=None, mechanic_ids=("cr-120-damage",),
    )
    return (*ordinary, QUALIFIED_ATTACK_CAPABILITY, "damage.result.planeswalker_loyalty",
            "damage.result.multitype_permanent", "trigger.event.normalized_public_action",
            "trigger.effect.fixed_event", "trigger.placement.apnap") if ordinary else ()


def program_dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    if not contains_nested_key((program.effects, program.handlers, program.target_schema), FIELD):
        return ()
    owned = node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not owned or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or "one_or_more_event_batch" in program.coverage
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition(program.effects[0][FIELD]))):
        raise ValueError("Attack-recipient damage requires its original controlled attacker scope")
    return owned


def _original_attacker(context):
    transition = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    ref, controller = context.get("card"), context.get("controller")
    participant = next((value for value in transition.participants if value.reference == ref), None)
    assignment = next((value for value in transition.assignments
                       if participant is not None and value.attacker_object_id == participant.object_id), None)
    if (transition.transition_id != context.get("event_id") or participant is None or assignment is None
            or participant.controller != controller or assignment.recipient.reference != context.get("defender")):
        raise ValueError("Attack-recipient damage lost its sealed attack assignment")
    return transition, participant


def interchangeable_attack_triggers(items, program):
    """Offer a presentation shortcut only for closed, same-recipient attacks.

    The resolver still has an individual sealed attacker per trigger. Keep all
    objects, priority windows and any later recipient changes in the game.
    """
    if (len(items) < 2 or not program or program.trust_level != "trusted" or program.requires_arbiter
            or program.event != "creature.attacks" or not program.effects or FIELD not in program.effects[0]):
        return False
    try:
        if not program_dependencies(program):
            return False
        expected_condition = FrozenMap(program.event_condition)
        first = items[0]
        facts = first.event_facts
        if not first.source_object_id or not first.source_logical_object_id or not facts.get("defender"):
            return False
        transition, _ = _original_attacker(facts)
        recipients = {row.attacker_object_id: row.recipient for row in transition.assignments}
        by_ref = {row.reference: row for row in transition.participants}
        for item in items:
            context = item.event_facts
            participant = by_ref.get(context.get("card"))
            if (item.source_ability_id != program.key or item.controller != first.controller
                    or item.source_object_id != first.source_object_id
                    or item.source_logical_object_id != first.source_logical_object_id
                    or item.payload["kind"] != "triggered_ability" or item.target_selection_required
                    or item.payload.get("modes") or item.payload.get("targets")
                    or item.intervening_condition != expected_condition
                    or "target_schema_override" in context or context.get("event") != "creature.attacks"
                    or context.get("attack_transition") != facts.get("attack_transition")
                    or context.get("event_id") != transition.transition_id or participant is None
                    or participant.controller != context.get("controller")
                    or context.get("defender") != facts["defender"]
                    or recipients[participant.object_id].reference != facts["defender"]):
                return False
        return True
    except (KeyError, TypeError, ValueError):
        return False


def _current_attack_recipient(host, transition, attacker):
    from ..native_rules import native
    native_live_equipped_attack_scope = native.native_live_equipped_attack_scope

    if host.state.phase != "combat" or host.state.turn_sequence != transition.turn_sequence:
        return None
    combat = host.state.combat
    scope = native_live_equipped_attack_scope(combat.attackers.get(attacker.object_id),
                                               combat.attack_target_context.get(attacker.object_id, {}))
    if scope is None:
        return None
    kind, reference, defender, logical = scope
    return AttackRecipient(AttackRecipientKind(kind), reference, defender, logical)


def departure_updates(host, frames, departing):
    updates = {}
    refs = {card.ref for card in departing.values()}
    for frame in frames:
        context = frame.get("context", {})
        if context.get("event") != "creature.attacks" or context.get("card") not in refs:
            continue
        program = host.semantics.get(frame["semantic_key"]) if frame.get("semantic_key") else None
        if program is None or not program_dependencies(program):
            continue
        transition, attacker = _original_attacker(context)
        card = departing.get((attacker.object_id, attacker.logical_object_id))
        if card is None:
            continue
        recipient = _current_attack_recipient(host, transition, card)
        updates[frame["ref"]] = {"attacker": card.logical_object_id,
                                  "recipient": recipient.to_dict() if recipient is not None else None}
    return updates


def bind_attack_recipient_damage(host, item, effect):
    context = item.context
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or context.get("event") != "creature.attacks" or context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not program_dependencies(program) or effect != program.effects[0]):
        raise ValueError("Attack-recipient damage requires its original trusted resolving trigger")
    transition, attacker = _original_attacker(context)
    card = host.state.cards.get(attacker.object_id)
    if card is not None and card.zone == "battlefield" and not card.phased_out and card.logical_object_id == attacker.logical_object_id:
        recipient = _current_attack_recipient(host, transition, card)
    else:
        receipt = context.get(RECIPIENT_LKI)
        if (not isinstance(receipt, Mapping) or set(receipt) != {"attacker", "recipient"}
                or receipt["attacker"] != attacker.logical_object_id):
            raise ValueError("The departed attacker lacks its last combat recipient")
        recipient = AttackRecipient.from_dict(receipt["recipient"]) if receipt["recipient"] is not None else None
    if recipient is None or recipient.kind is AttackRecipientKind.BATTLE:
        return None
    if recipient.kind is AttackRecipientKind.PLAYER:
        if recipient.reference not in host.active_seats:
            return None
    else:
        permanent = host.state.cards.get(recipient.logical_object_id.rpartition("@")[0])
        if (permanent is None or permanent.zone != "battlefield" or permanent.phased_out
                or permanent.logical_object_id != recipient.logical_object_id or permanent.ref != recipient.reference
                or "planeswalker" not in host._effective_type_parts(permanent)[0]):
            return None
    return {"op": "damage", "source": "$source", "target": recipient.reference, "amount": 1}
