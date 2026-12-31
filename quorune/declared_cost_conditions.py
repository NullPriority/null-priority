"""Linked declaration predicates for ordinary conditional resolution branches."""
from collections.abc import Mapping
from dataclasses import dataclass
from .declared_cast_cost_model import DeclaredCastCostFacts, DeclaredCastCostKind, DeclaredCastCostChoice


@dataclass(frozen=True, slots=True)
class DeclaredCastCostCondition:
    cost_kind: DeclaredCastCostKind
    instance_id: str

    def __post_init__(self):
        DeclaredCastCostChoice(self.cost_kind, self.instance_id, False)

    def to_dict(self):
        return {'schema_version': 1, 'kind': 'declared_cast_cost', 'cost_kind': self.cost_kind.value, 'instance_id': self.instance_id}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {'schema_version', 'kind', 'cost_kind', 'instance_id'}:
            raise ValueError('Linked declaration condition has a closed schema')
        if type(value['schema_version']) is not int or value['schema_version'] != 1 or value['kind'] != 'declared_cast_cost':
            raise ValueError('Linked declaration condition version is unsupported')
        return cls(DeclaredCastCostKind(value['cost_kind']), value['instance_id'])

    def matches(self, value):
        return DeclaredCastCostFacts.from_dict(value).chosen(self.cost_kind, self.instance_id)


# Independent registry review is required before these programs can be admitted.
BARGAIN_TARGET_CAPABILITY = 'casting.additional_cost.bargain_conditional_target'


def bargain_target_schema(binding, chosen):
    """Only the printed prefix survives a decline. Validate both roles first."""
    from .kicked_target_model import bound_kicked_target_schema
    from .targets import target_plan

    if type(chosen) is not bool:
        raise ValueError('Bargain target roles require a sealed declaration')
    schema = bound_kicked_target_schema(binding, True)
    target_plan(schema)
    if not chosen:
        schema['groups'].pop()
    return schema if schema['groups'] else None


def _targeted_bargain_result(effect, condition):
    from .bargain_model import BARGAIN_INSTANCE
    from .kicked_target_model import target_roles
    from .resolution_conditions import cast_fact_result_is_fixed

    binding = effect['target_binding']
    bargain_target_schema(binding, True)
    if condition.instance_id != BARGAIN_INSTANCE or condition.cost_kind != DeclaredCastCostKind.BARGAIN:
        raise ValueError('Conditional targets require the printed Bargain instance')
    if any(group['schema'].get('types_any') not in (['creature'], ('creature',))
           for group in binding['groups']):
        raise ValueError('Only fixed creature targets are supported')
    for field in ('mechanic_ids', 'prefix_mechanic_ids'):
        ids = effect[field]
        if (not isinstance(ids, (list, tuple)) or any(type(v) is not str or not v for v in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError('Malformed Bargain result mechanics')
    children = effect['effects']
    if (not isinstance(children, (list, tuple)) or len(children) != 1
            or not isinstance(children[0], Mapping) or children[0].get('op') != 'modify_stats_until_end_of_turn'
            or set(children[0]) != {'op', 'power', 'toughness', 'card'}
            or any(type(children[0][field]) is not int for field in ('power', 'toughness'))
            or not effect['mechanic_ids']
            or not cast_fact_result_is_fixed(children, effect['mechanic_ids'])
            or effect['otherwise_effects'] not in ([], ()) or effect['otherwise_mechanic_ids'] not in ([], ())):
        raise ValueError('Expected one fixed additional creature result and no fallback')
    card = children[0]['card']
    if effect['cast_fact'] == '$context.declared_cast_costs':
        position = len(binding['groups']) - 1
        if card != f'$target.{position}' or target_roles(children) != {card} or effect['player'] != '$controller':
            raise ValueError('Bargain result refers to a different target')
    else:
        chosen = condition.matches(effect['cast_fact'])
        if effect['player'].startswith('$') or (card is not None and
                (not chosen or type(card) is not str or not card or card.startswith('$'))):
            raise ValueError('Bargain target and declaration disagree')
    return condition, tuple(children)


def bargain_announced_damage(effect):
    """Validate the two symbolic amounts or their bound, single-source results."""
    from .bargain_model import BARGAIN_INSTANCE
    from .query_effect_amount_model import CastXAmountSpec
    from .resolution_conditions import _announced_replacement_damage_amount

    if effect.get("condition") != DeclaredCastCostCondition(DeclaredCastCostKind.BARGAIN, BARGAIN_INSTANCE).to_dict():
        return False
    values = []
    for prefix in ("otherwise_", ""):
        children = effect[prefix + "effects"]
        mechanics = effect[prefix + "mechanic_ids"]
        if (not isinstance(children, (list, tuple)) or len(children) != 1 or not isinstance(children[0], Mapping)
                or not isinstance(mechanics, (list, tuple)) or len(mechanics) != 3
                or any(type(key) is not str for key in mechanics)
                or set(mechanics) != {"declared-effect-amount", "cr-120-damage", "cr-115-targets"}):
            return False
        values.append(children[0])
    normal, doubled = values
    if effect["cast_fact"] == "$context.declared_cast_costs":
        for child, expected in zip(values, (CastXAmountSpec(), CastXAmountSpec(coefficient=2, schema_version=2))):
            if (set(child) != {"op", "source", "target", "amount"} or child["op"] != "damage"
                    or child["source"] != "$source" or child["target"] != "$target.0"
                    or not isinstance(child["amount"], Mapping)
                    or CastXAmountSpec.from_dict(child["amount"]) != expected):
                return False
        return True
    x = _announced_replacement_damage_amount([normal], effect["otherwise_mechanic_ids"])
    return (type(x) is int and type(doubled.get("amount")) is int
            and doubled == {**normal, "amount": 2 * x})


def validate_declared_cost_instruction(effect):
    from .resolution_conditions import RESOLUTION_CONDITION_OPERATION, cast_fact_result_is_fixed
    fields = {'op', 'schema_version', 'player', 'condition', 'cast_fact', 'effects', 'mechanic_ids', 'otherwise_effects', 'otherwise_mechanic_ids'}
    targeted = isinstance(effect, Mapping) and 'target_binding' in effect
    if targeted:
        fields |= {'target_binding', 'prefix_mechanic_ids'}
    if (not isinstance(effect, Mapping) or set(effect) != fields or effect['op'] != RESOLUTION_CONDITION_OPERATION
            or type(effect['schema_version']) is not int or effect['schema_version'] != 12
            or type(effect['player']) is not str or not effect['player']):
        raise ValueError('Declared-cost resolution has a closed schema')
    condition = DeclaredCastCostCondition.from_dict(effect['condition'])
    fact = effect['cast_fact']
    if isinstance(fact, Mapping):
        # A well-formed packet for another instance is not a decline.
        condition.matches(fact)
    elif fact != '$context.declared_cast_costs':
        raise ValueError('Declared-cost resolution lost its sealed facts')
    if targeted:
        return _targeted_bargain_result(effect, condition)
    if bargain_announced_damage(effect):
        return condition, tuple(effect['effects'])
    for values, ids in ((effect['effects'], effect['mechanic_ids']), (effect['otherwise_effects'], effect['otherwise_mechanic_ids'])):
        if (not isinstance(values, (list, tuple)) or not 1 <= len(values) <= 8 or not isinstance(ids, (list, tuple)) or not ids
                or any(not isinstance(v, Mapping) or v.get('op') == RESOLUTION_CONDITION_OPERATION for v in values)
                or any(type(v) is not str or not v for v in ids) or len(set(ids)) != len(ids)
                or not cast_fact_result_is_fixed(values, ids, allow_targeted_damage_source=True)):
            raise ValueError('Declared-cost branches require bounded independently represented fixed results')
    return condition, tuple(effect['effects'])
