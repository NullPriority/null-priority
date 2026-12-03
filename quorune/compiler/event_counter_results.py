from __future__ import annotations

"""Whole fixed counter result on one typed public occurrence."""

from . import regex_working_set as re
from ..event_counter_reference import EVENT_ENTRY_OBJECT
from ..face_up_effect_model import TURN_FACE_UP_EVENT
from ..transform_timestamp_model import TRANSFORM_EVENT
from .fixed_counter_controller_effect_sequences import FIXED_COUNTER_CONTROLLER_SEQUENCE_MECHANIC
from .public_event_closure_variants import ATTACHED_CREATURE_ATTACK_VARIANTS

EVENT_COUNTER_CAPABILITY='counter.producer.fixed_event_object'
EVENT_COUNTER_MECHANIC='fixed-entry-event-object-counter'
PUBLIC_SOURCE_COUNTER_CAPABILITY='counter.producer.fixed_public_source_event'
PUBLIC_SOURCE_COUNTER_MECHANIC='fixed-public-event-source-counter'
PUBLIC_TARGET_COUNTER_MECHANIC='fixed-public-event-target-counter'


def attached_creature_subtype_counter_node(binding, *, node_id, line, span, capability_registry, capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..creature_subtypes import canonical_creature_subtype
    from ..replacement.immutable import FrozenMap
    from ..rules.attached_creature_counter_amount import (
        DEPENDENCIES, EVENT, EVENT_CONDITION, MECHANIC, TEMPLATE, VARIANT, attached_creature_subtype_counter_effect,
    )
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    if ((binding.event.value, binding.active_zone, binding.variant) != (EVENT, "battlefield", VARIANT)
            or not isinstance(binding.event_condition, dict) or FrozenMap(binding.event_condition) != EVENT_CONDITION):
        return None
    match = re.fullmatch(
        r"Put (?:a|one|1) \+1/\+1 counter on (?:the )?equipped creature\. "
        r"If (?:that creature is|it is|it['’]s|(?:the )?equipped creature is) (?:a|an) (?P<subtype>[a-z][a-z '\-’]*), "
        r"put (?:two|2) \+1/\+1 counters on (?:it|that creature) instead\.",
        " ".join(binding.body.split()), re.I,
    )
    subtype = canonical_creature_subtype(match["subtype"]) if match is not None else None
    if subtype is None:
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Equipped creature subtype counter amounts require a separate resolution authority",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=EVENT, event_condition=binding.event_condition, lowerable=not blocked, exact=not blocked,
        template_id=TEMPLATE, effects=(attached_creature_subtype_counter_effect(subtype),),
        mechanics=("cr-603-handling-triggered-abilities", "fixed-counter-event-trigger", "cr-122-counters",
                   *binding.event_mechanics, MECHANIC), runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def counter_placement_blocking_result(binding, body):
    from ..counter_placement_event_model import COUNTER_PLACEMENT_EVENT
    from ..replacement.immutable import FrozenMap
    from ..rules.counter_placement_blocking import (
        COUNTER_PLACEMENT_BLOCKING_MECHANICS, COUNTER_PLACEMENT_BLOCKING_TEMPLATE,
        counter_placement_blocking_condition, counter_placement_blocking_effect,
    )

    if ((binding.event.value, binding.active_zone) != (COUNTER_PLACEMENT_EVENT, "battlefield")
            or binding.variant != "counter_placement_one_or_more"
            or " ".join(body.split()).casefold()
            != "until end of turn, that creature can't be blocked by creatures your opponents control."
            or FrozenMap(binding.event_condition or {}) != FrozenMap(counter_placement_blocking_condition())):
        return None
    return (COUNTER_PLACEMENT_BLOCKING_TEMPLATE, (counter_placement_blocking_effect(),), None,
            COUNTER_PLACEMENT_BLOCKING_MECHANICS), True


def counter_recipient_control_result(binding, body):
    from ..counter_placement_event_model import COUNTER_PLACEMENT_EVENT
    from ..replacement.immutable import FrozenMap
    from ..rules.counter_recipient_control import (
        COUNTER_RECIPIENT_CONTROL_MECHANICS, COUNTER_RECIPIENT_CONTROL_TEMPLATE, counter_recipient_control_condition,
        counter_recipient_control_instructions,
    )

    if ((binding.event.value, binding.active_zone, binding.variant)
            != (COUNTER_PLACEMENT_EVENT, "battlefield", "counter_placement_one_or_more")
            or FrozenMap(binding.event_condition or {}) != FrozenMap(counter_recipient_control_condition())
            or " ".join(body.split()).casefold() != (
                "draw a card if you control that creature. if you don't control it, its controller loses 1 life."
            )):
        return None
    return (COUNTER_RECIPIENT_CONTROL_TEMPLATE, counter_recipient_control_instructions(),
            None, COUNTER_RECIPIENT_CONTROL_MECHANICS), True


def event_counter_threshold_result(binding, body, *, effect_template, card_name):
    from .life_gain_counted_results import life_gain_counter_reset_result

    if reset := life_gain_counter_reset_result(body, binding=binding):
        return reset
    if binding.variant != "enchanted_creature_attacks" or binding.event_condition != {
        "field": "source_attachment_target_ref", "op": "eq", "value": "$context.card",
    }:
        return None
    match = re.fullmatch(
        r"(?P<place>Put a \+1/\+1 counter on it\.) Then if it has "
        r"(?P<minimum>two|three|four|five) or more \+1/\+1 counters on it, sacrifice this Aura\.",
        body, re.I,
    )
    if match is None:
        return None
    placement = entry_event_counter_result(binding, match["place"], effect_template=effect_template, card_name=card_name)
    if placement is None:
        return None
    from ..rules.event_counter_threshold import EVENT_COUNTER_THRESHOLD_MECHANIC, event_counter_threshold_instruction

    compiled, current = placement
    minimum = {"two": 2, "three": 3, "four": 4, "five": 5}[match["minimum"].casefold()]
    return ("fixed-attached-attack-counter-threshold-v1",
            (*compiled[1], event_counter_threshold_instruction(minimum)), None,
            (*compiled[3], EVENT_COUNTER_THRESHOLD_MECHANIC)), current


def recipient_counter_damage_result(binding, body, *, card_name):
    from ..recipient_counter_occurrences import RECIPIENT_COUNTER_EVENT
    from ..rules.recipient_counter_damage import (
        RECIPIENT_COUNTER_DAMAGE_MECHANIC, RECIPIENT_COUNTER_VARIANT,
        recipient_counter_damage_condition, recipient_counter_damage_effect, recipient_counter_damage_target_schema,
    )
    from ..rules.source_references import SourceReferenceSpec

    if ((binding.event.value, binding.active_zone, binding.variant)
            != (RECIPIENT_COUNTER_EVENT, "battlefield", RECIPIENT_COUNTER_VARIANT)
            or binding.event_condition != recipient_counter_damage_condition()):
        return None
    match = re.fullmatch(
        r"(?P<source>.+?) deals that much damage to target opponent, creature an opponent controls, "
        r"or planeswalker an opponent controls\.", " ".join(body.split()), re.I,
    )
    if match is None or (match["source"].casefold() != "this enchantment"
            and not (card_name and SourceReferenceSpec(card_name).matches(match["source"]))):
        return None
    return (("fixed-recipient-counter-damage-v1", (recipient_counter_damage_effect(),),
             recipient_counter_damage_target_schema(), (RECIPIENT_COUNTER_DAMAGE_MECHANIC, "cr-115-targets")), True)


def public_event_counter_set_result(binding,body,*,effect_template,card_name,accepted_variants=()):
    if damage := recipient_counter_damage_result(binding, body, card_name=card_name):
        return damage
    if controller_result := counter_recipient_control_result(binding, body):
        return controller_result
    if blocking := counter_placement_blocking_result(binding, body):
        return blocking
    if binding.variant == "one_or_more_qualified_attack" and re.fullmatch(
        r"Put a \+1/\+1 counter on each of them\.", body.strip(), re.I,
    ) is not None:
        from ..rules.attack_batches import declared_attack_counter_condition, declared_attack_counter_effect

        try:
            declared_attack_counter_condition(binding.event_condition)
        except ValueError:
            return None
        from ..rules.public_event_counter_set_shapes import PUBLIC_SET_EVENT_MECHANIC

        return ("fixed-declared-attack-group-counters-v1", (declared_attack_counter_effect(),),
                None, ("cr-122-counters", PUBLIC_SET_EVENT_MECHANIC)), True
    if (binding.variant == "artifact_any_graveyard" and binding.event.value == "artifact.graveyard"
            and binding.active_zone == "battlefield" and binding.event_condition is None):
        from .counter_resolution_effect_templates import source_and_controlled_subtype_counter_template

        source_subtype = source_and_controlled_subtype_counter_template(body, card_name)
        if source_subtype is not None:
            return source_subtype, True
    if binding.variant not in accepted_variants or re.search(r'\bcounters?\b',body,re.I) is None:return None
    compiled=effect_template(body,card_name=card_name)
    if compiled[0] is None:return None
    from ..rules.public_event_counter_set_shapes import fixed_public_event_set_result_capabilities,PUBLIC_SET_EVENT_MECHANIC
    required=fixed_public_event_set_result_capabilities(effects=compiled[1],target_schema=compiled[2],mechanic_ids=compiled[3])
    if not required:return None
    return (compiled[0],compiled[1],compiled[2],(*compiled[3],PUBLIC_SET_EVENT_MECHANIC)),True


def public_event_target_counter_result(binding, body, *, effect_template, card_name, accepted_variants=()):
    """Compose the existing fixed direct-target counter leaf without changing its target."""
    if binding.variant not in accepted_variants or re.fullmatch(
        r'Put (?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|[1-9][0-9]*) '
        r'[^.]+? counters? on (?:another )?target [^.]+\.', body, re.I,
    ) is None:
        return None
    compiled = effect_template(body, card_name=card_name)
    from ..rules.counter_placement_capability_shapes import fixed_counter_placement_node_capabilities
    capabilities = fixed_counter_placement_node_capabilities(
        effects=compiled[1], target_schema=compiled[2], mechanic_ids=compiled[3],
    )
    if (compiled[0] is None or compiled[2] is None or len(compiled[1]) != 1
            or compiled[1][0].get('card') != '$target.0' or not capabilities):
        return None
    return (compiled[0], compiled[1], compiled[2], (*compiled[3], PUBLIC_TARGET_COUNTER_MECHANIC)), True


def is_discard_batch_source_counter_body(body):
    return " ".join(body.casefold().split()) == "put that many +1/+1 counters on this creature."


def public_event_source_counter_result(binding, body, *, effect_template, card_name, accepted_variants=(), allow_source_pronoun=False):
    """Bind one printed fixed source result independently from the event object."""
    from ..discard_effect_origin import DISCARD_BATCH_EVENT

    if binding.event.value == DISCARD_BATCH_EVENT and is_discard_batch_source_counter_body(body):
        from ..rules.discarded_card_exile import controller_discard_condition, discard_batch_counter_effect

        if binding.event_condition == controller_discard_condition():
            return ("controller-discard-batch-source-counters-v1", (discard_batch_counter_effect(),),
                    None, ("cr-122-counters",)), True
    if binding.variant == "one_or_more_controlled_tokens_enter" and re.fullmatch(
        r"Put that many \+1/\+1 counters on this creature\.", body.strip(), re.I,
    ) is not None:
        from ..rules.aggregated_arrival_counters import (
            MATCHED_ARRIVAL_MECHANIC, matching_arrival_counter_effect, matching_token_arrival_condition,
        )

        if binding.event.value == "permanent.enter" and matching_token_arrival_condition(binding.event_condition):
            return ("matching-token-arrival-source-counter-v1", (matching_arrival_counter_effect(),),
                    None, ("cr-122-counters", MATCHED_ARRIVAL_MECHANIC)), True
    if binding.variant not in accepted_variants or re.search(r'\bcounters?\b', body, re.I) is None:
        return None
    if allow_source_pronoun:
        from .source_self_effect_templates import normalized_source_result_body
        body=normalized_source_result_body(body) or body
    compiled = effect_template(body, card_name=card_name)
    if compiled[0] is None or compiled[2] is not None:
        return None
    from ..rules.fixed_controller_effect_shapes import fixed_counter_controller_effect_sequence_node_capabilities
    sequence = fixed_counter_controller_effect_sequence_node_capabilities(
        effects=compiled[1], target_schema=None, mechanic_ids=compiled[3])
    if len(compiled[1]) != 1 and not sequence:
        return None
    counters = [effect for effect in compiled[1] if effect.get('op') == 'place_counters']
    if len(counters) != 1:
        return None
    effect = counters[0]
    if (set(effect) != {'op', 'card', 'counter', 'amount', 'source'}
            or effect.get('op') != 'place_counters' or effect.get('source') != '$source'
            or type(effect.get('counter')) is not str or not effect['counter']
            or effect.get('card') not in ('$source', '$source.zone_object')
            or type(effect.get('amount')) is not int or effect['amount'] < 1):
        return None
    return (compiled[0] if sequence else 'fixed-public-event-source-counter-v1',
            tuple({**child, 'card': '$source.zone_object'} if child is effect else child for child in compiled[1]), None,
            (*compiled[3], PUBLIC_SOURCE_COUNTER_MECHANIC)), True


def entry_event_counter_result(binding,body,*,effect_template,card_name):
    entry=binding.event.value in {'permanent.enter','creature.enter','artifact.enter','enchantment.enter','land.enter'}
    action = (
        binding.event.value == 'creature.attacks' and (
            binding.variant.startswith('public_attack_')
            or binding.variant in {'singular_qualified_attack', *ATTACHED_CREATURE_ATTACK_VARIANTS}
        )
        or binding.event.value == 'damage.dealt' and binding.variant.startswith('public_deals_')
    )
    tap=binding.event.value in {'permanent.tap','permanent.untap'} and binding.variant in {'public_tap_state_transition','source_public_tap_state_transition'}
    transform = binding.event.value == TRANSFORM_EVENT and binding.variant == "controlled_permanent_transforms_into"
    turn_up = binding.event.value == TURN_FACE_UP_EVENT and binding.variant in {
        "controller_turns_up_permanent", "controlled_permanent_turned_face_up",
    }
    if not (entry or action or tap or transform or turn_up):return None
    if binding.variant.startswith('one_or_more') or binding.variant in {'aggregated_zone_event','independent_dual_event'}:return None
    if entry and re.fullmatch(r"Put X \+1/\+1 counters on it, where X is its power\.", body, re.I):
        from .scalar_effect_amounts import scalar_effect_amount_template

        computed = scalar_effect_amount_template(
            "Put X +1/+1 counters on this creature, where X is its power.", source_name=card_name,
            event=binding.event.value, compile_fixed=lambda text: effect_template(text, card_name=card_name),
        )
        if computed is not None:
            return ("fixed-entry-event-object-power-counters-v1",
                    ({**computed[1][0], "card": EVENT_ENTRY_OBJECT},), None,
                    (*computed[3], EVENT_COUNTER_MECHANIC)), True
    operation = r'Put .+? counters? on'
    if binding.variant in ATTACHED_CREATURE_ATTACK_VARIANTS:
        operation += r'|Double the number of .+? counters on'
    match = re.fullmatch(
        rf'(?P<head>{operation}) (?P<recipient>it|that creature|that artifact|that permanent)'
        r'(?P<draw> and draw a card)?\.', body, re.I,
    )
    if match is None:return None
    if match["draw"]:
        from ..rules.fixed_controller_effect_shapes import is_controlled_nontoken_creature_entry

        if (
            body != binding.body
            or match["head"].casefold() != "put a +1/+1 counter on"
            or match["recipient"].casefold() not in {"it", "that creature"}
            or not is_controlled_nontoken_creature_entry(binding.event.value, binding.active_zone, binding.event_condition)
        ):
            return None
    normalized=match['head']+' this creature.'
    from .scalar_effect_amounts import scalar_effect_amount_template
    scalar=scalar_effect_amount_template(normalized,source_name=card_name,event=binding.event.value,
        compile_fixed=lambda text:effect_template(text,card_name=card_name)) if action else None
    compiled=scalar or effect_template(normalized,card_name=card_name)
    if compiled[0] is None or compiled[2] is not None or len(compiled[1])!=1:return None
    effect=compiled[1][0]
    if effect.get('op')!='place_counters' or effect.get('card') not in ('$source','$source.zone_object'):return None
    counter = {**effect, 'card': EVENT_ENTRY_OBJECT if entry else '$event.counter_object'}
    counter_mechanics = (*compiled[3], EVENT_COUNTER_MECHANIC)
    if match["draw"]:
        from .draw_templates import fixed_draw_effect_template

        _, draws, _, draw_mechanics = fixed_draw_effect_template("Draw a card.")
        return ("fixed-entry-event-object-counter-draw-v1", (counter, *draws), None,
                (FIXED_COUNTER_CONTROLLER_SEQUENCE_MECHANIC, *counter_mechanics, *draw_mechanics)), True
    return ("fixed-entry-event-object-counter-v1", (counter,), None, counter_mechanics), True


_PAID_ENTRANT_SUBTYPE_COUNTERS = re.compile(
    r"You may (?P<cost>pay \{[^{}]+\})\. If you do, (?P<base>put [^.]+ counters? on (?:it|that creature)\.) "
    r"If it(?:['’]s| is) (?:a|an) (?P<subtype>[^.]+), (?P<bonus>put [^.]+ counters? on (?:it|that creature)) instead\.",
    re.I,
)


def paid_entrant_subtype_counter_result(binding, body, *, effect_template, card_name):
    from ..creature_subtypes import canonical_creature_subtype_surface
    from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
    from ..replacement.immutable import FrozenMap
    from ..rules.hybrid_resolution_payment import HYBRID_RESOLUTION_PAYMENT_KIND
    from ..rules.paid_entrant_subtype_counters import (
        FIELD, MECHANICS, OTHER_CONTROLLED_CREATURE_ENTRY, entrant_subtype_counter_capabilities,
    )
    from .fixed_effect_payment_templates import fixed_effect_payment_spec

    if ((binding.event.value, binding.active_zone) != ("creature.enter", "battlefield")
            or body != binding.body or FrozenMap(binding.event_condition or {}) != OTHER_CONTROLLED_CREATURE_ENTRY):
        return None
    match = _PAID_ENTRANT_SUBTYPE_COUNTERS.fullmatch(" ".join(body.split()))
    if match is None:
        return None
    subtype = canonical_creature_subtype_surface(match["subtype"])
    payment = fixed_effect_payment_spec(match["cost"], allow_hybrid_mana=True)
    if (subtype is None or payment is None or payment.kind != HYBRID_RESOLUTION_PAYMENT_KIND
            or len(payment.hybrid_symbols) != 1 or any(payment.requirements.values())):
        return None
    fixed, bonus = (entry_event_counter_result(binding, text, effect_template=effect_template, card_name=card_name)
                    for text in (match["base"], match["bonus"] + "."))
    if fixed is None or bonus is None:
        return None
    original, = fixed[0][1]
    increased, = bonus[0][1]
    if {**original, "amount": increased["amount"]} != increased:
        return None
    result = {**original, FIELD: {"schema_version": 1, "subtype": subtype, "matched_amount": increased["amount"]}}
    if not entrant_subtype_counter_capabilities(result, None, MECHANICS):
        return None
    wrapper = {"op": "offer_optional_mana_payment", "schema_version": 2, "player": "$controller",
               "payment": payment.to_dict(), "effects": [result]}
    return ("paid-entrant-subtype-counter-v1", (wrapper,), None, (FIXED_EFFECT_PAYMENT_MECHANIC, *MECHANICS)), True


def bound_public_event_counter_result(
    binding, body, *, effect_template, card_name, accepted_variants=(),
    allow_source_pronoun=False,
):
    """Lower grouped, source, target, or entry counters in dispatch order."""
    from ..counter_placement_sets import controlled_toughness_counter_effect, controlled_toughness_upkeep

    from ..counter_placement_sets import _SOURCE_ATTACKS_CONDITION, controlled_power_excess_counter_effect
    if (
        (binding.event.value, binding.variant, binding.active_zone) == ("creature.attacks", "source_attacks", "battlefield")
        and binding.event_condition == _SOURCE_ATTACKS_CONDITION and body == binding.body
        and re.fullmatch(
            r"For each creature you control with power greater than (?:its|that creature['’]s) base power, "
            r"put (?:a number of )?\+1/\+1 counters on (?:it|that creature) equal to the difference\.?",
            " ".join(body.split()), re.I,
        )
    ):
        return ("source-attack-recipient-excess-power-counters-v1", (controlled_power_excess_counter_effect(),),
                None, ("cr-122-counters",)), False
    if (binding.active_zone == "battlefield" and controlled_toughness_upkeep(binding.event.value, binding.event_condition)
            and " ".join(body.casefold().replace("’", "'").split()) == (
                "put a number of +1/+1 counters on each other creature you control equal to that creature's toughness."
            )):
        return ("fixed-other-creature-toughness-counters-v1", (controlled_toughness_counter_effect(),), None,
                ("cr-122-counters",)), True
    paid = paid_entrant_subtype_counter_result(binding, body, effect_template=effect_template, card_name=card_name)
    if paid is not None:
        return paid
    counter_set = public_event_counter_set_result(
        binding, body, effect_template=effect_template, card_name=card_name,
        accepted_variants=accepted_variants,
    )
    if counter_set is not None:
        return counter_set
    source_counter = public_event_source_counter_result(
        binding, body, effect_template=effect_template, card_name=card_name,
        accepted_variants=accepted_variants, allow_source_pronoun=allow_source_pronoun,
    )
    if source_counter is not None:
        return source_counter
    target_counter = public_event_target_counter_result(
        binding, body, effect_template=effect_template, card_name=card_name,
        accepted_variants=accepted_variants,
    )
    if target_counter is not None:
        return target_counter
    return entry_event_counter_result(binding, body, effect_template=effect_template, card_name=card_name)
