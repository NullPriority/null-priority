from __future__ import annotations

"""Current admitted cost lookup and complete-total optional fee expansion."""

from copy import deepcopy
from itertools import combinations

from ...card_programs.admission import program_has_complete_card_program_admission
from ...paid_entry_copy_model import (
    PAID_ENTRY_COPY_FIELD, PAID_ENTRY_COPY_HANDLER, PaidEntryCopySpec,
    SQUAD_EXILE_CARDS_FIELD, SQUAD_EXILE_PLAN_FIELD,
    entry_payments, payment_context, validate_paid_entry_copy_fact,
)
from ...semantic_runtime.cast_costs import default_cast_cost_component_registry
from ...zone_trigger_events import ZoneTransitionKind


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
        from ...paid_entry_copy_model import printed_paid_entry_spec, printed_squad_exile_graveyard_spec
        try:
            spec, = found
            expected = (
                printed_squad_exile_graveyard_spec(record, spec.instance_id)
                if spec.is_graveyard_exile_squad
                else printed_paid_entry_spec(record, spec.instance_id, spec.keyword)
            )
            if spec != expected:
                return None
        except ValueError:
            return None
    return tuple(found)


def _graveyard_exile_candidates(host, seat):
    if host is None or seat is None:
        return ()
    player = host.state.players.get(seat)
    if player is None:
        return ()
    gy_ids = tuple(player.zones.get('graveyard', ()))
    refs = []
    for oid in gy_ids:
        card = host.state.cards.get(oid)
        if card is not None and card.zone == 'graveyard' and card.owner == seat:
            refs.append(card.ref)
    return tuple(refs)


def with_paid_entry_copy_cost_schema(host, card, schema, *, suppress_source_costs):
    specs = () if suppress_source_costs else _compiled_specs(host, card)
    result = deepcopy(dict(schema))
    if specs is None or PAID_ENTRY_COPY_FIELD in result:
        return None
    if specs:
        rows = [spec.to_dict() for spec in specs]
        result[PAID_ENTRY_COPY_FIELD] = rows[0] if len(rows) == 1 else rows
    return result


def _squad_count_schema(existing, field, spec, *, maximum=None):
    result = deepcopy(dict(existing or {}))
    if 'field' in result:
        name = result.pop('field')
        result = {name: result}
    label = 'Squad payments' if field == 'squad_count' else 'Squad payments ' + spec.instance_id
    entry = {'type': 'integer', 'label': label,
        'minimum': 1, 'default': 1, 'required': True}
    if maximum is not None:
        entry['maximum'] = maximum
    result[field] = entry
    return result


def _squad_exile_schema(existing, legal_refs, *, count_per_payment, selected_count=None):
    result = deepcopy(dict(existing or {}))
    entry = {
        'type': 'object_ref_array',
        'label': 'Graveyard cards to exile for squad',
        'zone': 'graveyard',
        'destination': 'exile',
        'legal_refs': list(legal_refs),
        'count_per_payment': count_per_payment,
        'required': True,
    }
    if selected_count is not None:
        entry['count'] = selected_count
    result[SQUAD_EXILE_CARDS_FIELD] = entry
    return result


def _count_field(spec, multiple):
    return 'squad_count:' + spec.instance_id if multiple else 'squad_count'


def _fee_id(spec):
    return spec.keyword + ':' + spec.instance_id


def _fee_parts(option_id):
    return [piece for piece in option_id.split('+') if piece.startswith(('squad:', 'offspring:'))]


def _priced_option(option, selected, counts, multiple, *, gy_candidates=None, exile_cards=None, hint=False):
    paid = deepcopy(option)
    payments = []
    exile_plan = ()
    for spec in selected:
        paid['id'] += '+' + _fee_id(spec)
        label = str(paid.get('label') or 'Cast') + ' with ' + spec.keyword
        paid['label'] = label + (' ' + spec.instance_id if multiple else '')
        count = 1
        if spec.keyword == 'squad':
            field = _count_field(spec, multiple)
            count = counts.get(field, 1)
            if spec.is_graveyard_exile_squad:
                if gy_candidates is None:
                    return None
                max_count = len(gy_candidates) // spec.exile_graveyard_per_payment
                if max_count < 1 or count > max_count:
                    return None
                needed = count * spec.exile_graveyard_per_payment
                paid['choice_schema'] = _squad_count_schema(paid.get('choice_schema'), field, spec, maximum=max_count)
                paid['choice_schema'] = _squad_exile_schema(
                    paid.get('choice_schema'),
                    gy_candidates,
                    count_per_payment=spec.exile_graveyard_per_payment,
                    selected_count=needed,
                )
                if not hint:
                    if (not isinstance(exile_cards, (list, tuple))
                            or len(exile_cards) != needed
                            or len(set(exile_cards)) != needed
                            or any(type(ref) is not str or ref not in gy_candidates for ref in exile_cards)):
                        return None
                    exile_plan = tuple(exile_cards)
            else:
                paid['choice_schema'] = _squad_count_schema(paid.get('choice_schema'), field, spec)
        payments.append(spec.payment(count))
        for symbol, amount in spec.requirements.items():
            paid['requirements'][symbol] += amount * count
    paid[PAID_ENTRY_COPY_FIELD] = payment_context(tuple(payments))
    if exile_plan:
        paid[SQUAD_EXILE_PLAN_FIELD] = exile_plan
    return paid


def expand_paid_entry_copy_costs(options, schema, *, response=None, hint=False, host=None, seat=None):
    response = response or {}
    counts = {k: v for k, v in response.items() if k == 'squad_count' or str(k).startswith('squad_count:')}
    has_exile_submission = SQUAD_EXILE_CARDS_FIELD in response
    exile_cards = response.get(SQUAD_EXILE_CARDS_FIELD)
    if any(PAID_ENTRY_COPY_FIELD in base for base in options):
        raise ValueError("Entry payment must originate in the selected fees")
    if PAID_ENTRY_COPY_FIELD in response:
        return []
    if PAID_ENTRY_COPY_FIELD not in schema:
        return [] if (counts or has_exile_submission) else options
    raw = schema[PAID_ENTRY_COPY_FIELD]
    multiple = isinstance(raw, (tuple, list))
    specs = tuple(PaidEntryCopySpec.from_dict(row) for row in (raw if multiple else (raw,)))
    if (multiple and len(specs) < 2) or len({spec.instance_id for spec in specs}) != len(specs):
        return []
    fields = {_count_field(spec, multiple) for spec in specs if spec.keyword == 'squad'}
    has_gy_exile_spec = any(spec.is_graveyard_exile_squad for spec in specs)
    if not counts.keys() <= fields:
        return []
    if has_exile_submission and not has_gy_exile_spec:
        return []
    if hint:
        counts = {}
        exile_cards = None
    selected_id = response.get('cost_option')
    if any(type(count) is not int or count < 0 for count in counts.values()):
        return []
    if not multiple and counts.get('squad_count') == 0:
        if has_exile_submission and exile_cards:
            return []
        return options if selected_id in (None, '', *(row['id'] for row in options)) else []
    gy_candidates = _graveyard_exile_candidates(host, seat) if has_gy_exile_spec else None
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
            if has_exile_submission and exile_cards:
                return []
            return options
        suffix = ''.join('+' + part for part in pieces)
        out = []
        for base in options:
            if base['id'] + suffix == selected_id:
                paid = _priced_option(base, selected, counts, True,
                                      gy_candidates=gy_candidates, exile_cards=exile_cards, hint=hint)
                if paid is not None:
                    out.append(paid)
        return out
    if multiple and counts:
        return []

    # Each option fixes the subset. A repeat count belongs only to a selected
    # Squad instance and cannot be applied to a sibling or to an unpaid option.
    if has_exile_submission and not hint and not counts:
        if selected_id in (None, '', *(row['id'] for row in options)):
            return []
    result = [] if (counts or (has_exile_submission and not hint and exile_cards)) else list(options)
    for size in range(1, len(specs) + 1):
        for selected in combinations(specs, size):
            # Once repeat counts are submitted, a selected sibling must never
            # silently inherit a payment of one from the hint defaults.
            if counts and counts.keys() != {
                    _count_field(spec, multiple) for spec in selected if spec.keyword == 'squad'}:
                continue
            for option in options:
                paid = _priced_option(option, selected, counts, multiple,
                                      gy_candidates=gy_candidates, exile_cards=exile_cards, hint=hint)
                if paid is None:
                    continue
                if (counts or (has_exile_submission and not hint)) and selected_id and paid['id'] != selected_id:
                    continue
                result.append(paid)
    return result


def paid_entry_copy_cast_context(option):
    if PAID_ENTRY_COPY_FIELD not in option:
        return {}
    return {PAID_ENTRY_COPY_FIELD: validate_paid_entry_copy_fact(option[PAID_ENTRY_COPY_FIELD])}


def validate_paid_entry_copy_commit(host, card, option, *, seat=None):
    """Recheck the chosen fee against the current admitted source before payment."""
    payments = entry_payments(option[PAID_ENTRY_COPY_FIELD]) if PAID_ENTRY_COPY_FIELD in option else ()
    pieces = _fee_parts(str(option.get("id", "")))
    if not payments:
        if pieces or SQUAD_EXILE_PLAN_FIELD in option:
            raise ValueError("Missing paid entry declaration")
        return
    specs = _compiled_specs(host, card)
    # The compiler remains the admission boundary. Match a paid subset in
    # source order, never by price (two different lines can have equal fees).
    remaining = iter(specs or ())
    expected = []
    needed_exile = 0
    for payment in payments:
        spec = next((s for s in remaining if s.instance_id == payment.instance_id), None)
        if spec is None or spec.payment(payment.count) != payment:
            raise ValueError("Paid entry declaration changed before commitment")
        if spec.is_graveyard_exile_squad:
            needed_exile += spec.exile_graveyard_per_payment * payment.count
        expected.append(_fee_id(spec))
    if pieces != expected:
        raise ValueError("Paid entry option disagrees with its declaration")
    if needed_exile == 0:
        if SQUAD_EXILE_PLAN_FIELD in option:
            raise ValueError("Unexpected squad graveyard-exile plan")
        return
    plan = option.get(SQUAD_EXILE_PLAN_FIELD)
    candidates = _graveyard_exile_candidates(host, seat)
    if (not isinstance(plan, (list, tuple))
            or len(plan) != needed_exile
            or len(set(plan)) != needed_exile
            or any(type(ref) is not str or ref not in candidates for ref in plan)):
        raise ValueError("Squad graveyard-exile payment is invalid or no longer payable")


def commit_paid_entry_copy_exile(host, seat, card, option):
    """Atomically exile the validated graveyard cards for a non-mana Squad payment."""
    plan = option.get(SQUAD_EXILE_PLAN_FIELD)
    if not plan:
        return ()
    moved = []
    for ref in plan:
        paid = host._resolve_object(seat, ref, zones={'graveyard'}, owned_only=True)
        host.move_card(
            paid.object_id,
            'exile',
            reason=f"{card.printed_name} squad exile cost",
            semantic_events=False,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        moved.append(paid.ref)
    return tuple(moved)
