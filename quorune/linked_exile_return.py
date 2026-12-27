from __future__ import annotations

"""Linked lifecycle coordination over canonical zone, entry and trigger owners."""

from typing import Any, Mapping, Protocol, Sequence

from .affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation, select_affected_permanents
from .continuous_effects import ContinuousOperation, Layer
from .continuous_effect_state import (
    ContinuousEffectStateError, create_resolution_continuous_effect,
    matching_battlefield_objects, resolution_effect_source,
)
from .carddb_characteristics import public_object_rules_names
from .entry_counter_model import EffectEntryCounter
from .characteristic_evaluation import type_parts
from .entry_results import plan_entry_face
from .permanent_transform import _physical_record
from .errors import GameRuleError
from .rules.linked_loyalty_exile_model import LINKED_LOYALTY_EXILE_FIELD
from .linked_exile_return_model import (
    CONTROLLER_LIBRARY_TOP_HAND_BINDING, CONTROLLER_LIBRARY_TOP_HAND_VERSION,
    EXILED_TARGET_SEARCH_BINDING, ExiledObjectIdentity, LinkedExileReturnSpec, LINKED_ABILITY_TIMING, LINKED_RETURN_OPERATION,
    LINKED_TYPE_ENTRY_COUNTERS_VERSION, LINKED_TYPE_ENTRY_COUNTER_VERSIONS,
    LINKED_RETURN_SUBTYPE_COUNTER_PHASE, OWNER_NEXT_END_STEP_TIMING, OWNER_NEXT_END_STEP_VERSION,
    LinkedPublicSetScope, SameNameConditionalExileScope, SelectedConditionalExileScope, validate_linked_instruction,
)
from .object_predicate import ObjectQuerySpec
from .trigger_processing import schedule_delayed_trigger
from .zone_transitions import ZoneTransitionOwner


class LinkedExileReturnHost(Protocol):
    state: Any
    active_seats: Sequence[str]
    semantics: Any

    def card_record(self, card: Any) -> Any: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _resolve_object(
        self, actor: str, ref: str, *, zones: set[str]
    ) -> Any: ...


def _spec(effect: Mapping[str, Any]) -> LinkedExileReturnSpec:
    try:
        return LinkedExileReturnSpec.from_dict(effect.get("spec"))
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc


def _source_item(host: LinkedExileReturnHost, effect: Mapping[str, Any]) -> Any:
    source = effect.get("_runtime_source")
    if not isinstance(source, Mapping) or type(source.get("stack_ref")) is not str:
        raise GameRuleError("Linked exile/return requires authoritative stack context")
    item = next((item for item in host.state.stack if item.ref == source["stack_ref"]), None)
    if item is None:
        raise GameRuleError("Linked exile/return source stack object is unavailable")
    return item


def owner_linked_return_occurrence(trigger, item, event_context):
    effects = item.context.get("dynamic_effects")
    if not isinstance(effects, (list, tuple)) or len(effects) != 1 or not isinstance(effects[0], Mapping):
        return {}
    effect = effects[0]
    spec = effect.get("spec")
    if (effect.get("op") != LINKED_RETURN_OPERATION or not isinstance(spec, Mapping)
            or spec.get("schema_version") != OWNER_NEXT_END_STEP_VERSION):
        return {}
    owner = effect.get("original_owner")
    required = {"player": owner, "step": "end_step"}
    if (type(owner) is not str or not owner or trigger.event_kind != "step.begin"
            or dict(trigger.condition) != required or not isinstance(event_context, Mapping)
            or any(event_context.get(field) != expected for field, expected in required.items())):
        raise GameRuleError("Linked return lost the original owner's scheduled end-step occurrence")
    return {"linked_owner_end_step_occurrence": required}


def _linked_identities(cards):
    """Use the continuation decoder for both live subjects and committed arrivals."""
    try:
        return ExiledObjectIdentity.decode_batch([
            ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id).to_dict()
            for card in cards
        ])
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc


def require_linked_subjects(host, cards):
    cards = tuple(cards)
    identities = _linked_identities(cards)
    if any(host.state.cards.get(identity.object_id) is not card
           for identity, card in zip(identities, cards)):
        raise GameRuleError("A linked move requires distinct registered subjects")


def linked_arrivals(moved):
    return _linked_identities(card for card in moved
                              if card.zone == "exile" and not card.is_token and not card.is_spell_copy)


def _decode_arrivals(objects):
    try:
        return ExiledObjectIdentity.decode_batch(objects)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc


def _eligible_exiled(host: LinkedExileReturnHost, objects: Any) -> tuple[Any, ...]:
    identities = _decode_arrivals(objects)
    result = []
    for retained in identities:
        card = host.state.cards.get(retained.object_id)
        if retained.matches_exiled_card(card):
            result.append(card)
    return tuple(result)


def transformed_return_face(record: Any, *, origin: str = "exile") -> str | None:
    """Resolve an instructed back without applying source restrictions to the front."""
    return plan_entry_face(record, origin=origin, instruction="transformed").face


def return_tapped_transformed_graveyard_card(host, card, intent, selections):
    """Return the physical owner's admitted back face using the normal entry transaction."""
    if not card.is_card_object or card.is_token or card.owner != intent.new_controller:
        return ""
    face = transformed_return_face(host.card_db.by_oracle_id(card.oracle_id), origin="graveyard")
    if face is None:
        return ""
    moved = host.move_card(
        card.object_id, "battlefield", controller=card.owner, putting_player=intent.actor,
        enter_face=face, tapped=True, reason=intent.reason, semantic_events=intent.semantic_events,
        replacement_selections=selections, transition_kind=intent.transition_kind,
    )
    return moved.ref if moved.zone == "battlefield" else ""


def owner_front_return_entries(host, cards):
    """Resolve the original default permanent face for each eligible returned card."""
    allowed, faces = [], {}
    for card in cards:
        plan = plan_entry_face(_physical_record(host, card), origin=card.zone)
        if plan.destination != "battlefield":
            continue
        if plan.face is not None:
            faces[card.object_id] = plan.face
        allowed.append(card)
    return tuple(allowed), faces


def return_linked_exiled_objects(
    host: LinkedExileReturnHost,
    effect: Mapping[str, Any],
    *, actor: str, operation: str, reason: str,
) -> list[str]:
    from .rules.linked_power_toughness_exile import FIELD as LINKED_CHARACTERISTIC_EXILE, apply_return as apply_characteristic_return

    if LINKED_CHARACTERISTIC_EXILE in effect:
        return apply_characteristic_return(host, effect, actor=actor, reason=reason)
    from .rules.linked_death_exile_life import DEATH_EXILE_RETURN_FIELD, apply_death_exile_return

    if DEATH_EXILE_RETURN_FIELD in effect:
        return apply_death_exile_return(host, effect, actor=actor, reason=reason)
    from .linked_library_imprint_model import uses_library_imprint_death, uses_linked_artifact_library_instruction

    from .linked_library_imprint_model import uses_linked_saga_library_instruction

    if uses_linked_saga_library_instruction(effect):
        from .effect_runtime.linked_library_imprint import apply_linked_saga_library_result

        return apply_linked_saga_library_result(host, effect, actor=actor, operation=operation, reason=reason)
    if uses_linked_artifact_library_instruction(effect):
        from .effect_runtime.linked_library_imprint import apply_linked_artifact_owner_return

        return apply_linked_artifact_owner_return(host, effect, actor=actor, reason=reason)

    if uses_library_imprint_death(effect):
        from .effect_runtime.linked_library_imprint import apply_linked_library_imprint

        return apply_linked_library_imprint(host, effect, actor=actor, operation=operation, reason=reason)
    required = {"op", "objects", "spec"}
    raw_spec = effect.get("spec")
    library_top = (isinstance(raw_spec, Mapping)
                   and raw_spec.get("schema_version") == CONTROLLER_LIBRARY_TOP_HAND_VERSION)
    owner_next = isinstance(raw_spec, Mapping) and raw_spec.get("schema_version") == OWNER_NEXT_END_STEP_VERSION
    if library_top or owner_next:
        required.add("original_owner")
    allowed = required | {"_runtime_source", "_replacement_selections", "_aura_target_refs"}
    if set(effect) - allowed or not required.issubset(effect):
        raise GameRuleError("Linked return has an invalid shape")
    spec = _spec(effect)
    if spec.returns_with_subtype_counter:
        raise GameRuleError("A post-return counter requires its original linked spell")
    cards = _eligible_exiled(host, effect["objects"])
    if library_top or owner_next:
        item = _source_item(host, effect)
        from .replacement.immutable import thaw_value

        owner = effect["original_owner"]
        sealed = {key: thaw_value(effect[key]) for key in required}
        if (item.kind != "triggered_ability" or item.controller != actor
                or type(owner) is not str or owner not in host.state.players
                or len(effect["objects"]) > 1 or any(card.owner != owner for card in cards)
                or "_aura_target_refs" in effect or item.context.get("event") != "step.begin"
                or not item.context.get("delayed_trigger_ref")
                or thaw_value(item.context.get("dynamic_effects")) != [sealed]):
            raise GameRuleError("A player-timed linked return requires its original owner and one exile incarnation")
        if owner_next and item.context.get("linked_owner_end_step_occurrence") != {"player": owner, "step": "end_step"}:
            raise GameRuleError("Linked return requires the original owner's next end step")
        if library_top:
            if not cards:
                return []
            card, = cards
            moved = ZoneTransitionOwner(host).move_card(
                card.object_id, "hand", reason=reason, semantic_events=True,
                replacement_selections=tuple(effect.get("_replacement_selections") or ()),
            )
            return [moved.ref] if moved.zone == "hand" else []
    if spec.transformed:
        item = _source_item(host, effect)
        if item.controller != actor or actor not in host.active_seats:
            raise GameRuleError("Transformed linked return requires its resolving controller")
        entry_faces = {card.object_id: face for card in cards
                       if (face := transformed_return_face(_physical_record(host, card))) is not None}
        cards = tuple(card for card in cards if card.object_id in entry_faces)
    else:
        cards, entry_faces = owner_front_return_entries(host, cards)
    if not cards:
        return []
    source = resolution_effect_source(host, effect)
    controllers = {
        card.object_id: actor if spec.controller == "actor" else card.owner
        for card in cards
    }
    source_ref = source.card_ref or source.stack_ref
    if spec.schema_version in LINKED_TYPE_ENTRY_COUNTER_VERSIONS:
        conditions = (("+1/+1", "creature"),)
        if spec.schema_version == LINKED_TYPE_ENTRY_COUNTERS_VERSION:
            conditions += (("loyalty", "planeswalker"),)
        counters = {
            card.object_id: tuple(
                EffectEntryCounter(name, 1, card.owner, source_ref, "400.7j", required_type)
                for name, required_type in conditions
            )
            for card in cards
        }
    else:
        counters = {
            card.object_id: tuple(
                EffectEntryCounter(name, amount, actor, source_ref, "400.7j")
                for name, amount in spec.entry_counters
            )
            for card in cards
        }
    if any(controller not in host.active_seats for controller in controllers.values()):
        raise GameRuleError("Linked return controller is unavailable")
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((card.object_id, "battlefield") for card in cards), reason=reason, log=True,
        tapped=spec.tapped, destination_controllers=controllers,
        putting_players={card.object_id: actor for card in cards},
        effect_entry_counters=counters,
        replacement_selections=tuple(effect.get("_replacement_selections") or ()),
        aura_target_refs=effect.get('_aura_target_refs'),
        entry_faces=entry_faces,
    )
    returned = tuple(card for card in moved if card.zone == "battlefield")
    if spec.keywords and returned:
        create_resolution_continuous_effect(
            host, source=source, targets=returned,
            layer=Layer.ABILITY, sublayer="6",
            operations=tuple(
                ContinuousOperation("add_ability", keyword)
                for keyword in spec.keywords
            ),
        )
    return [card.ref for card in returned]


def _same_name_exile_cards(host, cards, *, actor, scope):
    if len(cards) != 1 or cards[0].controller == actor:
        raise GameRuleError("Same-name conditional exile requires one opposing nonland target")
    anchor, = cards
    controller = anchor.controller if scope is SameNameConditionalExileScope.ANCHOR_CONTROLLER else None
    query = ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",),
                            controller=controller, excluded_controllers=() if controller is not None else (actor,))
    try:
        eligible = matching_battlefield_objects(host, query)
    except ContinuousEffectStateError as exc:
        raise GameRuleError(str(exc)) from exc
    if not any(card is anchor for card in eligible):
        raise GameRuleError("Same-name conditional exile target is no longer legal")
    names = set(public_object_rules_names(anchor, host._effective_card_data(anchor)))
    if not names:
        return (anchor,)
    return tuple(card for card in eligible if card is anchor or not names.isdisjoint(
        public_object_rules_names(card, host._effective_card_data(card))))


def _public_exile_set_cards(host, scope, player, actor):
    if type(player) is not str or player not in host.active_seats:
        raise GameRuleError("Linked public exile requires an active player bound by its source")
    if scope is LinkedPublicSetScope.TARGET_PLAYER_NONLANDS:
        query = ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",))
        spec = AffectedPermanentSetSpec(
            query, controller_relation=PermanentControllerRelation.TARGET_PLAYER, target_controller=player,
        )
    else:
        if player != actor:
            raise GameRuleError("A creature-set exile must use its resolving controller")
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
        if scope is LinkedPublicSetScope.ALL_CREATURES:
            spec = AffectedPermanentSetSpec(query)
        else:
            spec = AffectedPermanentSetSpec(
                query, controller_relation=PermanentControllerRelation.TARGET_PLAYER, target_controller=player,
            )
    rows = select_affected_permanents(
        host.affected_permanent_object_rows(actor), spec, actor=actor,
        active_seats=host.affected_permanent_active_seats(), apnap_order=host.affected_permanent_apnap_order(),
    )
    cards = tuple(host._resolve_object(actor, row.ref, zones={"battlefield"}) for row in rows)
    if any(
        card.object_id != row.object_id or card.logical_object_id != row.logical_object_id
        for card, row in zip(cards, rows, strict=True)
    ):
        raise GameRuleError("Linked public exile requires the queried battlefield incarnations")
    return cards


def _selected_conditional_cards(host, selection, *, scope, actor, source):
    from .public_zone_moves import PublicZoneMoveObject

    if not isinstance(selection, (list, tuple)) or not selection:
        raise GameRuleError("Conditional exile requires a sealed nonempty selection")
    try:
        identities = tuple(PublicZoneMoveObject.from_dict(value) for value in selection)
    except (ValueError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc
    if len({identity.object_id for identity in identities}) != len(identities):
        raise GameRuleError("Conditional exile selection may not contain repeated objects")
    cards = []
    for identity in identities:
        card = host.state.cards.get(identity.object_id)
        if (
            card is None or card.zone != "battlefield" or card.phased_out or card.controller != actor
            or identity.controller != actor or card.ref != identity.ref or card.owner != identity.owner
            or card.logical_object_id != identity.logical_object_id
        ):
            raise GameRuleError("A selected conditional exile incarnation changed")
        types, subtypes, _ = type_parts(str(host._effective_card_data(card).get("type_line") or ""))
        if not scope.matches(card_object_id=card.object_id, source_object_id=source.object_id,
                             types=types, subtypes=subtypes, token=card.is_token):
            raise GameRuleError("A selected conditional exile object is outside its printed scope")
        cards.append(card)
    return tuple(cards)


def _move_controller_library_top_to_exile(host, actor, effect, reason):
    library = host.state.players[actor].zones["library"]
    if not library:
        return ()
    card = ZoneTransitionOwner(host).move_card(
        library[-1], "exile", reason=reason, semantic_events=True, unviewed_library_exile=True,
        replacement_selections=tuple(effect.get("_replacement_selections") or ()),
    )
    return (card,)


def _linked_exile_cards(host, selection, spec, actor):
    if spec.public_set_scope is not None:
        return _public_exile_set_cards(host, spec.public_set_scope, selection, actor)
    refs = [] if selection is None else [selection] if isinstance(selection, str) else selection
    if not isinstance(refs, (list, tuple)) or any(type(ref) is not str or not ref for ref in refs) or len(set(refs)) != len(refs):
        raise GameRuleError("Linked exile targets must be unique references")
    return tuple(host._resolve_object(actor, ref, zones={"battlefield"}) for ref in refs)


def committed_conditional_exile_count(item, binding_id):
    scope = SelectedConditionalExileScope.OTHER_NONLAND_PERMANENTS_WITH_SOLDIERS
    journal = item.context.get("linked_exile_returns")
    entry = journal.get(binding_id) if isinstance(journal, Mapping) else None
    if (binding_id != scope.binding_id or not isinstance(entry, Mapping)
            or set(entry) != {"spec", "objects", "completed", "committed_exile_count"}
            or entry["completed"] is not True
            or LinkedExileReturnSpec.from_dict(entry["spec"]).selected_departure_scope is not scope):
        raise ValueError("A token result requires its own completed conditional exile")
    _validate_selected_result(entry)
    return entry["committed_exile_count"]


def _validate_selected_result(entry):
    # Tokens contribute to the committed total but have no return identity.
    retained = ExiledObjectIdentity.decode_batch(entry["objects"])
    count = entry["committed_exile_count"]
    if type(count) is not int or count < len(retained):
        raise ValueError("Conditional exile count contradicts its retained objects")


_UNRESOLVED_LINKED_EXILE_DISPATCH = object()


def _resolve_special_linked_exile(host, effect, *, actor, reason):
    from .rules import linked_assimilation_chapters

    if linked_assimilation_chapters.FIELD in effect:
        return linked_assimilation_chapters.resolve_chapter(
            host, _source_item(host, effect), effect, actor=actor, reason=reason,
        )
    from .rules.relative_exile_protection import FIELD as RELATIVE_EXILE_FIELD, apply_relative_exile

    if RELATIVE_EXILE_FIELD in effect:
        return apply_relative_exile(host, effect, actor=actor, reason=reason)
    from .rules.replacing_linked_exile import FIELD as REPLACING_EXILE, apply_current_exile
    from .rules.linked_power_toughness_exile import FIELD as LINKED_CHARACTERISTIC_EXILE, apply_exile as apply_characteristic_exile

    if LINKED_CHARACTERISTIC_EXILE in effect:
        return apply_characteristic_exile(host, effect, actor=actor, reason=reason)

    if REPLACING_EXILE in effect:
        return apply_current_exile(host, _source_item(host, effect), effect, actor=actor, reason=reason)
    from .rules.graveyard_exchange_model import GRAVEYARD_EXCHANGE_FIELD

    if GRAVEYARD_EXCHANGE_FIELD in effect:
        from .effect_runtime.graveyard_exchange import resolve_graveyard_exchange_phase

        return resolve_graveyard_exchange_phase(host, _source_item(host, effect), effect, actor=actor, reason=reason)
    from .rules.linked_creature_settlement import FIELD, apply_linked_creature_settlement

    if FIELD in effect:
        return apply_linked_creature_settlement(host, _source_item(host, effect), effect, actor=actor, reason=reason)
    from .rules.linked_death_upkeep import FIELD as DEATH_UPKEEP_FIELD, apply_linked_death_upkeep

    if DEATH_UPKEEP_FIELD in effect:
        return apply_linked_death_upkeep(host, _source_item(host, effect), effect, actor=actor, reason=reason)
    from .meld_model import uses_meld_pair

    if uses_meld_pair(effect):
        from .meld_resolution import resolve_meld_instruction

        return resolve_meld_instruction(host, _source_item(host, effect), effect, actor=actor, reason=reason)
    if LINKED_LOYALTY_EXILE_FIELD in effect:
        from .effect_runtime.linked_loyalty_exile import apply_linked_loyalty_exile

        return apply_linked_loyalty_exile(host, _source_item(host, effect), effect, actor=actor, reason=reason)
    return _UNRESOLVED_LINKED_EXILE_DISPATCH


def exile_and_return_linked_permanents(host, item, effect, cards, *, actor, reason):
    """Resume the return from the stack item's committed exile identities."""
    binding_id = effect["binding_id"]
    journal = item.context.get("linked_exile_returns", {})
    if not isinstance(journal, dict):
        raise GameRuleError("Linked exile/return continuation is malformed")
    spec = LinkedExileReturnSpec()
    if binding_id not in journal:
        if not cards:
            return []
        require_linked_subjects(host, cards)
        _commit_linked_exile_or_return(
            {**effect, "cards": [card.object_id for card in cards]}, host, actor, binding_id,
            combined_entry=False, phase="exile", reason=reason, spec=spec, subtype_counter=False,
        )
        # Choices already used for the outbound move must not select entry replacements.
        effect = {key: value for key, value in effect.items() if key != "_replacement_selections"}
    elif not effect.get("_replacement_selections"):
        raise GameRuleError("Linked return requires its pending replacement choice")
    return _commit_linked_exile_or_return(
        effect, host, actor, binding_id, combined_entry=False, phase="return",
        reason=reason, spec=spec, subtype_counter=False,
    )


def _return_immediate_exiles(host, effect, objects, spec, *, actor, reason):
    targets = effect.get("_aura_target_refs", {})
    if (not isinstance(targets, Mapping)
            or any(type(ref) is not str or not ref for ref in targets.values())
            or (targets and not set(targets) <= {card.object_id for card in _eligible_exiled(host, objects)})):
        raise GameRuleError("Immediate return Aura selections must belong to the captured exile slots")
    return return_linked_exiled_objects(
        host,
        {"op": LINKED_RETURN_OPERATION, "objects": objects, "spec": spec.to_dict(),
         "_runtime_source": effect["_runtime_source"],
         "_replacement_selections": effect.get("_replacement_selections", ()), "_aura_target_refs": targets},
        actor=actor, operation=LINKED_RETURN_OPERATION, reason=reason,
    )


def resolve_linked_exile_return(
    host: LinkedExileReturnHost,
    effect: Mapping[str, Any],
    *, actor: str, operation: str, reason: str,
) -> list[str]:
    del operation
    resolved = _resolve_special_linked_exile(host, effect, actor=actor, reason=reason)
    if resolved is not _UNRESOLVED_LINKED_EXILE_DISPATCH:
        return resolved
    spec = _spec(effect)
    instruction = {key: value for key, value in effect.items() if key != "_runtime_source"}
    try:
        validate_linked_instruction(instruction)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if spec.timing == LINKED_ABILITY_TIMING:
        from .linked_ability_exile_state import resolve_linked_ability_instruction

        return resolve_linked_ability_instruction(
            host, _source_item(host, effect), instruction, actor=actor, reason=reason, spec=spec,
        )
    phase = instruction["phase"]
    binding_id = instruction["binding_id"]
    combined_entry = binding_id == EXILED_TARGET_SEARCH_BINDING
    subtype_counter = spec.returns_with_subtype_counter
    return _commit_linked_exile_or_return(effect, host, actor, binding_id, combined_entry, phase, reason, spec, subtype_counter)


def _exclusive_arrivals(journal, binding_id, binding):
    if not isinstance(binding, Mapping) or "objects" not in binding:
        raise GameRuleError("Linked continuation lost its producing instruction")
    arrivals = _decode_arrivals(binding["objects"])
    if arrivals:
        # Two distinct blink instructions cannot both have produced the
        # very same incarnation. A later blink has a new logical ID.
        incarnations = {arrival.logical_object_id for arrival in arrivals}
        for sibling_id, sibling in journal.items():
            if sibling_id == binding_id:
                continue
            if not isinstance(sibling, Mapping) or any(
                row.logical_object_id in incarnations for row in _decode_arrivals(sibling.get("objects"))
            ):
                raise GameRuleError("Linked return has an ambiguous producing instruction")
    return arrivals


def _validate_linked_exile_or_return(
    host, item, effect, *, actor, binding_id, combined_entry, phase, spec, subtype_counter,
):
    if spec.timing == "opponent_monarch":
        if (binding_id != "blink:opponent-monarch" or item.kind != "triggered_ability"
                or actor != item.controller or actor not in host.active_seats
                or phase == "exile" and (item.context.get("targets_revalidated") is not True
                    or len(item.targets) != 1 or tuple(effect["cards"] or ()) != tuple(item.targets))):
            raise GameRuleError("Monarch exile requires its original revalidated opposing creature")
    if actor != item.controller:
        raise GameRuleError("Linked exile must resolve for its stack controller")
    library_top = spec.schema_version == CONTROLLER_LIBRARY_TOP_HAND_VERSION
    from .rules.linked_return_subtype_draw import (
        require_linked_subtype_draw_source, uses_linked_subtype_draw,
    )

    subtype_draw = uses_linked_subtype_draw(effect)
    if subtype_draw:
        require_linked_subtype_draw_source(host, item, actor=actor)
        if phase == "exile" and (item.context.get("targets_revalidated") is not True
                                 or tuple(effect["cards"] or ()) != tuple(item.targets)):
            raise GameRuleError("The subtype return changed its original revalidated creature target")
    if subtype_counter:
        from .rules.linked_return_subtype_counter import require_linked_subtype_counter_source

        require_linked_subtype_counter_source(host, item, effect, actor)
    if library_top and (
        binding_id != CONTROLLER_LIBRARY_TOP_HAND_BINDING or item.kind != "activated_ability"
        or actor != item.controller
        or actor not in host.active_seats or (phase == "exile" and effect["cards"] != actor)
    ):
        raise GameRuleError("Private linked exile requires the resolving controller's library")
    if combined_entry:
        from .rules.exiled_target_search import require_combined_entry_program

        require_combined_entry_program(host, item)
        targets = [target for target in item.targets if target is not None]
        if actor != item.controller or (phase == "exile" and effect["cards"] != targets):
            raise GameRuleError("Combined entry changed its original linked exile targets")
    source = None
    if spec.timing == "source_departure":
        from .conditional_exile_return import conditional_exile_source

        source = conditional_exile_source(effect)
        if (item.kind in ("spell", "activated_ability") or "source_logical_object_id" in item.context) and (
            item.source_object_id != source.object_id
            or item.context.get("source_logical_object_id") != source.logical_object_id
        ):
            raise GameRuleError("Conditional exile lost its original stack source")
    journal = item.context.get("linked_exile_returns", {})
    if not isinstance(journal, dict):
        raise GameRuleError("Linked exile/return continuation is malformed")
    selected_scope = spec.selected_departure_scope
    if selected_scope is not None and (binding_id != selected_scope.binding_id or actor != item.controller):
        raise GameRuleError("Conditional exile selection does not belong to this resolving instruction")
    return library_top, subtype_draw, source, journal, selected_scope


def _commit_linked_exile_phase(
    host, item, effect, journal, *, actor, binding_id, reason, spec, library_top, source, selected_scope,
):
    if binding_id in journal:
        raise GameRuleError("Linked exile instruction has already committed")
    if spec.timing == 'source_departure':
        from .conditional_exile_model import conditional_source_remains
        if not conditional_source_remains(source, host.state.cards):
            journal[binding_id] = {"spec": spec.to_dict(), "objects": [], "completed": False}
            if selected_scope is not None:
                journal[binding_id]["committed_exile_count"] = 0
            item.context["linked_exile_returns"] = journal
            return []
    if library_top:
        moved = _move_controller_library_top_to_exile(host, actor, effect, reason)
    else:
        cards = (_selected_conditional_cards(host, effect["cards"], scope=selected_scope, actor=actor, source=source)
                 if selected_scope is not None else _linked_exile_cards(host, effect["cards"], spec, actor))
        if any(card.phased_out for card in cards):
            raise GameRuleError("Linked exile target is phased out")
        if spec.same_name_scope is not None:
            cards = _same_name_exile_cards(host, cards, actor=actor, scope=spec.same_name_scope)
        from .semantic_runtime.triggered_token_movement import capture_triggered_token_move_cause

        require_linked_subjects(host, cards)
        cause = capture_triggered_token_move_cause(host, item, actor)
        moved = (
            ZoneTransitionOwner(host).move_cards_simultaneously(
                tuple((card.object_id, "exile") for card in cards), reason=reason, log=True,
                triggered_movement_cause=cause,
                replacement_selections=tuple(effect.get("_replacement_selections") or ()),
            )
            if cards else ()
        )
    objects = [identity.to_dict() for identity in linked_arrivals(moved)]
    journal[binding_id] = {"spec": spec.to_dict(), "objects": objects, "completed": False}
    if selected_scope is not None:
        journal[binding_id]["committed_exile_count"] = sum(card.zone == "exile" for card in moved)
    item.context["linked_exile_returns"] = journal
    return [] if library_top else [card.ref for card in moved]


def _schedule_delayed_linked_return(host, item, effect, objects, *, actor, spec, library_top):
    condition = {"phase": "combat", "step": "beginning_combat"} if spec.timing == "next_combat" else {"step": "end_step"}
    original_owner = actor if library_top else None
    if spec.timing == OWNER_NEXT_END_STEP_TIMING:
        if len(objects) != 1:
            raise GameRuleError("The owner-timed return requires one committed exile incarnation")
        card = host.state.cards[objects[0]["object_id"]]
        original_owner = card.owner
        condition["player"] = original_owner
    elif spec.timing == "controller_next_end_step":
        condition["player"] = actor
    source = effect["_runtime_source"]
    schedule_delayed_trigger(
        host, controller=actor, label="Return linked exiled objects",
        event_kind="step.begin", condition=condition,
        stack_template={"context": {"dynamic_effects": [
            {"op": LINKED_RETURN_OPERATION, "objects": objects, "spec": spec.to_dict(),
             **({"original_owner": original_owner} if original_owner is not None else {})}
        ]}},
        source_object_id=source.get("object_id"),
        source_logical_object_id=item.context.get("source_logical_object_id") if library_top else None,
        referred_object_ids=tuple(identity["object_id"] for identity in objects),
        once=True,
    )


def _commit_linked_exile_or_return(effect, host, actor, binding_id, combined_entry, phase, reason, spec, subtype_counter):
    item = _source_item(host, effect)
    library_top, subtype_draw, source, journal, selected_scope = _validate_linked_exile_or_return(
        host, item, effect, actor=actor, binding_id=binding_id,
        combined_entry=combined_entry, phase=phase, spec=spec, subtype_counter=subtype_counter,
    )
    if phase == "exile":
        return _commit_linked_exile_phase(
            host, item, effect, journal, actor=actor, binding_id=binding_id,
            reason=reason, spec=spec, library_top=library_top, source=source, selected_scope=selected_scope,
        )
    binding = journal.get(binding_id)
    if subtype_counter and phase == LINKED_RETURN_SUBTYPE_COUNTER_PHASE:
        from .rules.linked_return_subtype_counter import commit_linked_subtype_counter

        _exclusive_arrivals(journal, binding_id, binding)
        return commit_linked_subtype_counter(host, item, effect, binding, actor=actor, reason=reason)
    expected_fields = {"spec", "objects", "completed"}
    if selected_scope is not None:
        expected_fields.add("committed_exile_count")
    if not isinstance(binding, dict) or set(binding) != expected_fields or binding["spec"] != spec.to_dict() or binding["completed"] is not False:
        raise GameRuleError("Linked return continuation changed or already completed")
    # Delayed continuations must validate and detach the exact same identities
    # as immediate returns before publishing any trigger or closing this slot.
    arrivals = _exclusive_arrivals(journal, binding_id, binding)
    objects = [identity.to_dict() for identity in arrivals]
    if selected_scope is not None:
        try:
            _validate_selected_result(binding)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
    if spec.timing == "opponent_monarch":
        from .rules.monarch_transition import retain_monarch_exile

        retain_monarch_exile(host, actor, objects)
        result = []
    elif spec.timing == 'source_departure':
        from .conditional_exile_return import retain_or_return_conditional_exile
        result=retain_or_return_conditional_exile(host,item,binding_id,objects,effect,selected_scope=selected_scope)
    elif combined_entry:
        from .rules.exiled_target_search import return_combined_entry

        result = return_combined_entry(host, item, effect, _eligible_exiled(host, objects), reason=reason)
    elif spec.timing == "immediate":
        return_spec = LinkedExileReturnSpec() if subtype_counter else spec
        result = _return_immediate_exiles(host, effect, objects, return_spec, actor=actor, reason=reason)
    else:
        result = []
        if objects or spec.public_set_scope is not None or library_top:
            _schedule_delayed_linked_return(
                host, item, effect, objects, actor=actor, spec=spec, library_top=library_top,
            )
    if subtype_draw:
        from .rules.linked_return_subtype_draw import record_linked_subtype_draw_arrivals

        record_linked_subtype_draw_arrivals(host, binding, result)
    if subtype_counter:
        from .rules.linked_return_subtype_counter import record_linked_subtype_counter_arrival

        record_linked_subtype_counter_arrival(host, binding, result)
    binding["completed"] = True
    return result
