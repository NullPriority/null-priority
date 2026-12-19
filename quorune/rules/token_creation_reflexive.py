"""Authorize token creation and an independently owned reflexive continuation."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..compiler.optional_effect_templates import (
    FIXED_OPTIONAL_EFFECT_CAPABILITY, FIXED_OPTIONAL_EFFECT_MECHANIC, OPTIONAL_EFFECT_OPERATION,
)
from ..errors import GameRuleError
from ..fixed_token_production import (
    fixed_token_effect_shape_is_closed, fixed_token_player_target_schema, treasure_token_effect,
)
from ..reflexive_trigger_model import (
    BOUND_REFLEXIVE_PROGRAM_VERSION, REFLEXIVE_PAYMENT_CAPABILITY, TOKEN_CREATION_REFLEXIVE_FIELD,
    REFLEXIVE_PAYMENT_MECHANIC, ReflexiveTriggerProgram,
)
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.context import semantic_source_context
from .effect_shape_walkers import contains_nested_key
from .reflexive_payment_shapes import reflexive_program_capabilities
from .token_creation_capability_shapes import fixed_token_creation_node_capabilities


REFLEXIVE_OTHER_COLOR_FIELD = "reflexive_other_permanent_color"


def token_reflexive_other_color(effect):
    if REFLEXIVE_OTHER_COLOR_FIELD not in effect:
        return None
    color = effect[REFLEXIVE_OTHER_COLOR_FIELD]
    if type(color) is not str or color not in {"W", "U", "B", "R", "G"}:
        raise ValueError("A reflexive color condition requires one fixed color")
    return color


UPKEEP_TREASURE_REFLEXIVE_CAPABILITY = "trigger.reflexive.optional_upkeep_treasure"
_UPKEEP_TREASURE_CONDITION = FrozenMap({"all": [
    {"field": "player", "op": "eq", "value": "$source.controller"},
    {"field": "step", "op": "eq", "value": "upkeep"},
]})


def _is_tapped_opponent_treasure(creation, child):
    tapped = treasure_token_effect(1)
    del tapped["controller"]
    tapped.update(target="$target.0", tapped=True)
    return (
        FrozenMap(creation) == FrozenMap(treasure_token_effect(1))
        and child.effects == (FrozenMap(tapped),)
        and child.target_schema == FrozenMap(fixed_token_player_target_schema("opponent"))
        and type(child.target_schema["count"]) is int
        and type(child.effects[0]["quantity"]) is int
        and child.effects[0]["tapped"] is True
        and set(child.mechanic_ids) == {"cr-111-tokens", "cr-115-targets"}
    )


def optional_treasure_reflexive_parts(wrapper):
    """Read the closed wrapper without treating the child's targets as parent targets."""
    if (not isinstance(wrapper, Mapping) or set(wrapper) != {"op", "player", "effects"}
            or wrapper.get("op") != OPTIONAL_EFFECT_OPERATION or wrapper.get("player") != "$controller"):
        return None
    effects = wrapper["effects"]
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return None
    try:
        creation, child = token_creation_reflexive_parts(effects[0])
    except (TypeError, ValueError, KeyError):
        return None
    return (effects[0], child) if _is_tapped_opponent_treasure(creation, child) else None


def token_creation_reflexive_parts(effect):
    if not isinstance(effect, Mapping) or TOKEN_CREATION_REFLEXIVE_FIELD not in effect:
        raise ValueError("Token creation requires its typed reflexive result")
    color = token_reflexive_other_color(effect)
    creation = {key: value for key, value in effect.items()
                if key not in {TOKEN_CREATION_REFLEXIVE_FIELD, REFLEXIVE_OTHER_COLOR_FIELD}}
    if not fixed_token_effect_shape_is_closed(creation):
        raise ValueError("A reflexive token result requires a fixed nontargeted token instruction")
    child = ReflexiveTriggerProgram.from_dict(effect[TOKEN_CREATION_REFLEXIVE_FIELD])
    if color is not None:
        from ..query_effect_amount_model import PublicQueryAmountSpec
        from ..characteristic_fragments import CharacteristicQuantityScope
        from ..object_predicate import ObjectQuerySpec

        damage = child.effects[0]
        amount = PublicQueryAmountSpec.from_dict(damage.get("amount"))
        if (
            len(child.effects) != 1 or damage.get("op") != "damage" or damage.get("source") != "$source"
            or amount.quantity.scope is not CharacteristicQuantityScope.CONTROLLER_ZONE
            or amount.quantity.query != ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
            or amount.coefficient != 1
        ):
            raise ValueError("An other-permanent reflexive condition requires a fixed controlled-creature damage count")
    if (child.schema_version != BOUND_REFLEXIVE_PROGRAM_VERSION or child.target_schema is None
            or len(child.effects) != 1
            or child.effects[0].get("op") not in {
                "tap", "untap", "exile_public_graveyard_targets", "modify_stats_until_end_of_turn",
            } and color is None and not _is_tapped_opponent_treasure(creation, child)):
        raise ValueError("Reflexive token creation requires one independently owned public target result")
    return creation, child


def token_creation_reflexive_node_capabilities(*, effects, target_schema, mechanic_ids):
    mechanics = set(mechanic_ids)
    if len(effects) != 1 or target_schema is not None or REFLEXIVE_PAYMENT_MECHANIC not in mechanics:
        return ()
    try:
        creation, child = token_creation_reflexive_parts(effects[0])
        primary = fixed_token_creation_node_capabilities(effects=(creation,), target_schema=None,
            mechanic_ids=mechanics - {REFLEXIVE_PAYMENT_MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE})
        result = reflexive_program_capabilities(child)
    except (KeyError, TypeError, ValueError):
        return ()
    if not primary or not result:
        return ()
    return tuple(sorted({REFLEXIVE_PAYMENT_CAPABILITY, "trigger.placement.apnap", *primary, *result}))


def token_creation_reflexive_runtime_dependencies(program):
    effects = program.effects
    coverage = set(program.coverage)
    if UPKEEP_TREASURE_REFLEXIVE_CAPABILITY in program.capability_dependencies or (
        len(effects) == 1 and effects[0].get("op") == OPTIONAL_EFFECT_OPERATION
        and contains_nested_key(effects, TOKEN_CREATION_REFLEXIVE_FIELD)
    ):
        if ((program.event, program.active_zone) != ("step.begin", "battlefield")
                or FrozenMap(program.event_condition or {}) != _UPKEEP_TREASURE_CONDITION
                or program.target_schema is not None or program.cost_schema is not None or program.handlers
                or len(effects) != 1 or not optional_treasure_reflexive_parts(effects[0])):
            raise ValueError("Optional Treasure reflexive creation requires the original controller's exact upkeep")
        required = optional_treasure_reflexive_node_capabilities(
            effects=effects, target_schema=None, mechanic_ids=coverage,
        )
        if not required:
            raise ValueError("Optional Treasure reflexive creation lost its complete creation and public target owners")
        return (*required, "trigger.placement.apnap")
    marked = REFLEXIVE_PAYMENT_MECHANIC in program.coverage and any(
        effect.get("op") == "create_token" for effect in program.effects
    )
    if not (marked or contains_nested_key(program.effects, TOKEN_CREATION_REFLEXIVE_FIELD)):
        return ()
    guarded = len(effects) == 1 and token_reflexive_other_color(effects[0]) is not None
    if guarded:
        if ((program.event, program.active_zone) != ("activate", "battlefield") or program.event_condition is not None
                or not isinstance(program.cost_schema, Mapping) or type(program.cost_schema.get("loyalty_delta")) is not int
                or program.cost_schema["loyalty_delta"] != 0):
            raise ValueError("An other-permanent reflexive condition requires its zero-loyalty activation")
    elif (program.event, program.active_zone) not in {("resolve", "stack"), ("permanent.enter.self", "battlefield")}:
        raise ValueError("Reflexive token creation requires a resolving spell or original battlefield entry trigger")
    required = token_creation_reflexive_node_capabilities(effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=program.coverage)
    if not required:
        raise ValueError("Reflexive token creation requires the complete creation and public target owners")
    creation, child = token_creation_reflexive_parts(program.effects[0])
    if _is_tapped_opponent_treasure(creation, child):
        raise ValueError("The tapped opponent Treasure requires its optional upkeep parent")
    return required


def optional_treasure_reflexive_node_capabilities(*, effects, target_schema, mechanic_ids):
    mechanics = set(mechanic_ids)
    if target_schema is not None or len(effects) != 1 or FIXED_OPTIONAL_EFFECT_MECHANIC not in mechanics:
        return ()
    parts = optional_treasure_reflexive_parts(effects[0])
    if parts is None:
        return ()
    creation, _ = parts
    required = token_creation_reflexive_node_capabilities(
        effects=(creation,), target_schema=None, mechanic_ids=mechanics - {FIXED_OPTIONAL_EFFECT_MECHANIC},
    )
    return (*required, FIXED_OPTIONAL_EFFECT_CAPABILITY, UPKEEP_TREASURE_REFLEXIVE_CAPABILITY) if required else ()


def is_closed_token_creation_reflexive_program(program) -> bool:
    try:
        required = token_creation_reflexive_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def authorize_token_creation_reflexive(host, effect, *, actor):
    """Bind the exact creating effect before the ordinary token owner mutates state."""
    raw_source = effect.get("_runtime_source")
    ref = raw_source.get("stack_ref") if isinstance(raw_source, Mapping) else None
    parent = next((item for item in host.state.stack if item.ref == ref), None)
    if (parent is None or parent.controller != actor or actor not in host.active_seats
            or parent.kind not in {"spell", "spell_copy", "triggered_ability", "activated_ability"}
            or parent.context.get("currently_resolving") is not True
            or raw_source != semantic_source_context(parent, host.state.cards).to_dict()):
        raise GameRuleError("Reflexive token creation requires the original resolving source and controller")
    program = host.semantics.get(parent.semantic_key)
    declared = {key: value for key, value in effect.items() if key not in {"_runtime_source", "_replacement_selections"}}
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or len(program.effects) != 1 or declared.get("controller") != actor):
        raise GameRuleError("Reflexive token creation requires its admitted unmodified program")
    declared["controller"] = "$controller"
    original = program.effects[0]
    if original.get("op") == OPTIONAL_EFFECT_OPERATION:
        parts = optional_treasure_reflexive_parts(original)
        if parts is None:
            raise GameRuleError("The optional token-creation parent does not own its reflexive result")
        original, _ = parts
    if FrozenMap(declared) != FrozenMap(original):
        raise GameRuleError("Reflexive token creation differs from its admitted instruction")
    try:
        required = token_creation_reflexive_runtime_dependencies(program)
        if not required or not set(required) <= set(program.capability_dependencies):
            raise ValueError("Reflexive token creation lost a required owner")
        _, child = token_creation_reflexive_parts(declared)
        from .reflexive_triggers import resolving_reflexive_source
        resolving_reflexive_source(host, parent, child)
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    return parent, child, token_reflexive_other_color(declared)


EMPOWER_JACE_CAPABILITY = "keyword_action.empower_jace.fixed"
EMPOWER_JACE_AMOUNT_CAPABILITY = "keyword_action.empower_jace.fixed_amount"
EMPOWER_JACE_LEGACY_AMOUNT = 2
EMPOWER_JACE_MECHANIC = "fixed-empower-jace"
EMPOWER_JACE_FIELD = "empower_jace"
EMPOWER_JACE_CANDIDATES_FIELD = "_empower_jace_candidates"
_EMPOWER_JACE_SHARED = (
    "token.creation.fixed_definition", "token.creation.typed_ability_definition",
    "counter.producer.fixed_effect", "counter.placement.quantity_replacement",
    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
)
EMPOWER_JACE_DEPENDENCIES = (EMPOWER_JACE_CAPABILITY, *_EMPOWER_JACE_SHARED)


def empower_jace_token_characteristics():
    from ..fixed_token_production import TOKEN_LITERAL_NAME_VERSION_FIELD

    return {"type_line": "Token Planeswalker — Jace", "colors": ["U"], "loyalty": "0",
            TOKEN_LITERAL_NAME_VERSION_FIELD: 1}


@dataclass(frozen=True)
class EmpowerJaceInstruction:
    token: FrozenMap
    after_creation: bool
    abilities: tuple
    amount: int

    def continuation(self):
        from ..replacement.immutable import thaw_value

        return empower_jace_effect(thaw_value(self.token["ability_fragments"]), amount=self.amount,
                                   after_creation=True)


def empower_jace_dependencies(amount: int) -> tuple[str, ...]:
    # The original capability is reviewed only for the archived two-counter shape.
    if type(amount) is not int or amount < 0:
        raise ValueError("Empower Jace requires a nonnegative integer amount")
    if amount == EMPOWER_JACE_LEGACY_AMOUNT:
        return EMPOWER_JACE_DEPENDENCIES
    return (EMPOWER_JACE_AMOUNT_CAPABILITY, *_EMPOWER_JACE_SHARED)


def empower_jace_effect(fragments, *, player="$controller", source="$source", after_creation=False,
                        amount=EMPOWER_JACE_LEGACY_AMOUNT):
    empower_jace_dependencies(amount)
    version = ({"schema_version": 1} if amount == EMPOWER_JACE_LEGACY_AMOUNT
               else {"schema_version": 2, "amount": amount})
    characteristics = {**empower_jace_token_characteristics(), "ability_fragments": list(fragments)}
    return {"op": "choose_objects", "player": player, "source": source, EMPOWER_JACE_FIELD: {
        **version, "after_creation": after_creation, "characteristics": characteristics,
    }}


def _uses_empower_jace(effect):
    return isinstance(effect, Mapping) and EMPOWER_JACE_FIELD in effect


def empower_jace_instruction(effect, *, player="$controller", source="$source", runtime=False) -> EmpowerJaceInstruction:
    from ..ability_fragments import GrantedActivatedAbilitySpec, canonical_ability_fragments
    from ..replacement.immutable import thaw_value

    effect = thaw_value(FrozenMap(effect))
    spec = effect.get(EMPOWER_JACE_FIELD)
    if not isinstance(spec, Mapping) or type(spec.get("schema_version")) is not int:
        raise ValueError("Empower Jace requires its exact versioned action")
    amount = EMPOWER_JACE_LEGACY_AMOUNT if spec["schema_version"] == 1 else spec.get("amount")
    after = spec.get("after_creation")
    token = spec.get("characteristics")
    if type(after) is not bool or after and not runtime or not isinstance(token, Mapping):
        raise ValueError("Empower Jace lost its defined token or live selection stage")
    raw = token.get("ability_fragments")
    if (not isinstance(raw, (tuple, list)) or len(raw) != 2
            or effect != empower_jace_effect(raw, player=player, source=source, after_creation=after, amount=amount)):
        raise ValueError("Empower Jace requires the original source and exact zero-loyalty token")
    abilities = canonical_ability_fragments(raw)
    if len(abilities) != 2 or any(not isinstance(item, GrantedActivatedAbilitySpec) for item in abilities):
        raise ValueError("Empower Jace requires both original token loyalty abilities")
    if {item.loyalty_delta for item in abilities} != {-1, -3}:
        raise ValueError("Empower Jace requires Surveil and Draw with their original loyalty prices")
    return EmpowerJaceInstruction(FrozenMap(token), after, tuple(abilities), amount)


def empower_jace_runtime_dependencies(program):
    if (EMPOWER_JACE_CAPABILITY not in program.capability_dependencies
            and EMPOWER_JACE_AMOUNT_CAPABILITY not in program.capability_dependencies
            and not contains_nested_key(program.effects, EMPOWER_JACE_FIELD)):
        return ()
    if (len(program.effects) != 1 or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.target_schema is not None or program.handlers or program.event_condition is not None
            or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("Empower Jace requires one original untargeted entry trigger")
    action = empower_jace_instruction(program.effects[0])
    if any(child.semantic_key != f"{program.oracle_id}:{child.ability_id}" for child in action.abilities):
        raise ValueError("Empower Jace token abilities must be owned by their compiled blueprint")
    return empower_jace_dependencies(action.amount)


def is_closed_empower_jace_program(program):
    try:
        required = empower_jace_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def bind_empower_jace(host, item, effect):
    if not _uses_empower_jace(effect):
        return effect
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or item.context.get("currently_resolving") is not True
            or not host.semantic_program_is_current_trusted(program) or not is_closed_empower_jace_program(program)):
        raise ValueError("Empower Jace lost its original resolving entry ability")
    player = "$controller" if effect.get("player") == "$controller" else item.controller
    source = "$source" if effect.get("source") == "$source" else host._stack_source_ref(item)
    action = empower_jace_instruction(effect, player=player, source=source, runtime=True)
    admitted = empower_jace_instruction(program.effects[0])
    if action.token != admitted.token or action.amount != admitted.amount:
        raise ValueError("Empower Jace changed its original token definition or amount")
    return effect



def validate_empower_jace_children(program, lookup):
    if not empower_jace_runtime_dependencies(program):
        return
    for fragment in empower_jace_instruction(program.effects[0]).abilities:
        child = lookup(fragment.semantic_key)
        effects = ({"op": "surveil", "player": "$controller", "count": 1},) if fragment.loyalty_delta == -1 else (
            {"op": "draw", "player": "$controller", "count": 1, "private": True},
        )
        if (child is None or child.ability_id != fragment.ability_id
                or (child.event, child.active_zone) != ("activate", "battlefield")
                or child.target_schema is not None
                or (child.cost_schema or {}).get("loyalty_delta") != fragment.loyalty_delta
                or FrozenMap({"effects": child.effects}) != FrozenMap({"effects": effects})):
            raise ValueError("Empower Jace lost a compiled intrinsic token loyalty result")


def committed_token_creation_triggers(host, child, created, *, creator):
    if not created:
        return False
    if child.effects[0].get("op") != "create_token":
        return True
    from ..characteristic_evaluation import type_parts

    tokens = (host._resolve_object(creator, ref, zones={"battlefield"}) for ref in created)
    return any(token.owner == creator
               and "treasure" in type_parts(host._copyable_characteristics(token)["type_line"])[1]
               for token in tokens)
