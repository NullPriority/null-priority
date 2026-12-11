"""An exact paid activation grants an Angel a lasting static match-outcome ability."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE, StaticComponentSpec, ability_fragment_to_dict
from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from ..replacement.immutable import FrozenMap, thaw_value
from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION, GRANTED_MATCH_PROTECTION_VERSION as VERSION
from ..static_component_scope import GRANTED_STATIC_CHARACTERISTIC_CAPABILITY, GRANTED_STATIC_CHARACTERISTIC_EVENT
from .match_outcome_restrictions import (
    MATCH_OUTCOME_RESTRICTION_CAPABILITY, MATCH_OUTCOME_RESTRICTION_TEMPLATE,
    MatchOutcomeRestrictionKind, MatchOutcomeRestrictionSpec, match_outcome_restriction_runtime_dependencies,
)


CAPABILITY = "continuous.resolution.granted_angel_match_outcome"
TEMPLATE = "paid-grant-angel-match-outcome-v1"
OUTCOME_RULE_TEXT = "You can't lose the game and your opponents can't win the game."
_DEPENDENCIES = (
    CAPABILITY, GRANTED_STATIC_CHARACTERISTIC_CAPABILITY, MATCH_OUTCOME_RESTRICTION_CAPABILITY,
    "activation.source_zone_change.fixed", "counter.producer.fixed_effect", "target.revalidate_resolution",
)


def angel_target():
    from ..compiler.direct_target import direct_permanent_target_spec

    return direct_permanent_target_spec("target Angel").to_target_schema()


def enlightened_counter_effect():
    return {"op": "place_counters", "card": "$target.0", "counter": "enlightened", "amount": 1, "source": "$source"}


def protection_price_matches(ability):
    return (ability.zones == ("battlefield",) and ability.tap_source and ability.exile_source and ability.sorcery_speed
            and dict(ability.mana) == {"GENERIC": 0, "W": 3, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}
            and ability.compiled_cost and not (ability.mana_ability or ability.choices or ability.activation_conditions
                or ability.untap_source or ability.sacrifice_source or ability.discard_source or ability.life_payment
                or ability.energy_payment or ability.loyalty_delta is not None or ability.complex_symbols))


@dataclass(frozen=True, slots=True)
class GrantedMatchProtection:
    grant_key: str
    duration = ContinuousEffectDuration.ZONE_OBJECT
    capability_dependencies = _DEPENDENCIES

    def __post_init__(self):
        if type(self.grant_key) is not str or not self.grant_key.partition(":static:granted:")[2]:
            raise ValueError("The granted match restriction requires its exact static child")

    def effect(self):
        return {"op": CHARACTERISTIC_OPERATION, "schema_version": VERSION,
                "card": "$target.0", "characteristics": {"grant_key": self.grant_key}}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"grant_key"}:
            raise ValueError("The match protection grant has one closed field")
        return cls(value["grant_key"])

    def layer_operations(self):
        fragment = StaticComponentSpec(self.grant_key, 3, GRANTED_STATIC_CHARACTERISTIC_EVENT)
        return ((Layer.ABILITY, "6", (ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(fragment)),
                                     ContinuousOperation("add_rules_text", OUTCOME_RULE_TEXT))),)


def granted_match_protection_program_dependencies(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..resolution_characteristic_model import fixed_resolution_characteristic_instruction
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    marked = (CAPABILITY in program.capability_dependencies or program.provenance.get("template_id") == TEMPLATE
              or any(effect.get("op") == CHARACTERISTIC_OPERATION and effect.get("schema_version") == VERSION
                     for effect in program.effects))
    if not marked:
        return ()
    if ((program.event, program.active_zone) != ("activate", "battlefield") or len(program.effects) != 2
            or FrozenMap(program.effects[0]) != FrozenMap(enlightened_counter_effect())
            or FrozenMap(program.target_schema or {}) != FrozenMap(angel_target())
            or not program.cost_schema or program.event_condition is not None or len(program.handlers) != 1
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("The enlightened Angel requires its complete counter and lasting grant activation")
    spec, _ = fixed_resolution_characteristic_instruction(program.effects[1])
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (not isinstance(spec, GrantedMatchProtection) or not spec.grant_key.startswith(f"{program.oracle_id}:static:granted:")
            or ability.builtin_semantic_key != program.key or not protection_price_matches(ability)
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("The enlightened Angel requires its original controller cost and granted child")
    return _DEPENDENCIES


def is_closed_granted_match_protection(program):
    try:
        required = granted_match_protection_program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def validate_granted_match_protection(host, spec, source, recipient, actor):
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    child = host.semantics.get(spec.grant_key)
    if (item is None or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.context.get("currently_resolving") is not True or actor != item.controller
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_granted_match_protection(program)
            or thaw_value(program.effects[1]) != spec.effect() or item.targets != [recipient.ref]
            or recipient.phased_out or "angel" not in host._effective_type_parts(recipient)[1]
            or child is None or not host.semantic_program_is_current_trusted(child)
            or child.provenance.get("template_id") != MATCH_OUTCOME_RESTRICTION_TEMPLATE
            or child.provenance.get("granted_only") is not True
            or not match_outcome_restriction_runtime_dependencies(child)
            or MatchOutcomeRestrictionSpec.from_descriptor(child.handlers[0]).kind
                 is not MatchOutcomeRestrictionKind.CONTROLLER_CANNOT_LOSE):
        raise ValueError("The enlightened Angel requires its exact original resolving activation and static child")
