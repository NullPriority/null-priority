"""Optional artifact/enchantment/token sacrifice through ordinary zone prices."""
from collections.abc import Mapping
from copy import deepcopy
from ...bargain_model import BARGAIN_HANDLER, FixedBargainSpec
from ...card_programs.admission import program_has_complete_card_program_admission
from ...declared_cast_cost_model import DECLARED_CAST_COSTS_FIELD, DeclaredCastCostFacts, DeclaredCastCostKind
from ...sacrifice_union_model import controlled_permanent_predicate
from ...semantic_runtime.cast_costs import default_cast_cost_component_registry
from ..casting_additional_costs import FixedZoneChangeAdditionalCost, fixed_zone_change_cost_candidates


def compiled_bargain_spec(host, card):
    record = host.card_record(card)
    if record is None or record.layout != 'normal' or record.faces or card.annotations.get('copy_overrides') is not None:return None
    registry = default_cast_cost_component_registry();found = []
    for program in host.semantics.runtime_handler_programs_for_oracle(record.oracle_id, active_zone='all', event='cast.cost'):
        if not host.semantic_program_is_current_trusted(program) or not program_has_complete_card_program_admission(program):continue
        for descriptor in program.handlers:
            if descriptor.get('handler_id') == BARGAIN_HANDLER:found.extend(registry.lower(descriptor, None))
    return found[0] if len(found) == 1 else None


def bargain_sacrifice_cost(spec):
    return FixedZoneChangeAdditionalCost(operation='sacrifice_one', choice_field='sacrifice_cards', schema_version=5,
        predicate=controlled_permanent_predicate(), predicate_union=spec.price_union())


def expand_bargain_options(host, seat, card, options, *, suppress_source_costs, mechanics, mandatory):
    spec = None if suppress_source_costs else compiled_bargain_spec(host, card)
    if spec is None:return options
    if mandatory or mechanics:return []
    price = bargain_sacrifice_cost(spec)
    can_pay = bool(fixed_zone_change_cost_candidates(host, actor=seat, cost=price, exclude_object_id=card.object_id))
    result = []
    for option in options:
        base = deepcopy(option);base['bargain_spec'] = spec.to_dict();base[DECLARED_CAST_COSTS_FIELD] = spec.declaration(False).to_dict();result.append(base)
        if not can_pay:continue
        paid = deepcopy(base);paid['id'] += '+bargain:' + spec.instance_id
        paid['label'] = str(option.get('label') or 'Cast') + ' with Bargain'
        paid[DECLARED_CAST_COSTS_FIELD] = spec.declaration(True).to_dict()
        paid['_additional_option_costs'] = [price.to_descriptor()];result.append(paid)
    return result


def _linked_declaration(option):
    """Decode the same sealed instance for target binding, finalization and stack creation."""
    spec = FixedBargainSpec.from_dict(option['bargain_spec'])
    facts = DeclaredCastCostFacts.from_dict(option.get(DECLARED_CAST_COSTS_FIELD))
    chosen = facts.chosen(DeclaredCastCostKind.BARGAIN, spec.instance_id)
    if facts != spec.declaration(chosen):
        raise ValueError('Bargain requires exactly its own printed choice')
    return spec, facts, chosen


def finalize_bargain_option(host, seat, card, option, *, hint):
    if 'bargain_spec' not in option:
        return DECLARED_CAST_COSTS_FIELD not in option
    try:
        spec, _, chosen = _linked_declaration(option)
    except (ValueError, TypeError):
        return False
    if spec != compiled_bargain_spec(host, card):
        return False
    price = bargain_sacrifice_cost(spec)
    if option.get('additional_costs', []) != ([price.to_descriptor()] if chosen else []):
        return False
    selected = option.get('selected_additional_costs', ())
    if not isinstance(selected, (list, tuple)):
        return False
    if not chosen or hint:
        return not selected
    if len(selected) != 1 or not isinstance(selected[0], Mapping):
        return False
    payment = selected[0]
    from .additional_zone_costs import select_zone_change_additional_cost

    if type(payment.get('cost_position')) is not int:
        return False
    result = select_zone_change_additional_cost(
        host, seat, card, option, option['additional_costs'], {price.choice_field: [payment.get('card')]},
        position=0, hint=False, choice_schema={})
    return result is not None and result[0] and payment == result[1]


def declared_bargain_context(option):
    if 'bargain_spec' not in option:
        if DECLARED_CAST_COSTS_FIELD in option:
            raise ValueError('Bargain facts require a printed declaration')
        return {}
    _, facts, _ = _linked_declaration(option)
    return {DECLARED_CAST_COSTS_FIELD: facts.to_dict()}


def bind_bargain_targets(option, condition, binding):
    """Bind fixed groups before payment, retaining no unpaid target role."""
    from ...declared_cost_conditions import DeclaredCastCostCondition, bargain_target_schema

    if not isinstance(condition, DeclaredCastCostCondition) or condition.cost_kind != DeclaredCastCostKind.BARGAIN:
        raise ValueError('Expected a linked Bargain target condition')
    context = declared_bargain_context(option)
    chosen = condition.matches(context.get(DECLARED_CAST_COSTS_FIELD))
    expected = bargain_target_schema(binding, chosen)
    if 'target_schema' in option:
        from ...replacement.immutable import thaw_value
        submitted = thaw_value(option['target_schema'])
        if submitted != expected or (submitted and any(
                type(group.get(key)) is not int for group in submitted['groups'] for key in ('min', 'max'))):
            raise ValueError('Bargain declaration and selected target schema disagree')
    return expected


def bind_bargain_target_option(program, option):
    """Return None for an unrelated program. Malformed linked programs must fail."""
    from ...declared_cost_conditions import DeclaredCastCostCondition, BARGAIN_TARGET_CAPABILITY

    declared = getattr(program, 'capability_dependencies', ()) or ()
    effects = getattr(program, 'effects', ())
    wrappers = [effect for effect in effects if effect.get('op') == 'apply_if_public_condition'
                and effect.get('schema_version') == 12 and 'target_binding' in effect]
    if not wrappers:
        if BARGAIN_TARGET_CAPABILITY in declared:
            raise ValueError('Bargain target declaration lost its binding')
        return None
    from ..declared_cost_condition_shapes import declared_cost_condition_capabilities

    if len(wrappers) != 1 or wrappers[0] != effects[-1] or 'effects' in option:
        raise ValueError('Expected one final printed Bargain result')
    dependencies = declared_cost_condition_capabilities(
        effects=effects, target_schema=getattr(program, 'target_schema', None),
        mechanic_ids=getattr(program, 'coverage', ()))
    if BARGAIN_TARGET_CAPABILITY not in dependencies or not set(dependencies).issubset(declared):
        raise ValueError('Bargain target roles lack complete source closure')
    wrapper = wrappers[0]
    condition = DeclaredCastCostCondition.from_dict(wrapper['condition'])
    schema = bind_bargain_targets(option, condition, wrapper['target_binding'])
    bound = deepcopy(dict(option))
    if schema is None:
        bound.pop('target_schema', None)
    else:
        bound['target_schema'] = schema
    return bound


def validate_bargain_target_commit(program, option, targets, *, proposal=None, host=None):
    try:
        bound = bind_bargain_target_option(program, option)
    except KeyError as exc:
        raise ValueError('Malformed Bargain target contract') from exc
    if bound is None:
        return
    schema = bound.get('target_schema')
    groups = schema['groups'] if schema else ()
    if (schema != option.get('target_schema') or len(targets) != len(groups)
            or any(type(ref) is not str or not ref for ref in targets)
            or (groups and groups[-1]['different_from_groups'] and targets[0] == targets[-1])):
        raise ValueError('Bargain targets changed after declaration')

    if proposal is None and host is None:
        return  # Pure option check for callers without a live proposal.
    from ..action_proposals import thaw_json
    from ...selection.target_query import target_identity_matches_snapshot
    from ...util import stable_json

    if proposal is None or host is None:
        raise ValueError('Incomplete live Bargain target validation')
    expected = {group['id']: [ref] for group, ref in zip(groups, targets, strict=True)}
    snapshots = thaw_json(proposal.target_snapshots)
    details = thaw_json(proposal.details)
    if (tuple(targets) != proposal.targets or thaw_json(proposal.target_groups) != expected
            or 'target_schema_override' not in details
            or stable_json(details['target_schema_override']) != stable_json(schema)
            or not isinstance(snapshots, Mapping) or set(snapshots) != set(targets)):
        raise ValueError('Bargain target groups or schema changed after announcement')
    for ref, snapshot in snapshots.items():
        if (not isinstance(snapshot, Mapping) or 'stack_id' in snapshot
                or 'zone_change_counter' not in snapshot
                or not target_identity_matches_snapshot(host, ref, snapshot)):
            raise ValueError('Bargain target left its announced incarnation')
