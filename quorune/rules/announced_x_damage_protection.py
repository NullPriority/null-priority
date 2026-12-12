"""Share the original announced X with both protecting rules of a spell."""

from ..native_rules import native
from ..query_effect_amount_model import CastXAmountSpec
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects
from .source_references import SourceReferenceSpec


FIELD = "announced_x_damage_counter_and_prevention_version"
CAPABILITY = "damage.result.announced_x_counter_and_prevention_protection"
TEMPLATE = "damage-announced-x-counter-and-prevention-protection-v1"
MECHANICS = ("cr-120-damage", "cr-115-targets", "declared-effect-amount")


def effects():
    return ({"op": "damage", "source": "$source", "target": "$target.0",
             "amount": CastXAmountSpec().to_dict(), FIELD: 1},)


def target_schema():
    return {"zones": ["player", "battlefield"], "categories": ["player", "permanent"],
            "predicate": "damageable", "count": 1}


def compile_result(text, source_name):
    subject = native.native_protected_announced_x_damage_source(" ".join(text.split()))
    if subject is None or not SourceReferenceSpec(source_name).matches(subject):
        return None
    return TEMPLATE, effects(), target_schema(), MECHANICS


def node_dependencies(rows, target, mechanics):
    from .damage_capability_shapes import fixed_damage_node_capabilities

    if len(rows) != 1:
        return ()
    expected = effects()[0]
    amount = rows[0].get("amount")
    if type(amount) is int and amount == 2:
        expected["amount"] = 2
    if (type(rows[0].get(FIELD)) is not int or FrozenMap(rows[0]) != FrozenMap(expected)
            or type((target or {}).get("count")) is not int or FrozenMap(target) != FrozenMap(target_schema())
            or not {"cr-120-damage", "cr-115-targets"} <= set(mechanics)):
        return ()
    projected = {key: value for key, value in rows[0].items() if key != FIELD}
    projected["amount"] = 1
    ordinary = fixed_damage_node_capabilities(effects=(projected,), target_schema=target, mechanic_ids=mechanics)
    if not ordinary:
        return ()
    return (CAPABILITY, "quantity_expression.declared_effect_amount", *ordinary)


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not any(FIELD in row for row in nested_effects((program.effects, program.handlers)))):
        return ()
    required = node_dependencies(program.effects, program.target_schema, program.coverage)
    if (not required or FrozenMap(program.effects[0]) != FrozenMap(effects()[0])
            or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.event_condition is not None
            or program.cost_schema is not None or program.handlers):
        raise ValueError("Announced X protection requires the exact original spell and damage result")
    return required


def _authorized_spell(host, item):
    if item.kind not in {"spell", "spell_copy"} or not item.semantic_key:
        return False
    program = host.semantics.get(item.semantic_key)
    if program is None or CAPABILITY not in program.capability_dependencies:
        return False
    required = program_dependencies(program)
    return (bool(required) and set(required) <= set(program.capability_dependencies)
            and host.semantic_program_is_current_trusted(program))


def protects_spell_from_counter(host, item):
    return _authorized_spell(host, item) and native.native_protected_announced_x_is_high(item.x_value)


def protects_resolving_damage(host, effect, actor):
    if FIELD not in effect:
        return False
    from ..continuous_effect_state import ResolutionEffectSource
    from ..errors import GameRuleError

    source = ResolutionEffectSource.from_effect(effect)
    item = next((candidate for candidate in host.state.stack if candidate.ref == source.stack_ref), None)
    if (item is None or not _authorized_spell(host, item) or item.controller != actor
            or item.context.get("currently_resolving") is not True or item.context.get("targets_revalidated") is not True
            or tuple(item.targets) != (effect.get("target"),) or type(effect.get(FIELD)) is not int
            or effect[FIELD] != 1 or type(effect.get("amount")) is not int or effect["amount"] != item.x_value):
        raise GameRuleError("Announced X damage protection lost its original resolving spell and quantity")
    return native.native_protected_announced_x_is_high(item.x_value)
