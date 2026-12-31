"""Bind a resolution energy payment to one declared attacking creature."""

from collections.abc import Mapping

from ..qualified_attack_model import ATTACK_FACT_PREFIX, QUALIFIED_ATTACK_CAPABILITY, QUALIFIED_ATTACK_VARIANT
from ..replacement.immutable import immutable_fingerprint


SOURCE_TAP = "trigger.attack.pay_two_energy_counter_and_tap"
ATTACKER_CHOICE = "trigger.attack.artifact_creature_may_pay_energy_choice_counter"
ENERGY_PAYMENT = "cost.energy.fixed_resolution_payment"
CHOICE_FIELD = "paid_attacker_counter_choice"
KINDS = ("+1/+1", "first strike", "trample")
_PAYMENT = "offer_optional_mana_payment"
_CHOICE_MECHANICS = ("cr-122-counters", "first-strike", "trample")
_TAP_MECHANICS = ("cr-122-counters", "fixed-effect-clause-sequence", "cr-115-targets",
                  "fixed-homogeneous-target-set", "tap-and-untap")
_COMMON = (ENERGY_PAYMENT, "effect.choice.optional_fixed_mana_payment",
           "counter.producer.fixed_effect", "counter.placement.quantity_replacement",
           "counter.producer.fixed_event_trigger", "trigger.placement.apnap")
REQUIRED = {
    SOURCE_TAP: (*_COMMON, SOURCE_TAP, "trigger.event.normalized_self_attack", "permanent.tap.effect",
                 "target.revalidate_resolution", "resolution.effect.fixed_homogeneous_target_set",
                 "resolution.effect_sequence.fixed_clauses"),
    ATTACKER_CHOICE: (*_COMMON, ATTACKER_CHOICE, "trigger.event.normalized_public_action",
                      QUALIFIED_ATTACK_CAPABILITY, "counter.characteristic.keyword"),
}


def _same(actual, expected):
    return immutable_fingerprint(actual) == immutable_fingerprint(expected)


def defender_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
            "controller_seat": "$context.defending_player", "up_to": 1}


def attack_condition(owner):
    if owner == SOURCE_TAP:
        return {"field": "card", "op": "eq", "value": "$source.ref"}
    return {"all": [
        {"field": ATTACK_FACT_PREFIX + "version", "op": "eq", "value": 1},
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        *({"field": ATTACK_FACT_PREFIX + "types", "op": "contains_any", "value": [kind]}
          for kind in ("artifact", "creature")),
    ]}


def _counter(card, source, kind):
    return {"op": "place_counters", "card": card, "source": source, "counter": kind, "amount": 1}


def _choice(*, actor="$controller", attacker="$context.card", stack="$stack", scope=1):
    return {
        "op": "choose_option", CHOICE_FIELD: scope, "player": actor,
        "prompt": "Choose a counter for the attacking artifact creature.",
        "options": [{"id": kind, "label": kind.title()} for kind in KINDS],
        "then_by_choice": {kind: [_counter(attacker, stack, kind)] for kind in KINDS},
    }


def payment_parts(owner, cost):
    if owner == SOURCE_TAP:
        effects = [_counter("$source.zone_object", "$source", "+1/+1"),
                   {"op": "tap_targets", "cards": "$targets", "maximum_targets": 1}]
        schema, mechanics = defender_schema(), _TAP_MECHANICS
    elif owner == ATTACKER_CHOICE:
        effects, schema, mechanics = [_choice()], None, _CHOICE_MECHANICS
    else:
        raise ValueError("Unsupported attack result")
    wrapper = {"op": _PAYMENT, "schema_version": 2, "player": "$controller",
               "payment": cost.to_dict(), "effects": effects}
    return wrapper, schema, ("fixed-optional-mana-payment", *mechanics)


def choice_component(effect, target_schema, mechanics):
    from ..keyword_counters import keyword_counter_mechanic

    if (target_schema is not None or not set(_CHOICE_MECHANICS).issubset(mechanics)
            or not _same(effect, _choice())
            or any(keyword_counter_mechanic(kind) not in mechanics for kind in KINDS[1:])):
        return ()
    return ATTACKER_CHOICE, "counter.producer.fixed_effect", "counter.characteristic.keyword"


def _marked(effects):
    for effect in effects:
        if not isinstance(effect, Mapping):
            continue
        if CHOICE_FIELD in effect:
            return ATTACKER_CHOICE
        if effect.get("op") != _PAYMENT:
            continue
        children = effect.get("effects")
        if not isinstance(children, (list, tuple)):
            continue
        if any(isinstance(child, Mapping) and CHOICE_FIELD in child for child in children):
            return ATTACKER_CHOICE
        if (isinstance(effect.get("payment"), Mapping) and effect["payment"].get("kind") == "energy"
                and len(children) == 2 and all(isinstance(child, Mapping) for child in children)
                and {child.get("op") for child in children} == {"place_counters", "tap_targets"}):
            return SOURCE_TAP
    return None


def payment_owner(effects, target_schema, mechanics):
    """None leaves unrelated payments alone. An empty result rejects a partial match."""
    from ..fixed_effect_payment import FixedEffectPaymentSpec

    owner = _marked(effects)
    if owner is None:
        return None
    price = FixedEffectPaymentSpec("energy", amount=2 if owner == SOURCE_TAP else 1)
    wrapper, schema, expected = payment_parts(owner, price)
    if (not set(expected).issubset(mechanics) or not _same(effects, [wrapper])
            or not _same(target_schema, schema)):
        return ()
    return REQUIRED[owner]


def matches_binding(binding, owner):
    variant = "source_attacks" if owner == SOURCE_TAP else QUALIFIED_ATTACK_VARIANT
    return ((binding.event.value, binding.active_zone, binding.variant) == ("creature.attacks", "battlefield", variant)
            and _same(binding.event_condition, attack_condition(owner)))


def runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .fixed_effect_payment_shapes import fixed_effect_payment_node_capabilities

    claimed = set(REQUIRED).intersection(program.capability_dependencies)
    owner = _marked(program.effects)
    if not claimed and owner is None:
        return ()
    if not owner or claimed != {owner}:
        raise ValueError("Attack counter payment lost its declared result")
    template = ("fixed-counter-source-attacks-trigger-v1" if owner == SOURCE_TAP
                else "fixed-counter-public-attack-trigger-v1")
    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.cost_schema is not None or program.trigger_limit is not None or program.handlers
            or program.provenance.get("template_id") != template
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or {"one_or_more_event_batch", "intervening_condition"}.intersection(program.coverage)
            or not _same(program.event_condition, attack_condition(owner))):
        raise ValueError("Payment requires one original ungrouped declared attack")
    caps = fixed_effect_payment_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not set(REQUIRED[owner]).issubset(caps):
        raise ValueError("Attack cost, target and ordered result must remain bound")
    return caps


def defender_target_dependencies(program):
    from .event_player_result_shapes import _event_player_reference_is_closed

    required = runtime_dependencies(program)
    if (SOURCE_TAP not in required or not _same(program.target_schema, defender_schema())
            or not _event_player_reference_is_closed(program, "$context.defending_player")):
        raise ValueError("Choose at most one creature of this attack's defending player")
    return required


def current_defender_schema(host, item, schema):
    """Follow the original attack for CR 508.5, including a reassigned recipient."""
    from .attacker_mana_payment import _original_attack
    from .reflexive_triggers import _attack_defender

    attacker, assignment = _original_attack(item.context)
    original = assignment.recipient.defending_player
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("event") != "creature.attacks" or attacker.object_id != item.source_object_id
            or attacker.logical_object_id != item.context.get("source_logical_object_id")
            or not _same(schema, {**defender_schema(), "controller_seat": original})):
        raise ValueError("Defending creature target lost its declaration scope")
    current = _attack_defender(host, attacker.object_id, item.context, original)
    return {**schema, "controller_seat": current}


def bind_attack_payment(host, item, effect):
    from .attacker_mana_payment import _original_attack

    owner = _marked((effect,))
    if not owner or effect.get("op") != _PAYMENT:
        return effect
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not set(runtime_dependencies(program)).issubset(program.capability_dependencies)
            or owner not in program.capability_dependencies or not _same(program.effects, [effect])
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("event") != "creature.attacks" or item.modes or item.controller not in host.active_seats):
        raise ValueError("The original attack triggered ability is unavailable")
    participant, _ = _original_attack(item.context)
    if owner == SOURCE_TAP:
        if (participant.object_id != item.source_object_id
                or participant.logical_object_id != item.context.get("source_logical_object_id")
                or len(item.targets) > 1 or any(not ref for ref in item.targets)):
            raise ValueError("The original attacking source or its target changed")
        return effect
    facts = item.context.get(ATTACK_FACT_PREFIX + "types")
    if (item.targets or not isinstance(facts, (tuple, list)) or not {"artifact", "creature"}.issubset(facts)
            or type(item.context.get(ATTACK_FACT_PREFIX + "version")) is not int
            or item.context[ATTACK_FACT_PREFIX + "version"] != 1):
        raise ValueError("Only a declared attacking artifact creature can receive this counter")
    scope = {
        "version": 1, "stack": item.ref, "program": program.key, "player": item.controller,
        "attacker": participant.reference, "object_id": participant.object_id,
        "incarnation": participant.logical_object_id, "energy_before": host.state.players[item.controller].energy,
    }
    return {**effect, "effects": [_choice(scope=scope)]}


def validate_paid_choice(effect, query, *, actor, stack_ref, response=None):
    """Recheck the paid occurrence before offering or accepting a scalar choice."""
    from ..semantic_choices.model import ScalarChoice, SemanticChoiceError

    scope = effect.get(CHOICE_FIELD)
    stack = query.stack_object(stack_ref)
    if (not isinstance(scope, Mapping) or set(scope) != {
            "version", "stack", "program", "player", "attacker", "object_id", "incarnation", "energy_before",
    } or type(scope["version"]) is not int or scope["version"] != 1
            or not all(type(scope[key]) is str and scope[key] for key in
                       ("stack", "program", "player", "attacker", "object_id", "incarnation"))
            or stack is None or stack.kind not in {"triggered_ability", "triggered_ability_copy"}
            or stack.targets or stack.modes or stack.controller != actor or actor not in query.active_seats
            or (scope["program"], scope["stack"], scope["player"]) != (stack.semantic_key, stack_ref, actor)
            or type(scope["energy_before"]) is not int or scope["energy_before"] < 1
            or query.player_counter(actor, "energy") != scope["energy_before"] - 1):
        raise SemanticChoiceError("The attack choice requires the original paid energy and resolving stack object")
    expected = _choice(actor=actor, attacker=scope["attacker"], stack=stack_ref, scope=scope)
    if response is not None:
        if (set(response) - {"action", "action_id", "a", "choice", "label", "reason", "cap", "choice_schema"}
                or type(response.get("choice")) is not str or response["choice"] not in KINDS
                or ("choice_schema" in response
                    and not _same(response["choice_schema"], ScalarChoice("choice", KINDS).choice_schema()))):
            raise SemanticChoiceError("Choose only one of the three printed counter kinds")
        expected.update(_choice_actor=actor, _legal_values=KINDS, _stack_label=stack.label,
                        _source_ref=effect.get("_source_ref"))
    if not _same(effect, expected):
        raise SemanticChoiceError("The original counter options, subject or payment changed")
    row = query.object(scope["attacker"], zones=("battlefield",))
    present = (row is not None and not row.phased_out and row.object_id == scope["object_id"]
               and row.logical_object_id == scope["incarnation"])
    if response is not None and not present:
        raise SemanticChoiceError("The originally offered attacker is no longer available")
    return present
