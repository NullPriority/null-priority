"""Two closed targeted results consuming an exact committed kicker option."""

import re
from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..paired_kicker import (
    PAIRED_KICKER_CAPABILITY as PRICE_CAPABILITY,
    PAID_PAIRED_KICKER_LINKS, PAID_PAIRED_KICKER_PRICES as PRICE_FIELD, PairedManaKickerSpec, paired_link_id,
)
from ..replacement.immutable import FrozenMap
from .node_capability_shapes import targeted_exile_node_capabilities, targeted_return_to_hand_node_capabilities


CAPABILITY = "trigger.condition.source_spell_paired_kicker_price"
TEMPLATE = "fixed-source-cast-paid-paired-kicker-target-v1"

_PRICE = re.compile(r"(?:\{[1-9][0-9]*\}|\{[WUBRGC]\})+")


def paired_kicker_trigger_condition(price, *, spec: PairedManaKickerSpec | None = None, ordinal=None):
    if type(price) is not str or _PRICE.fullmatch(price) is None:
        raise ValueError("A paired kicker trigger needs one canonical fixed mana price")
    clauses = [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": PRICE_FIELD, "op": "contains_any", "value": [price]},
    ]
    if spec is not None or ordinal is not None:
        if not isinstance(spec, PairedManaKickerSpec) or spec.schema_version != 2:
            raise ValueError("Ordinal links require an explicit paired Kicker descriptor")
        position = spec.linked_ordinal(price, ordinal=ordinal)
        clauses.append({"field": PAID_PAIRED_KICKER_LINKS, "op": "contains_any",
                        "value": [paired_link_id(spec.fingerprint, position)]})
    return {"all": clauses}


def _price_from_condition(condition):
    try:
        price, = condition["all"][2]["value"]
        return price if FrozenMap(condition) == FrozenMap(paired_kicker_trigger_condition(price)) else None
    except (ValueError, KeyError, TypeError, IndexError):
        return None


def paired_kicker_trigger_dependencies(effects, target_schema):
    if not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int:
        return ()
    exclusion = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                 "controller_relation": "opponent"}
    if FrozenMap(target_schema) == FrozenMap({**exclusion, "types_any": ["artifact", "enchantment"]}):
        operation = targeted_exile_node_capabilities
        mechanic = "exile"
    elif FrozenMap(target_schema) == FrozenMap({**exclusion, "types_any": ["creature"]}):
        operation = targeted_return_to_hand_node_capabilities
        mechanic = "return-to-owner-hand"
    else:
        return ()
    result = operation(effects=effects, target_schema=target_schema, mechanic_ids=(mechanic, "cr-115-targets"))
    return (CAPABILITY, PRICE_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
            "trigger.placement.apnap", *result) if result else ()


def paired_kicker_trigger_program_dependencies(program, subscriptions):
    from .spell_cast_events import _uses_cast_condition_field

    # The existing capability admits only the reviewed three-clause v1
    # condition. An ordinal-bearing condition must never fall through to a
    # less specific cast predicate or silently use price-only admission.
    if (CAPABILITY not in program.capability_dependencies
            and not _uses_cast_condition_field(program.event_condition, PAID_PAIRED_KICKER_LINKS)
            and not _uses_cast_condition_field(program.event_condition, PRICE_FIELD)):
        return ()
    price = _price_from_condition(program.event_condition)
    dependencies = paired_kicker_trigger_dependencies(program.effects, program.target_schema)
    if (price is None or not dependencies or subscriptions is not None
            or (program.event, program.active_zone) != ("spell.cast", "stack")
            or not {"intervening_condition", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None):
        raise ValueError("Paid paired kicker requires the original self-cast and exactly one supported result")
    return dependencies


def recheck_source_paired_kicker(host, program, context, *, controller, source_object_id):
    from ..compiled_kicker import KickerReceipt, KickerSource, printed_kicker_spec
    from ..paired_kicker import PAIRED_KICKER_PAID_FIELD, PairedKickerPaid

    original = KickerSource.from_cast(
        host, program, context, controller=controller, source_object_id=source_object_id,
    )
    wire = context.get(PAIRED_KICKER_PAID_FIELD)
    if wire is None:
        return False
    # A later zone change or copy effect must not replace the printed pair
    # on the cast that caused this trigger.
    spec = printed_kicker_spec(host, original.oracle_id)
    if not isinstance(spec, PairedManaKickerSpec):
        raise ValueError("Paired kicker lost its source contract")
    paid = PairedKickerPaid.from_dict(wire)
    receipt = KickerReceipt.from_pair(original, spec, paid)
    retained = context.get(PRICE_FIELD)
    if (context.get("kicked") is not True or not isinstance(retained, (list, tuple))
            or tuple(retained) != paid.selected_prices):
        raise ValueError("Paired kicker changed its retained payment fact")
    if spec.schema_version == 1:
        if PAID_PAIRED_KICKER_LINKS in context:
            raise ValueError("Legacy paired kicker cannot carry ordinal links")
        position = spec.linked_ordinal(_price_from_condition(program.event_condition))
    else:
        links = context.get(PAID_PAIRED_KICKER_LINKS)
        if not isinstance(links, (list, tuple)) or tuple(links) != paid.selected_links:
            raise ValueError("Paired kicker changed its retained ordinal links")
        # Reconstruct the entire occurrence predicate from the original
        # descriptor. No price matching or trigger order can select a link.
        actual = FrozenMap(program.event_condition)
        for position, price in enumerate(spec.prices, 1):
            expected = paired_kicker_trigger_condition(price, spec=spec, ordinal=position)
            if actual == FrozenMap(expected):
                break
        else:
            raise ValueError("Paired kicker lost its original ordinal predicate")
    return receipt.linked_to(original, ability_id="paired-kicker",
                             fingerprint=spec.fingerprint, ordinal=position)
