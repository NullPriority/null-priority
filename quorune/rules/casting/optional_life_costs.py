from __future__ import annotations

"""Current source discovery and optional life choices around canonical casting."""

from collections import defaultdict
from copy import deepcopy
import hashlib
from itertools import product

from ...ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ...card_program_faces import program_matches_face
from ...card_programs.admission import program_has_complete_card_program_admission
from ...object_predicate import ObjectQuerySpec
from ...object_query import object_matches_query, object_query_result
from ..optional_life_cost_model import (
    BLACK_PHYREXIAN_LIFE_HANDLER,
    OPTIONAL_LIFE_COST_EVENT, OPTIONAL_LIFE_COST_HANDLER, OPTIONAL_LIFE_COST_FIELD,
    BlackToPhyrexianLifeSpec, OptionalLifeColorReductionSpec,
    optional_life_cost_amount, parse_optional_life_cost_spec,
)
from ...util import stable_json

BLACK_LIFE_ACTIVATION_OPTION_PREFIX = "black-life:"


def _active_optional_life_sources(host, seat, *, handler_ids):
    candidates = []
    for source in host._semantic_event_sources(zones={'battlefield'}):
        if source.zone != 'battlefield' or source.phased_out or source.controller != seat:
            continue
        record = host.card_record(source)
        if record is None:
            continue
        for program in host.semantics.runtime_handler_programs_for_oracle(
            record.oracle_id, active_zone='battlefield', event=OPTIONAL_LIFE_COST_EVENT
        ):
            if not any(d.get('handler_id') in handler_ids for d in program.handlers):
                continue
            if (host.semantic_program_is_current_trusted(program)
                    and program_has_complete_card_program_admission(program)
                    and program_matches_face(record, program, source)):
                candidates.append((source, program))
    if not candidates:
        return ()
    current = host._effective_static_component_key_map()
    active = []
    for source, program in candidates:
        if CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or program.key not in current.get(source.object_id, ()):
            continue
        active.append((source, program))
    return tuple(active)


def black_to_phyrexian_life_providers(host, seat):
    """Active battlefield sources allowing each {B} in a cost to be paid with 2 life."""
    from ...semantic_runtime.cast_costs import default_cast_cost_component_registry

    active = _active_optional_life_sources(host, seat, handler_ids={BLACK_PHYREXIAN_LIFE_HANDLER})
    if not active:
        return ()
    registry = default_cast_cost_component_registry()
    result = []
    for source, program in active:
        for descriptor in program.handlers:
            if descriptor.get('handler_id') != BLACK_PHYREXIAN_LIFE_HANDLER:
                continue
            for spec in registry.lower(descriptor, None):
                if isinstance(spec, BlackToPhyrexianLifeSpec):
                    result.append({
                        'source': source.object_id,
                        'logical': source.logical_object_id,
                        'program': program.key,
                        'cost': spec.to_dict(),
                    })
    return tuple(sorted(result, key=lambda r: (r['source'], r['program'])))


def black_life_activation_options(host, seat, requirements):
    """Build ActivationManaCostOption alternatives replacing k {B} pips with 2*k life."""
    req_b = int(requirements.get("B", 0)) if requirements else 0
    if req_b <= 0 or not black_to_phyrexian_life_providers(host, seat):
        return ()
    from ...activation_mana_cost import ActivationManaCostOption
    from ...replacement.immutable import FrozenMap

    options = []
    for k in range(req_b + 1):
        updated = dict(requirements)
        updated["B"] = req_b - k
        options.append(
            ActivationManaCostOption(
                option_id=f"{BLACK_LIFE_ACTIVATION_OPTION_PREFIX}{k}",
                requirements=FrozenMap(updated),
                life_payment=2 * k,
            )
        )
    return tuple(options)


def payable_black_life_activation_options(host, seat, source, ability, requirements, *, exclude_sources=(), spend_context=None):
    from ...life_state import available_life_for_payment

    all_options = black_life_activation_options(host, seat, requirements)
    if not all_options:
        return ()
    max_life = available_life_for_payment(host, seat)
    payable = []
    for option in all_options:
        if option.life_payment > max_life:
            continue
        reqs = dict(option.requirements)
        if sum(reqs.values()) == 0 or host._cost_is_affordable(
            seat, reqs, exclude_sources=set(exclude_sources), spend_context=spend_context,
        ):
            payable.append(option)
    return tuple(payable)


def select_black_life_activation_option(host, seat, source, ability, requirements, requested_id, *, exclude_sources=(), spend_context=None):
    options = payable_black_life_activation_options(
        host, seat, source, ability, requirements, exclude_sources=exclude_sources, spend_context=spend_context,
    )
    if not options:
        raise ValueError("No payable black-to-life activation cost option")
    if requested_id is None:
        return options[0]
    match = next((option for option in options if option.option_id == requested_id), None)
    if match is None:
        raise ValueError("Selected black-to-life activation cost option is not payable")
    return match


def optional_life_providers(host, seat, card, *, cast_type_line):
    from ...semantic_runtime.cast_costs import default_cast_cost_component_registry
    registry = default_cast_cost_component_registry()
    active = _active_optional_life_sources(host, seat, handler_ids={OPTIONAL_LIFE_COST_HANDLER})
    if not active:
        return ()
    effective = dict(host._effective_card_data(card))
    if cast_type_line is not None:
        effective['type_line'] = cast_type_line
    row = object_query_result(card, effective, type_parts=host._type_parts(str(effective.get('type_line') or '')),
        known_to_actor=True, attached_to_ref=None)
    result = []
    for source, program in active:
        for descriptor in program.handlers:
            if descriptor.get('handler_id') != OPTIONAL_LIFE_COST_HANDLER:
                continue
            for spec in registry.lower(descriptor, None):
                predicate = ObjectQuerySpec(colors_any=(spec.color,), types_any=('artifact', 'battle', 'creature', 'enchantment', 'planeswalker'))
                if object_matches_query(row, predicate):
                    result.append({'source': source.object_id, 'logical': source.logical_object_id, 'program': program.key,
                        'cost': spec.to_dict()})
    return tuple(sorted(result, key=lambda r: (r['cost']['color'], r['source'], r['program'])))


def _build_life_reduction_choice(option, selected, *, version):
    fact = {'schema_version': version, 'base_option': option['id'], 'sources': selected}
    choice = deepcopy(option)
    choice[OPTIONAL_LIFE_COST_FIELD] = fact
    choice['id'] += '+life-reduction:' + hashlib.sha256(stable_json(fact).encode('utf-8')).hexdigest()[:24]
    choice['label'] = str(option.get('label') or 'Cast') + f'; pay {2 * len(selected)} life'
    return choice


def optional_life_cost_variants(host, seat, card, options, *, cast_type_line):
    providers = optional_life_providers(host, seat, card, cast_type_line=cast_type_line)
    black_providers = black_to_phyrexian_life_providers(host, seat)
    if not providers and not black_providers:
        return options
    groups = defaultdict(list)
    for provider in providers:
        groups[provider['cost']['color']].append(provider)
    colors = sorted(groups)
    from ...life_state import available_life_for_payment

    maximum = max(0, available_life_for_payment(host, seat) // 2)
    # Equal-color providers have identical consequences. Enumerate counts, not subsets.
    counts = tuple(tuple(n) for n in product(*(range(min(len(groups[c]), maximum) + 1) for c in colors)) if 0 < sum(n) <= maximum)
    from ...morph import FACE_DOWN_CAST_METHODS
    canonical_black = black_providers[0] if black_providers else None
    result = []
    for option in options:
        result.append(option)
        if option['id'] in FACE_DOWN_CAST_METHODS:
            continue
        for count in counts:
            selected = [provider for color, number in zip(colors, count) for provider in groups[color][:number]]
            result.append(_build_life_reduction_choice(option, selected, version=1))
        if canonical_black is not None:
            req_b = int((option.get('requirements') or {}).get('B', 0))
            max_black = min(req_b, maximum)
            for k in range(1, max_black + 1):
                selected = [canonical_black for _ in range(k)]
                result.append(_build_life_reduction_choice(option, selected, version=2))
            for count in counts:
                base_selected = [provider for color, number in zip(colors, count) for provider in groups[color][:number]]
                used_b = sum(1 for p in base_selected if p['cost']['color'] == 'B')
                remaining_b = max(0, req_b - used_b)
                remaining_life = max(0, maximum - len(base_selected))
                for k in range(1, min(remaining_b, remaining_life) + 1):
                    selected = [*base_selected, *(canonical_black for _ in range(k))]
                    result.append(_build_life_reduction_choice(option, selected, version=2))
    return result


def apply_optional_life_reduction(option):
    if not optional_life_cost_amount(option):
        return
    reductions = defaultdict(int)
    for source in option[OPTIONAL_LIFE_COST_FIELD]['sources']:
        reductions[parse_optional_life_cost_spec(source['cost']).color] += 1
    applied = {}
    for color, amount in sorted(reductions.items()):
        applied[color] = min(option['requirements'].get(color, 0), amount)
        option['requirements'][color] -= applied[color]
    option.setdefault('cost_reductions', []).append({'kind': 'optional_life_colored', 'reduction': applied})


def alternate_cast_life_amount(option):
    from .global_alternatives import battlefield_alternative_life_amount
    from .library_top_life import mana_value_life_amount

    return mana_value_life_amount(option) + battlefield_alternative_life_amount(option)


def optional_life_payment_affordable(host, seat, option, response):
    from ...life_state import LifeStateError, prepare_life_payment
    from ...printed_mana_cost_model import printed_phyrexian_life_payment
    from ..casting_additional_cost_groups import fixed_life_payment_additional_cost, announced_x_life_additional_cost
    from .library_top_life import mana_value_life_price_field

    from ...targeted_spell_costs import targeted_spell_life_payment

    printed = printed_phyrexian_life_payment(option)
    targeted = targeted_spell_life_payment(option)
    alternate = alternate_cast_life_amount(option)
    amount = optional_life_cost_amount(option) + printed + alternate + targeted
    if not amount:
        return True
    from ..cast_activation_life_prohibition import cast_activate_life_payment_prohibited

    if cast_activate_life_payment_prohibited(host, seat):
        return False
    for raw in option.get('additional_costs', ()):
        fixed = fixed_life_payment_additional_cost(raw)
        declared = announced_x_life_additional_cost(raw)
        if fixed is not None:
            amount += fixed.amount
        elif declared is not None:
            amount += declared.amount_for(option.get('announced_additional_x'))
        elif raw.get('kind') == 'life_x':
            amount += int(response.get('x', 0))
    if printed or alternate or targeted or mana_value_life_price_field(option) is not None:
        try:
            prepare_life_payment(host, seat, amount)
        except LifeStateError:
            return False
        return True
    from ...life_state import available_life_for_payment

    return available_life_for_payment(host, seat) >= amount
