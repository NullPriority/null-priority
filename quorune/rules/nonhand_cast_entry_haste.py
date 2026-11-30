"""Grant haste to the original nontoken entry unless its controller cast it from hand."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousOperation, Layer
from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
from ..errors import GameRuleError
from ..event_counter_reference import EVENT_ENTRY_OBJECT, resolve_entry_event_counter_recipient
from ..replacement.immutable import FrozenMap
from ..source_entry_cast_information import EntryCastInformation, SOURCE_ENTRY_CAST_INFORMATION_FIELD


CAPABILITY = "resolution.event_object.non_hand_cast_entry_haste"
COVERAGE = "original-nontoken-entry-not-cast-own-hand"
TEMPLATE = "actual-entry-not-own-hand-cast-haste-v1"
CONDITION = "entrant_not_cast_by_controller_from_own_hand"
FIELD = "original_nonhand_entry_haste"
DEPS = (CAPABILITY, "trigger.condition.source_entry_cast", "trigger.event.normalized_zone_change",
        "trigger.effect.fixed_event", "trigger.placement.apnap", "resolution.event_object.fixed_result",
        "continuous.resolution.until_controller_next_turn", "activation.tap_untap_cost.haste", "combat.attack.haste")


def condition_descriptor():
    return {"field": CONDITION, "op": "eq", "value": True}


def entry_haste_condition():
    return {"all": [
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        {"field": "token", "op": "eq", "value": False},
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        condition_descriptor(),
    ]}


def entry_haste_effect():
    return {"op": "apply_source_characteristics_until_end_of_turn", "card": EVENT_ENTRY_OBJECT, FIELD: 1}


def entry_was_not_cast_from_own_hand(host, context, *, controller):
    information = EntryCastInformation.from_dict(context.get(SOURCE_ENTRY_CAST_INFORMATION_FIELD))
    if (information.source.logical_object_id != context.get("card_object_identity")
            or controller not in host.state.players
            or context.get("controller") != controller or context.get("token") is not False
            or "creature" not in context.get("types", ())):
        raise ValueError("Entry haste lost the original controlled nontoken creature occurrence")
    if information.cast is not None and (
        information.cast.caster not in host.state.players or information.cast.origin_owner not in host.state.players
    ):
        raise ValueError("Entry haste received unknown cast provenance")
    return not information.was_cast_by(controller, source=information.source, origin="hand")


def entry_haste_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    if (CAPABILITY not in program.capability_dependencies and COVERAGE not in program.coverage
            and not any(FIELD in effect for effect in program.effects)):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter", "battlefield")
            or program.target_schema is not None or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None or program.provenance.get("template_id") != TEMPLATE
            or FrozenMap(program.event_condition or {}) != FrozenMap(entry_haste_condition())
            or not {"intervening_condition", COVERAGE, CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or tuple(map(FrozenMap, program.effects)) != (FrozenMap(entry_haste_effect()),)):
        raise ValueError("Entry haste requires the exact original nontoken cast-history trigger")
    return DEPS


def recheck_original_entry_haste(host, program, context):
    if context.get("event") != "permanent.enter" or not entry_haste_program_dependencies(program):
        raise ValueError("Entry haste can only recheck its original occurrence")
    return entry_was_not_cast_from_own_hand(host, context, controller=context.get("intervening_condition_controller"))


def apply_original_entry_haste(host, effect, *, actor, reason):
    try:
        source = ResolutionEffectSource.from_effect(effect)
        item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
        program = host.semantics.get(item.semantic_key) if item is not None else None
        visible = {key: value for key, value in effect.items() if key not in {"reason", "_runtime_source"}}
        if (item is None or item.kind != "triggered_ability" or item.controller != actor or item.targets
                or source.object_id != item.source_object_id or item.context.get("currently_resolving") is not True
                or program is None or not host.semantic_program_is_current_trusted(program)
                or not recheck_original_entry_haste(host, program, item.context)
                or type(effect.get(FIELD)) is not int):
            raise ValueError("Entry haste needs its original resolving trigger and sealed receipt")
        expected = resolve_entry_event_counter_recipient(host, item)
        if FrozenMap(visible) != FrozenMap({**entry_haste_effect(), "card": expected}):
            raise ValueError("Entry haste changed the original recipient")
        if expected is None:
            return ()
        card = host._resolve_object(actor, expected, zones={"battlefield"})
        outcome = create_resolution_continuous_effect(
            host, source=source, targets=(card,), layer=Layer.ABILITY, sublayer="6",
            operations=(ContinuousOperation("add_ability", "Haste"),),
            expires_on_next_turn_of=actor,
        )
        if outcome is None:
            raise ValueError("Entry haste requires the existing continuous-effect journal")
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(actor, "permanent.characteristics", f"{card.ref} gained haste until {actor}'s next turn.",
              {"objects": [card.ref], "reason": reason}, changed_objects=[card.object_id], importance=1)
    return (card.ref,)
