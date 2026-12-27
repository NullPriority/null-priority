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
from .rdup_5_common import controller_upkeep_condition, is_closed_native_program, is_closed_typed_program


REFLEXIVE_OTHER_COLOR_FIELD = "reflexive_other_permanent_color"


def token_reflexive_other_color(effect):
    if REFLEXIVE_OTHER_COLOR_FIELD not in effect:
        return None
    color = effect[REFLEXIVE_OTHER_COLOR_FIELD]
    if type(color) is not str or color not in {"W", "U", "B", "R", "G"}:
        raise ValueError("A reflexive color condition requires one fixed color")
    return color


UPKEEP_TREASURE_REFLEXIVE_CAPABILITY = "trigger.reflexive.optional_upkeep_treasure"
_UPKEEP_TREASURE_CONDITION = FrozenMap(controller_upkeep_condition())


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
    return is_closed_typed_program(token_creation_reflexive_runtime_dependencies, program)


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
_EMPOWER_JACE_RESULTS = (
    "token.creation.fixed_definition", "token.creation.typed_ability_definition",
    "counter.producer.fixed_effect", "counter.placement.quantity_replacement",
)
_EMPOWER_JACE_SHARED = (
    *_EMPOWER_JACE_RESULTS,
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


DRAW_EMPOWER_MODAL_CAPABILITY = "spell.modal.fatehold_charm_draw_empower_bounce_pump"


def draw_empower_jace_capabilities(*, effects, target_schema, mechanic_ids):
    """A private draw followed by the fixed two-counter action, with no targets."""
    from .capabilities import capability_dependencies_for_node

    if target_schema is not None or len(effects) != 2:
        return ()
    draw, action = effects
    if (not isinstance(draw, Mapping) or type(draw.get("count")) is not int
            or draw.get("private") is not True
            or draw != {"op": "draw", "player": "$controller", "count": 1, "private": True}
            or not _uses_empower_jace(action)):
        return ()
    try:
        instruction = empower_jace_instruction(action)
    except (KeyError, TypeError, ValueError):
        return ()
    if instruction.amount != EMPOWER_JACE_LEGACY_AMOUNT:
        return ()
    draw_dependencies = capability_dependencies_for_node(
        effects=(draw,), target_schema=None, mechanic_ids=mechanic_ids,
    )
    if not draw_dependencies:
        return ()
    return tuple(sorted({*draw_dependencies, DRAW_EMPOWER_MODAL_CAPABILITY,
                         EMPOWER_JACE_CAPABILITY, *_EMPOWER_JACE_RESULTS,
                         "library.surveil.fixed_controller", "zone.draw.library_to_hand"}))


def _modal_empower_jace(program):
    from ..object_predicate import ObjectQuerySpec
    from ..replacement.immutable import thaw_value
    from .modal_node_capabilities import modal_schema_runtime_dependencies
    from .opponent_spell_or_permanent_return import modal_spell_or_creature_group

    schema = program.target_schema
    if (program.effects or (program.event, program.active_zone) != ("resolve", "stack")
            or program.handlers or program.event_condition is not None or program.cost_schema is not None
            or program.trigger_limit is not None or not isinstance(schema, Mapping)
            or modal_spell_or_creature_group(schema) != ("mode_2", "mode_2_target_1")
            or tuple(schema["modes"]) != ("mode_1", "mode_2", "mode_3")
            or schema["min_modes"] != 1 or schema["max_modes"] != 1):
        raise ValueError("Empower Jace requires its original three ordered spell modes")
    required = modal_schema_runtime_dependencies(schema)
    first, _, last = schema["modes"].values()
    expected = {
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "predicate": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                                     controller="$controller").to_dict(),
        "power": 1, "toughness": 2,
    }
    if (EMPOWER_JACE_CAPABILITY not in required or first["groups"] or last["groups"]
            or len(first["effects"]) != 2 or not _uses_empower_jace(first["effects"][1])
            or thaw_value(last["effects"]) != [expected]
            or type(last["effects"][0]["power"]) is not int or type(last["effects"][0]["toughness"]) is not int):
        raise ValueError("Empower Jace lost its private draw or independent controlled creature mode")
    action = empower_jace_instruction(first["effects"][1])
    from ..ability_fragments import ability_fragment_from_dict
    fragments = [ability_fragment_from_dict(row) for row in thaw_value(action.token["ability_fragments"])]
    if any(fragment.loyalty_delta != price or not fragment.ability_id.endswith(f":n2:token:{slot}")
           for slot, (fragment, price) in enumerate(zip(fragments, (-1, -3)), 1)):
        raise ValueError("Empower Jace requires its original ordered token ability slots")
    return action, required


def ordinal_empower_subject():
    from ..compiler.spell_cast_predicates import (
        FixedSpellCastController, FixedSpellCastQuality, FixedSpellCastSubject,
    )

    return FixedSpellCastSubject(
        controller=FixedSpellCastController.SOURCE,
        quality=FixedSpellCastQuality.NONCREATURE,
        qualified_spell_number=1,
    )


ORDINAL_EMPOWER_CAPABILITY = "trigger.etb_and_first_noncreature_empower_jace"


def ordinal_empower_dependencies():
    ordinal = ordinal_empower_subject().qualified_ordinal_spec
    return tuple(sorted({
        ORDINAL_EMPOWER_CAPABILITY, EMPOWER_JACE_AMOUNT_CAPABILITY,
        *_EMPOWER_JACE_RESULTS, *ordinal.capability_dependencies,
        "trigger.event.normalized_spell_cast", "trigger.placement.apnap", "trigger.effect.fixed_event",
        "library.surveil.fixed_controller", "zone.draw.library_to_hand",
    }))


def _ordinal_empower_action(program):
    from ..replacement.immutable import immutable_fingerprint

    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or program.target_schema is not None or len(program.effects) != 1
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or EMPOWER_JACE_CAPABILITY in program.capability_dependencies
            or DRAW_EMPOWER_MODAL_CAPABILITY in program.capability_dependencies
            or immutable_fingerprint(program.event_condition or {})
            != immutable_fingerprint(ordinal_empower_subject().event_condition)):
        raise ValueError("Empower requires the original first noncreature spell cast by this controller")
    action = empower_jace_instruction(program.effects[0])
    required = ordinal_empower_dependencies()
    if action.amount != 1 or program.ability_id != "trigger:front:n2":
        raise ValueError("The qualified spell trigger requires its own one-counter authority")
    expected = [(f"ability:granted:front:n2:token:{slot}", price) for slot, price in enumerate((-1, -3), 1)]
    from ..ability_fragments import ability_fragment_from_dict
    from ..replacement.immutable import thaw_value

    children = (ability_fragment_from_dict(raw) for raw in thaw_value(action.token["ability_fragments"]))
    if [(child.ability_id, child.loyalty_delta) for child in children] != expected:
        raise ValueError("The first-spell token must retain the printed loyalty slots and costs")
    return action, required


def _empower_jace_action(program):
    if program.event == "spell.cast" or ORDINAL_EMPOWER_CAPABILITY in program.capability_dependencies:
        return _ordinal_empower_action(program)
    if program.target_schema is not None:
        return _modal_empower_jace(program)
    action = empower_jace_instruction(program.effects[0])
    return action, empower_jace_dependencies(action.amount)


def empower_jace_runtime_dependencies(program):
    if (not {EMPOWER_JACE_CAPABILITY, EMPOWER_JACE_AMOUNT_CAPABILITY, DRAW_EMPOWER_MODAL_CAPABILITY,
             ORDINAL_EMPOWER_CAPABILITY}
            .intersection(program.capability_dependencies)
            and not contains_nested_key((program.effects, program.target_schema), EMPOWER_JACE_FIELD)):
        return ()
    if program.target_schema is None and program.event != "spell.cast" and (
            len(program.effects) != 1 or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.handlers or program.event_condition is not None
            or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("Empower Jace requires one original untargeted entry trigger")
    action, required = _empower_jace_action(program)
    if (program.event == "permanent.enter.self"
            and EMPOWER_JACE_AMOUNT_CAPABILITY in program.capability_dependencies):
        raise ValueError("The ordinal amount cannot authorize an entry trigger")
    if any(child.semantic_key != f"{program.oracle_id}:{child.ability_id}" for child in action.abilities):
        raise ValueError("Empower Jace token abilities must be owned by their compiled blueprint")
    return required


def is_closed_empower_jace_program(program):
    return is_closed_native_program(empower_jace_runtime_dependencies, program)


def bind_empower_jace(host, item, effect):
    if not _uses_empower_jace(effect):
        return effect
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or item.context.get("currently_resolving") is not True
            or not host.semantic_program_is_current_trusted(program) or not is_closed_empower_jace_program(program)):
        raise ValueError("Empower Jace lost its original resolving ability or spell")
    player = "$controller" if effect.get("player") == "$controller" else item.controller
    source = "$source" if effect.get("source") == "$source" else host._stack_source_ref(item)
    action = empower_jace_instruction(effect, player=player, source=source, runtime=True)
    if program.target_schema is not None and tuple(item.modes) != ("mode_1",):
        raise ValueError("Only the selected draw mode may empower Jace")
    if program.event == "spell.cast":
        from ..errors import StateInvariantError
        from ..stack_resolution import live_resolution_item
        from .spell_history_ordinals import qualified_spell_cast_number

        # A scoped resolution item may be a view. Its copy marker must agree with
        # the live trigger even after the original spell or copy parent departs.
        try:
            live = live_resolution_item(host, item.ref)
        except StateInvariantError as exc:
            raise ValueError("Empower requires one live cast trigger") from exc
        if (live.stack_id != item.stack_id or live.kind != item.kind
                or live.semantic_key != item.semantic_key or live.controller != item.controller
                or live.source_object_id != item.source_object_id
                or any(live.context.get(field) != item.context.get(field) for field in (
                    "copied_from_stack", "controller", "player", "logical_object_id", "stack",
                ))):
            raise ValueError("Empower lost the live trigger or copy identity")
        ordinal = ordinal_empower_subject().qualified_ordinal_spec.to_condition()
        context = item.context
        caster = context.get("controller")
        copied = context.get("copied_from_stack")
        if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
                or item.targets or item.modes or context.get("event") != "spell.cast"
                or caster != context.get("player")
                or ("copied_from_stack" in context and (type(copied) is not str or not copied or copied == item.ref))
                or (item.kind == "triggered_ability_copy" and not copied)
                or (not copied and item.controller != caster)
                or qualified_spell_cast_number(host.state, ordinal, context) != 1):
            raise ValueError("Empower lost the original first qualifying committed cast")
    admitted, _ = _empower_jace_action(program)
    if action.token != admitted.token or action.amount != admitted.amount:
        raise ValueError("Empower Jace changed its original token definition or amount")
    return effect



def validate_empower_jace_children(program, lookup):
    if not empower_jace_runtime_dependencies(program):
        return
    action, _ = _empower_jace_action(program)
    for fragment in action.abilities:
        child = lookup(fragment.semantic_key)
        effects = ({"op": "surveil", "player": "$controller", "count": 1},) if fragment.loyalty_delta == -1 else (
            {"op": "draw", "player": "$controller", "count": 1, "private": True},
        )
        if (child is None or child.ability_id != fragment.ability_id or child.oracle_id != program.oracle_id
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
