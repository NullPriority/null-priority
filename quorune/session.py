from __future__ import annotations

import json
import copy
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
import time
from typing import Any, Iterable, Mapping, Sequence

from .draft import DraftRegistration
from .permissions import decision_context_for_capability
from .carddb import CardDatabase, pinned_catalog_reads
from .card_programs.binding import deck_component_binding_snapshot
from .card_programs.runtime_requirements import deck_requirement_snapshot
from .characteristic_read_frames import characteristic_read_frame, pinned_engine_program_reads
from .commander import SetupEvent, LimitedSheets, OpponentShuffle, initial_review_state, validate_commander_configuration
from .deck import DeckDefinition, DeckLoader, MatchSetup
from .engine import ActionResult, CommanderEngine
from .errors import GameRuleError
from .model import GameConfig, GameState
from .variant_setup import Card, FirstChoice, Profile, Seat, VariantSetup
from .oracle_ir import register_generated_programs
from .projection import ProjectionCursor, StateProjector
from .profiles import (
    DeckProfileCache,
    deck_list_fingerprint,
    deck_source_fingerprint,
)
from .rules.action_catalog import concealed_face_down_exile_cards, visible_decision_payload
from .rules.action_explanations import projected_action_explanations
from .rules.block_prohibitions import projected_unblockable_attackers
from .rules.capabilities import CapabilityRegistry, load_default_capability_registry
from .rules.evidence import _capability_validation_snapshot
from .semantic_runtime.action_permissions import (
    land_play_permission_options,
    library_top_visibility,
)
from .semantic_runtime.combat_metadata import active_goading_players
from .semantic_runtime.hand_visibility import hand_is_public
from .record import (
    ENGINE_VERSION,
    RECORD_SCHEMA_VERSION,
    _PriorManifestSnapshot,
    authoritative_state_hash,
    capability_id,
    checkpoint_envelope,
    database_fingerprint,
    semantics_fingerprint,
    utc_now,
    write_record,
    write_record_privacy_audit,
)
from .record_checkpoint import CheckpointEncoding, VerifiedJournalWriter, _RECOVERABLE_JOURNAL_DIRECTORY
from .record_telemetry import RecordTelemetry
from .sealed_journal import SealedJournal
from .session_formats import (
    PreparedSessionRules,
    assemble_submitted_deck_rules as _assemble_submitted_deck_rules,
    deck_program_names as _deck_program_names,
    deck_rule_names as _deck_rule_names,
    finish_planechase_opening as _finish_planechase_opening,
    open_archenemy_engine as _open_archenemy_engine,
    open_planechase_engine as _open_planechase_engine,
    prepare_archenemy as _prepare_archenemy,
    prepare_conspiracy_draft_inputs as _prepare_conspiracy_draft_inputs,
    prepare_planechase as _prepare_planechase,
)
from .session_actions import (
    build_command_row as _build_command_row,
    build_decision_row as _build_decision_row,
    build_rejected_expansion_row as _build_rejected_expansion_row,
    current_state_hash as _current_state_hash,
    observation_provenance as _observation_provenance,
    prior_rejected_attempts as _prior_rejected_attempts,
    should_stop_plan as _should_stop_plan,
    shuffle_counts as _shuffle_counts,
    verify_rejected_rollback as _verify_rejected_rollback,
)
from .session_plans import (
    ACTION_ALIASES,
    FIELD_ALIASES,
    drive_next_task as _drive_next_task,
    expand_action as _expand_action,
    expand_action_id as _expand_action_id_impl,
    install_plan as _install_plan_impl,
    legal_alternatives as _legal_alternatives_impl,
    load_persisted_plans as _load_persisted_plans,
    ordered_plan_continuation_allowed as _ordered_plan_continuation_allowed_impl,
    resolve_future_choices as _resolve_future_choices_impl,
)
from .session_storage import (
    extract_manifest_provenance as _extract_manifest_provenance,
    prepare_semantic_snapshot as _prepare_semantic_snapshot,
    read_jsonl_entries as _read_jsonl_entries,
    read_record_metadata as _read_record_metadata,
    read_session_sidecars as _read_session_sidecars,
    validate_save_preconditions as _validate_save_preconditions,
    write_or_clean_review_artifacts as _write_or_clean_review_artifacts,
    write_session_sidecars as _write_session_sidecars,
)
from .record_trust import (
    VerifiedRecordRulesCache,
    capture_stack_resolution_inputs,
    command_card_program_fingerprints,
    copy_record_decision_context,
    resolved_semantic_execution_provenance_rows,
    record_semantics_provenance,
    save_record_semantics,
    submit_with_resolution_capture,
    verified_replay_inputs,
)
from .shortcut_priority import SHORTCUT_PRIORITY_FIELD, ObservedPriorityScope, ShortcutPriorityScope, WitnessedAnnouncementPass, WitnessedPassRound
from .turn_priority_model import PRIORITY_WINDOW_HOLDS_FIELD, PriorityWindowHolds
from .review_artifacts import write_review_artifacts
from .semantics import PreparedOraclePrograms, SemanticRegistry


_STOCK_WRITE_RECORD = write_record
_STOCK_WRITE_RECORD_CODE = write_record.__code__


def submit_self_concession(engine, principal, payload, initial):
    """Shared live/replay entry. The independent grant never enters a prompt catalog."""
    from .stack_resolution_inputs import capture_stack_resolutions

    rejected = ActionResult(False, "Invalid self-concession", [], state_changed=False)
    if (set(payload) != {"confirm_concede", "decision_id"}
            or payload["confirm_concede"] is not True
            or type(payload["decision_id"]) is not str):
        return rejected, initial, None
    grant = engine.permissions.concession_capability(principal, payload["decision_id"])
    if grant is None:
        return rejected, initial, None
    start = engine.state.event_sequence
    try:
        with engine.transaction(), capture_stack_resolutions(engine, initial) as capture:
            engine.state.revision += 1
            engine._log(
                grant.actor, "decision.response", f"{principal} submitted a self-concession.",
                {"decision": grant.decision_id, "action": "concede_self"},
                visibility=[grant.actor, "analyst"], importance=0, changed_players=[grant.actor],
            )
            engine.turn_priority.concede_out_of_turn(grant, payload, finish_cleanup=engine._finish_cleanup)
            engine.pump()
    except (GameRuleError, ValueError):
        return rejected, initial, None
    events = list(range(start + 1, engine.state.event_sequence + 1))
    return ActionResult(True, "Accepted self-concession", events), capture.snapshot(), grant


def _state_projector(
    card_db: CardDatabase,
    engine: CommanderEngine,
) -> StateProjector:
    from .rules.casting.overload_costs import projected_overload_text
    from .stack_trace_projection import offered_counterable_stack
    from .haste import summoning_sickness_prohibits_attack
    from .adventure import present_exile_cast_areas
    from .cast_payment_projection import present_cast_payments
    from .rules.activation.mana_group import annotate_mana_offers
    from .rules.action_explanations import present_equip_payments, projected_activation_rows

    def stack_effects(key: str):
        program = engine.semantics.get(key)
        return () if program is None else program.effects

    @contextmanager
    def read_scope():
        with pinned_engine_program_reads(engine), characteristic_read_frame(engine):
            yield

    def present_damage_offers(seat, offers):
        from .combat_damage_engine_adapter import current_combat_damage_proposal
        from .combat_damage_projection import present_damage_assignments
        present_damage_assignments(current_combat_damage_proposal(engine, seat), offers)

    def present_priority_offers(seat, offers):
        annotate_mana_offers(engine, seat, offers)
        present_exile_cast_areas(engine, seat, offers)
        present_cast_payments(engine, seat, offers)
        present_equip_payments(engine, seat, offers)

    return StateProjector(
        card_db,
        engine.state,
        characteristic_resolver=lambda card: engine._effective_card_evaluation(
            card, _include_display=card.zone == "battlefield" and not card.face_down and not card.phased_out,
        ),
        read_scope=read_scope,
        action_explanation_resolver=lambda seat: (
            projected_action_explanations(engine, seat)
        ),
        library_top_visibility_resolver=lambda owner, viewer: (
            library_top_visibility(engine, owner, viewer or "") is not None
        ),
        hand_visibility_resolver=lambda owner: hand_is_public(engine, owner),
        stack_effects_resolver=stack_effects,
        stack_rules_text_resolver=lambda item: projected_overload_text(engine, item),
        stack_program_resolver=engine.semantics.get,
        counterable_stack_resolver=lambda actions: offered_counterable_stack(engine, actions),
        goading_players_resolver=lambda card: active_goading_players(engine, card),
        activation_inspector=lambda card: projected_activation_rows(engine, card),
        summoning_sickness_resolver=lambda card: summoning_sickness_prohibits_attack(engine, card),
        land_play_count_resolver=lambda seat: len(
            land_play_permission_options(engine, seat)
        ),
        land_entry_life_resolver=engine._land_entry_life_amount,
        unblockable_attackers_resolver=lambda refs: projected_unblockable_attackers(engine, refs),
        priority_offer_presenter=present_priority_offers,
        damage_offer_presenter=present_damage_offers,
    )


@dataclass(frozen=True, slots=True)
class PlanechasePreparation:
    """Retain concealed supplements while the private host resolves opening decisions."""

    plan: VariantSetup = field(repr=False)
    state: GameState = field(repr=False)
    communal: bool
    melee_opening: object | None = field(default=None, init=False, repr=False, compare=False)

    @classmethod
    def prepare(
        cls, card_db: CardDatabase, decks: Mapping[str, DeckDefinition],
        seats: tuple[Seat, ...], *, seed: int, die: tuple[str, ...],
        decision: FirstChoice | None = None, communal_deck: tuple[Card, ...] = (),
        operations: tuple[OpponentShuffle, ...] = (),
        library_operations: tuple[OpponentShuffle, ...] = (),
        multiplayer=None, semantics=None,
    ) -> PlanechasePreparation:
        return _prepare_planechase(
            cls, card_db, decks, seats, seed=seed, die=die, decision=decision,
            communal_deck=communal_deck, operations=operations,
            library_operations=library_operations, multiplayer=multiplayer, semantics=semantics,
        )

    @classmethod
    @_capability_validation_snapshot()
    def open_engine(cls, card_db, decks, seats, *, printed=None, **options):
        """Keep the concealed setup out of game state until opening decisions finish."""
        return _open_planechase_engine(
            cls, card_db, decks, seats, printed=printed,
            compile_rules=_compile_session_rules,
            load_capabilities=load_default_capability_registry,
            **options,
        )

    def finish_opening(self, *, printed=None):
        return _finish_planechase_opening(self, printed=printed)


@dataclass(frozen=True, slots=True)
class ArchenemyCommanderPreparation:
    """Private supplement and registered game sharing one seating and life policy."""

    plan: VariantSetup = field(repr=False)
    commander: GameState = field(repr=False)

    @classmethod
    def prepare(
        cls, card_db: CardDatabase, decks: Mapping[str, DeckDefinition],
        seats: tuple[Seat, ...], *, archenemy: str | None, seed: int,
        operations: tuple[OpponentShuffle, ...] = (),
        profile: Profile = Profile.ARCHENEMY_COMMANDER, semantics=None,
    ) -> ArchenemyCommanderPreparation:
        return _prepare_archenemy(
            cls, card_db, decks, seats, archenemy=archenemy, seed=seed,
            operations=operations, profile=profile, semantics=semantics,
        )

    @classmethod
    @_capability_validation_snapshot()
    def open_engine(cls, card_db, decks, seats, *, catalog, **options):
        """Trusted private opening only. A scheme game has no session record codec."""
        return _open_archenemy_engine(
            cls, card_db, decks, seats, catalog=catalog,
            compile_rules=_compile_session_rules,
            load_capabilities=load_default_capability_registry,
            **options,
        )


def _compile_session_rules(
    card_db: CardDatabase,
    deck_names: tuple[tuple[str, ...], ...],
    capabilities: CapabilityRegistry,
    review_profile: str,
    semantics_path: str | Path | None = None,
) -> SemanticRegistry:
    semantics = SemanticRegistry(semantics_path)
    # Share native catalog rows and binding inventories only within this compilation.
    with pinned_catalog_reads(card_db), deck_component_binding_snapshot(), deck_requirement_snapshot():
        deck_records = [card_db.lookup(name) for names in deck_names for name in names]
        register_generated_programs(
            card_db,
            semantics,
            deck_records,
            trust_level="provisional",
            capability_registry=capabilities,
            capability_profile=review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
    return semantics


@dataclass(frozen=True, slots=True)
class PreparedDeckRules:
    """The registered programs and verified groups produced by one deck check."""

    card_db: CardDatabase
    database_hash: str
    deck_names: tuple[str, ...]
    review_profile: str
    capability_fingerprints: tuple[str, str | None]
    pack_fingerprints: tuple[tuple[str, str], ...]
    oracle_programs: Mapping[str, PreparedOraclePrograms]

    def matches_runtime_inputs(
        self, card_db: CardDatabase, database_hash: str, review_profile: str,
        capability_fingerprints: tuple[str, str | None], pack_fingerprints: tuple[tuple[str, str], ...],
    ) -> bool:
        return (
            self.card_db is card_db and self.database_hash == database_hash
            and self.review_profile == review_profile and self.capability_fingerprints == capability_fingerprints
            and self.pack_fingerprints == pack_fingerprints
        )

    @classmethod
    def from_preflight(
        cls, card_db: CardDatabase, deck: DeckDefinition, registry: SemanticRegistry,
        report: Mapping[str, Any], checked_card_programs: Mapping[str, Any],
    ) -> "PreparedDeckRules | None":
        names = _deck_rule_names(deck)
        rows = report.get("cards", ())
        capability_fingerprint = report.get("capability_registry_fingerprint")
        if len(rows) != len(names) or not capability_fingerprint or report.get("card_data_metadata") != card_db.metadata():
            return None
        oracle_ids = dict.fromkeys(row["oracle_id"] for row in rows)
        from .meld_model import related_meld_records
        from .rules.named_card_copy import NAMES as NAMED_COPY_IDS, is_closed_named_copy_program

        related = related_meld_records(card_db, (card_db.by_oracle_id(oid) for oid in oracle_ids))
        meld_programs = {
            oid: registry.card_program_for_oracle(oid)
            for oid in dict.fromkeys(record.oracle_id for record in related)
            if oid not in oracle_ids
        }
        oracle_ids.update(dict.fromkeys(meld_programs))
        named_programs = {}
        if any(is_closed_named_copy_program(program) for oid in oracle_ids
               for program in registry.programs_for_oracle(oid)):
            named_programs = {oid: registry.card_program_for_oracle(oid) for oid in NAMED_COPY_IDS.values()}
            if any(program is None for program in named_programs.values()):
                return None
            oracle_ids.update(dict.fromkeys(named_programs))
        related_programs = meld_programs | named_programs
        return cls(
            card_db, database_fingerprint(card_db)["metadata_hash"], names, report["capability_profile"],
            (capability_fingerprint, report.get("capability_evidence_fingerprint")),
            tuple((pack["path"], pack["hash"]) for pack in registry.loaded_packs),
            {
                oracle_id: PreparedOraclePrograms(
                    tuple(registry.programs_for_oracle(oracle_id)),
                    checked_card_programs.get(oracle_id, related_programs.get(oracle_id)),
                )
                for oracle_id in oracle_ids
            },
        )


@dataclass(slots=True)
class CommanderSession:
    """Untrusted client facade over the authoritative rules engine.

    A single conversation may route all principals sequentially. For strict
    hidden information, run one session client per pilot context against the
    same server-side engine; the command and projection formats are identical.
    """

    card_db: CardDatabase
    engine: CommanderEngine
    projector: StateProjector
    cursors: dict[str, ProjectionCursor] = field(default_factory=dict)
    initial_checkpoint: dict[str, Any] = field(default_factory=dict)
    commands: list[dict[str, Any]] = field(default_factory=list)
    decisions: list[dict[str, Any]] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now)
    replay_mode: str = "command_replay"
    plans: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    pilot_profiles: dict[str, dict[str, Any]] = field(default_factory=dict)
    deck_provenance: dict[str, dict[str, Any]] = field(default_factory=dict)
    profile_validation: dict[str, dict[str, Any]] = field(default_factory=dict)
    arena_metadata: dict[str, Any] = field(default_factory=dict)
    record_status: str = "created"
    pause_reason: dict[str, Any] | None = None
    _draft_registration: DraftRegistration | None = field(default=None, init=False, repr=False, compare=False)
    _draft_manifest: tuple = field(default=(), init=False, repr=False, compare=False)
    _draft_checkpoint: bytes | None = field(default=None, init=False, repr=False, compare=False)
    _draft_note_sources: tuple = field(default=(), init=False, repr=False, compare=False)
    draft_notes: tuple = field(default=(), init=False, repr=False, compare=False)
    match_setup: MatchSetup | None = field(default=None, init=False, repr=False, compare=False)
    _decision_journal_writer: VerifiedJournalWriter = field(
        default_factory=VerifiedJournalWriter, init=False, repr=False, compare=False,
    )
    _command_journal_writer: VerifiedJournalWriter = field(
        default_factory=VerifiedJournalWriter, init=False, repr=False, compare=False,
    )
    _event_journal_writer: VerifiedJournalWriter = field(
        default_factory=VerifiedJournalWriter, init=False, repr=False, compare=False,
    )
    _opportunity_journal_writer: VerifiedJournalWriter = field(
        default_factory=VerifiedJournalWriter, init=False, repr=False, compare=False,
    )
    _record_telemetry: RecordTelemetry = field(default_factory=RecordTelemetry, init=False, repr=False, compare=False)
    _checkpoint_encoding: CheckpointEncoding = field(
        default_factory=CheckpointEncoding, init=False, repr=False, compare=False,
    )
    _prior_manifest_snapshot: _PriorManifestSnapshot = field(
        default_factory=_PriorManifestSnapshot, init=False, repr=False, compare=False,
    )
    _record_semantic_provenance: tuple[bytes, tuple[str, dict[str, dict[str, Any]]]] | None = field(
        default=None, init=False, repr=False,
    )
    _verified_runtime_trust: dict[str, Any] | None = field(default=None, init=False, repr=False)

    _subgame_active: bool = field(default=False, init=False, repr=False)

    # Ephemeral trusted-host channel. Never serialize into decisions, packets or replay.
    _consultations: dict[str, list[tuple[str, str]]] = field(
        default_factory=dict, init=False, repr=False, compare=False,
    )

    def consult(self, principal: str, teammate: str, message: str) -> None:
        """Route a private note even when another pilot holds the opening decision."""
        from .team import TeamLedger

        self._require_live_parent()
        if (type(principal) is not str or type(teammate) is not str
                or type(message) is not str or not message.strip() or len(message) > 1024):
            raise GameRuleError("Invalid consultation")
        sender = StateProjector.seat_for(principal)
        if not TeamLedger.read(self.state).may_review_hand(self.state, sender, teammate):
            raise GameRuleError("Expected a live teammate")
        inbox = self._consultations.setdefault(teammate, [])
        if len(inbox) >= 64:
            raise GameRuleError("Consultation inbox full")
        inbox.append((sender, message))

    def take_consultations(self, principal: str) -> tuple[tuple[str, str], ...]:
        from .team import TeamLedger

        self._require_live_parent()
        recipient = StateProjector.seat_for(principal) if type(principal) is str else None
        if recipient not in self.state.players:
            raise GameRuleError("Expected a pilot")
        ledger = TeamLedger.read(self.state)
        return tuple((sender, message) for sender, message in self._consultations.pop(recipient, ())
                     if ledger.may_review_hand(self.state, recipient, sender))

    _clash_active: bool = field(default=False, init=False, repr=False)

    def _resolve_private_library(self, instruction, frame, *, resolved_opponent=None,
                                 show=None, request=None, replay=None, finish):
        from .semantic_choices.scry import resolve_private_library
        return resolve_private_library(self, instruction, frame, resolved_opponent=resolved_opponent,
                                       show=show, request=request, replay=replay, finish=finish)

    def _resolve_private_clash(self, instruction, actor, *, request=None, finish, replay=None):
        """Trusted isolated resolution. Keep every suspension inside one rollback scope.

        request returns (authenticated principal, answer) for this invocation only.
        finish consumes the verified outcome, including any winner-dependent effect.
        """
        from .semantic_choices.clash import resolve_private_clash
        return resolve_private_clash(self, instruction, actor, request=request, finish=finish, replay=replay)

    def _require_live_parent(self):
        if self._subgame_active or self._clash_active:
            raise GameRuleError("The main game is suspended")

    def draft_color_for(self, object_id: str) -> str | None:
        self._require_live_parent()
        from .designated_construction import registered_color
        if self._draft_manifest and self._draft_manifest != self.state._registered_reveals:
            raise ValueError("Changed live commander registration")
        return registered_color(self.state, self.card_db, object_id)

    def _resolve_subgame(self, setup: VariantSetup, *, stack_id: str, seed: int,
                         finish, release, play=None, drive=None, bindings=None):
        """Synchronous trusted resolution only. No new client action or card admission."""
        from .game_frame import GameFrame, Position
        from .permissions import CapabilityManager

        self._require_live_parent()
        # Legacy frame drivers also cover variants without a playable host.
        # An engine driver may issue commands, never supply its own final snapshot.
        if ((drive is None) == (play is None) or not callable(drive if play is None else play)
                or (drive is None and bindings is not None)):
            raise GameRuleError("Expected one subgame driver")
        frame = GameFrame.begin(Position(self.state, setup), stack_id=stack_id,
                                revision=self.state.revision, seed=seed)
        before = authoritative_state_hash(self.state)
        self._subgame_active = True
        try:
            with self.engine.transaction():
                if drive is None:
                    end = play(frame)
                else:
                    end = frame.drive(self.card_db, self.engine.semantics, drive, bindings=bindings)
                if not isinstance(end, Position) or authoritative_state_hash(self.state) != before:
                    raise GameRuleError("Invalid subgame continuation")
                result = frame.current().resume(end, revision=end.state.revision, finish=finish, release=release)
                if authoritative_state_hash(self.state) != before:
                    raise GameRuleError("Suspended parent changed during resolution")
                permissions = CapabilityManager(result.state)
                self.engine.state = result.state
                self.engine.permissions = permissions
            return result.setup
        finally:
            self.projector.state = self.engine.state
            self._subgame_active = False

    def __post_init__(self) -> None:
        self.projector.activity_decisions = lambda: self.decisions

    @staticmethod
    @_capability_validation_snapshot()
    def prepare_rules(
        card_db: CardDatabase, decks: Mapping[str, DeckDefinition], *, review_profile: str,
        submitted_decks: tuple[PreparedDeckRules, ...] | None = None,
    ) -> PreparedSessionRules:
        capabilities = load_default_capability_registry()
        database_hash = database_fingerprint(card_db)["metadata_hash"]
        deck_names = _deck_program_names(decks)
        semantics = (
            _assemble_submitted_deck_rules(
                card_db, database_hash, deck_names, capabilities, review_profile, submitted_decks,
            )
            if submitted_decks is not None else None
        )
        if semantics is None:
            semantics = _compile_session_rules(card_db, deck_names, capabilities, review_profile)
        semantics.card_programs()
        from .continuous_native import prepare_native_layer_vocabulary

        prepare_native_layer_vocabulary()
        return PreparedSessionRules(
            card_db,
            database_hash,
            deck_names,
            review_profile,
            (capabilities.fingerprint, capabilities.evidence_fingerprint),
            tuple((pack["path"], pack["hash"]) for pack in semantics.loaded_packs),
            semantics,
        )

    @classmethod
    @_capability_validation_snapshot()
    def create(
        cls,
        card_db: CardDatabase,
        decks: Mapping[str, DeckDefinition],
        *,
        first_player: str | None = None,
        decision: FirstChoice | None = None,
        operations: tuple[OpponentShuffle, ...] = (),
        player_names: Mapping[str, str] | None = None,
        seed: int | None = None,
        config: GameConfig | None = None,
        semantics_path: str | Path | None = None,
        prepared_rules: PreparedSessionRules | None = None,
    ) -> "CommanderSession":
        game_config = config or GameConfig(seed=seed)
        validate_commander_configuration(game_config, decks)
        if seed is not None:
            game_config.seed = seed
        capabilities = load_default_capability_registry()
        semantics = (
            prepared_rules._copy_for(card_db, decks, capabilities, game_config.review_profile)
            if prepared_rules is not None and semantics_path is None else None
        )
        if semantics is None:
            semantics = _compile_session_rules(
                card_db, _deck_program_names(decks), capabilities, game_config.review_profile, semantics_path,
            )
        engine = CommanderEngine.create(
            card_db,
            decks,
            first_player=first_player, decision=decision, operations=operations,
            player_names=player_names,
            config=game_config,
            semantics=semantics,
        )
        return cls._from_opening(card_db, decks, engine)

    @classmethod
    @_capability_validation_snapshot()
    def create_private_commander_draft(cls, card_db: CardDatabase, draft, builds, *, sealed_rounds=None,
                                       programs=(), color_checkpoint=None) -> CommanderSession:
        """Open sealed multiplayer review. Keep draft history out of the game journal."""
        from .draft import CommanderBuild, DraftSession

        if (type(draft) is not DraftSession or type(builds) is not tuple
                or len(builds) != len(draft.seats)
                or any(type(build) is not CommanderBuild or type(build.deck) is not DeckDefinition
                       or build.actor != seat for seat, build in zip(draft.seats, builds, strict=True))):
            raise ValueError("Expected seat-ordered Commander Draft builds")
        if sealed_rounds is None and (programs != () or draft.instructions
                                      or any(b.additions or b.preview_declarations or b.deck.color_declaration for b in builds)):
            raise ValueError("Expected sealed manifest for draft programs")
        builds = copy.deepcopy(builds)
        decks = {build.actor: build.deck for build in builds}
        with card_db.pinned_reads():
            semantics = _compile_session_rules(
                card_db, _deck_program_names(decks), load_default_capability_registry(),
                GameConfig().review_profile,
            )
            state = draft.start_commander_review(
                card_db, builds, registry=semantics, sealed_rounds=sealed_rounds,
                programs=programs, color_checkpoint=color_checkpoint,
            )
            engine = CommanderEngine._open_initialized_game(card_db, state, semantics, "Commander Draft")
        session = cls._from_opening(card_db, decks, engine)
        session._draft_manifest = state._registered_reveals
        session._draft_checkpoint = color_checkpoint
        return session

    def _check_draft_manifest(self):
        from .designated_construction import registered_reveals

        if self._draft_manifest != self.state._registered_reveals:
            raise ValueError("Changed live commander registration")
        for reveal in registered_reveals(self.state):
            self.draft_color_for(reveal.object_id)

    def private_commander_progress(self) -> bytes:
        """Trusted organizer only. Retain a separate digest of this private command prefix."""
        import json

        self._require_live_parent()
        self._check_draft_manifest()
        if not self._draft_manifest:
            raise ValueError("Expected sealed commander color registration")
        return json.dumps([
            "private-commander-progress-v1", self.private_draft_checkpoint().hex(),
            self.commands, authoritative_state_hash(self.state), self.initial_checkpoint,
            ENGINE_VERSION, semantics_fingerprint(self.engine.semantics),
        ], separators=(",", ":"), allow_nan=False).encode()

    @classmethod
    @_capability_validation_snapshot()
    def resume_private_commander_draft(cls, card_db, draft, builds, *, sealed_rounds,
                                       progress, expected_sha256, programs=()):
        """Recreate trusted opening and verify every transition before publishing a session."""
        from hashlib import sha256
        import json
        from .record import _apply_replay_commands

        if (type(progress) is not bytes or type(expected_sha256) is not str
                or sha256(progress).hexdigest() != expected_sha256):
            raise ValueError("Changed private commander progress")
        version, checkpoint, commands, final, opening, runtime, registry = json.loads(progress)
        if (version != "private-commander-progress-v1" or type(checkpoint) is not str
                or type(commands) is not list or type(final) is not str
                or any(type(row) is not dict or type(row.get("sequence")) is not int
                       or row["sequence"] != i for i, row in enumerate(commands, 1))):
            raise ValueError("Malformed private commander progress")
        with card_db.pinned_reads():
            session = cls.create_private_commander_draft(
                card_db, draft, builds, sealed_rounds=sealed_rounds, programs=programs,
                color_checkpoint=bytes.fromhex(checkpoint),
            )
            semantics = session.engine.semantics
            if (runtime != ENGINE_VERSION or registry != semantics_fingerprint(semantics)
                    or type(opening) is not dict or type(opening.get("state")) is not dict
                    or opening.get("state_hash") != authoritative_state_hash(opening["state"])):
                raise ValueError("Changed private opening or rules")
            # UUIDs are intentionally random. Restore only the digest-pinned opening,
            # then bind fresh sealed declarations to those physical objects.
            restored = GameState.from_dict(copy.deepcopy(opening["state"]))
            def roster(state):
                return sorted((c.owner, c.ref, c.oracle_id, c.printed_name, c.zone,
                               c.commander_designation_id) for c in state.cards.values())
            if (restored.config != session.state.config or restored.turn_order != session.state.turn_order
                    or roster(restored) != roster(session.state)):
                raise ValueError("Changed private starting roster")
            from .commander import _install_draft_colors, _opening_colors

            reviews = tuple(r.review for r in session.state._draft_colors)
            _install_draft_colors(restored, _opening_colors(card_db, restored.cards, reviews))
            session._draft_manifest = restored._registered_reveals
            session.engine = CommanderEngine(card_db, restored, semantics)
            session.engine.permissions.reissue_pending()
            session.projector = _state_projector(card_db, session.engine)
            session.initial_checkpoint = opening
            session._check_draft_manifest()
            _, actual = _apply_replay_commands(
                session.engine, commands, session.engine.semantics, verify=True,
                capability_profile=session.state.config.review_profile, require_runtime_provenance=True,
                after_verified_command=lambda _: session._check_draft_manifest(),
            )
            session.commands = commands
            if final != actual or progress != session.private_commander_progress():
                raise ValueError("Divergent private commander progress")
            session.projector.state = session.state
            if commands:
                session.record_status = "complete" if session.state.game_over else "in_progress"
            return session

    def private_draft_checkpoint(self) -> bytes:
        """Replay initial registration alongside trusted inputs. Never a game save."""
        if self._draft_checkpoint is None:
            raise ValueError("No sealed draft registration")
        return self._draft_checkpoint

    def draft_note_for(self, object_id: str):
        """Trusted lookup. Never expose hand or library associations in packets."""
        if self._draft_registration is None:
            return None
        card = self.state.cards[object_id]
        if card.object_id != object_id:
            raise ValueError("Changed draft object")
        uid = self._draft_registration.source(self.match_setup, card)
        for key, note in self._draft_registration.notes:
            if key == uid:
                return note
        return None

    @classmethod
    def create_private_conspiracy_draft(cls, card_db, draft, builds, *, sealed_rounds=None, programs=(),
                                        checkpoint=None):
        """Translate final physical piles into ordinary private match registrations."""
        groups, placements, registration, checkpoint, plan = _prepare_conspiracy_draft_inputs(
            card_db, draft, builds, sealed_rounds=sealed_rounds, programs=programs, checkpoint=checkpoint,
        )
        session = cls.create_private_match(
            card_db, groups, config=GameConfig(format_name="ordinary", seed=draft.seed,
                                              starting_life=20, opening_hand_size=7),
            conspiracy_draft=placements,
            # The resolved plan already applies visible Power Play sources.
            first_player=plan.setup.first,
        )
        # Public notes only. Physical pick provenance stays with the organizer.
        session._draft_registration = registration
        session._draft_checkpoint = checkpoint
        session._draft_note_sources = plan.note_sources
        session.draft_notes = plan.notes
        return session

    @classmethod
    @_capability_validation_snapshot()
    def create_private_brawl(cls, card_db, decks, *, config: GameConfig,
                             decision=None, operations=(), review_events: list[SetupEvent] | None = None):
        """Private designated decks retain commander boards through construction."""
        config, decks = copy.deepcopy((config, decks))
        if (config.format_name != "brawl" or config.multiplayer is not None
                or config.semantic_policy != "arbitrate_or_pause" or config.profile != "auto"
                or config.review_profile != "commander_review"):
            raise ValueError("Expected private Brawl review")
        with pinned_catalog_reads(card_db):
            return cls._open_private_review(card_db, decks, config, review_events,
                                            decision=decision, operations=operations)

    @classmethod
    def create_private_archenemy(
        cls, card_db, decks, seats, *, catalog, archenemy: str | None, seed: int,
        profile: Profile = Profile.ARCHENEMY_COMMANDER, operations: tuple[OpponentShuffle, ...] = (),
    ) -> CommanderSession:
        """Retain the sealed private engine through mulligans and subsequent decisions."""
        engine = ArchenemyCommanderPreparation.open_engine(
            card_db, decks, seats, catalog=catalog, archenemy=archenemy,
            seed=seed, profile=profile, operations=operations,
        )
        return cls._from_opening(card_db, decks, engine)

    @classmethod
    @_capability_validation_snapshot()
    def create_private_match(
        cls, card_db: CardDatabase, groups, *, config: GameConfig,
        previous: CommanderSession | None = None, tournament=None,
        decision: FirstChoice | None = None, operations: tuple[OpponentShuffle, ...] = (),
        vanguard_cards=None, review_events: list[SetupEvent] | None = None,
        limited_sheets: Mapping[str, LimitedSheets] | None = None,
        conspiracy_draft: Mapping[str, tuple[int, ...]] | None = None,
        companions: Mapping[str, int] | None = None,
        first_player: str | None = None,
    ) -> CommanderSession:
        """Organizer-only match setup. Pool registrations stay outside projected state."""
        from .team import TeamLedger

        config = copy.deepcopy(config)
        if (config.format_name not in {"ordinary", "two_headed_giant", "vanguard"}
                or config.semantic_policy != "arbitrate_or_pause" or config.profile != "auto"
                or config.review_profile != "commander_review"):
            raise ValueError("Expected a private ordinary, Vanguard or Giant match")
        if (config.format_name == "vanguard") != (vanguard_cards is not None):
            raise ValueError("Only Vanguard requires registered vanguard cards")
        if previous is not None and (
            not isinstance(previous, cls) or previous.card_db is not card_db
            or previous.match_setup is None or previous.state.game_over is not True
            or previous.state.config.multiplayer != config.multiplayer
            or previous.state.config.format_name != config.format_name
        ):
            raise ValueError("Expected a completed private match game")
        with pinned_catalog_reads(card_db):
            setup = DeckLoader(card_db).prepare_match(
                groups, previous=None if previous is None else previous.match_setup,
                tournament=tournament,
            )
            if limited_sheets is not None and setup.profile == "constructed":
                raise ValueError("Opened sheets require Limited play")
            if (setup.profile == "conspiracy") != (conspiracy_draft is not None):
                raise ValueError("Expected placements exactly for Conspiracy pools")
            if config.format_name != "ordinary" and (conspiracy_draft is not None or companions is not None):
                raise ValueError("Expected ordinary private review for sideboard choices")
            if previous is not None and previous._draft_registration is not None:
                if (type(config.starting_life) is not int or config.starting_life != 20
                        or type(config.opening_hand_size) is not int or config.opening_hand_size != 7):
                    raise ValueError("Conspiracy Draft requires 20 life and seven opening cards")
                # Re-evaluate visible start effects after each sideboard change.
                placement = previous._draft_registration.rematch(setup, conspiracy_draft, config.seed)
                from .variant_setup import power_play_controller
                from .commander import _match_start

                forced = power_play_controller(placement.command)
                if forced is not None:
                    roster = tuple(group[0] for group in setup.roster)
                    chosen = _match_start(roster, config, first_player, decision)
                    if chosen is not None and chosen not in roster:
                        raise ValueError("Unknown starting player")
                    first_player, decision = forced, None
            decks = setup.decks if companions is None else setup.review_decks(companions)
            ledger = TeamLedger.from_config(config, decks)
            spec = config.multiplayer
            if spec is not None:
                from .rules.variant_spec import VariantSpec

                if (type(spec) is not VariantSpec or config.format_name != "ordinary"
                        or setup.profile != "team" or setup.roster != spec.groups):
                    raise ValueError("Limited pools must match confirmed team seating")
                # Pool order indexes ownership. Physical seating may interleave teams.
                decks = {seat: decks[seat] for seat in spec.seats}
            elif ledger.pairs:
                if (setup.profile != "giant"
                        or tuple(sorted(tuple(sorted(group)) for group in setup.roster)) != tuple(sorted(tuple(sorted(group)) for group in ledger.pairs))):
                    raise ValueError("Giant pools must match seated teams")
            elif setup.profile not in {"limited", "constructed", "conspiracy"}:
                raise ValueError("Expected individual pools for ordinary play")
            session = cls._open_private_review(
                card_db, decks, config, review_events, setup=setup, decision=decision, first_player=first_player,
                operations=operations, limited_sheets=limited_sheets,
                vanguard_cards=vanguard_cards, conspiracy_draft=copy.deepcopy(conspiracy_draft),
            )
            if previous is not None:
                session._draft_registration = previous._draft_registration
                session._draft_checkpoint = previous._draft_checkpoint
                if session._draft_registration is not None:
                    notes = session._draft_registration.notes
                    session._draft_note_sources = tuple(uid for uid, _ in notes)
                    session.draft_notes = tuple(note for _, note in notes)
            return session

    @classmethod
    def _open_private_review(cls, card_db, decks, config, review_events, *, setup=None, **options):
        if review_events is not None and type(review_events) is not list:
            raise ValueError("Expected a private event sink")
        pending = []
        semantics = _compile_session_rules(
            card_db, _deck_program_names(decks), load_default_capability_registry(), config.review_profile,
        )
        state = initial_review_state(
            card_db, decks, config=config, semantics=semantics, review_events=pending, **options,
        )
        engine = CommanderEngine._open_initialized_game(card_db, state, semantics, config.format_name)
        session = cls._from_opening(card_db, decks, engine)
        session.match_setup = setup
        if review_events is not None:
            review_events.extend(pending)
        return session

    @classmethod
    def _from_opening(cls, card_db, decks, engine) -> CommanderSession:
        profile_cache = DeckProfileCache()
        pilot_profiles: dict[str, dict[str, Any]] = {}
        validations: dict[str, dict[str, Any]] = {}
        provenance: dict[str, dict[str, Any]] = {}
        for seat, deck in decks.items():
            principal = f"pilot:{seat}"
            result = profile_cache.load_validated(deck)
            validation = {
                "status": result.status,
                "profile_fingerprint_match": (
                    result.profile_fingerprint_match
                ),
                "deck_list_fingerprint": deck_list_fingerprint(deck),
                "deck_source_fingerprint": deck_source_fingerprint(deck),
                "warning": result.warning,
            }
            validations[principal] = validation
            if result.profile is not None:
                pilot_profiles[principal] = {
                    **result.profile.to_dict(),
                    "validation": validation,
                }
            provenance[seat] = {
                "source": deck.source,
                "metadata": copy.deepcopy(deck.metadata),
                "deck_list_fingerprint": deck_list_fingerprint(deck),
                "deck_source_fingerprint": deck_source_fingerprint(deck),
            }
        return cls(
            card_db=card_db,
            engine=engine,
            projector=_state_projector(card_db, engine),
            initial_checkpoint=checkpoint_envelope(engine.state),
            pilot_profiles=pilot_profiles,
            deck_provenance=provenance,
            profile_validation=validations,
        )

    @classmethod
    def from_sources(
        cls,
        card_db: CardDatabase,
        sources: Mapping[str, str | Path],
        *,
        commanders: Mapping[str, str] | None = None,
        decision: FirstChoice | None = None,
        operations: tuple[OpponentShuffle, ...] = (),
        first_player: str | None = None,
        player_names: Mapping[str, str] | None = None,
        seed: int | None = None,
        cache_dir: str | Path | None = None,
        force_refresh: bool = False,
        semantics_path: str | Path | None = None,
        config: GameConfig | None = None,
    ) -> "CommanderSession":
        loader = DeckLoader(card_db, cache_dir=cache_dir)
        decks: dict[str, DeckDefinition] = {}
        for seat, source in sources.items():
            decks[seat] = loader.load(
                source,
                commander=(commanders or {}).get(seat),
                force_refresh=force_refresh,
            )
            issues = loader.validate_commander_deck(decks[seat])
            if issues:
                raise ValueError(f"{seat} deck validation failed: {'; '.join(issues)}")
        session = cls.create(
            card_db,
            decks,
            first_player=first_player, decision=decision, operations=operations,
            player_names=player_names,
            seed=seed,
            config=config,
            semantics_path=semantics_path,
        )
        return session

    @property
    def state(self):
        return self.engine.state

    def _cursor(self, principal: str) -> ProjectionCursor:
        return self.cursors.setdefault(principal, ProjectionCursor())

    def pending_principals(self) -> list[str]:
        self._require_live_parent()
        return list(dict.fromkeys(capability.principal for capability in self.engine.permissions.pending_capabilities()))

    def packet(
        self,
        principal: str,
        *,
        full: bool = False,
        cursor_key: str | None = None,
        observation_epoch: object | None = None,
    ) -> dict[str, Any]:
        # Rebind after a loaded/rolled-back engine state.
        self._require_live_parent()
        if self._draft_manifest:
            self._check_draft_manifest()
        self.projector.state = self.engine.state
        with characteristic_read_frame(self.engine):
            packet = self.projector.packet(
                principal,
                self._cursor(cursor_key or principal),
                force_full=full,
                observation_epoch=observation_epoch,
            )

        # The supplement is outside GameState and therefore outside its delta cache.
        # Only publish the public projection, even for a pilot or arbiter.
        from .schemes import SchemeEngine
        from .designated_construction import registered_reveals
        reveals = registered_reveals(self.engine.state) if isinstance(self.engine.state, GameState) else ()
        if type(reveals) is tuple and reveals:
            packet = {**packet, "commander_colors": [
                {"seat": r.review.seat, "ref": r.review.ref, "color": self.draft_color_for(r.object_id)}
                for r in reveals
            ]}
        if self._draft_registration is not None and self._draft_registration.notes:
            packet = {**packet, "draft_notes": tuple(note for _, note in self._draft_registration.notes)}
        if isinstance(self.engine, SchemeEngine):
            return {**packet, "schemes": self.engine.scheme_view()}
        return packet

    def drop_projection_cursor(self, cursor_key: str) -> None:
        self._require_live_parent()
        if cursor_key != "arbiter" and not cursor_key.startswith("pilot:"):
            self.cursors.pop(cursor_key, None)

    def next_task(self, *, full: bool = False) -> dict[str, Any] | None:
        return _drive_next_task(self, full=full)

    def _resolve_future_choices(
        self,
        principal: str,
        planned: dict[str, Any],
        future_choices: Mapping[str, Any],
    ) -> None:
        _resolve_future_choices_impl(
            self.state, self.engine.permissions, principal, planned, future_choices,
        )

    def _install_plan(
        self,
        principal: str,
        plan: Any,
        *,
        current_action_id: str | None,
    ) -> None:
        _install_plan_impl(
            self.plans, principal, plan, current_action_id=current_action_id,
        )

    def _ordered_plan_continuation_allowed(
        self,
        principal: str,
        *,
        before_kind: str | None,
        new_events: Sequence[Any],
    ) -> bool:
        """Allow only the predeclared choice/resolution inside a fetch plan."""
        return _ordered_plan_continuation_allowed_impl(
            self.plans,
            self.state,
            self.pending_principals(),
            principal,
            before_kind=before_kind,
            new_events=new_events,
        )

    @staticmethod
    def expand_action(response: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
        return _expand_action(response)

    def _expand_action_id(
        self,
        principal: str,
        response: Mapping[str, Any],
    ) -> tuple[str, dict[str, Any], dict[str, Any]]:
        return _expand_action_id_impl(self.state, self.engine.permissions, principal, response)

    def _reject_concealed_exile_source(
        self, actor: str, action: str, payload: Mapping[str, Any],
    ) -> None:
        if action not in {"cast", "play_land", "activate"}:
            return
        raw_zones = payload.get("from")
        if action == "play_land":
            zones = {str(raw_zones or "hand")}
        elif raw_zones is None:
            zones = (
                {"battlefield", "hand", "graveyard", "exile"}
                if action == "activate"
                else {"hand", "command"}
            )
        elif isinstance(raw_zones, str):
            zones = {raw_zones}
        elif isinstance(raw_zones, Sequence) and not isinstance(raw_zones, (bytes, bytearray)):
            zones = {str(zone) for zone in raw_zones}
        else:
            return
        if "exile" not in zones:
            return
        field = "source" if action == "activate" else "card"
        reference = str(payload.get(field) or payload.get("id") or "")
        normalized = reference.casefold().strip()
        concealed = concealed_face_down_exile_cards(self.state, actor)
        if not any(
            reference == card.object_id
            or normalized in {card.ref.casefold(), card.printed_name.casefold()}
            or normalized == self.engine.display_name(card.object_id).casefold()
            for card in concealed
        ):
            return
        try:
            source = self.engine._resolve_object(actor, reference, zones=zones)
        except GameRuleError:
            source = None
        if source is None or any(source is card for card in concealed):
            raise ValueError(f"Could not find {reference!r} for {actor} in requested zones")

    @staticmethod
    def _legal_alternatives(capability: Any, context: Mapping[str, Any]) -> list[dict[str, Any]]:
        return _legal_alternatives_impl(capability, context)

    def _prior_rejected_attempts(self, decision_id: str | None, principal: str) -> int:
        return _prior_rejected_attempts(self.decisions, self._record_telemetry, decision_id, principal)

    def _record_expansion_rejection(
        self,
        principal: str,
        capability: Any,
        response: Mapping[str, Any],
        rejection: str,
    ) -> ActionResult:
        decision = self.state.pending_decision
        actor = capability.actor or principal
        actor_context = copy_record_decision_context(
            decision_context_for_capability(decision, capability) if decision else {}
        )
        self.decisions.append(
            _build_rejected_expansion_row(
                sequence=len(self.decisions) + 1,
                state=self.state,
                decision=decision,
                capability=capability,
                principal=principal,
                actor=actor,
                actor_context=actor_context,
                response=response,
                retry_count=self._prior_rejected_attempts(decision.decision_id if decision else None, principal),
                rejection=rejection,
                current_hash=_current_state_hash(self.state),
                cursor=self.cursors.get(principal),
            )
        )
        return ActionResult(False, rejection, [], state_changed=False)

    def _prepare_action(
        self,
        principal: str,
        response: Mapping[str, Any],
        *,
        independent: bool,
        capability: Any,
    ) -> tuple[str, dict[str, Any], dict[str, Any]]:
        if independent:
            payload = dict(response)
            payload.pop("action")
            return "concede_self", payload, {}
        action, payload, audit = self._expand_action_id(principal, response)
        if principal not in {"analyst", "admin"}:
            self._reject_concealed_exile_source(capability.actor or principal, action, payload)
        return action, payload, audit

    def _submit_action(
        self,
        principal: str,
        capability: Any,
        decision: Any,
        action: str,
        payload: dict[str, Any],
        before_stack_items: Any,
        *,
        independent: bool,
        priority_window_holds: Mapping[str, PriorityWindowHolds] | None,
        shortcut_priority: ShortcutPriorityScope | ObservedPriorityScope | WitnessedPassRound | WitnessedAnnouncementPass | None,
    ) -> tuple[ActionResult, Any, Any, dict[str, Any], ProjectionCursor | None]:
        if independent:
            result, resolution_inputs, capability = submit_self_concession(
                self.engine, principal, payload, before_stack_items,
            )
            return result, resolution_inputs, capability, {}, None
        actor_context = copy_record_decision_context(
            decision_context_for_capability(decision, capability) if decision else {}
        )
        result, resolution_inputs = submit_with_resolution_capture(
            self.engine,
            before_stack_items,
            token=capability.token,
            principal=principal,
            action=action,
            payload=payload,
            priority_window_holds=priority_window_holds,
            shortcut_priority=shortcut_priority,
        )
        return result, resolution_inputs, capability, actor_context, self.cursors.get(principal)

    def _update_lifecycle_after_action(self) -> None:
        if self.state.game_over:
            self.record_status = "complete"
            self.pause_reason = None
        elif self.engine._semantic_pause_annotation() is not None:
            # A trusted-only browser game must surface an unsupported
            # rules boundary as a lifecycle pause. Leaving the session
            # "active" with no pilot capability makes every client look
            # like it is endlessly passing priority.
            self.pause()
        else:
            self.record_status = "in_progress"
            self.pause_reason = None

    def _update_plan_after_action(
        self,
        principal: str,
        decision: Any,
        audit: Mapping[str, Any],
        before_stack_items: Any,
        new_events: Sequence[Any],
    ) -> None:
        expected_continuation = self._ordered_plan_continuation_allowed(
            principal,
            before_kind=decision.kind if decision else None,
            new_events=new_events,
        )
        if _should_stop_plan(
            self.state,
            self.pending_principals(),
            principal,
            before_stack_items=before_stack_items,
            new_events=new_events,
            expected_continuation=expected_continuation,
        ):
            self.plans.pop(principal, None)
        else:
            self._install_plan(
                principal,
                audit.get("plan"),
                current_action_id=audit.get("action_id"),
            )

    def act(
        self,
        principal: str,
        response: Mapping[str, Any],
        *,
        client_command_id: str | None = None,
        priority_window_holds: Mapping[str, PriorityWindowHolds] | None = None,
        shortcut_priority: ShortcutPriorityScope | ObservedPriorityScope | WitnessedPassRound | WitnessedAnnouncementPass | None = None,
        _adjacent_state_hash: str | None = None,
    ) -> ActionResult:
        if self._subgame_active or self._clash_active:
            return ActionResult(False, "The main game is suspended", [], state_changed=False)
        independent = response.get("action") == "concede_self"
        capability = self.engine.permissions.capability_for(principal)
        if independent:
            if (set(response) != {"action", "confirm_concede", "decision_id"}
                    or priority_window_holds is not None or shortcut_priority is not None):
                return ActionResult(False, "Invalid self-concession", [], state_changed=False)
        elif capability is None:
            return ActionResult(False, f"No pending capability for {principal}", [], state_changed=False)
        try:
            action, payload, audit = self._prepare_action(
                principal, response, independent=independent, capability=capability,
            )
        except ValueError as exc:
            return self._record_expansion_rejection(principal, capability, response, str(exc))
        decision = self.state.pending_decision
        turn, phase, step = self.state.turn_sequence, self.state.phase, self.state.step
        original_priority = self.state.priority_player
        before_event_sequence = self.state.event_sequence
        before_event_count = len(self.state.events)
        before_stack_items = capture_stack_resolution_inputs(self.state)
        before_hash = _current_state_hash(self.state) if _adjacent_state_hash is None else _adjacent_state_hash
        before_shuffles = _shuffle_counts(self.state)
        result, resolution_inputs, capability, actor_context, cursor = self._submit_action(
            principal, capability, decision, action, payload, before_stack_items,
            independent=independent,
            priority_window_holds=priority_window_holds,
            shortcut_priority=shortcut_priority,
        )
        if independent and not result.ok:
            self.projector.state = self.engine.state
            return result
        actor = capability.actor or principal
        after_hash = _current_state_hash(self.state)
        if not result.ok and not result.state_changed:
            # A rejected command must leave the same grant usable for retry
            # or pass. Do not record a clean rejection after a partial rollback.
            self.projector.state = self.engine.state
            _verify_rejected_rollback(
                self.engine, principal, capability,
                before_hash=before_hash, after_hash=after_hash, original_priority=original_priority,
            )
        after_shuffles = _shuffle_counts(self.state)
        new_events = self.state.events[before_event_count:]
        programs_used = resolved_semantic_execution_provenance_rows(
            self.engine, events=new_events, before_event_sequence=before_event_sequence,
            before_stack_items=resolution_inputs, capability_profile=self.state.config.review_profile,
        )
        card_programs_used = command_card_program_fingerprints(
            self.engine.semantics, (row["key"] for row in programs_used),
        )
        if not audit.get("automatic"):
            self.decisions.append(
                _build_decision_row(
                    sequence=len(self.decisions) + 1,
                    players=self.state.players,
                    decision=decision,
                    capability=capability,
                    principal=principal,
                    actor=actor,
                    action=action,
                    payload=payload,
                    actor_context=actor_context,
                    audit=audit,
                    retry_count=self._prior_rejected_attempts(decision.decision_id if decision else None, principal),
                    accepted=result.ok,
                    rejection=None if result.ok else result.summary,
                    before_hash=before_hash,
                    after_hash=after_hash,
                    turn=turn,
                    phase=phase,
                    step=step,
                    cursor=cursor,
                )
            )
        if result.ok:
            self._update_lifecycle_after_action()
            self.commands.append(
                _build_command_row(
                    sequence=len(self.commands) + 1,
                    client_command_id=client_command_id,
                    decision=decision,
                    principal=principal,
                    actor=actor,
                    audit=audit,
                    capability=capability,
                    action=action,
                    payload=payload,
                    priority_window_holds=priority_window_holds,
                    shortcut_priority=shortcut_priority,
                    before_hash=before_hash,
                    after_hash=after_hash,
                    before_shuffles=before_shuffles,
                    after_shuffles=after_shuffles,
                    semantics=self.engine.semantics,
                    programs_used=programs_used,
                    card_programs_used=card_programs_used,
                )
            )
            self._update_plan_after_action(principal, decision, audit, before_stack_items, new_events)
        self.projector.state = self.engine.state
        return result

    def rules(
        self,
        values: Sequence[str],
        *,
        include_rulings: bool = True,
        max_rulings_per_card: int = 6,
        format: str = "markdown",
    ) -> Any:
        self._require_live_parent()
        names: list[str] = []
        by_ref = {card.ref: card for card in self.state.cards.values()}
        for value in values:
            card = by_ref.get(value)
            names.append(card.printed_name if card else value)
        return self.card_db.rules_digest(
            names,
            include_rulings=include_rulings,
            max_rulings_per_card=max_rulings_per_card,
            format=format,
        )

    @_capability_validation_snapshot()
    def save(
        self,
        directory: str | Path,
        *,
        include_review: bool = True,
        runtime_trust_snapshot: Mapping[str, Any] | None = None,
        reuse_semantic_snapshot: bool = False,
    ) -> dict[str, float]:
        _validate_save_preconditions(self)
        started = time.perf_counter()
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        if not self.initial_checkpoint:
            self.initial_checkpoint = checkpoint_envelope(self.state)
        saved_semantics, semantic_provenance = _prepare_semantic_snapshot(
            self,
            directory,
            reuse_semantic_snapshot=reuse_semantic_snapshot,
            save_semantics=save_record_semantics,
            provenance_fn=record_semantics_provenance,
        )
        writer = write_record
        writer_options = {}
        if (reuse_semantic_snapshot and type(self) is CommanderSession
                and _RECOVERABLE_JOURNAL_DIRECTORY.get() == directory
                and writer is _STOCK_WRITE_RECORD and writer.__code__ is _STOCK_WRITE_RECORD_CODE):
            writer_options["_prior_manifest"] = self._prior_manifest_snapshot
            writer_options["_checkpoint_encoding"] = self._checkpoint_encoding
        manifest = writer(
            directory,
            state=self.state,
            card_db=self.card_db,
            semantics=self.engine.semantics,
            initial_checkpoint=self.initial_checkpoint,
            commands=self.commands,
            decisions=self.decisions,
            created_at=self.created_at,
            replay_mode=self.replay_mode,
            deck_provenance=self.deck_provenance,
            profile_validation=self.profile_validation,
            codex_arena=self.arena_metadata,
            status=self.record_status,
            pause_reason=self.pause_reason,
            saved_semantics=saved_semantics,
            saved_semantics_provenance=semantic_provenance,
            runtime_trust_snapshot=runtime_trust_snapshot,
            include_privacy_audit=False,
            decision_writer=self._decision_journal_writer if reuse_semantic_snapshot else None,
            command_writer=self._command_journal_writer if reuse_semantic_snapshot else None,
            event_writer=self._event_journal_writer if reuse_semantic_snapshot else None,
            opportunity_writer=self._opportunity_journal_writer if reuse_semantic_snapshot else None,
            telemetry_cache=self._record_telemetry if reuse_semantic_snapshot else None,
            **writer_options,
        )
        self.arena_metadata = copy.deepcopy(dict(manifest.get("codex_arena") or {}))
        _write_session_sidecars(directory, self.cursors, self.pilot_profiles, self.plans)
        authoritative_seconds = time.perf_counter() - started
        derived_started = time.perf_counter()
        _write_or_clean_review_artifacts(
            directory,
            self.engine,
            self.decisions,
            manifest,
            include_review=include_review,
            write_privacy_audit=write_record_privacy_audit,
            write_review=write_review_artifacts,
        )
        derived_seconds = time.perf_counter() - derived_started
        return {
            "authoritative_seconds": authoritative_seconds,
            "derived_review_seconds": derived_seconds,
            "total_seconds": time.perf_counter() - started,
        }

    def pause(
        self,
        reason: Mapping[str, Any] | None = None,
    ) -> None:
        self._require_live_parent()
        from .record import pause_reason_for_state

        self.record_status = "paused"
        self.pause_reason = copy.deepcopy(
            dict(reason or pause_reason_for_state(self.state) or {})
        )

    def resume(self) -> None:
        self._require_live_parent()
        if self.state.game_over:
            raise ValueError("A completed game cannot be resumed")
        if self.record_status == "aborted":
            raise ValueError("An aborted game cannot be resumed")
        self.record_status = "in_progress"
        self.pause_reason = None
        for annotation in self.state.annotations:
            if annotation.get("kind") == "semantic_unsupported":
                annotation["active"] = False

    def abort(self, reason: str) -> None:
        self._require_live_parent()
        if self.state.game_over:
            raise ValueError("A completed game cannot be aborted")
        self.record_status = "aborted"
        self.pause_reason = {
            "kind": "aborted",
            "label": str(reason)[:500],
        }

    @classmethod
    @_capability_validation_snapshot()
    def load(
        cls,
        card_db: CardDatabase,
        directory: str | Path,
        *,
        semantics_path: str | Path | None = None,
        verify_rules: bool = False,
        rules_cache: VerifiedRecordRulesCache | None = None,
    ) -> "CommanderSession":
        directory = Path(directory)
        manifest_path = directory / "manifest.json"
        has_record = verify_rules or manifest_path.exists()
        if verify_rules:
            manifest, semantics = verified_replay_inputs(
                directory, semantics_path=semantics_path, record_schema=RECORD_SCHEMA_VERSION,
                engine_version=ENGINE_VERSION, fingerprint_semantics=semantics_fingerprint,
                rules_cache=rules_cache,
            )
        else:
            persisted_semantics = directory / "semantics.json"
            semantics = SemanticRegistry(
                semantics_path or (persisted_semantics if persisted_semantics.exists() else None)
            )
            manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if has_record else {}
        if has_record:
            if not isinstance(manifest, dict):
                raise ValueError("Game Record manifest must be an object")
            from .record import load_record_state, read_initial_checkpoint

            state = load_record_state(directory)
            initial_checkpoint = read_initial_checkpoint(directory / "initial-checkpoint.json.gz")
            if verify_rules:
                from .record_state_provenance import validate_configuration, validate_initial_configuration

                validate_configuration(manifest, state.config, len(state.turn_order))
                validate_initial_configuration(manifest, initial_checkpoint["state"])
            engine = CommanderEngine(card_db, state, semantics)
            engine.permissions.reissue_pending()
            commands = _read_jsonl_entries(directory / "commands.jsonl")
            decisions = _read_jsonl_entries(directory / "decisions.jsonl")
            created_at, replay_mode, record_status, pause_reason = _read_record_metadata(
                manifest, utc_now_fn=utc_now,
            )
        else:
            engine = CommanderEngine.load(card_db, str(directory / "game.json"), semantics)
            initial_checkpoint = checkpoint_envelope(engine.state)
            commands = []
            decisions = []
            created_at = utc_now()
            replay_mode = "legacy_snapshot"
            record_status = "in_progress"
            pause_reason = None
        from .semantic_choices.clash import validate_clash_events
        validate_clash_events(engine.state.events)
        cursors, pilot_profiles, plans = _read_session_sidecars(directory, engine.state.players)
        deck_provenance, profile_validation, arena_metadata = _extract_manifest_provenance(
            manifest, pilot_profiles, has_record=has_record,
        )
        session = cls(
            card_db=card_db,
            engine=engine,
            projector=_state_projector(card_db, engine),
            cursors=cursors,
            initial_checkpoint=initial_checkpoint,
            commands=commands,
            decisions=decisions,
            created_at=created_at,
            replay_mode=replay_mode,
            plans=plans,
            pilot_profiles=pilot_profiles,
            deck_provenance=deck_provenance,
            profile_validation=profile_validation,
            arena_metadata=arena_metadata,
            record_status=record_status,
            pause_reason=pause_reason,
        )
        if verify_rules and manifest.get("runtime_trust") is not None:
            session._verified_runtime_trust = copy.deepcopy(manifest["runtime_trust"])
        return session
