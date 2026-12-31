"""A dying source's last battlefield power sets one fixed token batch."""
from __future__ import annotations

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE, ability_fragment_to_dict
from ..creature_subtypes import canonical_creature_subtype
from ..declaration_fragments import DeclarationRestrictionTemplate
from ..fixed_token_production import fixed_creature_token_characteristics, fixed_ordinary_token_name
from ..replacement.immutable import immutable_fingerprint
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
from .effect_shape_walkers import contains_nested_key


CAPABILITY = "trigger.dies.create_x_tribble_tokens_lki_power"
TEMPLATE = "source-death-power-declaration-tokens-v1"
FIELD = "source_death_power_tokens"
POWER = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, "power")
BLOCK = DeclarationRestrictionTemplate(
    template_id="intrinsic-block-prohibition-v1", declarations=("block",), scope="self",
)
DEPENDENCIES = (
    CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "trigger.event.normalized_zone_change",
    "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "token.creation.fixed_definition", "combat.declaration.typed_components",
)


def instruction(token):
    return {**token, "quantity": POWER.to_dict(), FIELD: 1}


def payload_dependencies(value):
    """Validate both the scalar origin and the closed, copiable token recipe."""
    name = value.get("name")
    if type(name) is not str or not name.endswith(" Token"):
        raise ValueError("A death token needs its ordinary creature subtype name")
    subtype = name.removesuffix(" Token")
    if not subtype.isalpha() or not subtype.istitle() or not canonical_creature_subtype(subtype):
        raise ValueError("Invalid death token subtype")
    characteristics = fixed_creature_token_characteristics(("Creature",), subtype, ["W"], "1", "1")
    characteristics["ability_fragments"] = [ability_fragment_to_dict(BLOCK)]
    fixed = {"op": "create_token", "controller": "$controller", "name": fixed_ordinary_token_name(subtype),
             "quantity": 1, "characteristics": characteristics}
    if immutable_fingerprint(value) != immutable_fingerprint(instruction(fixed)):
        raise ValueError("Death tokens require source power and one exact blocking prohibition")
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    required = fixed_token_creation_node_capabilities(
        effects=(fixed,), target_schema=None,
        mechanic_ids={"cr-111-tokens", "fixed-token-production", "fixed-token-declaration-fragment",
                      *BLOCK.mechanics},
    )
    if set(required) != {"token.creation.fixed_definition", "combat.declaration.typed_components"}:
        raise ValueError("Death tokens lost their fixed token definition or declaration authority")
    return DEPENDENCIES


def source_death_token_capabilities(effect, target_schema, mechanic_ids):
    """Return None for unrelated effects and no authority for invalid death tokens."""
    if FIELD not in effect:
        return None
    if target_schema is not None or not {
        "cr-111-tokens", "fixed-token-declaration-fragment", "cr-509-declare-blockers-step",
    }.issubset(mechanic_ids):
        return ()
    try:
        return payload_dependencies(effect)
    except (TypeError, ValueError):
        return ()


def runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and program.provenance.get("template_id") != TEMPLATE
            and not contains_nested_key((program.effects, program.handlers, program.target_schema), FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("creature.dies.self", "battlefield")
            or program.provenance.get("template_id") != TEMPLATE or not program.ability_id.startswith("trigger:")
            or program.target_schema is not None or program.event_condition is not None
            or program.cost_schema is not None or program.trigger_limit is not None or program.handlers
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or len(program.effects) != 1 or not isinstance(program.effects[0], Mapping)):
        raise ValueError("Death tokens require the original untargeted self-death trigger")
    return payload_dependencies(program.effects[0])


def bind(host, item, raw):
    from ..scalar_effect_amounts import resolve_scalar_effect_amount

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True or item.targets
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or immutable_fingerprint(raw) != immutable_fingerprint(program.effects[0])):
        raise ValueError("Death tokens lost their trusted source or sealed quantity")
    quantity = resolve_scalar_effect_amount(host, raw["quantity"], item)
    if quantity <= 0:
        return None
    return {**{key: value for key, value in raw.items() if key != FIELD}, "quantity": quantity}
