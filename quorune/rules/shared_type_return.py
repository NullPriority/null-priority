from ..ability_fragments import ability_fragment_to_dict
from ..continuous_effect_state import (
    ContinuousEffectDuration, ContinuousOperation, Layer, ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from ..departure_grant import ExileOnDeparture
from ..effect_contracts import REANIMATE_OPERATION
from ..errors import GameRuleError
from ..replacement_effects import ReplacementClass, ReplacementEffect, SetField
from ..zone_transitions import ZoneTransitionOwner
from .shared_return_shapes import CAPABILITY, shared_return_offer


def paid_return(actor, ref, identity):
    return {"op": REANIMATE_OPERATION, "controller": actor, "card": ref, "tapped": False,
            "paid_shared_type_identity": identity}


def granted_departures(host):
    marker = ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(ExileOnDeparture()))
    for effect in host.state.continuous_effects:
        if getattr(effect, "operations", None) != (marker,):
            continue
        for subject in effect.locked_objects:
            card = host.state.cards.get(subject.object_id)
            if (card is None or card.zone != "battlefield" or card.phased_out
                    or card.logical_object_id != subject.logical_object_id
                    or ExileOnDeparture() not in host._effective_ability_fragments(card)):
                continue
            yield ReplacementEffect(
                effect_id=effect.effect_id, source_id=card.ref, event_kind="zone.change",
                replacement_class=ReplacementClass.OTHER,
                conditions={"origin": {"eq": "battlefield"}, "destination": {"not_in": ["exile"]},
                            "logical_object_id": {"eq": subject.logical_object_id}},
                operations=(SetField("destination", "exile"),),
                label="Exile the departing permanent instead",
            )


def apply_paid_return(host, effect, *, actor, reason):
    ref = effect.get("card")
    identity = effect.get("paid_shared_type_identity")
    body = {key: value for key, value in effect.items()
            if key not in {"_runtime_source", "_replacement_selections", "reason"}}
    item = host.state.stack[-1] if host.state.stack else None
    if (type(ref) is not str or type(identity) is not str or not identity
            or body != paid_return(actor, ref, identity) or body["tapped"] is not False
            or item is None or item.kind != "triggered_ability" or item.controller != actor
            or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True or tuple(item.targets) != (ref,)
            or item.context.get("event") != "step.begin" or item.context.get("step") != "end_step"
            or item.context.get("player") != actor):
        raise GameRuleError("The shared-type return lost its original end-step target")
    source = ResolutionEffectSource.from_effect(effect)
    program = host.semantics.get(item.semantic_key)
    if (source.stack_ref != item.ref or program is None or not host.semantic_program_is_current_trusted(program)
            or CAPABILITY not in program.capability_dependencies or tuple(program.effects) != (shared_return_offer(),)):
        raise GameRuleError("The paid return requires its complete trusted offer")
    card = host._resolve_object(actor, ref, zones={"graveyard"})
    if card.owner != actor or not card.is_card_object or card.logical_object_id != identity:
        raise GameRuleError("The paid return cannot follow a changed graveyard incarnation")
    previous = card.zone_change_counter
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        [(card.object_id, "battlefield")], reason=reason, destination_controllers={card.object_id: actor},
        putting_players={card.object_id: actor},
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    entrant = next((obj for obj in moved if obj.object_id == card.object_id and obj.zone == "battlefield"
                    and obj.zone_change_counter == previous + 1), None)
    if entrant is not None:
        create_resolution_continuous_effect(
            host, source=source, targets=(entrant,), layer=Layer.ABILITY, sublayer="6",
            operations=(ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(ExileOnDeparture())),),
            duration=ContinuousEffectDuration.ZONE_OBJECT,
        )
    return entrant
