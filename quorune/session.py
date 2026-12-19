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


ACTION_ALIASES = {
    "p": "pass",
    "k": "keep",
    "m": "mulligan",
    "b": "bottom",
    "l": "play_land",
    "c": "cast",
    "x": "activate",
    "atk": "attack",
    "blk": "block",
    "dmg": "assign_damage",
    "r": "resolve",
    "ch": "choose",
    "ord": "order",
    "con": "concede",
}
FIELD_ALIASES = {
    "y": "yield",
    "src": "source",
    "t": "targets",
    "tg": "targets",
    "crd": "card",
    "cs": "cards",
    "atk": "attackers",
    "blk": "blocks",
    "eff": "effects",
    "sem": "semantic_key",
    "n": "note",
}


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
    from .rules.activation.mana_group import annotate_mana_offers
    from .rules.action_explanations import projected_activation_rows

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


def _observation_provenance(cursor: ProjectionCursor | None) -> dict[str, Any]:
    return {
        "projected_state_hash": cursor.view_hash if cursor else None,
        "observation_revision": cursor.snapshot.get("rev") if cursor and cursor.snapshot else None,
        "observation_base_hash": cursor.view_hash if cursor else None,
    }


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
        if tuple(decks) != tuple(seat.name for seat in seats):
            raise ValueError("Deck and supplement seat orders must agree")
        if multiplayer is None:
            plan = VariantSetup.resolve(
                Profile.PLANECHASE, seats, seed, die=die, decision=decision,
                operations=operations, communal_deck=communal_deck,
            )
        else:
            from .rules.variant_spec import Variant, VariantSpec, resolve_setup
            if communal_deck or not (
                multiplayer is Variant.GRAND_MELEE
                or (type(multiplayer) is VariantSpec and multiplayer.variant is Variant.GRAND_MELEE)
            ):
                raise ValueError("Expected individual Grand Melee plane decks")
            plan = resolve_setup(Profile.PLANECHASE, seats, seed, die=die, decision=decision,
                                 operations=operations, multiplayer=multiplayer)
            multiplayer = plan.multiplayer
            decks = {seat: decks[seat] for seat in multiplayer.seats}
        config = GameConfig(seed=seed, format_name="planechase", multiplayer=multiplayer)
        if multiplayer is not None:
            config.max_players = max(config.max_players, len(seats))
        state = initial_review_state(
            card_db, decks, decision=plan.decision, operations=library_operations,
            config=config, semantics=semantics,
        )
        return cls(plan, state, bool(communal_deck))

    @classmethod
    @_capability_validation_snapshot()
    def open_engine(cls, card_db, decks, seats, *, printed=None, **options):
        """Keep the concealed setup out of game state until opening decisions finish."""
        if printed is not None:
            if not isinstance(printed, Mapping):
                raise ValueError("Expected a printed planar catalog")
            printed = dict(printed)
        if options.get("multiplayer") is not None:
            raise ValueError("Melee requires separate turn markers")
        with card_db.pinned_reads():
            semantics = _compile_session_rules(
                card_db, _deck_program_names(decks), load_default_capability_registry(),
                GameConfig().review_profile,
            )
            setup = cls.prepare(card_db, decks, seats, semantics=semantics, **options)

            class PlanarHost(CommanderEngine):
                def _priority_action_hints(self, seat):
                    from .planar import PlanarTable
                    return PlanarTable.with_offer(self, seat, super()._priority_action_hints(seat))

                def finish_planar_opening(self):
                    # Rollback may replace the state since preparation.
                    return cls(setup.plan, self.state, setup.communal).finish_opening(printed=printed)

            return PlanarHost._open_initialized_game(card_db, setup.state, semantics, "Planechase")

    def finish_opening(self, *, printed=None):
        from .planar import PlanarSetup

        if self.state.planar_table is not None or self.melee_opening is not None:
            raise ValueError("Starting plane already set")
        if self.state.config.multiplayer is not None:
            if printed is not None or self.communal:
                raise ValueError("Unsupported Grand Melee supplement")
            opening = PlanarSetup.open_melee(self.plan, self.state)
            object.__setattr__(self, "melee_opening", opening)
            return opening
        table = PlanarSetup.open_table(self.plan, self.state, printed=printed, communal=self.communal)
        self.state.planar_table = table
        return table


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
        if (type(profile) is not Profile or profile not in (
                Profile.ARCHENEMY_COMMANDER, Profile.ARCHENEMY, Profile.RUMBLE)
                or tuple(decks) != tuple(seat.name for seat in seats)):
            raise ValueError("Expected matching scheme profile and seat order")
        plan = VariantSetup.resolve(profile, seats, seed, archenemy=archenemy, operations=operations)
        config = GameConfig(seed=seed, format_name=profile.value, archenemy_seat=archenemy,
                            starting_life=plan.life_pools[0][1])
        state = initial_review_state(
            card_db, decks, config=config, decision=plan.decision, semantics=semantics,
        )
        from .schemes import SchemeEngine

        state._scheme_registration = plan.command
        SchemeEngine.validate_registration(state, plan)
        return cls(plan, state)

    @classmethod
    @_capability_validation_snapshot()
    def open_engine(cls, card_db, decks, seats, *, catalog, **options):
        """Trusted private opening only. A scheme game has no session record codec."""
        from .schemes import SchemeEngine

        with card_db.pinned_reads():
            semantics = _compile_session_rules(
                card_db, _deck_program_names(decks), load_default_capability_registry(),
                GameConfig().review_profile,
            )
            setup = cls.prepare(card_db, decks, seats, semantics=semantics, **options)
            return SchemeEngine._open_initialized_game(
                card_db, setup.commander, semantics, setup.plan.profile.value,
                plan=setup.plan, catalog=catalog,
            )


def _deck_rule_names(deck: DeckDefinition) -> tuple[str, ...]:
    return tuple(entry.name for entry in deck.entries if entry.board in {"mainboard", "commander", "companion"})


def _deck_program_names(decks: Mapping[str, DeckDefinition]) -> tuple[tuple[str, ...], ...]:
    return tuple(_deck_rule_names(deck) for deck in decks.values())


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


def _assemble_submitted_deck_rules(
    card_db: CardDatabase,
    database_hash: str,
    deck_names: tuple[tuple[str, ...], ...],
    capabilities: CapabilityRegistry,
    review_profile: str,
    submitted_decks: tuple[PreparedDeckRules, ...],
) -> SemanticRegistry | None:
    if len(submitted_decks) != len(deck_names):
        return None
    semantics = SemanticRegistry()
    packs = tuple((pack["path"], pack["hash"]) for pack in semantics.loaded_packs)
    capability_fingerprints = (capabilities.fingerprint, capabilities.evidence_fingerprint)
    for names, deck in zip(deck_names, submitted_decks, strict=True):
        if deck.deck_names != names or not deck.matches_runtime_inputs(
            card_db, database_hash, review_profile, capability_fingerprints, packs,
        ):
            return None
    if not semantics.install_prepared_oracle_programs(deck.oracle_programs for deck in submitted_decks):
        return None
    return semantics


@dataclass(frozen=True, slots=True)
class PreparedSessionRules:
    """An in-memory seed for a new session on the same rule and card inputs."""

    _card_db: CardDatabase
    _database_hash: str
    _deck_names: tuple[tuple[str, ...], ...]
    _review_profile: str
    _capability_fingerprints: tuple[str, str | None]
    _pack_fingerprints: tuple[tuple[str, str], ...]
    _semantics: SemanticRegistry

    def matches_runtime_inputs(
        self, card_db: CardDatabase, decks: Mapping[str, DeckDefinition], review_profile: str,
        capability_fingerprints: tuple[str, str | None],
    ) -> bool:
        return (
            self._card_db is card_db
            and self._database_hash == database_fingerprint(card_db)["metadata_hash"]
            and self._deck_names == _deck_program_names(decks)
            and self._review_profile == review_profile
            and self._capability_fingerprints == capability_fingerprints
            and self._pack_fingerprints == SemanticRegistry.builtin_pack_fingerprints()
        )

    def _copy_for(
        self,
        card_db: CardDatabase,
        decks: Mapping[str, DeckDefinition],
        capabilities: CapabilityRegistry,
        review_profile: str,
    ) -> SemanticRegistry | None:
        if not self.matches_runtime_inputs(
            card_db, decks, review_profile, (capabilities.fingerprint, capabilities.evidence_fingerprint),
        ):
            return None
        return copy.deepcopy(self._semantics)


def _load_persisted_plans(path: Path, seats: Iterable[str]) -> dict[str, list[dict[str, Any]]]:
    if not path.exists():
        return {}
    stored_plans = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(stored_plans, Mapping):
        return {}
    pilots = {f"pilot:{seat}" for seat in seats}
    return {
        principal: [
            copy.deepcopy(dict(item))
            for item in items[:64]
            if isinstance(item, Mapping) and item.get("action_id")
        ]
        for principal, items in stored_plans.items()
        if principal in pilots and isinstance(items, list)
    }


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
        from .draft import DraftSession, Instruction
        from .deck import MatchPool

        if type(draft) is not DraftSession or draft.profile is not Profile.CONSPIRACY_DRAFT:
            raise ValueError("Expected a sealed Conspiracy draft")
        if sealed_rounds is None and (draft.instructions or programs != () or checkpoint is not None):
            raise ValueError("Expected sealed manifest for draft instructions")
        with card_db.pinned_reads():
            if sealed_rounds is not None:
                draft.validate_manifest(card_db, sealed_rounds, programs)
            if any(action not in (Instruction.REVEAL_COLOR, Instruction.REVEAL_PICK_NUMBER)
                   for _, action in draft.instructions):
                raise ValueError("Use detached review for other draft effects")
            plan = draft.prepare_conspiracy(card_db, builds)
            if checkpoint is not None:
                draft._check_conspiracy(checkpoint, plan, builds, ())
            elif sealed_rounds is not None:
                checkpoint = draft._conspiracy_bytes(plan, builds, ())
            else:
                plan.seal(())
            groups = {}
            placements = {}
            products = (len(draft.rounds),) * len(draft.seats)
            for build, reserve, library in zip(builds, plan.reserves, plan.libraries, strict=True):
                main = set(build.main)
                indexes = {card.uid: i for i, card in enumerate(reserve)}
                placements[build.actor] = tuple(indexes[uid] for uid in build.selected)
                pool = MatchPool("conspiracy", library + tuple(c.english_name for c in reserve),
                                 product_counts=products,
                                 added_basics=tuple(range(len(main), len(library))))
                groups[(build.actor,)] = (pool, (tuple(range(len(library))),))
            registration = DraftRegistration.capture(draft, builds, plan, groups)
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
        self._require_live_parent()
        for _ in range(64):
            principals = self.pending_principals()
            if not principals:
                self.engine.pump()
                principals = self.pending_principals()
            if not principals:
                return None
            principal = principals[0]
            for planned_principal in list(self.plans):
                if planned_principal != principal:
                    # Another actor receiving a decision is a conservative
                    # public-state invalidation point.
                    self.plans.pop(planned_principal, None)
            queue = self.plans.get(principal) or []
            if not queue:
                return self.packet(principal, full=full)
            planned = dict(queue.pop(0))
            if queue:
                self.plans[principal] = queue
            else:
                self.plans.pop(principal, None)
            future_choices = planned.pop("future_choices", None)
            if (
                isinstance(future_choices, Mapping)
                and str(planned.get("action_id")) != "choose"
            ):
                remainder = self.plans.get(principal) or []
                self.plans[principal] = [
                    {
                        "action_id": "choose",
                        "future_choices": copy.deepcopy(
                            dict(future_choices)
                        ),
                    },
                    *remainder,
                ]
            elif isinstance(future_choices, Mapping):
                try:
                    self._resolve_future_choices(
                        principal,
                        planned,
                        dict(future_choices),
                    )
                except ValueError:
                    self.plans.pop(principal, None)
                    return self.packet(principal, full=full)
            planned.setdefault("automatic", True)
            planned.setdefault("reason", "Execute a still-legal action from the accepted ordered plan.")
            before_stack = tuple(item.ref for item in self.state.stack)
            before_event_count = len(self.state.events)
            before_kind = (
                self.state.pending_decision.kind
                if self.state.pending_decision
                else None
            )
            result = self.act(principal, planned)
            if not result.ok:
                self.plans.pop(principal, None)
                return self.packet(principal, full=full)
            new_events = self.state.events[before_event_count:]
            expected_continuation = self._ordered_plan_continuation_allowed(
                principal,
                before_kind=before_kind,
                new_events=new_events,
            )
            if (
                tuple(item.ref for item in self.state.stack) != before_stack
                and not expected_continuation
                or any(event.code == "card.draw.private" for event in new_events)
            ):
                self.plans.pop(principal, None)
        raise RuntimeError("Ordered plan exceeded 64 automatic actions without yielding")

    def _resolve_future_choices(
        self,
        principal: str,
        planned: dict[str, Any],
        future_choices: Mapping[str, Any],
    ) -> None:
        decision = self.state.pending_decision
        capability = self.engine.permissions.capability_for(principal)
        if decision is None or capability is None:
            raise ValueError("Future choice has no current capability")
        actor = capability.actor or principal
        context = decision_context_for_capability(decision, capability)
        if principal not in {"analyst", "admin"}:
            context = visible_decision_payload(self.state, actor, context)
        for key, value in future_choices.items():
            if key != "search_card_name":
                planned[str(key)] = copy.deepcopy(value)
                continue
            name = str(value).casefold()
            candidates = list(
                context.get("search_cards")
                or context.get("options")
                or []
            )
            matches = [
                item
                for item in candidates
                if isinstance(item, Mapping)
                and str(item.get("name") or "").casefold() == name
            ]
            if len(matches) != 1:
                raise ValueError(
                    f"Future search name {value!r} is not one unique legal candidate"
                )
            planned["search_card"] = str(matches[0]["id"])

    def _install_plan(
        self,
        principal: str,
        plan: Any,
        *,
        current_action_id: str | None,
    ) -> None:
        if not isinstance(plan, list):
            return
        actionable: list[dict[str, Any]] = []
        for item in plan:
            if isinstance(item, Mapping) and item.get("action_id"):
                planned = copy.deepcopy(dict(item))
                choices = planned.pop("choices", None)
                if isinstance(choices, Mapping):
                    for key, value in choices.items():
                        planned.setdefault(str(key), copy.deepcopy(value))
                actionable.append(planned)
            elif isinstance(item, str) and (
                item in {"keep", "mulligan", "pass", "concede"}
                or ":" in item
            ):
                actionable.append({"action_id": item})
        if actionable and current_action_id and actionable[0].get("action_id") == current_action_id:
            completed = actionable.pop(0)
            future = completed.get("future_choices")
            if isinstance(future, Mapping):
                actionable.insert(
                    0,
                    {
                        "action_id": "choose",
                        "future_choices": copy.deepcopy(dict(future)),
                    },
                )
        if actionable:
            self.plans[principal] = actionable

    def _ordered_plan_continuation_allowed(
        self,
        principal: str,
        *,
        before_kind: str | None,
        new_events: Sequence[Any],
    ) -> bool:
        """Allow only the predeclared choice/resolution inside a fetch plan."""

        queue = self.plans.get(principal) or []
        if not queue:
            return False
        if any(event.code == "card.draw.private" for event in new_events):
            return False
        pending = self.state.pending_decision
        pending_principals = self.pending_principals()
        if pending and pending.kind in {"search.fetch", "semantic.search"}:
            return (
                pending_principals == [principal]
                and str(queue[0].get("action_id")) == "choose"
            )
        if before_kind in {"search.fetch", "semantic.search"}:
            return (
                not pending_principals
                or pending_principals == [principal]
            )
        return False

    @staticmethod
    def expand_action(response: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
        raw = dict(response)
        action = str(raw.pop("action", raw.pop("a", "")))
        action = ACTION_ALIASES.get(action, action)
        if not action:
            raise ValueError("Response needs 'a' or 'action'")
        payload: dict[str, Any] = {}
        for key, value in raw.items():
            payload[FIELD_ALIASES.get(key, key)] = value
        return action, payload

    def _expand_action_id(
        self,
        principal: str,
        response: Mapping[str, Any],
    ) -> tuple[str, dict[str, Any], dict[str, Any]]:
        raw = dict(response)
        choices = raw.pop("choices", None)
        if isinstance(choices, Mapping):
            for key, value in choices.items():
                raw.setdefault(str(key), copy.deepcopy(value))
        audit_keys = {
            "reason",
            "plan",
            "plan_category",
            "confidence",
            "provider",
            "model",
            "model_id",
            "invocation_id",
            "input_tokens",
            "cached_input_tokens",
            "output_tokens",
            "reasoning_output_tokens",
            "latency_ms",
            "provider_invoked",
            "reasoning_effort",
            "thread_id",
            "thread_handle",
            "thread_label",
            "parent_session_id",
            "invoked_at",
            "estimated_input_tokens",
            "retry_count",
            "automatic",
            "fallback",
            "automatic_fallback",
            "memory_update",
            "provider_identity_verified",
            "model_identity_verified",
            "model_configured",
            "reasoning_effort_configured",
        }
        audit = {key: copy.deepcopy(raw.pop(key)) for key in list(raw) if key in audit_keys}
        action_id = raw.pop("action_id", None)
        if not action_id and isinstance(audit.get("plan"), list) and audit["plan"]:
            first = audit["plan"][0]
            if isinstance(first, Mapping):
                action_id = first.get("action_id")
            elif isinstance(first, str) and (
                first in {"keep", "mulligan", "pass", "concede"}
                or ":" in first
            ):
                action_id = first
        if not action_id:
            action, payload = self.expand_action(raw)
            return action, payload, audit
        decision = self.state.pending_decision
        capability = self.engine.permissions.capability_for(principal)
        if decision is None or capability is None:
            raise ValueError("No pending decision for action_id")
        actor_key = capability.actor or principal
        context = decision_context_for_capability(decision, capability)
        if principal not in {"analyst", "admin"}:
            context = visible_decision_payload(self.state, actor_key, context)
        legal = context.get("legal", {})
        catalog = list(
            legal.get("actions")
            or context.get("legal_actions")
            or (
                {"id": allowed, "action": allowed}
                for allowed in capability.allowed_actions
            )
        )
        selected = next(
            (item for item in catalog if str(item.get("id")) == str(action_id)),
            None,
        )
        if selected is None:
            raise ValueError(f"Unknown or stale action_id {action_id!r}")
        action = str(selected["action"])
        payload = {
            key: copy.deepcopy(value)
            for key, value in selected.items()
            if key not in {"id", "action", "search_cards"}
        }
        for key, value in raw.items():
            if key not in {"a", "action"}:
                payload[FIELD_ALIASES.get(key, key)] = value
        audit["action_id"] = str(action_id)
        return action, payload, audit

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
        legal = context.get("legal") or {}
        return copy.deepcopy(
            list(
                legal.get("actions")
                or context.get("legal_actions")
                or (
                    {"id": action, "action": action}
                    for action in capability.allowed_actions
                )
            )
        )

    def _prior_rejected_attempts(self, decision_id: str | None, principal: str) -> int:
        if type(self.decisions) is SealedJournal and self.decisions.shareable:
            return self._record_telemetry.rejected_attempts(self.decisions, decision_id, principal)
        return sum(
            row.get("decision_id") == decision_id and row.get("principal") == principal and not row.get("accepted")
            for row in self.decisions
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
            if independent:
                action, payload, audit = "concede_self", dict(response), {}
                payload.pop("action")
            else:
                action, payload, audit = self._expand_action_id(principal, response)
            if not independent and principal not in {"analyst", "admin"}:
                self._reject_concealed_exile_source(capability.actor or principal, action, payload)
        except ValueError as exc:
            decision = self.state.pending_decision
            actor = capability.actor or principal
            cursor = self.cursors.get(principal)
            actor_context = copy_record_decision_context(
                decision_context_for_capability(decision, capability) if decision else {}
            )
            current_hash = authoritative_state_hash(self.state)
            retry_count = self._prior_rejected_attempts(decision.decision_id if decision else None, principal)
            reason = response.get("reason")
            self.decisions.append(
                {
                    "sequence": len(self.decisions) + 1,
                    "decision_id": decision.decision_id if decision else None,
                    "kind": decision.kind if decision else None,
                    "role": capability.role,
                    "principal": principal,
                    "actor": actor,
                    "seat": actor if actor in self.state.players else None,
                    "capability_id": capability_id(capability.token),
                    "action": None,
                    "action_id": response.get("action_id"),
                    "payload": {},
                    "legal_alternatives": self._legal_alternatives(capability, actor_context),
                    "decision_context": actor_context,
                    "reason": str(reason)[:180] if reason is not None else None,
                    "plan": response.get("plan"),
                    "plan_category": response.get("plan_category") or (
                        response.get("plan")
                        if isinstance(response.get("plan"), str)
                        else None
                    ),
                    "confidence": response.get("confidence"),
                    "provider": response.get("provider"),
                    "model": response.get("model_id", response.get("model")),
                    "invocation_id": response.get("invocation_id"),
                    "reasoning_effort": response.get(
                        "reasoning_effort"
                    ),
                    "thread_id": response.get("thread_id"),
                    "thread_handle": response.get(
                        "thread_handle", response.get("thread_id")
                    ),
                    "thread_label": response.get("thread_label"),
                    "parent_session_id": response.get(
                        "parent_session_id"
                    ),
                    "invoked_at": response.get("invoked_at"),
                    "provider_invoked": bool(response.get("provider_invoked", False)),
                    "provider_identity_verified": bool(
                        response.get("provider_identity_verified", False)
                    ),
                    "model_identity_verified": bool(
                        response.get("model_identity_verified", False)
                    ),
                    "model_configured": response.get("model_configured"),
                    "reasoning_effort_configured": response.get(
                        "reasoning_effort_configured"
                    ),
                    "metrics": {
                        key: response[key]
                        for key in (
                            "input_tokens",
                            "cached_input_tokens",
                            "output_tokens",
                            "reasoning_output_tokens",
                            "latency_ms",
                            "estimated_input_tokens",
                        )
                        if response.get(key) is not None
                    },
                    "automatic": False,
                    "fallback": response.get(
                        "automatic_fallback", response.get("fallback")
                    ),
                    "retry_count": retry_count,
                    "accepted": False,
                    "rejection": str(exc),
                    "before_state_hash": current_hash,
                    "after_state_hash": current_hash,
                    "turn": self.state.turn_sequence,
                    "phase": self.state.phase,
                    "step": self.state.step,
                    **_observation_provenance(cursor),
                }
            )
            return ActionResult(False, str(exc), [], state_changed=False)
        decision = self.state.pending_decision
        turn = self.state.turn_sequence
        phase = self.state.phase
        step = self.state.step
        cursor = self.cursors.get(principal)
        original_priority = self.state.priority_player
        before_event_sequence = self.state.event_sequence
        before_event_count = len(self.state.events)
        before_stack_items = capture_stack_resolution_inputs(self.state)
        before_hash = (
            authoritative_state_hash(self.state) if _adjacent_state_hash is None else _adjacent_state_hash
        )
        before_shuffles = {
            seat: int(player.stats.get("shuffle_count", 0))
            for seat, player in self.state.players.items()
        }
        if independent:
            result, resolution_inputs, capability = submit_self_concession(
                self.engine, principal, payload, before_stack_items,
            )
            if not result.ok:
                self.projector.state = self.engine.state
                return result
            actor_context = {}
            cursor = None
        else:
            actor_context = copy_record_decision_context(
                decision_context_for_capability(decision, capability) if decision else {}
            )
            result, resolution_inputs = submit_with_resolution_capture(self.engine, before_stack_items,
                token=capability.token,
                principal=principal,
                action=action,
                payload=payload,
                priority_window_holds=priority_window_holds, shortcut_priority=shortcut_priority,
            )
        actor = capability.actor or principal
        after_hash = authoritative_state_hash(self.state)
        if not result.ok and not result.state_changed:
            # A rejected command must leave the same grant usable for retry
            # or pass. Do not record a clean rejection after a partial rollback.
            self.projector.state = self.engine.state
            restored = self.engine.permissions.capability_for(principal)
            if (after_hash != before_hash or self.state.priority_player != original_priority
                    or restored is None or restored.token != capability.token):
                from .errors import StateInvariantError

                raise StateInvariantError("Rejected command did not restore the original decision")
        after_shuffles = {
            seat: int(player.stats.get("shuffle_count", 0))
            for seat, player in self.state.players.items()
        }
        new_events = self.state.events[before_event_count:]
        programs_used = resolved_semantic_execution_provenance_rows(
            self.engine, events=new_events, before_event_sequence=before_event_sequence,
            before_stack_items=resolution_inputs, capability_profile=self.state.config.review_profile,
        )
        card_programs_used = command_card_program_fingerprints(
            self.engine.semantics, (row["key"] for row in programs_used),
        )
        retry_count = self._prior_rejected_attempts(decision.decision_id if decision else None, principal)
        reason = audit.get("reason")
        plan = audit.get("plan")
        decision_row = {
            "sequence": len(self.decisions) + 1,
            "decision_id": decision.decision_id if decision else None,
            "kind": decision.kind if decision else None,
            "role": capability.role,
            "principal": principal,
            "actor": actor,
            "seat": actor if actor in self.state.players else None,
            "capability_id": capability_id(capability.token),
            "action": action,
            "action_id": audit.get("action_id"),
            "payload": copy.deepcopy(payload),
            "legal_alternatives": self._legal_alternatives(capability, actor_context),
            "decision_context": actor_context,
            "reason": str(reason)[:180] if reason is not None else None,
            "plan": plan,
            "plan_category": audit.get("plan_category") or (
                plan if isinstance(plan, str) else None
            ),
            "confidence": audit.get("confidence"),
            "provider": audit.get("provider"),
            "model": audit.get("model_id", audit.get("model")),
            "invocation_id": audit.get("invocation_id"),
            "reasoning_effort": audit.get("reasoning_effort"),
            "thread_id": audit.get("thread_id"),
            "thread_handle": audit.get(
                "thread_handle", audit.get("thread_id")
            ),
            "thread_label": audit.get("thread_label"),
            "parent_session_id": audit.get("parent_session_id"),
            "invoked_at": audit.get("invoked_at"),
            "provider_invoked": bool(audit.get("provider_invoked", False)),
            "provider_identity_verified": bool(
                audit.get("provider_identity_verified", False)
            ),
            "model_identity_verified": bool(
                audit.get("model_identity_verified", False)
            ),
            "model_configured": audit.get("model_configured"),
            "reasoning_effort_configured": audit.get(
                "reasoning_effort_configured"
            ),
            "metrics": {
                key: audit[key]
                for key in (
                    "input_tokens",
                    "cached_input_tokens",
                    "output_tokens",
                    "reasoning_output_tokens",
                    "latency_ms",
                    "estimated_input_tokens",
                )
                if key in audit and audit[key] is not None
            },
            "automatic": bool(audit.get("automatic", False)),
            "fallback": audit.get("automatic_fallback", audit.get("fallback")),
            "retry_count": max(retry_count, int(audit.get("retry_count", 0))),
            "accepted": result.ok,
            "rejection": None if result.ok else result.summary,
            "before_state_hash": before_hash,
            "after_state_hash": after_hash,
            "turn": turn,
            "phase": phase,
            "step": step,
            **_observation_provenance(cursor),
        }
        if not audit.get("automatic"):
            self.decisions.append(decision_row)
        if result.ok:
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
            selected_refs: list[str] = []
            for key in (
                "card",
                "source",
                "search_card",
            ):
                if payload.get(key) is not None:
                    selected_refs.append(str(payload[key]))
            for key in ("cards", "cost_cards", "targets"):
                selected_refs.extend(str(value) for value in payload.get(key) or [])
            registry_fingerprint = semantics_fingerprint(self.engine.semantics)
            self.commands.append(
                {
                    "sequence": len(self.commands) + 1,
                    "command_id": f"C{len(self.commands) + 1}",
                    "client_command_id": client_command_id,
                    "decision_id": decision.decision_id if decision else None,
                    "principal": principal,
                    "actor": actor,
                    "execution": (
                        "planned_automatic"
                        if audit.get("automatic")
                        else "external_decision"
                    ),
                    "action_template_id": audit.get("action_id"),
                    "capability_id": capability_id(capability.token),
                    "action": action,
                    "payload": copy.deepcopy(payload),
                    "normalized_payload": copy.deepcopy(payload),
                    **({PRIORITY_WINDOW_HOLDS_FIELD: {seat: holds.to_dict() for seat, holds in priority_window_holds.items()}}
                        if priority_window_holds else {}),
                    **({SHORTCUT_PRIORITY_FIELD: shortcut_priority.to_dict()} if shortcut_priority else {}),
                    "selected_object_refs": list(dict.fromkeys(selected_refs)),
                    "targets": copy.deepcopy(list(payload.get("targets") or [])),
                    "modes": copy.deepcopy(list(payload.get("modes") or [])),
                    "x": payload.get("x"),
                    "selected_costs": {
                        key: copy.deepcopy(payload[key])
                        for key in (
                            "cost_cards",
                            "payment",
                            "mana",
                            "pay_life",
                            "entry_pay_life",
                        )
                        if key in payload
                    },
                    "before_state_hash": before_hash,
                    "after_state_hash": after_hash,
                    "rng": {
                        "shuffle_counts_before": before_shuffles,
                        "shuffle_counts_after": after_shuffles,
                        "consumed": before_shuffles != after_shuffles,
                        "results": {
                            seat: after_shuffles[seat]
                            for seat in after_shuffles
                            if after_shuffles[seat] != before_shuffles.get(seat)
                        },
                    },
                    "semantics_fingerprint": registry_fingerprint,
                    "semantics": {
                        "registry_schema_version": 1,
                        "registry_hash": registry_fingerprint,
                        "programs_used": programs_used,
                        "card_program_schema_version": 2,
                        "card_programs_used": card_programs_used,
                    },
                    "continuation": (
                        {
                            "kind": decision.kind,
                            "semantic_frame": copy.deepcopy(
                                decision.continuation.get(
                                    "semantic_frame"
                                )
                            ),
                        }
                        if decision
                        and decision.kind.startswith("semantic.")
                        else None
                    ),
                }
            )
            expected_continuation = (
                self._ordered_plan_continuation_allowed(
                    principal,
                    before_kind=decision.kind if decision else None,
                    new_events=new_events,
                )
            )
            plan_stop = (
                tuple(item.ref for item in self.state.stack)
                != tuple(before_stack_items)
                and not expected_continuation
                or any(
                    event.code == "card.draw.private"
                    for event in new_events
                )
                or self.state.pending_decision is not None
                and principal not in self.pending_principals()
            )
            if plan_stop:
                self.plans.pop(principal, None)
            else:
                self._install_plan(
                    principal,
                    audit.get("plan"),
                    current_action_id=audit.get("action_id"),
                )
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
        from .schemes import SchemeEngine
        if isinstance(self.engine, SchemeEngine) or self.state._scheme_registration is not None:
            raise GameRuleError("Cannot checkpoint a private scheme supplement")
        if (self.state.planar_table is not None
                or self.state.config.format_name.strip().casefold() == "planechase"
                or getattr(type(self.engine), "finish_planar_opening", None) is not None):
            raise GameRuleError("Cannot checkpoint a private planar setup")
        if self._draft_manifest or getattr(self.state, "_draft_colors", ()) or getattr(self.state, "_registered_reveals", ()):
            raise GameRuleError("Cannot checkpoint private commander colors")
        if self.draft_notes or self._draft_registration is not None:
            raise GameRuleError("Cannot checkpoint private draft notes")
        if self._subgame_active or self._clash_active:
            raise GameRuleError("Cannot checkpoint a suspended main game")
        from .semantic_choices.clash import validate_clash_events
        validate_clash_events(self.state.events)
        started = time.perf_counter()
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        if not self.initial_checkpoint:
            self.initial_checkpoint = checkpoint_envelope(self.state)
        registry = self.engine.semantics
        registry.path = directory / "semantics.json"
        saved_semantics = save_record_semantics(registry, reuse_unchanged=reuse_semantic_snapshot)
        semantic_provenance = None
        if reuse_semantic_snapshot:
            self.state.seal_journals()
            if type(self.commands) is not SealedJournal:
                self.commands = SealedJournal(self.commands)
            if type(self.decisions) is not SealedJournal:
                self.decisions = SealedJournal(self.decisions)
            digest = registry.record_snapshot_digest
            cached = self._record_semantic_provenance
            if digest is not None and cached is not None and cached[0] == digest:
                semantic_provenance = cached[1]
            else:
                saved_semantics = json.loads(registry.path.read_bytes())
                semantic_provenance = record_semantics_provenance(registry, saved_semantics)
                self._record_semantic_provenance = (digest, semantic_provenance) if digest is not None else None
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
        self.arena_metadata = copy.deepcopy(
            dict(manifest.get("codex_arena") or {})
        )
        cursor_payload = {
            principal: {
                "event_id": cursor.event_id,
                "snapshot": cursor.snapshot,
                "seen_oracles": sorted(cursor.seen_oracles),
                "packet_no": cursor.packet_no,
                "view_hash": cursor.view_hash,
            }
            for principal, cursor in self.cursors.items()
            if not principal.startswith("network:")
        }
        (directory / "cursors.json").write_text(
            json.dumps(cursor_payload, indent=2, sort_keys=True), encoding="utf-8"
        )
        (directory / "pilot-profiles.json").write_text(
            json.dumps(self.pilot_profiles, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        (directory / "plans.json").write_text(
            json.dumps(self.plans, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        authoritative_seconds = time.perf_counter() - started
        derived_started = time.perf_counter()
        if include_review:
            write_record_privacy_audit(directory, self.decisions)
            write_review_artifacts(
                directory,
                self.engine,
                decisions=self.decisions,
                manifest=manifest,
            )
        else:
            # Reviews are derived analyst artifacts, not part of the durable
            # command commit.  Remove an older paused/final review after a
            # resumed live save rather than leaving a misleading snapshot.
            for name in ("review.json", "review.md", "hidden-information-audit.json"):
                (directory / name).unlink(missing_ok=True)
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
            commands = [
                json.loads(line)
                for line in (directory / "commands.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            decisions = [
                json.loads(line)
                for line in (directory / "decisions.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            created_at = str(manifest.get("created_at") or utc_now())
            replay_mode = str(
                manifest.get("replay", {}).get("mode") or "command_replay"
            )
            record_status = str(
                manifest.get("status") or "in_progress"
            )
            pause_reason = (
                dict(manifest["pause_reason"])
                if isinstance(manifest.get("pause_reason"), Mapping)
                else None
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
        cursors: dict[str, ProjectionCursor] = {}
        cursor_path = directory / "cursors.json"
        if cursor_path.exists():
            for principal, value in json.loads(cursor_path.read_text(encoding="utf-8")).items():
                cursors[principal] = ProjectionCursor(
                    event_id=int(value.get("event_id", 0)),
                    snapshot=value.get("snapshot"),
                    seen_oracles=set(value.get("seen_oracles", [])),
                    packet_no=int(value.get("packet_no", 0)),
                    view_hash=value.get("view_hash"),
                )
        profiles_path = directory / "pilot-profiles.json"
        pilot_profiles = (
            json.loads(profiles_path.read_text(encoding="utf-8"))
            if profiles_path.exists()
            else {}
        )
        plans = _load_persisted_plans(directory / "plans.json", engine.state.players)
        deck_provenance: dict[str, dict[str, Any]] = {}
        profile_validation: dict[str, dict[str, Any]] = {}
        arena_metadata: dict[str, Any] = {}
        if has_record:
            for player in manifest.get("players", []):
                seat = str(player.get("seat") or "")
                if not seat:
                    continue
                deck_provenance[seat] = {
                    "source": player.get("deck_source"),
                    "deck_list_fingerprint": player.get(
                        "deck_list_fingerprint"
                    )
                    or player.get("deck_fingerprint"),
                    "deck_source_fingerprint": player.get(
                        "deck_source_fingerprint"
                    ),
                }
                if player.get("profile_validation") is not None:
                    profile_validation[f"pilot:{seat}"] = dict(
                        player["profile_validation"]
                    )
            arena_metadata = dict(manifest.get("codex_arena") or {})
        for principal, profile in pilot_profiles.items():
            if (
                principal not in profile_validation
                and isinstance(profile, Mapping)
                and isinstance(profile.get("validation"), Mapping)
            ):
                profile_validation[str(principal)] = copy.deepcopy(
                    dict(profile["validation"])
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
