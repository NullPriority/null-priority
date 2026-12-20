from __future__ import annotations
from .characteristic_read_frames import (
    CharacteristicReadHost,
    characteristic_read_frame, characteristic_read_method, read_characteristic_field, read_characteristic_fields,
    release_characteristic_reads,
)

from .target_source import stack_targeting_source
from .entry_copy import copiable_oracle_id
from .evoke import evoke_sacrifice_effects
from .rules.enlist import enlist_offer_rows,prepare_enlist_costs,commit_enlist_costs,enlist_trigger_items
from .rules.exert import exert_offer_rows,prepare_exert_costs,commit_exert_costs

import copy
import hashlib
import random
import uuid
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Iterable, Iterator, Mapping, Sequence

if TYPE_CHECKING:
    from .cost_payments import ManaCostPayment

from .abilities import (
    ActivatedAbility,
)
from .aura import (
    complete_aura_entry_choice,
    EnchantSpec,
    simple_aura_attachment_is_legal,
)
from .ability_fragment_host import AbilityFragmentHostMixin
from .ability_fragments import (
    declaration_cost_specs,
)
from .carddb import CardDatabase, CardRecord
from .casting_cost_host import CastingCostHostMixin
from .compiled_cast_lifecycles import (
    compiled_fixed_cast_lifecycle_spec,
)
from .cast_lifecycles import (
    fixed_cast_lifecycle_resolution_destination,
    FixedCastLifecycleKind,
)
from .card_programs.validation import (
    canonical_program_fingerprint,
    program_source_is_current,
)
from .rules.activation_costs import activation_choice_candidates
from .rules.spell_self_exile import conditional_terminal_spell_destination
from .characteristic_evaluation import (
    type_parts,
)
from .characteristic_evaluation_host import CharacteristicEvaluationHostMixin
from .combat import (
    LIFELINK,
    assigns_in_damage_step,
    first_strike_step_required,
    normalized_keywords,
    ordinary_second_step_combatants,
)
from . import defender
from . import menace
from .combat_damage_assignment import CombatDamageAssignmentError, build_combat_damage_assignment_proposal
from .combat_damage_engine_adapter import (
    EngineCombatDamageQuery,
    current_combat_damage_actors,
    current_combat_damage_proposal,
    current_combat_damage_snapshot,
)
from .combat_damage_snapshot import CombatDamageSnapshot
from .combat_damage_sequence import (
    CombatDamageAnnouncement,
    CombatDamageAssignmentSequence,
    CombatDamageSequenceError,
)
from . import block_transition_engine_adapter as block_triggers
from . import attack_transition_engine_adapter as attack_transitions
from .combat_relationship_state import remove_combat_relationships
from . import control_history
from . import control_effects
from .counter_placement import (
    CounterPlacementError,
    place_counters_on_controlled_subtype,
    place_counters_on_refs,
)
from .counter_state import (
    CounterChange,
    CounterStateError,
    commit_counter_changes,
    plan_counter_changes,
)
from .crew import (
    CrewAbilityError,
    CrewCandidate,
    crew_candidates as current_crew_candidates,
    pay_crew_cost,
)
from .combat_constraints import (
    DeclarationConstraintError,
    DeclarationProblem,
    DeclarationRequirement,
    DeclarationRestriction,
    DeclarationSearchLimitError,
)
from .commander import initial_commander_state
from .commander_zones import (
    CommanderZoneError,
    pending_commander_zone_state_choices,
)
from .declaration_costs import DeclarationCost
from .declaration_condition_runtime import fixed_declaration_condition_verdict
from .declaration_requirement_runtime import (
    typed_attacker_requirements,
    typed_attacker_block_requirements,
    typed_blocker_requirements,
)
from .declaration_restrictions import (
    DeclarationBattlefieldCondition,
    DeclarationCombatCondition,
    DeclarationCondition,
    DeclarationConditionPlayer,
    DeclarationObjectPredicate,
    DeclarationRestrictionTemplate,
    DeclarationSharedSubtypeCondition,
    DeclarationTurnHistoryCondition,
)
from .rules.block_prohibitions import block_prohibition_verdict
from .rules.block_as_though import blocker_tap_allows_block
from .rules.temporary_declaration_restrictions import (
    current_declaration_restrictions,
)
from .damage import (
    combat_damage_proposals,
    DamageError,
    resolve_damage_batch,
)
from .damage_results import (
    consume_deathtouch_damage_checks,
)
from .drawing import (
    begin_draw_batch,
    begin_draw_sequence,
    commit_unreplaced_draws,
    complete_draw_decision,
    DrawnCardAction,
    DrawError,
    QueuedDraw,
    resume_after_draw,
)
from .trigger_processing import (
    begin_pending_trigger_batch,
    begin_trigger_target_selection,
    collect_trigger_items,
    collect_ward_occurrences,
    complete_trigger_order_decision,
    enqueue_trigger_batch,
    pin_player_departure_trigger_facts,
    TriggerProcessingHostMixin,
)
from .trigger_discovery import (
    dispatch_semantic_event,
    semantic_event_condition_matches,
    semantic_intervening_condition_matches,
    semantic_event_matches,
    semantic_event_value,
)
from .discard_effect_origin import DiscardEffectOrigin
from .zone_trigger_events import (
    cost_transition_kind,
    uniform_transition_kind_map,
    ZoneChangeOccurrence,
    ZoneTransitionKind,
)
from .zone_transition_model import ZoneDepartureSnapshot
from .zone_transitions import ZoneTransitionOwner
from .turn_priority_owner import TurnPriorityDecisionOwner
from .turn_step_owner import TURN_STEPS, TurnStepOwner
from .selection.targeting import TargetSelectionOwnerMixin
from .selection import copy_targets as copy_target_selection
from .selection.searching import HiddenSearchOwnerMixin
from .selection.apnap import (
    AffectedActionSubject,
    ApnapChoiceOwnerMixin,
    MultiObjectProcessingMode,
    RESOLVED_RELATIVE_ORDER_CONTEXT,
    declare_action_processing,
    read_resolved_relative_action_order,
)
from .selection.storm import SPELL_COPY_TRIGGER_KEYS, StormTargetChoiceOwnerMixin
from .selection.exile_cast import OneShotExileCastChoiceOwnerMixin
from .selection.public_choice import PublicChoiceOwnerMixin
from . import turn_counter_coordination
from .impulse_access import temporary_play_permission_for_view
from .rules.ward_experience import ward_price_on_resolution
from .opponent_library_exile import current_opponent_library_exile_play_permission, opponent_library_exile_spend_context
from . import untap_step_coordination
from . import haste
from .combat_evasion_engine_adapter import engine_combat_evasion_verdict
from .errors import GameRuleError, StateInvariantError
from .shortcut_priority import observed_repeat_owns_rollback
from .entry_counter_coordination import (
    prepare_resolving_entry_replacement,
)
from .deck import DeckDefinition
from .commander_cast_counts import command_zone_tax
from .mana import (
    ManaMode,
    ManaPlanError,
    ManaSource,
    auto_plan_payment,
)
from .maximum_hand_size import effective_maximum_hand_size
from .mana_restrictions import (
    mana_restriction_allows,
    spell_mana_spend_context,
)
from .mana_provenance import (
    clear_step_mana,
    mana_provenance_lots,
    ManaProvenanceError,
    ManaProvenanceHostMixin,
)
from .mana_activation import complete_mana_activation, complete_mana_plan_activations
from .mana_ability_runtime import (
    mana_modes_for_ability,
    mana_output_for_ability,
)
from .mana_source_discovery import available_mana_sources
from .mana_undo import (
    clear_mana_undo_stack,
    priority_actions_with_mana_undo,
)
from .tap_state import tap_declared_attackers
from .stack_counter import (
    counter_stack_item,
    stack_item_can_be_countered,
)
from .stack_resolution import (
    arbiter_resolution_effects,
    arbiter_resolution_program_key, complete_stack_resolution, prepare_resolving_stack_effects,
    trusted_generic_empty_resolution,
)
from . import spell_copy_engine_adapter as copy_events
from .library_order_model import LibraryArrivalOrder
from .model import (
    CardInstance,
    Event,
    GameConfig,
    GameState,
    GoadDesignation,
    PlayerState,
    StackItem,
    TurnEntry,
    TurnHistory,
    TurnHistoryEvent,
    TurnHistoryEventKind,
    YieldPolicy,
)
from .turn_history import (
    record_committed_land_play,
    opponent_was_dealt_damage_this_turn, reset_turn_history,
    record_creature_attack_history,
)
from .object_query import exact_numeric_characteristic
from .permissions import AuthorizedCommand, CapabilityManager, PermissionDenied
from .protection import (
    ProtectionSource,
    ProtectionVerdict,
    protection_verdict,
    source_characteristics_for_ref,
)
from .target_protection import TargetProtectionVerdict
from .target_protection_engine_adapter import (
    target_protection_verdict_for_row,
)
from .replacement_decisions import (
    apply_effect_with_replacement_choice,
    complete_replacement_order_choice,
    issue_combat_damage_replacement_choice,
)
from .replacement_effects import ReplacementChoiceRequired
from .replacement.immutable import FrozenMap, thaw_value
from .rules.casting import (
    build_cast_proposal,
    CastProposalError,
    CastProposalRequest,
    commit_cast,
)
from .rules.activation import (
    ActivationProposalError,
    ActivationProposalRequest,
    activation_condition_status,
    activation_availability,
    activated_abilities,
    build_activation_proposal,
    builtin_activation_resolution,
    commit_activation,
    is_builtin_activation_semantic,
)
from .rules.action_catalog import build_priority_action_catalog
from .rules.protected_attack_payments import (
    declaration_mana_cost,
    protected_attack_payment_costs,
    source_controls_planeswalker,
    offered_attack_declaration_costs,
    LockedDeclarationPayment, commit_declaration_life_payment, pay_locked_declaration,
)
from .cast_event_type_model import physical_card_event_context
from .rules.event_subscriptions import LAND_PLAY_EVENT
from .rules.reflexive_triggers import dynamic_reflexive_effects
from .rules.land_play_permissions import (
    consume_land_play_permission,
    land_play_face_type_line,
    land_play_timing_matches,
    land_play_timing_window,
    resolving_land_play_response,
    selected_land_play_permission,
)
from .rules.zone_action_permissions import (
    compiled_land_play_permission,
    compiled_zone_cast_permission,
)
from .semantics import SemanticProgram, SemanticRegistry
from .semantic_runtime.action_permissions import (
    ActionPermissionKind,
    controller_has_action_permission,
)
from .semantic_runtime.casting_activation_metadata import (
    active_loyalty_cost_modifiers,
)
from .semantic_runtime.combat_metadata import active_goading_players, active_goad_prohibitions
from .semantic_runtime import (
    AddManaIntent,
    AddSubtypeIntent,
    ChooseOneRestBottomRandomIntent,
    CounterStackIntent,
    CopyControlledTokensIntent,
    CopyStackItemIntent,
    CreateTokenIntent,
    EliminatePlayersIntent,
    IntentPlan,
    LifeChangeIntent,
    MoveObjectsSimultaneouslyIntent,
    MoveLibraryCardsToBottomIntent,
    PayManaCostIntent,
    PayLifeIntent,
    PlaceCountersIntent,
    RecordChoiceIntent,
    RecordZoneMoveIntent,
    ReturnCardsToLibraryTopIntent,
    ReorderLibraryTopIntent,
    RetargetStackItemIntent,
    RevealLibraryCardsIntent,
    SemanticNodeError,
    semantic_source_context,
    SetCardDesignationIntent,
    ShuffleLibraryIntent,
    ZoneMoveIntent,
    ProliferateIntent,
    default_semantic_interpreter,
    execute_intent_plan,
    draw_resolution_batch,
    PreparedZoneChange,
    prepare_draw_resolution,
    prepare_stack_resolution_effect,
    typed_entry_life_payment_amount,
)
from .semantic_choices import (
    ChoiceObjectView,
    ChoiceStackView,
    SemanticChoiceContext,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
    SnapshotSemanticChoiceQuery,
    default_semantic_choice_registry,
)
from .card_overrides import normalize_game_record_v3_effect
from .semantic_choices.engine_coordination import (
    SemanticChoiceCoordinationMixin,
)
from .semantic_choices.intent_host import SemanticChoiceIntentHostMixin
from .semantic_runtime.values import resolve_semantic_value
from .state_based_actions import (
    ObjectSnapshot,
    PermanentSnapshot,
)
from .state_based_execution import (
    StateBasedPriorityCheck,
    WorldTimestampChanges,
    commit_game_draw,
    commit_game_win,
    prepare_state_based_pass,
    invalidate_state_based_object_candidates, state_based_object_candidates, state_based_object_read_scope,
    synchronize_principal_state, commit_principal_pass,
    commit_state_based_counter_removals,
    commit_state_based_zone_and_attachment_changes,
    prepare_state_based_execution,
    permanent_sba_snapshots,
)
from .targets import (
    TargetGroup,
    TargetPlan,
    available_modes,
    mode_effects,
    target_plan,
)
from .target_characteristics import TargetCharacteristicSnapshot
from .target_predicates import (
    TargetPredicateError,
    target_predicate_matches,
)
from .relative_power_target import (
    pin_host_relative_power_source_departures,
)
from .token_creation import TokenCreationError, create_tokens
from .util import (
    normalize_mana_bundle,
    parse_mana_symbols,
    pay_mana_from_pool,
    stable_json,
    unique_preserving_order,
)

PUBLIC_ZONES = {"battlefield", "graveyard", "exile", "command", "stack"}
HIDDEN_ZONES = {"hand", "library"}


def _stack_mode_effects(
    target_schema: Mapping[str, Any],
    item: StackItem,
) -> list[dict[str, Any]]:
    return mode_effects(
        target_schema,
        item.modes,
        target_groups=(
            item.context.get("target_groups")
            or item.context.get("target_groups_current")
            or {}
        ),
    )


@dataclass(slots=True)
class ActionResult:
    ok: bool
    summary: str
    event_ids: list[int]
    state_changed: bool = True
    warnings: list[str] | None = None


class CommanderEngine(
    AbilityFragmentHostMixin,
    CharacteristicEvaluationHostMixin,
    CastingCostHostMixin,
    ManaProvenanceHostMixin,
    TriggerProcessingHostMixin,
    TargetSelectionOwnerMixin,
    HiddenSearchOwnerMixin,
    ApnapChoiceOwnerMixin,
    StormTargetChoiceOwnerMixin,
    OneShotExileCastChoiceOwnerMixin,
    PublicChoiceOwnerMixin,
    SemanticChoiceCoordinationMixin,
    SemanticChoiceIntentHostMixin,
):
    """Authoritative multiplayer Commander kernel.

    Pilots receive capability-scoped strategic decisions.  Card-text resolution
    is a separate arbiter role and may be cached as generic semantic programs.
    The split is deliberate: a future graphical/network client can authenticate
    seats and route the same command envelopes without granting players direct
    mutation access to game state.
    """

    def __init__(
        self,
        card_db: CardDatabase,
        state: GameState,
        semantics: SemanticRegistry | None = None,
    ):
        self.card_db = card_db
        self.state = state
        self.semantics = semantics or SemanticRegistry()
        self.permissions = CapabilityManager(self.state)
        self.turn_priority = TurnPriorityDecisionOwner(self)
        self.turn_steps = TurnStepOwner(self)
        self._semantic_trust_cache: dict[tuple[object, ...], bool] = {}
        self._current_semantic_trust_cache: dict[tuple[object, ...], bool] = {}
        self._semantic_trust_catalog_versions: set[tuple] = set()
        self._assert_invariants()

    def semantic_program_is_current_trusted(
        self,
        program: SemanticProgram | None,
    ) -> bool:
        if program is None or program.trust_level != "trusted":
            return False
        if ("continuous.control.fixed_resolution" in program.capability_dependencies
                and self.state.control_history_version != control_history.CONTROL_HISTORY_VERSION):
            return False
        from .spell_resolution_name_codec import has_required_spell_name_history
        if not has_required_spell_name_history(self.state, program.capability_dependencies):
            return False
        # Detached reads use their own state for the history checks above.
        # The catalog and program caches belong to the engine.
        cache_owner = self
        while isinstance(cache_owner, CharacteristicReadHost):
            cache_owner = cache_owner.original
        catalog_version = self.card_db.trust_cache_version() if type(self.card_db) is CardDatabase else None
        versions = cache_owner._semantic_trust_catalog_versions
        # Command and projection threads keep separate catalog snapshots.
        if catalog_version is not None and catalog_version not in versions:
            if len(versions) >= 8:
                versions.clear()
                cache_owner._current_semantic_trust_cache.clear()
                cache_owner._semantic_trust_cache.clear()
            versions.add(catalog_version)
        membership = getattr(self.semantics, "indexed_program_identity", None)
        indexed = membership(program) if membership is not None else None
        current_cache_key = None
        if indexed is not None:
            current_cache_key = (indexed, id(self.card_db), program.oracle_id, program.key)
        else:
            current_programs = self.semantics.programs_for_oracle(program.oracle_id or "")
            if next((row for row in current_programs if row.key == program.key), None) is program:
                current_cache_key = (id(self.semantics), id(self.card_db), program.key,
                                     tuple(sorted((row.key, id(row)) for row in current_programs)))
        if catalog_version is None:
            current_cache_key = None
        elif current_cache_key is not None:
            current_cache_key = (catalog_version, *current_cache_key)
            cached = cache_owner._current_semantic_trust_cache.get(current_cache_key)
            if cached is not None:
                return cached
        program_hash = hashlib.sha256(
            stable_json(program.to_dict()).encode("utf-8")
        ).hexdigest()
        card_fingerprint = canonical_program_fingerprint(
            self.semantics, program
        )
        if card_fingerprint is None:
            if not self.semantics.is_runtime_handler_compatibility_program(
                program
            ):
                return False
            card_fingerprint = f"runtime-compatibility:{program.key}"
        cache_key = (catalog_version, program.key, program_hash, card_fingerprint)
        cached = cache_owner._semantic_trust_cache.get(cache_key) if catalog_version is not None else None
        if cached is not None:
            if current_cache_key is not None:
                cache_owner._current_semantic_trust_cache[current_cache_key] = cached
            return cached
        result = program_source_is_current(self.card_db, program)
        if catalog_version is not None:
            cache_owner._semantic_trust_cache[cache_key] = result
        if current_cache_key is not None:
            cache_owner._current_semantic_trust_cache[current_cache_key] = result
        return result

    # ------------------------------------------------------------------
    # Construction, persistence, and transactions
    # ------------------------------------------------------------------
    @classmethod
    def create(
        cls,
        card_db: CardDatabase,
        decks: Mapping[str, DeckDefinition],
        *,
        first_player: str | None = None,
        player_names: Mapping[str, str] | None = None,
        config: GameConfig | None = None,
        semantics: SemanticRegistry | None = None,
        decision=None,
        operations=(),
    ) -> "CommanderEngine":
        state = initial_commander_state(
            card_db,
            decks,
            first_player=first_player,
            player_names=player_names,
            config=config, semantics=semantics, decision=decision, operations=operations,
        )
        return cls._open_initialized_game(card_db, state, semantics, "Commander")

    @classmethod
    def _open_initialized_game(cls, card_db, state: GameState, semantics, label: str, **engine_options):
        """Publish validated setup to the same opening and mulligan sequence."""
        from .opening_hand_model import OpeningOrder
        starters = OpeningOrder.read(state).blocks[0]
        engine = cls(card_db, state, semantics, **engine_options)
        engine._log(
            None,
            "game.created",
            f"Created {len(state.turn_order)}-player {label} game; "
            + (f"{starters[0]} starts." if len(starters) == 1 else f"{' and '.join(starters)} to start."),
            {
                "decks": state.deck_names,
                "turn_order": state.turn_order,
                "seed": state.config.seed,
            },
            importance=3,
        )
        from .rules.name_stickers import access
        from .rules.name_sticker_sheets import NAME_STICKER_SHEETS

        for seat in state.turn_order:
            sheets = access(state.players[seat])
            if sheets is not None:
                names = {key: [NAME_STICKER_SHEETS[sheet][0] for sheet in sheets[key]]
                         for key in ("registered", "chosen")}
                if sheets["schema_version"] == 1:
                    engine._log(seat, "sticker.registered", f"{seat} revealed all sticker sheets.",
                                {"registered": names["registered"]}, importance=2)
                engine._log(seat, "sticker.sheets", f"{seat} revealed their sticker sheets.", names, importance=2)
        engine._deal_opening_hands()
        return engine

    def _opening_hand_size(self, seat: str) -> int:
        from .opening_hand_model import starting_size
        return starting_size(self.state, seat)

    def _deal_opening_hands(self) -> None:
        for seat in self.state.turn_order:
            self.draw(seat, self._opening_hand_size(seat), reason="opening hand", private=True)
        self._issue_mulligan_declaration()

    @classmethod
    def load(
        cls,
        card_db: CardDatabase,
        path: str,
        semantics: SemanticRegistry | None = None,
    ) -> "CommanderEngine":
        return cls(card_db, GameState.load(path), semantics)

    def save(self, path: str) -> None:
        self.state.save(path)

    @contextmanager
    def transaction(self) -> Iterator[None]:
        snapshot = None
        private_setup = getattr(self, "main_action_setup", None)
        try:
            with self.state.rollback_snapshot() as snapshot:
                yield
                self._assert_invariants()
        except Exception:
            if snapshot is not None:
                self.state = snapshot
                self.permissions = CapabilityManager(self.state)
                # The immutable supplemental binding is deliberately outside
                # public GameState. Roll it back with its physical objects.
                if private_setup is None:
                    self.__dict__.pop("main_action_setup", None)
                else:
                    self.main_action_setup = private_setup
            raise

    # ------------------------------------------------------------------
    # Basic state helpers
    # ------------------------------------------------------------------
    @property
    def seats(self) -> tuple[str, ...]:
        return tuple(self.state.turn_order)

    @property
    def active_seats(self) -> list[str]:
        return self.state.active_seats()

    def _record_turn_history(
        self,
        kind: TurnHistoryEventKind,
        *,
        actor: str | None = None,
        object_incarnation: str | None = None,
        target: str | None = None,
        target_kind: str | None = None,
        target_object_incarnation: str | None = None,
        types: Iterable[str] = (),
        amount: int = 0,
        origin: str | None = None,
        creature_subtypes: tuple[str, ...] | None = None,
        token: bool | None = None,
        rules_names: tuple[str, ...] | None = None,
        spell_colors: tuple[str, ...] | None = None,
        treasure_mana_spent: int | None = None,
        has_x_cost: bool | None = None,
    ) -> None:
        """Append one authoritative current-turn look-back fact.

        Legacy Game Record v3 checkpoints omit ``turn_history``.  They keep
        that feature disabled so loading and reserializing one cannot silently
        add a hashed rules field partway through its command replay.
        """

        history = self.state.turn_history
        if history is None:
            return
        if history.turn_sequence != self.state.turn_sequence:
            history = reset_turn_history(history, self.state.turn_sequence)
            self.state.turn_history = history
        history.events.append(
            TurnHistoryEvent(
                kind=kind, origin=origin,
                actor=actor,
                object_incarnation=object_incarnation,
                target=target,
                target_kind=target_kind,
                target_object_incarnation=target_object_incarnation,
                types=tuple(sorted({str(value).casefold() for value in types})),
                creature_subtypes=creature_subtypes,
                token=token, rules_names=rules_names, spell_colors=spell_colors,
                treasure_mana_spent=treasure_mana_spent,
                has_x_cost=has_x_cost,
                amount=max(0, int(amount)),
            )
        )

    def _current_turn_history(
        self,
        kind: TurnHistoryEventKind,
    ) -> tuple[TurnHistoryEvent, ...]:
        history = self.state.turn_history
        if (
            history is None
            or history.schema_version != 1
            or history.turn_sequence != self.state.turn_sequence
        ):
            return ()
        return tuple(event for event in history.events if event.kind == kind)

    def _player_cast_spell_this_turn(
        self,
        player: str,
        *,
        creature: bool | None = None,
    ) -> bool:
        for event in self._current_turn_history("spell_cast"):
            if event.actor != player:
                continue
            is_creature = "creature" in event.types
            if creature is None or is_creature == creature:
                return True
        return False

    def _creature_died_under_control_this_turn(self, player: str) -> bool:
        return any(
            event.actor == player
            for event in self._current_turn_history("creature_died")
        )

    def _object_attacked_player_this_turn(
        self,
        object_incarnation: str,
        player: str,
    ) -> bool:
        return any(
            event.object_incarnation == object_incarnation
            and event.target_kind == "player"
            and event.target == player
            for event in self._current_turn_history("creature_attacked")
        )

    def _all_visibility(self) -> list[str]:
        return [*self.seats, "arbiter", "analyst", "spectator"]

    def _require_seat(self, seat: str, *, in_game: bool = False) -> None:
        if seat not in self.state.players:
            raise GameRuleError(f"Unknown seat {seat!r}")
        if in_game and not self.state.players[seat].in_game:
            raise GameRuleError(f"{seat} is no longer in the game")

    def _next_ref(self, prefix: str) -> str:
        self.state.ref_counters[prefix] = self.state.ref_counters.get(prefix, 0) + 1
        return f"{prefix}{self.state.ref_counters[prefix]}"

    def _stable_runtime_id(self, kind: str, ref: str) -> str:
        return uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"mtg-commander-sim:{self.state.game_id}:{kind}:{ref}",
        ).hex

    def _next_zone_timestamp(self) -> int:
        """Compatibility facade for the zone-transition timestamp owner."""

        return ZoneTransitionOwner(self).next_timestamp()

    def _log(
        self,
        actor: str | None,
        code: str,
        summary: str,
        details: Mapping[str, Any] | None = None,
        *,
        visibility: Sequence[str] | None = None,
        importance: int = 1,
        changed_objects: Sequence[str] = (),
        changed_players: Sequence[str] = (),
    ) -> Event:
        self.state.event_sequence += 1
        event = Event(
            event_id=self.state.event_sequence,
            revision=self.state.revision,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.active_player,
            phase=self.state.phase,
            step=self.state.step,
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details or {}),
            visibility=list(visibility or self._all_visibility()),
            importance=importance,
            changed_objects=list(changed_objects),
            changed_players=list(changed_players),
        )
        self.state.events.append(event)
        self._update_yield_change_epochs(event)
        return event

    def _yield_change_epoch(
        self,
        kind: str,
        seat: str | None = None,
    ) -> int:
        return self.turn_priority.yield_change_epoch(kind, seat)

    def _increment_yield_change_epoch(
        self,
        kind: str,
        seat: str | None = None,
    ) -> None:
        self.turn_priority.increment_yield_change_epoch(kind, seat)

    def _update_yield_change_epochs(self, event: Event) -> None:
        """Persist yield-invalidating changes independently of trace output.

        Standard Game Records intentionally omit some low-level events. Yield
        correctness therefore cannot depend on rescanning the in-memory event
        list after a save/load boundary.
        """

        self.turn_priority.update_yield_change_epochs(event)

    def become_monarch(self, seat: str, *, reason: str) -> str:
        """Make one active player the monarch under CR 725.1 and 725.3."""

        self._require_seat(seat, in_game=True)
        previous = self.state.monarch
        if previous == seat:
            return seat
        self.state.monarch = seat
        self._log(
            seat,
            "monarch.change",
            f"{seat} became the monarch.",
            {
                "player": seat,
                "previous": previous,
                "reason": reason,
            },
            importance=2,
            changed_players=unique_preserving_order(
                [value for value in (previous, seat) if value is not None]
            ),
        )
        from .rules.monarch_transition import dispatch_committed_monarch_transition

        dispatch_committed_monarch_transition(self, seat, previous)
        return seat

    def _monarch_trigger(
        self,
        *,
        controller: str,
        label: str,
        effects: Sequence[Mapping[str, Any]],
        context: Mapping[str, Any],
    ) -> StackItem:
        """Materialize one CR 725.2 inherent triggered ability."""

        ref = self._next_ref("S")
        return StackItem(
            stack_id=self._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller=controller,
            label=label,
            visibility=list(self.seats),
            context={
                **copy.deepcopy(dict(context)),
                "dynamic_effects": copy.deepcopy(
                    [dict(effect) for effect in effects]
                ),
            },
        )

    def _assert_invariants(self) -> None:
        from .composition_storage import validate_composition_membership
        from .dungeon_runtime import validate_dungeon_membership
        validate_dungeon_membership(self)
        try:validate_composition_membership(self.state)
        except ValueError as exc:raise StateInvariantError(str(exc)) from exc
        membership: dict[str, list[tuple[str, str]]] = {}
        for seat, player in self.state.players.items():
            for zone, ids in player.zones.items():
                if len(ids) != len(set(ids)):
                    raise StateInvariantError(f"Duplicate object in {seat}/{zone}")
                for object_id in ids:
                    if object_id not in self.state.cards:
                        raise StateInvariantError(f"Unknown object {object_id} in {seat}/{zone}")
                    membership.setdefault(object_id, []).append((seat, zone))
        stack_cards = {
            item.card_object_id
            for item in self.state.stack
            if item.card_object_id
        }
        for item in self.state.stack:
            object_id = item.card_object_id
            if not object_id:
                continue
            if (
                object_id not in self.state.cards
                or (
                    self.state.cards[object_id].zone != "stack"
                    and not item.context.get("currently_resolving")
                )
            ):
                raise StateInvariantError(
                    f"Stack item references nonstack object {object_id}"
                )
        for object_id, card in self.state.cards.items():
            locations = membership.get(object_id, [])
            goading_players = [
                designation.player for designation in card.goaded_by
            ]
            if card.goaded_by and card.zone != "battlefield":
                raise StateInvariantError(
                    f"Nonbattlefield object {card.ref} is still goaded"
                )
            if len(goading_players) != len(set(goading_players)):
                raise StateInvariantError(
                    f"{card.ref} has duplicate goad designations"
                )
            if any(
                player not in self.state.players
                for player in goading_players
            ):
                raise StateInvariantError(
                    f"{card.ref} has a goad designation from an unknown player"
                )
            if card.zone == "stack":
                if object_id not in stack_cards or locations:
                    raise StateInvariantError(f"Invalid stack membership for {card.ref}")
            elif card.zone == "outside":
                if locations:
                    raise StateInvariantError(f"Outside-game object {card.ref} still appears in a zone")
            elif len(locations) != 1:
                raise StateInvariantError(f"{card.ref} appears in {locations}, expected exactly one zone")
            elif locations[0][1] != card.zone:
                raise StateInvariantError(f"{card.ref} zone mismatch {card.zone}/{locations[0]}")
            elif (
                card.zone == "battlefield"
                and locations[0][0] != card.controller
            ):
                raise StateInvariantError(
                    f"{card.ref} is indexed under {locations[0][0]} "
                    f"but controlled by {card.controller}"
                )
            elif (
                card.zone
                in {"library", "hand", "graveyard", "exile", "command"}
                and locations[0][0] != card.owner
            ):
                raise StateInvariantError(
                    f"{card.ref} is indexed under {locations[0][0]} "
                    f"but owned by {card.owner}"
                )
        if self.state.priority_player is not None and self.state.priority_player not in self.active_seats:
            raise StateInvariantError("Priority belongs to a player who is not in the game")
        if (
            self.state.monarch is not None
            and self.state.monarch not in self.active_seats
        ):
            raise StateInvariantError(
                "The monarch designation belongs to a player who is not in the game"
            )
        if self.state.day_night not in {None, "day", "night"}:
            raise StateInvariantError("The day/night designation is invalid")
        if self.state.initiative is not None and self.state.initiative not in self.active_seats:
            raise StateInvariantError("The initiative belongs to a player still in the game")
        history = self.state.turn_history
        if history is not None:
            if history.schema_version != 1:
                raise StateInvariantError(
                    f"Unsupported turn-history schema {history.schema_version}"
                )
            # An empty journal carries no look-back facts, so direct fixture
            # setup may advance ``turn_sequence`` before the first writer
            # initializes it. A nonempty journal must never cross that
            # boundary because prior-turn facts would affect this turn.
            if (
                history.events
                and history.turn_sequence != self.state.turn_sequence
            ):
                raise StateInvariantError(
                    "Turn history does not belong to the current turn"
                )
            for event in history.events:
                if event.actor is not None and event.actor not in self.state.players:
                    raise StateInvariantError(
                        f"Turn history names unknown actor {event.actor}"
                    )
                if (
                    event.target_kind == "player"
                    and event.target not in self.state.players
                ):
                    raise StateInvariantError(
                        f"Turn history names unknown player target {event.target}"
                    )
        for player in self.state.players.values():
            if any(value < 0 for value in player.mana_pool.values()):
                raise StateInvariantError(f"Negative mana in {player.seat}'s pool")
            try:
                mana_provenance_lots(player)
            except ManaProvenanceError as exc:
                raise StateInvariantError(
                    f"Invalid mana provenance for {player.seat}: {exc}"
                ) from exc

    def card_record(self, value: str | CardInstance) -> CardRecord | None:
        card = value if isinstance(value, CardInstance) else self.state.cards[value]
        oracle_id = copiable_oracle_id(card)
        if oracle_id.startswith(
            ("custom-token:", "custom-copy:", "custom-emblem:")
        ):
            return None
        return self.card_db.by_oracle_id(oracle_id)

    def display_name(self, object_id: str) -> str:
        return str(read_characteristic_field(self, object_id, "name") or self.state.cards[object_id].printed_name)

    def _resolve_object(
        self,
        seat: str,
        value: str,
        *,
        zones: Iterable[str] | None = None,
        controlled_only: bool = False,
        owned_only: bool = False,
        indexed_refs: Mapping[str, list[CardInstance]] | None = None,
    ) -> CardInstance:
        from .selection.target_query import resolve_object

        return resolve_object(
            self, seat, value, zones=zones,
            controlled_only=controlled_only, owned_only=owned_only, indexed_refs=indexed_refs,
        )

    def _next_active_after(self, seat: str) -> str:
        active = self.active_seats
        if not active:
            raise GameRuleError("No active players remain")
        if seat not in self.state.turn_order:
            raise GameRuleError("Unknown turn order anchor")
        index = self.state.turn_order.index(seat)
        for offset in range(1, len(self.state.turn_order) + 1):
            candidate = self.state.turn_order[(index + offset) % len(self.state.turn_order)]
            if self.state.players[candidate].in_game:
                return candidate
        return active[0]

    def apnap_order(self) -> list[str]:
        from .turn_priority_model import apnap_participants
        return list(apnap_participants(self.state.turn_order, self.active_seats, self.state.active_player))

    # ------------------------------------------------------------------
    # Zone movement, draw, and knowledge
    # ------------------------------------------------------------------
    def _remove_from_zone(self, card: CardInstance) -> None:
        """Compatibility facade for canonical zone membership mutation."""

        ZoneTransitionOwner(self).remove_from_zone(card)

    def _reset_zone_change(
        self,
        card: CardInstance,
        destination: str,
        *,
        zone_timestamp: int | None = None,
    ) -> None:
        """Compatibility facade for CR 400.7 incarnation reset."""

        ZoneTransitionOwner(self).reset_zone_change(
            card,
            destination,
            zone_timestamp=zone_timestamp,
        )
        from .rules.exile_piles import (
            EXILE_PILE_TAG_ANNOTATION,
            PENDING_POST_PAYMENT_REVEAL_ANNOTATION,
            clear_stale_exile_pile_tags,
            pending_post_payment_reveal,
        )
        if EXILE_PILE_TAG_ANNOTATION in card.annotations:
            clear_stale_exile_pile_tags(card)
        if (
            PENDING_POST_PAYMENT_REVEAL_ANNOTATION in card.annotations
            and pending_post_payment_reveal(card) is None
        ):
            card.annotations.pop(PENDING_POST_PAYMENT_REVEAL_ANNOTATION, None)
    @staticmethod
    def _trigger_item_matches_incarnation(
        card: CardInstance,
        item: StackItem | Mapping[str, Any],
    ) -> bool:
        """Whether one pending trigger was sourced by this exact object."""

        if isinstance(item, StackItem):
            source_object_id = item.source_object_id
            kind = item.kind
            context = item.context
        else:
            source_object_id = item.get("source_object_id")
            kind = str(item.get("kind") or "")
            context = dict(item.get("context") or {})
        if (
            source_object_id != card.object_id
            or "triggered" not in str(kind).casefold()
        ):
            return False
        source_incarnation = context.get("source_logical_object_id")
        if source_incarnation is not None and str(source_incarnation) != card.logical_object_id:
            return False
        from .target_source import TARGETING_SOURCE_CONTEXT, TargetingSourceBinding

        # A targeting snapshot can be the only surviving incarnation witness.
        # Both identities must agree when present. Preserve legacy unpinned items.
        if TARGETING_SOURCE_CONTEXT not in context:
            return True
        source = TargetingSourceBinding.from_dict(context[TARGETING_SOURCE_CONTEXT])
        return source.object_id == card.object_id and source.logical_object_id == card.logical_object_id

    def _battle_trigger_pending(self, card: CardInstance) -> bool:
        if any(
            self._trigger_item_matches_incarnation(card, item)
            for item in self.state.stack
        ):
            return True
        return any(
            self._trigger_item_matches_incarnation(card, item)
            for batch in self.state.pending_trigger_batches
            for group in batch.get("groups", [])
            for item in group.get("items", [])
        )

    def _queue_siege_defeated_trigger(
        self,
        battle: CardInstance,
    ) -> None:
        """Queue the intrinsic Siege trigger after its last defense counter."""

        if (
            battle.zone != "battlefield"
            or battle.phased_out
            or battle.controller not in self.active_seats
        ):
            return
        _, subtypes, _ = self._type_parts(
            str(
                read_characteristic_field(self, battle, "type_line")
                or ""
            )
        )
        if "siege" not in subtypes:
            return
        ref = self._next_ref("S")
        enqueue_trigger_batch(self, [
                StackItem(
                    stack_id=self._stable_runtime_id("stack", ref),
                    ref=ref,
                    kind="triggered_ability",
                    controller=battle.controller,
                    label=f"{self.display_name(battle.object_id)} defeated",
                    source_object_id=battle.object_id,
                    semantic_key="builtin:siege-defeated",
                    visibility=list(self.seats),
                    context={
                        "event": "battle.last_defense_removed",
                        "battle": battle.ref,
                        "source_logical_object_id": (
                            battle.logical_object_id
                        ),
                        "native_transformed_cast": True,
                    },
                )
            ]
        )

    def move_card(
        self,
        object_id: str,
        destination: str,
        *,
        controller: str | None = None,
        tapped: bool | None = None,
        entry_pay_life: bool = False,
        enter_face: str | None = None,
        entry_instruction: str | None = None,
        battle_protector: str | None = None,
        aura_target_ref: str | None = None,
        resolving_as_aura_spell: bool = False,
        aura_enchant_spec: EnchantSpec | None = None,
        zone_timestamp: int | None = None,
        position: str | int = "top",
        reveal_to: Iterable[str] | None = None,
        reason: str = "",
        log: bool = True,
        semantic_events: bool = False,
        replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
        prepared_replacement: PreparedZoneChange | None = None,
        transition_kind: ZoneTransitionKind = ZoneTransitionKind.ORDINARY,
        _characteristic_lki_prepared: bool = False,
        discard_effect_origin: DiscardEffectOrigin | None = None,
        putting_player: str | None = None,
        exile_pile: Any = None,
    ) -> CardInstance:
        """Compatibility facade for the canonical zone-transition owner."""
        if exile_pile is not None:
            from .rules.exile_piles import ExilePileError, ExilePileKey, tag_card_for_exile_pile

            if destination != "exile":
                raise ExilePileError("exile_pile tag can only be supplied when moving to exile")
            if not isinstance(exile_pile, ExilePileKey):
                raise ExilePileError("exile_pile must be an ExilePileKey")

        moved = ZoneTransitionOwner(self).move_card(
            object_id,
            destination,
            controller=controller,
            tapped=tapped,
            entry_pay_life=entry_pay_life,
            enter_face=enter_face,
            entry_instruction=entry_instruction,
            battle_protector=battle_protector,
            aura_target_ref=aura_target_ref,
            resolving_as_aura_spell=resolving_as_aura_spell,
            aura_enchant_spec=aura_enchant_spec,
            zone_timestamp=zone_timestamp,
            position=position,
            reveal_to=reveal_to,
            reason=reason,
            log=log,
            semantic_events=semantic_events,
            replacement_selections=replacement_selections,
            prepared_replacement=prepared_replacement,
            transition_kind=transition_kind,
            characteristic_lki_prepared=_characteristic_lki_prepared,
            discard_effect_origin=discard_effect_origin,
            putting_player=putting_player,
        )
        if exile_pile is not None and moved.zone == "exile":
            tag_card_for_exile_pile(moved, pile=exile_pile)
        return moved

    @staticmethod
    def _library_insertion_index(
        library_size: int,
        position: str | int | None,
    ) -> int:
        return ZoneTransitionOwner.library_insertion_index(
            library_size,
            position,
        )

    def _semantic_event_sources(
        self,
        *,
        zones: set[str] | None = None,
    ) -> list[CardInstance]:
        return ZoneTransitionOwner(self).semantic_event_sources(zones=zones)

    def _dispatch_zone_change_events(
        self,
        card: CardInstance,
        *,
        origin: str,
        destination: str | None,
        origin_controller: str,
        origin_logical_object_id: str,
        origin_data: Mapping[str, Any],
        origin_counters: Mapping[str, int] | None = None,
        origin_attachments: Sequence[str],
        origin_attached_to: str | None = None,
        departure_sources: Sequence[CardInstance],
        departure_source_zones: Mapping[str, str],
        departure_source_characteristics: Mapping[
            str, Mapping[str, Any]
        ],
        reason: str,
        transition_kind: ZoneTransitionKind = ZoneTransitionKind.ORDINARY, read_ahead_chapter: int | None = None, cast_option: str | None = None, paid_entry_copy: Mapping[str, Any] | None = None, multikicker_paid: Mapping[str, Any] | None = None, paired_kicker_paid: Mapping[str, Any] | None = None, declared_cast_costs: Mapping[str, Any] | None = None,
        trigger_batch: list[StackItem] | None = None,
        history_pre_recorded: bool = False,
        discard_effect_origin: DiscardEffectOrigin | None = None,
        putting_player: str | None = None,
        discard_batch_member: bool = False,
        origin_copy_snapshot: Mapping[str, Any] | None = None,
        discard_was_revealed: bool = False,
        committed_reveals: Sequence[Any] = (), exiling_controller: str | None = None,
    ) -> None:
        """Game Record v3 compatibility facade for normalized zone events."""

        occurrence, event_triggers, owns_trigger_batch = (
            ZoneTransitionOwner(self).dispatch_zone_change_events(
                card,
                departure=ZoneDepartureSnapshot.from_event_sources(
                    origin=origin,
                    controller=origin_controller,
                    logical_object_id=origin_logical_object_id,
                    characteristics=origin_data,
                    counters=origin_counters,
                    attachments=origin_attachments,
                    attached_to=origin_attached_to, cast_option=cast_option, paid_entry_copy=paid_entry_copy, multikicker_paid=multikicker_paid, paired_kicker_paid=paired_kicker_paid, declared_cast_costs=declared_cast_costs,
                    sources=departure_sources,
                    source_zones=departure_source_zones,
                    source_characteristics=departure_source_characteristics,
                    putting_player=putting_player,
                    copy_snapshot=origin_copy_snapshot, exiling_controller=exiling_controller,
                ),
                destination=destination,
                reason=reason,
                transition_kind=transition_kind, read_ahead_chapter=read_ahead_chapter,
                trigger_batch=trigger_batch,
                history_pre_recorded=history_pre_recorded,
                discard_effect_origin=discard_effect_origin,
                discard_batch_member=discard_batch_member,
                discard_was_revealed=discard_was_revealed,
                committed_reveals=committed_reveals,
            )
        )
        origin_types, _, _ = self._type_parts(
            str(occurrence.previous_characteristics.get("type_line") or "")
        )
        if not (
            occurrence.origin == "battlefield"
            and occurrence.destination == "graveyard"
            and "artifact" in origin_types
            and card.is_card_object
            and card.owner in self.active_seats
        ):
            if owns_trigger_batch:
                enqueue_trigger_batch(self, event_triggers)
            return
        emblem_owner = self.state.players[card.owner]
        emblem_sources: list[CardInstance | None] = [
            self.state.cards[object_id]
            for object_id in emblem_owner.zones["command"]
            if (
                self.state.cards[object_id].object_kind == "emblem"
                and self.state.cards[object_id].annotations.get(
                    "emblem_semantic_key"
                )
                == "builtin:daretti-emblem"
            )
        ]
        if not emblem_owner.stats.get("emblem_objects_v1"):
            emblem_sources.extend(
                [None] * int(emblem_owner.stats.get("daretti_emblems", 0))
            )
        for emblem in emblem_sources:
            ref = self._next_ref("S")
            event_triggers.append(
                StackItem(
                    stack_id=self._stable_runtime_id("stack", ref),
                    ref=ref,
                    kind="triggered_ability",
                    controller=card.owner,
                    label=(
                        "Daretti emblem — return artifact at the next end step"
                    ),
                    semantic_key="builtin:daretti-emblem",
                    source_object_id=(
                        emblem.object_id if emblem is not None else None
                    ),
                    visibility=list(self.seats),
                    context={
                        "event": "artifact.graveyard",
                        "card": card.ref,
                        "card_zone_change_counter": card.zone_change_counter,
                        **({"source_logical_object_id": emblem.logical_object_id} if emblem is not None else {}),
                    },
                )
            )
        if owns_trigger_batch:
            enqueue_trigger_batch(self, event_triggers)

    def _move_cards_simultaneously(
        self,
        changes: Sequence[tuple[str, str]],
        *,
        reason: str,
        log: bool = False,
        replacement_selections: Sequence[
            str | None | Mapping[str, Any]
        ] = (),
        transition_kinds: Mapping[
            str, ZoneTransitionKind
        ] | None = None,
        tapped: bool | None = None,
        destination_controllers: Mapping[str,str] | None = None,
        library_order: LibraryArrivalOrder | None = None,
        discard_effect_origin: DiscardEffectOrigin | None = None,
        putting_players: Mapping[str, str] | None = None,
        graveyard_orders: Any | None = None,
        require_graveyard_order: bool = False,
        prompt_graveyard_order: bool = False,
    ) -> list[CardInstance]:
        """Compatibility facade for one simultaneous zone transaction."""
        from .rules.graveyard_arrival_order import GraveyardArrivalChoiceRequired

        effective_require = require_graveyard_order or prompt_graveyard_order
        try:
            return ZoneTransitionOwner(self).move_cards_simultaneously(
                changes,
                reason=reason,
                log=log,
                replacement_selections=replacement_selections,
                transition_kinds=transition_kinds,
                tapped=tapped,
                destination_controllers=destination_controllers,
                library_order=library_order,
                graveyard_orders=graveyard_orders,
                require_graveyard_order=effective_require,
                discard_effect_origin=discard_effect_origin,
                putting_players=putting_players,
            )
        except GraveyardArrivalChoiceRequired as required:
            if not prompt_graveyard_order or graveyard_orders is not None:
                raise
            if self.state.pending_decision is not None:
                raise GameRuleError(
                    "Cannot issue a graveyard order choice while another decision is pending"
                )
            self._issue_graveyard_arrival_order(
                required.orders,
                changes=changes,
                reason=reason,
                log=log,
                replacement_selections=replacement_selections,
                transition_kinds=transition_kinds,
                tapped=tapped,
                destination_controllers=destination_controllers,
                library_order=library_order,
                discard_effect_origin=discard_effect_origin,
                putting_players=putting_players,
            )
            return []

    def _issue_graveyard_arrival_order(
        self,
        orders: Any,
        *,
        changes: Sequence[tuple[str, str]],
        reason: str,
        log: bool,
        replacement_selections: Sequence[str | None | Mapping[str, Any]],
        transition_kinds: Mapping[str, ZoneTransitionKind] | None,
        tapped: bool | None,
        destination_controllers: Mapping[str, str] | None,
        library_order: LibraryArrivalOrder | None,
        discard_effect_origin: DiscardEffectOrigin | None,
        putting_players: Mapping[str, str] | None,
        prior_move_payload: Mapping[str, Any] | None = None,
    ) -> None:
        """Issue one APNAP-ordered, owner-private CR 404.3 ordering choice."""
        group = orders.current_group
        if group is None:
            raise GameRuleError("A pending graveyard order requires a graveyard owner")
        objects: list[dict[str, str]] = []
        for ref, identity in group.members:
            card = self.state.cards.get(identity.object_id)
            if (
                card is None
                or card.ref != ref
                or card.logical_object_id != identity.logical_object_id
                or card.owner != group.owner
            ):
                raise GameRuleError("A graveyard order member changed before the prompt")
            objects.append({"id": ref, "name": card.printed_name})
        if prior_move_payload is not None:
            move_payload = dict(prior_move_payload)
        else:
            move_payload = {
                "changes": [[oid, dest] for oid, dest in changes],
                "reason": reason,
                "log": bool(log),
                "replacement_selections": copy.deepcopy(list(replacement_selections)),
                "transition_kinds": (
                    {oid: kind.value for oid, kind in transition_kinds.items()}
                    if transition_kinds is not None
                    else None
                ),
                "tapped": tapped,
                "destination_controllers": (
                    dict(destination_controllers)
                    if destination_controllers is not None
                    else None
                ),
                "library_order": (
                    library_order.to_dict() if library_order is not None else None
                ),
                "discard_effect_origin": (
                    discard_effect_origin.to_dict()
                    if discard_effect_origin is not None
                    else None
                ),
                "putting_players": (
                    dict(putting_players) if putting_players is not None else None
                ),
            }
        self.permissions.issue(
            kind="graveyard.order",
            role="pilot",
            actors=[group.owner],
            allowed_actions=["order"],
            payload_by_actor={
                group.owner: {
                    "prompt": "Order the cards entering your graveyard from bottom to top.",
                    "owner": group.owner,
                    "order": "bottom_to_top",
                    "objects": objects,
                    "choice_schema": {
                        "kind": "order",
                        "field": "cards",
                        "options": list(group.refs),
                        "order": "bottom_to_top",
                    },
                }
            },
            continuation={
                "graveyard_arrival_orders": orders.to_dict(),
                "graveyard_arrival_move": move_payload,
            },
        )

    def _complete_graveyard_arrival_order(self, decision: Any) -> None:
        """Record one owner's CR 404.3 order and prompt next owner or commit."""
        from .discard_effect_origin import DiscardEffectOrigin
        from .graveyard_arrival_order_model import GraveyardArrivalOrders

        continuation = decision.continuation
        raw_orders = continuation.get("graveyard_arrival_orders")
        move_payload = continuation.get("graveyard_arrival_move")
        if not isinstance(raw_orders, Mapping) or not isinstance(move_payload, Mapping):
            raise GameRuleError("Graveyard order continuation is malformed")
        try:
            orders = GraveyardArrivalOrders.from_dict(raw_orders)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        group = orders.current_group
        if group is None or decision.actors != [group.owner]:
            raise GameRuleError("Graveyard order decision actor does not match the owner")
        response = decision.responses.get(group.owner)
        if not isinstance(response, Mapping):
            raise GameRuleError("Missing graveyard order response")
        raw_cards = response.get("cards")
        if not isinstance(raw_cards, (list, tuple)) or any(
            type(ref) is not str for ref in raw_cards
        ):
            raise GameRuleError("Graveyard order cards must be a list of card references")
        try:
            updated = orders.submit(group.owner, raw_cards)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        if updated.current_group is not None:
            self._issue_graveyard_arrival_order(
                updated,
                changes=(),
                reason="",
                log=False,
                replacement_selections=(),
                transition_kinds=None,
                tapped=None,
                destination_controllers=None,
                library_order=None,
                discard_effect_origin=None,
                putting_players=None,
                prior_move_payload=move_payload,
            )
            return
        raw_changes = move_payload.get("changes")
        if not isinstance(raw_changes, list) or any(
            not isinstance(pair, list) or len(pair) != 2 for pair in raw_changes
        ):
            raise GameRuleError("Graveyard order move changes are malformed")
        changes = [(str(oid), str(dest)) for oid, dest in raw_changes]
        raw_kinds = move_payload.get("transition_kinds")
        transition_kinds = (
            {str(oid): ZoneTransitionKind(str(kind)) for oid, kind in raw_kinds.items()}
            if isinstance(raw_kinds, Mapping)
            else None
        )
        raw_library_order = move_payload.get("library_order")
        library_order = (
            LibraryArrivalOrder.from_dict(raw_library_order)
            if isinstance(raw_library_order, Mapping)
            else None
        )
        raw_origin = move_payload.get("discard_effect_origin")
        discard_effect_origin = (
            DiscardEffectOrigin.from_dict(raw_origin)
            if isinstance(raw_origin, Mapping)
            else None
        )
        ZoneTransitionOwner(self).move_cards_simultaneously(
            changes,
            reason=str(move_payload.get("reason") or ""),
            log=bool(move_payload.get("log", False)),
            replacement_selections=tuple(
                copy.deepcopy(move_payload.get("replacement_selections") or ())
            ),
            transition_kinds=transition_kinds,
            tapped=move_payload.get("tapped"),
            destination_controllers=move_payload.get("destination_controllers"),
            library_order=library_order,
            graveyard_orders=updated,
            require_graveyard_order=True,
            discard_effect_origin=discard_effect_origin,
            putting_players=move_payload.get("putting_players"),
        )

    def shuffle_library(
        self, seat: str, *, reason: str = "shuffle", actor: str | None = None, shuffling_player: str | None = None,
    ) -> None:
        """Delegate library movement and keep the acting seat separate from log attribution."""

        ZoneTransitionOwner(self).shuffle_library(seat, reason=reason, actor=actor, shuffling_player=shuffling_player)

    def draw(
        self,
        seat: str,
        count: int = 1,
        *,
        reason: str = "draw",
        private: bool = False,
    ) -> list[str]:
        """Commit setup or explicitly unreplaced draws through CR 121 state.

        In-game instructions use ``_begin_draw_sequence`` so every individual
        draw is offered to the replacement pipeline before this commit owner is
        reached.  Opening hands and mulligan redraws are not game draws.
        """

        try:
            return list(
                commit_unreplaced_draws(
                    self,
                    seat,
                    count,
                    reason=reason,
                    private=private,
                )
            )
        except DrawError as exc:
            raise GameRuleError(str(exc)) from exc

    def _begin_draw_sequence(
        self,
        seat: str,
        count: int,
        *,
        reason: str,
        private: bool = False,
        continuation: Mapping[str, Any] | None = None,
        post_draw_actions: tuple[DrawnCardAction, ...] = (),
    ) -> None:
        """Resolve one draw instruction, then each draw independently."""

        try:
            begin_draw_sequence(
                self,
                seat,
                count,
                reason=reason,
                private=private,
                continuation=continuation,
                post_draw_actions=post_draw_actions,
            )
        except DrawError as exc:
            raise GameRuleError(str(exc)) from exc

    def _complete_draw_replacement(self, decision: Any) -> None:
        try:
            complete_draw_decision(self, decision)
        except DrawError as exc:
            raise GameRuleError(str(exc)) from exc

    def _resume_after_draw(
        self,
        continuation: Mapping[str, Any],
    ) -> None:
        try:
            resume_after_draw(self, continuation)
        except DrawError as exc:
            raise GameRuleError(str(exc)) from exc

    def _complete_draw_step_entry(self, active: str) -> None:
        """Put draw-step triggers on the stack only after the turn draw.

        CR 504.1's draw is a turn-based action.  Beginning-of-draw-step
        triggers have already triggered, but CR 504.2 does not put them on
        the stack or grant priority until after that action and the ensuing
        state-based-action check.  Collect semantic and delayed triggers into
        one APNAP/order batch so neither source kind can preempt the draw.
        """

        if self._semantic_pause_annotation() is not None:
            return
        if self._stabilize():
            return
        self._grant_priority(active)

    # ------------------------------------------------------------------
    # Capability-scoped command entry point
    # ------------------------------------------------------------------
    def submit(
        self,
        *,
        token: str,
        principal: str,
        action: str,
        payload: Mapping[str, Any] | None = None,
    ) -> ActionResult:
        if self.state.game_over:
            raise PermissionDenied("Game has ended")
        payload_dict = dict(payload or {})
        start_event = self.state.event_sequence
        repeat_owns_rollback = observed_repeat_owns_rollback(self)
        with nullcontext() if repeat_owns_rollback else self.transaction():
            authorized = self.permissions.authorize(
                token=token,
                principal=principal,
                action=action,
                payload=payload_dict,
            )
            self.state.revision += 1
            # A prior private response may make the union illegal. An
            # unanswered teammate can reopen the batch without exposing it.
            pending = authorized.decision
            if (pending.kind in {"combat.attackers", "combat.blockers"}
                    and pending.simultaneous and pending.responses
                    and payload_dict == {"restart_team_declaration": True}
                    and self._combat_sides().shared):
                pending.responses.clear()
                self.permissions.reissue_pending()
                return ActionResult(True, "Reopened team declaration", [])
            self.permissions.record_response(authorized)
            actor = authorized.capability.actor
            self._log(
                actor,
                "decision.response",
                f"{principal} submitted {action} for {authorized.decision.kind}.",
                {"decision": authorized.decision.decision_id, "action": action},
                visibility=[actor, "analyst"] if actor else [principal, "analyst"],
                importance=0,
                changed_players=[actor] if actor else [],
            )
            if self.permissions.decision_complete():
                decision = self.permissions.close_decision()
                self._dispatch_completed_decision(decision)
            self.pump()
            if repeat_owns_rollback:
                self._assert_invariants()
        return ActionResult(
            True,
            f"Accepted {action}",
            list(range(start_event + 1, self.state.event_sequence + 1)),
        )

    def try_submit(self, **kwargs: Any) -> ActionResult:
        if observed_repeat_owns_rollback(self):
            return self.submit(**kwargs)
        try:
            return self.submit(**kwargs)
        except (GameRuleError, PermissionDenied, ValueError, ManaPlanError) as exc:
            return ActionResult(False, str(exc), [], state_changed=False, warnings=["State was rolled back."])

    def _dispatch_completed_decision(self, decision: Any) -> None:
        if decision.kind == "trigger.nominate":
            from .trigger_targeting import complete_exchange_nomination
            complete_exchange_nomination(self, decision)
            return
        if decision.kind == "graveyard.order":
            self._complete_graveyard_arrival_order(decision)
            return
        if decision.kind == "exile.pile_choice":
            self._complete_exile_pile_choice(decision)
            return
        from .decision_completion import dispatch_completed_decision
        dispatch_completed_decision(self,decision)

    # ------------------------------------------------------------------
    # Multiplayer London mulligan
    # ------------------------------------------------------------------
    def _opening_hand_signals(self, seat: str) -> dict[str, Any]:
        player = self.state.players[seat]
        lands = 0
        early_mana = 0
        colored_sources: set[str] = set()
        early_actions = 0
        for object_id in player.zones["hand"]:
            record = self.card_record(object_id)
            if not record:
                continue
            if record.is_land:
                lands += 1
                for ability in self._activated_abilities(
                    self.state.cards[object_id]
                ):
                    if not ability.mana_ability:
                        continue
                    for mode in ability.fixed_mana_outputs:
                        colored_sources.update(
                            color
                            for color, amount in mode.bundle.items()
                            if amount and color in "WUBRG"
                        )
            elif record.mana_value <= 2:
                early_actions += 1
                card = self.state.cards[object_id]
                has_compiled_mana = any(
                    ability.mana_ability
                    for ability in self._activated_abilities(card)
                )
                has_compiled_land_search = any(
                    effect.get("op") == "search"
                    for program in self.semantics.programs_for_oracle(
                        record.oracle_id,
                        event="resolve",
                    )
                    for effect in program.effects
                )
                if has_compiled_mana or has_compiled_land_search:
                    early_mana += 1
        commander_colors = sorted(self._commander_identity(seat))
        red_flags: list[str] = []
        if lands == 0:
            red_flags.append("no lands")
        elif lands == 1 and early_mana == 0:
            red_flags.append("one land and no cheap acceleration")
        if lands >= 6:
            red_flags.append("six or more lands")
        missing = [color for color in commander_colors if color not in colored_sources]
        if missing and lands <= 2 and early_mana == 0:
            red_flags.append("thin early color access: " + "".join(missing))
        functional = not red_flags and (2 <= lands <= 5 or (lands == 1 and early_mana >= 1))
        return {
            "lands": lands,
            "cheap_mana": early_mana,
            "other_early_actions": early_actions,
            "visible_source_colors": sorted(colored_sources),
            "commander_colors": commander_colors,
            "red_flags": red_flags,
            "functional_baseline": functional,
        }

    def _mulligan_hand_payload(self, seat: str) -> dict[str, Any]:
        from .rules.mulligan_redraw import mulligan_policy
        player = self.state.players[seat]
        free = self.state.config.effective_free_mulligans(len(self.seats))
        next_mulligans = player.mulligans_taken + 1
        next_penalty = max(0, next_mulligans - free)
        after_free = player.mulligans_taken >= free
        return {
            "hand": [
                {"id": self.state.cards[oid].ref, "name": self.state.cards[oid].printed_name}
                for oid in player.zones["hand"]
            ],
            **({"bottom_on_keep": player.mulligan_penalty,
                "mulligan_reason_required": self.state.config.realistic_mulligan_guard}
               if self.state.config.mulligan_bottom_on_keep_version else {}),
            "hand_size": len(player.zones["hand"]),
            "mulligans_taken": player.mulligans_taken,
            "free_mulligans": free,
            "signals": self._opening_hand_signals(seat),
            "if_mulligan": {
                "draw": self._opening_hand_size(seat),
                "bottom": next_penalty,
                "resulting_hand_size": self._opening_hand_size(seat) - next_penalty,
            },
            "decision_policy": mulligan_policy(self.state.config, after_free, next_penalty, self._opening_hand_size(seat)),
        }

    def _mulligan_limit_reached(self, seat: str) -> bool:
        return self.state.players[seat].mulligan_penalty >= self._opening_hand_size(seat)

    def _issue_mulligan_declaration(
        self,
        *,
        actors: Sequence[str] | None = None,
        index: int = 0,
        mulliganers: Sequence[str] = (),
        round_no: int | None = None,
    ) -> None:
        """Issue the next declaration in turn order for one mulligan round.

        Rule 103.5 has players declare in turn order. Only after every eligible
        player has declared do all mulliganers redraw at the same time. Keeping
        is final, so later rounds contain only players who mulliganed.
        """

        if actors is None:
            from .opening_hand_model import OpeningOrder
            actors = [seat for seat in OpeningOrder.read(self.state).seats if not self.state.players[seat].kept_hand]
            if not actors:
                self._start_game()
                return
            self.state.mulligan_round += 1
            round_no = self.state.mulligan_round
            self._log(
                None,
                "mulligan.round",
                f"Mulligan round {round_no} declarations opened in turn order.",
                {"actors": list(actors)},
                importance=1,
            )
        actor_list = list(actors)
        if round_no is None:
            round_no = self.state.mulligan_round
        if index >= len(actor_list):
            self._perform_mulligan_redraws(list(mulliganers))
            return

        from .rules.mulligan_redraw import MULLIGAN_REDRAW_ACTION, MULLIGAN_REDRAW_OFFER, hand_redraw_offer

        seat = actor_list[index]
        actions = ["keep", "mulligan"]
        if self._mulligan_limit_reached(seat):
            actions = ["keep"]
        continuation = {
            "round": round_no,
            "actors": actor_list,
            "index": index,
            "mulliganers": list(mulliganers),
        }
        if (offer := hand_redraw_offer(self, seat)) is not None:
            actions.append(MULLIGAN_REDRAW_ACTION)
            continuation[MULLIGAN_REDRAW_OFFER] = offer
        self.permissions.issue(
            kind="mulligan.declare",
            role="pilot",
            actors=[seat],
            allowed_actions=actions,
            payload_by_actor={seat: self._mulligan_hand_payload(seat)},
            simultaneous=False,
            continuation=continuation,
        )

    def _complete_mulligan_declaration(self, decision: Any) -> None:
        from .rules.mulligan_redraw import MULLIGAN_REDRAW_ACTION, MULLIGAN_REDRAW_OFFER, commit_hand_redraw

        seat = decision.actors[0]
        response = decision.responses[seat]
        action = response["action"]
        player = self.state.players[seat]
        mulliganers = list(decision.continuation.get("mulliganers") or [])

        if action == MULLIGAN_REDRAW_ACTION:
            commit_hand_redraw(self, seat, decision.continuation.get(MULLIGAN_REDRAW_OFFER))
            self._issue_mulligan_declaration(
                actors=decision.continuation["actors"],
                index=decision.continuation["index"],
                mulliganers=mulliganers,
                round_no=decision.continuation["round"],
            )
            return

        if action == "keep" and self.state.config.mulligan_bottom_on_keep_version and player.mulligan_penalty:
            from .rules.mulligan_redraw import issue_bottom_choices
            issue_bottom_choices(self, [seat], after_keep=decision.continuation)
            return

        if action in ("keep", "bottom"):
            player.kept_hand = True
            player.mulligan_status = "kept"
            self._log(
                seat,
                "mulligan.keep",
                f"{seat} kept {len(player.zones['hand'])} cards after {player.mulligans_taken} mulligan(s).",
                {"hand_size": len(player.zones["hand"]), "mulligans": player.mulligans_taken},
                importance=2,
                changed_players=[seat],
            )
            self._log(
                seat,
                "mulligan.keep.private",
                f"{seat} kept: {', '.join(self.state.cards[oid].printed_name for oid in player.zones['hand'])}.",
                {"objects": [self.state.cards[oid].ref for oid in player.zones["hand"]]},
                visibility=[seat, "analyst"],
                importance=1,
            )
        elif action == "mulligan":
            # Legacy prompts are part of recorded command hashes. Enforce CR 103.5
            # here too, before another seat can be asked or a redraw committed.
            if self._mulligan_limit_reached(seat):
                raise GameRuleError("No further mulligans are permitted at zero cards")
            free = self.state.config.effective_free_mulligans(len(self.seats))
            signals = self._opening_hand_signals(seat)
            if (
                self.state.config.realistic_mulligan_guard
                and player.mulligans_taken >= free
                and signals.get("functional_baseline")
                and not str(response.get("override_reason") or "").strip()
            ):
                raise GameRuleError(
                    f"{seat}'s post-free hand meets the functional baseline. "
                    "Keep it, or resubmit mulligan with override_reason explaining why a six-card hand is preferable."
                )
            mulliganers.append(seat)
            self._log(
                seat,
                "mulligan.declare",
                f"{seat} declared a mulligan in round {decision.continuation.get('round')}.",
                {"round": decision.continuation.get("round")},
                importance=1,
            )
        else:
            raise GameRuleError(f"Invalid mulligan declaration {action}")

        actors = list(decision.continuation.get("actors") or [seat])
        next_index = int(decision.continuation.get("index", 0)) + 1
        self._issue_mulligan_declaration(
            actors=actors,
            index=next_index,
            mulliganers=mulliganers,
            round_no=int(decision.continuation.get("round") or self.state.mulligan_round),
        )

    def _perform_mulligan_redraws(self, mulliganers: list[str]) -> None:
        """Redraw together. Older records bottom immediately after each paid redraw."""

        free = self.state.config.effective_free_mulligans(len(self.seats))
        bottomers: list[str] = []
        for seat in mulliganers:
            player = self.state.players[seat]
            for object_id in list(player.zones["hand"]):
                self.move_card(object_id, "library", log=False)
            self.shuffle_library(seat, reason="mulligan")
            player.mulligans_taken += 1
            player.mulligan_penalty = max(0, player.mulligans_taken - free)
            draw_count = self._opening_hand_size(seat)
            self.draw(seat, draw_count, reason="mulligan", private=True)
            bottom_now = player.mulligan_penalty and not self.state.config.mulligan_bottom_on_keep_version
            player.mulligan_status = "bottoming" if bottom_now else "pending"
            self._log(
                seat,
                "mulligan.redraw",
                f"{seat} redrew {'seven' if draw_count == 7 else draw_count}; penalty is {player.mulligan_penalty} bottom card(s).",
                {"mulligans": player.mulligans_taken, "bottom": player.mulligan_penalty},
                importance=2,
                changed_players=[seat],
            )
            if bottom_now:
                bottomers.append(seat)

        if bottomers:
            from .rules.mulligan_redraw import issue_bottom_choices
            issue_bottom_choices(self, bottomers)
            return
        if all(player.kept_hand for player in self.state.players.values()):
            self._start_game()
        else:
            self._issue_mulligan_declaration()

    def _complete_mulligan_bottom(self, decision: Any) -> None:
        for seat in decision.actors:
            player = self.state.players[seat]
            response = decision.responses[seat]
            values = list(
                response.get("cards")
                or response.get("card_ids")
                or response.get("bottom")
                or []
            )
            required = player.mulligan_penalty
            if len(values) != required:
                raise GameRuleError(f"{seat} must bottom exactly {required} card(s)")
            resolved: list[str] = []
            for value in values:
                card = self._resolve_object(seat, str(value), zones={"hand"}, owned_only=True)
                if card.object_id in resolved:
                    raise GameRuleError("The same card cannot be bottomed twice")
                resolved.append(card.object_id)
            for object_id in resolved:
                self.move_card(object_id, "library", position="bottom", log=False)
            player.mulligan_status = "pending"
            self._log(
                seat,
                "mulligan.bottom",
                f"{seat} bottomed {required} card(s); current hand size {len(player.zones['hand'])}.",
                {"count": required},
                importance=2,
                changed_objects=resolved,
                changed_players=[seat],
            )
        if self.state.config.mulligan_bottom_on_keep_version:
            self._complete_mulligan_declaration(decision)
            return
        self._issue_mulligan_declaration()

    # ------------------------------------------------------------------
    # Turn scheduler, delayed triggers, and priority
    # ------------------------------------------------------------------
    def _start_game(self) -> None:
        self.turn_steps.start_game()

    def schedule_extra_turn(self, seat: str, *, source: str | None = None) -> TurnEntry:
        return self.turn_steps.schedule_extra_turn(seat, source=source)

    def schedule_extra_turns(
        self, seats: Sequence[str], *, source: str | None = None,
        after_turn_id: str | None = None,
    ) -> tuple[TurnEntry, ...]:
        return self.turn_steps.schedule_extra_turns(
            seats, source=source, after_turn_id=after_turn_id,
        )

    def _next_normal_player(self) -> str:
        return self.turn_steps.next_normal_player()

    def _select_next_turn(self) -> TurnEntry:
        return self.turn_steps.select_next_turn()

    def _begin_turn(self, entry: TurnEntry) -> None:
        self.turn_steps.begin_turn(entry)

    def _expire_goad_designations(self, player: str, *, departed_turn: bool = False) -> None:
        """Expire CR 701.15 designations at the observed next-turn boundary."""

        turns_begun = self.state.players[player].turns_begun
        expiry_boundary = turns_begun + int(departed_turn)
        changed: list[str] = []
        for card in self.state.cards.values():
            retained = [
                designation
                for designation in card.goaded_by
                if not (
                    designation.player == player
                    and designation.expires_at_turns_begun <= expiry_boundary
                )
            ]
            if len(retained) != len(card.goaded_by):
                card.goaded_by = retained
                changed.append(card.object_id)
        if changed:
            boundary = "would have begun" if departed_turn else "began"
            self._log(
                player,
                "permanent.goad.expire",
                f"{len(changed)} goad designation(s) expired as {player}'s turn {boundary}.",
                {
                    "player": player,
                    "turns_begun": turns_begun,
                    **({"departed_turn": True} if departed_turn else {}),
                    "objects": [
                        self.state.cards[object_id].ref
                        for object_id in changed
                    ],
                },
                importance=1,
                changed_objects=changed,
            )

    def _clear_mana(self, *, reason: str, ending_combat: bool = False) -> None:
        from .rules.step_mana_retention import current_mana_retention

        retention, converting = current_mana_retention(self)
        for seat, player in self.state.players.items():
            clear_mana_undo_stack(player.stats)
            lost = clear_step_mana(
                player, phase=self.state.phase, step="end_combat" if ending_combat else self.state.step,
                convert_color=converting.get(seat) if isinstance(converting, dict) else ("C" if seat in converting else None),
                preserve_colors=retention.get(seat, ()), turn_sequence=self.state.turn_sequence,
            )
            if lost:
                self._log(seat, "mana.empty", f"{seat}'s mana pool emptied.", {"lost": lost, "reason": reason}, importance=0, changed_players=[seat])

    def _enter_step(
        self,
        *,
        held_triggers: Sequence[StackItem] = (),
        phase: str | None = None,
        step: str | None = None,
        active: str | None = None,
    ) -> None:
        if phase is None:
            if step is not None or active is not None:
                raise StateInvariantError(
                    "A step callback requires phase, step, and active player"
                )
            self.turn_steps.enter_step(held_triggers=held_triggers)
            return
        if step is None or active is None:
            raise StateInvariantError(
                "A step callback requires phase, step, and active player"
            )

        if step == "untap":
            untap_step_coordination.coordinate_untap_step(
                self,
                phase=phase,
                step=step,
                active_player=active,
                held_triggers=held_triggers,
            )
            return

        waiting_at_priority = turn_counter_coordination.coordinate_turn_counter_step(
            self, active, phase, step, held_triggers
        )
        if waiting_at_priority is None:
            return

        if step == "cleanup":
            # Abilities can trigger at the beginning of cleanup, but CR
            # 514.1-2 happen before those waiting triggers are put on the
            # stack and before the exceptional priority window.  Enqueue
            # represented semantic triggers now without stabilizing them.
            cleanup_triggers = collect_trigger_items(
                self,
                "step.begin",
                {"phase": phase, "step": step, "player": active},
                held_triggers=waiting_at_priority,
            )
            enqueue_trigger_batch(self, cleanup_triggers)
            hand = self.state.players[active].zones["hand"]
            maximum = effective_maximum_hand_size(self, active)
            excess = 0 if maximum is None else len(hand) - maximum
            if excess > 0:
                self.permissions.issue(
                    kind="cleanup.discard",
                    role="pilot",
                    actors=[active],
                    allowed_actions=["discard"],
                    payload_by_actor={
                        active: {
                            "count": excess,
                            "hand": [
                                {
                                    "id": self.state.cards[oid].ref,
                                    "name": self.state.cards[
                                        oid
                                    ].printed_name,
                                }
                                for oid in hand
                            ],
                        }
                    },
                )
                return
            self._finish_cleanup()
            return

        if step in {"upkeep", "beginning_combat", "end_step", "end_combat"}:
            # CR 502.4, 503.1a. A skipped boundary may carry untap occurrences
            # into a later phase. Discover all new occurrences before ordering.
            context = (
                control_history.upkeep_trigger_context(self.state, phase, step, active)
                if step == "upkeep"
                else {"phase": phase, "step": step, "player": active}
            )
            if step == "end_step" and self.state.additional_end_steps is not None:
                from .additional_end_step_model import END_STEP_INSTANCE_FIELD

                context[END_STEP_INSTANCE_FIELD] = self.state.additional_end_steps.current.to_dict()
            if step == "beginning_combat" and active in self.active_seats:
                sides = self._combat_sides()
                if sides.shared or getattr(self.state.config, "multiplayer", None) is not None:
                    context["combat_sides"] = sides.snapshot()
            queue = self.state.main_phase_extra_combats
            if step == "beginning_combat" and queue is not None and queue.combat_grant is not None:
                from .extra_combat_model import MAIN_PHASE_COMBAT_GRANT_FIELD

                context[MAIN_PHASE_COMBAT_GRANT_FIELD] = queue.combat_grant
            waiting_triggers = collect_trigger_items(
                self,
                "step.begin",
                context,
                held_triggers=waiting_at_priority,
            )
            from .turn_priority_model import priority_members
            if step == "end_step" and self.state.monarch in priority_members(self.state, active):
                monarch = str(self.state.monarch)
                waiting_triggers.append(
                    self._monarch_trigger(
                        controller=monarch,
                        label="The monarch — draw a card",
                        effects=(
                            {
                                "op": "draw",
                                "player": monarch,
                                "count": 1,
                                "private": True,
                                "reason": "the monarch's end-step trigger",
                            },
                        ),
                        context={
                            "event": "step.begin",
                            "phase": phase,
                            "step": step,
                            "player": monarch,
                            "monarch_at_trigger": monarch,
                            "inherent_rule": "CR 725.2a",
                        },
                    )
                )
            enqueue_trigger_batch(self, waiting_triggers)
            self._grant_priority(active)
            return

        if step == "draw":
            # Draw choices can suspend and reload. Retain these occurrences
            # in the existing pending batch, with no placement or priority
            # until _complete_draw_step_entry stabilizes. Snapshot watchers
            # now, before the draw can change their characteristics or zone.
            occurrences = collect_trigger_items(
                self, "step.begin", {"phase": phase, "step": step, "player": active},
                held_triggers=waiting_at_priority,
            )
            if self._semantic_pause_annotation() is not None:
                return
            enqueue_trigger_batch(self, occurrences)
            self.turn_steps.enter_draw_step(active)
            return

        if not turn_counter_coordination.complete_ordinary_priority_step_entry(
            self,
            waiting_at_priority,
            grant_priority=False,
        ):
            return
        if step == "declare_attackers":
            self._issue_attackers()
            return
        if step == "declare_blockers":
            self._begin_blocker_decisions()
            return
        if step == "combat_damage":
            self._begin_combat_damage()
            return
        self._grant_priority(active)

    def _advance_step(
        self,
        *,
        held_triggers: Sequence[StackItem] = (),
    ) -> None:
        self.turn_steps.advance_step(held_triggers=held_triggers)

    def _finish_combat_phase(self) -> None:
        """Remove every represented object from combat at the CR 511.3 boundary."""

        changed_objects: list[str] = []
        for card in sorted(
            self.state.cards.values(),
            key=lambda candidate: (candidate.ref, candidate.object_id),
        ):
            if card.attacking is None and card.blocking is None:
                continue
            card.attacking = None
            card.blocking = None
            changed_objects.append(card.object_id)
        previous = self.state.combat
        self.state.combat = previous.fresh()
        from .semantic_runtime.static_control_01_runtime import clear_overencumbered_combat_lock
        clear_overencumbered_combat_lock(self.state)
        self._log(
            None,
            "combat.end",
            "The combat phase ended and all objects were removed from combat.",
            {
                "attackers": len(previous.attackers),
                "blockers": sum(
                    len(blockers)
                    for blockers in previous.blockers.values()
                ),
                "defending_players": list(previous.defending_players),
            },
            importance=0,
            changed_objects=changed_objects,
        )

    def _remove_object_from_combat(
        self,
        card: CardInstance,
        *,
        reason: str,
    ) -> bool:
        """Clear one object's represented CR 506.4 combat relationships."""

        previous = (block_triggers.live_counterparts(self.state.combat)
                    if self.state.combat.blockers and not getattr(self, "_combat_removal_batch", False)
                    else None)
        removal = remove_combat_relationships(
            self.state.combat,
            card.object_id,
        )
        was_attacker = card.attacking is not None or removal.was_attacker
        was_blocker = card.blocking is not None
        if not (
            was_attacker or was_blocker or removal.removed_as_blocker
        ):
            return False

        card.attacking = None
        card.blocking = None
        self._log(
            card.controller,
            "combat.remove",
            f"{card.ref} was removed from combat.",
            {
                "object": card.ref,
                "was_attacking": was_attacker,
                "was_blocking": was_blocker or removal.removed_as_blocker,
                "reason": reason,
            },
            importance=1,
            changed_objects=[card.object_id],
            changed_players=[card.controller],
        )
        if previous is not None:
            block_triggers.dispatch_count_changes(self, previous)
        return True

    @characteristic_read_method
    def _remove_invalid_combat_objects(self) -> bool:
        """Remove represented combatants invalidated by CR 506.4 state."""

        if not self.state.combat.blockers:
            return CommanderEngine._remove_invalid_combat_batch(self)
        previous = block_triggers.live_counterparts(self.state.combat)
        outer = getattr(self, "_combat_removal_batch", False)
        self._combat_removal_batch = True
        try:
            changed = CommanderEngine._remove_invalid_combat_batch(self)
        finally:
            if outer:
                self._combat_removal_batch = True
            else:
                del self._combat_removal_batch
        if changed and not outer and previous.neighbors:
            with release_characteristic_reads(self):
                block_triggers.dispatch_count_changes(self, previous)
        return changed

    def _remove_invalid_combat_batch(self) -> bool:
        candidates: list[CardInstance] = []
        candidate_ids: set[str] = set()
        for object_id in self.state.combat.attackers:
            card = self.state.cards.get(object_id)
            if card is not None and object_id not in candidate_ids:
                candidates.append(card)
                candidate_ids.add(object_id)
        for object_id in self.state.combat.blocker_object_ids():
            card = self.state.cards.get(object_id)
            if card is not None and object_id not in candidate_ids:
                candidates.append(card)
                candidate_ids.add(object_id)

        from .rules.team_combat import TeamCombat
        from .combat_relationship_state import stabilize_attack_recipients
        changed = stabilize_attack_recipients(self)
        for card in candidates:
            card_types, _, _ = self._effective_type_parts(card)
            invalid_reason: str | None = None
            if card.zone != "battlefield":
                invalid_reason = "left the battlefield"
            elif card.phased_out:
                invalid_reason = "phased out"
            elif "creature" not in card_types:
                invalid_reason = "stopped being a creature"
            elif "battle" in card_types:
                invalid_reason = "became a Battle"
            elif (
                card.object_id in self.state.combat.attackers
                and card.controller not in TeamCombat.read(self).attacking
            ):
                invalid_reason = "attacker control changed"
            if invalid_reason is not None:
                with release_characteristic_reads(self):
                    changed = self._remove_object_from_combat(card, reason=invalid_reason) or changed
        return changed

    def _active_cleanup_frame(self) -> dict[str, Any] | None:
        return self.turn_steps.active_cleanup_frame()

    def _remove_cleanup_frames(self) -> None:
        self.turn_steps.remove_cleanup_frames()

    def _finish_cleanup(self) -> None:
        self.turn_steps.finish_cleanup()

    def _end_turn_now(self, *, actor: str, reason: str) -> None:
        self.turn_steps.end_turn_now(actor=actor, reason=reason)

    def _grant_priority(self, seat: str | None) -> None:
        self.turn_priority.grant_priority(seat)

    def _issue_priority(
        self, seat: str, hints: Mapping[str, Any] | None = None
    ) -> Any:
        return self.turn_priority.issue_priority(seat, hints)

    def _complete_priority(self, decision: Any) -> None:
        self.turn_priority.complete_priority(decision)

    def _set_yield(self, seat: str, value: Any) -> None:
        self.turn_priority.set_yield(seat, value)

    @staticmethod
    def _signature_hash(value: Any) -> str:
        return TurnPriorityDecisionOwner.signature_hash(value)

    def _stack_signature(self) -> str:
        return self.turn_priority.stack_signature()

    def meaningful_action_signature(
        self,
        seat: str,
        hints: Mapping[str, Any] | None = None,
    ) -> str:
        """Hash the currently executable strategic choices visible to ``seat``.

        Ordinary tap-for-mana actions are deliberately absent. They are payment
        mechanics for the cast/activation choices that do appear here and must
        not turn every empty priority pass into an LLM task.
        """

        return self.turn_priority.meaningful_action_signature(seat, hints)

    def _optimization_stats(self, seat: str) -> dict[str, Any]:
        return self.turn_priority.optimization_stats(seat)

    def _increment_optimization(self, seat: str, key: str) -> None:
        self.turn_priority.increment_optimization(seat, key)

    def _yield_stop_reason(
        self, seat: str, action_signature: str | None = None
    ) -> str | None:
        return self.turn_priority.yield_stop_reason(seat, action_signature)

    def _yield_stopped(self, seat: str) -> bool:
        return self._yield_stop_reason(seat) is not None

    def _can_auto_pass(
        self,
        seat: str,
        *,
        action_signature: str,
        meaningful: bool,
    ) -> tuple[bool, str | None]:
        return self.turn_priority.can_auto_pass(
            seat,
            action_signature=action_signature,
            meaningful=meaningful,
        )

    def _signature_has_actions(
        self, seat: str, hints: Mapping[str, Any] | None = None
    ) -> bool:
        return self.turn_priority.signature_has_actions(seat, hints)

    def _record_action_opportunity(
        self,
        seat: str,
        *,
        hints: Mapping[str, Any],
        action_signature: str,
        outcome: str,
        yield_invalidation: str | None = None,
    ) -> dict[str, Any]:
        return self.turn_priority.record_action_opportunity(
            seat,
            hints=hints,
            action_signature=action_signature,
            outcome=outcome,
            yield_invalidation=yield_invalidation,
        )

    def _pass_priority(self, seat: str, *, automatic: bool = False) -> None:
        self.turn_priority.pass_priority(seat, automatic=automatic)

    def pump(self, *, max_transitions: int | None = None) -> None:
        """Run deterministic system transitions until an external decision is needed."""
        self.turn_priority.pump(max_transitions=max_transitions)

    def _manual_active_main_phase_window(self, seat: str) -> bool:
        """Keep browser play under the active player's explicit control.

        Simulation providers can retain empty-window auto-passing. Interactive
        games opt in so an empty stack never carries the active player through
        either main phase without an explicit pass.
        """

        return self.turn_priority.manual_active_main_phase_window(seat)

    def _semantic_pause_annotation(self) -> dict[str, Any] | None:
        return next(
            (
                annotation
                for annotation in reversed(self.state.annotations)
                if annotation.get("kind") == "semantic_unsupported"
                and annotation.get("active", True)
            ),
            None,
        )

    def _pause_for_unsupported_semantic(
        self,
        *,
        item: StackItem | None = None,
        program: SemanticProgram | None = None,
        event: str | None = None,
        source: CardInstance | None = None,
    ) -> None:
        if self._semantic_pause_annotation() is not None:
            return
        label = (
            item.label
            if item is not None
            else source.printed_name
            if source is not None
            else "unsupported material semantic"
        )
        semantic_key = (
            item.semantic_key
            if item is not None
            else program.key
            if program is not None
            else None
        )
        trust_level = (
            program.trust_level if program is not None else "unresolved"
        )
        if (
            program is not None
            and program.trust_level == "trusted"
            and not self.semantic_program_is_current_trusted(program)
        ):
            trust_level = "source_hash_drift"
        annotation = {
            "kind": "semantic_unsupported",
            "active": True,
            "label": label,
            "semantic_key": semantic_key,
            "trust_level": trust_level,
            "stack": item.ref if item is not None else None,
            "event": event,
            "turn_sequence": self.state.turn_sequence,
            "phase": self.state.phase,
            "step": self.state.step,
            "semantic_policy": self.state.config.semantic_policy,
        }
        self.state.annotations.append(annotation)
        self.state.priority_player = None
        self._log(
            None,
            "fidelity.semantic_unsupported",
            (
                f"Paused before resolving material behavior for {label} "
                "under trusted-only semantic policy."
            ),
            annotation,
            importance=3,
        )

    # ------------------------------------------------------------------
    # Mana, land plays, spells, and abilities
    # ------------------------------------------------------------------
    def _registered_commander_identity(self, seat: str) -> frozenset[str] | None:
        from .designated_construction import registered_identity
        return registered_identity(self.state, self.card_db, seat)

    def _commander_identity(self, seat: str) -> set[str]:
        return set(self._registered_commander_identity(seat) or ())

    @staticmethod
    def _mana_restriction_allows(
        restriction: str,
        spend_context: str | None,
    ) -> bool:
        return mana_restriction_allows(restriction, spend_context)

    def _spell_mana_spend_context(self, type_line: str) -> str:
        return spell_mana_spend_context(type_line)

    def available_mana_sources(
        self,
        seat: str,
        *,
        spend_context: str | None = None,
    ) -> list[ManaSource]:
        from .rules.storage_mana import append_sources
        return append_sources(self, seat, available_mana_sources(
            self,
            seat,
            spend_context=spend_context,
        ))

    def _activate_mana_plan(
        self,
        seat: str,
        activations: Sequence[Mapping[str, Any]],
        *,
        spend_context: str | None = None,
        payment_id: str | None = None,
        replacement_selections_by_event: Mapping[str, Any] | None = None,
        preserve_source_id: str | None = None,
    ) -> None:
        complete_mana_plan_activations(
            self,
            seat,
            activations,
            spend_context=spend_context,
            payment_id=payment_id,
            replacement_selections_by_event=replacement_selections_by_event,
            preserve_source_id=preserve_source_id,
        )

    def _pay_for_cost(
        self,
        seat: str,
        requirements: dict[str, int],
        response: Mapping[str, Any],
        *,
        exclude_sources: set[str] | None = None,
        spend_context: str | None = None,
        snow_required: int = 0,
        preserve_source_id: str | None = None,
        unavailable_for_reply: frozenset[str] = frozenset(),
    ) -> ManaCostPayment:
        from .cost_payments import pay_for_cost

        return pay_for_cost(self, seat, requirements, response, exclude_sources=exclude_sources,
            spend_context=spend_context, snow_required=snow_required, preserve_source_id=preserve_source_id,
            unavailable_for_reply=unavailable_for_reply)

    def _check_priority(self, seat: str) -> None:
        from .turn_priority_model import priority_members
        if seat not in priority_members(self.state, self.state.priority_player):
            raise GameRuleError(f"{seat} does not have priority")

    def _is_main_phase(self) -> bool:
        """Return whether the scheduler is at either CR 505 main phase."""

        return (self.state.phase, self.state.step) in {
            ("precombat_main", "main"),
            ("postcombat_main", "main"),
        }

    def _sorcery_timing(self, seat: str) -> None:
        from .turn_priority_model import priority_members
        if seat not in priority_members(self.state, self.state.active_player):
            raise GameRuleError("Sorcery-speed action requires the active player")
        if not self._is_main_phase():
            raise GameRuleError("Sorcery-speed action requires a main phase")
        if self.state.stack:
            raise GameRuleError("Sorcery-speed action requires an empty stack")

    def _temporary_play_permission(
        self,
        seat: str,
        card: CardInstance,
    ) -> Mapping[str, Any] | None:
        permission = temporary_play_permission_for_view(self, seat, card)
        opponent_library_permission = current_opponent_library_exile_play_permission(self.state, seat, card)
        if opponent_library_permission is not None and opponent_library_permission.get("permanent_only"):
            from .rules.private_opponent_top_exile import private_permanent_cast_face
            if private_permanent_cast_face(self.card_record(card), card):
                opponent_library_permission = {**opponent_library_permission, "allow_spell": True}
        if opponent_library_permission is None:
            from .rules.summon_brynhildr import brynhildr_lore_play_permission

            opponent_library_permission = brynhildr_lore_play_permission(self, seat, card)
        if opponent_library_permission is None:
            from .rules.private_opponent_top_exile import controller_private_top_exile_play_permission

            opponent_library_permission = controller_private_top_exile_play_permission(self, seat, card)
        if permission is None:
            return opponent_library_permission
        if opponent_library_permission is not None:
            return {
                **permission, "allow_land": bool(permission.get("allow_land", True) or opponent_library_permission["allow_land"]),
                "allow_spell": bool(permission.get("allow_spell", True) or opponent_library_permission["allow_spell"]),
                "without_mana_cost": bool(
                    (permission.get("without_mana_cost") and permission.get("allow_spell", True))
                    or (opponent_library_permission.get("without_mana_cost") and opponent_library_permission.get("allow_spell", True))
                ),
            }
        return permission

    def _compiled_land_play_permission(
        self,
        seat: str,
        card: CardInstance,
        *,
        land_face: Mapping[str, Any] | None = None,
    ) -> bool:
        return compiled_land_play_permission(self, seat, card, land_face=land_face)

    @staticmethod
    def _land_play_faces(record: CardRecord) -> list[dict[str, Any] | None]:
        """Return the faces a player may choose for an ordinary land play."""

        def playable(face):
            # CR 604.6. Only an unconditional standalone self restriction
            # on the prospective face applies to this attempted play.
            name = face.get("name") if face else getattr(record, "name", None)
            text = face.get("oracle_text") if face else getattr(record, "oracle_text", "")
            forbidden = {"You can't play this card.", "You can't play this land."}
            if name:
                forbidden.add(f"You can't play {name}.")
            return forbidden.isdisjoint(str(text or "").splitlines())

        if record.layout == "modal_dfc" and record.faces:
            return [
                dict(face)
                for face in record.faces
                if "land" in str(face.get("type_line") or "").casefold() and playable(face)
            ]
        if record.faces:
            front = dict(record.faces[0])
            if "land" in str(front.get("type_line") or "").casefold() and playable(front):
                return [front]
            return []
        return [None] if record.is_land and playable(None) else []

    def _land_entry_life_amount(
        self,
        record: CardRecord,
        face: Mapping[str, Any] | None = None,
    ) -> int:
        try:
            return typed_entry_life_payment_amount(
                self,
                record,
                prospective_name=(
                    str(face.get("name") or "") if face is not None else None
                ),
            )
        except SemanticNodeError as exc:
            raise GameRuleError(str(exc)) from exc

    def _play_land(self, seat: str, response: Mapping[str, Any], *, resolving=None) -> None:
        from .object_query import ObjectQueryError, require_attempting_player

        try:
            seat = require_attempting_player(seat, self.state)
        except ObjectQueryError as exc:
            raise GameRuleError("Invalid land player") from exc
        if resolving is None:
            self._check_priority(seat)
            timing = land_play_timing_window(self.state, seat)
            if timing is None:
                self._sorcery_timing(seat)
        else:
            response = resolving_land_play_response(self, seat, resolving)
        player = self.state.players[seat]
        selected_permission = selected_land_play_permission(self, seat, response if resolving is None else {})
        raw_from = str(response.get("from") or "hand")
        card = self._resolve_object(
            seat,
            str(response.get("card") or response.get("id")),
            zones={raw_from},
            owned_only=False,
        )
        from .object_query import contextual_you
        seat = contextual_you(card, attempting_player=seat)
        record = self.card_record(card)
        if not record:
            raise GameRuleError(f"{card.printed_name} is not a land")
        requested_face = str(response.get("face") or "")
        legal_faces = self._land_play_faces(record)
        face = next(
            (
                candidate
                for candidate in legal_faces
                if candidate is not None
                and str(candidate.get("name") or "").casefold()
                == requested_face.casefold()
            ),
            None,
        )
        if requested_face and face is None:
            raise GameRuleError(
                f"{requested_face!r} is not a playable land face of {record.name}"
            )
        if not requested_face:
            if len(legal_faces) != 1:
                raise GameRuleError("Choose which land face to play")
            face = legal_faces[0]
        if not legal_faces:
            raise GameRuleError(f"{card.printed_name} is not a land")
        if resolving is None and not land_play_timing_matches(timing, card, record, face):
            self._sorcery_timing(seat)
        if resolving is None and not self._compiled_land_play_permission(seat, card, land_face=face):
            raise GameRuleError(
                f"Playing {card.printed_name} from {card.zone} is not "
                "authorized by a compiled zone permission."
            )
        from .semantic_runtime.entry_admission import creature_card_entry_is_prohibited

        if creature_card_entry_is_prohibited(self, card):
            raise GameRuleError("This card cannot enter the battlefield from its current zone")
        if "enters_tapped" in response or "tapped" in response:
            raise GameRuleError("Land entry state is derived by the rules engine")
        raw_entry_selections = response.get(
            "_entry_replacement_selections", ()
        )
        if not isinstance(raw_entry_selections, (list, tuple)):
            raise GameRuleError("Land-entry replacement journal is malformed")
        pay_entry_life = bool(response.get("pay_life", False))
        entry_life_amount = self._land_entry_life_amount(record, face)
        if pay_entry_life:
            from .land_entry_coordination import validate_explicit_land_entry_payment

            validate_explicit_land_entry_payment(self, seat, entry_life_amount)
        life_before = player.life
        origin = card.zone
        from .opponent_library_exile import consume_free_one_batch
        consume_free_one_batch(self.state, seat, card)
        card.annotations.pop("temporary_play_permission", None)
        if resolving is None and origin == "exile" and card.face_down:
            from .zone_object_state import reveal_exiled_card

            reveal_exiled_card(card, viewers=self.seats)
        self.move_card(
            card.object_id,
            "battlefield",
            controller=seat,
            putting_player=seat,
            entry_pay_life=pay_entry_life,
            enter_face=(str(face.get("name")) if face is not None else None),
            reason="land play",
            log=False,
            semantic_events=True,
            replacement_selections=tuple(raw_entry_selections),
        )
        tapped = card.tapped
        life_paid = life_before - player.life
        consume_land_play_permission(self, seat, selected_permission, played_card=card,
                                     type_line=land_play_face_type_line(record, face))
        record_committed_land_play(self, seat, card.logical_object_id)
        self._log(
            seat,
            "land.play",
            f"{seat} played {card.ref} "
            f"{str(face.get('name')) if face is not None else card.printed_name}"
            f"{' tapped' if tapped else ''}.",
            {
                "object": card.ref,
                "tapped": tapped,
                "life_paid": life_paid,
                "face": str(face.get("name")) if face is not None else None,
            },
            importance=2,
            changed_objects=[card.object_id],
            changed_players=[seat],
        )
        dispatch_semantic_event(self, LAND_PLAY_EVENT, {
            "player": seat,
            "from": origin,
            **physical_card_event_context(self.state, card),
        }, played_land_reference=card.ref)
        if resolving is not None:
            return
        # CR 117.5 and 704.3 require state-based actions and waiting triggers
        # to be handled before the active player receives priority after this
        # special action.  Without this boundary, an enters trigger created by
        # a land play could remain queued while the player cast another spell
        # or even advanced to the next step.
        self.turn_priority.complete_special_action(seat)

    def _select_cast_face(self, record: CardRecord, face_name: str | None) -> dict[str, Any] | None:
        if not record.faces:
            return None
        if face_name:
            for face in record.faces:
                if str(face.get("name") or "").casefold() == face_name.casefold():
                    return dict(face)
            raise GameRuleError(f"{face_name!r} is not a face of {record.name}")
        return dict(record.faces[0])

    @staticmethod
    def _front_face(record: CardRecord) -> dict[str, Any] | None:
        return dict(record.faces[0]) if record.faces else None

    @staticmethod
    def _trusted_generic_spell(record: CardRecord) -> bool:
        """Whether the spell's ordinary permanent resolution is core rules.

        A permanent's static, triggered, and activated abilities do not make
        casting the permanent itself illegal.  Those abilities are evaluated
        independently when their event occurs; strict semantic policy can
        still pause before an unsupported ability mutates state.  Blocking the
        cast based on unrelated Oracle text made ordinary creatures and
        commanders disappear from legal actions.
        """

        return record.is_permanent_spell

    def _compiled_zone_cast_permission(
        self,
        seat: str,
        card: CardInstance,
    ) -> bool:
        """Return whether a trusted static permission allows this zone cast."""
        return compiled_zone_cast_permission(self, seat, card)

    def _cast(
        self,
        seat: str,
        response: Mapping[str, Any],
        *,
        authorized_from_zone: str | None = None,
        authorized_cost_option: Mapping[str, Any] | None = None,
        required_face: str | None = None,
        force_without_mana_cost: bool = False,
        ignore_priority: bool = False,
        ignore_timing: bool = False,
        during_resolution: bool = False,
        authorized_hand_incarnation: str | None = None,
    ) -> None:
        request = CastProposalRequest.from_submission(
            seat,
            response,
            authorized_from_zone=authorized_from_zone,
            authorized_cost_option=authorized_cost_option,
            required_face=required_face,
            force_without_mana_cost=force_without_mana_cost,
            ignore_priority=ignore_priority,
            ignore_timing=ignore_timing,
            during_resolution=during_resolution,
            authorized_hand_incarnation=authorized_hand_incarnation,
        )
        try:
            with characteristic_read_frame(self):
                proposal = build_cast_proposal(self, request)
            commit_cast(self, proposal, response)
        except CastProposalError as exc:
            raise GameRuleError(str(exc)) from exc

    def _activated_abilities(self, card: CardInstance) -> tuple[ActivatedAbility, ...]:
        return activated_abilities(self, card)

    @staticmethod
    def _semantic_key_for_ability(
        source: CardInstance,
        ability: ActivatedAbility,
    ) -> str:
        if ability.builtin_semantic_key is not None:
            return ability.builtin_semantic_key
        return f"{source.oracle_id}:ability:{ability.ability_id}"

    def _legendary_creatures_controlled(self, seat: str) -> int:
        total = 0
        for object_id in self.state.players[seat].zones["battlefield"]:
            card = self.state.cards[object_id]
            if card.controller != seat or card.phased_out:
                continue
            type_line = str(read_characteristic_field(self, card, "type_line") or "").casefold()
            if "legendary" in type_line and "creature" in type_line:
                total += 1
        return total

    def _pay_ability_choice_costs(
        self,
        seat: str,
        source: CardInstance,
        ability: ActivatedAbility,
        response: Mapping[str, Any],
    ) -> list[str]:
        values = list(response.get("cost_cards") or response.get("cost_objects") or [])
        required = sum(choice.count for choice in ability.choices)
        if len(values) != required:
            if required:
                raise GameRuleError(f"Ability requires exactly {required} selected cost card(s)")
            if values:
                raise GameRuleError("This ability has no selectable card cost")
        used: list[str] = []
        cursor = 0
        for choice in ability.choices:
            for _ in range(choice.count):
                value = str(values[cursor])
                cursor += 1
                if value not in activation_choice_candidates(
                    self, seat, source, choice
                ):
                    raise GameRuleError(
                        f"{value} is not eligible to pay this activation cost"
                    )
                if choice.zone == "battlefield":
                    card = self._resolve_object(
                        seat,
                        value,
                        zones={"battlefield"},
                        controlled_only=True,
                    )
                else:
                    card = self._resolve_object(
                        seat,
                        value,
                        zones={choice.zone},
                        owned_only=True,
                    )
                if card.object_id in used:
                    raise GameRuleError("The same object cannot pay the same activation cost twice")
                if choice.another and card.object_id == source.object_id:
                    raise GameRuleError("An 'another' cost cannot use the ability source")
                # activation_choice_candidates already checked the effective
                # type and zone for this exact reference before resolution.
                used.append(card.object_id)
                typed_cost = choice.fixed_zone_change_cost()
                destination = (
                    typed_cost.destination_zone
                    if typed_cost is not None
                    else {
                        "return": "hand",
                        "exile": "exile",
                    }.get(choice.kind, "graveyard")
                )
                from .semantic_runtime.zone_life_followup import zone_life_cost_selections

                raw_journal = response.get(
                    "_mana_replacement_selections"
                ) or {}
                if not isinstance(raw_journal, Mapping):
                    raise GameRuleError(
                        "Activation replacement journal is malformed"
                    )
                zone_entries = tuple(
                    (event_id, selections)
                    for event_id, selections in raw_journal.items()
                    if type(event_id) is str
                    and event_id.startswith("zone.change:")
                    and event_id.endswith(f":{card.ref}")
                )
                if len(zone_entries) > 1:
                    raise GameRuleError(
                        "Activation replacement journal is ambiguous"
                    )
                selections = zone_entries[0][1] if zone_entries else ()
                if not isinstance(selections, (list, tuple)):
                    raise GameRuleError(
                        "Activation replacement selections are malformed"
                    )
                self.move_card(
                    card.object_id,
                    destination,
                    reason="activated ability cost",
                    semantic_events=True,
                    replacement_selections=(*selections, *zone_life_cost_selections(raw_journal, card.ref)),
                    transition_kind=cost_transition_kind(
                        typed_cost.log_kind
                        if typed_cost is not None
                        else choice.kind
                    ),
                )
        return used

    def _mana_output_for_ability(
        self,
        seat: str,
        source: CardInstance,
        ability: ActivatedAbility,
        response: Mapping[str, Any],
    ) -> dict[str, int]:
        return mana_output_for_ability(
            self, seat, source, ability, response
        )

    def _mana_modes_for_ability(
        self,
        seat: str,
        source: CardInstance,
        ability: ActivatedAbility,
    ) -> tuple[ManaMode, ...]:
        return mana_modes_for_ability(self, seat, source, ability)

    def _recordless_mana_modes(
        self,
        seat: str,
        source: CardInstance,
    ) -> list[ManaMode]:
        """Return safely executable modes for a rules-created token.

        A token can have complete characteristics without a Scryfall-backed
        CardRecord.  Only a represented tap-mana ability whose remaining costs
        are fully compiled is eligible for automatic payment.
        """

        compiled_modes: list[ManaMode] = []
        for ability in self._activated_abilities(source):
            if (
                not ability.mana_ability
                or source.zone not in ability.zones
                or not ability.tap_source
                or not ability.compiled_cost
                or sum(ability.mana.values())
                or ability.choices
                or ability.untap_source
                or ability.discard_source
                or ability.exile_source
                or ability.life_payment
                or ability.energy_payment
                or ability.random_discard_payment
                or ability.loyalty_delta is not None or ability.source_counter_removal_cost is not None
                or activation_condition_status(
                    self, seat, ability, source
                )[0]
                != "payable"
            ):
                continue
            for mode in self._mana_modes_for_ability(
                seat, source, ability
            ):
                compiled_modes.append(
                    ManaMode(
                        mode.bundle,
                        conditional=mode.conditional,
                        restriction=mode.restriction,
                        side_effects=mode.side_effects,
                        requires_choice=mode.requires_choice,
                        tap_source=mode.tap_source,
                    )
                )
        return compiled_modes

    def _activate(self, seat: str, response: Mapping[str, Any]) -> None:
        request = ActivationProposalRequest.from_submission(seat, response)
        try:
            with characteristic_read_frame(self):
                proposal = build_activation_proposal(self, request)
            commit_activation(self, proposal, response)
        except ActivationProposalError as exc:
            raise GameRuleError(str(exc)) from exc

    def _ability_choice_payable(
        self,
        seat: str,
        source: CardInstance,
        ability: ActivatedAbility,
    ) -> bool:
        slots: list[list[str]] = []
        for choice in ability.choices:
            candidates = list(
                activation_choice_candidates(self, seat, source, choice, ability=ability)
            )
            for _ in range(choice.count):
                slots.append(candidates)

        def assign(index: int, used: set[str]) -> bool:
            if index >= len(slots):
                return True
            for object_id in slots[index]:
                if object_id in used:
                    continue
                used.add(object_id)
                if assign(index + 1, used):
                    return True
                used.remove(object_id)
            return False

        return assign(0, set())

    @staticmethod
    def _crew_threshold(ability: ActivatedAbility) -> int | None:
        return ability.crew_threshold

    def _crew_candidates(
        self,
        seat: str,
        source: CardInstance,
    ) -> list[CrewCandidate]:
        try:
            return list(current_crew_candidates(self, seat, source))
        except CrewAbilityError as exc:
            raise GameRuleError(str(exc)) from exc

    def _pay_crew_cost(
        self,
        seat: str,
        source: CardInstance,
        ability: ActivatedAbility,
        response: Mapping[str, Any],
    ) -> tuple[list[str], FrozenMap]:
        threshold = self._crew_threshold(ability)
        if threshold is None:
            raise GameRuleError("Crew threshold is not compiled")
        try:
            return pay_crew_cost(
                self,
                seat=seat,
                source=source,
                threshold=threshold,
                response=response,
            )
        except CrewAbilityError as exc:
            raise GameRuleError(str(exc)) from exc

    def _ability_availability(
        self,
        seat: str,
        card: CardInstance,
        ability: ActivatedAbility,
    ) -> tuple[str, str | None]:
        return activation_availability(self, seat, card, ability)

    def _loyalty_cost_modifier_present(self) -> bool:
        """Fail closed when a public effect modifies loyalty costs.

        Loyalty abilities can belong to any permanent, not only a
        planeswalker (CR 606.2-3).  The base loyalty-symbol cost is compiled,
        but the generic cost-modification ordering needed by CR 606.4-5 is not
        yet represented.  A visible modifier therefore makes the activation
        unresolved instead of executable at an incorrect cost.
        """

        return bool(active_loyalty_cost_modifiers(self))

    def _may_activate_creature_as_haste(
        self,
        seat: str,
        card: CardInstance,
    ) -> bool:
        types, _, _ = self._type_parts(
            str(read_characteristic_field(self, card, "type_line") or "")
        )
        return bool(
            "creature" in types
            and controller_has_action_permission(
                self,
                seat,
                ActionPermissionKind.ACTIVATE_CONTROLLED_CREATURE_AS_HASTE,
            )
        )

    def _activation_condition_status(
        self,
        seat: str,
        ability: ActivatedAbility,
        source: CardInstance | None = None,
    ) -> tuple[str, str | None]:
        """Compatibility port for the extracted read-only condition owner."""

        return activation_condition_status(self, seat, ability, source)

    def _cost_is_affordable(
        self,
        seat: str,
        requirements: Mapping[str, int],
        *,
        exclude_sources: set[str] | None = None,
        spend_context: str | None = None,
        snow_required: int = 0,
        preserve_source_id: str | None = None,
        life_budget: int | None = None,
    ) -> bool:
        from .cost_payments import cost_is_affordable

        return cost_is_affordable(self, seat, requirements, exclude_sources=exclude_sources,
            spend_context=spend_context, snow_required=snow_required, preserve_source_id=preserve_source_id,
            life_budget=life_budget)


    @staticmethod
    def _mana_vector(value: Mapping[str, Any] | None) -> dict[str, int]:
        return {
            key: int((value or {}).get(key, 0))
            for key in ("GENERIC", "W", "U", "B", "R", "G", "C")
        }

    def _controls_commander(self, seat: str) -> bool:
        from .commander import current_commander_objects

        return any(current_commander_objects(self.state, None, controller=seat))

    def _alternate_cost_condition_met(
        self,
        seat: str,
        condition: Mapping[str, Any],
    ) -> bool:
        from .turn_priority_model import priority_members
        if condition.get("not_your_turn") and seat in priority_members(self.state, self.state.active_player):
            return False
        if condition.get("your_turn") and seat not in priority_members(self.state, self.state.active_player):
            return False
        if condition.get("control_commander") and not self._controls_commander(
            seat
        ):
            return False
        return True

    def _exile_cost_candidates(
        self,
        seat: str,
        source: CardInstance,
        specification: Mapping[str, Any],
    ) -> list[str]:
        colors = {
            str(value).upper()
            for value in specification.get("colors_any", [])
        }
        candidates: list[str] = []
        for object_id in self.state.players[seat].zones["hand"]:
            card = self.state.cards[object_id]
            if (
                specification.get("exclude_source", True)
                and card.object_id == source.object_id
            ):
                continue
            record = self.card_record(card)
            if record is None:
                continue
            if colors and not colors.intersection(
                {str(value).upper() for value in record.colors}
            ):
                continue
            candidates.append(card.ref)
        return candidates

    def _cost_payment_mechanics(
        self,
        record: CardRecord,
        schema: Mapping[str, Any],
    ) -> list[dict[str, Any]]:
        declared = schema.get("payment_mechanics") or []
        mechanics = [
            dict(value) if isinstance(value, Mapping) else {"kind": str(value)}
            for value in declared
        ]
        return mechanics

    def _compiled_printed_cost(
        self,
        seat: str,
        card: CardInstance,
        *,
        x_value: int | None,
        hint: bool,
    ) -> tuple[dict[str, int] | None, bool]:
        record = self.card_record(card)
        if record is None:
            return None, False

    def _compiled_printed_cost_options(
        self,
        seat: str,
        card: CardInstance,
        *,
        x_value: int | None,
        hint: bool,
    ) -> tuple[list[dict[str, Any]], bool]:
        """Expand an ordinary printed cost into exact alternatives."""

        record = self.card_record(card)
        if record is None:
            return [], False
        from .rules.casting.face_queries import current_printed_cast_mana_cost, printed_phyrexian_cast_options
        from .printed_mana_cost_model import (
            PHYREXIAN_MANA_COST_VERSION, PRINTED_MANA_COST_VERSION_FIELD,
            SNOW_MANA_COST_VERSION, STRICT_ANNOUNCED_CAST_X_VERSION,
        )
        mana_cost = current_printed_cast_mana_cost(self,card,record)
        cost_version = getattr(self.state, PRINTED_MANA_COST_VERSION_FIELD, None)
        if cost_version is not None and not mana_cost.strip():
            return [], False
        if cost_version == PHYREXIAN_MANA_COST_VERSION:
            from .printed_mana_cost_model import PrintedSymbol
            try:
                PrintedSymbol.parse_cost(mana_cost)
            except ValueError:
                return [], False
        symbols = parse_mana_symbols(mana_cost)
        if cost_version == PHYREXIAN_MANA_COST_VERSION and any(symbol.endswith("/P") for symbol in symbols):
            has_x = "X" in symbols
            if has_x and x_value is None and not hint:
                raise GameRuleError(f"Casting {record.name} requires an explicit X value")
            commander_tax = command_zone_tax(self.state, seat, card)
            try:
                return printed_phyrexian_cast_options(mana_cost, x_value=0 if x_value is None else x_value,
                                                      commander_tax=commander_tax), has_x
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
        variants = [self._mana_vector(None)]
        has_x = False
        snow = 0
        for symbol in symbols:
            if symbol.isdigit():
                for variant in variants:
                    variant["GENERIC"] += int(symbol)
                continue
            if symbol in "WUBRGC" and len(symbol) == 1:
                for variant in variants:
                    variant[symbol] += 1
                continue
            if symbol == "S" and cost_version in (
                SNOW_MANA_COST_VERSION, STRICT_ANNOUNCED_CAST_X_VERSION, PHYREXIAN_MANA_COST_VERSION,
            ):
                snow += 1
                continue
            if symbol == "X":
                has_x = True
                if x_value is None and not hint:
                    raise GameRuleError(
                        f"Casting {record.name} requires an explicit X value"
                    )
                selected_x = 0 if x_value is None else int(x_value)
                if selected_x < 0:
                    raise GameRuleError("X cannot be negative")
                for variant in variants:
                    variant["GENERIC"] += selected_x
                continue
            hybrid = symbol.split("/")
            if len(hybrid) == 2 and all(
                part in "WUBRGC" and len(part) == 1
                for part in hybrid
            ):
                expanded: list[dict[str, int]] = []
                for variant in variants:
                    for color in hybrid:
                        choice = self._mana_vector(variant)
                        choice[color] += 1
                        expanded.append(choice)
                variants = expanded
                continue
            two_hybrid = symbol.split("/")
            if (
                len(two_hybrid) == 2
                and "2" in two_hybrid
                and any(
                    part in "WUBRGC" and len(part) == 1
                    for part in two_hybrid
                )
            ):
                color = next(part for part in two_hybrid if part != "2")
                expanded = []
                for variant in variants:
                    generic_choice = self._mana_vector(variant)
                    generic_choice["GENERIC"] += 2
                    expanded.append(generic_choice)
                    color_choice = self._mana_vector(variant)
                    color_choice[color] += 1
                    expanded.append(color_choice)
                variants = expanded
                continue
            return [], has_x
        commander_tax = command_zone_tax(self.state, seat, card)
        unique: list[dict[str, int]] = []
        seen: set[tuple[int, ...]] = set()
        for variant in variants:
            variant["GENERIC"] += commander_tax
            identity = tuple(
                variant[key]
                for key in ("GENERIC", "W", "U", "B", "R", "G", "C")
            )
            if identity not in seen:
                seen.add(identity)
                unique.append(variant)
        return [
            {
                "id": "normal" if len(unique) == 1 else f"hybrid-{index}",
                "kind": "mana" if len(unique) == 1 else "hybrid",
                "requirements": variant,
                **({"snow": snow} if snow else {}),
            }
            for index, variant in enumerate(unique, start=1)
        ], has_x

    def _maximum_affordable_x(
        self,
        seat: str,
        card: CardInstance,
        *,
        limit: int = 100,
    ) -> int:
        spend_context = self._spell_mana_spend_context(
            str(
                read_characteristic_field(self, card, "type_line")
                or ""
            )
        )
        spend_context = opponent_library_exile_spend_context(
            self.state, seat, card, spend_context,
            selected_type_line=read_characteristic_field(self, card, "type_line") or "",
        )
        maximum = -1
        for value in range(limit + 1):
            options, _ = self._compiled_printed_cost_options(
                seat,
                card,
                x_value=value,
                hint=False,
            )
            if not any(
                self._cost_is_affordable(
                    seat,
                    option["requirements"],
                    spend_context=spend_context,
                )
                for option in options
            ):
                break
            maximum = value
        return maximum

    def _priority_action_hints(self, seat: str) -> dict[str, Any]:
        return build_priority_action_catalog(self, seat)

    def _priority_window_empty(
        self, seat: str, hints: Mapping[str, Any] | None = None
    ) -> bool:
        """Whether the implemented action grammar exposes no priority action.

        Concede is deliberately ignored: the simulator should not spend an LLM
        call merely to offer concession at every priority window. The setting
        can be disabled for debugging or for a future client that implements
        additional special actions not yet represented by the kernel.
        """

        hints = dict(hints or self._priority_action_hints(seat))
        return not any(hints.get(key) for key in ("cast", "lands", "abilities", "special_actions"))

    # ------------------------------------------------------------------
    # Stack resolution and arbiter role
    # ------------------------------------------------------------------
    def _semantic_event_value(
        self,
        value: Any,
        *,
        source: CardInstance,
        context: Mapping[str, Any],
    ) -> Any:
        return semantic_event_value(
            self,
            value,
            source=source,
            context=context,
        )

    def _semantic_event_condition_matches(
        self,
        condition: Mapping[str, Any],
        *,
        source: CardInstance,
        context: Mapping[str, Any],
    ) -> bool:
        return semantic_event_condition_matches(
            self,
            condition,
            source=source,
            context=context,
        )

    def _semantic_event_matches(
        self,
        program: SemanticProgram,
        source: CardInstance,
        event: str,
        context: Mapping[str, Any],
        *,
        source_zone: str | None = None,
    ) -> bool:
        return semantic_event_matches(
            self,
            program,
            source,
            event,
            context,
            source_zone=source_zone,
        )

    def _dispatch_semantic_event(
        self,
        event: str,
        context: Mapping[str, Any],
        *,
        sources: Sequence[CardInstance] | None = None,
        source_zones: Mapping[str, str] | None = None,
        source_characteristics: Mapping[
            str, Mapping[str, Any]
        ] | None = None,
        trigger_batch: list[StackItem] | None = None,
        target_announcement_subtypes: tuple[str, ...] | None = None,
    ) -> list[str]:
        from .rules.city_blessing import synchronize_citys_blessing
        if synchronize_citys_blessing(self, reason='before semantic trigger discovery'):
            from .characteristic_read_frames import invalidate_characteristic_reads

            invalidate_characteristic_reads(self)
        from .rules.state_triggers import observe_public_state_triggers
        from .state_trigger_model import STATE_TRIGGER_EVENT

        from .player_result_events import (
            FIRST_LIFE_GAIN_EVENT, FIRST_OWN_TURN_LIFE_LOSS_EVENT, LIFE_LOSS_EVENT,
        )
        from .rules.event_subscriptions import DRAW_EXCEPT_FIRST_OWN_STEP_EVENT
        if event in {"card.drawn", "card.second_draw", DRAW_EXCEPT_FIRST_OWN_STEP_EVENT,
                     "life.gained", FIRST_LIFE_GAIN_EVENT, LIFE_LOSS_EVENT,
                     FIRST_OWN_TURN_LIFE_LOSS_EVENT}:
            from .rules.influence import trigger_observers
            from .rules.influence_snapshot import influence_snapshot

            if influence_snapshot(self.state) is not None:
                roster = self._semantic_event_sources() if sources is None else sources
                sources = trigger_observers(self, roster, context["player"], source_zones=source_zones)

        def discover(*, shared_reads=False):
            triggered_refs = dispatch_semantic_event(
                self, event, context, sources=sources, source_zones=source_zones,
                source_characteristics=source_characteristics, trigger_batch=trigger_batch,
                target_announcement_subtypes=target_announcement_subtypes, shared_reads=shared_reads,
            )
            if event in {"player.scried", "player.surveilled", "library.searched"}:
                from .semantic_runtime.draw_library_reverse_river_runtime import collect_river_song_spoilers_triggers
                triggered_refs.extend(
                    collect_river_song_spoilers_triggers(self, event, context, trigger_batch=trigger_batch)
                )
            elif event == "step.begin" and context.get("step") == "upkeep":
                from .semantic_runtime.draw_library_reverse_river_runtime import collect_river_songs_diary_upkeep_triggers
                triggered_refs.extend(
                    collect_river_songs_diary_upkeep_triggers(self, event, context, trigger_batch=trigger_batch)
                )
            elif event == "creature.blocks" and self.state.delayed_triggers:
                from .semantic_runtime.combat_triggers_07_runtime import collect_noxious_assault_block_triggers
                triggered_refs.extend(
                    collect_noxious_assault_block_triggers(self, event, context, trigger_batch=trigger_batch)
                )
            return triggered_refs

        if event not in {"card.drawn", "card.second_draw", DRAW_EXCEPT_FIRST_OWN_STEP_EVENT}:
            with characteristic_read_frame(self):
                triggered = discover(shared_reads=True)
                # Collection or enqueueing a trigger may write new state.
                # Read in a fresh frame before the follow-on when that happens.
                if not triggered or event == STATE_TRIGGER_EVENT:
                    if event != STATE_TRIGGER_EVENT:
                        triggered.extend(observe_public_state_triggers(self, trigger_batch=trigger_batch))
                    return triggered
        else:
            triggered = discover()

        if event != STATE_TRIGGER_EVENT:
            triggered.extend(observe_public_state_triggers(self, trigger_batch=trigger_batch))
        return triggered


    @staticmethod
    def _type_parts(type_line: str) -> tuple[set[str], set[str], set[str]]:
        return type_parts(type_line)

    def _program_can_auto_resolve(self, item: StackItem) -> bool:
        if is_builtin_activation_semantic(
            item.semantic_key
        ) or item.semantic_key in {
            "builtin:sacrifice-source",
            *SPELL_COPY_TRIGGER_KEYS,
        }:
            return True
        program = self.semantics.get(item.semantic_key)
        target_schema = self._stack_target_schema(item, program)
        if (
            program
            and target_schema
            and not item.targets
            and not item.context.get("targets_chosen_at_creation")
        ):
            public_schema = self._public_target_schema(
                item.controller,
                target_schema,
                acting_source=stack_targeting_source(self,item), source_ref=item.ref,
            )
            if public_schema is None:
                self._counter_stack_item(
                    item.ref,
                    reason="no legal targets",
                    as_rule=True,
                    countered_by=item.controller,
                )
                self._grant_priority(self.state.active_player)
                return
            self.permissions.issue(
                kind="semantic.target",
                role="pilot",
                actors=[item.controller],
                allowed_actions=["choose"],
                payload_by_actor={
                    item.controller: {
                        "stack": item.ref,
                        "prompt": f"Choose legal targets for {program.label}.",
                        "target_schema": public_schema,
                        "legal_actions": [
                            {
                                "id": "choose",
                                "action": "choose",
                                "target_schema": public_schema,
                            }
                        ],
                    }
                },
                continuation={
                    "selection": self._target_selection_continuation(
                        actor=item.controller,
                        item=item,
                        public_schema=public_schema,
                    ).to_dict()
                },
            )
            return
        if (
            program
            and program.trust_level in {"trusted", "provisional", "intentionally_ignored"}
            and not program.requires_arbiter
        ):
            return True
        if (
            item.kind == "spell_copy"
            and item.context.get("copy_permanent_spell")
        ):
            return True
        return False

    def _prepare_stack_resolution(self) -> None:
        if self.state.pending_trigger_batches and self._stabilize():
            return
        if not self.state.stack:
            self._advance_step()
            return
        item = self.state.stack[-1]
        if self._begin_battle_entry_protector_choice(item):
            return
        if self._begin_intrinsic_exile_cast_resolution(item):
            return
        if item.semantic_key in SPELL_COPY_TRIGGER_KEYS:
            self._prepare_storm_resolution(item)
            return
        if item.context.get("builtin") == "fetch_land":
            if not item.context.get("choice_made"):
                self._begin_fetch_search(item)
                return
            self._resolve_fetch_land(item)
            return
        if item.semantic_key == "planechase.planeswalk":
            self._begin_resolve_item(item, (), None)
            return
        if item.semantic_key == "builtin:sacrifice-source":
            self._begin_resolve_item(
                item,
                evoke_sacrifice_effects(item, self.state.cards),
                None,
                note="Mishra delayed sacrifice",
            )
            return
        builtin_activation = builtin_activation_resolution(
            item.semantic_key, item.controller
        )
        if builtin_activation is not None:
            self._begin_resolve_item(
                item,
                builtin_activation.effect_dicts(),
                None,
                note=builtin_activation.note,
            )
            return
        if item.semantic_key == "builtin:ward":
            self._begin_resolve_item(
                item,
                [
                    {
                        "op": "ward_counter_unless_pay",
                        "player": str(item.context["payer"]),
                        "stack": str(item.context["target_stack"]),
                        "ward_spec": ward_price_on_resolution(
                            self.state.players, item, host=self
                        ),
                    }
                ],
                None,
                note="Ward trigger resolved",
            )
            return
        if attack_transitions.prepare_attack_keyword_trigger_resolution(
            self, item
        ) or block_triggers.prepare_block_keyword_trigger_resolution(self, item):
            return
        if item.semantic_key == "builtin:daretti-emblem":
            card_ref = str(item.context.get("card") or "")
            card_zone_change_counter = item.context.get(
                "card_zone_change_counter"
            )
            self._begin_resolve_item(
                item,
                [
                    {
                        "op": "delayed_trigger",
                        "controller": item.controller,
                        "label": (
                            f"Return {card_ref} with Daretti's emblem"
                        ),
                        "event": "step.begin",
                        "condition": {
                            "phase": "ending",
                            "step": "end_step",
                        },
                        "stack": {
                            "label": (
                                f"Return {card_ref} with Daretti's emblem"
                            ),
                            "context": {
                                "dynamic_effects": [
                                    {
                                        "op": "move_if_in_zone",
                                        "card": card_ref,
                                        "from": "graveyard",
                                        "destination": "battlefield",
                                        "controller": item.controller,
                                        "expected_zone_change_counter": (
                                            card_zone_change_counter
                                        ),
                                    }
                                ]
                            },
                        },
                        "once": True,
                    }
                ],
                None,
                note="Daretti emblem delayed return scheduled",
            )
            return
        program = self.semantics.get(item.semantic_key)
        if (
            program is not None
            and "intervening_condition" in program.coverage
            and program.event_condition is not None
        ):
            source = self.state.cards.get(item.source_object_id or "")
            condition_holds = semantic_intervening_condition_matches(
                self,
                program,
                source=source,
                context=item.context,controller=item.controller,source_object_id=item.source_object_id,
            )
            if not condition_holds:
                self.state.stack.remove(item)
                self._log(
                    item.controller,
                    "stack.trigger.removed",
                    (
                        f"Removed {item.ref}: {item.label}; its intervening "
                        "condition was false on resolution."
                    ),
                    {
                        "stack": item.ref,
                        "reason": "intervening_condition_false",
                    },
                    importance=2,
                )
                if not self._stabilize():
                    self._grant_priority(self.state.active_player)
                return
        trusted_generic_resolution = trusted_generic_empty_resolution(
            self, item, program
        )
        if (
            self.state.config.semantic_policy == "trusted_only"
            and (
                (
                    program is None
                    and not trusted_generic_resolution
                )
                or (
                    program is not None
                    and (
                        not self.semantic_program_is_current_trusted(
                            program
                        )
                        or program.requires_arbiter
                    )
                )
            )
            and item.context.get("dynamic_effects") is None
        ):
            self._pause_for_unsupported_semantic(
                item=item,
                program=program,
            )
            return
        target_schema = self._stack_target_schema(item, program)
        if (
            program
            and target_schema
            and not item.targets
            and not item.context.get("targets_chosen_at_creation")
        ):
            # Triggered semantics acquire controller-chosen targets when the
            # trigger is put onto/processed from the stack. Spell targets were
            # already validated at cast time.
            self._program_can_auto_resolve(item)
            return
        if (
            program
            and program.trust_level in {"trusted", "provisional", "intentionally_ignored"}
            and not program.requires_arbiter
        ):
            option_effects = item.context.get("cast_option_effects")
            self._begin_resolve_item(
                item,
                (
                    [dict(effect) for effect in option_effects]
                    if option_effects is not None
                    else [
                        *program.effects,
                        *(
                            _stack_mode_effects(target_schema, item)
                            if target_schema
                            else []
                        ),
                    ]
                ),
                program.destination or item.default_destination,
                note=program.notes,
            )
            return
        if item.context.get("dynamic_effects") is not None:
            self._begin_resolve_item(
                item,
                dynamic_reflexive_effects(self, item),
                item.default_destination,
                note=item.notes,
            )
            return
        if trusted_generic_resolution is not None:
            self._begin_resolve_item(
                item,
                [],
                trusted_generic_resolution.destination,
                note=trusted_generic_resolution.note,
            )
            return
        if self._program_can_auto_resolve(item):
            self._begin_resolve_item(
                item,
                [],
                item.default_destination,
                note=(
                    "Permanent spell resolved to the battlefield; no entry "
                    "trigger semantics applied"
                ),
            )
            return
        self.permissions.issue(
            kind="arbiter.resolve",
            role="arbiter",
            actors=["arbiter"],
            allowed_actions=["resolve", "register_and_resolve", "counter_as_rule", "fizzle"],
            payload_by_actor={
                "arbiter": {
                    "stack": item.ref,
                    "label": item.label,
                    "controller": item.controller,
                    "semantic_key": item.semantic_key,
                    "targets": item.targets,
                    "default_destination": item.default_destination,
                }
            },
        )

    def _create_copy_object(
        self,
        *,
        controller: str,
        source: CardInstance | None,
        characteristics: Mapping[str, Any],
        object_kind: str,
        zone: str,
        catalog_original: CardRecord | None = None,
    ) -> CardInstance:
        """Create one serialized noncard copy object.

        Stack copies are associated with a ``StackItem`` by their caller.
        Copies in ordinary zones use normal owner-zone membership until the
        next state-based-action check makes them cease.
        """

        self._require_seat(controller, in_game=True)
        if object_kind not in {"spell_copy", "card_copy"}:
            raise GameRuleError("A copy object needs a typed copy kind")
        if catalog_original is not None and (
            not isinstance(catalog_original, CardRecord) or source is not None
            or object_kind != "card_copy" or zone != "outside"
            or catalog_original.name != characteristics.get("name")
        ):
            raise GameRuleError("An outside copy requires its named catalog original")
        if zone not in {"library", "hand", "battlefield", "graveyard", "exile", "command", "stack"} and (
            zone != "outside" or catalog_original is None
        ):
            raise GameRuleError(f"Unsupported copy-object zone {zone}")
        ref = self._next_ref("O")
        object_id = self._stable_runtime_id("copy-object", ref)
        copied_values = copy.deepcopy(dict(characteristics))
        from .token_copy_faces import copied_object_name,copied_object_oracle_id
        name = copied_object_name(self,source,copied_values)
        oracle_id = (catalog_original.oracle_id if catalog_original is not None
                     else copied_object_oracle_id(self,source,copied_values,ref))
        public = zone in PUBLIC_ZONES or zone in {
            "battlefield",
            "stack",
        }
        from .token_copy_faces import copied_object_active_face,copied_object_annotations
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=name,
            owner=controller,
            controller=controller,
            zone=zone,
            object_kind=object_kind,
            zone_timestamp=self._next_zone_timestamp(),
            active_face=copied_object_active_face(self,source,copied_values,object_kind=object_kind,zone=zone),
            annotations=copied_object_annotations(self,source,copied_values,object_kind=object_kind,zone=zone),
            known_to=(
                list(self.seats) if public else [controller]
            ),
            revealed_to=(
                list(self.seats) if public else []
            ),
        )
        from .game_object_store import GameObjectStore
        GameObjectStore(self).commit(upserts=(card,))
        if zone not in {"stack", "outside"}:
            self.state.players[controller].zones[zone].append(
                object_id
            )
        if zone == "battlefield":
            control_history.record_battlefield_acquisition(self.state, card, card.zone_timestamp)
            card.entered_battlefield_turn_sequence = (
                self.state.turn_sequence
            )
            self._refresh_world_supertype_timestamp(
                card,
                gained_at=card.zone_timestamp,
            )
        return card

    def create_card_copy(
        self,
        controller: str,
        source: str,
        *,
        zone: str | None = None,
    ) -> CardInstance:
        """Create a noncard copy for a compiled CR 707 effect.

        Casting that copy during the resolving effect remains a separate
        casting operation. Callers cannot create an unattached stack object.
        """

        original = self._resolve_object(controller, source)
        destination = str(zone or original.zone)
        if destination == "stack":
            raise GameRuleError(
                "A card copy becomes a stack object only through casting"
            )
        return self._create_copy_object(
            controller=controller,
            source=original,
            characteristics=self._copyable_characteristics(original),
            object_kind="card_copy",
            zone=destination,
        )

    def _copy_stack_item(
        self,
        *,
        controller: str,
        target: StackItem,
        targets: Sequence[str],
        target_groups: Mapping[str, Sequence[str]],
        reason: str,
        target_snapshots: Mapping[str, Any] | None = None,
        copiable_characteristics: Mapping[str, Any] | None = None,
    ) -> StackItem:
        """Create a stack copy with inherited choices and no new payment."""

        from .trigger_processing import validate_delayed_receipt
        # Ability copies have no backing card to validate their controller.
        # Check both forms before consuming even the stack reference.
        self._require_seat(controller, in_game=True)
        validate_delayed_receipt(self.state, target)
        ref = self._next_ref("S")
        original_card = self.state.cards.get(target.card_object_id or "")
        original_data = (
            dict(copiable_characteristics) if copiable_characteristics is not None
            else self._spell_copy_characteristics(original_card) if original_card is not None else {}
        )
        original_types, _, _ = self._type_parts(
            str(original_data.get("type_line") or "")
        )
        permanent_spell = bool(
            target.kind in {"spell", "spell_copy"}
            and original_types
            and not original_types.intersection({"instant", "sorcery"})
        )
        copy_object = (
            self._create_copy_object(
                controller=controller,
                source=original_card,
                characteristics=(
                    original_data
                    or {
                        "name": target.label,
                        "type_line": "Instant",
                    }
                ),
                object_kind="spell_copy",
                zone="stack",
            )
            if target.kind in {"spell", "spell_copy"}
            else None
        )
        copied = StackItem(
            stack_id=self._stable_runtime_id("stack", ref),
            ref=ref,
            kind=(
                "spell_copy"
                if target.kind in {"spell", "spell_copy"}
                else target.kind
            ),
            controller=controller,
            label=f"{target.label} copy",
            card_object_id=(
                copy_object.object_id
                if copy_object is not None
                else None
            ),
            source_object_id=target.source_object_id,
            semantic_key=target.semantic_key,
            targets=[str(value) for value in targets],
            modes=list(target.modes),
            x_value=target.x_value,
            chosen_face=target.chosen_face,
            notes=target.notes,
            default_destination=target.default_destination,
            visibility=list(self.seats),
            referred_object_ids=list(target.referred_object_ids),
            context=copy_target_selection.stack_copy_context(
                target, target_groups,
                target_snapshots if target_snapshots is not None
                else {str(value): self._target_snapshot(str(value)) for value in targets},
                permanent_spell=permanent_spell, characteristics=original_data,
            ),
        )
        if permanent_spell:
            from .zone_object_state import inherit_copied_entry_kicker

            inherit_copied_entry_kicker(copy_object, copied.context, self.state.stack_resolution_authority_version)
        control_effects.pin_pending_control_duration(self, copied, reset=True)
        self.state.stack.append(copied)
        copy_events.dispatch_normalized_spell_copy_event(self, copied, target.ref)
        self._log(
            controller,
            "stack.copy",
            f"{controller} copied {target.ref} as {copied.ref}.",
            {
                "source_stack": target.ref,
                "copy_stack": copied.ref,
                "targets": list(copied.targets),
                "reason": reason,
            },
            importance=2,
        )
        return copied

    def _complete_arbiter_resolution(self, decision: Any) -> None:
        response = decision.responses["arbiter"]
        action = response.pop("action")
        if not self.state.stack:
            raise GameRuleError("Stack became empty before arbiter resolution")
        item = self.state.stack[-1]
        if action == "counter_as_rule" or action == "fizzle":
            self._counter_stack_item(
                item.ref,
                destination=str(response.get("destination") or "graveyard"),
                reason=action,
                as_rule=True,
                countered_by="arbiter",
            )
            self._grant_priority(self.state.active_player)
            return
        effects = arbiter_resolution_effects(response.get("effects"))
        destination = response.get("destination", item.default_destination)
        note = str(response.get("note") or "")
        key = arbiter_resolution_program_key(self, item, action=action, requested_key=response.get("semantic_key"))
        if action == "register_and_resolve":
            if not key:
                raise GameRuleError("A semantic_key is required to register a program")
            self.semantics.put(
                SemanticProgram(
                    key=key,
                    label=item.label,
                    effects=effects,
                    destination=destination,
                    notes=note,
                )
            )
        item.semantic_key = key
        self._begin_resolve_item(item, effects, destination, note=note)

    def _begin_resolve_item(
        self,
        item: StackItem,
        effects: Sequence[Mapping[str, Any]],
        destination: str | None,
        *,
        note: str = "",
    ) -> None:
        destination = fixed_cast_lifecycle_resolution_destination(item, destination)
        if item.kind == "spell" and destination == "graveyard":
            from .rules.committed_zombie import is_sweep
            if is_sweep(self, item):
                destination = "exile"
        if not self.state.stack or self.state.stack[-1] is not item:
            raise GameRuleError(
                "Only the top object of the stack can begin resolving"
            )
        from .stack_resolution import require_live_resolution_item
        require_live_resolution_item(self, item)
        if not self._revalidate_resolution_targets(item):
            return
        if item.semantic_key == "planechase.planeswalk":
            if getattr(self.state, "planar_table", None) is None:
                raise GameRuleError("Planeswalking requires a planar table")
            from .stack_resolution import dispatch_resolution_completed

            self.state.planar_table.commit_walk(self, item)
            dispatch_resolution_completed(self, item)
            return
        from .spell_resolution_names import begin_spell_resolution_names
        begin_spell_resolution_names(self, item)
        control_effects.begin_control_duration_resolution(self, item)
        self._continue_resolution(
            stack_ref=item.ref,
            effects=prepare_resolving_stack_effects(self, item, effects),
            destination=destination,
            note=note,
            instruction_pointer=0,
        )


    def _semantic_frame(
        self,
        item: StackItem,
        *,
        instruction_pointer: int,
        locals: Mapping[str, Any] | None = None,
        pending_choice_id: str | None = None,
    ) -> dict[str, Any]:
        program = self.semantics.get(item.semantic_key)
        return {
            "schema_version": 1,
            "semantic_program_id": item.semantic_key,
            "semantic_program_version": program.version if program else None,
            "stack_object": item.ref,
            "instruction_pointer": instruction_pointer,
            "locals": copy.deepcopy(dict(locals or {})),
            "controller": item.controller,
            "pending_choice_id": pending_choice_id,
        }

    def _validate_semantic_frame(
        self,
        frame: Mapping[str, Any],
        item: StackItem,
    ) -> None:
        if frame.get("controller") != item.controller:
            raise GameRuleError("Semantic continuation controller changed")
        if str(frame.get("stack_object") or "") != item.ref:
            raise GameRuleError("Semantic continuation stack object changed")
        if str(frame.get("semantic_program_id") or "") != str(
            item.semantic_key or ""
        ):
            raise GameRuleError("Semantic continuation program changed")
        program = self.semantics.get(item.semantic_key)
        expected_version = program.version if program else None
        if frame.get("semantic_program_version") != expected_version:
            raise GameRuleError("Semantic continuation program version changed")

    def _semantic_value(self, value: Any, item: StackItem) -> Any:
        return resolve_semantic_value(self, value, item)

    def _continue_resolution(
        self,
        *,
        stack_ref: str,
        effects: list[dict[str, Any]],
        destination: str | None,
        note: str,
        instruction_pointer: int = 0,
        entry_replacement_selections: Sequence[
            str | Mapping[str, Any]
        ] = (),
    ) -> None:
        from .stack_resolution import live_resolution_item
        item = live_resolution_item(self, stack_ref)
        item.context["currently_resolving"] = True
        index = 0
        while index < len(effects):
            effect = prepare_stack_resolution_effect(self, item, effects[index], instruction_pointer=instruction_pointer + index)
            if effect is None:
                index += 1
                continue
            if (
                declare_action_processing(effect).mode is MultiObjectProcessingMode.INDIVIDUAL
                and "subjects" in effect
            ):
                raw_subjects = effect["subjects"]
                if not isinstance(raw_subjects, (list, tuple)):
                    raise GameRuleError("Individual action processing subjects must be a sequence")
                subjects = tuple(
                    entry if isinstance(entry, AffectedActionSubject) else AffectedActionSubject.from_dict(entry)
                    for entry in raw_subjects
                )
                expected_refs = {
                    entry.ref
                    for entry in subjects
                    if entry.affected_player in self.active_seats
                }
                existing_order = read_resolved_relative_action_order(item)
                if existing_order is None or {entry.ref for entry in existing_order} != expected_refs:
                    resolved_order = self._issue_relative_order_choice(
                        resolving_controller=item.controller,
                        subjects=subjects,
                        continuation={
                            "stack_ref": stack_ref,
                            "effects": effects[index:],
                            "destination": destination,
                            "note": note,
                            "semantic_frame": self._semantic_frame(
                                item,
                                instruction_pointer=instruction_pointer + index,
                            ),
                        },
                    )
                    if resolved_order is None:
                        return
                    item.context[RESOLVED_RELATIVE_ORDER_CONTEXT] = [
                        entry.to_dict() for entry in resolved_order
                    ]
            if effect.get("op") == "choose_cards_apnap":
                self._issue_apnap_choice(
                    effect=effect,
                    continuation={
                        "stack_ref": stack_ref,
                        "effects": effects[index + 1 :],
                        "destination": destination,
                        "note": note,
                        "semantic_frame": self._semantic_frame(
                            item,
                            instruction_pointer=instruction_pointer + index,
                        ),
                    },
                )
                return
            if effect.get("op") == "search":
                self._begin_semantic_search(
                    item=item,
                    effect=effect,
                    remaining=effects[index + 1 :],
                    destination=destination,
                    note=note,
                    instruction_pointer=instruction_pointer + index,
                )
                return
            if effect.get("op") == "time_travel" and "decisions" not in effect:
                self._begin_semantic_choice(
                    item=item,
                    effect=effect,
                    remaining=effects[index + 1 :],
                    destination=destination,
                    note=note,
                    instruction_pointer=instruction_pointer + index,
                )
                return
            try:
                typed_plan = default_semantic_interpreter().lower_for_seats(
                    effect,
                    actor=item.controller,
                    default_reason=item.label,
                    seats=self.seats,
                    active_seats=self.active_seats,
                    apnap_order=self.apnap_order(), source=semantic_source_context(item, self.state.cards, instruction_pointer=instruction_pointer + index),
                )
            except SemanticNodeError as exc:
                raise GameRuleError(str(exc)) from exc
            replacement_frame = (effects[index + 1 :], destination, note, instruction_pointer + index)
            if typed_plan is not None:
                draw_request = prepare_draw_resolution(
                    typed_plan,
                    tuple(effects[index + 1 :]),
                )
                if draw_request is not None:
                    if draw_request.current is None:
                        index += 1
                        continue
                    self._begin_draw_sequence(
                        draw_request.current.player,
                        draw_request.current.count,
                        reason=draw_request.current.reason,
                        private=draw_request.current.private,
                        post_draw_actions=draw_request.current.post_draw_actions,
                        continuation={
                            "kind": "semantic_resolution",
                            "stack_ref": stack_ref,
                            "effects": list(draw_request.remaining_effects),
                            "destination": destination,
                            "note": note,
                            "instruction_pointer": instruction_pointer + index + 1,
                        },
                    )
                    return
                if not apply_effect_with_replacement_choice(self, item, effect, replacement_frame, plan=typed_plan):
                    # Departure can remove the resolving object itself. There
                    # is then no terminal move to reopen the priority window.
                    from .semantic_runtime.intents import SimultaneousResultIntent

                    if (any(isinstance(intent, SimultaneousResultIntent) for intent in typed_plan.intents)
                            and not self.state.game_over and item not in self.state.stack
                            and self.state.pending_decision is None
                            and self._semantic_pause_annotation() is None):
                        self._grant_priority(self.state.active_player)
                    return
                index += 1
                continue
            if (
                str(effect.get("op") or "")
                in default_semantic_choice_registry().operations
            ):
                self._begin_semantic_choice(
                    item=item,
                    effect=effect,
                    remaining=effects[index + 1 :],
                    destination=destination,
                    note=note,
                    instruction_pointer=instruction_pointer + index,
                )
                return
            if not apply_effect_with_replacement_choice(self, item, effect, replacement_frame):
                return
            index += 1
        # Prepare the final physical zone move before removing the resolving
        # stack object. Intrinsic as-enters counters are self-replacements in
        # this same immutable event tree, so a counter-replacement ordering
        # choice can suspend without replaying prior instructions.
        destination = conditional_terminal_spell_destination(self, item, destination)
        entry_preparation = prepare_resolving_entry_replacement(
            self,
            item=item,
            destination=destination,
            note=note,
            instruction_pointer=instruction_pointer + len(effects),
            selections=entry_replacement_selections,
            error_type=GameRuleError,
        )
        if entry_preparation.suspended:
            return
        complete_stack_resolution(
            self,
            item=item,
            destination=entry_preparation.destination,
            prepared_replacement=entry_preparation.replacement,
        )
        from .rules.summon_brynhildr import grant_resolved_creature_haste
        grant_resolved_creature_haste(self, item, destination=entry_preparation.destination)
        self._log(item.controller, "stack.resolve", f"Resolved {item.ref} {item.label}.", {"stack": item.ref, "effects": effects, "destination": destination, "note": note}, importance=2, changed_players=[item.controller])
        priority_check = StateBasedPriorityCheck()
        if self._stabilize(priority_check=priority_check):
            self.turn_priority.defer_post_resolution()
            return
        if not priority_check.needs_recheck or self.turn_priority.shortcut_priority is not None:
            self.turn_priority.grant_stabilized_priority(self.state.active_player)
        else:
            self._grant_priority(self.state.active_player)

    def _stack_item_can_be_countered(self, item: StackItem) -> bool:
        return stack_item_can_be_countered(self, item)

    def _counter_stack_item(
        self,
        value: str,
        *,
        destination: str = "graveyard",
        reason: str = "countered",
        as_rule: bool = False,
        countered_by: str | None = None,
        source_controller: str | None = None,
    ) -> StackItem:
        return counter_stack_item(
            self,
            value,
            destination=destination,
            reason=reason,
            as_rule=as_rule,
            countered_by=countered_by,
            source_controller=source_controller,
        )

    # ------------------------------------------------------------------
    # Replacement/prevention ordering during resolution
    # ------------------------------------------------------------------





    # ------------------------------------------------------------------
    # Combat with multiple defenders
    # ------------------------------------------------------------------
    def _attack_declaration_error(
        self,
        card: CardInstance,
        active: str,
    ) -> str | None:
        data = self._effective_card_data(card)
        card_types, _, _ = self._type_parts(
            str(data.get("type_line") or "")
        )
        if card.controller != active:
            return f"{card.ref} is not controlled by {active}"
        if card.phased_out:
            return f"{card.ref} is phased out"
        if "creature" not in card_types:
            return f"{card.ref} is not a creature"
        if "battle" in card_types:
            return f"{card.ref} cannot attack because it is a Battle"
        from .rules.chosen_attack_turn import chosen_attack_turn_prohibits
        if chosen_attack_turn_prohibits(self.state, card, active):
            return f"{card.ref} was not chosen to attack this turn"
        from .semantic_runtime.bounce_exile_01_runtime import last_night_together_attack_prohibits
        if last_night_together_attack_prohibits(self.state, card):
            return f"{card.ref} was not chosen by Last Night Together to attack during this combat phase"
        if card.tapped:
            return f"{card.ref} is tapped"
        if haste.summoning_sickness_prohibits_declaration(self, card):
            return f"{card.ref} is summoning sick"
        if defender.defender_prohibits_attack(data, host=self, card=card):
            return f"{card.ref} has defender and cannot attack"
        return None

    def _combat_keywords(self, card: CardInstance) -> frozenset[str]:
        return normalized_keywords(
            self._effective_card_data(card).get("keywords", [])
        )

    def _combat_damage_participants(self) -> list[CardInstance]:
        object_ids = set(self.state.combat.attackers)
        object_ids.update(self.state.combat.blocker_object_ids())
        participants: list[CardInstance] = []
        for object_id in sorted(object_ids):
            card = self.state.cards.get(object_id)
            if (
                card is None
                or card.zone != "battlefield"
                or card.phased_out
            ):
                continue
            card_types, _, _ = self._effective_type_parts(card)
            if "creature" in card_types and "battle" not in card_types:
                participants.append(card)
        return participants

    def _initialize_combat_damage_steps(self) -> None:
        combat = self.state.combat
        if combat.damage_step_initialized:
            return
        with characteristic_read_frame(self):
            keywords_by_object = {
                card.object_id: self._combat_keywords(card)
                for card in self._combat_damage_participants()
            }
        combat.first_strike_step = first_strike_step_required(
            keywords_by_object
        )
        combat.ordinary_second_damage_combatants = sorted(
            ordinary_second_step_combatants(keywords_by_object)
            if combat.first_strike_step
            else ()
        )
        combat.damage_step_initialized = True

    def _assigns_combat_damage_this_step(
        self,
        card: CardInstance,
    ) -> bool:
        combat = self.state.combat
        if card.logical_object_id in combat.no_combat_damage_attackers:
            return False
        return assigns_in_damage_step(
            object_id=card.object_id,
            current_keywords=self._combat_keywords(card),
            step_index=combat.damage_step_index,
            first_strike_step=combat.first_strike_step,
            ordinary_second_step=frozenset(
                combat.ordinary_second_damage_combatants
            ),
        )

    def _source_colors_for_ref(self, source_ref: str | None) -> set[str]:
        data = source_characteristics_for_ref(self, source_ref)
        return {
            str(color).upper()
            for color in (data or {}).get("colors", ())
        }

    def _can_block(
        self,
        attacker: CardInstance,
        blocker: CardInstance,
    ) -> tuple[bool, str | None]:
        attacker_data = self._effective_card_data(attacker)
        blocker_data = self._effective_card_data(blocker)
        blocker_types, _, _ = self._type_parts(
            str(blocker_data.get("type_line") or "")
        )
        if "battle" in blocker_types:
            return False, "blocker_is_battle"
        prohibition = block_prohibition_verdict(self, attacker, blocker)
        if prohibition is not None:
            return prohibition
        evasion = engine_combat_evasion_verdict(
            self, attacker, blocker, blocker.controller
        )
        if not evasion.allowed:
            return False, evasion.reason
        if protection_verdict(
            attacker_data,
            ProtectionSource.from_characteristics(blocker_data),
            source_player=blocker.controller,
        ) is not ProtectionVerdict.ALLOWED:
            return False, "attacker_has_protection"
        return True, None

    def _active_goad_designations(
        self,
        card: CardInstance,
    ) -> tuple[GoadDesignation, ...]:
        return tuple(
            designation
            for designation in card.goaded_by
            if designation.player in self.state.players
            and self.state.players[
                designation.player
            ].turns_begun < designation.expires_at_turns_begun
        )

    def _goad_prohibition_source(
        self,
        card: CardInstance,
    ) -> CardInstance | None:
        """Return a trusted typed static source that forbids goading."""

        for prohibition in active_goad_prohibitions(self):
            if prohibition.source_controller != card.controller:
                continue
            for source in self.state.cards.values():
                if source.ref == prohibition.source_ref:
                    return source
        return None

    @staticmethod
    def _declaration_cost(
        *,
        cost_id: str,
        variable: str,
        option: str,
        payer: str,
        mana: tuple[tuple[str, int], ...],
        source: CardInstance,
        label: str,
        phyrexian_life: int | None = None,
    ) -> DeclarationCost:
        return DeclarationCost(
            cost_id=cost_id,
            variable=variable,
            option=option,
            payer=payer,
            mana=mana,
            source=source.ref,
            label=label,
            phyrexian_life=phyrexian_life,
        )

    def _declaration_costs(
        self,
        kind: str,
        payer: str,
        domains: Mapping[str, Sequence[str]],
    ) -> tuple[
        tuple[DeclarationCost, ...],
        tuple[tuple[CardInstance, str], ...],
    ]:
        """Derive a represented CR 508.1h or 509.1d locked-cost set."""

        costs: list[DeclarationCost] = []
        by_ref = {card.ref: card for card in self.state.cards.values()}
        for source in sorted(
            self.state.cards.values(), key=lambda value: value.ref
        ):
            if source.zone != "battlefield" or source.phased_out:
                continue
            for template_index, template in enumerate(
                declaration_cost_specs(
                    self._effective_ability_fragments(
                        source,
                        error_type=GameRuleError,
                    )
                )
            ):
                if kind not in template.declarations:
                    continue

                def source_planeswalker(option: str) -> bool:
                    return source_controls_planeswalker(self, by_ref.get(option), source.controller)

                selections: list[tuple[str, str]] = []
                if template.scope == "self" and source.ref in domains:
                    selections.extend(
                        (source.ref, str(option))
                        for option in domains[source.ref]
                    )
                elif template.scope == "attached":
                    attached = self.state.cards.get(
                        source.attached_to or ""
                    )
                    if attached is not None and attached.ref in domains:
                        selections.extend(
                            (attached.ref, str(option))
                            for option in domains[attached.ref]
                        )
                elif (
                    template.scope == "source_controller"
                    and kind == "attack"
                ):
                    for variable, options in sorted(domains.items()):
                        selections.extend(
                            (variable, str(option))
                            for option in options
                            if option == source.controller
                            or (
                                template.includes_planeswalkers
                                and source_planeswalker(str(option))
                            )
                        )
                elif (
                    template.scope == "source_planeswalkers"
                    and kind == "attack"
                ):
                    selections.extend(
                        (variable, str(option))
                        for variable, options in sorted(domains.items())
                        for option in options
                        if source_planeswalker(str(option))
                    )
                elif template.scope == "global" and kind == "block":
                    selections.extend(
                        (variable, str(option))
                        for variable, options in sorted(domains.items())
                        for option in options
                    )
                if not selections:
                    continue
                if (
                    template.source_condition == "source_untapped"
                    and source.tapped
                ):
                    continue
                if (
                    template.source_condition == "source_attacking"
                    and not source.attacking
                ):
                    continue
                mana, printed_cost = declaration_mana_cost(self, source, template)
                for variable, option in selections if mana else ():
                    costs.append(
                        self._declaration_cost(
                            cost_id=(
                                f"{kind}-cost:{template.scope}:{source.ref}:"
                                f"{template_index}:{variable}:{option}"
                            ),
                            variable=variable,
                            option=option,
                            payer=payer,
                            mana=mana,
                            source=source,
                            phyrexian_life=template.phyrexian_life,
                            label=(
                                f"{self.display_name(source.object_id)} "
                                f"requires {printed_cost} for "
                                f"{variable} to {kind}."
                            ),
                        )
                    )
        costs.extend(protected_attack_payment_costs(self, kind=kind, payer=payer, domains=domains, by_ref=by_ref))
        return tuple(costs), ()

    def _attack_declaration_costs(
        self,
        active: str,
        domains: Mapping[str, Sequence[str]],
    ) -> tuple[
        tuple[DeclarationCost, ...],
        tuple[tuple[CardInstance, str], ...],
    ]:
        return self._declaration_costs("attack", active, domains)

    def _matches_declaration_predicate(
        self,
        card: CardInstance,
        predicate: DeclarationObjectPredicate,
        *,
        source: CardInstance,
    ) -> bool:
        data = self._effective_card_data(card)
        card_types, subtypes, supertypes = self._type_parts(
            str(data.get("type_line") or "")
        )
        normalized_types = {value.casefold() for value in card_types}
        if predicate.types_any and not normalized_types.intersection(
            value.casefold() for value in predicate.types_any
        ):
            return False
        if predicate.types_none and normalized_types.intersection(
            value.casefold() for value in predicate.types_none
        ):
            return False
        normalized_supertypes = {
            value.casefold() for value in supertypes
        }
        if predicate.supertypes_any and not normalized_supertypes.intersection(
            value.casefold() for value in predicate.supertypes_any
        ):
            return False
        if predicate.supertypes_none and normalized_supertypes.intersection(
            value.casefold() for value in predicate.supertypes_none
        ):
            return False
        normalized_subtypes = {value.casefold() for value in subtypes}
        if predicate.subtypes_any and not normalized_subtypes.intersection(
            value.casefold() for value in predicate.subtypes_any
        ):
            return False
        if predicate.subtypes_none and normalized_subtypes.intersection(
            value.casefold() for value in predicate.subtypes_none
        ):
            return False
        colors = {
            str(value).upper() for value in data.get("colors", [])
        }
        if predicate.colors_any and not colors.intersection(
            str(value).upper() for value in predicate.colors_any
        ):
            return False
        if predicate.colors_none and colors.intersection(
            str(value).upper() for value in predicate.colors_none
        ):
            return False
        keywords = normalized_keywords(data.get("keywords", []))
        if predicate.keywords_any and not keywords.intersection(
            str(value).casefold() for value in predicate.keywords_any
        ):
            return False
        if predicate.keywords_none and keywords.intersection(
            str(value).casefold() for value in predicate.keywords_none
        ):
            return False
        if predicate.token is not None and card.is_token != predicate.token:
            return False
        if predicate.goaded is not None:
            goaded = bool(active_goading_players(self, card))
            if goaded != predicate.goaded:
                return False
        if predicate.tapped is not None and card.tapped != predicate.tapped:
            return False
        if predicate.enchanted is not None:
            enchanted = False
            for attachment_id in card.attachments:
                attachment = self.state.cards.get(attachment_id)
                if (
                    attachment is None
                    or attachment.zone != "battlefield"
                    or attachment.phased_out
                    or attachment.attached_to != card.object_id
                ):
                    continue
                _, attachment_subtypes, _ = self._type_parts(
                    str(
                        read_characteristic_field(self, attachment, "type_line")
                        or ""
                    )
                )
                if "aura" in attachment_subtypes:
                    enchanted = True
                    break
            if enchanted != predicate.enchanted:
                return False
        if not predicate.matches_public_state(card.counters, mana_value=data.get("mana_value")):
            return False
        for comparison_rule in (
            *((predicate.stat,) if predicate.stat is not None else ()),
            *predicate.additional_stats,
        ):
            if not comparison_rule.matches(self, card, source):
                return False
        return True

    def _restriction_variables(
        self,
        template: DeclarationRestrictionTemplate,
        source: CardInstance,
        domains: Mapping[str, Sequence[str]],
    ) -> tuple[str, ...]:
        if template.scope == "self":
            return (source.ref,) if source.ref in domains else ()
        if template.scope == "attached":
            attached = self.state.cards.get(source.attached_to or "")
            return (
                (attached.ref,)
                if attached is not None and attached.ref in domains
                else ()
            )
        if template.scope == "attached_option":
            return tuple(sorted(domains))
        if template.scope == "source_opponents":
            by_ref = {
                card.ref: card for card in self.state.cards.values()
            }
            return tuple(
                variable
                for variable in sorted(domains)
                if variable in by_ref
                and by_ref[variable].controller != source.controller
            )
        return tuple(sorted(domains))

    def _restriction_is_relevant(
        self,
        scope: str | None,
        source: CardInstance,
        domains: Mapping[str, Sequence[str]],
    ) -> bool:
        if not domains:
            return False
        if scope == "self":
            return source.ref in domains
        if scope == "attached":
            attached = self.state.cards.get(source.attached_to or "")
            return attached is not None and attached.ref in domains
        if scope == "attached_option":
            attached = self.state.cards.get(source.attached_to or "")
            return attached is not None and any(
                attached.ref in options for options in domains.values()
            )
        if scope == "source_opponents":
            return any(
                card.ref in domains and card.controller != source.controller
                for card in self.state.cards.values()
            )
        if scope == "source_option":
            return any(source.ref in options for options in domains.values())
        return True

    def _declaration_condition_player(
        self,
        role: DeclarationConditionPlayer,
        *,
        kind: str,
        source: CardInstance,
        variable: str,
        option: str,
        by_ref: Mapping[str, CardInstance],
    ) -> str | None:
        if role == "source_controller":
            return source.controller
        if kind == "attack":
            if role == "attacking_player":
                attacker = by_ref.get(variable)
                return attacker.controller if attacker is not None else None
            return self._defending_player_for_attack_target(option)
        if role == "attacking_player":
            attacker = by_ref.get(option)
            return attacker.controller if attacker is not None else None
        blocker = by_ref.get(variable)
        return blocker.controller if blocker is not None else None

    def _declaration_battlefield_count(
        self,
        condition: DeclarationBattlefieldCondition,
        *,
        player: str,
        source: CardInstance,
        exclude_source: bool,
    ) -> int:
        return sum(
            1
            for card in self.state.cards.values()
            if card.zone == "battlefield"
            and not card.phased_out
            and card.controller == player
            and (not exclude_source or card.object_id != source.object_id)
            and any(
                self._matches_declaration_predicate(
                    card,
                    predicate,
                    source=source,
                )
                for predicate in condition.predicates_any
            )
        )

    def _declaration_condition_holds(
        self,
        condition: DeclarationCondition,
        *,
        kind: str,
        source: CardInstance,
        variable: str,
        option: str,
        by_ref: Mapping[str, CardInstance],
    ) -> bool:
        fixed_verdict = fixed_declaration_condition_verdict(
            self,
            condition,
            kind=kind,
            source=source,
            variable=variable,
            option=option,
            by_ref=by_ref,
        )
        if fixed_verdict is not None:
            return fixed_verdict
        if isinstance(condition, DeclarationCombatCondition):
            return (
                condition.kind == "attacking_alone"
                and len(self._current_attacker_cards()) == 1
            )
        if isinstance(condition, DeclarationTurnHistoryCondition):
            if condition.fact == "attacked_player":
                if kind != "attack" or option not in self.active_seats:
                    return False
                return self._object_attacked_player_this_turn(
                    source.logical_object_id,
                    option,
                )
            if condition.player is None:
                return False
            player = self._declaration_condition_player(
                condition.player,
                kind=kind,
                source=source,
                variable=variable,
                option=option,
                by_ref=by_ref,
            )
            if player is None:
                return False
            if condition.fact == "cast_spell":
                return self._player_cast_spell_this_turn(player)
            if condition.fact == "cast_creature_spell":
                return self._player_cast_spell_this_turn(
                    player,
                    creature=True,
                )
            if condition.fact == "cast_noncreature_spell":
                return self._player_cast_spell_this_turn(
                    player,
                    creature=False,
                )
            if condition.fact == "creature_died_under_control":
                return self._creature_died_under_control_this_turn(player)
            if condition.fact == "opponent_dealt_damage":
                return opponent_was_dealt_damage_this_turn(
                    self.state.turn_history,
                    turn_sequence=self.state.turn_sequence,
                    player=player,
                    active_players=self.active_seats,
                )
            return False
        if isinstance(condition, DeclarationSharedSubtypeCondition):
            player = self._declaration_condition_player(
                condition.player,
                kind=kind,
                source=source,
                variable=variable,
                option=option,
                by_ref=by_ref,
            )
            if player is None:
                return False
            subtype_counts: dict[str, int] = {}
            for card in self.state.cards.values():
                if (
                    card.zone != "battlefield"
                    or card.phased_out
                    or card.controller != player
                ):
                    continue
                data = self._effective_card_data(card)
                card_types, subtypes, _ = self._type_parts(
                    str(data.get("type_line") or "")
                )
                if "creature" not in card_types:
                    continue
                for subtype in subtypes:
                    subtype_counts[subtype] = (
                        subtype_counts.get(subtype, 0) + 1
                    )
            return any(
                count >= condition.minimum
                for count in subtype_counts.values()
            )
        player = self._declaration_condition_player(
            condition.player,
            kind=kind,
            source=source,
            variable=variable,
            option=option,
            by_ref=by_ref,
        )
        if player is None:
            return False
        count = self._declaration_battlefield_count(
            condition,
            player=player,
            source=source,
            exclude_source=condition.exclude_source,
        )
        if condition.compare_player is None:
            return count >= condition.minimum and (
                condition.maximum is None or count <= condition.maximum
            )
        other = self._declaration_condition_player(
            condition.compare_player,
            kind=kind,
            source=source,
            variable=variable,
            option=option,
            by_ref=by_ref,
        )
        if other is None:
            return False
        other_count = self._declaration_battlefield_count(
            condition,
            player=other,
            source=source,
            exclude_source=False,
        )
        return count > other_count

    def _declaration_option_matches_relation(
        self,
        template: DeclarationRestrictionTemplate,
        *,
        kind: str,
        source: CardInstance,
        option: str,
        by_ref: Mapping[str, CardInstance],
    ) -> bool:
        """Return whether an option is in a represented source-relative scope."""

        if template.option_relation is None:
            return True
        if template.option_relation != "source_controller":
            return False
        if kind == "block":
            opposing = by_ref.get(option)
            return (
                opposing is not None
                and opposing.controller == source.controller
            )
        if option == source.controller:
            return True
        if not template.includes_planeswalkers:
            return False
        target = by_ref.get(option)
        if target is None or target.controller != source.controller:
            return False
        target_types, _, _ = self._type_parts(
            str(read_characteristic_field(self, target, "type_line") or "")
        )
        return "planeswalker" in target_types

    def _declaration_restrictions(
        self,
        kind: str,
        domains: Mapping[str, Sequence[str]],
    ) -> tuple[
        dict[str, tuple[str, ...]],
        tuple[DeclarationRestriction, ...],
        tuple[tuple[CardInstance, str], ...],
    ]:
        """Apply represented static CR 508.1c/509.1b restrictions."""
        from .declaration_restriction_evaluation import evaluate_declaration_restrictions

        return evaluate_declaration_restrictions(self, kind, domains)

    def _combat_sides(self):
        from .rules.team_combat import TeamCombat
        return TeamCombat.read(self)

    def _combat_targets(self, seat, sides):
        from .rules.next_turn_attack_restrictions import attack_declaration_targets

        walkers = self._attackable_planeswalkers(seat)
        battles = self._attackable_battles(seat)
        if sides.shared or getattr(self.state.config, "multiplayer", None) is not None:
            walkers = [row for row in walkers if row["controller"] in sides.defending]
            battles = [row for row in battles if row["protector"] in sides.defending]
        targets = attack_declaration_targets(self, seat, walkers, battles)
        return walkers, battles, [ref for ref in targets
                                  if ref not in self.state.players or ref in sides.defending]

    def _current_attack_requirements(self, card):
        return typed_attacker_requirements(
            self, card, active_seats=self.active_seats, error_type=GameRuleError,
            goading_players=active_goading_players(self, card),
        )

    def _required_attacker_cards(self, sides):
        """CR 506.7. Snapshot effects after payment, independent of legality."""
        from .combat_relationship_state import eligible_combat_role

        return [card for _, card in sides.controllers(self, sides.attacking)
                if eligible_combat_role(self, card) and self._current_attack_requirements(card)]

    def _required_attackers(self, sides):
        """CR 506.7. Snapshot effects after payment, independent of legality."""
        return sorted(card.ref for card in self._required_attacker_cards(sides))

    def had_to_attack(self, attacker: Any) -> bool:
        """CR 506.7: whether a creature had to attack in the current combat."""
        combat = self.state.combat
        if isinstance(attacker, CardInstance):
            if combat.required_attacker_identities:
                return attacker.logical_object_id in combat.required_attacker_identities
            return attacker.ref in combat.required_attackers
        if type(attacker) is str and attacker:
            return combat.had_to_attack(attacker)
        raise ValueError("had_to_attack requires a CardInstance or nonempty attacker identity")

    @characteristic_read_method
    def _attack_declaration_components(
        self,
        active: str,
    ) -> tuple[
        DeclarationProblem,
        tuple[DeclarationCost, ...],
        tuple[tuple[CardInstance, str, str], ...],
    ]:
        from .rules.counter_bound_attack import counter_bound_attack_options
        from .semantic_runtime.static_control_01_runtime import overencumbered_blocks_combat_attacks

        if overencumbered_blocks_combat_attacks(self.state):
            return (
                DeclarationProblem(
                    domains={},
                    requirements=(),
                    restrictions=(),
                    costed_options=frozenset(),
                ),
                (),
                (),
            )

        sides = self._combat_sides()
        seats = sides.attacking if sides.shared else (active,)
        targets = {seat: self._combat_targets(seat, sides) for seat in seats}
        domains: dict[str, tuple[str, ...]] = {}
        requirements: list[DeclarationRequirement] = []
        for seat, card in sides.controllers(self, seats):
            if self._attack_declaration_error(card, seat) is not None:
                continue
            planeswalkers, _, defenders = targets[seat]
            domains[card.ref] = counter_bound_attack_options(self.state, card, defenders, planeswalkers)
            requirements.extend(self._current_attack_requirements(card))
        domains, restrictions, restriction_gaps = (
            self._declaration_restrictions("attack", domains)
        )
        from .rules.opponent_must_attack_requirement import opponent_must_attack_player_requirements

        requirements.extend(
            opponent_must_attack_player_requirements(
                self, seats, domains=domains, active_seats=self.active_seats,
            )
        )
        costs, cost_gaps = sides.costs(self, seats, domains, self._attack_declaration_costs)
        problem = DeclarationProblem(
            domains=domains,
            requirements=tuple(requirements),
            restrictions=restrictions,
            costed_options=frozenset(cost.selection for cost in costs),
        )
        gaps = tuple(
            (source, line, "restriction")
            for source, line in restriction_gaps
        ) + tuple(
            (source, line, "cost") for source, line in cost_gaps
        )
        return problem, costs, gaps

    def _attack_declaration_problem(self, active: str) -> DeclarationProblem:
        return self._attack_declaration_components(active)[0]

    def _block_declaration_costs(
        self,
        defender: str,
        domains: Mapping[str, Sequence[str]],
    ) -> tuple[
        tuple[DeclarationCost, ...],
        tuple[tuple[CardInstance, str], ...],
    ]:
        return self._declaration_costs("block", defender, domains)

    @characteristic_read_method
    def _block_declaration_components(
        self,
        defender: str,
    ) -> tuple[
        DeclarationProblem,
        tuple[DeclarationCost, ...],
        tuple[tuple[CardInstance, str, str], ...],
        tuple[menace.MenaceBlockRestriction, ...],
    ]:
        sides = self._combat_sides()
        eligible = sides.blockable_attackers(self, defender)
        attacker_cards = [
            card for card in self._current_attacker_cards() if card.object_id in eligible
        ]
        domains: dict[str, tuple[str, ...]] = {}
        blockers_by_ref: dict[str, CardInstance] = {}
        seats = sides.defense(defender)
        for seat, blocker in sides.controllers(self, seats):
            blocker_types, _, _ = self._type_parts(
                str(
                    read_characteristic_field(self, blocker, "type_line")
                    or ""
                )
            )
            if (
                not blocker_tap_allows_block(self,blocker)
                or blocker.phased_out
                or "creature" not in blocker_types
                or "battle" in blocker_types
            ):
                continue
            legal = tuple(
                attacker.ref
                for attacker in attacker_cards
                if self._can_block(attacker, blocker)[0]
            )
            if legal:
                domains[blocker.ref] = legal
                blockers_by_ref[blocker.ref] = blocker

        requirements = typed_blocker_requirements(
            self,
            blockers_by_ref,
            error_type=GameRuleError,
            domains=domains,
        )

        restrictions: list[DeclarationRestriction] = []
        menace_restrictions: list[menace.MenaceBlockRestriction] = []
        for attacker in attacker_cards:
            requirements.extend(
                typed_attacker_block_requirements(
                    self,
                    attacker,
                    domains,
                    blockers_by_ref,
                    error_type=GameRuleError,
                )
            )
            current_menace = menace.current_menace_restriction(
                self._effective_card_data(attacker),
                attacker.ref,
                is_attacking=(
                    attacker.object_id in self.state.combat.attackers
                ),
            )
            if current_menace is not None:
                menace_restrictions.append(current_menace)
                restrictions.append(
                    current_menace.declaration_restriction()
                )
        domains, static_restrictions, restriction_gaps = (
            self._declaration_restrictions("block", domains)
        )
        restrictions.extend(static_restrictions)
        costs, cost_gaps = sides.costs(self, seats, domains, self._block_declaration_costs)
        from .rules.block_capacity import current_block_capacity
        problem = DeclarationProblem(
            domains=domains,
            requirements=tuple(requirements),
            restrictions=tuple(restrictions),
            costed_options=frozenset(cost.selection for cost in costs),
            capacities={ref:current_block_capacity(self,blockers_by_ref[ref],eligible_attackers=len(options))
                        for ref,options in domains.items()},
        )
        gaps = tuple(
            (source, line, "restriction")
            for source, line in restriction_gaps
        ) + tuple(
            (source, line, "cost") for source, line in cost_gaps
        )
        return problem, costs, gaps, tuple(menace_restrictions)

    def _block_declaration_problem(
        self,
        defender: str,
    ) -> DeclarationProblem:
        return self._block_declaration_components(defender)[0]

    @staticmethod
    def _validate_declaration_requirements(
        problem: DeclarationProblem,
        declaration: Mapping[str, str],
    ) -> None:
        try:
            evaluation = problem.evaluate(declaration)
        except (DeclarationConstraintError, DeclarationSearchLimitError) as exc:
            raise GameRuleError(str(exc)) from exc
        if evaluation.restriction_errors:
            raise GameRuleError(evaluation.restriction_errors[0])
        if len(evaluation.satisfied) != evaluation.maximum:
            raise GameRuleError(
                "Combat declaration satisfies "
                f"{len(evaluation.satisfied)} of a possible "
                f"{evaluation.maximum} requirements"
            )

    @staticmethod
    def _required_attack_override_refs(problem: DeclarationProblem) -> tuple[str, ...]:
        """Return candidate refs strictly required regardless of defender choice."""
        if not problem.requirements or problem.restrictions:
            return ()
        costed = problem.costed_options
        required = {
            req.variable
            for req in problem.requirements
            if req.kind == "choose"
            and req.variable in problem.domains
            and any((req.variable, opt) not in costed for opt in problem.domains[req.variable])
        }
        return tuple(sorted(required))

    def _build_attack_offer(
        self,
        seat: str,
        sides: Any,
        problem: DeclarationProblem,
        costs: Sequence[DeclarationCost],
        *,
        candidate_refs: set[str] | None = None,
    ) -> dict[str, Any]:
        from .rules.banding import banding_offer

        cards = {card.ref: card for _, card in sides.controllers(self, (seat,))}
        candidates = [
            {"id": ref, "name": self.display_name(card.object_id),
             "sick": haste.is_summoning_sick(self, card),
             "haste": haste.has_effective_haste(self, card)}
            for ref in problem.domains
            if (candidate_refs is None or ref in candidate_refs)
            and (card := cards.get(ref)) is not None
        ]
        planeswalkers, battles, defenders = self._combat_targets(seat, sides)
        defender_refs = set(defenders)
        attack_banding = banding_offer(self, candidates)
        own_costs = tuple(
            cost for cost in costs
            if cost.payer == seat and (candidate_refs is None or cost.variable in candidate_refs)
        )
        return {
            "candidates": candidates,
            **({"banding": attack_banding} if attack_banding else {}),
            **({"enlist": rows} if (rows := enlist_offer_rows(self, seat, candidates)) else {}),
            **({"exert": rows} if (rows := exert_offer_rows(self, seat, candidates)) else {}),
            "defenders": defenders,
            "planeswalker_defenders": [row for row in planeswalkers if row["id"] in defender_refs],
            "battle_defenders": [row for row in battles if row["id"] in defender_refs],
            "declaration_constraints": problem.projection(),
            "declaration_costs": offered_attack_declaration_costs(self, seat, own_costs),
            "payment": {"default": "auto", "manual_fields": ["mana", "payment"],
                        "spend_context": "combat_declaration"},
            **({"restart_team_declaration": True} if len(sides.attacking) > 1 else {}),
        }

    def _issue_attackers(self) -> None:
        active = self.state.active_player
        if active not in self.active_seats:
            self._advance_step()
            return
        from .rules.master_warcraft import attack_override_chooser
        from .semantic_choices.master_warcraft import build_attack_override_offer
        sides = self._combat_sides()
        offers = {}
        delegated: tuple[str, str, dict[str, Any], tuple[str, ...]] | None = None
        with characteristic_read_frame(self):
            problem, costs, unresolved = self._attack_declaration_components(active)
            if not unresolved and problem.domains:
                if not sides.shared:
                    override = attack_override_chooser(self.state, active)
                    if override is not None and override != active:
                        required_refs = self._required_attack_override_refs(problem)
                        offer = build_attack_override_offer(
                            self.state,
                            attacking_seat=active,
                            legal_candidate_refs=list(problem.domains),
                            required_refs=required_refs,
                        )
                        delegated = (active, override, offer, required_refs)
                if delegated is None:
                    for seat in sides.attacking:
                        offers[seat] = self._build_attack_offer(seat, sides, problem, costs)
        if unresolved:
            source, line, category = unresolved[0]
            self._pause_for_unsupported_semantic(
                event=f"combat.attack_{category}:{line}",
                source=source,
            )
            return
        if delegated is not None:
            seat, override, offer, required_refs = delegated
            self.permissions.issue(
                kind="combat.attackers",
                role="pilot",
                actors=[override],
                allowed_actions=["attack"],
                payload_by_actor={override: offer},
                continuation={
                    "delegated_attacker_seat": seat,
                    "required_refs": list(required_refs),
                },
            )
            return
        if not offers:
            required_cards = self._required_attacker_cards(sides)
            self._finish_attack_declaration(
                sides, (), {},
                sorted(card.ref for card in required_cards),
                sorted(card.logical_object_id for card in required_cards),
            )
            self._grant_priority(active)
            return
        self.permissions.issue(
            kind="combat.attackers",
            role="pilot",
            actors=list(offers),
            simultaneous=len(offers) > 1,
            allowed_actions=["attack"],
            payload_by_actor=offers,
            continuation={"combat_sides": sides.snapshot()} if sides.shared else None,
        )

    def _attackable_planeswalkers(
        self,
        attacker: str,
    ) -> list[dict[str, Any]]:
        planeswalkers: list[dict[str, Any]] = []
        for card in self.state.cards.values():
            if (
                card.zone != "battlefield"
                or card.phased_out
                or card.controller not in self.active_seats
                or card.controller == attacker
            ):
                continue
            card_types, _, _ = self._type_parts(
                str(
                    read_characteristic_field(self, card, "type_line")
                    or ""
                )
            )
            if "planeswalker" not in card_types or "battle" in card_types:
                continue
            planeswalkers.append(
                {
                    "id": card.ref,
                    "name": self.display_name(card.object_id),
                    "controller": card.controller,
                    "loyalty": int(read_characteristic_field(self, card, "loyalty")),
                }
            )
        return sorted(planeswalkers, key=lambda value: value["id"])

    def _attackable_battles(self, attacker: str) -> list[dict[str, Any]]:
        battles: list[dict[str, Any]] = []
        for card in self.state.cards.values():
            if (
                card.zone != "battlefield"
                or card.phased_out
                or card.battle_protector not in self.active_seats
                or card.battle_protector == attacker
            ):
                continue
            card_types, _, _ = self._type_parts(
                str(
                    read_characteristic_field(self, card, "type_line")
                    or ""
                )
            )
            if "battle" not in card_types:
                continue
            battles.append(
                {
                    "id": card.ref,
                    "name": self.display_name(card.object_id),
                    "controller": card.controller,
                    "protector": card.battle_protector,
                    "defense": int(read_characteristic_field(self, card, "defense")),
                }
            )
        return sorted(battles, key=lambda value: value["id"])

    def _attack_permanent(self, value: str):
        card = next((card for card in self.state.cards.values()
                     if card.ref == value and card.zone == "battlefield" and not card.phased_out), None)
        if card is None:
            return None, ()
        types = self._type_parts(str(read_characteristic_field(self, card, "type_line") or ""))[0]
        return card, types

    def _battle_for_attack_target(self, value: str) -> CardInstance | None:
        card, types = self._attack_permanent(value)
        return card if "battle" in types else None

    def _planeswalker_for_attack_target(self, value: str) -> CardInstance | None:
        card, types = self._attack_permanent(value)
        return card if "planeswalker" in types else None

    def _attack_target_details(
        self,
        attacker: str,
        value: str,
    ) -> dict[str, str] | None:
        from .team import TeamLedger

        if attacker not in self.active_seats:
            return None
        ledger = TeamLedger.read(self.state)

        def opponent(seat):
            return seat in self.active_seats and ledger.are_opponents(attacker, seat)

        if opponent(value):
            return {
                "target": value,
                "kind": "player",
                "defending_player": value,
            }
        card, types = self._attack_permanent(value)
        if "battle" in types:
            kind, defender = "battle", card.battle_protector
        elif "planeswalker" in types:
            kind, defender = "planeswalker", card.controller
        else:
            return None
        if not opponent(defender):
            return None
        return {"target": card.ref, "kind": kind, "defending_player": defender,
                "logical_object_id": card.logical_object_id}

    def _defending_player_for_attack_target(self, value: str) -> str | None:
        if value in self.active_seats:
            return value
        card, types = self._attack_permanent(value)
        if "battle" in types:
            return card.battle_protector
        return card.controller if "planeswalker" in types else None

    def _defending_player_for_attacker(
        self,
        attacker_id: str,
        target: str,
    ) -> str | None:
        combat = self.state.combat
        if attacker_id in combat.attackers and combat.attackers[attacker_id] != target:
            return None
        context = combat.attack_target_context.get(attacker_id)
        if context is not None:
            from .combat_relationship_state import sealed_attack_recipient
            if not sealed_attack_recipient(self, attacker_id, target, context):
                return None
            defender = context.get("defending_player")
            if target in self.state.players and target != defender:
                return None
            return defender if defender in self.state.players else None
        if attacker_id not in self.state.combat.attackers:
            from .combat_relationship_state import previous_defender
            return previous_defender(self, attacker_id, target)
        return self._defending_player_for_attack_target(target)

    def _attack_submission(self, active, response):
        declarations = response.get("attackers")
        if declarations is None:
            declarations = response.get("attacks")
        declarations = declarations or {}
        if isinstance(declarations, list):
            if all(isinstance(value, Mapping) for value in declarations):
                normalized: dict[str, Any] = {}
                for value in declarations:
                    attacker = value.get("attacker") or value.get("id")
                    defender = value.get("defender")
                    if attacker is None or defender is None:
                        raise GameRuleError(
                            "Each attack declaration needs attacker and defender"
                        )
                    attacker_ref = str(attacker)
                    if attacker_ref in normalized:
                        raise GameRuleError(
                            "A creature cannot be declared twice"
                        )
                    normalized[attacker_ref] = defender
                declarations = normalized
            else:
                default_defender = response.get("defender")
                if len({str(value) for value in declarations}) != len(declarations):
                    raise GameRuleError("A creature cannot be declared twice")
                declarations = {
                    str(value): default_defender for value in declarations
                }
        if not isinstance(declarations, Mapping):
            raise GameRuleError("Attack declarations must be a mapping or list")
        chosen: list[tuple[CardInstance, dict[str, str]]] = []
        canonical: dict[str, str] = {}
        used: set[str] = set()
        from .selection.target_query import card_ref_index

        indexed_refs = card_ref_index(self.state.cards.values()) if len(declarations) > 1 else None
        defender_details: dict[str, dict[str, str] | None] = {}
        for value, defender in dict(declarations).items():
            card = self._resolve_object(
                active, str(value), zones={"battlefield"}, controlled_only=True, indexed_refs=indexed_refs,
            )
            if card.object_id in used:
                raise GameRuleError("A creature cannot be declared twice")
            defender = str(defender)
            if defender not in defender_details:
                defender_details[defender] = self._attack_target_details(active, defender)
            target_details = defender_details[defender]
            if target_details is None:
                raise GameRuleError(f"Invalid attack defender {defender}")
            defender = target_details["target"]
            declaration_error = self._attack_declaration_error(
                card,
                active,
            )
            if declaration_error is not None:
                raise GameRuleError(declaration_error)
            chosen.append((card, dict(target_details)))
            canonical[card.ref] = defender
            used.add(card.object_id)

        chosen.sort(key=lambda pair: (pair[0].ref, pair[0].object_id))
        return chosen, canonical

    def _execute_declaration_payment_steps(
        self,
        *,
        locked: LockedDeclarationPayment,
        response: Mapping[str, Any],
        enlist: Sequence[Any] = (),
        exert: Sequence[Any] = (),
        trigger_batch: list[StackItem] | None = None,
        nonmana_steps: Mapping[str, Callable[[], Any]] | None = None,
    ) -> dict[str, Any]:
        """Execute mana, life, enlist, exert, and custom non-mana declaration costs in player order."""
        from .declaration_costs import declaration_payment_order, execute_declaration_payments

        has_mana = any(amount for _, amount in locked.mana)
        has_life = bool(locked.life)
        response_without_order = (
            {key: value for key, value in response.items() if key != "declaration_payment_order"}
            if "declaration_payment_order" in response
            else response
        )
        staged_triggers: list[StackItem] = []
        steps: dict[str, Callable[[], Any]] = {}

        if enlist:
            steps["enlist"] = lambda: commit_enlist_costs(self, enlist)
        if exert:
            steps["exert"] = lambda: commit_exert_costs(self, exert, trigger_batch=staged_triggers)

        mana_life_receipt: dict[str, Any] = {}
        if has_mana:
            steps["mana"] = lambda: None
        if has_life:
            steps["life"] = lambda: None

        if nonmana_steps is not None:
            if not isinstance(nonmana_steps, Mapping):
                raise GameRuleError("Non-mana declaration payment steps must be a mapping")
            for step_id, step_fn in nonmana_steps.items():
                if type(step_id) is not str or not step_id.strip():
                    raise GameRuleError("Declaration payment id must be a non-empty string")
                if step_id in steps:
                    raise GameRuleError(f"Duplicate declaration payment id {step_id!r}")
                if not callable(step_fn):
                    raise GameRuleError(f"Declaration payment handler for {step_id!r} is not callable")
                steps[step_id] = step_fn

        resolved_order = declaration_payment_order(response, required=tuple(steps))

        if has_mana and has_life:
            mana_idx = resolved_order.index("mana")
            life_idx = resolved_order.index("life")
            if abs(mana_idx - life_idx) == 1:
                pair_order = [
                    kind for kind in resolved_order if kind in ("mana", "life")
                ]
                pair_response = {**response_without_order, "declaration_payment_order": pair_order}

                def _pay_pair() -> dict[str, Any]:
                    receipt = pay_locked_declaration(self, locked, pair_response)
                    mana_life_receipt.update(receipt)
                    return receipt

                first_key, second_key = pair_order[0], pair_order[1]
                steps[first_key] = _pay_pair
                steps[second_key] = lambda: None
            else:
                mana_only_plan = LockedDeclarationPayment(
                    locked.payer, locked.mana, locked.selected, 0, locked.methods,
                )

                def _pay_split_life() -> None:
                    commit_declaration_life_payment(self, locked.payer, locked.life)
                    if locked.methods:
                        mana_life_receipt["phyrexian_payments"] = dict(locked.methods)
                        mana_life_receipt["life_payment"] = locked.life

                def _pay_split_mana() -> dict[str, Any]:
                    receipt = pay_locked_declaration(self, mana_only_plan, response_without_order)
                    mana_life_receipt.update(receipt)
                    return receipt

                steps["life"] = _pay_split_life
                steps["mana"] = _pay_split_mana
        elif has_mana or has_life:
            key = "mana" if has_mana else "life"

            def _pay_single() -> dict[str, Any]:
                receipt = pay_locked_declaration(self, locked, response_without_order)
                mana_life_receipt.update(receipt)
                return receipt

            steps[key] = _pay_single

        execute_declaration_payments(self, steps, order=resolved_order)

        if not has_mana and not has_life:
            receipt = pay_locked_declaration(self, locked, response_without_order)
        else:
            receipt = {
                "costs": [cost.cost_id for cost in locked.selected],
                "requirements": {key: value for key, value in dict(locked.mana).items() if value},
                "payment": {},
                "mana_sources": [],
                **mana_life_receipt,
            }
            if locked.methods:
                receipt["phyrexian_payments"] = dict(locked.methods)
                receipt["life_payment"] = locked.life

        if "declaration_payment_order" in response:
            receipt["declaration_payment_order"] = list(resolved_order)
        else:
            receipt.pop("declaration_payment_order", None)
        if trigger_batch is not None and staged_triggers:
            trigger_batch.extend(staged_triggers)
        return receipt

    def _complete_attackers(self, decision: Any) -> None:
        active = self.state.active_player
        sides = self._combat_sides()
        sides.validate_declaration(decision)
        continuation = decision.continuation or {}
        delegated_seat = continuation.get("delegated_attacker_seat")
        if delegated_seat is not None:
            from .rules.master_warcraft import attack_override_chooser
            from .semantic_choices.master_warcraft import validate_attack_override_submission

            if sides.shared or delegated_seat != active:
                raise GameRuleError("Invalid delegated attacker seat")
            chooser = decision.actors[0] if len(decision.actors) == 1 else ""
            if attack_override_chooser(self.state, delegated_seat) != chooser:
                raise GameRuleError("The delegated attacker chooser changed")
            response = decision.responses[chooser]
            raw_attackers = response.get("attackers")
            if raw_attackers is None:
                raw_attackers = response.get("attacks")
            defender_assignments = response.get("defender_assignments")
            if isinstance(raw_attackers, Mapping):
                defender_assignments = raw_attackers
                chosen_refs: Any = list(raw_attackers)
            elif isinstance(raw_attackers, (list, tuple)):
                if any(isinstance(item, Mapping) for item in raw_attackers):
                    defender_assignments = {
                        str(item.get("attacker") or item.get("id") or ""): item.get("defender")
                        for item in raw_attackers
                        if isinstance(item, Mapping)
                    }
                    chosen_refs = list(defender_assignments)
                else:
                    chosen_refs = raw_attackers
            elif raw_attackers is None:
                chosen_refs = []
            else:
                chosen_refs = raw_attackers
            with characteristic_read_frame(self):
                problem, costs, unresolved = self._attack_declaration_components(active)
                if unresolved:
                    raise GameRuleError(
                        "The attack declaration has unresolved restriction or cost semantics"
                    )
                required_refs = self._required_attack_override_refs(problem)
                selection = validate_attack_override_submission(
                    self.state,
                    chooser=chooser,
                    attacking_seat=delegated_seat,
                    chosen_refs=chosen_refs,
                    legal_candidate_refs=tuple(problem.domains),
                    required_refs=required_refs,
                    defender_assignments=defender_assignments or response.get("defender"),
                )
                if not selection.chosen_refs:
                    required_cards = self._required_attacker_cards(sides)
                    self._finish_attack_declaration(
                        sides, (), {},
                        sorted(card.ref for card in required_cards),
                        sorted(card.logical_object_id for card in required_cards),
                    )
                    self._grant_priority(active)
                    return
                selected_set = set(selection.chosen_refs)
                offer = self._build_attack_offer(
                    delegated_seat, sides, problem, costs, candidate_refs=selected_set
                )
            offer["override_chosen_attackers"] = list(selection.chosen_refs)
            offer["override_chooser"] = chooser
            self.permissions.issue(
                kind="combat.attackers",
                role="pilot",
                actors=[delegated_seat],
                allowed_actions=["attack"],
                payload_by_actor={delegated_seat: offer},
                continuation={
                    "override_attackers_seat": delegated_seat,
                    "override_attackers_refs": list(selection.chosen_refs),
                    "override_attackers_chooser": chooser,
                },
            )
            return
        override_refs = continuation.get("override_attackers_refs")
        if override_refs is not None:
            override_seat = continuation.get("override_attackers_seat")
            if sides.shared or override_seat != active or tuple(decision.actors) != (active,):
                raise GameRuleError("Attacking side changed")
        if tuple(decision.actors) != sides.attacking:
            raise GameRuleError("Attacking side changed")
        submissions = {seat: self._attack_submission(seat, decision.responses[seat])
                       for seat in sides.attacking}
        chosen = [pair for pairs, _ in submissions.values() for pair in pairs]
        canonical = {ref: target for _, mapping in submissions.values() for ref, target in mapping.items()}
        if override_refs is not None:
            expected_set = set(override_refs)
            if set(canonical) != expected_set:
                extra = sorted(set(canonical) - expected_set)
                missing = sorted(expected_set - set(canonical))
                raise GameRuleError(
                    "Attack declaration must match Master Warcraft selection "
                    f"(missing={missing}, extra={extra})"
                )
        if len(canonical) != len(chosen) or any(details["defending_player"] not in sides.defending
                                               for _, details in chosen):
            raise GameRuleError("Invalid team attack")
        problem, _offered_costs, unresolved = self._attack_declaration_components(
            active
        )
        if unresolved:
            raise GameRuleError(
                "The attack declaration has unresolved restriction or cost semantics"
            )
        self._validate_declaration_requirements(problem, canonical)
        chosen.sort(key=lambda pair:(pair[0].ref,pair[0].object_id))
        from .rules.banding import prepare_attack_bands
        bands = tuple(band for seat, (pairs, _) in submissions.items()
                      for band in prepare_attack_bands(self, pairs, decision.responses[seat].get("bands")))
        attack_triggers: list[StackItem] = []
        tap_declared_attackers(self, (card for card, _details in chosen))
        # CR 508.1f-h. Offers were for checking requirements. Choose optional
        # costs after tapping, then lock this declaration before paying any.
        plans = {}
        for seat, (pairs, mapping) in submissions.items():
            response = decision.responses[seat]
            enlist = prepare_enlist_costs(self, seat, pairs, response.get("enlist"))
            exert = prepare_exert_costs(self, seat, pairs, response.get("exert"))
            locked, gaps = self._attack_declaration_costs(
                seat, {ref: (target,) for ref, target in mapping.items()}
            )
            if gaps:
                raise GameRuleError("The selected attack has unresolved cost semantics")
            plans[seat] = enlist, exert, LockedDeclarationPayment.capture(seat, locked, mapping, response)
        payments = {}
        for seat, (enlist, exert, locked) in plans.items():
            payments[seat] = self._execute_declaration_payment_steps(
                locked=locked,
                response=decision.responses[seat],
                enlist=enlist,
                exert=exert,
                trigger_batch=attack_triggers,
            )
        payment_details = {"team_payments": payments} if sides.shared else payments[active]
        required_cards = self._required_attacker_cards(sides)
        required = sorted(card.ref for card in required_cards)
        required_identities = sorted(card.logical_object_id for card in required_cards)
        committed = attack_transitions.commit_engine_attack_declaration(
            self, controller=sides if sides.shared else active, chosen=chosen, bands=bands
        )
        surviving_attackers = [
            (self.state.cards[value.attacker_object_id], value.target_context)
            for value in committed
        ]
        for card, target_details in surviving_attackers:
            record_creature_attack_history(self, card, target_details)
        self._finish_attack_declaration(sides, committed, payment_details, required, required_identities)
        for enlist, _, _ in plans.values():
            attack_triggers.extend(enlist_trigger_items(self, enlist))
        attack_triggers.extend(
            attack_transitions.attack_transition_stack_items(self)
        )
        enqueue_trigger_batch(self, attack_triggers)
        self._grant_priority(active)

    def _finish_attack_declaration(self, sides, committed, payments, required, required_identities=()):
        from .combat_relationship_state import CombatCounts

        combat = self.state.combat
        counts = CombatCounts.from_assignments(committed, ())
        combat.attackers_declared = True
        combat.defending_players = list(sides.defending)
        combat.required_attackers = tuple(sorted(set(required)))
        combat.required_attacker_identities = tuple(sorted(set(required_identities)))
        if counts.attackers:
            combat.had_attacking_creature = True
        if not payments and not required and not committed:
            return  # Preserve the event-free automatic pass.
        active = self.state.active_player
        self._log(
            active, "combat.attack",
            f"{active} attacked with {counts.attackers} creature(s).",
            {
                "attackers": {self.state.cards[row.attacker_object_id].ref: row.target
                              for row in committed},
                "declared_attackers": counts.attackers,
                **payments,
                **({"required_attackers": required} if required else {}),
            },
            importance=2,
            changed_objects=sorted(row.attacker_object_id for row in committed),
            changed_players=list(sides.attacking),
        )

    def _resolve_attacker_defending_players(
        self,
        attacker_ids: Sequence[str] | None = None,
    ):
        from .declaration_restrictions import resolve_attacker_defending_players

        return resolve_attacker_defending_players(self, attacker_ids=attacker_ids)

    def _choose_defending_player_for_effect(
        self,
        controller: str,
        *,
        attacker_ids: Sequence[str] | None = None,
        chosen_defender: str | None = None,
    ) -> str:
        from .declaration_restrictions import choose_defending_player_for_effect

        return choose_defending_player_for_effect(
            self,
            controller=controller,
            attacker_ids=attacker_ids,
            chosen_defender=chosen_defender,
        )

    def _attacked_defending_players(self) -> list[str]:
        """Return only defenders whose player or permanent is attacked."""

        attacked = {
            binding.defending_player
            for binding in self._resolve_attacker_defending_players()
        }
        return [
            seat
            for seat in self.apnap_order()
            if seat in attacked
        ]

    def _current_attacker_cards(self) -> list[CardInstance]:
        attackers: list[CardInstance] = []
        for object_id in self.state.combat.attackers:
            card = self.state.cards.get(object_id)
            if (
                card is None
                or card.zone != "battlefield"
                or card.controller not in self._combat_sides().attacking
                or card.phased_out
            ):
                continue
            card_types, _, _ = self._type_parts(
                str(
                    read_characteristic_field(self, card, "type_line")
                    or ""
                )
            )
            if "creature" in card_types and "battle" not in card_types:
                attackers.append(card)
        return attackers

    def _begin_blocker_decisions(self) -> None:
        if not self._current_attacker_cards():
            self.state.combat.blockers_declared = True
            self._grant_priority(self.state.active_player)
            return
        self.state.combat.blocker_cursor = 0
        self._issue_next_blocker()

    def _declared_blocker_count(self, committed):
        """Cumulative CR 506.5 count, final on the last defending seat's event."""
        from .combat_relationship_state import CombatCounts

        # The cursor counts completed decisions including automatic passes.
        # Use immutable declaration events, never live (possibly removed) edges.
        remaining = self.state.combat.blocker_cursor
        previous = set()
        if remaining:
            for event in reversed(self.state.events):
                if event.code == "combat.block":
                    previous.update(event.changed_objects)
                    remaining -= 1
                    if not remaining:
                        break
                elif event.code in {"combat.attack", "combat.end", "step.begin"}:
                    break
        return CombatCounts.from_assignments((), committed, previous_blockers=previous).blockers

    def _issue_next_blocker(self) -> None:
        defenders = self._attacked_defending_players()
        if self._combat_sides().shared:
            defenders = defenders[:1]
        if self.state.combat.blocker_cursor >= len(defenders):
            self.state.combat.blockers_declared = True
            block_triggers.enqueue_block_transition_triggers(self)
            self._grant_priority(self.state.active_player)
            return
        defender = defenders[self.state.combat.blocker_cursor]
        sides = self._combat_sides()
        eligible = sides.blockable_attackers(self, defender)
        attacker_cards = [
            card for card in self._current_attacker_cards() if card.object_id in eligible
        ]
        attackers = [card.ref for card in attacker_cards]
        problem, costs, unresolved, menace_restrictions = (
            self._block_declaration_components(defender)
        )
        minimum_blockers = {
            restriction.attacker_ref: restriction.minimum_blockers
            for restriction in menace_restrictions
        }
        if unresolved:
            source, line, category = unresolved[0]
            self._pause_for_unsupported_semantic(
                event=f"combat.block_{category}:{line}",
                source=source,
            )
            return
        if not problem.domains:
            self._log(
                defender,
                "combat.block",
                f"{defender} had no legal blockers.",
                {
                    "declared_blockers_so_far": self._declared_blocker_count(()),
                    "blocks": {},
                    "costs": [],
                    "requirements": {},
                    "payment": {},
                    "mana_sources": [],
                    "automatic": True,
                },
                importance=1,
                changed_players=[defender],
            )
            self.state.combat.blocker_cursor += 1
            self._issue_next_blocker()
            return
        blockers = list(problem.domains)
        legal_blocks = {
            blocker: list(options)
            for blocker, options in problem.domains.items()
        }
        from .banding_model import projected_attack_bands
        from .rules.master_warcraft import effective_block_chooser
        block_chooser = effective_block_chooser(self.state, defender)
        bands = projected_attack_bands(self.state.combat, self.state.cards)
        if sides.shared:
            offers, frame = sides.block_offers(self, attackers, bands, blockers, legal_blocks, minimum_blockers, problem, costs)
            self.permissions.issue(kind="combat.blockers", role="pilot", actors=list(offers),
                                   simultaneous=len(offers) > 1, allowed_actions=["block"],
                                   payload_by_actor=offers, continuation=frame)
            return
        self.permissions.issue(
            kind="combat.blockers",
            role="pilot",
            actors=[block_chooser],
            allowed_actions=["block"],
            payload_by_actor={
                block_chooser: {
                    **({'defender':defender} if block_chooser!=defender else {}),
                    "attackers": attackers,
                    "blockers": blockers,
                    "legal_blocks": legal_blocks,
                    **({'bands': bands} if bands else {}),
                    "minimum_blockers": minimum_blockers,
                    "declaration_constraints": problem.projection(),
                    "declaration_costs": [
                        cost.to_dict() for cost in costs
                    ],
                    "payment": {
                        "default": "auto",
                        "manual_fields": ["mana", "payment"],
                        "spend_context": "combat_declaration",
                    },
                }
            },
            **({'continuation':{'delegated_blocker_defender':defender}} if block_chooser!=defender else {}),
        )

    def _complete_blockers(self, decision: Any, *, accepted_plan: LockedDeclarationPayment | None = None) -> None:
        from .rules.block_declaration import validate_block_assignments, committed_block_mapping
        from .rules.master_warcraft import effective_block_chooser

        sides = self._combat_sides()
        sides.validate_declaration(decision)
        block_chooser = decision.actors[0]
        responses = decision.responses
        delegate = None
        if sides.shared:
            seats = sides.defending
            defender = seats[0]
            responses, delegate = sides.block_responses(self, decision)
        else:
            defender = decision.continuation.get("delegated_blocker_defender", block_chooser)
            seats = sides.defense(defender)
            if accepted_plan is None and effective_block_chooser(self.state, defender) != block_chooser:
                raise GameRuleError("The delegated blocker chooser changed")
        with characteristic_read_frame(self):
            submissions = {}
            chosen, canonical = [], {}
            for seat in seats:
                response = responses[seat if sides.shared else block_chooser]
                pairs, mapping = validate_block_assignments(self, seat, response.get("blocks"))
                if canonical.keys() & mapping.keys():
                    raise GameRuleError("Duplicate team blocker")
                submissions[seat] = mapping, response
                canonical.update(mapping)
                chosen.extend(pairs)
            problem, costs, unresolved, _ = self._block_declaration_components(defender)
        if unresolved:
            raise GameRuleError(
                "The block declaration has unresolved restriction or cost semantics"
            )
        self._validate_declaration_requirements(problem, canonical)
        if accepted_plan is not None:
            if sides.shared or defender != block_chooser or accepted_plan.payer != defender:
                raise GameRuleError("The locked block payer changed")
            # The physical edges and declaration restrictions were revalidated above.
            # CR 509.1d preserves the cost quoted before mana abilities.
            if LockedDeclarationPayment.capture(
                defender, accepted_plan.selected, canonical, {}
            ) != accepted_plan:
                raise GameRuleError("The locked block selection changed")
            plans = {defender: accepted_plan}
        else:
            plans = {
                seat: LockedDeclarationPayment.capture(
                    seat, tuple(cost for cost in costs if cost.payer == seat), mapping, response
                )
                for seat, (mapping, response) in submissions.items()
            }
        for payer, plan in plans.items():
            if len({cost.cost_id for cost in plan.selected}) != len(plan.selected):
                raise GameRuleError("Duplicate locked block cost")
            if delegate and payer in delegate and (plan.life or any(dict(plan.mana).values())):
                raise GameRuleError("Joint chooser cannot authorize defender payments")
        if not sides.shared and defender != block_chooser:
            plan = plans[defender]
            if plan.methods:
                raise GameRuleError("Only the defender may select a block payment method")
            if any(dict(plan.mana).values()):
                from .rules.opponent_block_control import issue_block_payment
                issue_block_payment(self, defender=defender, chooser=block_chooser, blocks=canonical,
                                    requirements=dict(plan.mana), selected_costs=plan.selected)
                return
        payments = {
            seat: self._execute_declaration_payment_steps(
                locked=plan,
                response=submissions[seat][1],
            )
            for seat, plan in plans.items()
        }
        payment_details = {"team_payments": payments} if sides.shared else payments[defender]
        committed = block_triggers.commit_engine_block_declaration(
            self,
            controller=sides if sides.shared else defender,
            chosen=chosen,
        )
        used_blockers = {
            assignment.blocker_object_id for assignment in committed
        }
        self._log(
            defender,
            "combat.block",
            f"{defender} declared {len(used_blockers)} blocker(s).",
            {
                "blocks": committed_block_mapping(self, committed),
                "declared_blockers_so_far": self._declared_blocker_count(committed),
                **payment_details,
            },
            importance=2,
            changed_objects=sorted(used_blockers),
            changed_players=list(seats),
        )
        self.state.combat.blocker_cursor += 1
        self._issue_next_blocker()

    def _damage_actors(self, snapshot):
        actors = current_combat_damage_actors(self, snapshot=snapshot)
        sides = snapshot.shared_combat
        return actors if sides is None else sides.damage_order(actors)

    def _begin_combat_damage(self) -> None:
        self._initialize_combat_damage_steps()
        self._start_damage_assignments()

    def _start_damage_assignments(self) -> None:
        snapshot = current_combat_damage_snapshot(self)
        self._continue_combat_damage_assignments(
            CombatDamageAssignmentSequence(actors=self._damage_actors(snapshot)),
            snapshot=snapshot,
        )

    def _continue_combat_damage_assignments(
        self,
        sequence: CombatDamageAssignmentSequence,
        *,
        snapshot: CombatDamageSnapshot | None = None,
    ) -> None:
        """Collect CR 510.1/802.5 assignments in public APNAP order."""

        if not isinstance(sequence, CombatDamageAssignmentSequence):
            raise GameRuleError(
                "Combat damage sequencing requires typed immutable state"
            )
        if snapshot is None:
            snapshot = current_combat_damage_snapshot(self)
        if sequence.actors != self._damage_actors(snapshot):
            raise GameRuleError("Combat damage assignment order became stale")
        for announcement in sequence.announcements:
            current_proposal = build_combat_damage_assignment_proposal(
                seat=announcement.actor, snapshot=snapshot,
            )
            if current_proposal.proposal_id != announcement.proposal_id:
                raise GameRuleError(
                    "A previously announced combat damage proposal became stale"
                )
        current = sequence
        while (seat := current.pending_actor) is not None:
            proposal = build_combat_damage_assignment_proposal(seat=seat, snapshot=snapshot)
            automatic = proposal.automatic_assignments()
            if automatic is not None:
                current = current.announce(
                    actor=seat,
                    proposal_id=proposal.proposal_id,
                    assignments=automatic,
                    automatic=True,
                )
                self._record_combat_damage_announcement(
                    current.announcements[-1]
                )
                continue

            self.permissions.issue(
                kind="combat.damage",
                role="pilot",
                actors=[seat],
                allowed_actions=["assign_damage"],
                payload_by_actor={
                    seat: {
                        "combat": self._combat_payload(
                            seat,
                            announced_assignments=(
                                value.to_dict()
                                for value in current.collected_assignments
                            ),
                        ),
                        "instruction": (
                            "Assign damage for the listed sources. Earlier "
                            "APNAP assignments are final and public."
                        ),
                    }
                },
                continuation={
                    "combat_damage_sequence": current.to_dict(),
                },
            )
            return

        waiting = self._apply_combat_assignments(
            [value.to_dict() for value in current.collected_assignments]
        )
        if not waiting:
            self._grant_priority(self.state.active_player)

    def _record_combat_damage_announcement(
        self,
        announcement: CombatDamageAnnouncement,
    ) -> None:
        canonical = [value.to_dict() for value in announcement.assignments]
        self._log(
            announcement.actor,
            "combat.damage.assigned",
            f"{announcement.actor} announced combat-damage assignments.",
            {
                "player": announcement.actor,
                "assignments": canonical,
                "announcement_index": announcement.announcement_index,
                "automatic": announcement.automatic,
                "proposal_id": announcement.proposal_id,
                "damage_step": self.state.combat.damage_step_index + 1,
            },
            importance=1,
            changed_players=[announcement.actor],
        )

    def _complete_combat_damage(self, decision: Any) -> None:
        serialized_sequence = decision.continuation.get(
            "combat_damage_sequence"
        )
        if serialized_sequence is None:
            # Pre-v2 checkpoints cannot authenticate a shared announcement sequence.
            if self._combat_sides().shared:
                raise GameRuleError("Shared combat requires a damage announcement sequence")
            # Backward-compatible completion for a pending pre-v2 checkpoint.
            assignments: list[dict[str, Any]] = []
            for seat in decision.actors:
                assignments.extend(
                    self._validated_combat_damage_assignments(
                        seat,
                        decision.responses[seat].get("assignments") or [],
                    )
                )
            waiting = self._apply_combat_assignments(assignments)
            if not waiting:
                self._grant_priority(self.state.active_player)
            return
        try:
            sequence = CombatDamageAssignmentSequence.from_dict(
                serialized_sequence
            )
        except (CombatDamageSequenceError, TypeError) as exc:
            raise GameRuleError(str(exc)) from exc
        seat = sequence.pending_actor
        if seat is None:
            raise GameRuleError(
                "Completed combat damage sequence cannot receive a response"
            )
        if decision.actors != [seat]:
            raise GameRuleError(
                "Only the current APNAP player may assign combat damage"
            )
        snapshot = current_combat_damage_snapshot(self)
        if sequence.actors != self._damage_actors(snapshot):
            raise GameRuleError("Combat damage assignment order became stale")
        proposal = build_combat_damage_assignment_proposal(seat=seat, snapshot=snapshot)
        try:
            assignments = proposal.validate_after(
                decision.responses[seat].get("assignments") or [], sequence, snapshot
            )
            sequence = sequence.announce(
                actor=seat,
                proposal_id=proposal.proposal_id,
                assignments=assignments,
                automatic=False,
            )
        except (CombatDamageAssignmentError, CombatDamageSequenceError) as exc:
            raise GameRuleError(str(exc)) from exc
        self._record_combat_damage_announcement(
            sequence.announcements[-1]
        )
        self._continue_combat_damage_assignments(sequence, snapshot=snapshot)

    def _validated_combat_damage_assignments(
        self,
        seat: str,
        submitted: Sequence[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        """Compatibility validator for pending pre-sequence Game Record v3 state."""

        proposal = current_combat_damage_proposal(self, seat)
        try:
            assignments = proposal.validate(submitted)
        except CombatDamageAssignmentError as exc:
            raise GameRuleError(str(exc)) from exc
        return [assignment.to_dict() for assignment in assignments]

    def _combat_damage_source_options(
        self, seat: str
    ) -> dict[str, dict[str, Any]]:
        return current_combat_damage_proposal(self, seat).projected_options()

    def _combat_damage_target_exists(
        self,
        target: str,
        *,
        attacker_id: str | None = None,
    ) -> bool:
        """Return whether an attack target is still a legal damage recipient.

        An attacked permanent leaving combat does not remove its attackers
        from combat (CR 506.4c), but an ordinary unblocked attacker then has
        no combat-damage recipient (CR 510.1b).  The declaration-time target
        kind and defending player keep that distinction authoritative.
        """

        if attacker_id is None:
            if target in self.state.players:
                return target in self.active_seats
            return any(
                card.ref == target
                and card.zone == "battlefield"
                and not card.phased_out
                for card in self.state.cards.values()
            )
        context = self.state.combat.attack_target_context.get(attacker_id)
        if context is None:
            context = self._attack_target_details(
                self.state.active_player, target
            )
        if context is None or context.get("target") != target:
            return False
        kind = context.get("kind")
        defender = context.get("defending_player")
        if kind == "player":
            return target == defender and target in self.active_seats
        from .combat_relationship_state import permanent_recipient_kind
        return permanent_recipient_kind(self, context) is not None

    def _combat_payload(
        self,
        seat: str | None = None,
        *,
        announced_assignments: Sequence[Mapping[str, Any]] = (),
    ) -> dict[str, Any]:
        payload = {
            "attackers": {self.state.cards[oid].ref: target for oid, target in self.state.combat.attackers.items()},
            "blockers": {self.state.cards[aid].ref: [self.state.cards[bid].ref for bid in bids] for aid, bids in self.state.combat.blockers.items()},
            "damage_step": self.state.combat.damage_step_index + 1,
            "first_strike_step": self.state.combat.first_strike_step,
            "announced_assignments": [
                dict(value) for value in announced_assignments
            ],
        }
        if self.state.combat.attack_bands:
            from .banding_model import projected_attack_bands
            payload['bands'] = projected_attack_bands(self.state.combat, self.state.cards)
        if seat is not None:
            payload["damage_sources"] = self._combat_damage_source_options(
                seat
            )
        return payload

    def _apply_combat_assignments(
        self,
        assignments: Sequence[Mapping[str, Any]],
        *,
        replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
        replacement_event_ids: Sequence[str] = (),
    ) -> bool:
        """Deal one simultaneous combat-damage batch and stabilize it.

        Returns ``True`` when replacement ordering, trigger ordering, another
        rules choice, a semantic stop, or game end prevents the ordinary
        priority grant.
        """

        declared = [dict(value) for value in assignments]
        try:
            proposals = combat_damage_proposals(
                self,
                declared,
                damage_step_id=EngineCombatDamageQuery(self).damage_step_identity(),
                replacement_event_ids=replacement_event_ids,
            )
            result = resolve_damage_batch(
                self,
                proposals,
                replacement_selections=replacement_selections,
            )
        except ReplacementChoiceRequired as required:
            issue_combat_damage_replacement_choice(
                self,
                assignments=declared,
                selections=replacement_selections,
                required=required,
            )
            return True
        except DamageError as exc:
            raise GameRuleError(str(exc)) from exc

        self.state.combat.damage_assignments.extend(declared)
        dealt_assignments = [
            {
                "source": event.source,
                "target": event.target,
                "amount": event.dealt_amount,
            }
            for event in result.events
            if event.was_dealt
        ]
        for event in result.events:
            if not event.prevented_amount:
                continue
            self._log(
                event.target_controller,
                "combat.damage.prevented",
                (
                    f"{event.prevented_amount} damage from {event.source} "
                    f"to {event.target} was prevented."
                ),
                {
                    "source": event.source,
                    "target": event.target,
                    "assigned_amount": event.assigned_amount,
                    "dealt_amount": event.dealt_amount,
                    "prevented_amount": event.prevented_amount,
                    "applied_effects": list(event.applied_effects),
                },
                importance=1,
                changed_objects=(
                    [event.target_object_id]
                    if event.target_object_id is not None
                    else []
                ),
                changed_players=(
                    [event.target]
                    if event.target_kind == "player"
                    else []
                ),
            )
        self._log(
            None,
            "combat.damage",
            (
                "Combat damage was dealt."
                if dealt_assignments
                else "No combat damage was dealt."
            ),
            {
                "assignments": dealt_assignments,
                "declared_assignments": declared,
                "damage_step": self.state.combat.damage_step_index + 1,
                "first_strike_step": self.state.combat.first_strike_step,
                "damage_events": [
                    event.semantic_context() for event in result.events
                ],
            },
            importance=2,
            changed_objects=result.changed_objects,
            changed_players=result.changed_players,
        )
        if self._semantic_pause_annotation() is not None:
            return True
        from .rules.combat_prevention_tokens import begin_combat_prevention_aftermath

        if begin_combat_prevention_aftermath(self, result):
            return True
        return self._stabilize()

    # Cleanup, state-based actions, and player elimination
    # ------------------------------------------------------------------
    def _complete_cleanup_discard(self, decision: Any) -> None:
        seat = decision.actors[0]
        if (
            self.state.game_over
            or seat != self.state.active_player
            or (self.state.phase, self.state.step) != ("ending", "cleanup")
            or self.state.priority_player is not None
        ):
            raise GameRuleError("Cleanup discard offer is stale")
        player = self.state.players[seat]
        context = decision.payload_by_actor.get(seat)
        if not isinstance(context, Mapping):
            raise GameRuleError("Cleanup discard offer is malformed")
        maximum = effective_maximum_hand_size(self, seat)
        required = 0 if maximum is None else max(0, len(player.zones["hand"]) - maximum)
        count = context.get("count")
        if type(count) is not int or count != required or required <= 0:
            raise GameRuleError("Cleanup discard offer is stale")
        offered_hand = context.get("hand")
        expected_hand = [self.state.cards[oid].ref for oid in player.zones["hand"]]
        if (
            not isinstance(offered_hand, list)
            or any(not isinstance(row, Mapping) for row in offered_hand)
            or [row.get("id") for row in offered_hand] != expected_hand
        ):
            raise GameRuleError("Cleanup discard offer is stale")
        raw_values = decision.responses[seat].get("cards")
        if not isinstance(raw_values, list):
            raise GameRuleError("Cleanup discard cards must be a list")
        values = list(raw_values)
        if len(values) != required:
            raise GameRuleError(f"{seat} must discard exactly {required} card(s)")
        objects: list[str] = []
        for value in values:
            if type(value) is not str:
                raise GameRuleError("Cleanup discard card reference must be a string")
            card = self._resolve_object(seat, value, zones={"hand"}, owned_only=True)
            if card.object_id in objects:
                raise GameRuleError("Duplicate discard")
            objects.append(card.object_id)
        self._move_cards_simultaneously(
            [(object_id, "graveyard") for object_id in objects],
            reason="cleanup discard",
            log=False,
            transition_kinds=uniform_transition_kind_map(
                objects, ZoneTransitionKind.DISCARD
            ),
        )
        self._log(seat, "cleanup.discard", f"{seat} discarded {len(objects)} card(s) to maximum hand size.", {"objects": [self.state.cards[oid].ref for oid in objects]}, importance=1, changed_objects=objects, changed_players=[seat])
        self._finish_cleanup()

    def _numeric_stat(self, object_id: str, stat: str) -> int:
        card = self.state.cards[object_id]
        data = read_characteristic_fields(self, card, ("type_line", stat))
        value = exact_numeric_characteristic(card, data, stat)
        return value if value is not None else 0

    def _attachment_is_legal(
        self,
        attachment: CardInstance,
        *,
        subtypes: set[str],
    ) -> bool | None:
        if attachment.attached_to is None:
            return False
        if "aura" in subtypes:
            return simple_aura_attachment_is_legal(self, attachment)
        target = self.state.cards.get(attachment.attached_to)
        if target is None or target.zone == "outside":
            return False

        if "equipment" not in subtypes and "fortification" not in subtypes:
            return target.zone == "battlefield"
        from .rules.attachment_actions import artifact_attachment_is_legal

        equipment = "equipment" in subtypes
        return artifact_attachment_is_legal(
            self, attachment, target,
            kind="equipment" if equipment else "fortification",
            recipient_type="creature" if equipment else "land", retaining=True,
        )

    def _has_world_supertype(self, card: CardInstance) -> bool:
        type_line = str(read_characteristic_field(self, card, "type_line") or "")
        if "world" not in type_line.casefold():
            return False
        return "world" in self._type_parts(type_line)[2]

    def _refresh_world_supertype_timestamp(
        self,
        card: CardInstance,
        *,
        gained_at: int | None = None,
    ) -> bool:
        """Synchronize how long one battlefield object has been World."""

        if card.zone != "battlefield":
            card.world_supertype_timestamp = None
            return False
        if not self._has_world_supertype(card):
            card.world_supertype_timestamp = None
            return False
        if card.world_supertype_timestamp is None:
            card.world_supertype_timestamp = (
                int(gained_at)
                if gained_at is not None
                else self._next_zone_timestamp()
            )
            return True
        return False

    def _synchronize_world_supertype_timestamps(
        self, changes: WorldTimestampChanges,
    ) -> None:
        """Commit simultaneous gains and losses of the World supertype."""

        for object_id in changes.clears:
            card = self.state.cards[object_id]
            card.world_supertype_timestamp = None
        if changes.gains:
            timestamp = self._next_zone_timestamp()
            for object_id in changes.gains:
                card = self.state.cards[object_id]
                card.world_supertype_timestamp = timestamp

    def _permanent_sba_snapshots(self) -> list[PermanentSnapshot]:
        return permanent_sba_snapshots(self)

    def _object_sba_snapshots(self) -> list[ObjectSnapshot]:
        from .preparation import preparation_copy_retained
        return [
            ObjectSnapshot(
                object_id=card.object_id,
                zone=card.zone,
                is_token=card.is_token,
                is_spell_copy=card.is_spell_copy,
                is_card_copy=card.is_card_copy,
                retained_prepare_spell=preparation_copy_retained(self,card),
            )
            for card in state_based_object_candidates(self)
            if card.zone != "outside"
        ]

    @characteristic_read_method
    def _legend_groups(self) -> list[tuple[str, str, list[str]]]:
        groups: dict[tuple[str, str], list[str]] = {}
        for seat in self.active_seats:
            for object_id in self.state.players[seat].zones["battlefield"]:
                card = self.state.cards[object_id]
                if card.controller != seat or card.phased_out:
                    continue
                data = self._effective_card_data(card)
                type_line = str(data.get("type_line") or "")
                if "legendary" not in type_line.casefold():
                    continue
                name = str(data.get("name") or "")
                if not name:
                    continue
                key = (seat, name)
                groups.setdefault(key, []).append(object_id)
        return [(seat, name, ids) for (seat, name), ids in groups.items() if len(ids) > 1]

    def _repair_battle_protectors(self) -> str | None:
        """Apply or request the represented CR 704.5x-y protector repair."""

        live = self.apnap_order()
        seat_rank = {seat: index for index, seat in enumerate(live)}
        battlefield = [
            self.state.cards[object_id]
            for seat in live
            for object_id in self.state.players[seat].zones["battlefield"]
        ]
        automatic: list[CardInstance] = []
        graveyard: list[CardInstance] = []
        choices: list[tuple[CardInstance, tuple[str, ...]]] = []
        with characteristic_read_frame(self):
            for battle in battlefield:
                if battle.zone != "battlefield" or battle.phased_out:
                    continue
                plan = self._battle_protector_plan(battle, entry=False)
                if plan.action == "skip":
                    continue
                if plan.action == "automatic":
                    automatic.append(battle)
                elif plan.action == "graveyard":
                    graveyard.append(battle)
                else:
                    choices.append((battle, plan.candidates))
        if not automatic and not graveyard and not choices:
            return None

        automatic.sort(key=lambda card: seat_rank.get(card.controller, len(live)))
        graveyard.sort(key=lambda card: seat_rank.get(card.controller, len(live)))
        choices.sort(key=lambda item: seat_rank.get(item[0].controller, len(live)))

        changed = False
        for battle in automatic:
            battle.battle_protector = battle.controller
            self._log(
                battle.controller,
                "state.battle_protector",
                f"{battle.controller} became protector of {battle.ref}.",
                {
                    "battle": battle.ref,
                    "protector": battle.controller,
                    "reason": "Battle has no Battle type",
                },
                importance=2,
                changed_objects=[battle.object_id],
                changed_players=[battle.controller],
            )
            changed = True
        if graveyard:
            self._move_cards_simultaneously(
                [(battle.object_id, "graveyard") for battle in graveyard],
                reason="no legal Battle protector",
                log=False,
            )
            for battle in graveyard:
                self._log(
                    battle.controller,
                    "state.battle_protector",
                    f"{battle.ref} had no legal protector and went to its owner's graveyard.",
                    {"battle": battle.ref, "protector": None, "reason": "no_legal_protector"},
                    importance=2,
                    changed_objects=[battle.object_id],
                )
            changed = True
        if changed:
            return "changed"
        battle, candidates = choices[0]
        self._begin_battle_protector_repair_choice(battle, candidates)
        return "waiting"

    @state_based_object_read_scope
    def _stabilize(self, *, priority_check: StateBasedPriorityCheck | None = None) -> bool:
        """Perform state-based actions until stable.

        Returns True when an external choice (currently the legend rule) or game
        end prevents priority from being granted.
        """
        for _ in range(100):
            if self.state.game_over:
                return True
            pending = self.turn_steps.pending_ending()
            if pending is not None:
                self.turn_steps.validate_pending_ending(pending)
            if self.turn_steps.ending_choice_open(pending):
                return True
            if synchronize_principal_state(self):
                continue

            if self._remove_invalid_combat_objects():
                continue

            try:
                commander_zone_choices = pending_commander_zone_state_choices(
                    self.state.cards.values(),
                    active_seats=self.active_seats,
                    apnap_order=self.apnap_order(),
                )
            except CommanderZoneError as exc:
                raise GameRuleError(str(exc)) from exc
            if commander_zone_choices:
                self._begin_commander_zone_choice(
                    commander_zone_choices[0]
                )
                return True

            prepared = prepare_state_based_pass(self)
            if prepared is None:
                return True
            sba_batch, execution = prepared
            if execution is None:
                return True
            # Freeze loss protection before a simultaneous destruction can
            # remove its source. No departure can invalidate the object plan.
            principal = execution.principal
            from .rules.player_speed_state import start_player_speeds
            speed_started = start_player_speeds(self)
            sba_batch = execution.resolved_batch or sba_batch
            consume_deathtouch_damage_checks(
                self, sba_batch.deathtouch_checks
            )
            if execution.state_changed:
                world_rule_rows = [
                    {
                        "object": self.state.cards[object_id].ref,
                    }
                    for object_id in sba_batch.world_rule
                    if self.state.cards[object_id].zone
                    == "battlefield"
                ]
                world_rule_ids = set(sba_batch.world_rule)
                world_survivors = [
                    card.ref
                    for card in self.state.cards.values()
                    if card.zone == "battlefield"
                    and not card.phased_out
                    and card.world_supertype_timestamp is not None
                    and card.object_id not in world_rule_ids
                ]
                if execution.composition_departure_batch is not None:
                    invalidate_state_based_object_candidates(self)
                detached = commit_state_based_zone_and_attachment_changes(self, execution, sba_batch.detach)
                counter_result = commit_state_based_counter_removals(
                    self, execution.counter_removals
                )
                counter_changes = [
                    {
                        "object": self.state.cards[value.object_id].ref,
                        "pairs_removed": value.pairs_removed,
                    }
                    for value in counter_result.pairs
                ]
                maximum_counter_changes = [
                    {
                        "object": self.state.cards[value.object_id].ref,
                        "counter": value.counter_name,
                        "before": value.before,
                        "maximum": value.maximum,
                        "required_removal": value.required_removal,
                        "after": value.after,
                    }
                    for value in counter_result.maximums
                ]
                ceased: list[dict[str, Any]] = []
                ceased_object_ids: list[str] = []
                for object_id in sba_batch.cease:
                    card = self.state.cards[object_id]
                    if card.zone == "outside":
                        continue
                    previous_zone = card.zone
                    if previous_zone == "stack":
                        self.state.stack = [
                            item
                            for item in self.state.stack
                            if item.card_object_id != card.object_id
                        ]
                    else:
                        self._remove_from_zone(card)
                    card.zone = "outside"
                    card.known_to = list(self.seats)
                    card.revealed_to = list(self.seats)
                    ceased.append(
                        {
                            "object": card.ref,
                            "kind": (
                                "token"
                                if card.is_token
                                else card.object_kind
                            ),
                            "zone": previous_zone,
                        }
                    )
                    ceased_object_ids.append(card.object_id)
                if execution.ordinary_move_to_grave:
                    self._log(
                        None,
                        "state.creatures_died",
                        (
                            "State-based actions moved "
                            f"{len(execution.ordinary_move_to_grave)} permanent(s) "
                            "to graveyards."
                        ),
                        {
                            "objects": [
                                self.state.cards[object_id].ref
                                for object_id in (
                                    execution.ordinary_move_to_grave
                                )
                            ],
                            "put_in_graveyard": [
                                self.state.cards[object_id].ref
                                for object_id in (
                                    sba_batch.put_in_graveyard
                                )
                            ],
                            "destroyed": [
                                self.state.cards[object_id].ref
                                for object_id in (
                                    execution.destruction.destroyed_object_ids
                                )
                            ],
                        },
                        importance=2,
                        changed_objects=execution.ordinary_move_to_grave,
                    )
                if world_rule_rows:
                    self._log(
                        None,
                        "state.world_rule",
                        (
                            "The world rule moved "
                            f"{len(world_rule_rows)} permanent(s) to "
                            "their owners' graveyards."
                        ),
                        {
                            "moved": world_rule_rows,
                            "survivors": world_survivors,
                        },
                        importance=2,
                        changed_objects=list(sba_batch.world_rule),
                        changed_players=sorted(
                            {
                                self.state.cards[object_id].owner
                                for object_id in (
                                    sba_batch.world_rule
                                )
                            }
                        ),
                    )
                if detached:
                    self._log(
                        None,
                        "state.attachments_unattached",
                        (
                            "State-based actions unattached "
                            f"{len(detached)} permanent(s)."
                        ),
                        {
                            "objects": [
                                self.state.cards[object_id].ref
                                for object_id in detached
                            ]
                        },
                        importance=2,
                        changed_objects=detached,
                    )
                if counter_changes:
                    from .state_based_replacement_coordination import log_state_based_counter_annihilation
                    log_state_based_counter_annihilation(self, sba_batch, counter_changes)
                if maximum_counter_changes:
                    self._log(
                        None,
                        "state.counter_maximums",
                        (
                            "State-based actions enforced "
                            "maximum-counter abilities."
                        ),
                        {"changes": maximum_counter_changes},
                        importance=2,
                        changed_objects=[
                            object_id
                            for object_id, _, _ in (
                                sba_batch.counter_maximums_to_remove
                            )
                            if self.state.cards[object_id].zone
                            == "battlefield"
                        ],
                    )
                if ceased:
                    self._log(
                        None,
                        "state.objects_ceased",
                        (
                            "State-based actions caused "
                            f"{len(ceased)} token or copy object(s) to "
                            "cease to exist."
                        ),
                        {"objects": ceased},
                        importance=2,
                        changed_objects=ceased_object_ids,
                        changed_players=sorted(
                            {
                                self.state.cards[object_id].owner
                                for object_id in ceased_object_ids
                            }
                        ),
                    )
            departed = commit_principal_pass(self, principal)
            if departed:
                invalidate_state_based_object_candidates(self)
            if execution.state_changed or departed or speed_started:
                continue

            protector_repair = self._repair_battle_protectors()
            if protector_repair == "waiting":
                return True
            if protector_repair == "changed":
                continue

            if self._begin_legacy_legend_choice_if_required():
                return True
            if priority_check is not None:
                priority_check.record_final_pass(self.state, sba_batch)
            if self.turn_steps.pending_ending() is not None:
                return False
            # CR 117.5. Automatic placement can change the stack without
            # opening a prompt. Repeat the full scan before offering priority.
            placing = bool(self.state.pending_trigger_batches) or any(
                item.context.get("trigger_target_selection_pending") for item in self.state.stack
            )
            if begin_pending_trigger_batch(self):
                return True
            if begin_trigger_target_selection(self):
                return True
            if placing:
                continue
            return False
        raise StateInvariantError("State-based action loop did not stabilize")

    def _concede_in_pending_window(self, seat: str, response: Mapping[str, Any]) -> None:
        """Leave the continuation visible to its typed departure reconciler."""
        from .turn_priority_owner import commit_confirmed_concession

        decision = self.state.pending_decision
        if decision is None or not self.permissions.supports_pending_concession(decision, seat):
            raise GameRuleError("Unsupported concession window")
        commit_confirmed_concession(self, seat, response)
        if not self.state.game_over and self.state.pending_decision is decision:
            if decision.kind in {"replacement.order", "semantic.choice", "state.legend"}:
                # These prompts must be discarded or rebuilt, never reissued.
                raise GameRuleError("Departure did not retire the old choice")
            if any(actor not in self.active_seats for actor in decision.actors):
                raise GameRuleError("Departure left a stale chooser")
            if decision.kind == "combat.damage":
                # Even a nonchooser may own a blocker or damage recipient.
                sequence = CombatDamageAssignmentSequence.from_dict(
                    decision.continuation["combat_damage_sequence"]
                )
                if decision.actors != [sequence.pending_actor]:
                    raise GameRuleError("Damage assignment actor changed")
                self.permissions.invalidate_current()
                snapshot = current_combat_damage_snapshot(self)
                if sequence.actors != self._damage_actors(snapshot):
                    self._start_damage_assignments()
                else:
                    self._continue_combat_damage_assignments(sequence, snapshot=snapshot)
            else:
                self.permissions.reissue_pending()

    def _eliminate_players(self, seats: Sequence[str], *, reason: str) -> None:
        unique = [seat for seat in unique_preserving_order(seats) if seat in self.active_seats]
        if not unique:
            return
        from .player_result_events import (
            prepare_player_elimination_departures,
            publish_player_elimination_events,
            settle_still_controlled_permanents,
        )
        from .unattachment_triggers import prepare_player_departure_unattachments, dispatch_player_departure_unattachments

        from .state_based_execution import OutcomeRoster

        roster = OutcomeRoster.current(self)
        if roster.giant or roster.emperors:
            # Direct departures (especially concessions) bypass the SBA
            # publisher. Expand before any object or trigger is captured.
            unique = list(roster.resolve(losses=unique).losses)
        from .team import TeamLedger
        from .turn_history import remember_active_actions

        ledger = TeamLedger.read(self.state)
        life_before = {seat: ledger.value(self.state, seat, "life") for seat in unique}
        from .turn_priority_model import priority_members
        for member in priority_members(self.state, self.state.active_player):
            if member in unique:
                remember_active_actions(self.state, member)
        if getattr(self.state, "planar_table", None) is not None:
            self.state.planar_table.commit_departure(self, tuple(unique))
        pin_player_departure_trigger_facts(self, unique)
        owned_departures = prepare_player_elimination_departures(self, unique)
        attachment_departures = prepare_player_departure_unattachments(self, unique)
        departing_monarch = self.state.monarch in unique
        monarch_before_departure = self.state.monarch
        active_before_departure = self.state.active_player
        from .dungeon_runtime import remove_departing_dungeon
        for seat in unique:
            player = self.state.players[seat]
            remove_departing_dungeon(self, seat)
            player.in_game = False
            self.state.departed_life[seat] = life_before[seat]
            clear_mana_undo_stack(player.stats)
            self.state.eliminated_players.append(seat)
        # Every observer of an owned departure must see the same live roster.
        # In particular a simultaneous loser cannot acquire another player's
        # departing object or receive a token during the first seat's cleanup.
        for seat in unique:
            # Remove owned objects before ending grants and synchronizing custody (CR 800.4a).
            # Checkpoints are serialized with sorted mapping keys, while a
            # continuously running game retains construction order. Zone
            # timestamps are authoritative, so elimination must not allocate
            # them according to incidental dictionary insertion order.
            for card in sorted(
                self.state.cards.values(),
                key=lambda value: (value.ref, value.object_id),
            ):
                if card.owner == seat and card.zone != "outside":
                    hidden_identity = card.zone in HIDDEN_ZONES or card.face_down
                    if card.zone == "stack":
                        from .rules.event_spell_copy import pin_event_spell_copy_departure
                        for departing in tuple(self.state.stack):
                            if departing.card_object_id==card.object_id:pin_event_spell_copy_departure(self,departing)
                        self.state.stack = [item for item in self.state.stack if item.card_object_id != card.object_id]
                        card.zone = "outside"
                    elif hidden_identity or not self.active_seats:
                        # Outside is not a zone (CR 400.11). Final departure
                        # cannot request a replacement choice with no players.
                        self._remove_from_zone(card)
                        self._reset_zone_change(card, "outside")
                        card.zone = "outside"
                        if hidden_identity:
                            # Leaving is not a reveal instruction.
                            card.annotations["hidden_after_owner_left"] = True
                            card.known_to = sorted(set(card.known_to).union({card.owner}))
                            card.revealed_to = [
                                viewer
                                for viewer in card.revealed_to
                                if viewer in card.known_to
                            ]
                    else:
                        ZoneTransitionOwner(self).move_card(card.object_id, "outside", reason="owner left game", log=False, defer_control_sync=True)
        removed = control_effects.settle_departing_control(self, unique)
        settle_still_controlled_permanents(self, tuple(unique), publish_departures=owned_departures is not None)
        for seat in unique:
            self.turn_steps.retire_departed_turns(seat)
            self.state.priority_passes = [passed for passed in self.state.priority_passes if passed != seat]
            self._log(seat, "player.eliminated", f"{seat} left the game: {reason}.", {"reason": reason}, importance=3, changed_players=[seat])

        publish_player_elimination_events(self, unique, owned_departures, reason=reason)
        dispatch_player_departure_unattachments(self, attachment_departures)
        remaining = self.active_seats
        from .initiative_runtime import transfer_departing_initiative
        transfer_departing_initiative(self, active_before_departure)
        if departing_monarch:
            if not remaining:
                previous = self.state.monarch
                self.state.monarch = None
                self._log(
                    None,
                    "monarch.change",
                    "No player is the monarch.",
                    {
                        "player": None,
                        "previous": previous,
                        "reason": "the monarch left the game",
                    },
                    importance=2,
                    changed_players=(
                        [str(previous)] if previous is not None else []
                    ),
                )
            else:
                successor = (
                    active_before_departure
                    if active_before_departure in remaining
                    else self._next_active_after(
                        str(
                            active_before_departure
                            or monarch_before_departure
                            or self.state.turn_order[-1]
                        )
                    )
                )
                self.become_monarch(
                    str(successor),
                    reason="the monarch left the game",
                )
        self.state.combat.defending_players = [
            seat
            for seat in self.state.combat.defending_players
            if seat in remaining
        ]
        if not remaining:
            from .state_based_execution import current_draw_reason
            commit_game_draw(self, reason=current_draw_reason() or "All remaining players lost simultaneously.")
        elif OutcomeRoster.current(self).resolve().winners:
            commit_game_win(self, remaining[0])
        elif self.state.priority_player in unique:
            self.state.priority_player = self.turn_priority._live_recipient(self.state.priority_player)
        from .mana_payment_continuations import reconcile_mana_offer
        reconcile_mana_offer(self)
        from .transform_timestamp_order import reconcile_transform_timestamp_order_after_departure
        reconcile_transform_timestamp_order_after_departure(self)
        from .state_based_legend_choices import reconcile_legend_choices_after_departure
        reconcile_legend_choices_after_departure(self)
        from .trigger_targeting import reconcile_trigger_departure
        reconcile_trigger_departure(self, removed)
        from .semantic_choices.cast_trigger_life_payment import reconcile_life_offer
        reconcile_life_offer(self, removed)
        decision = self.state.pending_decision
        if (not self.state.game_over and decision is not None and decision.kind == "combat.damage"
                and "combat_damage_sequence" in decision.continuation
                and any(actor in unique for actor in decision.actors)):
            try:
                sequence = CombatDamageAssignmentSequence.from_dict(decision.continuation["combat_damage_sequence"])
            except (CombatDamageSequenceError, TypeError) as exc:
                raise GameRuleError(str(exc)) from exc
            if decision.actors != [sequence.pending_actor]:
                raise GameRuleError("Departed damage assignment actor changed")
            # Rebuild from surviving sources and the snapshot's rule chooser.
            # A departed actor's old proposal may include vanished targets.
            self.permissions.invalidate_current()
            self._start_damage_assignments()

    # ------------------------------------------------------------------
    # Generic effect DSL used only by the arbiter/semantic executor
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # CR 406.4 / CR 406.5 exile piles, persisted RNG, reveal, provenance
    # ------------------------------------------------------------------
    def _validate_exile_reveal_bundle(
        self,
        *,
        payment_token: str | None,
        action_id: str | None,
        viewers: Sequence[str] | None,
    ) -> tuple[str, str, tuple[str, ...]] | None:
        from .rules.exile_piles import ExilePileError

        provided = (payment_token is not None, action_id is not None, viewers is not None)
        if not any(provided):
            return None
        if not all(provided):
            raise ExilePileError(
                "Deferred post-payment reveal requires payment_token, action_id, and viewers together"
            )
        if type(payment_token) is not str or not payment_token or payment_token != payment_token.strip():
            raise ExilePileError("payment_token must be a non-empty string without outer whitespace")
        if type(action_id) is not str or not action_id or action_id != action_id.strip():
            raise ExilePileError("action_id must be a non-empty string without outer whitespace")
        if not isinstance(viewers, (list, tuple)) or not viewers:
            raise ExilePileError("viewers must be a non-empty sequence of active seats")
        seat_tuple = tuple(viewers)
        if len(set(seat_tuple)) != len(seat_tuple):
            raise ExilePileError("viewers must contain unique seats")
        for seat in seat_tuple:
            if type(seat) is not str or seat not in self.active_seats:
                raise ExilePileError(f"Reveal viewer {seat!r} must be an active player in the game")
        return payment_token, action_id, seat_tuple

    def exile_pile_rng_state(self, *, stream_key: str = "default") -> Any:
        """Read the persisted CR 406.4 exile-pile RNG state for ``stream_key``."""
        from .rules.exile_piles import ExilePileError, ExilePileRngState

        if type(stream_key) is not str or not stream_key or stream_key != stream_key.strip():
            raise ExilePileError("stream_key must be a non-empty string without outer whitespace")
        for annotation in reversed(self.state.annotations):
            if annotation.get("kind") == "exile.pile_rng" and annotation.get("stream") == stream_key:
                return ExilePileRngState.from_dict(annotation["rng_state"])
        return None

    def _persist_exile_pile_rng_state(self, *, stream_key: str, rng_state: Any) -> None:
        self.state.annotations = [
            entry
            for entry in self.state.annotations
            if not (entry.get("kind") == "exile.pile_rng" and entry.get("stream") == stream_key)
        ]
        self.state.annotations.append(
            {
                "kind": "exile.pile_rng",
                "stream": stream_key,
                "rng_state": rng_state.to_dict(),
            }
        )

    def select_random_from_exile_pile(
        self,
        *,
        pile: Any,
        actor: str,
        count: int = 1,
        face_down_only: bool = True,
        instruction_key: str,
        exclude_object_ids: frozenset[str] = frozenset(),
        rng_stream: str = "default",
    ) -> tuple[Any, Any]:
        """Deterministically sample from an exile pile with checkpoint-persisted RNG state (CR 406.4)."""
        from .rules.exile_piles import (
            ExilePileError,
            ExilePileRngState,
            select_random_from_exile_pile as _select_random,
        )

        if type(rng_stream) is not str or not rng_stream or rng_stream != rng_stream.strip():
            raise ExilePileError("rng_stream must be a non-empty string without outer whitespace")
        pre_state = self.exile_pile_rng_state(stream_key=rng_stream)
        if pre_state is None:
            pre_state = ExilePileRngState.from_seed(
                self.state.config.seed,
                instruction_key=f"exile_pile_rng:{rng_stream}",
                seat="engine",
            )
        receipt, post_state = _select_random(
            self.state,
            pile=pile,
            actor=actor,
            count=count,
            face_down_only=face_down_only,
            rng_state=pre_state,
            instruction_key=instruction_key,
            exclude_object_ids=exclude_object_ids,
        )
        self._persist_exile_pile_rng_state(stream_key=rng_stream, rng_state=post_state)
        self.state.annotations.append(
            {
                "kind": "exile.pile_random_receipt",
                "stream": rng_stream,
                "pre_rng_state": pre_state.to_dict(),
                "receipt": receipt.to_dict(),
                "face_down_only": face_down_only,
                "exclude_object_ids": sorted(exclude_object_ids),
            }
        )
        self._log(
            actor,
            "exile.pile_random_selected",
            f"{actor} randomly selected {count} card(s) from exile pile {pile.pile_id}.",
            receipt.public_summary(),
            importance=1,
            changed_players=[pile.owner] if pile.owner in self.state.players else [],
        )
        return receipt, post_state

    def verify_random_pile_receipt(
        self,
        receipt: Any,
        *,
        pre_rng_state: Any = None,
        seed: Any = None,
        expected_instruction_key: str | None = None,
        face_down_only: bool = True,
        exclude_object_ids: frozenset[str] = frozenset(),
    ) -> bool:
        """Verify a CR 406.4 random exile pile receipt using explicit or persisted RNG state."""
        from .rules.exile_piles import (
            ExilePileError,
            ExilePileRngState,
            verify_random_pile_receipt as _verify_receipt,
        )

        resolved_pre = pre_rng_state
        if resolved_pre is None and seed is None:
            digest = getattr(receipt, "pre_rng_state_digest", None)
            if not isinstance(digest, str) or not digest:
                return False
            for annotation in reversed(self.state.annotations):
                if annotation.get("kind") != "exile.pile_random_receipt":
                    continue
                stored_receipt = annotation.get("receipt")
                if not isinstance(stored_receipt, Mapping):
                    continue
                if stored_receipt.get("pre_rng_state_digest") != digest:
                    continue
                try:
                    resolved_pre = ExilePileRngState.from_dict(annotation["pre_rng_state"])
                except (ExilePileError, KeyError, TypeError):
                    return False
                break
            if resolved_pre is None:
                return False
        return _verify_receipt(
            self.state,
            receipt,
            pre_rng_state=resolved_pre,
            seed=seed,
            expected_instruction_key=expected_instruction_key,
            face_down_only=face_down_only,
            exclude_object_ids=exclude_object_ids,
        )

    def begin_exile_pile_choice(
        self,
        *,
        piles: Sequence[Any],
        chooser: str,
        selection_mode: str = "pile",
        count: int = 1,
        require_face_down: bool = True,
        instruction_key: str,
        prompt: str | None = None,
        rng_stream: str = "default",
        reveal_payment_token: str | None = None,
        reveal_action_id: str | None = None,
        reveal_viewers: Sequence[str] | None = None,
    ) -> DecisionGroup:
        """Issue a privacy-safe CR 406.4 pile-level choice decision."""
        from .rules.exile_piles import (
            ExilePileError,
            ExilePileKey,
            build_pile_choice_request,
        )

        pile_tuple = tuple(piles)
        if not pile_tuple:
            raise ExilePileError("At least one exile pile must be offered for choice")
        if any(not isinstance(pile, ExilePileKey) for pile in pile_tuple):
            raise ExilePileError("piles must contain ExilePileKey instances")
        if len(set(pile_tuple)) != len(pile_tuple):
            raise ExilePileError("Offered exile piles must be unique")
        if type(instruction_key) is not str or not instruction_key:
            raise ExilePileError("instruction_key must be a non-empty string")
        if type(rng_stream) is not str or not rng_stream or rng_stream != rng_stream.strip():
            raise ExilePileError("rng_stream must be a non-empty string without outer whitespace")
        reveal_bundle = self._validate_exile_reveal_bundle(
            payment_token=reveal_payment_token,
            action_id=reveal_action_id,
            viewers=reveal_viewers,
        )
        requests = tuple(
            build_pile_choice_request(
                self.state,
                pile=pile,
                chooser=chooser,
                selection_mode=selection_mode,
                count=count,
                require_face_down=require_face_down,
                prompt=prompt,
            )
            for pile in pile_tuple
        )
        pile_id_counts: dict[str, int] = {}
        for pile in pile_tuple:
            pile_id_counts[pile.pile_id] = pile_id_counts.get(pile.pile_id, 0) + 1
        option_ids = [
            (
                pile.pile_id
                if pile_id_counts[pile.pile_id] == 1
                else f"{pile.source_object_id}:{pile.provenance_kind.value}:{pile.pile_id}"
            )
            for pile in pile_tuple
        ]
        if len(set(option_ids)) != len(option_ids):
            raise ExilePileError("Offered exile piles could not be assigned unambiguous option IDs")
        public_piles = [
            {"option_id": option_id, **req.public_context()}
            for option_id, req in zip(option_ids, requests)
        ]
        decision_prompt = prompt or (
            f"Choose an exile pile to select {count} card(s) at random from."
            if selection_mode == "random_from_pile"
            else "Choose an exile pile."
        )
        decision = self.permissions.issue(
            kind="exile.pile_choice",
            role="pilot",
            actors=[chooser],
            allowed_actions=["choose"],
            payload_by_actor={
                chooser: {
                    "prompt": decision_prompt,
                    "selection_mode": selection_mode,
                    "count": count,
                    "piles": public_piles,
                    "choice_schema": {
                        "kind": "choose",
                        "field": "pile_id",
                        "options": option_ids,
                    },
                }
            },
            continuation={
                "exile_pile_choice": {
                    "piles": [pile.to_dict() for pile in pile_tuple],
                    "option_ids": option_ids,
                    "chooser": chooser,
                    "selection_mode": selection_mode,
                    "count": count,
                    "require_face_down": require_face_down,
                    "instruction_key": instruction_key,
                    "rng_stream": rng_stream,
                    "reveal_payment_token": reveal_bundle[0] if reveal_bundle is not None else None,
                    "reveal_action_id": reveal_bundle[1] if reveal_bundle is not None else None,
                    "reveal_viewers": list(reveal_bundle[2]) if reveal_bundle is not None else None,
                }
            },
        )
        self._log(
            chooser,
            "exile.pile_choice_requested",
            f"{chooser} must choose an exile pile.",
            {
                "chooser": chooser,
                "selection_mode": selection_mode,
                "count": count,
                "pile_count": len(pile_tuple),
            },
            importance=1,
        )
        return decision

    def _complete_exile_pile_choice(self, decision: Any) -> None:
        """Validate and resolve a completed CR 406.4 pile-level choice decision."""
        from .rules.exile_piles import (
            ExilePileError,
            ExilePileKey,
            validate_pile_choice,
        )

        spec = decision.continuation.get("exile_pile_choice")
        if not isinstance(spec, Mapping):
            raise ExilePileError("Missing exile pile choice continuation metadata")
        chooser = spec.get("chooser")
        raw_piles = spec.get("piles")
        option_ids = spec.get("option_ids")
        if not isinstance(chooser, str) or chooser not in decision.responses:
            raise ExilePileError("Missing exile pile choice response")
        if not isinstance(raw_piles, list) or not isinstance(option_ids, list) or len(raw_piles) != len(option_ids):
            raise ExilePileError("Malformed exile pile choice continuation metadata")
        available_piles = tuple(ExilePileKey.from_dict(item) for item in raw_piles)
        response = decision.responses[chooser]
        chosen_option = response.get("pile_id")
        if type(chosen_option) is not str or not chosen_option:
            raise ExilePileError("Choose a valid exile pile option")
        if chosen_option not in option_ids:
            raise ExilePileError("Chosen exile pile is not in the legal offered piles")
        chosen_pile = available_piles[option_ids.index(chosen_option)]
        selection_mode = str(spec["selection_mode"])
        count = spec["count"]
        require_face_down = bool(spec["require_face_down"])
        instruction_key = str(spec["instruction_key"])
        rng_stream = str(spec.get("rng_stream") or "default")
        reveal_bundle = self._validate_exile_reveal_bundle(
            payment_token=spec.get("reveal_payment_token"),
            action_id=spec.get("reveal_action_id"),
            viewers=spec.get("reveal_viewers"),
        )
        partition = validate_pile_choice(
            self.state,
            available_piles=available_piles,
            chosen_pile=chosen_pile,
            chooser=chooser,
            require_non_empty=True,
            require_face_down=require_face_down,
        )
        receipt = None
        if selection_mode == "random_from_pile":
            receipt, _ = self.select_random_from_exile_pile(
                pile=chosen_pile,
                actor=chooser,
                count=count,
                face_down_only=require_face_down,
                instruction_key=instruction_key,
                rng_stream=rng_stream,
            )
            selected_ids = [identity.object_id for identity in receipt.selected]
        elif selection_mode == "pile":
            eligible = partition.face_down if require_face_down else partition.all_members
            selected_ids = [identity.object_id for identity in eligible]
        else:
            raise ExilePileError(f"Unsupported pile selection mode: {selection_mode!r}")

        if reveal_bundle is not None:
            payment_token, action_id, viewers = reveal_bundle
            self.begin_exile_post_payment_reveal(
                selected_ids,
                payment_token=payment_token,
                action_id=action_id,
                viewers=viewers,
                pile=chosen_pile,
            )

        summary: dict[str, Any] = {
            "kind": "exile.pile_choice_result",
            "instruction_key": instruction_key,
            "chooser": chooser,
            "option_id": chosen_option,
            "pile_id": chosen_pile.pile_id,
            "source_object_id": chosen_pile.source_object_id,
            "provenance_kind": chosen_pile.provenance_kind.value,
            "selection_mode": selection_mode,
            "count": count,
            "face_down_count": len(partition.face_down),
            "face_up_count": len(partition.face_up),
            "random_receipt_digest": receipt.post_rng_state_digest if receipt is not None else None,
            "pending_reveal_payment_token": reveal_bundle[0] if reveal_bundle is not None else None,
        }
        self.state.annotations.append(summary)
        self._log(
            chooser,
            "exile.pile_chosen",
            f"{chooser} chose exile pile {chosen_pile.pile_id}.",
            {k: v for k, v in summary.items() if k != "kind"},
            importance=1,
            changed_players=[chosen_pile.owner] if chosen_pile.owner in self.state.players else [],
        )

    def begin_exile_post_payment_reveal(
        self,
        card_object_ids: Sequence[str],
        *,
        payment_token: str,
        action_id: str,
        viewers: Sequence[str],
        pile: Any = None,
    ) -> tuple[Any, ...]:
        """Atomically attach deferred CR 406.4 post-payment reveal markers."""
        from .rules.exile_piles import (
            ExilePileError,
            card_exile_pile_memberships,
            mark_pending_post_payment_reveal,
            pending_post_payment_reveal,
        )

        bundle = self._validate_exile_reveal_bundle(
            payment_token=payment_token,
            action_id=action_id,
            viewers=viewers,
        )
        assert bundle is not None
        validated_token, validated_action, validated_viewers = bundle
        ids = tuple(card_object_ids)
        if not ids:
            raise ExilePileError("At least one exiled card is required for post-payment reveal")
        if len(set(ids)) != len(ids):
            raise ExilePileError("Post-payment reveal batch cannot repeat the same card")
        cards: list[CardInstance] = []
        for oid in ids:
            card = self.state.cards.get(oid)
            if card is None or card.zone != "exile" or card.object_kind != "card" or card.is_token or card.is_spell_copy:
                raise ExilePileError("Post-payment reveal requires live physical cards in exile")
            if not card.face_down:
                raise ExilePileError("Post-payment reveal requires currently face-down exiled cards")
            if pending_post_payment_reveal(card) is not None:
                raise ExilePileError("Card already has an active pending post-payment reveal marker")
            if pile is not None and not any(m.pile == pile for m in card_exile_pile_memberships(card)):
                raise ExilePileError("Card does not currently belong to the specified exile pile")
            cards.append(card)
        return tuple(
            mark_pending_post_payment_reveal(
                card,
                payment_token=validated_token,
                action_id=validated_action,
                viewers=validated_viewers,
                pile=pile,
            )
            for card in cards
        )

    def commit_exile_post_payment_reveal(
        self,
        card_object_ids: Sequence[str],
        *,
        payment_token: str,
        payment_completed: bool,
    ) -> list[bool]:
        """Atomically reveal marked face-down exiled cards strictly after payment completes."""
        from .rules.exile_piles import (
            ExilePileError,
            commit_post_payment_reveal,
            pending_post_payment_reveal,
        )

        if payment_completed is not True:
            raise ExilePileError("Cannot reveal before cost payment is complete")
        ids = tuple(card_object_ids)
        if not ids:
            raise ExilePileError("At least one exiled card is required to commit post-payment reveal")
        if len(set(ids)) != len(ids):
            raise ExilePileError("Post-payment reveal commit batch cannot repeat the same card")
        cards: list[CardInstance] = []
        audience: set[str] = set()
        for oid in ids:
            card = self.state.cards.get(oid)
            if card is None or card.zone != "exile" or card.object_kind != "card" or card.is_token or card.is_spell_copy:
                raise ExilePileError("Post-payment reveal requires live physical cards in exile")
            marker = pending_post_payment_reveal(card)
            if marker is None:
                raise ExilePileError("Card has no active pending post-payment reveal marker")
            if marker.payment_token != payment_token:
                raise ExilePileError("Payment token does not match the pending reveal marker")
            cards.append(card)
            audience.update(marker.viewers)
        results = [
            commit_post_payment_reveal(
                card,
                payment_token=payment_token,
                payment_completed=True,
            )
            for card in cards
        ]
        self._log(
            None,
            "exile.post_payment_revealed",
            f"Revealed {sum(1 for item in results if item)} exiled card(s) after payment completed.",
            {
                "payment_token": payment_token,
                "revealed_count": sum(1 for item in results if item),
                "viewers": sorted(audience),
            },
            visibility=sorted(audience | {"analyst"}),
            importance=1,
            changed_players=sorted({card.owner for card in cards}),
        )
        return results

    def cancel_exile_post_payment_reveal(
        self,
        card_object_ids: Sequence[str],
        *,
        payment_token: str,
    ) -> list[bool]:
        """Atomically cancel deferred post-payment reveal markers without revealing cards."""
        from .rules.exile_piles import (
            ExilePileError,
            cancel_post_payment_reveal,
            pending_post_payment_reveal,
        )

        ids = tuple(card_object_ids)
        if not ids:
            raise ExilePileError("At least one exiled card is required to cancel post-payment reveal")
        if len(set(ids)) != len(ids):
            raise ExilePileError("Post-payment reveal cancel batch cannot repeat the same card")
        cards: list[CardInstance] = []
        for oid in ids:
            card = self.state.cards.get(oid)
            if card is None:
                raise ExilePileError("Post-payment reveal cancel requires existing cards")
            marker = pending_post_payment_reveal(card)
            if marker is not None and marker.payment_token != payment_token:
                raise ExilePileError("Payment token does not match the pending reveal marker")
            cards.append(card)
        results = [
            cancel_post_payment_reveal(card, payment_token=payment_token)
            for card in cards
        ]
        if any(results):
            self._log(
                None,
                "exile.post_payment_reveal_cancelled",
                f"Cancelled {sum(1 for item in results if item)} pending exile reveal(s).",
                {
                    "payment_token": payment_token,
                    "cancelled_count": sum(1 for item in results if item),
                },
                importance=1,
            )
        return results

    def tag_exile_provenance(
        self,
        card_object_ids: Sequence[str],
        *,
        source_object_id: str,
        pile_id: str,
        provenance_kind: Any,
        source_logical_object_id: str | None = None,
        owner: str | None = None,
        instruction_id: str | None = None,
        assign_positions: bool = True,
    ) -> tuple[Any, tuple[Any, ...]]:
        """Tag live exiled cards with CR 406.5 provenance (RETURN_INSTRUCTION, OWN_ABILITY, etc.)."""
        from .rules.exile_piles import (
            ExilePileError,
            ExilePileKey,
            ExileProvenanceKind,
            tag_exile_pile_batch,
        )

        if not isinstance(provenance_kind, ExileProvenanceKind):
            raise ExilePileError("provenance_kind must be an ExileProvenanceKind")
        if source_logical_object_id is None:
            source_card = self.state.cards.get(source_object_id)
            if source_card is None:
                raise ExilePileError("source_logical_object_id is required when source card is absent")
            source_logical_object_id = source_card.logical_object_id
        pile_key = ExilePileKey(
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_object_id,
            pile_id=pile_id,
            provenance_kind=provenance_kind,
            owner=owner,
            instruction_id=instruction_id,
        )
        cards: list[CardInstance] = []
        for oid in card_object_ids:
            card = self.state.cards.get(oid)
            if card is None:
                raise ExilePileError(f"Unknown card object_id {oid!r} for exile provenance tag")
            cards.append(card)
        memberships = tag_exile_pile_batch(cards, pile=pile_key, assign_positions=assign_positions)
        return pile_key, memberships

    def exile_cards_with_provenance(
        self,
        card_object_ids: Sequence[str],
        *,
        source_object_id: str,
        pile_id: str,
        provenance_kind: Any,
        source_logical_object_id: str | None = None,
        owner: str | None = None,
        instruction_id: str | None = None,
        face_down: bool = False,
        viewers: Sequence[str] = (),
        reason: str = "",
        log: bool = True,
        assign_positions: bool = True,
    ) -> tuple[Any, tuple[Any, ...]]:
        """Move cards to exile and atomically attach a CR 406.5 provenance pile tag."""
        from .rules.exile_piles import (
            ExilePileError,
            ExilePileKey,
            ExileProvenanceKind,
            tag_exile_pile_batch,
        )

        ids = tuple(card_object_ids)
        if not ids:
            raise ExilePileError("At least one card is required for exile_cards_with_provenance")
        if len(set(ids)) != len(ids):
            raise ExilePileError("Cannot exile the same card twice in one provenance batch")
        if not isinstance(provenance_kind, ExileProvenanceKind):
            raise ExilePileError("provenance_kind must be an ExileProvenanceKind")
        viewer_tuple = tuple(viewers)
        if face_down:
            if len(set(viewer_tuple)) != len(viewer_tuple):
                raise ExilePileError("face_down viewers must contain unique seats")
            for seat in viewer_tuple:
                if type(seat) is not str or seat not in self.active_seats:
                    raise ExilePileError(f"Face-down exile viewer {seat!r} must be an active player")
        for oid in ids:
            if oid not in self.state.cards:
                raise ExilePileError(f"Unknown card object_id {oid!r}")
        if source_logical_object_id is None:
            source_card = self.state.cards.get(source_object_id)
            if source_card is None:
                raise ExilePileError("source_logical_object_id is required when source card is absent")
            source_logical_object_id = source_card.logical_object_id
        pile_key = ExilePileKey(
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_object_id,
            pile_id=pile_id,
            provenance_kind=provenance_kind,
            owner=owner,
            instruction_id=instruction_id,
        )
        exiled_cards: list[CardInstance] = []
        for oid in ids:
            moved = self.move_card(oid, "exile", reason=reason, log=log)
            if moved.zone == "exile":
                if face_down:
                    moved.face_down = True
                    moved.known_to = list(viewer_tuple)
                    moved.revealed_to = []
                exiled_cards.append(moved)
        memberships = tag_exile_pile_batch(
            exiled_cards,
            pile=pile_key,
            assign_positions=assign_positions,
        )
        return pile_key, memberships

    def apply_effect(
        self,
        effect: Mapping[str, Any],
        *,
        actor: str,
        as_cost: bool = False,
    ) -> Any:
        raw_exile_pile = effect.get("exile_pile") if isinstance(effect, Mapping) else None
        exile_pile_key = None
        exile_before: dict[str, int] | None = None
        if raw_exile_pile is not None:
            from .rules.exile_piles import ExilePileError, ExilePileKey

            if str(effect.get("op") or "").casefold() != "exile":
                raise ExilePileError("exile_pile metadata is only valid for op='exile'")
            if not isinstance(raw_exile_pile, Mapping):
                raise ExilePileError("exile_pile metadata must be a mapping")
            exile_pile_key = ExilePileKey.from_dict(raw_exile_pile)
            effect = {k: v for k, v in effect.items() if k != "exile_pile"}
            exile_before = {
                oid: card.zone_timestamp
                for oid, card in self.state.cards.items()
                if card.zone == "exile"
            }
        effect = normalize_game_record_v3_effect(effect)
        op = str(effect.get("op") or "").casefold()
        reason = str(effect.get("reason") or ("cost" if as_cost else "effect"))
        try:
            typed_plan = default_semantic_interpreter().lower_for_seats(
                effect,
                actor=actor,
                default_reason=reason,
                seats=self.seats,
                active_seats=self.active_seats,
                apnap_order=self.apnap_order(),
            )
        except SemanticNodeError as exc:
            raise GameRuleError(str(exc)) from exc
        if typed_plan is None:
            raise GameRuleError(f"Unsupported effect operation {op!r}")
        draw_batch = draw_resolution_batch(typed_plan)
        if draw_batch is not None:
            before = {
                seat: tuple(self.state.players[seat].zones["hand"])
                for seat in {
                    intent.player for intent in draw_batch.intents
                }
            }
            try:
                begin_draw_batch(
                    self,
                    tuple(
                        QueuedDraw(
                            player=intent.player,
                            count=intent.count,
                            reason=intent.reason,
                            private=intent.private,
                            post_draw_actions=intent.post_draw_actions,
                        )
                        for intent in draw_batch.intents
                    ),
                )
            except DrawError as exc:
                raise GameRuleError(str(exc)) from exc
            results = [
                (
                    intent.player,
                    [
                        object_id
                        for object_id in self.state.players[
                            intent.player
                        ].zones["hand"]
                        if object_id not in before[intent.player]
                    ],
                )
                for intent in draw_batch.intents
            ]
            if typed_plan.result_shape == "by_player":
                return dict(results)
            return results[0][1] if results else []
        result = execute_intent_plan(self, typed_plan)
        if exile_pile_key is not None and exile_before is not None:
            from .rules.exile_piles import tag_exile_pile_batch

            newly_exiled = sorted(
                (
                    card
                    for oid, card in self.state.cards.items()
                    if card.zone == "exile"
                    and card.object_kind == "card"
                    and not card.is_token
                    and not card.is_spell_copy
                    and exile_before.get(oid) != card.zone_timestamp
                ),
                key=lambda card: (card.zone_timestamp, card.object_id),
            )
            if newly_exiled:
                tag_exile_pile_batch(newly_exiled, pile=exile_pile_key, assign_positions=True)
        return result

    def create_emblem(
        self,
        owner: str,
        *,
        abilities: Sequence[str],
        display_label: str = "Emblem",
        semantic_key: str | None = None,
        reason: str = "emblem effect",
    ) -> str:
        """Create a public noncard, nonpermanent command-zone object."""
        from .emblems import create_emblem as create_emblem_object

        return create_emblem_object(self, owner, abilities=abilities,
            display_label=display_label, semantic_key=semantic_key, reason=reason)

    def create_token(
        self,
        controller: str,
        *,
        name: str,
        quantity: int = 1,
        tapped: bool = False,
        attacking: str | Sequence[str] | None = None,
        attacking_groups: Sequence[str] = (),
        battle_protector: str | None = None,
        copy_of: str | None = None,
        copy_source_zone: str = "battlefield",
        copy_snapshot: Mapping[str, Any] | None = None,
        characteristics: Mapping[str, Any] | None = None,
        temporary_keywords: Sequence[str] = (),
        aura_target_ref: str | None = None,
        reason: str = "token effect",
        replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    ) -> list[str]:
        try:
            return create_tokens(
                self,
                controller,
                name=name,
                quantity=quantity,
                tapped=tapped,
                attacking=attacking,
                attacking_groups=attacking_groups,
                battle_protector=battle_protector,
                copy_of=copy_of,
                copy_source_zone=copy_source_zone,
                copy_snapshot=copy_snapshot,
                characteristics=characteristics,
                temporary_keywords=temporary_keywords,
                aura_target_ref=aura_target_ref,
                reason=reason,
                replacement_selections=replacement_selections,
            )
        except TokenCreationError as exc:
            raise GameRuleError(str(exc)) from exc

    def change_control(self, object_id: str, new_controller: str, *, reason: str = "") -> None:
        control_effects.change_control(self, object_id, new_controller, reason=reason)

    def apply_shortcut(
        self,
        seat: str,
        proposal: Mapping[str, Any],
    ) -> dict[str, Any]:
        from .card_overrides.shortcuts import execute_shortcut

        self._require_seat(seat, in_game=True)
        return execute_shortcut(self, seat, proposal)

    # ------------------------------------------------------------------
    # Safe testing helper
    # ------------------------------------------------------------------
    def advance_until(self, phase: str, step: str, *, max_transitions: int = 100) -> None:
        target = (phase, step)
        if target not in TURN_STEPS:
            raise ValueError(f"Unknown turn step {target}; valid values are {TURN_STEPS}")
        for _ in range(max_transitions):
            if (self.state.phase, self.state.step) == target:
                return
            if self.state.pending_decision is not None:
                raise GameRuleError(f"Cannot auto-advance through pending {self.state.pending_decision.kind}")
            if self.state.priority_player is not None:
                raise GameRuleError("Cannot auto-pass live priority; submit explicit pass/yield decisions")
            self._advance_step()
        raise GameRuleError(f"Did not reach {target} within {max_transitions} transitions")


_STOCK_LIVE_OBSERVER_READERS = tuple(
    (name, reader, reader.__code__)
    for name in (
        "_effective_card_data", "_effective_card_evaluation", "_read_effective_card_data",
        "_read_live_compiled_base", "_read_compiled_base", "_compiled_base_characteristics",
        "_compiled_ability_fragment_dicts", "card_record", "semantic_program_is_current_trusted",
        "_apply_layered_characteristic_annotations", "_attachment_public_state",
        "_effective_static_component_key_map", "_read_static_component_fragments",
        "_battlefield_program_characteristic_effects",
    )
    for reader in (getattr(CommanderEngine, name),)
)
_STOCK_CARD_RECORD = CommanderEngine.card_record
_STOCK_WORLD_SUPERTYPE = CommanderEngine._has_world_supertype
_STOCK_EVENT_DISPATCH = (CommanderEngine._dispatch_semantic_event, CommanderEngine._dispatch_semantic_event.__code__)
_STOCK_OBSERVER_CATALOG_READ = CardDatabase.by_oracle_id
_STOCK_OBSERVER_CATALOG_CODE = _STOCK_OBSERVER_CATALOG_READ.__code__


def _uses_stock_live_observer_host(host):
    if (type(host) is not CommanderEngine or CommanderEngine.__getattribute__ is not object.__getattribute__
            or type(host.state) is not GameState):
        return False
    catalog = host.card_db
    return (type(catalog) is CardDatabase and CardDatabase.__getattribute__ is object.__getattribute__
            and "by_oracle_id" not in vars(catalog)
            and vars(CardDatabase).get("by_oracle_id") is _STOCK_OBSERVER_CATALOG_READ
            and _STOCK_OBSERVER_CATALOG_READ.__code__ is _STOCK_OBSERVER_CATALOG_CODE)
