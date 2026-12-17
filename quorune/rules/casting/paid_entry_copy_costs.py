from __future__ import annotations

"""Current admitted cost lookup and complete-total optional fee expansion."""

from copy import deepcopy
from itertools import combinations

from ...card_programs.admission import program_has_complete_card_program_admission
from ...paid_entry_copy_model import (
    PAID_ENTRY_COPY_FIELD, PAID_ENTRY_COPY_HANDLER, PaidEntryCopySpec,
    entry_payments, payment_context, validate_paid_entry_copy_fact,
)
from ...semantic_runtime.cast_costs import default_cast_cost_component_registry


def _compiled_specs(host, card):
    record = host.card_record(card)
    if record is None or record.layout != 'normal' or record.faces or card.annotations.get('copy_overrides') is not None:
        return ()
    if getattr(card, "oracle_id", record.oracle_id) != record.oracle_id:
        return None
    registry = default_cast_cost_component_registry()
    found = []
    for program in host.semantics.runtime_handler_programs_for_oracle(record.oracle_id, active_zone='all', event='cast.cost'):
        for descriptor in program.handlers:
            if descriptor.get('handler_id') != PAID_ENTRY_COPY_HANDLER:
                continue
            if (getattr(program, "oracle_id", record.oracle_id) != record.oracle_id
                    or not host.semantic_program_is_current_trusted(program)
                    or not program_has_complete_card_program_admission(program)):
                return None
            found.extend(registry.lower(descriptor, None))
    if found:
        from ...paid_entry_copy_model import printed_paid_entry_spec
        try:
            spec, = found
            if spec != printed_paid_entry_spec(record, spec.instance_id, spec.keyword):
                return None
        except ValueError:
            return None
    return tuple(found)


def with_paid_entry_copy_cost_schema(host, card, schema, *, suppress_source_costs):
    specs = () if suppress_source_costs else _compiled_specs(host, card)
    result = deepcopy(dict(schema))
    if specs is None or PAID_ENTRY_COPY_FIELD in result:
        return None
    if specs:
        rows = [spec.to_dict() for spec in specs]
        result[PAID_ENTRY_COPY_FIELD] = rows[0] if len(rows) == 1 else rows
    return result


def _squad_count_schema(existing, field, spec):
    result = deepcopy(dict(existing or {}))
    if 'field' in result:
        name = result.pop('field')
        result = {name: result}
    label = 'Squad payments' if field == 'squad_count' else 'Squad payments ' + spec.instance_id
    result[field] = {'type': 'integer', 'label': label,
        'minimum': 1, 'default': 1, 'required': True}
    return result


def _count_field(spec, multiple):
    return 'squad_count:' + spec.instance_id if multiple else 'squad_count'


def _fee_id(spec):
    return spec.keyword + ':' + spec.instance_id


def _fee_parts(option_id):
    return [piece for piece in option_id.split('+') if piece.startswith(('squad:', 'offspring:'))]


def _priced_option(option, selected, counts, multiple):
    paid = deepcopy(option)
    payments = []
    for spec in selected:
        paid['id'] += '+' + _fee_id(spec)
        label = str(paid.get('label') or 'Cast') + ' with ' + spec.keyword
        paid['label'] = label + (' ' + spec.instance_id if multiple else '')
        count = 1
        if spec.keyword == 'squad':
            field = _count_field(spec, multiple)
            count = counts.get(field, 1)
            paid['choice_schema'] = _squad_count_schema(paid.get('choice_schema'), field, spec)
        payments.append(spec.payment(count))
        for symbol, amount in spec.requirements.items():
            paid['requirements'][symbol] += amount * count
    paid[PAID_ENTRY_COPY_FIELD] = payment_context(tuple(payments))
    return paid


def expand_paid_entry_copy_costs(options, schema, *, response=None, hint=False):
    response = response or {}
    counts = {k: v for k, v in response.items() if k == 'squad_count' or str(k).startswith('squad_count:')}
    if any(PAID_ENTRY_COPY_FIELD in base for base in options):
        raise ValueError("Entry payment must originate in the selected fees")
    if PAID_ENTRY_COPY_FIELD in response:
        return []
    if PAID_ENTRY_COPY_FIELD not in schema:
        return [] if counts else options
    raw = schema[PAID_ENTRY_COPY_FIELD]
    multiple = isinstance(raw, (tuple, list))
    specs = tuple(PaidEntryCopySpec.from_dict(row) for row in (raw if multiple else (raw,)))
    if (multiple and len(specs) < 2) or len({spec.instance_id for spec in specs}) != len(specs):
        return []
    fields = {_count_field(spec, multiple) for spec in specs if spec.keyword == 'squad'}
    if not counts.keys() <= fields:
        return []
    if hint:
        counts = {}
    selected_id = response.get('cost_option')
    if any(type(count) is not int or count < 0 for count in counts.values()):
        return []
    if not multiple and counts.get('squad_count') == 0:
        return options if selected_id in (None, '', *(row['id'] for row in options)) else []
    if multiple and not hint and selected_id:
        if not isinstance(selected_id, str) or 0 in counts.values():
            return []
        # Bind the actual submission once, before expansion. Only hints need
        # the powerset. Equal prices cannot stand in for sibling declarations.
        pieces = _fee_parts(selected_id)
        selected = tuple(spec for spec in specs if _fee_id(spec) in pieces)
        if pieces != [_fee_id(spec) for spec in selected]:
            return []
        if counts.keys() != {_count_field(spec, True) for spec in selected if spec.keyword == 'squad'}:
            return []
        if not selected:
            return options
        suffix = ''.join('+' + part for part in pieces)
        return [_priced_option(base, selected, counts, True) for base in options
                if base['id'] + suffix == selected_id]
    if multiple and counts:
        return []

    # Each option fixes the subset. A repeat count belongs only to a selected
    # Squad instance and cannot be applied to a sibling or to an unpaid option.
    result = [] if counts else list(options)
    for size in range(1, len(specs) + 1):
        for selected in combinations(specs, size):
            # Once repeat counts are submitted, a selected sibling must never
            # silently inherit a payment of one from the hint defaults.
            if counts and counts.keys() != {
                    _count_field(spec, multiple) for spec in selected if spec.keyword == 'squad'}:
                continue
            for option in options:
                paid = _priced_option(option, selected, counts, multiple)
                if counts and selected_id and paid['id'] != selected_id:
                    continue
                result.append(paid)
    return result


def paid_entry_copy_cast_context(option):
    if PAID_ENTRY_COPY_FIELD not in option:
        return {}
    return {PAID_ENTRY_COPY_FIELD: validate_paid_entry_copy_fact(option[PAID_ENTRY_COPY_FIELD])}


def validate_paid_entry_copy_commit(host, card, option):
    """Recheck the chosen fee against the current admitted source before payment."""
    payments = entry_payments(option[PAID_ENTRY_COPY_FIELD]) if PAID_ENTRY_COPY_FIELD in option else ()
    pieces = _fee_parts(str(option.get("id", "")))
    if not payments:
        if pieces:
            raise ValueError("Missing paid entry declaration")
        return
    specs = _compiled_specs(host, card)
    # The compiler remains the admission boundary. Match a paid subset in
    # source order, never by price (two different lines can have equal fees).
    remaining = iter(specs or ())
    expected = []
    for payment in payments:
        spec = next((s for s in remaining if s.instance_id == payment.instance_id), None)
        if spec is None or spec.payment(payment.count) != payment:
            raise ValueError("Paid entry declaration changed before commitment")
        expected.append(_fee_id(spec))
    if pieces != expected:
        raise ValueError("Paid entry option disagrees with its declaration")
