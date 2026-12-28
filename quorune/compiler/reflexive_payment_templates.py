from __future__ import annotations

"""One represented fixed action followed by its separate reflexive body."""

import hashlib
from . import regex_working_set as re

from ..creature_power_damage_model import CREATURE_POWER_DAMAGE_OPERATION, occurrence_power_damage_in
from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
from ..reflexive_trigger_model import (
    BOUND_REFLEXIVE_PROGRAM_VERSION, REFLEXIVE_PAYMENT_MECHANIC,
    SELECTED_SACRIFICE_REFLEXIVE_PROGRAM_VERSION, ReflexiveTriggerProgram,
)
from ..creature_subtypes import canonical_creature_subtype
from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC, ScalarAmountOrigin, ScalarEffectAmountSpec
from ..util import stable_json
from .fixed_effect_payment_templates import fixed_effect_payment_spec
from .source_self_effect_templates import pin_source_result_incarnation


_PAID_POWER_DAMAGE = re.compile(
    r"(?P<source>[^.]+?) deals damage equal to (?:that creature['\u2019]s|the sacrificed creature['\u2019]s)"
    r" power to (?P<target>any target|target creature)"
    r"(?: and you (?P<tokens>create [^.]+ tokens?))?\."
    r"(?: If the sacrificed creature was a (?P<subtype>[^.]+?), (?P=source) deals twice that much damage instead\.)?",
    re.I,
)


def _compile_paid_power_result(body, compile_effect):
    match = _PAID_POWER_DAMAGE.fullmatch(body)
    if match is None:
        return None
    subtype = canonical_creature_subtype(match['subtype'])
    if match['subtype'] is not None and subtype is None:
        return None
    text = f"{match['source']} deals 1 damage to {match['target']}."
    if match['tokens']:
        text += f" You {match['tokens']}."
        from .fixed_effect_clause_sequences import fixed_effect_clause_sequence_template
        sequence = fixed_effect_clause_sequence_template(text, compile_clause=compile_effect)
        compiled = sequence.compiled() if sequence is not None else (None, (), None, ())
    else:
        compiled = compile_effect(text)
    template, effects, schema, mechanics = compiled
    if (template is None or schema is None or not effects or effects[0].get('op') != 'damage'
            or effects[0].get('source') != '$source' or effects[0].get('amount') != 1):
        return None
    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.REFLEXIVE_PAID_CREATURE, characteristic='power',
                                    schema_version=11, double_for_subtype=subtype)
    damage = {**effects[0], 'amount': amount.to_dict()}
    return template, (damage, *effects[1:]), schema, (*mechanics, SCALAR_AMOUNT_MECHANIC)


def _compile_attack_discard_result(body, compile_effect):
    counter = 'Put a +1/+1 counter on target attacking creature.'
    if ' '.join(body.split()).casefold() != (counter + ' It gains trample until end of turn.').casefold():
        return None
    first = compile_effect(counter)
    second = compile_effect('Target attacking creature gains trample until end of turn.')
    if (first[0] is None or second[0] is None or first[2] is None or first[2] != second[2]
            or len(first[1]) != 1 or len(second[1]) != 1):
        return None
    return ('attacking-counter-then-trample-v1', (*first[1], *second[1]), first[2],
        tuple(dict.fromkeys((*first[3], *second[3]))))


def reflexive_payment_template(text, *, compile_effect, bound_trigger=False, allow_attack_discard=False):
    match = re.fullmatch(r'You may (?P<cost>.+?)\. When you do, (?P<body>.+)', text.strip(), re.I)
    if match is None:
        return None
    payment = fixed_effect_payment_spec(match['cost'], allow_source_sacrifice=bound_trigger)
    if (payment is None or bound_trigger and payment.kind not in {'mana', 'energy', 'sacrifice', 'source_sacrifice', 'discard'}
            or re.search(r'\b(?:when you|if you do|this way)\b', match['body'], re.I)):
        return None
    selected_sacrifice = bound_trigger and payment.kind == 'sacrifice'
    paid_result = _compile_paid_power_result(match['body'], compile_effect) if selected_sacrifice else None
    if bound_trigger and payment.kind == 'discard':
        if not allow_attack_discard:
            return None
        compiled = _compile_attack_discard_result(match['body'], compile_effect)
    else:
        compiled = paid_result or compile_effect(match['body'])
    if compiled is None or compiled[0] is None:
        return None
    compiled = pin_source_result_incarnation(compiled)
    effects = compiled[1]
    occurrence = any(occurrence_power_damage_in(effects))
    if occurrence and (not bound_trigger or selected_sacrifice):
        return None
    if re.search(r'\bits (?:power|toughness)\b', match['body'], re.I) and not (
        bound_trigger and len(effects) == 1 and effects[0].get('op') == CREATURE_POWER_DAMAGE_OPERATION
    ):
        return None
    version = BOUND_REFLEXIVE_PROGRAM_VERSION if bound_trigger else 1
    if selected_sacrifice:
        version = SELECTED_SACRIFICE_REFLEXIVE_PROGRAM_VERSION
    try:
        program = ReflexiveTriggerProgram(
            effects=effects, target_schema=compiled[2], mechanic_ids=compiled[3],
            schema_version=version,
        )
    except (TypeError, ValueError, KeyError):
        return None
    return _payment_result(payment, program)


def _payment_result(payment, program):
    from ..rules.reflexive_payment_shapes import reflexive_payment_parts, reflexive_program_capabilities
    if not reflexive_program_capabilities(program):
        return None
    effect = {'op': 'offer_optional_mana_payment', 'schema_version': 4, 'player': '$controller',
        'payment': payment.to_dict(), 'reflexive_program': program.to_dict()}
    if payment.kind == 'mana':
        effect['cost'] = dict(payment.requirements)
    try:
        reflexive_payment_parts(effect)
    except (TypeError, ValueError, KeyError):
        return None
    identity = hashlib.sha256(stable_json(effect).encode('utf-8')).hexdigest()[:16]
    return ('fixed-reflexive-payment-' + identity + '-v1', (effect,), None,
        (FIXED_EFFECT_PAYMENT_MECHANIC, REFLEXIVE_PAYMENT_MECHANIC))


def bound_discard_defender_stat_result(binding, body):
    """CR 603.12. The source attack takes no target, only its paid child does."""
    from ..rules.reflexive_payment_shapes import (
        BOUND_DISCARD_DEFENDER_STAT_TEMPLATE, bound_discard_defender_stat_child,
    )

    if (binding.variant != "source_attacks" or binding.event.value != "creature.attacks"
            or binding.active_zone != "battlefield" or binding.body != body
            or binding.event_condition != {"field": "card", "op": "eq", "value": "$source.ref"}):
        return None
    expected = ("You may discard a card. When you do, target creature defending player controls "
                "gets -X/-X until end of turn, where X is the number of artifacts you control "
                "plus the number of artifact cards in your graveyard.")
    if " ".join(body.split()).casefold() != expected.casefold():
        return None
    payment = fixed_effect_payment_spec("discard a card")
    if payment is None:
        return None
    result = _payment_result(payment, bound_discard_defender_stat_child())
    return (BOUND_DISCARD_DEFENDER_STAT_TEMPLATE, *result[1:]) if result is not None else None


def bound_attack_count_evasion_result(binding, body):
    """The attack creates an untargeted offer. Only payment creates the creature target."""
    from ..rules.reflexive_payment_shapes import ATTACK_COUNT_EVASION_TEMPLATE, attack_count_evasion_child

    if (binding.variant != "controller_attack_batch" or binding.event.value != "creature.attacks"
            or binding.active_zone != "battlefield" or binding.body != body
            or binding.event_condition != {"field": "controller", "op": "eq", "value": "$source.controller"}):
        return None
    text = " ".join(body.replace("’", "'").split()).casefold()
    offer, _, result = text.partition(". when you do, ")
    if (offer != "you may pay {r}{g}{w}{u}"
            or result != "target creature gets +1/+0 until end of turn for each creature you control "
                         "and can't be blocked this turn."):
        return None
    payment = fixed_effect_payment_spec(offer.removeprefix("you may ").upper())
    if payment is None:
        return None
    result = _payment_result(payment, attack_count_evasion_child())
    return (ATTACK_COUNT_EVASION_TEMPLATE, *result[1:]) if result is not None else None


def bound_energy_attack_angel_result(binding, text):
    from ..rules.reflexive_payment_shapes import (
        BOUND_ENERGY_ATTACK_ANGEL_MECHANICS, BOUND_ENERGY_ATTACK_ANGEL_TEMPLATE, bound_energy_attack_angel_child,
    )

    if (binding.event.value, binding.variant, binding.active_zone) != ("creature.attacks", "controller_attack_batch", "battlefield"):
        return None
    material = " ".join(text.split())
    expected = ("You may pay {E}{E}{E}. When you do, put two +1/+1 counters and a flying counter "
                "on target attacking creature. It becomes an Angel in addition to its other types.")
    if material.casefold() != expected.casefold():
        return None
    effects, schema = bound_energy_attack_angel_child()
    result = reflexive_payment_template(
        material, compile_effect=lambda _body: (BOUND_ENERGY_ATTACK_ANGEL_TEMPLATE, effects, schema,
                                                 BOUND_ENERGY_ATTACK_ANGEL_MECHANICS),
        bound_trigger=True,
    )
    return (BOUND_ENERGY_ATTACK_ANGEL_TEMPLATE, *result[1:]) if result is not None else None


def binding_aware_reflexive_payment_template(text, *, compile_result, allow_attack_discard=False):
    requires_current_ability = False

    def compile_child(body):
        nonlocal requires_current_ability
        compiled, child_requires_current_ability = compile_result(body)
        if compiled[0] is not None:
            requires_current_ability |= child_requires_current_ability
        return compiled

    compiled = reflexive_payment_template(text, compile_effect=compile_child, bound_trigger=True,
        allow_attack_discard=allow_attack_discard)
    return (compiled, requires_current_ability) if compiled is not None else None
