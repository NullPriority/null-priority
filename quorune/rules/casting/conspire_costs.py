from __future__ import annotations

"""Current Conspire pair selection; existing cast owners pay its tap cost."""

from copy import deepcopy
import hashlib
from itertools import combinations
from ...card_programs.admission import program_has_complete_card_program_admission
from ...conspire_model import (
    CONSPIRE_HANDLER, CONSPIRE_FIELD, FixedConspireSpec, bind_conspire_payments, ConspireLedger,
)
from ...object_predicate import ObjectQuerySpec
from ...semantic_runtime.cast_costs import default_cast_cost_component_registry
from ...util import stable_json
from ..activation_costs import FixedTapActivationCost, fixed_tap_cost_candidates


def compiled_conspire_spec(host, card) -> tuple[FixedConspireSpec, ...]:
    """Return the complete ordered declaration tuple for this source."""
    record = host.card_record(card)
    if record is None or record.layout != 'normal' or record.faces or card.annotations.get('copy_overrides') is not None:
        return ()
    registry = default_cast_cost_component_registry()
    found = []
    for program in host.semantics.runtime_handler_programs_for_oracle(record.oracle_id, active_zone='all', event='cast.cost'):
        if (not host.semantic_program_is_current_trusted(program)
                or not program_has_complete_card_program_admission(program)):
            continue
        for descriptor in program.handlers:
            if descriptor.get('handler_id') == CONSPIRE_HANDLER:
                found.extend(registry.lower(descriptor, None))
    if len({spec.instance_id for spec in found}) != len(found):
        raise ValueError('Duplicate Conspire declaration')
    # The registry may enumerate independent programs in semantic key order.
    def declaration_order(spec):
        prefix, _, line = spec.instance_id.rpartition(':')
        return prefix, len(line) if line.isdecimal() else 0, spec.instance_id

    return tuple(sorted(found, key=declaration_order))


def conspire_candidates(host, seat, card):
    colors = set(host._effective_card_data(card).get('colors') or ())
    if not colors:
        return ()
    cost = FixedTapActivationCost(count=2, predicate=ObjectQuerySpec(zones=('battlefield',),
        controller='$actor', types_all=('creature',), tapped=False, known_to_actor=True))
    refs = set(fixed_tap_cost_candidates(host, actor=seat, source=card, cost=cost))
    return tuple(sorted((candidate for candidate in host.state.cards.values()
        if candidate.ref in refs and colors.intersection(host._effective_card_data(candidate).get('colors') or ())),
        key=lambda candidate: candidate.ref))


def effective_conspire_specs(host, seat, card, *, origin=None, cast_type_line=None) -> tuple[FixedConspireSpec, ...]:
    specs = list(compiled_conspire_spec(host, card))
    from ...semantic_runtime.p2_mana_casting_06_runtime import rassilon_conspire_specs
    specs.extend(rassilon_conspire_specs(host, seat, card, origin=origin, cast_type_line=cast_type_line))
    if len({spec.instance_id for spec in specs}) != len(specs):
        raise ValueError('Duplicate Conspire declaration')
    return tuple(specs)


def expand_conspire_options(host, seat, card, options, *, suppress_source_costs, mechanics, mandatory):
    if suppress_source_costs:
        return options
    if card.zone != "exile":
        specs = compiled_conspire_spec(host, card)
        if not specs:
            return options
        if mandatory or any(str(row.get('kind') or '').casefold() != 'affinity' for row in mechanics):
            return []
        return _expand_payments(specs, conspire_candidates(host, seat, card), options)
    static_specs = compiled_conspire_spec(host, card)
    candidates = None
    result = []
    for option in options:
        specs = effective_conspire_specs(host, seat, card, origin=card.zone, cast_type_line=option.get("cast_type_line"))
        if not specs:
            result.append(option)
            continue
        if mandatory or any(str(row.get('kind') or '').casefold() != 'affinity' for row in mechanics):
            if not static_specs:
                result.append(option)
            continue
        if candidates is None:
            candidates = conspire_candidates(host, seat, card)
        result.extend(_expand_payments(specs, candidates, [option]))
    return result


def _expand_payments(specs: tuple[FixedConspireSpec, ...], candidates, options):
    """Enumerate subsets in declaration order, retaining all unpaid bases."""
    result = list(options)
    for spec in specs:
        # Snapshot prior subsets so this instance can be paid at most once.
        prior = []
        for option in result:
            ledger = ConspireLedger.from_wire(option[CONSPIRE_FIELD]) if CONSPIRE_FIELD in option else ConspireLedger()
            if len(candidates) - len(ledger.refs) >= 2:
                prior.append((option, ledger))
        for pair in combinations(candidates, 2):
            fact = spec.payment_fact([{'ref': c.ref, 'logical_object_id': c.logical_object_id} for c in pair])
            suffix = '+conspire:' + spec.instance_id + ':' + hashlib.sha256(stable_json(fact).encode('utf-8')).hexdigest()
            for option, ledger in prior:
                updated = ledger.extend(fact)
                if updated is None:
                    continue
                paid = deepcopy(option)
                paid['id'] += suffix
                label = 'Conspire' if len(specs) == 1 else f'Conspire ({spec.instance_id})'
                paid['label'] = str(option.get('label') or 'Cast') + ' with ' + label + ' (' + ', '.join(
                    c.printed_name + ' [' + c.ref + ']' for c in pair) + ')'
                paid[CONSPIRE_FIELD] = updated.to_wire()
                result.append(paid)
    return result


def conspire_tap_cards(host, seat, card, option):
    if CONSPIRE_FIELD not in option:
        return ()
    payments = bind_conspire_payments(
        effective_conspire_specs(host, seat, card, origin=card.zone, cast_type_line=option.get("cast_type_line")),
        option[CONSPIRE_FIELD],
    )
    candidates = {candidate.ref: candidate for candidate in conspire_candidates(host, seat, card)}
    result = []
    for _, fact in payments:
        for row in fact['objects']:
            candidate = candidates.get(row['ref'])
            if candidate is None or candidate.logical_object_id != row['logical_object_id']:
                raise ValueError('A chosen Conspire creature is no longer available')
            result.append(candidate)
    return tuple(result)


def conspire_cast_context(option):
    if CONSPIRE_FIELD not in option:
        return {}
    return {CONSPIRE_FIELD: ConspireLedger.from_wire(option[CONSPIRE_FIELD]).to_wire()}


def conspire_payment_cards(host, seat, card, option, selected):
    """Compose separately selected tap resources before mana affordability."""
    try:
        conspirators = conspire_tap_cards(host, seat, card, option)
    except ValueError:
        return None
    if {candidate.object_id for candidate in selected}.intersection(candidate.object_id for candidate in conspirators):
        return None
    return [*selected, *conspirators]
