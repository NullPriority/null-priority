from __future__ import annotations

"""Admitted Multikicker price expansion and source-pinned cast facts."""

from copy import deepcopy

from ...card_programs.admission import program_has_complete_card_program_admission
from ...multikicker_model import (
    FixedManaMultikickerSpec, MULTIKICKER_FIELD, MULTIKICKER_COUNT_FIELD,
    MULTIKICKER_COST_HANDLER, validate_multikicker_fact,
)
from ...semantic_runtime.cast_costs import default_cast_cost_component_registry


def compiled_multikicker_spec(host, card):
    record = host.card_record(card)
    if record is None or record.layout != 'normal' or record.faces or card.annotations.get('copy_overrides') is not None:
        return None
    registry = default_cast_cost_component_registry()
    found = []
    for program in host.semantics.runtime_handler_programs_for_oracle(record.oracle_id, active_zone='all', event='cast.cost'):
        descriptors = [row for row in program.handlers if row.get('handler_id') == MULTIKICKER_COST_HANDLER]
        if not descriptors:
            continue
        if not host.semantic_program_is_current_trusted(program) or not program_has_complete_card_program_admission(program):
            continue
        for descriptor in descriptors:
            found.extend(registry.lower(descriptor, None))
    return found[0] if len(found) == 1 else None


def with_multikicker_cost_schema(host, card, schema, *, suppress_source_costs):
    result = deepcopy(dict(schema))
    spec = None if suppress_source_costs else compiled_multikicker_spec(host, card)
    if spec is not None:
        if MULTIKICKER_FIELD in result:
            return None
        result[MULTIKICKER_FIELD] = spec.to_dict()
    return result


def expand_multikicker_costs(options, schema, *, response=None, hint=False):
    from .repeated_mana_costs import expand_repeated_mana_costs
    return expand_repeated_mana_costs(options, schema, spec_type=FixedManaMultikickerSpec,
        field=MULTIKICKER_FIELD, count_field=MULTIKICKER_COUNT_FIELD, label='Multikicker', suffix_name='multikicker',
        response=response, hint=hint)


def expand_multikicker_options(host, seat, card, program, options, schema, *, response=None, hint=False):
    """Quote each payable declaration with one exact distinct-target form."""
    from ...compiled_kicker import ANNOUNCED_KICKER_COUNT, KickerAnnouncement

    expanded = _expand_target_options(host, seat, card, program, options, schema, response=response, hint=hint)
    # Optional fixed and paired costs have already been assembled by
    # expand_optional_mana_costs. Keep the aggregate with this option only,
    # before cost modifiers, even when no repeated cost is represented.
    quoted = []
    for option in expanded:
        count = KickerAnnouncement.from_option(option).count
        quoted.append({**option, ANNOUNCED_KICKER_COUNT: count} if count else option)
    return quoted


def _expand_target_options(host, seat, card, program, options, schema, *, response, hint):
    from ...target_source import spell_targeting_source
    from ..multikicker_target_shapes import TARGET_FIELD, bound_target_schema, is_closed_program, target_count

    targets = getattr(program, "target_schema", None) or {}
    if TARGET_FIELD not in targets:
        return expand_multikicker_costs(options, schema, response=response, hint=hint)
    if not is_closed_program(program) or schema.get(MULTIKICKER_FIELD) != targets[TARGET_FIELD]:
        return []
    if hint:
        public = host._public_target_schema(
            seat, bound_target_schema(targets, 1),
            acting_source=spell_targeting_source(host, card, reserve_graveyard_departure=True),
            source_ref=card.ref,
        )
        if public is None:
            return []
        counts = range(len(public["legal_refs"]))
    else:
        declared = (response or {}).get(MULTIKICKER_COUNT_FIELD, 0)
        if type(declared) is not int or declared < 0:
            return []
        counts = (declared,)

    result = []
    for count in counts:
        if count == 0:
            result.extend(options)
            continue
        for paid in expand_multikicker_costs(options, schema, response={MULTIKICKER_COUNT_FIELD: count}):
            paid["id"] += f":{count}"
            paid["label"] += f" ({count})"
            # Resolve the targeted form with the same source-linked owner
            # as binding and commit. Never infer it from a UI choice range.
            paid[TARGET_FIELD] = target_count(targets, paid)
            paid["choice_schema"][MULTIKICKER_COUNT_FIELD].update(minimum=count, maximum=count, default=count)
            result.append(paid)
    return result


def multikicker_payment_choice_schema(option, choice_schema):
    """Preserve the quoted target declaration when adding payment choices."""
    from ..multikicker_target_shapes import TARGET_FIELD

    if TARGET_FIELD not in option:
        return choice_schema
    return {**option.get("choice_schema", {}), **choice_schema}


def multikicker_option_fact(option):
    """Read the same paid instance at declaration, commitment and serialization."""
    value = option.get(MULTIKICKER_FIELD)
    option_id = option.get("id")
    pieces = option_id.split("+") if type(option_id) is str else ()
    selections = [piece for piece in pieces if piece.startswith("multikicker:")]
    if value is None:
        if selections:
            raise ValueError("Multikicker declaration lost its payment fact")
        return None
    fact = validate_multikicker_fact(value)
    # Standalone payment facts have no option ID. Every selected option
    # must name exactly the printed instance, including colon-bearing IDs.
    if "id" in option:
        from ..multikicker_target_shapes import TARGET_FIELD

        expected = "multikicker:" + fact["instance_id"]
        if TARGET_FIELD in option:
            expected += f":{fact['count']}"
        if selections != [expected]:
            raise ValueError("Multikicker declaration changed its paid instance")
    return fact


def multikicker_cast_context(option):
    fact = multikicker_option_fact(option)
    return {MULTIKICKER_FIELD: fact} if fact is not None else {}


def validate_multikicker_commit(host, card, option):
    from ...compiled_kicker import KickerReceipt, KickerSource

    fact = multikicker_option_fact(option)
    if fact is None:
        return
    spec = compiled_multikicker_spec(host, card)
    if spec is None or fact != spec.payment_fact(fact['count']):
        raise ValueError('Multikicker contract changed before commitment')
    return KickerReceipt(
        KickerSource.current(card), spec.instance_id, spec.fingerprint, (1,),
        repetitions=fact["count"],
    )
