"""Return an enchanted creature's physical cards and later reattach its original Aura."""

from collections.abc import Mapping

from ..attachment_source_return_model import AttachmentDepartureSource, SOURCE_FIELD
from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from .death_battlefield_return import DEATH_BATTLEFIELD_ARRIVALS, decode_death_battlefield_arrivals
from .effect_shape_walkers import contains_nested_key

CAPABILITY = "zone.return.attached_death_reanimate_and_reattach"
MECHANIC = "attached-death-reanimate-and-reattach"
TEMPLATE = "attached-death-reanimate-and-reattach-v1"
FIELD = "attached_death_reattachment_version"
DEPS = (
    CAPABILITY, "attachment.aura.simple_object", "attachment.reference.current_or_lki",
    "trigger.delayed.fixed_object_action", "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    "zone.change.destination_replacement", "zone.composition.destination_result",
)
LABEL = "Return the original Aura attached to the returned creature"


def attached_death_condition():
    return {"field": "attachments", "op": "contains_any", "value": ["$source.ref"]}


def attached_death_return_effect():
    return {"op": "reanimate", FIELD: 1, "stage": "creature", "aura": "$context." + SOURCE_FIELD,
            "arrivals": "$context." + DEATH_BATTLEFIELD_ARRIVALS}


def attached_death_node_dependencies(effects, target_schema):
    if target_schema is None and thaw_value(effects) == [attached_death_return_effect()]:
        return DEPS
    return ()


def attached_death_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..card_programs.admission import program_has_declared_complete_source_admission

    if not contains_nested_key((program.effects, program.handlers, program.cost_schema), FIELD):
        return ()
    required = attached_death_node_dependencies(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("creature.dies", "battlefield")
            or program.event_condition != attached_death_condition()
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or not program_has_declared_complete_source_admission(program)):
        raise ValueError("Aura reattachment requires the complete original enchanted-death program")
    return required


def _bound_aura_return(effect):
    if (not isinstance(effect, Mapping) or effect.get("op") != "reanimate"
            or type(effect.get(FIELD)) is not int or effect[FIELD] != 1
            or not isinstance(effect.get("_replacement_selections", ()), (tuple, list))):
        raise ValueError("Aura reattachment has an invalid instruction")
    source = AttachmentDepartureSource.from_dict(effect.get("aura"))
    return source


def _resolving_aura_return(host, effect, actor, aura):
    context = ResolutionEffectSource.from_effect(effect)
    stack = host.state.stack
    item = stack[-1] if stack and stack[-1].ref == context.stack_ref else None
    if (item is None or item.kind != "triggered_ability" or item.targets or item.controller != actor
            or item.context.get("currently_resolving") is not True or item.source_object_id != aura.object_id
            or item.context.get("source_logical_object_id") != aura.logical_object_id):
        raise ValueError("Aura reattachment requires its resolving trigger and source incarnation")
    return item


def _return_creature_cards(host, effect, item, aura, *, actor, reason):
    from ..entry_counters import capture_prospective_entry_characteristics
    from ..external_entry_state_model import PERMANENT_CARD_TYPES
    from ..zone_transitions import ZoneTransitionOwner

    context = item.context
    rows = decode_death_battlefield_arrivals(effect.get("arrivals"))
    if (set(effect) - {"op", FIELD, "stage", "aura", "arrivals", "_runtime_source",
                        "_replacement_selections", "_aura_target_refs"}
            or context.get("event") != "creature.dies" or context.get("from") != "battlefield"
            or context.get("to") != "graveyard" or aura.reference not in context.get("attachments", ())
            or context.get(SOURCE_FIELD) != effect.get("aura")
            or decode_death_battlefield_arrivals(context.get(DEATH_BATTLEFIELD_ARRIVALS)) != rows):
        raise ValueError("Aura reattachment lost its attached death and exact graveyard arrivals")
    targets = effect.get("_aura_target_refs", {})
    if not isinstance(targets, Mapping) or not set(targets) <= {row.object_id for row in rows}:
        raise ValueError("Returned Aura selection must belong to the committed death")
    cards = []
    for arrival in rows:
        card = host.state.cards.get(arrival.object_id)
        if not arrival.matches(card) or card.owner not in host.active_seats:
            continue
        _, type_line = capture_prospective_entry_characteristics(host, card=card, enter_face=None)
        if host._type_parts(type_line)[0] & PERMANENT_CARD_TYPES:
            cards.append(card)
    if not cards:
        return ()
    expected = {card.object_id: card.zone_change_counter + 1 for card in cards}
    movements = tuple((card.object_id, "battlefield") for card in cards)
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        movements, reason=reason,
        destination_controllers={card.object_id: card.owner for card in cards},
        putting_players={card.object_id: actor for card in cards},
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
        aura_target_refs={oid: ref for oid, ref in targets.items() if oid in expected},
    )
    return tuple(ContinuousObjectIdentity(card.object_id, card.logical_object_id) for card in moved
                 if card.zone == "battlefield" and card.zone_change_counter == expected.get(card.object_id))


def _delayed_template(aura, returned):
    return {"context": {"dynamic_effects": [{"op": "reanimate", FIELD: 1, "stage": "aura",
        "aura": aura.to_dict(), "returned": [identity.to_dict() for identity in returned]}]}}


def _schedule_aura(host, aura, returned, actor):
    from ..delayed_object_model import OBJECT_TIMINGS
    from ..trigger_processing import schedule_delayed_trigger

    schedule_delayed_trigger(
        host, controller=actor, label=LABEL, event_kind="step.begin",
        condition=OBJECT_TIMINGS["next_end_step"], stack_template=_delayed_template(aura, returned),
        source_object_id=aura.object_id, source_logical_object_id=aura.logical_object_id,
        referred_object_ids=tuple(identity.object_id for identity in returned), once=True,
    )


def _delayed_reattachment_candidates(host, effect, item, aura):
    from ..aura import legal_aura_target_refs
    from ..delayed_object_model import OBJECT_TIMINGS

    allowed = {"op", FIELD, "stage", "aura", "returned", "_runtime_source", "_replacement_selections", "_aura_target_ref"}
    returned = tuple(ContinuousObjectIdentity.from_dict(value) for value in effect.get("returned", ()))
    delay_ref = item.context.get("delayed_trigger_ref")
    clock = next((clock for clock in host.state.delayed_triggers if clock.ref == delay_ref), None)
    copied_from = item.context.get("copied_from_stack")
    copied = type(copied_from) is str and bool(copied_from) and copied_from != item.ref
    if (set(effect) - allowed or clock is None or clock.once is not True or clock.active
            or item.context.get("event") != "step.begin"
            or clock.event_kind != "step.begin" or clock.condition != OBJECT_TIMINGS["next_end_step"]
            or (clock.controller != item.controller and not copied) or clock.source_object_id != aura.object_id
            or tuple(clock.referred_object_ids) != tuple(identity.object_id for identity in returned)
            or clock.source_logical_object_id != aura.logical_object_id
            or clock.stack_template != _delayed_template(aura, returned)
            or item.context.get("dynamic_effects") != clock.stack_template["context"]["dynamic_effects"]):
        raise ValueError("Aura reattachment requires its original next-end-step trigger")
    card = host.state.cards.get(aura.object_id)
    if not aura.matches_first_graveyard(card):
        return None, None, ()
    spec = host._compiled_enchant_spec(card)
    legal = set(legal_aura_target_refs(host, card, spec, controller=item.controller, as_target=False)) if spec else set()
    candidates = tuple(candidate.ref for identity in returned
        if (candidate := host.state.cards.get(identity.object_id)) is not None and candidate.zone == "battlefield"
        and candidate.logical_object_id == identity.logical_object_id and candidate.ref in legal)
    return card, spec, candidates


def apply_attached_death_return(host, effect, *, actor, reason):
    from ..aura import AuraEntryChoiceRequired, AuraEntryOutcome, AuraEntryPlan
    from ..replacement.ordering import ReplacementChoiceRequired

    try:
        aura = _bound_aura_return(effect)
        item = _resolving_aura_return(host, effect, actor, aura)
        if effect.get("stage") == "creature":
            returned = _return_creature_cards(host, effect, item, aura, actor=actor, reason=reason)
            _schedule_aura(host, aura, returned, actor)
            return tuple(identity.object_id for identity in returned)
        if effect.get("stage") != "aura":
            raise ValueError("Aura reattachment has an invalid resolution stage")
        card, spec, legal = _delayed_reattachment_candidates(host, effect, item, aura)
    except (AuraEntryChoiceRequired, ReplacementChoiceRequired):
        raise
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if not legal:
        return None
    selected = effect.get("_aura_target_ref")
    if selected is None and len(legal) == 1:
        selected, = legal
    if selected is None:
        raise AuraEntryChoiceRequired(AuraEntryPlan(
            card.object_id, card.logical_object_id, card.zone, actor, spec,
            AuraEntryOutcome.REMAIN_IN_ZONE, legal_target_refs=legal,
        ))
    if selected not in legal:
        raise GameRuleError("Selected creature is outside the original legal return cohort")
    moved = host.move_card(card.object_id, "battlefield", controller=actor, putting_player=actor,
                           aura_target_ref=selected, reason=reason, semantic_events=True,
                           replacement_selections=tuple(effect.get("_replacement_selections", ())))
    return moved.ref if moved is not None and moved.zone == "battlefield" else None
