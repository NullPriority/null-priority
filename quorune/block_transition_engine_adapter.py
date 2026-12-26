from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .rules.influence import TriggerRange, trigger_observers
from .ability_fragments import (
    AbilityFragmentError,
    canonical_ability_fragments,
    combat_keyword_trigger_specs,
)
from .block_transitions import (
    BLOCK_KEYWORD_TRIGGER_SEMANTIC_KEY,
    BlockKeywordTriggerOccurrence,
    BlockTransitionError,
    BlockTransitionEvent,
    BlockTransitionParticipant,
    BlockTransitionQuery,
    block_keyword_trigger_stack_item,
    build_block_transition,
    derive_block_keyword_trigger_occurrences,
    resolve_block_keyword_trigger,
)
from .errors import StateInvariantError
from .combat_relationship_state import (
    BlockDeclarationAssignment,
    CombatRelationshipStateError,
    commit_block_declaration,
    commit_blocked_status,
    commit_unblocked_status,
    current_attacker,
    eligible_combat_role,
    is_blocked_attacker_after_declaration,
    is_unblocked_attacker_after_declaration,
)
from .trigger_processing import enqueue_trigger_batch
from .keyword_abilities import normalized_characteristic_keywords


class EngineBlockTransitionQuery(BlockTransitionQuery):
    """Narrow read-only adapter over the authoritative combat facade."""

    def __init__(self, engine: Any) -> None:
        self._engine = engine

    def turn_sequence(self) -> int:
        return self._engine.state.turn_sequence

    def priority_epoch(self) -> int:
        return self._engine.state.priority_epoch

    def shared_combat(self):
        from .rules.team_combat import TeamCombat
        sides = TeamCombat.read(self._engine)
        return sides if sides.shared else None

    def active_player(self) -> str:
        active = self._engine.state.active_player
        if type(active) is not str or not active:
            raise BlockTransitionError(
                "A block transition requires an active player"
            )
        return active

    def attacker_object_ids(self) -> Sequence[str]:
        return tuple(self._engine.state.combat.attackers)

    def blocker_object_ids(self, attacker_object_id: str) -> Sequence[str]:
        return tuple(
            self._engine.state.combat.blockers.get(attacker_object_id, ())
        )

    def participant(self, object_id: str) -> BlockTransitionParticipant:
        card = self._engine.state.cards.get(object_id)
        if card is None or card.zone != "battlefield" or card.phased_out:
            raise BlockTransitionError(
                "Every block-transition participant must remain on the battlefield"
            )
        effective = self._engine._effective_card_data(card)
        if not eligible_combat_role(self._engine, card, effective=effective):
            raise BlockTransitionError(
                "Every block-transition participant must be a creature"
            )
        try:
            fragments = canonical_ability_fragments(
                effective.get("ability_fragments", ())
            )
        except AbilityFragmentError as exc:
            raise BlockTransitionError(str(exc)) from exc
        return BlockTransitionParticipant(
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            reference=card.ref,
            controller=card.controller,
            trigger_specs=combat_keyword_trigger_specs(fragments),
            keywords=tuple(normalized_characteristic_keywords(effective)),
        )


def _expanded_assignments(engine, chosen):
    """Both entry and declaration inherit the same band relationships."""
    from .rules.banding import expanded_block_pairs
    return tuple(
        BlockDeclarationAssignment(blocker.object_id, attacker.object_id)
        for blocker, attacker in expanded_block_pairs(engine, chosen)
    )


def commit_engine_block_declaration(
    engine: Any,
    *,
    controller: str,
    chosen: Sequence[tuple[Any, Any]],
) -> tuple[BlockDeclarationAssignment, ...]:
    """Adapt validated card pairs to the typed relationship mutation owner."""

    try:
        return commit_block_declaration(
            engine.state.combat, engine.state.cards, controller=controller,
            assignments=_expanded_assignments(engine, chosen),
        )
    except CombatRelationshipStateError as exc:
        raise StateInvariantError(str(exc)) from exc


def _block_event_context(event, participant, **extra):
    return {
        "event_id": event.transition_id, "card": participant.reference,
        "controller": participant.controller, "types": ["creature"],
        "keywords": list(participant.keywords), "block_transition": event.to_dict(),
        **extra,
    }


def _dispatch_attacker_becomes_blocked(engine, event, attacker, sources, stack_items):
    target = engine.state.combat.attackers.get(attacker.object_id)
    defender = (engine._defending_player_for_attacker(attacker.object_id, target)
                if isinstance(target, str) else None)
    if defender not in engine.state.players:
        raise BlockTransitionError("A blocked attacker requires one sealed defending player")
    return engine._dispatch_semantic_event(
        "creature.becomes_blocked", _block_event_context(event, attacker, defending_player=defender),
        sources=trigger_observers(engine, sources, attacker.controller), trigger_batch=stack_items,
    )


def live_counterparts(combat):
    """Historical keys preserve blocking status after an attacker leaves."""
    from .block_transitions import BlockCounterparts
    return BlockCounterparts.capture({
        oid: group for oid, group in combat.blockers.items() if oid in combat.attackers
    })


def _count_context(current, oid, previous_total, *, first):
    total = current.total(oid)
    if type(previous_total) is not int or previous_total < 0 or total < 1:
        raise BlockTransitionError("Invalid committed block relationship count")
    return {"first_block_count_observation": first,
            "previous_block_counterpart_count": previous_total,
            "block_counterpart_count": total}


def dispatch_count_changes(engine, previous):
    """One observation per surviving subject after a complete relationship batch."""
    combat = engine.state.combat
    current = live_counterparts(combat)
    subjects = current.changed_matches(previous, 1, at_least=True)
    if not subjects:
        return
    # Validate the whole batch before publishing its first semantic event.
    observations = [(engine.state.cards[oid], oid in combat.attackers,
                     _count_context(current, oid, previous.total(oid), first=True))
                    for oid in subjects]
    items = []
    sources = tuple(engine._semantic_event_sources(zones={"battlefield"}))
    for card, attacking, context in observations:
        engine._dispatch_semantic_event(
            "creature.block_count_changed",
            {"card": card.ref, "controller": card.controller, "types": ["creature"],
             "role": "attacker" if attacking else "blocker",
             **context},
            sources=trigger_observers(engine, sources, card.controller), trigger_batch=items,
        )
    if items:
        enqueue_trigger_batch(engine, items)


def _block_player_contexts(engine, event, put_blocking):
    # Resolve once per blocker before listeners can mutate the live edges.
    player_contexts = {}
    if not put_blocking and getattr(event, "shared_combat", None) is not None:
        from .combat_relationship_state import attacking_player_candidates
        for row in event.assignments:
            oid = row.blocker_object_id
            if oid not in player_contexts:
                candidates = attacking_player_candidates(engine, engine.state.cards.get(oid))
                if not candidates:
                    raise BlockTransitionError("Missing attacking player for blocker")
                player_contexts[oid] = ({"attacking_player": candidates[0]} if len(candidates) == 1
                                        else {"attacking_player_candidates": candidates})
    return player_contexts


def _new_blocker_context(engine, put_blocking, characteristic_contexts):
    # An entering blocker creates a pair (CR 509.3d) without blocking (CR 509.3b).
    # Do not add fields to historical events without this subscription.
    if put_blocking or not characteristic_contexts:
        return {}
    from .rules.node_capability_shapes import new_blocker_condition

    condition = new_blocker_condition()
    if any(program.event_condition == condition
           for program in engine.semantics.programs_for_event("creature.becomes_blocked_by")):
        return {"new_block_by_creature": True}
    return {}


def _dispatch_block_relationship_triggers(
    engine, event, stack_items, *, put_blocking, already_blocked, dispatch_group=True,
):
    from .rules import fight_block_group_draw

    sources = tuple(engine._semantic_event_sources(zones={"battlefield"}))
    if event.schema_version == 2:
        attacker, = event.participants
        refs = _dispatch_attacker_becomes_blocked(engine, event, attacker, sources, stack_items)
        if dispatch_group and fight_block_group_draw.observed(engine):
            refs.extend(fight_block_group_draw.dispatch(
                engine, event_id=event.transition_id, origin='blocked',
                participants=fight_block_group_draw.participants_of((attacker,)),
                sources=sources, trigger_batch=stack_items,
            ))
        return refs
    participants = {value.object_id: value for value in event.participants}
    from .rules.block_characteristics import block_characteristic_contexts
    from .block_characteristic_model import BLOCK_CHARACTERISTIC_CONTEXT
    characteristic_contexts=block_characteristic_contexts(engine,event)
    refs = []
    blocked = set(already_blocked)
    # Capture both directions before any semantic listener runs. An entry
    # event contains only the added edges, whereas the count is cumulative.
    counts = live_counterparts(engine.state.combat)
    # Piggyback on the first existing pair event per subject. A separate
    # blocks event here would falsely declare an entering blocker.
    observed = set()
    from .block_transitions import BlockCounterparts
    added_edges = {}
    for row in event.assignments:
        added_edges.setdefault(row.attacker_object_id, []).append(row.blocker_object_id)
    added = BlockCounterparts.capture(added_edges)

    def count_context(oid):
        first = oid not in observed
        observed.add(oid)
        return _count_context(counts, oid, counts.total(oid) - added.total(oid), first=first)

    new_block = _new_blocker_context(engine, put_blocking, characteristic_contexts)
    player_contexts = _block_player_contexts(engine, event, put_blocking)
    newly_blocked = []
    for assignment in event.assignments:
        blocker = participants[assignment.blocker_object_id]
        attacker = participants[assignment.attacker_object_id]
        observers = trigger_observers(engine, sources, attacker.controller, blocker.controller)
        if not put_blocking:
            refs.extend(engine._dispatch_semantic_event(
                "creature.blocks", _block_event_context(event, blocker,
                    **count_context(blocker.object_id),
                    **player_contexts.get(blocker.object_id, {}),
                    blocked_attacker=attacker.reference,
                    blocked_attacker_keywords=list(attacker.keywords),
                    **({'block_pair_event':'creature.blocks',BLOCK_CHARACTERISTIC_CONTEXT:characteristic_contexts[attacker.object_id]} if characteristic_contexts else {})),
                sources=observers, trigger_batch=stack_items))
        refs.extend(engine._dispatch_semantic_event(
            "creature.becomes_blocked_by", _block_event_context(event, attacker,
                **count_context(attacker.object_id),
                **new_block, blocking_creature=blocker.reference,
                blocking_creature_object_id=blocker.object_id,
                blocking_creature_logical_object_id=blocker.logical_object_id,
                blocking_creature_controller=blocker.controller,
                **({'block_pair_event':'creature.becomes_blocked_by',BLOCK_CHARACTERISTIC_CONTEXT:characteristic_contexts[blocker.object_id]} if characteristic_contexts else {})),
            sources=observers, trigger_batch=stack_items))
        if attacker.object_id in blocked:
            continue
        blocked.add(attacker.object_id)
        newly_blocked.append(attacker)
        refs.extend(_dispatch_attacker_becomes_blocked(engine, event, attacker, sources, stack_items))
    if newly_blocked and fight_block_group_draw.observed(engine):
        refs.extend(fight_block_group_draw.dispatch(
            engine, event_id=event.transition_id, origin='blocked',
            participants=fight_block_group_draw.participants_of(newly_blocked),
            sources=sources, trigger_batch=stack_items,
        ))
    return refs


def _block_transition_trigger_items(engine, event, *, put_blocking=False, already_blocked=frozenset(), dispatch_group=True):
    occurrences = derive_block_keyword_trigger_occurrences(
        event, put_blocking=put_blocking, already_blocked=already_blocked)
    # Filter before reference allocation and before publishing occurrences.
    # A flanking occurrence has a distinct blocker as its affected object.
    scope = TriggerRange.current(engine)
    controllers = {p.object_id: p.controller for p in event.participants}
    occurrences = tuple(
        occurrence for occurrence in occurrences
        if scope.allows(occurrence.controller, controllers[occurrence.affected.object_id])
    )
    items = []
    for occurrence in occurrences:
        ref = engine._next_ref('S')
        items.append(block_keyword_trigger_stack_item(
            occurrence, ref=ref, stack_id=engine._stable_runtime_id('stack', ref),
            visibility=engine.seats))
    from .ring_triggers import ring_block_stack_items
    items.extend(ring_block_stack_items(engine, event))
    refs = _dispatch_block_relationship_triggers(
        engine, event, items, put_blocking=put_blocking, already_blocked=already_blocked,
        dispatch_group=dispatch_group)
    return items, occurrences, refs


def enqueue_block_transition_triggers(engine: Any) -> None:
    """Seal one public block event and merge its triggers before priority."""
    try:
        from .rules.unblocked_attackers import unblocked_attacker_trigger_items
        from .rules.unblocked_attackers import unblocked_attacker_occurrences
        unblocked=unblocked_attacker_occurrences(engine)
        event = build_block_transition(EngineBlockTransitionQuery(engine))
        items = []
        if event is not None:
            items, occurrences, refs = _block_transition_trigger_items(engine, event)
        unblocked_items, _ = unblocked_attacker_trigger_items(engine, rows=unblocked)
        items.extend(unblocked_items)
    except (AbilityFragmentError, BlockTransitionError) as exc:
        raise StateInvariantError(str(exc)) from exc
    if event is not None:
        engine._log(None, 'combat.block_transition',
            f'Completed {len(event.assignments)} block relationship(s) and '
            f'created {len(occurrences)} represented trigger(s).',
            {'transition': event.to_dict(),
             'trigger_occurrences': [value.occurrence_id for value in occurrences],
             'semantic_trigger_refs': refs}, importance=2,
            changed_objects=[value.object_id for value in event.participants])
    # Mana activation has already queued ordinary tap triggers. Merge via
    # the same epoch owner before priority, including on an empty declaration.
    enqueue_trigger_batch(engine, items)


class _PutBlockingQuery(EngineBlockTransitionQuery):
    def __init__(self, engine, assignments):
        super().__init__(engine)
        self._relationships = {}
        for assignment in assignments:
            self._relationships.setdefault(assignment.attacker_object_id, []).append(
                assignment.blocker_object_id)

    def attacker_object_ids(self):
        return tuple(self._relationships)

    def blocker_object_ids(self, attacker_object_id):
        return tuple(self._relationships[attacker_object_id])


def _entry_frame(engine, oid, controller, reason, tapped):
    from .errors import GameRuleError
    from .rules.team_combat import TeamCombat

    state = engine.state
    card = state.cards.get(oid)
    if (card is None or card.object_id != oid or card.zone == "battlefield"
            or type(controller) is not str or controller not in engine.active_seats
            or type(reason) is not str or not reason or type(tapped) is not bool):
        raise GameRuleError("Invalid blocking arrival")
    # Keep physical identities and the entrant out of the pilot projection.
    choices = {}
    if state.phase == "combat" and state.combat is not None:
        sides = TeamCombat.read(engine)
        if controller in sides.defending:
            defenders = sides.defense(controller)
            for target in sorted(state.combat.attackers):
                if sides.can_block_attack(engine, target, defenders, entering=True):
                    attacker = state.cards[target]
                    if not attacker.ref or attacker.ref in choices:
                        raise GameRuleError("Ambiguous attacking creature")
                    choices[attacker.ref] = [target, attacker.logical_object_id]
    return {"oid": oid, "identity": card.logical_object_id, "origin": card.zone,
            "controller": controller, "reason": reason, "tapped": tapped,
            "turn": state.turn_sequence, "step": state.step, "choices": choices}


def _enter_blocking(engine, frame, attacker):
    from .zone_transitions import ZoneTransitionOwner

    oid = frame["oid"]
    return ZoneTransitionOwner(engine).move_cards_simultaneously(
        [(oid, "battlefield")], reason=frame["reason"], tapped=frame["tapped"],
        destination_controllers={oid: frame["controller"]},
        blocking_entries=None if attacker is None else {oid: attacker})


def prepare_blocking_entry(engine, oid, *, controller, reason, tapped=False, attacker=None):
    """CR 509.4. Only unspecified instructions ask the entering controller."""
    frame = _entry_frame(engine, oid, controller, reason, tapped)
    if attacker is not None or not frame["choices"]:
        return _enter_blocking(engine, frame, attacker)
    return engine.permissions.issue(
        kind="combat.block_entry", role="pilot", actors=[controller], allowed_actions=["choose"],
        payload_by_actor={controller: {"attacker_refs": list(frame["choices"])}},
        continuation=frame)


def complete_blocking_entry(engine, decision):
    from .continuous_effect_model import ContinuousObjectIdentity
    from .errors import GameRuleError

    frame = decision.continuation
    controller = frame.get("controller")
    if (decision.actors != [controller] or set(decision.responses) != {controller}
            or frame != _entry_frame(engine, frame.get("oid"), controller,
                                     frame.get("reason"), frame.get("tapped"))):
        raise GameRuleError("Blocking entry changed during the controller choice")
    response = decision.responses[controller]
    ref = response.get("attacker")
    if (response.get("action") != "choose" or type(ref) is not str or ref not in frame["choices"]
            or set(response) - {"action", "action_id", "choice_schema", "attacker"}):
        raise GameRuleError("Choose one offered attacking creature")
    return _enter_blocking(engine, frame, ContinuousObjectIdentity(*frame["choices"][ref]))


def _put_blocking_assignments(engine, controller, assignments):
    if type(controller) is not str or controller not in engine.active_seats:
        raise CombatRelationshipStateError('Put-blocking controller must be active')
    values = tuple(assignments)
    if any(not isinstance(value, BlockDeclarationAssignment) for value in values):
        raise CombatRelationshipStateError('Put-blocking requires typed relationship assignments')
    pairs = [(value.blocker_object_id, value.attacker_object_id) for value in values]
    if len(pairs) != len(set(pairs)):
        raise CombatRelationshipStateError('Put-blocking assignments cannot repeat a pair')
    if engine.state.phase != "combat" or engine.state.combat is None:
        return ()
    from .rules.team_combat import TeamCombat
    sides = TeamCombat.read(engine)
    if controller not in sides.defending:
        return ()
    defenders = sides.defense(controller)
    eligible = []
    for value in values:
        blocker = engine.state.cards.get(value.blocker_object_id)
        if blocker is None:
            raise CombatRelationshipStateError('Put-blocking requires a known entering creature')
        if (blocker.controller != controller or blocker.object_id != value.blocker_object_id
                or not eligible_combat_role(engine, blocker)
                or not sides.can_block_attack(engine, value.attacker_object_id, defenders, entering=True)):
            continue
        if blocker.object_id not in engine.state.combat.blockers.get(value.attacker_object_id, ()):
            eligible.append(value)
    if not eligible or not engine.state.combat.attack_bands:
        return tuple(eligible)
    # CR 702.22h applies to blocking relationships, including nondeclarations.
    # Expand only after validating the specified attacker under CR 509.4a.
    cards = engine.state.cards
    chosen = [(cards[row.blocker_object_id], cards[row.attacker_object_id]) for row in eligible]
    return tuple(
        row for row in _expanded_assignments(engine, chosen)
        if row.blocker_object_id not in engine.state.combat.blockers.get(row.attacker_object_id, ())
    )


def commit_engine_put_blocking(engine: Any, *, controller: str, assignments, trigger_batch=None):
    """Commit specified post-entry blocks under CR509.4, not a declaration.

    The entry owner supplies already-entered objects and a specified attacker.
    This primitive does not choose an attacker or expose a client command.
    """
    try:
        with engine.transaction():
            eligible = _put_blocking_assignments(engine, controller, assignments)
            if not eligible:
                return ()
            event = build_block_transition(_PutBlockingQuery(engine, eligible))
            already_blocked = frozenset(engine.state.combat.blockers)
            committed = commit_block_declaration(engine.state.combat, engine.state.cards,
                controller=controller, assignments=eligible)
            items, _occurrences, _refs = _block_transition_trigger_items(
                engine, event, put_blocking=True, already_blocked=already_blocked)
            if trigger_batch is None:
                enqueue_trigger_batch(engine, items)
            else:
                trigger_batch.extend(items)
    except (AbilityFragmentError, BlockTransitionError, CombatRelationshipStateError) as exc:
        raise StateInvariantError(str(exc)) from exc
    return committed


def commit_engine_blocked_status(engine: Any, attacker: Any) -> bool:
    """Commit CR 702.22i simultaneously, retaining one v2 event per new status."""
    from .banding_model import band_member_ids
    from .unblocked_attacker_model import CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION

    state = engine.state
    combat = state.combat
    if state.unblocked_attacker_event_version != CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION:
        raise StateInvariantError("Blocked-status effects require their represented combat-state version")
    if not is_unblocked_attacker_after_declaration(combat, attacker, step=state.step):
        return False
    target = state.cards.get(attacker.object_id)
    if target is None or target.logical_object_id != attacker.logical_object_id:
        return False
    try:
        query = EngineBlockTransitionQuery(engine)
        sides = query.shared_combat()
        attacking = sides.attacking if sides is not None else (query.active_player(),)
        pending = []
        for oid in band_member_ids(combat, state.cards, target.object_id):
            member = state.cards[oid]
            if not current_attacker(combat, member) or member.controller not in attacking:
                raise CombatRelationshipStateError("Invalid current attacking band member")
            if oid in combat.blockers:
                continue
            participant = query.participant(oid)
            event = BlockTransitionEvent.create(
                turn_sequence=query.turn_sequence(), priority_epoch=query.priority_epoch(),
                active_player=query.active_player(), participants=(participant,), assignments=(),
                schema_version=2, shared_combat=sides,
            )
            pending.append((member, participant, event))
        with engine.transaction():
            for member, participant, _ in pending:
                if not commit_blocked_status(
                    combat, member, logical_object_id=participant.logical_object_id, step=state.step,
                ):
                    raise CombatRelationshipStateError("Attacking band changed during blocked effect")
            batch = []
            logged = []
            for member, _, event in pending:
                items, occurrences, refs = _block_transition_trigger_items(
                    engine, event, dispatch_group=False,
                )
                batch.extend(items)
                logged.append((member, event, occurrences, refs))
            from .rules import fight_block_group_draw
            if pending and fight_block_group_draw.observed(engine):
                # CR 702.22i: simultaneous blocked-status batch dispatches once.
                sources = tuple(engine._semantic_event_sources(zones={"battlefield"}))
                group_refs = fight_block_group_draw.dispatch(
                    engine, event_id=pending[0][2].transition_id, origin='blocked',
                    participants=fight_block_group_draw.participants_of(
                        tuple(participant for _, participant, _ in pending),
                    ),
                    sources=sources, trigger_batch=batch,
                )
                if group_refs:
                    first_member, first_event, first_occ, first_refs = logged[0]
                    logged[0] = (first_member, first_event, first_occ, [*first_refs, *group_refs])
            for member, event, occurrences, refs in logged:
                engine._log(
                    None, "combat.block_transition", f"{member.ref} became blocked.",
                    {"transition": event.to_dict(),
                     "trigger_occurrences": [value.occurrence_id for value in occurrences],
                     "semantic_trigger_refs": refs},
                    importance=2, changed_objects=[member.object_id],
                )
            enqueue_trigger_batch(engine, batch)
    except (AbilityFragmentError, BlockTransitionError, CombatRelationshipStateError) as exc:
        raise StateInvariantError(str(exc)) from exc
    return True


def commit_engine_unblocked_status(engine: Any, attacker: Any) -> bool:
    """Transition a blocked attacker to unblocked without removing its blockers from combat (CR 509.1h)."""
    from .unblocked_attacker_model import CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION

    state = engine.state
    combat = state.combat
    if state.unblocked_attacker_event_version != CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION:
        raise StateInvariantError("Unblocked-status effects require their represented combat-state version")
    if not is_blocked_attacker_after_declaration(combat, attacker, step=state.step):
        return False
    target = state.cards.get(attacker.object_id)
    if target is None or target.logical_object_id != attacker.logical_object_id:
        return False
    try:
        with engine.transaction():
            newly_detached = commit_unblocked_status(
                combat,
                target,
                logical_object_id=attacker.logical_object_id,
                step=state.step,
            )
            if newly_detached is None:
                return False
            engine._log(
                None,
                "combat.unblocked_status",
                f"{target.ref} became unblocked.",
                {
                    "attacker_object_id": target.object_id,
                    "attacker_ref": target.ref,
                    "detached_blocker_ids": list(newly_detached),
                },
                importance=2,
                changed_objects=[target.object_id, *newly_detached],
            )
    except CombatRelationshipStateError as exc:
        raise StateInvariantError(str(exc)) from exc
    return True


def prepare_block_keyword_trigger_resolution(
    engine: Any,
    item: Any,
) -> bool:
    """Resolve one typed occurrence and hand stack completion to the facade."""

    if item.semantic_key != BLOCK_KEYWORD_TRIGGER_SEMANTIC_KEY:
        return False
    context = item.context
    if not isinstance(context, Mapping) or context.get("event") != (
        "combat.block_transition"
    ):
        raise StateInvariantError(
            "A block-keyword trigger has malformed event context"
        )
    raw = context.get("block_keyword_trigger")
    try:
        occurrence = BlockKeywordTriggerOccurrence.from_dict(raw)
    except (TypeError, BlockTransitionError) as exc:
        raise StateInvariantError(str(exc)) from exc
    if (
        occurrence.controller != item.controller
        or occurrence.source.object_id != item.source_object_id
    ):
        raise StateInvariantError(
            "A block-keyword trigger no longer matches its stack identity"
        )
    try:
        resolve_block_keyword_trigger(engine, occurrence, stack_ref=item.ref)
    except BlockTransitionError as exc:
        raise StateInvariantError(str(exc)) from exc
    engine._begin_resolve_item(
        item,
        [],
        item.default_destination,
        note=f"Resolved typed {occurrence.kind.value} occurrence",
    )
    return True


__all__ = [
    "EngineBlockTransitionQuery",
    "commit_engine_block_declaration",
    "commit_engine_put_blocking",
    "commit_engine_blocked_status",
    "commit_engine_unblocked_status",
    "enqueue_block_transition_triggers",
    "prepare_block_keyword_trigger_resolution",
]
