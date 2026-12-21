"""Lae'zel's Acrobatics: exile nontoken creatures you control, roll d20, delayed owner return."""

from __future__ import annotations

from collections.abc import Mapping

from ..errors import GameRuleError
from ..linked_exile_return_model import (
    ExiledObjectIdentity, LinkedExileReturnSpec, LinkedPublicSetScope,
    LINKED_RETURN_OPERATION, LINKED_EXILE_RETURN_CAPABILITY, LINKED_PUBLIC_SET_END_STEP_VERSION,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .rdup_6_common import controlled_battlefield_creatures, resolve_die_roll_receipt


CAPABILITY = "zone.exile_return.mass_self_nontoken_d20_table"
MECHANIC = "laezels-acrobatics-d20-blink"
MARKER_FIELD = "laezels_acrobatics_d20_version"
RETURN_FIELD = "laezels_acrobatics_return_version"
OUTCOME_CONTEXT = "bound_laezels_acrobatics_roll"
COHORT_CONTEXT = "bound_laezels_acrobatics_cohort"
REPLACEMENT_PHASE = "_laezels_acrobatics_replacement_phase"
ENTRY_ORDER_FIELD = "_acrobatics_entry_timestamp_orders"
ENTRY_POINTER_FIELD = "_acrobatics_entry_instruction_pointer"
ENTRY_PROTECTOR_FIELD = "_acrobatics_entry_protectors"
DELAYED_CONTEXT = "laezels_acrobatics_delayed_return"
SIDES = 20
INITIAL_EXILE_REASON = "Lae'zel's Acrobatics"
REEXILE_REASON = "Lae'zel's Acrobatics (10-20 re-exile)"
DEPENDENCIES = (
    CAPABILITY, LINKED_EXILE_RETURN_CAPABILITY,
    "permanent.exile.effect",
    "zone.composition.departure_order",
    "zone.change.destination_replacement",
    "trigger.delayed.fixed_object_action",
    "trigger.placement.apnap",
)


def effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_FIELD: 1}


def mass_roll_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(MARKER_FIELD in row for row in program.effects):
        return ()
    if ((program.event, program.active_zone) != ("resolve", "stack") or program.handlers
            or program.target_schema is not None or program.cost_schema is not None or program.event_condition is not None
            or program.trigger_limit is not None or len(program.effects) != 1
            or type(program.effects[0].get(MARKER_FIELD)) is not int or thaw_value(program.effects[0]) != effect_spec()
            or MECHANIC not in program.coverage):
        raise ValueError("The mass exile roll requires its complete untargeted spell")
    return DEPENDENCIES


def return_effect_spec(cohort):
    return {"op": LINKED_RETURN_OPERATION, "objects": [row.to_dict() for row in cohort],
            "spec": LinkedExileReturnSpec(
                timing="next_end_step", public_end_step_scope=LinkedPublicSetScope.CONTROLLED_CREATURES,
                schema_version=LINKED_PUBLIC_SET_END_STEP_VERSION,
            ).to_dict()}


def _exile_cohort(host, cards, *, actor, reason, selections=()):
    from ..linked_exile_return import linked_arrivals, require_linked_subjects
    from ..zone_transitions import ZoneTransitionOwner

    if not cards:
        return ()
    require_linked_subjects(host, cards)
    owner = ZoneTransitionOwner(host)
    if any(card.permanent_composition is not None for card in cards):
        from ..composition_ordering import resolve_ordered_exile_batch

        moved = resolve_ordered_exile_batch(owner, (card.object_id for card in cards), actor=actor,
                                            reason=reason, replacement_selections=selections)
    else:
        moved = owner.move_cards_simultaneously(
            [(card.object_id, "exile") for card in cards], reason=reason, log=True,
            replacement_selections=selections,
        )
    return linked_arrivals(moved)


def _return_cohort_to_owners(host, cohort, *, actor, reason, selections=(), aura_targets=None,
                             timestamp_orders=None, battle_protectors=None):
    from ..linked_exile_return import owner_front_return_entries
    from ..zone_transitions import ZoneTransitionOwner

    cards = [card for identity in cohort
             if identity.matches_exiled_card(card := host.state.cards.get(identity.object_id))]
    eligible, faces = owner_front_return_entries(host, cards)
    if not eligible:
        return []
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        [(card.object_id, "battlefield") for card in eligible], reason=reason, log=True,
        destination_controllers={card.object_id: card.owner for card in eligible},
        putting_players={card.object_id: actor for card in eligible}, entry_faces=faces,
        replacement_selections=selections, aura_target_refs=aura_targets, timestamp_orders=timestamp_orders,
        battle_protectors=battle_protectors,
    )
    return [card for card in moved if card.zone == "battlefield"]


def _save_cohort(item, instruction_pointer, phase, cohort, *, initial_selections=()):
    item.context[COHORT_CONTEXT] = {
        "stack_ref": item.ref, "instruction_pointer": instruction_pointer,
        "phase": phase, "objects": [identity.to_dict() for identity in cohort],
        "initial_selections": list(initial_selections),
    }


def _read_cohort(item, instruction_pointer):
    raw = item.context.get(COHORT_CONTEXT)
    if raw is None:
        return "initial_exile", (), ()
    if (not isinstance(raw, Mapping)
            or set(raw) != {"stack_ref", "instruction_pointer", "phase", "objects", "initial_selections"}
            or raw["stack_ref"] != item.ref or type(raw["instruction_pointer"]) is not int
            or raw["instruction_pointer"] != instruction_pointer
            or raw["phase"] not in ("owner_return", "reexile", "schedule")
            or not isinstance(raw["initial_selections"], (list, tuple))):
        raise GameRuleError("Lae'zel's Acrobatics cohort belongs to a different resolution")
    try:
        return raw["phase"], ExiledObjectIdentity.decode_batch(raw["objects"]), tuple(raw["initial_selections"])
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc


def acrobatics_replacement_effect(item, raw_effect, *, instruction_pointer):
    """Bind a replacement continuation to the batch that asked for it."""
    phase, _, _ = _read_cohort(item, raw_effect.get(ENTRY_POINTER_FIELD, instruction_pointer))
    if raw_effect.get(REPLACEMENT_PHASE) == phase:
        return raw_effect
    effect = {key: value for key, value in raw_effect.items() if key != "_replacement_selections"}
    if phase != "owner_return":
        effect.pop("_aura_target_refs", None)
        effect.pop(ENTRY_ORDER_FIELD, None)
        effect.pop(ENTRY_PROTECTOR_FIELD, None)
    return {**effect, REPLACEMENT_PHASE: phase}


def _phase_exile_cards(host, item, phase, cohort):
    if phase == "initial_exile":
        return controlled_battlefield_creatures(host, item.controller, include_tokens=False), INITIAL_EXILE_REASON
    if phase != "reexile":
        raise GameRuleError("Lae'zel's Acrobatics can order physical cards only during exile")
    cards = [card for identity in cohort
             if (card := host.state.cards.get(identity.object_id)) is not None
             and (card.zone, card.ref, card.logical_object_id)
             == ("battlefield", identity.ref, identity.logical_object_id)]
    return cards, REEXILE_REASON


def acrobatics_composition_effect(item, raw_effect, *, instruction_pointer):
    phase, _, _ = _read_cohort(item, instruction_pointer)
    if raw_effect.get(REPLACEMENT_PHASE) == phase:
        return {**effect_spec(), REPLACEMENT_PHASE: phase,
                "_replacement_selections": thaw_value(raw_effect["_replacement_selections"])}
    return effect_spec()


def validate_composed_exile_order(host, item, program, effect, instruction_pointer, request):
    phase, cohort, _ = _read_cohort(item, instruction_pointer)
    cards, reason = _phase_exile_cards(host, item, phase, cohort)
    dependencies = mass_roll_dependencies(program)
    if (not dependencies or not set(dependencies) <= set(program.capability_dependencies)
            or item.context.get("currently_resolving") is not True
            or item.kind not in {"spell", "spell_copy"} or item.controller != request.actor
            or thaw_value(effect) != acrobatics_composition_effect(item, effect, instruction_pointer=instruction_pointer)
            or request.reason != reason or request.batch_request.apnap_order != tuple(host.apnap_order())
            or tuple(row.card_state["object_id"] for row in request.batch_request.subjects)
            != tuple(card.object_id for card in cards)):
        raise GameRuleError("Lae'zel's Acrobatics physical ordering changed its resolving exile batch")
    request.validate_current(host.state)


def commit_composed_exile_order(host, item, effect, instruction_pointer):
    from .committed_quantity_followups import CommittedQuantityFollowup

    phase, cohort, _ = _read_cohort(item, instruction_pointer)
    cards, reason = _phase_exile_cards(host, item, phase, cohort)
    arrived = _exile_cohort(host, cards, actor=item.controller, reason=reason,
                            selections=tuple(effect.get("_replacement_selections", ())))
    next_phase = "owner_return" if phase == "initial_exile" else "schedule"
    _save_cohort(item, instruction_pointer + 1, next_phase, arrived)
    return CommittedQuantityFollowup((FrozenMap(effect_spec()),))


def _timestamp_orders(host, data):
    orders = data.pop(ENTRY_ORDER_FIELD, ())
    if (not isinstance(orders, (tuple, list)) or any(
        not isinstance(row, (tuple, list)) or len(row) != 2 or type(row[0]) is not str
        or not isinstance(row[1], (tuple, list)) or any(type(ref) is not str or not ref for ref in row[1])
        for row in orders
    )):
        raise GameRuleError("Malformed Acrobatics timestamp order")
    if getattr(host.state, "entry_timestamp_version", None) is None and not orders:
        return None
    return tuple((seat, tuple(refs)) for seat, refs in orders)


def _entry_choices(data, field):
    choices = data.pop(field, {})
    if not isinstance(choices, Mapping) or any(
        type(oid) is not str or not oid or type(ref) is not str or not ref for oid, ref in choices.items()
    ):
        raise GameRuleError("Malformed Acrobatics entry choices")
    return choices


def bind_laezels_delayed_return(host, item, raw_effect):
    data = thaw_value(raw_effect)
    data.pop(ENTRY_POINTER_FIELD, None)
    orders = _timestamp_orders(host, data)
    selections = data.pop("_replacement_selections", ())
    aura_targets = _entry_choices(data, "_aura_target_refs")
    protectors = _entry_choices(data, ENTRY_PROTECTOR_FIELD)
    try:
        cohort = ExiledObjectIdentity.decode_batch(data.get("objects"))
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    trigger = next((row for row in host.state.delayed_triggers
                    if row.ref == item.context.get("delayed_trigger_ref")), None)
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True or trigger is None or trigger.active
            or trigger.event_kind != "step.begin" or dict(trigger.condition) != {"step": "end_step"}
            or not trigger.once or data != return_effect_spec(cohort)
            or thaw_value(trigger.stack_template.get("context", {}).get("dynamic_effects")) != [data]):
        raise GameRuleError("The linked mass return lost its originating end-step trigger")
    if not (set(aura_targets) | set(protectors)) <= {identity.object_id for identity in cohort}:
        raise GameRuleError("The delayed entry choices changed their linked subjects")
    return _return_cohort_to_owners(
        host, cohort, actor=item.controller, reason=item.label,
        selections=selections, aura_targets=aura_targets, timestamp_orders=orders, battle_protectors=protectors,
    )


def bind_laezels_acrobatics(host, item, raw_effect: Mapping[str, object], *, instruction_pointer: int):
    data = thaw_value(raw_effect)
    supplied_pointer = data.pop(ENTRY_POINTER_FIELD, instruction_pointer)
    if type(supplied_pointer) is not int or not 0 <= supplied_pointer <= instruction_pointer:
        raise GameRuleError("Invalid Acrobatics entry instruction pointer")
    instruction_pointer = supplied_pointer
    orders = _timestamp_orders(host, data)
    selected_phase = data.pop(REPLACEMENT_PHASE, None)
    selections = data.pop("_replacement_selections", ())
    aura_targets = _entry_choices(data, "_aura_target_refs")
    protectors = _entry_choices(data, ENTRY_PROTECTOR_FIELD)
    if (selected_phase not in (None, "initial_exile", "owner_return", "reexile")
            or not isinstance(selections, (list, tuple)) or bool(selections) != (selected_phase is not None)):
        raise GameRuleError("Malformed Lae'zel's Acrobatics replacement selections")
    if type(data.get(MARKER_FIELD)) is not int or data != effect_spec():
        raise GameRuleError("Malformed Lae'zel's Acrobatics instruction")
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise GameRuleError("Lae'zel's Acrobatics requires its resolving spell")
    controller = item.controller
    if controller not in host.active_seats:
        return None
    phase, cohort, initial_selections = _read_cohort(item, instruction_pointer)
    chosen = set(aura_targets) | set(protectors)
    if chosen and (phase != "owner_return" or not chosen <= {identity.object_id for identity in cohort}):
        raise GameRuleError("Lae'zel's Acrobatics entry choices belong to a different batch")
    if selected_phase is not None and selected_phase != phase:
        # A die-choice branch can carry the selections from the initial exile
        # instruction. Those answers have already been committed.
        if (selected_phase, phase, tuple(selections)) != ("initial_exile", "owner_return", initial_selections):
            raise GameRuleError("Lae'zel's Acrobatics replacement belongs to a different batch")
        selected_phase, selections = None, ()
    if phase == "initial_exile":
        cohort = _exile_cohort(
            host, controlled_battlefield_creatures(host, controller, include_tokens=False),
            actor=controller, reason=INITIAL_EXILE_REASON, selections=selections if selected_phase == phase else (),
        )
        _save_cohort(item, instruction_pointer, "owner_return", cohort, initial_selections=selections)
        phase = "owner_return"
    # Step 2: roll a d20 (records deterministic receipt on item.context).
    if phase == "schedule":
        return _schedule_delayed_return(host, item, cohort)
    roll = resolve_die_roll_receipt(
        host,
        item,
        instruction_pointer=instruction_pointer,
        outcome_context=OUTCOME_CONTEXT,
        sides=SIDES,
        error_message="Lae'zel's Acrobatics roll receipt is stale or malformed",
    )
    # Step 3: on 10-20, return those cards under owners' control, then exile them again.
    if not 1 <= roll <= SIDES:
        item.context.pop(COHORT_CONTEXT, None)
        return None
    if 10 <= roll <= 20:
        if phase == "owner_return":
            returned = _return_cohort_to_owners(
                host, cohort, actor=controller, reason="Lae'zel's Acrobatics (10-20 return)",
                selections=selections if selected_phase == phase else (),
                aura_targets=aura_targets, timestamp_orders=orders, battle_protectors=protectors,
            )
            cohort = tuple(ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)
                           for card in returned)
            _save_cohort(item, instruction_pointer, "reexile", cohort)
            phase = "reexile"
        returned, reason = _phase_exile_cards(host, item, phase, cohort)
        cohort = _exile_cohort(
            host, returned, actor=controller, reason=reason,
            selections=selections if selected_phase == phase else (),
        )
    return _schedule_delayed_return(host, item, cohort)


def _schedule_delayed_return(host, item, cohort):
    # Step 4: schedule delayed return at beginning of next end step (CR 603.7).
    from ..trigger_processing import DelayedTriggerOrigin, schedule_delayed_trigger

    origin = DelayedTriggerOrigin.resolving(item, spell=host.state.cards.get(item.card_object_id))
    schedule_delayed_trigger(
        host,
        controller=item.controller,
        label="Return exiled cards (Lae'zel's Acrobatics)",
        event_kind="step.begin",
        condition={"step": "end_step"},
        referred_object_ids=tuple(row.object_id for row in cohort),
        stack_template={"context": {DELAYED_CONTEXT: True, "dynamic_effects": [return_effect_spec(cohort)]}},
        once=True,
        origin=origin,
    )
    item.context.pop(COHORT_CONTEXT, None)
    return None


def apply_laezels_acrobatics_return(host, effect: Mapping[str, object], *, actor: str, reason: str) -> list[str]:
    """Read pre-linked replay payloads and the current linked return descriptor."""
    data = thaw_value(effect)
    if data.get("op") == LINKED_RETURN_OPERATION:
        try:
            cohort = ExiledObjectIdentity.decode_batch(data.get("objects"))
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        if data != return_effect_spec(cohort):
            raise GameRuleError("The delayed return changed its timing or controller")
    else:
        if (data.get("op") != "move_if_in_zone" or type(data.get(RETURN_FIELD)) is not int
                or data.get(RETURN_FIELD) != 1 or not isinstance(data.get("cohort"), list)):
            raise GameRuleError("Malformed delayed mass return")
        cohort = []
        for entry in data["cohort"]:
            if not isinstance(entry, list) or len(entry) != 2 or any(type(v) is not str or not v for v in entry):
                raise GameRuleError("Malformed delayed exile identity")
            card = host.state.cards.get(entry[0])
            if card is not None:
                cohort.append(ExiledObjectIdentity(entry[0], card.ref, entry[1]))
    return [card.ref for card in _return_cohort_to_owners(host, cohort, actor=actor, reason=reason)]
