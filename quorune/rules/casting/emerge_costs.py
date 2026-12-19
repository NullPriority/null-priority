from __future__ import annotations

"""Admitted Emerge alternatives, chosen sacrifices and total-cost reduction."""

import math

from ...additional_cost_vocabulary import SACRIFICE_ONE_COST
from ...card_programs.admission import program_has_complete_card_program_admission
from ...emerge_model import EMERGE_FIELD, EmergeSelection, FixedManaEmergeSpec
from ...semantic_runtime.emerge import emerge_program_spec
from ..casting_additional_costs import FixedZoneChangeAdditionalCost, fixed_zone_change_cost_candidates


def compiled_emerge_spec(host, card):
    record = host.card_record(card)
    if record is None or record.layout != 'normal' or record.faces or card.annotations.get('copy_overrides') is not None:
        return None
    found = None
    for program in host.semantics.runtime_handler_programs_for_oracle(record.oracle_id, active_zone='all', event='cast.cost'):
        try:
            spec = emerge_program_spec(program)
        except (KeyError, TypeError, ValueError):
            return None
        if spec is None:
            continue
        if (found is not None or not host.semantic_program_is_current_trusted(program)
                or not program_has_complete_card_program_admission(program)
                or not set(spec.capabilities).issubset(program.capability_dependencies)):
            return None
        found = spec
    return found


def emerge_sacrifice_cost(spec: FixedManaEmergeSpec):
    return FixedZoneChangeAdditionalCost(operation=SACRIFICE_ONE_COST, choice_field='sacrifice_cards',
        predicate=spec.sacrifice_query)


def _mana_value(host, card):
    value = host._effective_card_data(card).get('mana_value')
    if type(value) not in {int, float} or not math.isfinite(value) or value < 0 or int(value) != value:
        raise ValueError('Emerge requires an exact current permanent mana value')
    return int(value)


def emerge_base_options(host, seat, card, *, commander_tax, enabled):
    spec = compiled_emerge_spec(host, card) if enabled else None
    if spec is None:
        return []
    return _emerge_options_for_spec(host, seat, card, spec, commander_tax=commander_tax)


def _emerge_options_for_spec(host, seat, card, spec: FixedManaEmergeSpec, *, commander_tax):
    """Enumerate candidate costs only. Payment rechecks the admitted program."""
    cost = emerge_sacrifice_cost(spec)
    result = []
    for ref in fixed_zone_change_cost_candidates(host, actor=seat, cost=cost, exclude_object_id=card.object_id):
        victim = host._resolve_object(seat, ref, zones={'battlefield'}, controlled_only=True)
        mana = dict(spec.requirements)
        mana['GENERIC'] += commander_tax
        selection = EmergeSelection(spec, victim.object_id, victim.ref,
            victim.zone_change_counter, _mana_value(host, victim))
        result.append({'id': selection.option_id,
            'kind': 'alternate', 'label': 'Emerge by sacrificing ' + victim.printed_name,
            'requirements': mana, EMERGE_FIELD: selection.to_dict(), '_additional_option_costs': [cost.to_descriptor()]})
    return result


def _selection(host, seat, card, option, *, check_mana_value):
    if EMERGE_FIELD not in option:
        return None
    selected = EmergeSelection.from_dict(option[EMERGE_FIELD])
    if compiled_emerge_spec(host, card) != selected.spec:
        raise ValueError('Emerge declaration changed before payment')
    victim = host.state.cards.get(selected.object_id)
    legal = fixed_zone_change_cost_candidates(host, actor=seat, cost=emerge_sacrifice_cost(selected.spec),
        exclude_object_id=card.object_id)
    if (victim is None or victim.ref != selected.ref or victim.zone_change_counter != selected.zone_change_counter
            or victim.ref not in legal):
        raise ValueError(f'The chosen Emerge {selected.spec.quality} is no longer available')
    if check_mana_value and _mana_value(host, victim) != selected.mana_value:
        raise ValueError('The chosen Emerge mana value changed before total-cost calculation')
    return selected


def reduce_emerge_total(host, seat, card, option):
    selected = _selection(host, seat, card, option, check_mana_value=True)
    if selected is None:
        return
    before = option['requirements']['GENERIC']
    option['requirements'] = selected.spec.reduce_total(option['requirements'], selected.mana_value)
    option.setdefault('cost_reductions', []).append({'kind': 'emerge',
        'count': before - option['requirements']['GENERIC']})


def finalize_emerge_selection(host, seat, card, option, response, choice_schema, *, hint):
    selected = _selection(host, seat, card, option, check_mana_value=True)
    if selected is None:
        return True
    if not hint:
        choices = [response[key] for key in ('sacrifice_cards', 'cost_cards') if key in response]
        if not choices or any(not isinstance(refs, (list, tuple)) or list(refs) != [selected.ref]
                for refs in choices):
            return False
    # The alternative may narrow the additional-cost owner's candidates, but
    # must never restore a candidate that the payment schema excluded.
    schema = choice_schema.get('sacrifice_cards')
    if (not isinstance(schema, dict) or type(schema.get('count')) is not int or schema['count'] != 1
            or not isinstance(schema.get('legal_refs'), (list, tuple))
            or selected.ref not in schema['legal_refs']):
        return False
    schema['legal_refs'] = [selected.ref]
    return True


def validate_emerge_after_mana_payment(host, seat, card, option):
    # A chosen permanent may tap for mana first, but consuming that same
    # incarnation for a mana ability cannot also pay the Emerge sacrifice.
    _selection(host, seat, card, option, check_mana_value=False)
