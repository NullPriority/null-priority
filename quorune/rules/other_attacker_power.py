"""A source attack with an optional, resolution-locked power bonus."""
from ..native_rules import native
native_other_attacker_power_body = native.native_other_attacker_power_body
native_other_attacker_power_snapshot = native.native_other_attacker_power_snapshot
from .scope_store_common import resolving_stack_item
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY
from .attack_food_bonus import ATTACK_FOOD_SOURCE_CONDITION
from .effect_shape_walkers import contains_nested_key

FIELD = "other_attackers_source_power_version"
# The marker has no embedded scalar expression. The native resolution
# snapshot invokes the source-power owner, retained in DEPENDENCIES below.
MECHANICS = ("fixed-optional-effect-choice", "cr-611-continuous-effects")
DEPENDENCIES = ("effect.choice.optional_fixed", "continuous.resolution.fixed_characteristics_until_end_of_turn",
                SCALAR_AMOUNT_CAPABILITY, "trigger.event.normalized_self_attack", "trigger.placement.apnap")


def child():
    return {"op": "modify_all_matching_permanents_until_end_of_turn", FIELD: 1}


def wrapper():
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [child()]}


ATTACHED = {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"}
DIRECT = "other_attackers_opponent_bonus_version"
DIRECT_DEPS = ("trigger.event.normalized_public_action", "trigger.placement.apnap",
               "attachment.reference.current_or_lki", "continuous.resolution.fixed_characteristics_until_end_of_turn")


def direct():
    return {"op": "modify_all_matching_permanents_until_end_of_turn", DIRECT: 1}


def compile_attack(binding, body):
    if ((binding.event.value, binding.variant, binding.active_zone) ==
            ("creature.attacks", "enchanted_creature_attacks", "battlefield")
            and body == binding.body and FrozenMap(binding.event_condition or {}) == FrozenMap(ATTACHED)
            and " ".join(body.split()).replace("’", "'").casefold() ==
            "each other creature that's attacking one of your opponents gets +1/+1 until end of turn."):
        return "attached-other-attackers-opponent-bonus-v1", (direct(),), None, ("cr-611-continuous-effects",)
    if ((binding.event.value, binding.variant, binding.active_zone) == ("creature.attacks", "source_attacks", "battlefield")
            and body == binding.body and FrozenMap(binding.event_condition or {}) == FrozenMap(ATTACK_FOOD_SOURCE_CONDITION)
            and native_other_attacker_power_body(body)):
        return "optional-other-attackers-source-power-v1", (wrapper(),), None, MECHANICS


def node_dependencies(effects, target_schema, mechanics):
    if (target_schema is None and len(effects) == 1 and "cr-611-continuous-effects" in mechanics
            and FrozenMap(effects[0]) == FrozenMap(direct()) and type(effects[0][DIRECT]) is int):
        return DIRECT_DEPS
    if (target_schema is None and len(effects) == 1 and set(MECHANICS) <= set(mechanics)
            and FrozenMap(effects[0]) == FrozenMap(wrapper())
            and type(effects[0]["effects"][0][FIELD]) is int):
        return DEPENDENCIES
    return ()


def dependencies(program):
    if contains_nested_key((program.effects, program.handlers), DIRECT):
        if (program.handlers or program.cost_schema is not None or program.trigger_limit is not None
                or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
                or FrozenMap(program.event_condition or {}) != FrozenMap(ATTACHED)
                or node_dependencies(program.effects, program.target_schema, program.coverage) != DIRECT_DEPS):
            raise ValueError("Expected enchanted creature attack")
        return DIRECT_DEPS
    if not contains_nested_key((program.effects, program.handlers), FIELD):
        return ()
    if (program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(ATTACK_FOOD_SOURCE_CONDITION)
            or not node_dependencies(program.effects, program.target_schema, program.coverage)):
        raise ValueError("Expected optional other-attacker bonus from source attack")
    return DEPENDENCIES


def validate_child(effect):
    if type(effect.get(FIELD)) is not int or FrozenMap(effect) != FrozenMap(child()):
        raise ValueError("Malformed other-attacker bonus")


def resolve(host, effect, actor):
    raw = {k: v for k, v in effect.items() if k not in ("_runtime_source", "reason")}
    if DIRECT not in raw:
        validate_child(raw)
    elif FrozenMap(raw) != FrozenMap(direct()) or type(raw[DIRECT]) is not int:
        raise ValueError("Malformed other attacker opponent bonus")
    source, item = resolving_stack_item(host, effect)
    if item is None or item.controller != actor or actor not in host.active_seats:
        raise ValueError("Missing resolving attack controller")
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program) or not dependencies(program):
        raise ValueError("Missing original trusted source attack")
    if DIRECT in raw:
        from ..native_rules import native
        native_contract_attacks_opponent = native.native_contract_attacks_opponent
        from .other_attacker_token_modes import _other_attacking_creatures

        from ..attack_transition_model import AttackTransitionEvent

        attack = AttackTransitionEvent.from_dict(item.context.get("attack_transition"))
        participant = next((row for row in attack.participants
                            if row.reference == item.context.get("card")), None)
        if (participant is None or attack.transition_id != item.context.get("event_id")
                or participant.controller != item.context.get("controller")
                or not any(row.attacker_object_id == participant.object_id
                           and row.recipient.reference == item.context.get("defender")
                           for row in attack.assignments)):
            raise ValueError("Missing enchanted attacker in the original declaration")
        identity = participant.logical_object_id
        if (dependencies(program) != DIRECT_DEPS or not set(DIRECT_DEPS) <= set(program.capability_dependencies)
                or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
                or item.context.get("currently_resolving") is not True
                or item.context.get("event") != "creature.attacks" or not isinstance(identity, str) or not identity):
            raise ValueError("Expected trusted resolving attached attack")
        active = list(host.active_seats)
        return 1, tuple(card for card in _other_attacking_creatures(host, identity)
                        if card.attacking == host.state.combat.attackers[card.object_id]
                        and native_contract_attacks_opponent(actor, card.attacking, active))
    if dependencies(program) != DEPENDENCIES:
        raise ValueError("Expected optional attack bonus")
    power, members = native_other_attacker_power_snapshot(host, item, True)
    cards = tuple(host.state.cards[key] for key, _ in members)
    if any(card.logical_object_id != identity for card, (_, identity) in zip(cards, members)):
        raise ValueError("Attacker identity changed")
    return power, cards
