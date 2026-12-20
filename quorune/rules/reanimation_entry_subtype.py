from __future__ import annotations

from collections.abc import Mapping

from ..continuous_effect_state import ResolutionEffectSource
from ..creature_subtypes import canonical_creature_subtype
from ..effect_contracts import REANIMATE_OPERATION
from ..entry_results import EntryCharacteristicAddition
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..zone_transitions import ZoneTransitionOwner
from .effect_shape_walkers import nested_effects


FIELD = "reanimation_entry_subtype"
VERSION = 23
COLORED_VERSION = 25
COLOR_FIELD = "reanimation_entry_color"
CAPABILITY = "zone.reanimate.fixed_entry_subtype"
COLORED_CAPABILITY = "zone.reanimate.fixed_entry_color_and_subtype"
COLORED_MECHANIC = "reanimate-entry-black-zombie"
COLORED_TEXT = (
    "return target creature card from your graveyard to the battlefield. "
    "that creature is a black zombie in addition to its other colors and types."
)
DEPENDENCIES = (
    CAPABILITY, "zone.reanimate.fixed_target", "target.revalidate_resolution", "zone.change.destination_replacement",
    "trigger.placement.apnap",
)
TARGET = {"zones": ["graveyard"], "categories": ["card"], "types_any": ["creature"], "count": 1}
OWN_CREATURE_TARGET = {**TARGET, "owner_relation": "you"}
COLORED_DEPENDENCIES = (
    COLORED_CAPABILITY, "zone.reanimate.fixed_target", "target.revalidate_resolution",
    "zone.change.destination_replacement",
)
_UPKEEP = {"all": [
    {"field": "player", "op": "eq", "value": "$source.controller"},
    {"field": "step", "op": "eq", "value": "upkeep"},
]}
_RUNTIME_FIELDS = {"_runtime_source", "_replacement_selections", "reason"}


def entry_subtype_reanimation_effect(subtype, *, card="$target.0", controller="$controller"):
    if type(subtype) is not str or canonical_creature_subtype(subtype) != subtype:
        raise ValueError("An entering creature requires its canonical added subtype")
    return {
        "op": REANIMATE_OPERATION, "card": card, "controller": controller,
        "tapped": False, "schema_version": VERSION, FIELD: subtype,
    }


def black_zombie_reanimation_effect(*, card="$target.0", controller="$controller"):
    return {
        **entry_subtype_reanimation_effect("zombie", card=card, controller=controller),
        "schema_version": COLORED_VERSION, COLOR_FIELD: "B",
    }


def uses_colored_entry_reanimation(effect):
    return isinstance(effect, Mapping) and effect.get("op") == REANIMATE_OPERATION and (
        COLOR_FIELD in effect or effect.get("schema_version") == COLORED_VERSION
    )


def uses_entry_subtype_reanimation(effect):
    return isinstance(effect, Mapping) and effect.get("op") == REANIMATE_OPERATION and (
        FIELD in effect or effect.get("schema_version") == VERSION or uses_colored_entry_reanimation(effect)
    )


def entry_subtype_reanimation_node_capabilities(effects, target_schema):
    if len(effects) != 1 or not isinstance(effects[0], Mapping):
        return ()
    effect = effects[0]
    if uses_colored_entry_reanimation(effect):
        if (thaw_value(target_schema) == {**TARGET, "owner_relation": "any"}
                and type(target_schema.get("count")) is int and type(effect.get("schema_version")) is int
                and effect.get("tapped") is False and thaw_value(effect) == black_zombie_reanimation_effect()):
            from .reanimation_followup import QUALITY_CAPABILITY

            return (*COLORED_DEPENDENCIES, QUALITY_CAPABILITY)
        if (thaw_value(target_schema) == OWN_CREATURE_TARGET and type(effect.get("schema_version")) is int
                and effect.get("tapped") is False and thaw_value(effect) == black_zombie_reanimation_effect()):
            return COLORED_DEPENDENCIES
        return ()
    if thaw_value(target_schema) not in (TARGET, OWN_CREATURE_TARGET):
        return ()
    try:
        expected = entry_subtype_reanimation_effect(effect.get(FIELD))
    except (TypeError, ValueError):
        return ()
    if thaw_value(effect) != expected or type(effect.get("schema_version")) is not int or effect.get("tapped") is not False:
        return ()
    return DEPENDENCIES


def entry_subtype_reanimation_program_dependencies(program):
    if not any(uses_entry_subtype_reanimation(effect) for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        len(program.effects) == 1
        and isinstance(program.effects[0], Mapping)
        and program.effects[0].get("op") == "offer_optional_mana_payment"
        and program.effects[0].get("schema_version") == 4
        and not program.handlers
        and program.target_schema is None
    ):
        from .reflexive_payment_shapes import reflexive_payment_node_capabilities

        required = reflexive_payment_node_capabilities(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=program.coverage,
        )
        if required:
            return required
    required = entry_subtype_reanimation_node_capabilities(program.effects, program.target_schema)
    from .reanimation_followup import QUALITY_CAPABILITY
    if QUALITY_CAPABILITY in required:
        if program.event != "resolve" or program.handlers or program.cost_schema is not None or program.event_condition:
            raise ValueError("An unrestricted colored return requires an unconditional resolving spell")
        return required
    if required == COLORED_DEPENDENCIES:
        from .loyalty_spell_results import is_closed_loyalty_spell_result_program

        if not is_closed_loyalty_spell_result_program(program):
            raise ValueError("The colored entry requires the exact paid loyalty activation")
        return required
    if (not required or program.handlers or program.cost_schema is not None
            or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or thaw_value(program.event_condition) != _UPKEEP):
        raise ValueError("The subtype return requires a complete targeted upkeep ability")
    return required


def _require_original_source(host, effect, actor, *, colored):
    try:
        source = ResolutionEffectSource.from_effect(effect)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    item = host.state.stack[-1] if host.state.stack else None
    if (item is None or item.ref != source.stack_ref or item.controller != actor
            or item.context.get("currently_resolving") is not True or item.context.get("targets_revalidated") is not True
            or tuple(item.targets) != (effect["card"],)):
        raise GameRuleError("The subtype return lost its original resolving target")
    if colored:
        if item.kind not in {"activated_ability", "activated_ability_copy", "spell", "spell_copy"}:
            raise GameRuleError("A colored entry requires its original resolving loyalty ability")
    elif item.kind == "triggered_ability" and item.context.get("event") == "trigger.reflexive":
        dynamic = item.context.get("dynamic_effects")
        expected_dynamic = entry_subtype_reanimation_effect(effect.get(FIELD))
        parent_ref = item.context.get("reflexive_parent")
        if (type(parent_ref) is not str or not parent_ref
                or not isinstance(dynamic, (list, tuple)) or len(dynamic) != 1
                or thaw_value(dynamic[0]) != expected_dynamic):
            raise GameRuleError("A reflexive subtype return requires its original sealed consequence")
        return source
    elif (item.kind != "triggered_ability" or item.context.get("event") != "step.begin"
          or item.context.get("step") != "upkeep" or item.context.get("player") != actor):
        raise GameRuleError("An upkeep subtype return requires its original resolving trigger")
    program = host.semantics.get(item.semantic_key)
    capability = COLORED_CAPABILITY if colored else CAPABILITY
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or capability not in program.capability_dependencies or program.effects[0][FIELD] != effect[FIELD]):
        raise GameRuleError("The subtype return requires its original complete program")
    if colored:
        from .reanimation_followup import QUALITY_CAPABILITY
        if (item.kind in {"spell", "spell_copy"}) != (QUALITY_CAPABILITY in entry_subtype_reanimation_program_dependencies(program)):
            raise GameRuleError("Colored return source does not match the original target scope")
    return source


def apply_entry_subtype_reanimation(host, effect, *, actor, reason):
    colored = uses_colored_entry_reanimation(effect)
    try:
        expected = (black_zombie_reanimation_effect(card=effect.get("card"), controller=actor) if colored
                    else entry_subtype_reanimation_effect(effect.get(FIELD), card=effect.get("card"), controller=actor))
        descriptor = {key: value for key, value in effect.items() if key not in _RUNTIME_FIELDS}
        if (thaw_value(descriptor) != expected or type(effect.get("schema_version")) is not int
                or effect.get("tapped") is not False or type(effect.get("card")) is not str
                or not isinstance(effect.get("_replacement_selections", ()), (list, tuple))):
            raise ValueError("The subtype return has an invalid materialized shape")
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    source = _require_original_source(host, effect, actor, colored=colored)
    card = host._resolve_object(actor, effect["card"], zones={"graveyard"})
    types, _, _ = host._type_parts(host._effective_card_data(card)["type_line"])
    item = host.state.stack[-1]
    own_only = (
        (colored and item.kind in {"activated_ability", "activated_ability_copy"})
        or (
            not colored
            and item.context.get("event") == "trigger.reflexive"
            and (item.context.get("target_schema_override") or {}).get("owner_relation") == "you"
        )
    )
    if "creature" not in types or not card.is_card_object or (own_only and card.owner != actor):
        raise GameRuleError("The subtype return requires its current eligible creature card")
    addition = EntryCharacteristicAddition(
        source, colors=(effect[COLOR_FIELD],) if colored else (), creature_subtypes=(effect[FIELD],),
        prospective=not colored,
    )
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        [(card.object_id, "battlefield")], reason=reason, destination_controllers={card.object_id: actor},
        putting_players={card.object_id: actor}, entry_characteristic_additions={card.object_id: addition},
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    return next((entrant for entrant in moved if entrant.zone == "battlefield"), None)
