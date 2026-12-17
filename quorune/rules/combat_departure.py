"""End-step departures linked to one spell's actual battlefield objects."""

from dataclasses import dataclass

from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..target_cardinality import AnnouncedTargetCardinality, ANNOUNCED_TARGET_SET_CAPABILITY
from ..util import stable_json
from .reanimation_followup import (
    BattlefieldEntryFollowup, DelayedReanimationSacrifice, _commit_reanimation_entry_modifiers,
    _validate_subject, battlefield_entry_followup_capabilities, commit_battlefield_entry_followup,
    current_linked_subject,
)

FIELD = "combat_departure_v1"
DUE = "due_combat_departure_v1"
CONTROL = "control_toughness"
RETURN = "return_and_hand"
COHORT = "return_x"
HAND = "current_controller"
BOUNCE = BattlefieldEntryFollowup("zone_object", "bounce", "next")
TEMP = BattlefieldEntryFollowup("until_end_of_turn", "sacrifice", "next")
PRIVATE = BattlefieldEntryFollowup("zone_object", "sacrifice", "next")
FIRST = "untap target creature you don't control and gain control of it."
GRAVE = "return target creature card from your graveyard to the battlefield."
OPTION = "you may put a creature card from your hand onto the battlefield."
BODIES = {
    FIRST + " it gains haste until end of turn. at the beginning of the next end step, sacrifice it. "
    "if you do, you gain life equal to its toughness.": CONTROL,
    GRAVE + " that creature gains haste. return it to your hand at the beginning of the next end step. "
    + OPTION + " that creature gains haste. its controller sacrifices it at the beginning of the next end step.": RETURN,
    "return x target creature cards from your graveyard to the battlefield. "
    "sacrifice those creatures at the beginning of the next end step.": COHORT,
}


@dataclass(frozen=True)
class CombatDeparture:
    mode: str

    def compiled(self):
        from ..compiler.fixed_control_templates import fixed_control_effect_template
        from ..compiler.hand_entry_templates import fixed_private_hand_entry_effect_template
        from ..compiler.reanimation_templates import fixed_target_reanimation_effect_template

        marker = {"op": "reanimate", FIELD: self.mode}
        if self.mode == CONTROL:
            _, prefix, schema, mechanics = fixed_control_effect_template(FIRST).compiled()
            effects = (*prefix, marker)
        else:
            _, _, schema, mechanics = fixed_target_reanimation_effect_template(GRAVE).compiled()
            if self.mode == COHORT:
                schema.pop("count")
                schema["count_parameter"] = AnnouncedTargetCardinality().to_dict()
                effects = (marker,)
            elif self.mode == RETURN:
                entry = fixed_private_hand_entry_effect_template(OPTION)
                effects = (marker, {**entry.effects[0], "schema_version": 2, "followup": PRIVATE.to_dict()})
                mechanics = (*mechanics, *entry.mechanics)
            else:
                raise ValueError("Unknown combat departure")
        return "combat-departure-" + self.mode + "-v1", effects, schema, mechanics


def template(text):
    mode = BODIES.get(" ".join(text.casefold().replace("’", "'").split()))
    return CombatDeparture(mode) if mode else None


def node_capabilities(*, effects, target_schema, mechanic_ids):
    from .public_zone_move_capability_shapes import fixed_private_hand_entry_node_capabilities

    modes = [e[FIELD] for e in effects if FIELD in e]
    if len(modes) != 1 or modes[0] not in (CONTROL, RETURN, COHORT):
        return ()
    mode = modes[0]
    _, expected, schema, mechanics = CombatDeparture(mode).compiled()
    if stable_json(thaw_value((effects, target_schema))) != stable_json((expected, schema)):
        return ()
    base = ("target.revalidate_resolution",)
    if mode == CONTROL:
        return (*base, "continuous.control.fixed_resolution", "permanent.tap_state.fixed_set",
                "life.change.effect", *battlefield_entry_followup_capabilities(TEMP))
    base += ("zone.reanimate.fixed_target",)
    if mode == COHORT:
        return (*base, ANNOUNCED_TARGET_SET_CAPABILITY,
                *battlefield_entry_followup_capabilities(DelayedReanimationSacrifice()))
    hand = fixed_private_hand_entry_node_capabilities(
        effects=expected[1:], target_schema=None, mechanic_ids=mechanics)
    return (*base, "zone.reanimate.fixed_haste_and_departure", *hand, *battlefield_entry_followup_capabilities(BOUNCE)) if hand else ()


def dependencies(program):
    from .effect_shape_walkers import nested_effects

    if not any(FIELD in e or DUE in e for e in nested_effects((program.effects, program.handlers))):
        return ()
    required = node_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=())
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.handlers
            or program.cost_schema is not None or program.event_condition is not None):
        raise ValueError("Combat departure requires the entire targeted spell")
    return required


def _schedule(host, actor, source, mode, cards):
    from ..trigger_processing import schedule_delayed_trigger

    objects = [{"object_id": c.object_id, "ref": c.ref, "zone_change_counter": c.zone_change_counter}
               for c in cards]
    result = {"op": "reanimate", DUE: mode, "subjects": objects}
    label = "Delayed sacrifice"
    schedule_delayed_trigger(host, controller=actor, label=label, event_kind="step.begin",
        condition={"phase": "ending", "step": "end_step"},
        stack_template={"label": label, "context": {"dynamic_effects": [result]}},
        source_object_id=source.object_id, source_logical_object_id=source.logical_object_id, once=True)


def commit_hand(host, moved, previous, actor, source, followup):
    if followup != PRIVATE:
        return False
    item = next((i for i in host.state.stack if i.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item and item.semantic_key else None
    if not program or not program.effects or program.effects[0].get(FIELD) != RETURN:
        return False
    if not dependencies(program) or item.controller != actor or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("Hand continuation lost its originating spell")
    if moved and moved.zone == "battlefield" and moved.zone_change_counter == previous + 1 and not moved.phased_out:
        _commit_reanimation_entry_modifiers(host, moved, source, PRIVATE)
        _schedule(host, actor, source, HAND, (moved,))
    return True


def _due(host, item, payload, actor, reason, selections):
    from ..composition_ordering import resolve_ordered_sacrifice_batch
    from ..zone_transitions import ZoneTransitionOwner
    from .committed_quantity_followups import CommittedQuantityFollowup, quantity_followup_from_count
    from .reanimation_toughness_life import _GAIN_PER_POINT

    mode = payload[DUE]
    subjects = payload.get("subjects")
    if (item.kind != "triggered_ability" or mode not in (CONTROL, HAND, COHORT)
            or not isinstance(subjects, (list, tuple)) or (mode != COHORT and len(subjects) != 1)
            or stable_json(thaw_value(item.context.get("dynamic_effects"))) != stable_json([payload])):
        raise GameRuleError("Delayed sacrifice lost its scheduled subjects")
    ids = []
    for subject in subjects:
        _validate_subject(subject)
        card = current_linked_subject(host, subject, zone="battlefield")
        if card and (mode == HAND or card.controller == actor):
            ids.append(card.object_id)
    if len(ids) != len(set(ids)):
        raise GameRuleError("Duplicate delayed sacrifice")
    if not ids:
        return CommittedQuantityFollowup(())
    toughness = max(0, host._numeric_stat(ids[0], "toughness")) if mode == CONTROL else 0
    moved = resolve_ordered_sacrifice_batch(ZoneTransitionOwner(host), tuple(ids), actor=actor,
        reason=reason, replacement_selections=selections)
    if moved and toughness:
        return quantity_followup_from_count(_GAIN_PER_POINT, toughness)
    return CommittedQuantityFollowup(())


def apply(host, effect, *, actor, reason):
    from ..selection.target_query import target_identity_matches_snapshot

    source = ResolutionEffectSource.from_effect(effect)
    item = host.state.stack[-1] if host.state.stack else None
    if not item or item.ref != source.stack_ref or item.controller != actor:
        raise GameRuleError("Combat departure lost its stack frame")
    selections = tuple(effect.get("_replacement_selections", ()))
    payload = {k: thaw_value(v) for k, v in effect.items()
               if k not in ("reason", "_runtime_source", "_replacement_selections")}
    if DUE in payload:
        return _due(host, item, payload, actor, reason, selections)
    mode = payload[FIELD]
    program = host.semantics.get(item.semantic_key)
    if (not program or not host.semantic_program_is_current_trusted(program) or not dependencies(program)
            or payload not in thaw_value(program.effects) or item.kind not in ("spell", "spell_copy")
            or item.context.get("targets_revalidated") is not True
            or len(item.targets) != (item.x_value if mode == COHORT else 1)):
        raise GameRuleError("Missing lawful combat departure targets")
    cards = []
    for ref in item.targets:
        if ref is None:
            continue
        snapshot = item.context.get("target_snapshots", {}).get(ref, {})
        if not target_identity_matches_snapshot(host, ref, snapshot):
            continue
        card = host.state.cards[snapshot["object_id"]]
        if mode != CONTROL and (card.owner != actor or card.zone != "graveyard"):
            raise GameRuleError("Combat return lost its owned graveyard target")
        cards.append(card)
    if mode == CONTROL:
        for card in cards:
            _commit_reanimation_entry_modifiers(host, card, source, TEMP)
        if cards:
            _schedule(host, actor, source, mode, cards)
        return
    before = {c.object_id: c.zone_change_counter for c in cards}
    if mode == RETURN:
        if not cards:
            raise GameRuleError("Hand continuation requires a legal graveyard target")
        oid = cards[0].object_id
        moved = host.move_card(oid, "battlefield", controller=actor, putting_player=actor, tapped=False,
            reason=reason, semantic_events=True, replacement_selections=selections)
        commit_battlefield_entry_followup(host, moved, previous_zone_counter=before[oid],
            actor=actor, source=source, followup=BOUNCE)
        return
    controllers = dict.fromkeys(before, actor)
    if before:
        host._move_cards_simultaneously(tuple((oid, "battlefield") for oid in before), reason=reason,
            destination_controllers=controllers, putting_players=controllers, tapped=False,
            replacement_selections=selections)
    arrivals = [host.state.cards[oid] for oid in before if oid in host.state.cards]
    _schedule(host, actor, source, mode, [c for c in arrivals if c.zone == "battlefield"
        and c.zone_change_counter == before[c.object_id] + 1 and not c.phased_out])
