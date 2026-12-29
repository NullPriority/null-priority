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


_SOURCE_ATTACK_GRANT = re.compile(
    r"Whenever (?P<subject>.+?) attacks, put a \+1/\+1 counter on "
    r"(?:him\. He|her\. She|it\. It) gains indestructible until end of turn\.", re.I,
)
_FIRST_DAMAGE_COUNTERS = re.compile(
    r"Whenever (?P<subject>.+?) is dealt damage for the first time each turn, "
    r"put that many \+1/\+1 counters on (?:him|her|it)\."
    r"(?: \((?:He|She|It) must survive the damage to get the counters\.\))?", re.I,
)


def _death_counter_placement(text, **source):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules import death_counter_shuffle as placement
    from .gated_node import build_gated_triggered_node

    guarded = text == (
        "when this creature dies, if it had counters on it, put those counters on target creature you control."
    )
    if not guarded and text != "when this creature dies, put its counters on up to one target creature you control.":
        return None
    coverage = placement.GUARDED_PLACEMENT_COVERAGE if guarded else ()
    return build_gated_triggered_node(
        **source, event="creature.dies.self",
        template_id=placement.GUARDED_PLACEMENT_TEMPLATE if guarded else placement.OPTIONAL_TARGET_TEMPLATE,
        dependencies=(placement.GUARDED_PLACEMENT_DEPENDENCIES if guarded
                      else placement.DEATH_COUNTER_PLACEMENT_DEPENDENCIES),
        event_condition=placement.death_counter_condition() if guarded else None,
        effects=placement.death_counter_placement_effects(),
        target_schema=placement.death_counter_shuffle_target_schema(optional=not guarded),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, *coverage),
        mechanics=("cr-603-handling-triggered-abilities",),
        reason="Death counter placement requires the original counter snapshot and controlled creature target.",
    )


def source_counter_trigger_node(*, card_name, material_line, **source):
    """Bind counter results to the attacking, damaged or dying source incarnation."""
    text = material_line.casefold()
    if "counter" not in text:
        return None
    if text.startswith("when this creature dies, "):
        return _death_counter_placement(text, **source)
    attack = _SOURCE_ATTACK_GRANT.fullmatch(material_line)
    match = attack or _FIRST_DAMAGE_COUNTERS.fullmatch(material_line)
    if not match:
        return None
    from ..rules.source_references import SourceReferenceSpec
    from .gated_node import build_gated_triggered_node

    if match["subject"].casefold() != "this creature" and not SourceReferenceSpec(card_name).matches(match["subject"]):
        return None
    if attack:
        from .fixed_source_effect_sequences import fixed_source_effect_sequence_template
        from ..rules.attack_event_results import SOURCE_ATTACK_COUNTER_TEMPLATE, source_attack_counter_dependencies

        sequence = fixed_source_effect_sequence_template(
            "Put a +1/+1 counter on this creature. It gains indestructible until end of turn.",
            card_name=card_name, source_is_permanent=True,
        )
        if not sequence:
            return None
        owners = source_attack_counter_dependencies(sequence.effects, None, sequence.mechanic_ids)
        if not owners:
            return None
        return build_gated_triggered_node(
            **source, event="creature.attacks", template_id=SOURCE_ATTACK_COUNTER_TEMPLATE,
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            effects=sequence.effects, mechanics=("cr-603-handling-triggered-abilities", *sequence.mechanic_ids),
            dependencies=owners,
            reason="Attack rewards require counter placement followed by a temporary source keyword.",
        )
    from ..rules.received_damage_events import (
        FIRST_DAMAGE_TEMPLATE, first_received_damage_condition, first_received_damage_counter,
        first_received_damage_dependencies,
    )
    from ..received_damage_model import RECEIVED_DAMAGE_EVENT, RECEIVED_DAMAGE_MECHANIC

    return build_gated_triggered_node(
        **source, event=RECEIVED_DAMAGE_EVENT, template_id=FIRST_DAMAGE_TEMPLATE,
        event_condition=first_received_damage_condition(), effects=(first_received_damage_counter(),),
        mechanics=("cr-603-handling-triggered-abilities", RECEIVED_DAMAGE_MECHANIC, "cr-122-counters",
                   "scalar-effect-amount", "declared-effect-amount"),
        dependencies=first_received_damage_dependencies(),
        reason="First damage counters require committed recipient history and the complete event amount.",
    )


def source_counter_keyword_result(binding, body, *, card_name, effect_template):
    if (binding.event.value, binding.active_zone, binding.variant) != (
        "counter.put", "battlefield", "counter_placement_one_or_more",
    ):
        return None
    if binding.event_condition != {"all": [
        {"field": "counter", "op": "eq", "value": "+1/+1"},
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": "amount", "op": "gte", "value": 1},
    ]} or body != binding.body:
        return None
    from .source_self_effect_templates import normalized_source_result_body, pin_source_result_incarnation

    normalized = normalized_source_result_body(body)
    if normalized and normalized.casefold().startswith("this creature gains "):
        compiled = effect_template(normalized, card_name=card_name)
        if compiled[0] and compiled[2] is None:
            return pin_source_result_incarnation(compiled), True
    return None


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


def is_discard_batch_source_damage_body(body):
    if "deals that much damage" not in body.casefold():
        return False
    from ..native_rules import native
    native_discard_batch_damage_text = native.native_discard_batch_damage_text

    return native_discard_batch_damage_text(body)


def is_discard_batch_source_counter_body(body):
    return " ".join(body.casefold().split()) == "put that many +1/+1 counters on this creature."


def public_event_source_counter_result(binding, body, *, effect_template, card_name, accepted_variants=(), allow_source_pronoun=False):
    """Bind one printed fixed source result independently from the event object."""
    from ..discard_effect_origin import DISCARD_BATCH_EVENT

    if binding.event.value == DISCARD_BATCH_EVENT and is_discard_batch_source_damage_body(body):
        from ..rules.discarded_card_exile import controller_discard_condition, discard_batch_damage_effect

        if binding.event_condition == controller_discard_condition():
            return ("controller-discard-batch-source-damage-v1", (discard_batch_damage_effect(),),
                    None, ("cr-120-damage",)), True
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
    pinned = tuple({**child, 'card': '$source.zone_object'} if child is effect else child for child in compiled[1])
    if binding.variant == "controller_copies_instant":
        from ..rules.event_spell_copy import instant_copy_counter_result_is_closed

        if binding.event.value != "spell.cast_or_copy" or not instant_copy_counter_result_is_closed(pinned):
            return None
    return (compiled[0] if sequence else 'fixed-public-event-source-counter-v1',
            pinned, None, (*compiled[3], PUBLIC_SOURCE_COUNTER_MECHANIC)), True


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
    received = binding.event.value == "damage.received" and binding.variant == "received_controlled_creature"
    if not (entry or action or tap or transform or turn_up or received):return None
    if binding.variant.startswith('one_or_more') or binding.variant in {'aggregated_zone_event','independent_dual_event'}:return None
    if body == binding.body and body.casefold() == (
        "put a +1/+1 counter on that creature and a +1/+1 counter on this creature."
    ):
        from ..rules.entrant_x_reflexive import entrant_x_condition
        from ..rules.counter_placement_capability_shapes import entrant_source_counters

        if (binding.event.value, binding.active_zone) != ("creature.enter", "battlefield"):
            return None
        if binding.event_condition != entrant_x_condition():
            return None
        return ("fixed-entrant-source-counters-v1", entrant_source_counters(), None,
                ("cr-122-counters", EVENT_COUNTER_MECHANIC, PUBLIC_SOURCE_COUNTER_MECHANIC)), True
    operation = r'Put .+? counters? on'
    if binding.variant in ATTACHED_CREATURE_ATTACK_VARIANTS:
        operation += r'|Double the number of .+? counters on'
    match = re.fullmatch(
        rf'(?P<head>{operation}) (?P<recipient>it|that creature|that artifact|that permanent)'
        r'(?P<extra> and (?:draw a card|create a Blood token))?\.', body, re.I,
    )
    if match is None:return None
    extra = (match["extra"] or "").casefold()
    wants_draw = extra == " and draw a card"
    wants_blood = extra == " and create a blood token"
    if wants_draw:
        from ..rules.fixed_controller_effect_shapes import is_controlled_nontoken_creature_entry

        if (
            body != binding.body
            or match["head"].casefold() != "put a +1/+1 counter on"
            or match["recipient"].casefold() not in {"it", "that creature"}
            or not is_controlled_nontoken_creature_entry(binding.event.value, binding.active_zone, binding.event_condition)
        ):
            return None
    if wants_blood and (
        body != binding.body
        or not action
        or binding.event.value != "damage.dealt"
        or binding.variant != "public_deals_combat_damage_to_a_player"
        or match["recipient"].casefold() not in {"it", "that creature"}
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
    if wants_draw:
        from .draw_templates import fixed_draw_effect_template

        _, draws, _, draw_mechanics = fixed_draw_effect_template("Draw a card.")
        return ("fixed-entry-event-object-counter-draw-v1", (counter, *draws), None,
                (FIXED_COUNTER_CONTROLLER_SEQUENCE_MECHANIC, *counter_mechanics, *draw_mechanics)), True
    if wants_blood:
        from .token_templates import fixed_token_creation_effect_template

        _, tokens, _, token_mechanics = fixed_token_creation_effect_template("Create a Blood token.").compiled()
        return ("fixed-event-object-counter-blood-v1", (counter, *tokens), None,
                (FIXED_COUNTER_CONTROLLER_SEQUENCE_MECHANIC, *counter_mechanics, *token_mechanics)), True
    return ("fixed-entry-event-object-counter-v1", (counter,), None, counter_mechanics), True


def bound_public_event_counter_result(
    binding, body, *, effect_template, card_name, accepted_variants=(),
    allow_source_pronoun=False,
):
    """Lower grouped, source, target, or entry counters in dispatch order."""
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
