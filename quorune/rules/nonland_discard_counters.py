"""A mandatory discard can create a separate optional artifact counter target."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, freeze_value

CAPABILITY = "activated.loot.reflexive_nonland_discard_charge_counters"
OPERATION = "discard_nonland_reflexive_counters"
DEPENDENCIES = (
    CAPABILITY, "zone.draw.library_to_hand", "choice.affected_player.fixed_controller_discard",
    "zone.change.destination_replacement", "zone.discard.typed_cause", "trigger.reflexive.fixed_action_result",
    "trigger.placement.apnap", "target.revalidate_resolution", "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement", "target.permanent.characteristic_predicate",
)


def consequence():
    from ..reflexive_trigger_model import BOUND_REFLEXIVE_PROGRAM_VERSION, ReflexiveTriggerProgram

    return ReflexiveTriggerProgram(
        ({"op": "place_counters", "card": "$target.0", "source": "$source", "counter": "charge", "amount": 2},),
        {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["artifact"], "up_to": 1},
        ("cr-115-targets", "cr-122-counters"), schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION,
    )


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(
        effect.get("op") == OPERATION for effect in program.effects
    ):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    expected = (
        FrozenMap({"op": "draw", "player": "$controller", "count": 1, "private": True}),
        FrozenMap({"op": OPERATION, "player": "$controller", "schema_version": 1}),
    )
    if ((program.event, program.active_zone) != ("activate", "battlefield")
            or not program.ability_id.startswith("ability:") or program.target_schema is not None
            or program.event_condition is not None or program.trigger_limit is not None
            or len(program.handlers) != 1 or program.cost_schema is None
            or tuple(FrozenMap(e) for e in program.effects) != expected
            or type(program.effects[1]["schema_version"]) is not int or type(program.effects[0]["count"]) is not int):
        raise ValueError("A nonland discard requires the original untargeted draw and discard activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (not ability.tap_source or not ability.compiled_cost or ability.target_schema is not None
            or ability.builtin_semantic_key != program.key
            or FrozenMap(activated_ability_cost(ability)) != FrozenMap(program.cost_schema)):
        raise ValueError("The draw and discard activation lost its tap cost")
    return DEPENDENCIES


@dataclass(frozen=True, slots=True)
class NonlandDiscardIntent:
    actor: str
    stack_ref: str
    ref: str
    logical_object_id: str
    replacement_selections: tuple = ()

    def __post_init__(self):
        if any(type(value) is not str or not value for value in self.identity().values()):
            raise ValueError("Discard requires one hand card and one resolving ability")
        selections = freeze_value(self.replacement_selections, field="Discard replacements")
        if not isinstance(selections, tuple):
            raise ValueError("Discard replacements must be a sequence")
        object.__setattr__(self, "replacement_selections", selections)

    def identity(self):
        return {"actor": self.actor, "stack_ref": self.stack_ref, "ref": self.ref,
                "logical_object_id": self.logical_object_id}


def decode_intent(value):
    if not isinstance(value, Mapping) or set(value) != {"actor", "stack_ref", "ref", "logical_object_id"}:
        raise ValueError("Discard replacement lost its original hand identity")
    return NonlandDiscardIntent(**value).identity()


def execute_discard(host, intent):
    from ..discard_effect_origin import _capture_discard_origin
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind
    from .reflexive_triggers import enqueue_resolving_reflexive

    item = next((row for row in host.state.stack if row.ref == intent.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind != "activated_ability" or item.controller != intent.actor
            or item.context.get("currently_resolving") is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES) <= set(program.capability_dependencies)):
        raise GameRuleError("Discard requires its original resolving activation")
    card = host._resolve_object(intent.actor, intent.ref, zones={"hand"})
    if card.owner != intent.actor or card.logical_object_id != intent.logical_object_id or not card.is_card_object:
        raise GameRuleError("The selected hand card changed before discard")
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    ZoneTransitionOwner(host).move_card(
        card.object_id, "graveyard", reason="Draw then discard", semantic_events=True,
        transition_kind=ZoneTransitionKind.DISCARD, discard_effect_origin=_capture_discard_origin(host.state, item),
        replacement_selections=intent.replacement_selections,
    )
    current = host.state.cards.get(card.object_id)
    if ("land" in types or current is None or current.zone == "hand"
            or current.logical_object_id == intent.logical_object_id):
        return None
    return enqueue_resolving_reflexive(host, item, consequence())
