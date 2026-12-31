from __future__ import annotations

"""Consolidated reviewed overlay precedence rules for current typed programs."""

import hashlib

from ..bestow import BESTOW_HANDLER_ID, BESTOW_RUNTIME_EVENT, FixedManaBestowSpec
from ..characteristic_fragments import DISTINCT_PUBLIC_NAMES_CAPABILITY
from ..delayed_triggers import FIXED_NEXT_UPKEEP_PAYMENT_CAPABILITY, fixed_next_upkeep_payment_cost
from ..fixed_token_production import historical_unnamed_token_view
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from ..resolution_mana_model import RESOLUTION_MANA_CHOICE_CAPABILITY, ResolutionManaChoiceSpec
from ..rules.attached_copy_payment import attached_copy_payment_parts, uses_attached_copy_payment
from ..rules.distinct_land_entry import distinct_land_entry_condition
from ..rules.event_subscriptions import GRAVEYARD_DEPARTURE_LOOKBACK_EVENT
from ..rules.grouped_graveyard_departure import COVERAGE, grouped_graveyard_departure_condition
from ..rules.stack_counter_followup import (
    STACK_MANA_VALUE_FOLLOWUP_CAPABILITY,
    StackManaValueResult,
    stack_mana_value_followup,
)
from .admission import CompleteCardProgramAdmission
from .binding import bind_semantic_program_runtime
from .current_view_equivalence import _same_current_source, reviewed_rulings_match

_HASH_FIELDS = ("source_oracle_hash", "source_rulings_hash")
_GRANT_HANDLER = "continuous.ability.fixed-query-grant.v1"


# --- resolution_mana_overlay ---

def _same_source(current, old, record):
    return (current.oracle_id==old.oracle_id==record.oracle_id and old.trust_level=='trusted'
        and not str(old.provenance.get('authored_by','')).startswith('oracle-ir-v')
        and current.provenance.get('source_oracle_hash')
        and current.provenance['source_oracle_hash'] == old.provenance.get('source_oracle_hash')
        and reviewed_rulings_match(old, current.provenance.get('source_rulings_hash')))


def shadowed_reviewed_resolution_mana_keys(record, generated_programs, reviewed_programs):
    """Retire only the exact legacy land-entry output and empty spell view.

    The current typed trigger owns its complete source body, five-color domain
    and controller predicate. Persisted legacy payloads remain available.
    """
    reviewed=tuple(reviewed_programs);shadowed=set()
    if not record.is_permanent_spell:return shadowed
    for current in generated_programs:
        if (current.trust_level!='trusted' or not str(current.provenance.get('authored_by','')).startswith('oracle-ir-v')
                or RESOLUTION_MANA_CHOICE_CAPABILITY not in current.capability_dependencies
                or not current.capability_closure or current.capability_closure.get('trusted') is not True
                or current.active_zone!='battlefield' or current.event!='land.enter'
                or current.event_condition!={'field':'controller','op':'eq','value':'$source.controller'}
                or len(current.effects)!=1 or current.handlers or current.target_schema is not None
                or current.cost_schema is not None or current.requires_arbiter):continue
        try:spec=ResolutionManaChoiceSpec.from_effect(current.effects[0])
        except (TypeError,ValueError,KeyError):continue
        if spec.selection!='one_color' or current.effects[0]['player']!='$controller' or current.effects[0]['source']!='$source':continue
        matches=[old for old in reviewed if _same_source(current,old,record)
            and old.active_zone=='battlefield' and old.event=='land.enter' and old.event_condition is None
            and old.effects==[{'op':'choose_mana','player':'$controller','amount':spec.amount}]
            and not old.handlers and old.target_schema is None and old.cost_schema is None
            and old.destination==current.destination and not old.requires_arbiter]
        if len(matches)!=1:continue
        shadowed.add(matches[0].key)
        for old in reviewed:
            if (_same_source(current,old,record) and old.active_zone=='stack' and old.event=='resolve'
                    and old.ability_id.startswith('spell:') and old.destination in {None,'battlefield'}
                    and old.event_condition is None and not old.effects and not old.handlers
                    and old.target_schema is None and old.cost_schema is None and not old.requires_arbiter):
                shadowed.add(old.key)
    return shadowed


# --- distinct_land_entry_overlay ---

def _current_replaces_reviewed(record, current, old):
    if (
        current.oracle_id != record.oracle_id or old.oracle_id != record.oracle_id
        or current.trust_level != "trusted" or old.trust_level != "trusted"
        or (current.event, old.event) != ("permanent.enter", "land.enter")
        or current.active_zone != "battlefield" or old.active_zone != current.active_zone
        or current.requires_arbiter or old.requires_arbiter or current.handlers or old.handlers
        or current.target_schema is not None or old.target_schema is not None
        or current.cost_schema is not None or old.cost_schema is not None
        or current.trigger_limit is not None or old.trigger_limit is not None
        or current.destination != old.destination or old.event_condition is not None
        or not {"land_entry", "triggered_ability", "landfall"} <= set(old.coverage)
        or len(current.effects) != 1 or len(old.effects) != 1
        or DISTINCT_PUBLIC_NAMES_CAPABILITY not in current.capability_dependencies
        or str(old.provenance.get("authored_by", "")).startswith("oracle-ir-v")
        or not str(current.provenance.get("authored_by", "")).startswith("oracle-ir-v")
        or not current.capability_closure or current.capability_closure.get("trusted") is not True
        or any(not current.provenance.get(key) or current.provenance[key] != old.provenance.get(key)
               for key in ("source_oracle_hash", "source_rulings_hash"))
    ):
        return False
    previous = thaw_value(old.effects[0])
    minimum = previous.get("minimum_distinct_names")
    if type(minimum) is not int or minimum < 2:
        return False
    if thaw_value(current.event_condition) != distinct_land_entry_condition(minimum):
        return False
    effect = thaw_value(current.effects[0])
    if (set(effect) != {"op", "controller", "name", "quantity", "characteristics"}
            or type(effect["quantity"]) is not int
            or (effect["op"], effect["controller"], effect["quantity"]) != ("create_token", "$controller", 1)):
        return False
    token = historical_unnamed_token_view(effect["name"], effect["characteristics"])
    if token is None:
        return False
    name, characteristics = token
    return previous == {
        "op": "create_token_if_distinct_controlled_names", "controller": "$controller",
        "required_type": "land", "minimum_distinct_names": minimum,
        "token": {"name": name, "characteristics": characteristics},
    }


def shadowed_reviewed_distinct_land_entry_keys(record, generated, reviewed, *, capability_registry, capability_profile):
    if capability_registry is None or record.faces:
        return set()
    from .binding import bind_semantic_program_runtime

    return {old.key for old in reviewed if sum(
        _current_replaces_reviewed(record, current, old)
        and bind_semantic_program_runtime(current, capability_registry=capability_registry,
                                          profile=capability_profile)["strict"]
        for current in generated
    ) == 1}


# --- stack_counter_overlay ---

def _reviewed_counter_and_colorless_mana(effects):
    if len(effects) != 2:
        return False
    counter, delayed = thaw_value(effects)
    if counter != {"op": "counter_stack", "stack": "$target.0"} or not isinstance(delayed, dict):
        return False
    label = delayed.pop("label", None)
    return isinstance(label, str) and bool(label) and delayed == {
        "op": "delayed_mana",
        "player": "$controller",
        "color": "C",
        "amount": "$target.mana_value.0",
    }


def shadowed_reviewed_stack_mana_keys(record, generated_programs, reviewed_programs):
    """Replace the same pinned next-main result during current program assembly."""

    expected, target = stack_mana_value_followup(StackManaValueResult.NEXT_MAIN_COLORLESS)
    reviewed = {program.key: program for program in reviewed_programs}
    return {
        old.key
        for current in generated_programs
        if (old := reviewed.get(current.key)) is not None
        and STACK_MANA_VALUE_FOLLOWUP_CAPABILITY in current.capability_dependencies
        and _same_current_source(record, current, old)
        and (current.event, current.active_zone, current.destination) == ("resolve", "stack", "graveyard")
        and current.ability_id == old.ability_id and current.ability_id.startswith("spell:")
        and current.event_condition is None and old.event_condition is None
        and current.cost_schema is None and old.cost_schema is None
        and not current.requires_arbiter and not current.handlers and not old.handlers
        and thaw_value(current.target_schema) == target
        and tuple(thaw_value(current.effects)) == (expected,)
        and _reviewed_counter_and_colorless_mana(old.effects)
    }


def _same_reviewed_upkeep_payment(effects, cost):
    if len(effects) != 2:
        return False
    counter, delayed = thaw_value(effects)
    if counter != {"op": "counter_stack", "stack": "$target.0"} or not isinstance(delayed, dict):
        return False
    label = delayed.pop("label", None)
    return isinstance(label, str) and bool(label) and delayed == {
        "op": "delayed_pact_payment", "player": "$controller", "cost": cost,
    }


def shadowed_reviewed_pact_counter_keys(record, generated_programs, reviewed_programs):
    """Use the source-equivalent current ordered counter and delayed payment."""

    reviewed = {program.key: program for program in reviewed_programs}
    return {
        old.key
        for current in generated_programs
        if (old := reviewed.get(current.key)) is not None
        and FIXED_NEXT_UPKEEP_PAYMENT_CAPABILITY in current.capability_dependencies
        and _same_current_source(record, current, old)
        and (current.event, current.active_zone, current.destination) == ("resolve", "stack", "graveyard")
        and current.ability_id == old.ability_id and current.ability_id.startswith("spell:")
        and current.event_condition is None and old.event_condition is None
        and current.cost_schema is None and old.cost_schema is None
        and not current.requires_arbiter and not current.handlers and not old.handlers
        and len(current.effects) == 2
        and thaw_value(current.effects[0]) == {"op": "counter_stack_target", "stack": "$target.0"}
        and (cost := fixed_next_upkeep_payment_cost(current.effects[1])) is not None
        and _same_reviewed_upkeep_payment(old.effects, cost)
    }


# --- attached_copy_payment_overlay ---

def _current_bestow(program):
    if len(program.handlers) == 1 and program.event == BESTOW_RUNTIME_EVENT:
        descriptor, = program.handlers
        if descriptor.get("handler_id") == BESTOW_HANDLER_ID:
            return FixedManaBestowSpec.from_dict(descriptor["bestow"])
    return None


def _source_matches(old, current):
    return (old.oracle_id == current.oracle_id and old.trust_level == "trusted"
            and old.provenance.get("review_status") == "reviewed" and not old.requires_arbiter
            and old.event_condition is None and old.target_schema is None
            and old.trigger_limit is None and not old.handlers
            and all(old.provenance.get(name) == current.provenance.get(name) for name in _HASH_FIELDS))


def _legacy_bestow_matches(old, current, bestow):
    if (not _source_matches(old, current) or old.event != "resolve" or old.active_zone != "stack"
            or old.destination != "battlefield" or old.effects):
        return False
    option = bestow.cast_cost_option()
    option.pop("bestow_fingerprint")
    option["requirements"] = {color: quantity for color, quantity in option["requirements"].items() if quantity}
    return isinstance(old.cost_schema, dict) and FrozenMap(old.cost_schema) == FrozenMap({"alternate_costs": [option]})


def _legacy_trigger_matches(old, current, payment, fallback):
    if (not _source_matches(old, current) or old.event != "land.enter" or old.active_zone != "battlefield"
            or old.destination is not None or old.cost_schema is not None):
        return False
    definition = historical_unnamed_token_view(fallback["name"], fallback["characteristics"])
    if definition != ("Insect", {"type_line": "Token Creature — Insect", "colors": ["G"],
                                  "power": "1", "toughness": "1"}):
        return False
    cost = {color: quantity for color, quantity in payment.requirements.items() if quantity}
    return FrozenMap({"effects": old.effects}) == FrozenMap({"effects": [
        {"op": "springheart_landfall", "player": "$controller", "source": "$source", "cost": cost},
    ]})


def shadowed_reviewed_attached_copy_payment_keys(record, generated, reviewed, *, capability_registry,
                                               capability_profile, oracle_ir=None):
    triggers = [program for program in generated if len(program.effects) == 1
                and uses_attached_copy_payment(program.effects[0])]
    if capability_registry is None or len(triggers) != 1 or len(generated) != 3:
        return set()
    trigger, = triggers
    if oracle_ir is None:
        from ..oracle_ir import compile_oracle_card

        oracle_ir = compile_oracle_card(record, capability_registry=capability_registry,
                                        capability_profile=capability_profile)
    oracle_hash = hashlib.sha256(record.oracle_text.encode("utf-8")).hexdigest()
    if (oracle_ir.oracle_id != record.oracle_id or oracle_ir.oracle_hash != oracle_hash
            or not CompleteCardProgramAdmission.from_oracle_ir(oracle_ir).admitted):
        return set()
    if any(program.oracle_id != record.oracle_id or program.trust_level != "trusted" or program.requires_arbiter
           or not str(program.provenance.get("authored_by", "")).startswith("oracle-ir-v")
           or program.provenance.get("source_oracle_hash") != oracle_hash
           or not program.provenance.get("source_rulings_hash")
           or any(program.provenance.get(field) != trigger.provenance.get(field) for field in _HASH_FIELDS)
           or not bind_semantic_program_runtime(program, capability_registry=capability_registry,
                                                 profile=capability_profile)["strict"]
           for program in generated):
        return set()
    bestow_views = [(program, spec) for program in generated if (spec := _current_bestow(program)) is not None]
    if len(bestow_views) != 1 or not any(program.event == "characteristics.evaluate" for program in generated):
        return set()
    (current_bestow, bestow), = bestow_views
    payment, _, fallback = attached_copy_payment_parts(trigger.effects[0])
    old_bestow = [program for program in reviewed if _legacy_bestow_matches(program, current_bestow, bestow)]
    old_triggers = [program for program in reviewed if _legacy_trigger_matches(program, trigger, payment, fallback)]
    if len(old_bestow) != 1 or len(old_triggers) != 1:
        return set()
    return {old_bestow[0].key, old_triggers[0].key}


# --- grouped_graveyard_departure_overlay ---

def _trusted_current(program, oracle_id, oracle_hash, registry, profile):
    return (
        program.oracle_id == oracle_id and program.trust_level == "trusted"
        and not program.requires_arbiter
        and str(program.provenance.get("authored_by", "")).startswith("oracle-ir-v")
        and program.provenance.get("source_oracle_hash") == oracle_hash
        and bool(program.provenance.get("source_rulings_hash"))
        and bind_semantic_program_runtime(program, capability_registry=registry, profile=profile)["strict"]
    )


def _reviewed_source_matches(old, current):
    return (
        old.oracle_id == current.oracle_id and old.trust_level == "trusted"
        and old.provenance.get("review_status") == "reviewed" and not old.requires_arbiter
        and old.active_zone == "battlefield" and old.target_schema is None and old.cost_schema is None
        and old.trigger_limit is None and old.destination is None
        and all(old.provenance.get(key) == current.provenance.get(key) for key in _HASH_FIELDS)
    )


def _old_trigger_matches(old, current):
    if (
        not _reviewed_source_matches(old, current)
        or old.event != "card.leave_graveyard" or old.handlers
        or "one_or_more_event_batch" not in old.coverage
        or FrozenMap(old.event_condition or {}) != FrozenMap(grouped_graveyard_departure_condition())
    ):
        return False
    token, counter = current.effects
    former = historical_unnamed_token_view(token["name"], token["characteristics"])
    if former is None:
        return False
    name, characteristics = former
    return FrozenMap({"effects": old.effects}) == FrozenMap({"effects": (
        {**token, "name": name, "characteristics": characteristics},
        {"op": "counter_all_subtype", "player": "$controller", "subtype": name,
         "counter": counter["counter"], "amount": counter["amount"]},
    )})


def _grant_view(program):
    if program.event != "characteristics.evaluate" or program.effects or len(program.handlers) != 1:
        return None
    descriptor = thaw_value(FrozenMap(program.handlers[0]))
    if descriptor.get("handler_id") != _GRANT_HANDLER:
        return None
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), token=True)
    if FrozenMap(descriptor.get("condition", {})) != FrozenMap({
        "target_controller": "source_controller", "predicate": query.to_dict(), "exclude_source": False,
    }):
        return None
    modifier = descriptor.get("modifier", {})
    fragments = modifier.get("add_ability_fragments", ())
    if set(modifier) != {"add_ability_fragments"} or len(fragments) != 1:
        return None
    fragment, = fragments
    if fragment.get("kind") != "granted_activated":
        return None
    value = fragment["value"]
    return value.pop("semantic_key"), value.pop("ability_id"), FrozenMap(descriptor)


def shadowed_reviewed_grouped_graveyard_departure_keys(
    record, generated, reviewed, *, capability_registry, capability_profile, oracle_ir=None,
):
    """Remove old views only when the complete native program is trusted."""
    triggers = [program for program in generated
                if program.event == GRAVEYARD_DEPARTURE_LOOKBACK_EVENT and COVERAGE in program.coverage]
    if capability_registry is None or len(triggers) != 1 or len(generated) != 3:
        return set()
    if oracle_ir is None:
        from ..oracle_ir import compile_oracle_card

        oracle_ir = compile_oracle_card(
            record, capability_registry=capability_registry, capability_profile=capability_profile,
        )
    oracle_hash = hashlib.sha256(record.oracle_text.encode("utf-8")).hexdigest()
    if (oracle_ir.oracle_id != record.oracle_id or oracle_ir.oracle_hash != oracle_hash
            or not CompleteCardProgramAdmission.from_oracle_ir(oracle_ir).admitted):
        return set()
    if any(not _trusted_current(program, record.oracle_id, oracle_hash, capability_registry, capability_profile)
           for program in generated):
        return set()
    grants = [(program, view) for program in generated if (view := _grant_view(program)) is not None]
    if len(grants) != 1:
        return set()
    (grant, (child_key, child_id, grant_view)), = grants
    children = [program for program in generated
                if program.key == child_key and program.ability_id == child_id and program.event == "activate"
                and program.provenance.get("granted_only") is True
                and all(program.provenance.get(key) == grant.provenance.get(key) for key in _HASH_FIELDS)]
    if len(children) != 1:
        return set()
    trigger, = triggers
    if any(trigger.provenance.get(key) != grant.provenance.get(key) for key in _HASH_FIELDS):
        return set()
    old_triggers = [program for program in reviewed if _old_trigger_matches(program, trigger)]
    old_grants = [program for program in reviewed if _reviewed_source_matches(program, grant)
                  and program.event_condition is None and (view := _grant_view(program)) is not None
                  and view[0] == "builtin:mana-fixed" and view[2] == grant_view]
    if len(old_triggers) != 1 or len(old_grants) != 1:
        return set()
    return {old_triggers[0].key, old_grants[0].key}


__all__ = [
    "shadowed_reviewed_resolution_mana_keys",
    "shadowed_reviewed_distinct_land_entry_keys",
    "shadowed_reviewed_stack_mana_keys",
    "shadowed_reviewed_pact_counter_keys",
    "shadowed_reviewed_attached_copy_payment_keys",
    "shadowed_reviewed_grouped_graveyard_departure_keys",
]
