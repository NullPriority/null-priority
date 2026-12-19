"""Optional ordinary sacrifice price, sealed before canonical cast payment."""
from copy import deepcopy
from itertools import permutations
from collections.abc import Mapping
from ...card_programs.admission import program_has_complete_card_program_admission
from ...casualty_model import CASUALTY_HANDLER, CASUALTY_FIELD, CasualtyPaymentSet, FixedCasualtySpec
from ...power_sacrifice_model import power_sacrifice_predicate
from ...semantic_runtime.cast_costs import default_cast_cost_component_registry
from ..casting_additional_costs import FixedZoneChangeAdditionalCost, fixed_zone_change_cost_candidates


def compiled_casualty_specs(host, card):
    from ...compiler.casualty_nodes import printed_casualty_specs
    from .printed_copy_costs import printed_copy_costs

    return printed_copy_costs(host, card, CASUALTY_HANDLER, lambda record: printed_casualty_specs(record).values(),
                              default_cast_cost_component_registry(), program_has_complete_card_program_admission)


def casualty_sacrifice_cost(spec):
    return FixedZoneChangeAdditionalCost(operation='sacrifice_one', choice_field='sacrifice_cards',
        predicate=power_sacrifice_predicate(spec.minimum_power), schema_version=4)


def _casualty_suffix(specs):
    return ''.join('+casualty:' + spec.instance_id for spec in specs)


def _option_specs(option):
    raw = option['casualty_spec']
    if not isinstance(raw, list):
        specs = (FixedCasualtySpec.from_dict(raw),)
    else:
        if len(raw) < 2:
            raise ValueError('Malformed grouped Casualty declaration')
        specs = tuple(FixedCasualtySpec.from_dict(row) for row in raw)
        CasualtyPaymentSet.require_distinct(specs)
    # Equal thresholds have identical cost descriptors. Bind the chosen
    # declaration order to the option, including on replay before commit.
    identifier = option.get('id')
    if (not isinstance(identifier, str)
            or identifier.count('+casualty:') != len(specs)
            or not identifier.endswith(_casualty_suffix(specs))):
        raise ValueError('Casualty option and declarations disagree')
    return specs


def _costs(specs):
    return [casualty_sacrifice_cost(spec).to_descriptor() for spec in specs]


def grouped_casualty_specs(option, costs):
    if not isinstance(option.get('casualty_spec'), list) or not isinstance(costs, (list, tuple)):
        return ()
    try:
        specs = _option_specs(option)
    except (ValueError, TypeError):
        return ()
    return specs if list(costs) == _costs(specs) else ()


def _eligible(host, seat, card, spec):
    return fixed_zone_change_cost_candidates(
        host, actor=seat, cost=casualty_sacrifice_cost(spec), exclude_object_id=card.object_id)


def expand_casualty_options(host, seat, card, options, *, suppress_source_costs, mechanics, mandatory):
    if suppress_source_costs:
        return options
    try:
        specs = compiled_casualty_specs(host, card)
    except ValueError:
        return []
    if not specs:
        return options
    if mandatory or mechanics:
        return []
    candidates = {spec: _eligible(host, seat, card, spec) for spec in specs}
    eligible = tuple(spec for spec in specs if candidates[spec])
    available = len({ref for pool in candidates.values() for ref in pool})
    result = list(options)
    # A player may choose the payment order. Nested power thresholds allow
    # a distinct assignment iff the i-th hardest price has >= i candidates.
    for count in range(1, min(len(eligible), available) + 1):
        for group in permutations(eligible, count):
            sizes = sorted(len(candidates[spec]) for spec in group)
            if any(size < i for i, size in enumerate(sizes, 1)):
                continue
            for option in options:
                paid = deepcopy(option)
                paid['id'] += _casualty_suffix(group)
                label = ', then '.join(f'Casualty {spec.minimum_power}' for spec in group)
                paid['label'] = str(option.get('label') or 'Cast') + ' with ' + label
                paid['casualty_spec'] = group[0].to_dict() if count == 1 else [s.to_dict() for s in group]
                paid['_additional_option_costs'] = _costs(group)
                result.append(paid)
    return result


def finalize_casualty_option(host, seat, card, option, *, hint):
    if 'casualty_spec' not in option:
        return CASUALTY_FIELD not in option
    try:
        specs = _option_specs(option)
        compiled = compiled_casualty_specs(host, card)
        if any(spec not in compiled for spec in specs) or option.get('additional_costs') != _costs(specs):
            return False
        if hint:
            return True
        selected = option.get('selected_additional_costs')
        if not isinstance(selected, (list, tuple)) or len(selected) != len(specs):
            return False
        entries = []
        for i, (spec, row) in enumerate(zip(specs, selected)):
            if (not isinstance(row, Mapping) or row.get('operation') != 'sacrifice_one'
                    or type(row.get('cost_position')) is not int or row['cost_position'] != i
                    or row.get('card') not in _eligible(host, seat, card, spec)):
                return False
            current = next((c for c in host.state.cards.values() if c.ref == row['card']), None)
            if current is None:
                return False
            entries.append((spec, current.ref, current.logical_object_id))
        option[CASUALTY_FIELD] = CasualtyPaymentSet(tuple(entries)).to_wire()
    except (TypeError, ValueError):
        return False
    return True


def casualty_cast_context(option):
    if CASUALTY_FIELD not in option and 'casualty_spec' not in option:
        return {}
    if 'casualty_spec' not in option:
        raise ValueError('Casualty payment lost its declaration')
    paid = CasualtyPaymentSet.from_wire(option.get(CASUALTY_FIELD), _option_specs(option), exact=True)
    return {CASUALTY_FIELD: paid.to_wire()}
