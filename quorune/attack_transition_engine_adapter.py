from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from .declare_attack_cast_model import declare_attack_cast_version

from .ability_fragments import (
    AbilityFragmentError,
    CombatKeywordTriggerKind,
    canonical_ability_fragments,
    combat_keyword_trigger_specs,
)
from .attack_transition_model import (
    ATTACK_TRIGGER_KINDS,
    AttackKeywordTriggerOccurrence,
    AttackRecipient,
    AttackRecipientKind,
    AttackTransitionError,
    AttackTransitionParticipant,
    AttackTransitionQuery,
    build_attack_transition,
    derive_attack_keyword_trigger_occurrences,
)
from .attack_counter_triggers import (
    ATTACK_COUNTER_TRIGGER_SEMANTIC_KEY,
    AttackCounterTriggerOccurrence,
    AttackPlayerLifeSnapshot,
    PlayerLifeTotal,
    attack_counter_effect,
    attack_counter_trigger_stack_item,
    derive_attack_counter_trigger_occurrences,
)
from .attack_transition_resolution import (
    ATTACK_KEYWORD_TRIGGER_SEMANTIC_KEY,
    attack_keyword_trigger_stack_item,
    resolve_attack_keyword_trigger,
)
from .combat_relationship_state import (
    AttackDeclarationAssignment,
    CombatRelationshipStateError,
    commit_attack_declaration,
)
from .errors import StateInvariantError
from .mentor import (
    MENTOR_TRIGGER_SEMANTIC_KEY,
    MentorTriggerOccurrence,
    derive_mentor_trigger_occurrences,
    mentor_counter_effect,
    mentor_trigger_stack_item,
)
from .keyword_abilities import normalized_characteristic_keywords


class EngineAttackTransitionQuery(AttackTransitionQuery):
    """Narrow read-only adapter over the authoritative combat facade."""

    def __init__(self, engine: Any) -> None:
        self._engine = engine
        self._fragment_cache: dict[str, tuple[Any, ...]] = {}
        self._training_power_required: bool | None = None
        self._attacker_ids: tuple[str, ...] | None = None
        from .attack_batch_model import DECLARED_ATTACK_POWER_COVERAGE

        self._declared_power_required = any(
            DECLARED_ATTACK_POWER_COVERAGE in program.coverage
            for program in engine.semantics.programs_for_event("creature.attacks")
        )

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
            raise AttackTransitionError(
                "An attack transition requires an active player"
            )
        return active

    def attacker_object_ids(self) -> Sequence[str]:
        if self._attacker_ids is None:
            self._attacker_ids = tuple(self._engine.state.combat.attackers)
        return self._attacker_ids

    def trigger_source_object_ids(self) -> Sequence[str]:
        from .rules.team_combat import TeamCombat
        sides = TeamCombat.read(self._engine)
        return tuple(card.object_id for _, card in sides.controllers(self._engine, sides.attacking)
                     if not card.phased_out and self.participant(card.object_id).trigger_specs)

    def _attacking_controllers(self):
        sides = self.shared_combat()
        return sides.attacking if sides else (self.active_player(),)

    def _fragments(self, object_id: str) -> tuple[Any, ...]:
        cached = self._fragment_cache.get(object_id)
        if cached is not None:
            return cached
        card = self._engine.state.cards.get(object_id)
        if (
            card is None
            or card.zone != "battlefield"
            or card.phased_out
            or card.controller not in self._attacking_controllers()
        ):
            raise AttackTransitionError(
                "Every attack-transition participant must be a current "
                "active-player permanent"
            )
        try:
            fragments = canonical_ability_fragments(
                self._engine._effective_card_data(card).get(
                    "ability_fragments", ()
                )
            )
        except AbilityFragmentError as exc:
            raise AttackTransitionError(str(exc)) from exc
        self._fragment_cache[object_id] = fragments
        return fragments

    def _requires_training_power_snapshot(self) -> bool:
        if self._training_power_required is None:
            self._training_power_required = any(
                spec.kind is CombatKeywordTriggerKind.TRAINING
                for object_id in self.attacker_object_ids()
                for spec in combat_keyword_trigger_specs(
                    self._fragments(object_id)
                )
            )
        return self._training_power_required

    def player_life_snapshot(self) -> AttackPlayerLifeSnapshot:
        return AttackPlayerLifeSnapshot(
            tuple(
                PlayerLifeTotal(
                    player=seat,
                    life=self._engine.state.players[seat].life,
                )
                for seat in self._engine.active_seats
            )
        )

    def participant(self, object_id: str) -> AttackTransitionParticipant:
        card = self._engine.state.cards.get(object_id)
        if (
            card is None
            or card.zone != "battlefield"
            or card.phased_out
            or card.controller not in self._attacking_controllers()
        ):
            raise AttackTransitionError(
                "Every attack-transition participant must be a current "
                "active-player permanent"
            )
        effective = self._engine._effective_card_data(card)
        card_types, _subtypes, _supertypes = self._engine._type_parts(
            str(effective.get("type_line") or "")
        )
        fragments = self._fragments(object_id)
        trigger_specs = tuple(
            spec
            for spec in combat_keyword_trigger_specs(fragments)
            if spec.kind in ATTACK_TRIGGER_KINDS
        )
        return AttackTransitionParticipant(
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            reference=card.ref,
            controller=card.controller,
            is_creature="creature" in card_types and "battle" not in card_types,
            trigger_specs=trigger_specs,
            keywords=tuple(normalized_characteristic_keywords(effective)),
            power=(
                self._engine._numeric_stat(card.object_id, "power")
                if card.object_id in self.attacker_object_ids()
                and (
                    self._declared_power_required
                    or self._requires_training_power_snapshot()
                    or any(
                        spec.kind is CombatKeywordTriggerKind.MENTOR
                        for spec in trigger_specs
                    )
                )
                else None
            ),
        )

    def recipient(self, attacker_object_id: str) -> AttackRecipient:
        context = self._engine.state.combat.attack_target_context.get(
            attacker_object_id
        )
        if not isinstance(context, Mapping):
            raise AttackTransitionError(
                "Every declared attacker requires public recipient context"
            )
        from .combat_relationship_state import sealed_attack_recipient
        target = self._engine.state.combat.attackers.get(attacker_object_id)
        if not sealed_attack_recipient(self._engine, attacker_object_id, target, context):
            raise AttackTransitionError("Stale attack recipient")
        expected = {"target", "kind", "defending_player"}
        if context.get("kind") != "player":
            expected.add("logical_object_id")
        if context.get("kind") == "battle" and "battle_controller" in context:
            battle = self._engine._battle_for_attack_target(context.get("target"))
            if battle is None or battle.controller != context["battle_controller"]:
                raise AttackTransitionError("Battle controller changed during declaration")
            expected.add("battle_controller")
            if context.get("dual") == "yes":
                expected.add("dual")
        if set(context) != expected:
            raise AttackTransitionError(
                "Attack recipient context has a closed field set"
            )
        try:
            kind = AttackRecipientKind(str(context["kind"]))
        except ValueError as exc:
            raise AttackTransitionError(
                "Unsupported attack-recipient kind"
            ) from exc
        return AttackRecipient(
            kind=kind,
            reference=context["target"],
            defending_player=context["defending_player"],
            logical_object_id=context.get("logical_object_id"),
        )


def commit_engine_attack_declaration(
    engine: Any,
    *,
    controller: str,
    chosen: Sequence[tuple[Any, Mapping[str, str]]],
    bands: tuple = (),
) -> tuple[AttackDeclarationAssignment, ...]:
    """Adapt validated card/recipient pairs to the relationship owner."""

    assignments = tuple(
        AttackDeclarationAssignment(
            attacker_object_id=card.object_id,
            target=details["target"],
            target_kind=details["kind"],
            defending_player=details["defending_player"],
            target_logical_object_id=details.get("logical_object_id"),
        )
        for card, details in chosen
    )
    try:
        return commit_attack_declaration(
            engine.state.combat,
            engine.state.cards,
            controller=controller,
            assignments=assignments,
            bands=bands,
            capture_declared_players=declare_attack_cast_version(
                getattr(engine.state, 'declare_attack_cast_version', None)) == 1,
        )
    except CombatRelationshipStateError as exc:
        raise StateInvariantError(str(exc)) from exc


def _begin_attack_event_discovery(engine, event, trigger_batch):
    """Discover declaration observers and collect sources for individual attack events."""
    from .rules.attack_declaration_mana import dispatch_player_attack_declaration
    from .rules.attacking_card_entry import graveyard_attacking_entry_sources
    from .rules.main_phase_combat_runtime import append_entry_next_attack_untap

    battlefield = tuple(engine._semantic_event_sources(zones={"battlefield"}))
    sources = (*battlefield, *graveyard_attacking_entry_sources(engine, event.active_player))
    declaration_refs = dispatch_player_attack_declaration(
        engine, event, receivers=battlefield, trigger_batch=trigger_batch,
    )
    return sources, (*declaration_refs, *append_entry_next_attack_untap(engine, event, trigger_batch))


def _declared_attacker_contexts(engine, members):
    """Capture conditional attack facts while each declared incarnation is still present."""
    from .rules.qualified_attacks import (
        NO_OTHER_DINOSAUR_CAPABILITY, NO_OTHER_DINOSAUR_FIELD,
        attack_characteristic_context, controlled_dinosaur_ids,
    )
    from .saddle import is_saddled

    characteristic_contexts = {}
    observe_dinosaurs = any(
        NO_OTHER_DINOSAUR_CAPABILITY in program.capability_dependencies
        for program in engine.semantics.programs_for_event("creature.attacks")
    )
    dinosaur_ids = {}
    saddled_attackers = set()
    for member, _recipient in members:
        card = engine.state.cards.get(member.object_id)
        if card is None or (card.ref, card.logical_object_id) != (member.reference, member.logical_object_id):
            raise AttackTransitionError("A declared attacker changed incarnation during capture")
        characteristic_contexts[member.object_id] = attack_characteristic_context(engine, card)
        if observe_dinosaurs:
            if card.controller not in dinosaur_ids:
                dinosaur_ids[card.controller] = controlled_dinosaur_ids(engine, card.controller)
            if not dinosaur_ids[card.controller].difference((card.object_id,)):
                characteristic_contexts[member.object_id][NO_OTHER_DINOSAUR_FIELD] = True
        if is_saddled(card):
            saddled_attackers.add(member.object_id)
    return characteristic_contexts, saddled_attackers


def attack_transition_stack_items(engine: Any) -> tuple[Any, ...]:
    """Seal the attack declaration and return its represented stack items."""

    try:
        query = EngineAttackTransitionQuery(engine)
        event = build_attack_transition(query)
        if event is None:
            return ()
        from .rules.attack_batches import declared_attack_groups, seal_attack_declaration
        from .saddle import SADDLED_ATTACK_FIELD

        groups = declared_attack_groups(event)
        members = tuple(groups.members())
        monarch = engine.state.monarch
        from .rules.attack_batches import attacks_current_monarch
        from .rules.monarch_capability_shapes import EQUIPMENT_MONARCH_CAPABILITY, MONARCH_ATTACK_FIELD

        observe_monarch = any(
            EQUIPMENT_MONARCH_CAPABILITY in program.capability_dependencies
            for program in engine.semantics.programs_for_event("creature.attacks")
        )
        characteristic_contexts, saddled_attackers = _declared_attacker_contexts(engine, members)
        occurrences = derive_attack_keyword_trigger_occurrences(event)
        mentor_occurrences = derive_mentor_trigger_occurrences(event)
        counter_occurrences = derive_attack_counter_trigger_occurrences(
            event,
            query.player_life_snapshot(),
        )
        stack_items = []
        from .rules.delayed_counter_shapes import collect_monarch_attacks

        collect_monarch_attacks(engine, event, members, monarch, stack_items)
        for occurrence in occurrences:
            ref = engine._next_ref("S")
            stack_items.append(
                attack_keyword_trigger_stack_item(
                    occurrence,
                    ref=ref,
                    stack_id=engine._stable_runtime_id("stack", ref),
                    visibility=engine.seats,
                )
            )
        for occurrence in mentor_occurrences:
            ref = engine._next_ref("S")
            stack_items.append(
                mentor_trigger_stack_item(
                    occurrence,
                    ref=ref,
                    stack_id=engine._stable_runtime_id("stack", ref),
                    visibility=engine.seats,
                )
            )
        for occurrence in counter_occurrences:
            ref = engine._next_ref("S")
            stack_items.append(
                attack_counter_trigger_stack_item(
                    occurrence,
                    ref=ref,
                    stack_id=engine._stable_runtime_id("stack", ref),
                    visibility=engine.seats,
                )
            )
        semantic_trigger_refs: list[str] = []
        from .ring_triggers import ring_attack_stack_items
        stack_items.extend(ring_attack_stack_items(engine, event))
        from .attack_batch_model import ATTACK_BATCH_CONTEXT
        from .qualified_attack_model import ATTACK_RECIPIENT_KIND_FIELD
        declaration_context = ({ATTACK_BATCH_CONTEXT:seal_attack_declaration(groups, characteristic_contexts)}
            if any(characteristic_contexts.values()) else {})
        from .rules.eminence_event_sources import command_attack_sources

        semantic_sources, declaration_refs = _begin_attack_event_discovery(engine, event, stack_items)
        declared_sources = (*semantic_sources, *command_attack_sources(engine))
        semantic_trigger_refs.extend(declaration_refs)
        # Discovery may change the live battlefield. The completed declaration
        # still identifies each original attacker and its original recipient.
        for source, recipient in members:
            semantic_trigger_refs.extend(
                engine._dispatch_semantic_event(
                    "creature.attacks",
                    {
                        "event_id": event.transition_id,
                        "card": source.reference,
                        "defender": recipient.reference,
                        "defending_player": recipient.defending_player,
                        "controller": source.controller,
                        "types": ["creature"],
                        "keywords": list(source.keywords),
                        "attacking_alone": len(groups.assignments) == 1,
                        "attacker_count": len(groups.assignments),
                        "attack_transition": event.to_dict(),
                        **({SADDLED_ATTACK_FIELD: True} if source.object_id in saddled_attackers else {}),
                        **({MONARCH_ATTACK_FIELD: True}
                           if observe_monarch and attacks_current_monarch(recipient, monarch) else {}),
                        **characteristic_contexts[source.object_id],
                        **declaration_context,
                        **({ATTACK_RECIPIENT_KIND_FIELD: recipient.kind.value} if declaration_context else {}),
                    },
                    sources=declared_sources,
                    trigger_batch=stack_items,
                )
            )
        from .rules.attacking_opponent_library_exile import dispatch_player_or_walker_attacked

        semantic_trigger_refs.extend(dispatch_player_or_walker_attacked(engine, event, semantic_sources, stack_items))
        _dispatch_direct_player_attacks(engine, groups, semantic_sources, stack_items, semantic_trigger_refs)
        from .rules.attack_trigger_copy import append_attack_trigger_observers

        append_attack_trigger_observers(engine, event, stack_items, semantic_sources)
    except (AbilityFragmentError, AttackTransitionError) as exc:
        raise StateInvariantError(str(exc)) from exc
    engine._log(
        None,
        "combat.attack_transition",
        (
            f"Completed {len(event.assignments)} attack declaration(s) and "
            "created "
            f"{len(stack_items)} "
            "represented "
            "trigger(s)."
        ),
        {
            "transition": event.to_dict(),
            "trigger_occurrences": [
                occurrence.occurrence_id for occurrence in occurrences
            ]
            + [
                occurrence.occurrence_id
                for occurrence in mentor_occurrences
            ]
            + [
                occurrence.occurrence_id
                for occurrence in counter_occurrences
            ],
            "semantic_trigger_refs": semantic_trigger_refs,
        },
        importance=2,
        changed_objects=[
            participant.object_id for participant in event.participants
        ],
    )
    from .semantic_runtime.static_control_01_runtime import collect_nerd_rage_attack_triggers
    stack_items.extend(collect_nerd_rage_attack_triggers(engine, event))
    return tuple(stack_items)


def _controller_matches_occurrence(item: Any, occurrence_controller: str) -> bool:
    """Allow cross-controller resolution only for explicit stack copies (CR 707.10)."""
    if item.controller == occurrence_controller:
        return True
    context = getattr(item, "context", None)
    return getattr(item, "kind", None) == "triggered_ability_copy" or (
        isinstance(context, Mapping) and bool(context.get("copied_from_stack"))
    )


def prepare_attack_keyword_trigger_resolution(
    engine: Any,
    item: Any,
) -> bool:
    """Resolve one typed attack occurrence through the engine facade."""

    if item.semantic_key == ATTACK_COUNTER_TRIGGER_SEMANTIC_KEY:
        context = item.context
        if not isinstance(context, Mapping) or context.get("event") != (
            "combat.attack_transition"
        ):
            raise StateInvariantError(
                "An attack-counter trigger has malformed event context"
            )
        try:
            occurrence = AttackCounterTriggerOccurrence.from_dict(
                context.get("attack_counter_trigger")
            )
        except (TypeError, AttackTransitionError) as exc:
            raise StateInvariantError(str(exc)) from exc
        if (
            not _controller_matches_occurrence(item, occurrence.controller)
            or occurrence.source.object_id != item.source_object_id
        ):
            raise StateInvariantError(
                "An attack-counter trigger no longer matches its stack identity"
            )
        source = engine.state.cards.get(occurrence.source.object_id)
        source_available = (
            source is not None
            and source.zone == "battlefield"
            and not source.phased_out
            and source.logical_object_id == occurrence.source.logical_object_id
        )
        engine._begin_resolve_item(
            item,
            [attack_counter_effect(source.ref)] if source_available else [],
            item.default_destination,
            note=(
                f"Resolved typed {occurrence.kind.value} occurrence"
                if source_available
                else (
                    f"Resolved typed {occurrence.kind.value} occurrence with "
                    "unavailable source"
                )
            ),
        )
        return True
    if item.semantic_key == MENTOR_TRIGGER_SEMANTIC_KEY:
        context = item.context
        if not isinstance(context, Mapping) or context.get("event") != (
            "combat.attack_transition"
        ):
            raise StateInvariantError(
                "A Mentor trigger has malformed event context"
            )
        try:
            occurrence = MentorTriggerOccurrence.from_dict(
                context.get("mentor_trigger")
            )
        except (TypeError, AttackTransitionError) as exc:
            raise StateInvariantError(str(exc)) from exc
        if (
            not _controller_matches_occurrence(item, occurrence.controller)
            or occurrence.source.object_id != item.source_object_id
        ):
            raise StateInvariantError(
                "A Mentor trigger no longer matches its stack identity"
            )
        engine._begin_resolve_item(
            item,
            [mentor_counter_effect()],
            item.default_destination,
            note="Resolved typed Mentor occurrence",
        )
        return True
    if item.semantic_key != ATTACK_KEYWORD_TRIGGER_SEMANTIC_KEY:
        return False
    context = item.context
    if not isinstance(context, Mapping) or context.get("event") != (
        "combat.attack_transition"
    ):
        raise StateInvariantError(
            "An attack-keyword trigger has malformed event context"
        )
    try:
        occurrence = AttackKeywordTriggerOccurrence.from_dict(
            context.get("attack_keyword_trigger")
        )
    except (TypeError, AttackTransitionError) as exc:
        raise StateInvariantError(str(exc)) from exc
    if (
        not _controller_matches_occurrence(item, occurrence.controller)
        or occurrence.source.object_id != item.source_object_id
    ):
        raise StateInvariantError(
            "An attack-keyword trigger no longer matches its stack identity"
        )
    try:
        resolve_attack_keyword_trigger(
            engine,
            occurrence,
            stack_ref=item.ref,
            controller=item.controller,
        )
    except AttackTransitionError as exc:
        raise StateInvariantError(str(exc)) from exc
    engine._begin_resolve_item(
        item,
        [],
        item.default_destination,
        note=f"Resolved typed {occurrence.kind.value} occurrence",
    )
    return True


__all__ = [
    "EngineAttackTransitionQuery",
    "attack_transition_stack_items",
    "commit_engine_attack_declaration",
    "prepare_attack_keyword_trigger_resolution",
]


def _dispatch_direct_player_attacks(engine, groups, semantic_sources, stack_items, semantic_trigger_refs):
    from .attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT
    from .rules.attack_batches import direct_player_attack_facts

    if direct_programs := engine.semantics.programs_for_event(DIRECT_PLAYER_ATTACK_EVENT):
        from .rules.opponent_attack_treasure_trigger import (
            is_opponent_attack_treasure_program,
            qualifying_attacking_players,
        )
        from .team import TeamLedger

        has_opp_treasure = any(is_opponent_attack_treasure_program(program) for program in direct_programs)
        only_opp_treasure = has_opp_treasure and all(
            is_opponent_attack_treasure_program(program) for program in direct_programs
        )
        ledger = TeamLedger.read(engine.state) if has_opp_treasure else None
        qualifying_by_controller = (
            {
                ctrl: frozenset(qualifying_attacking_players(groups, controller=ctrl, team_ledger=ledger))
                for ctrl in {getattr(src, "controller", None) for src in semantic_sources}
                if type(ctrl) is str and ctrl
            }
            if ledger is not None
            else {}
        )
        for facts in direct_player_attack_facts(groups, getattr(engine.state, "initiative", None)):
            attacker = facts.get("player")
            defender = facts.get("defender")
            if only_opp_treasure and ledger is not None:
                scoped_sources = tuple(
                    src
                    for src in semantic_sources
                    if attacker in qualifying_by_controller.get(getattr(src, "controller", None), ())
                    and ledger.are_opponents(getattr(src, "controller", None), defender)
                )
                if not scoped_sources:
                    continue
            else:
                scoped_sources = semantic_sources
            semantic_trigger_refs.extend(engine._dispatch_semantic_event(
                DIRECT_PLAYER_ATTACK_EVENT, facts, sources=scoped_sources, trigger_batch=stack_items,
            ))
