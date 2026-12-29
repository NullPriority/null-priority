from __future__ import annotations

from dataclasses import dataclass, replace
from .damage_recipient_types import damageable_types
from .rules.damage_snapshots import source_snapshot,recipient_snapshot
import hashlib
from typing import TYPE_CHECKING, Any, Callable, Mapping, Protocol, Sequence
from .counter_placement_event_model import CounterPlacementOccurrence
from .characteristic_read_frames import characteristic_read_frame, characteristic_read_method, release_characteristic_reads
from .counter_prevention import collect_shield_counter_effects
from .drawing.model import QueuedDraw
from .model import StackItem

from .counter_state import (
    CounterChange,
    CounterStateError,
    commit_counter_changes,
    plan_counter_changes,
)
from .damage_results import (
    commit_damage_result_plan,
    DamageResultError,
    DamageResultRecord,
    plan_damage_result_commit,
    project_damage_result_host,
    prepare_damage_results,
    PreparedDamageResults,
)
from .excess_damage import RecipientExcessDamage, committed_recipient_excess
from .damage_source import (
    normalized_damage_keywords as _normalized_keywords,
    DAMAGE_PREVENTION_RESULT_VERSION_FIELD, damage_source_state_from_context, validate_damage_event_source_state,
)
from .damage_transaction import (
    validate_damage_replacement_journals,
    DamageReplacementChoiceRequired,
    DamageTransactionPort,
    DamageTransactionResult,
    PreparedDamageTransaction,
)
from .damage_values import (
    DamageError,
    DamageProposal,
    DamageRecipientKind,
    DamageRecipientSnapshot,
    DamageSourceSnapshot,
)
from .damage_turn_history import record_damage_turn_history
from .util import stable_json
from .semantic_runtime.life_prohibitions import collect_life_gain_permissions
from .semantic_runtime.damage_permissions import collect_damage_prevention_permissions
from .deathtouch import DeathtouchError, deathtouch_damage_result_applies
from .commander import CommanderIdentityError, commander_damage_keys
from .commander_damage_identity_model import PhysicalCommanderDamageIdentities
from .permanent_event_state_model import PermanentEventState, damage_permanent_state_context
from .combat_damage_events import (
    canonical_combat_assignment_values,
    combat_damage_event_identity,
    replacement_event_identity_values,
)
from .combat_damage_values import CombatDamageAssignmentError
from .damage_prevention import (
    collect_damage_modifier_effects,
    commit_damage_modifier_plan,
    damage_modifier_snapshot,
    DamageModifierCommitPlan,
    DamageModifierError,
    DamageModifierSnapshot,
    plan_damage_modifier_commit,
    project_damage_modifier_snapshot,
    validate_damage_modifier_plan,
)
from .damage_prevention_aftermath import (
    commit_prevention_aftermath,
    PreparedPreventionAftermath,
    prevention_aftermath_requests,
    prevention_result_events,
    PreventionAftermathError,
    PreventionAftermathEvent,
    validate_prevention_aftermath,
)
from .replacement_effects import (
    ReplaceableEvent,
    ReplacementChoiceRequired,
    ReplacementClass,
    ReplacementEffect,
    ReplacementEffectError,
    ReplacementEventBatch,
    ReplacementSelection,
    advance_replacement_batch,
)
from .replacement.damage_redirection import DAMAGE_SPLIT_ORIGIN, coalesce_redirected_damage
from .rules.damage_redirection_protection import protection_proposals_for_redirection
from .prevention_triggers import (
    PreventionTriggeredAbility,
    PreventionTriggerError,
    PreventionTriggerOccurrence,
)
from .rules.static_prevention_trigger import materialize_prevention_trigger_stack_item as prevention_trigger_stack_item
from .protection import (
    ProtectionVerdict,
    protection_verdict_for_damage,
)
from .player_result_events import (
    dispatch_life_loss_records,
    dispatch_lifelink_gain_events,
    dispatch_prevention_life_gain_event,
)
from .trigger_processing import enqueue_trigger_batch


class DamageHost(Protocol):
    def transaction(self) -> Any: ...

    state: Any
    semantics: Any
    active_seats: list[str]
    seats: list[str]

    def _next_ref(self, prefix: str) -> str: ...

    def _stable_runtime_id(self, kind: str, ref: str) -> str: ...

    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> list[Any]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def apnap_order(self, *, start: str | None = None) -> list[str]: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _resolve_object(
        self,
        actor: str,
        ref: str,
        *,
        zones: set[str] | None = None,
    ) -> Any: ...

    def _combat_damage_target_exists(self, target: str) -> bool: ...

    def _combat_keywords(self, card: Any) -> set[str]: ...

    def _queue_siege_defeated_trigger(self, battle: Any) -> None: ...

    def _monarch_trigger(self, **kwargs: Any) -> Any: ...

    def _dispatch_semantic_event(
        self,
        event: str,
        context: Mapping[str, Any],
        **kwargs: Any,
    ) -> None: ...

    def _semantic_pause_annotation(self) -> Mapping[str, Any] | None: ...

    def _record_turn_history(
        self,
        kind: str,
        *,
        actor: str | None = None,
        object_incarnation: str | None = None,
        target: str | None = None,
        target_kind: str | None = None,
        target_object_incarnation: str | None = None,
        amount: int | None = None,
    ) -> None: ...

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
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class DamageEvent:
    """One final source-recipient result from an authoritative damage batch.

    ``assigned_amount`` is the amount proposed by the producer before CR 614/615
    processing. A derived redirection branch carries no original assignment.
    Replacement and prevention effects may increase,
    decrease, or prevent damage in an interleaved order, so dealt plus
    prevented damage is intentionally not required to equal the proposal.
    """

    source: str
    source_object_id: str
    source_logical_object_id: str
    source_oracle_id: str | None
    source_commander_designation_id: str | None
    source_controller: str
    source_owner: str
    source_types: tuple[str, ...]
    source_subtypes: tuple[str, ...]
    source_colors: tuple[str, ...]
    source_keywords: tuple[str, ...]
    source_is_commander: bool
    target: str
    target_kind: DamageRecipientKind
    target_object_id: str | None
    target_controller: str | None
    target_types: tuple[str, ...]
    target_subtypes: tuple[str, ...]
    assigned_amount: int
    dealt_amount: int
    prevented_amount: int
    combat: bool
    target_logical_object_id: str | None = None
    damage_step: int | None = None
    first_strike_step: bool = False
    unpreventable: bool = False
    applied_effects: tuple[str, ...] = ()
    source_toxic_value: int | None = 0
    source_zone: str = "unknown"
    source_supertypes: tuple[str, ...] = ()
    source_physical_commander_identities: PhysicalCommanderDamageIdentities | None = None
    source_permanent_state: PermanentEventState | None = None
    source_had_plus_one_counter: bool | None = None
    split_origin: str | None = None
    source_had_any_counter: bool | None = None
    source_power_above_base: bool | None = None
    source_is_creature_token: bool | None = None
    source_combat_power: int | None = None

    def __post_init__(self) -> None:
        validate_damage_event_source_state(self)
        if self.target_kind not in {"player", "permanent"}:
            raise ValueError(
                "Damage target kinds must be player or permanent"
            )
        if self.split_origin is None and self.assigned_amount <= 0:
            raise ValueError("A damage event requires a positive assignment")
        if self.split_origin is not None and (
            type(self.split_origin) is not str or not self.split_origin or self.assigned_amount != 0
        ):
            raise ValueError("Only a derived damage branch can have no original assignment")
        if self.dealt_amount < 0 or self.prevented_amount < 0:
            raise ValueError("Damage event results cannot be negative")
        if self.target_kind == "player" and self.target_object_id is not None:
            raise ValueError("Player damage cannot have a target object id")
        if self.target_kind == "permanent" and not self.target_object_id:
            raise ValueError("Permanent damage requires a target object id")
        if self.target_kind == "player" and self.target_logical_object_id is not None:
            raise ValueError("Player damage cannot have a target logical object id")
        if self.target_kind == "permanent" and not self.target_logical_object_id:
            raise ValueError(
                "Permanent damage requires a target logical object identity"
            )
        if len(self.applied_effects) != len(set(self.applied_effects)):
            raise ValueError(
                "A damage event cannot apply one replacement effect twice"
            )
        if self.source_toxic_value is not None and (
            type(self.source_toxic_value) is not int
            or self.source_toxic_value < 0
        ):
            raise ValueError(
                "A known total toxic value must be a nonnegative integer"
            )

    @property
    def was_dealt(self) -> bool:
        return self.dealt_amount > 0

    def semantic_context(self) -> dict[str, Any]:
        """Return the stable normalized context consumed by trigger programs."""

        return {
            **damage_permanent_state_context(self.source_permanent_state, had_plus_one_counter=self.source_had_plus_one_counter,
                had_any_counter=self.source_had_any_counter, power_above_base=self.source_power_above_base,
                is_creature_token=self.source_is_creature_token),
            **({'source_physical_commander_identities':self.source_physical_commander_identities.to_dict()}
               if self.source_physical_commander_identities is not None else {}),
            **({"source_combat_power": self.source_combat_power} if self.source_combat_power is not None else {}),
            # ``card`` is the established self-event identity field used by
            # ``damage.dealt.self`` programs.
            "card": self.source,
            "source": self.source,
            "source_object_id": self.source_object_id,
            "source_logical_object_id": self.source_logical_object_id,
            "source_zone": self.source_zone,
            "source_identity_key": (
                f"{self.source_logical_object_id}|{self.source_zone}"
            ),
            "source_oracle_id": self.source_oracle_id,
            "source_commander_designation_id": (
                self.source_commander_designation_id
            ),
            "source_controller": self.source_controller,
            "source_owner": self.source_owner,
            "source_types": list(self.source_types),
            "source_subtypes": list(self.source_subtypes),
            "source_supertypes": list(self.source_supertypes),
            "source_colors": list(self.source_colors),
            "source_keywords": list(self.source_keywords),
            "source_is_commander": self.source_is_commander,
            "source_toxic_value": self.source_toxic_value,
            "target": self.target,
            "target_kind": self.target_kind,
            "target_object_id": self.target_object_id,
            "target_logical_object_id": self.target_logical_object_id,
            "target_controller": self.target_controller,
            "target_types": list(self.target_types),
            "target_subtypes": list(self.target_subtypes),
            "player": self.target if self.target_kind == "player" else None,
            "amount": self.dealt_amount,
            "assigned_amount": self.assigned_amount,
            "prevented_amount": self.prevented_amount,
            "combat": self.combat,
            "damage_step": self.damage_step,
            "first_strike_step": self.first_strike_step,
            "unpreventable": self.unpreventable,
            "applied_effects": list(self.applied_effects),
        }


@dataclass(frozen=True, slots=True)
class PreparedDamageBatch:
    events: tuple[ReplaceableEvent, ...]
    effects: tuple[ReplacementEffect, ...]
    journal: tuple[ReplacementSelection, ...]
    result_events: tuple[ReplaceableEvent, ...] = ()
    result_effects: tuple[ReplacementEffect, ...] = ()
    result_journal: tuple[ReplacementSelection, ...] = ()
    modifier_plan: DamageModifierCommitPlan = DamageModifierCommitPlan()
    aftermath: PreparedPreventionAftermath = PreparedPreventionAftermath()
    consumed_selections: int = 0


@dataclass(frozen=True, slots=True)
class DamageLifeGain:
    player: str
    source: str
    amount: int


@dataclass(frozen=True, slots=True)
class PreventionAppliedEvent:
    effect_id: str
    source_id: str
    prevented_amount: int
    damage_event_ids: tuple[str, ...]
    prevented_source_controllers: tuple[str, ...] = ()
    affected_players: tuple[str, ...] = ()
    affected_permanents: tuple[str, ...] = ()
    triggered_ability: PreventionTriggeredAbility | None = None

    def semantic_context(self) -> dict[str, Any]:
        return {
            "effect_id": self.effect_id,
            "source": self.source_id,
            "prevented_amount": self.prevented_amount,
            "damage_event_ids": list(self.damage_event_ids),
            "prevented_source_controllers": list(
                self.prevented_source_controllers
            ),
            "affected_players": list(self.affected_players),
            "affected_permanents": list(self.affected_permanents),
        }

    def trigger_occurrence(self) -> PreventionTriggerOccurrence | None:
        if self.triggered_ability is None:
            return None
        return PreventionTriggerOccurrence(
            ability=self.triggered_ability,
            effect_id=self.effect_id,
            prevented_amount=self.prevented_amount,
            damage_event_ids=self.damage_event_ids,
            prevented_source_controllers=self.prevented_source_controllers,
        )


@dataclass(frozen=True, slots=True)
class DamageBatchResult:
    events: tuple[DamageEvent, ...]
    changed_objects: tuple[str, ...]
    changed_players: tuple[str, ...]
    lifelink_gains: tuple[DamageLifeGain, ...]
    event_batch_id: str
    result_events: tuple[DamageResultRecord, ...] = ()
    prevention_events: tuple[PreventionAppliedEvent, ...] = ()
    aftermath_events: tuple[PreventionAftermathEvent, ...] = ()
    nested_damage_results: tuple["DamageBatchResult", ...] = ()
    counter_occurrences: tuple[CounterPlacementOccurrence, ...] = ()
    ring_trigger_items: tuple[StackItem, ...] = ()
    combat_prevention_draws: tuple[QueuedDraw, ...] = ()
    combat_prevention_tokens: tuple[CombatPreventionTokenRequest, ...] = ()
    first_own_turn_loss_player: str | None = None
    excess: tuple[RecipientExcessDamage, ...] = ()

    @property
    def dealt_amount(self) -> int:
        return sum(event.dealt_amount for event in self.events)


@dataclass(frozen=True, slots=True)
class _CanonicalDamageTransactionPort(DamageTransactionPort):
    host: DamageHost
    discover: Callable[[DamageBatchResult], None] | None = None

    def with_counter_prevention(self, prepared):
        from .counter_prevention import projected_counter_prevention_host
        return _CanonicalDamageTransactionPort(projected_counter_prevention_host(self.host, prepared))

    def with_damage_results(self, results, modifiers):
        return _projected_damage_port(
            self.host, plan_damage_result_commit(self.host, results), modifiers,
        )

    def with_prepared_damage(self, prepared):
        if not isinstance(prepared, PreparedDamageBatch) or not prepared.aftermath.in_damage_results:
            raise DamageError("Projected damage requires a prepared current damage batch")
        from .counter_prevention import projected_counter_prevention_host, validate_counter_prevention_snapshot

        _materialized_damage_events(self.host, prepared)
        validate_damage_replacement_journals(prepared)
        _validate_damage_result_life_snapshot(self.host, prepared)
        validate_counter_prevention_snapshot(self.host, prepared)
        validate_damage_modifier_plan(self.host, prepared.modifier_plan)
        result_host = projected_counter_prevention_host(self.host, prepared.aftermath.counter_removals)
        plan = _plan_batch_damage_results(result_host, prepared)
        validate_prevention_aftermath(self.host, prepared.aftermath, result_records=plan.records)
        modifiers = project_damage_modifier_snapshot(self.modifier_snapshot(), prepared.modifier_plan)
        port = _projected_damage_port(result_host, plan, modifiers)
        return _project_nested_damage(port, prepared.aftermath)

    def modifier_snapshot(self):
        return damage_modifier_snapshot(self.host)

    def recipient(
        self,
        ref: str,
        *,
        actor: str,
    ) -> DamageRecipientSnapshot:
        return recipient_snapshot(self.host, ref, actor=actor)

    def prepare(
        self,
        proposals: Sequence[DamageProposal],
        *,
        selections: Sequence[str | None | Mapping[str, object]],
        sources: Sequence[object] | None,
        source_zones: Mapping[str, str] | None,
        modifier_snapshot: DamageModifierSnapshot,
        aftermath_depth: int,
        aftermath_effect_chain: tuple[str, ...],
        require_all_selections: bool = True,
    ) -> PreparedDamageTransaction:
        return prepare_damage_batch(
            self.host,
            proposals,
            selections=selections,
            sources=(None if sources is None else tuple(
                self.host.state.cards.get(source.object_id, source) for source in sources)),
            source_zones=source_zones,
            modifier_snapshot=modifier_snapshot,
            aftermath_depth=aftermath_depth,
            aftermath_effect_chain=aftermath_effect_chain,
            require_all_selections=require_all_selections,
        )

    def commit(
        self,
        prepared: PreparedDamageTransaction,
    ) -> DamageTransactionResult:
        if not isinstance(prepared, PreparedDamageBatch):
            raise DamageError(
                "Nested damage lost its canonical prepared value"
            )
        if self.discover is not None:
            # Reuse the outer transaction and its pending trigger batch.
            return _commit_damage_batch(self.host, prepared, True, False, self.discover)
        return commit_prepared_damage_batch(self.host, prepared)


if TYPE_CHECKING:
    from .rules.combat_prevention_tokens import CombatPreventionTokenRequest


_DAMAGE_REASON_FIELD = "".join(("rea", "son"))


def damage_proposal(
    host: DamageHost,
    *,
    proposal_id: str,
    actor: str,
    source_ref: str | None,
    target: str,
    amount: int,
    combat: bool,
    reason: str,
    unpreventable: bool = False,
    damage_step: int | None = None,
    first_strike_step: bool = False,
    source_override: DamageSourceSnapshot | None = None,
) -> DamageProposal:
    if source_override is not None and not isinstance(
        source_override, DamageSourceSnapshot
    ):
        raise DamageError("Damage source overrides must be typed LKI snapshots")
    return DamageProposal(
        proposal_id=proposal_id,
        source=(
            source_override
            if source_override is not None
            else source_snapshot(host, source_ref, controller=actor, combat=combat)
        ),
        recipient=recipient_snapshot(host, target, actor=actor),
        effect_controller=None if combat else actor,
        amount=amount,
        combat=combat,
        reason=reason,
        unpreventable=unpreventable,
        damage_step=damage_step,
        first_strike_step=first_strike_step,
    )


@characteristic_read_method
def combat_damage_proposals(
    host: DamageHost,
    assignments: Sequence[Mapping[str, Any]],
    *,
    damage_step_id: str | None = None,
    replacement_event_ids: Sequence[str] = (),
) -> tuple[DamageProposal, ...]:
    """Materialize current combat assignments as immutable damage proposals."""

    try:
        canonical = canonical_combat_assignment_values(assignments)
        replacement_ids = replacement_event_identity_values(
            replacement_event_ids
        )
    except CombatDamageAssignmentError as exc:
        raise DamageError(str(exc)) from exc

    proposals: list[DamageProposal] = []
    sources_by_ref = {}
    for card in host.state.cards.values():
        sources_by_ref.setdefault(card.ref, card)
    source_facts = {}
    recipient_facts = {}
    event_index = 0
    for original_index, assignment in canonical:
        source_ref = assignment.source
        target = assignment.target
        amount = assignment.amount
        source = sources_by_ref.get(source_ref)
        if source is None:
            raise DamageError(f"Unknown damage source {source_ref}")
        if amount == 0:
            # CR 120.8: zero produces no event or replacement window.
            continue
        if source.zone != "battlefield":
            with release_characteristic_reads(host):
                host._log(
                    source.controller,
                    "combat.damage.no_source",
                    (
                        f"{source.ref} assigned no combat damage because "
                        "it was no longer on the battlefield."
                    ),
                    {"source": source.ref, "target": target, "amount": amount},
                    importance=1,
                )
            continue
        if not host._combat_damage_target_exists(target):
            with release_characteristic_reads(host):
                host._log(
                    source.controller,
                    "combat.damage.no_target",
                    (
                        f"{source.ref} assigned no combat damage; {target} "
                        "was no longer a legal damage recipient."
                    ),
                    {"source": source.ref, "target": target, "amount": amount},
                    importance=1,
                )
            continue
        if replacement_ids and event_index >= len(replacement_ids):
            raise DamageError("Combat replacement event identity count is stale")
        if source_ref not in source_facts:
            source_facts[source_ref] = source_snapshot(
                host, source.ref, controller=source.controller, source_card=source, combat=True,
            )
        source_value = source_facts[source_ref]
        recipient_key = (source.controller, target)
        if recipient_key not in recipient_facts:
            recipient_facts[recipient_key] = recipient_snapshot(host, target, actor=source.controller)
        recipient_value = recipient_facts[recipient_key]
        recipient_identity = (
            recipient_value.logical_object_id
            if recipient_value.logical_object_id is not None
            else f"player:{recipient_value.ref}"
        )
        proposals.append(
            DamageProposal(
                proposal_id=(
                    replacement_ids[event_index]
                    if replacement_ids
                    else (
                        combat_damage_event_identity(
                            damage_step_id=damage_step_id,
                            source_logical_object_id=(
                                source_value.logical_object_id
                            ),
                            recipient_logical_object_id=recipient_identity,
                            amount=amount,
                        )
                        if damage_step_id is not None
                        else (
                            f"damage.combat:{host.state.revision}:"
                            f"{host.state.event_sequence + 1}:{original_index}"
                        )
                    )
                ),
                source=source_value,
                recipient=recipient_value,
                amount=amount,
                combat=True,
                reason="combat damage",
                damage_step=host.state.combat.damage_step_index + 1,
                first_strike_step=host.state.combat.first_strike_step,
            )
        )
        event_index += 1
    if replacement_ids and event_index != len(replacement_ids):
        raise DamageError("Combat replacement event identity count is stale")
    return tuple(proposals)


def _protection_prevention_effects(
    host: DamageHost,
    proposals: Sequence[DamageProposal],
) -> tuple[ReplacementEffect, ...]:
    from .replacement.damage_redirection import protection_identity
    from .rules.extra_turn_player_protection import (
        protection_from_player_damage_verdict_for_player,
    )
    from .semantic_runtime.player_target_protection import player_protection_verdict_for_damage

    effects: dict[str, ReplacementEffect] = {}
    for proposal in proposals:
        recipient = proposal.recipient
        source = proposal.source
        protected = False
        if recipient.kind == "player":
            verdict = player_protection_verdict_for_damage(host, recipient.ref, source)
            if verdict is not ProtectionVerdict.BLOCKED:
                extra_verdict = protection_from_player_damage_verdict_for_player(
                    host, recipient.ref, source
                )
                if extra_verdict is ProtectionVerdict.BLOCKED or (
                    extra_verdict is ProtectionVerdict.UNRESOLVED
                    and verdict is ProtectionVerdict.ALLOWED
                ):
                    verdict = extra_verdict
            if verdict is ProtectionVerdict.UNRESOLVED:
                raise DamageError("Damage recipient has unresolved protection semantics")
            protected = verdict is ProtectionVerdict.BLOCKED
        else:
            assert recipient.object_id is not None
            card = host.state.cards.get(recipient.object_id)
            if card is not None:
                verdict = protection_verdict_for_damage(host._effective_card_data(card), source)
                if verdict is ProtectionVerdict.UNRESOLVED:
                    raise DamageError(
                        "Damage recipient has unresolved protection semantics"
                    )
                protected = verdict is ProtectionVerdict.BLOCKED
        if not protected:
            continue
        effect_id, source_id = protection_identity(recipient.ref, recipient.object_id, source.ref)
        effects[effect_id] = ReplacementEffect(
            effect_id=effect_id,
            source_id=source_id,
            event_kind="damage",
            replacement_class=ReplacementClass.OTHER,
            conditions={
                "amount": {"not_in": [0]},
                "source": {"eq": source.ref},
                "target": {"eq": recipient.ref},
            },
            operations=({"op": "prevent"},),
            label=f"Protection prevents damage to {recipient.ref}",
        )
    return tuple(effects[key] for key in sorted(effects))


def _prepare_damage_result_batch(host, events, *, damage_effects, sources, source_zones, selections):
    from .semantic_runtime.counter_replacements import collect_counter_placement_replacement_effects
    from .semantic_runtime.damage_results import collect_damage_result_replacement_effects

    result_effects = (
        *collect_damage_result_replacement_effects(
            host,
            sources=sources,
            source_zones=source_zones,
        ),
        *collect_counter_placement_replacement_effects(
            host,
            sources=sources,
            source_zones=source_zones,
        ),
    )
    try:
        from .semantic_runtime.counter_permissions import collect_counter_permissions

        gain_permissions = collect_life_gain_permissions(host, sources=sources, source_zones=source_zones)
        requests = (
            prevention_aftermath_requests(host, events, effects=damage_effects, in_damage_results=True)
            if getattr(host.state, DAMAGE_PREVENTION_RESULT_VERSION_FIELD, None) == 1 else None
        )
        immediate_results = (
            prevention_result_events(host, requests, gain_permissions)
            if requests is not None else ()
        )
        result_progress = prepare_damage_results(
            host,
            coalesce_redirected_damage(events),
            effects=result_effects,
            gain_permissions=gain_permissions,
            prevention_results=immediate_results,
            counter_permissions=collect_counter_permissions(host,sources=sources,source_zones=source_zones),
            selections=selections,
            require_all_selections=False,
        )
    except (DamageResultError, ReplacementEffectError) as exc:
        raise DamageError(str(exc)) from exc
    if result_progress.pending is not None:
        raise ReplacementChoiceRequired(
            batch=ReplacementEventBatch(
                batch_id=result_progress.batch_id,
                events=result_progress.events,
                apnap_order=tuple(host.apnap_order()),
                journal=result_progress.journal,
            ),
            effects=result_effects,
            pending=result_progress.pending,
        )
    return result_progress, requests


def _validate_modifier_turn(host, snapshot):
    from .damage_modifier_state import DamageModifierDuration

    for modifier in (*snapshot.shields, *snapshot.redirections):
        turn = host.state.turn_sequence
        if (modifier.created_turn_sequence > turn
                or (modifier.duration == DamageModifierDuration.UNTIL_END_OF_TURN
                    and modifier.created_turn_sequence != turn)):
            raise DamageError("Damage modifier outside its active turn")


@dataclass(frozen=True, slots=True)
class ExcessRoute:
    """One causing instruction, identified before replacement choices."""
    proposal_id: str
    destination: DamageRecipientSnapshot
    spill_id: str | None = None
    spill_amount: int | None = None


def _route_excess(host, proposals, route):
    """Plan independent splits against the same unsplit occurrence."""
    routes = (route,) if isinstance(route, ExcessRoute) else tuple(route)
    by_id = {hit.proposal_id: hit for hit in proposals}
    if len(by_id) != len(proposals):
        raise DamageError("Duplicate excess damage proposal")
    splits = {}
    reserved = set(by_id)
    routed = {}
    for instruction in routes:
        if not isinstance(instruction, ExcessRoute):
            raise DamageError("Expected an excess route")
        hit = by_id.get(instruction.proposal_id)
        if hit is None or hit.combat or hit.recipient.kind != "permanent":
            raise DamageError("Excess routing requires a unique noncombat permanent hit")
        rows = routed.setdefault(hit.proposal_id, [])
        if any(row.destination == instruction.destination for row in rows):
            raise DamageError("Duplicate excess route")
        rows.append(instruction)

    # Validate every division against the same unsplit occurrence.
    groups = {}
    for hit in proposals:
        if hit.proposal_id in routed:
            groups.setdefault(hit.recipient.object_id, []).append(hit)
    for hits in groups.values():
        first = hits[0]
        rows = [row for hit in hits for row in routed[hit.proposal_id]]
        divided = any(row.spill_amount is not None for row in rows)
        if not divided and (any(hit.source != first.source for hit in hits)
                            or any(row.destination != rows[0].destination for row in rows)):
            raise DamageError("Shared excess requires a division choice")
        excess, required_touch = _recipient_excess(host, proposals, first)
        budget = min(sum(hit.amount for hit in hits), excess)
        for hit in reversed(hits):
            parts = routed[hit.proposal_id]
            if len(parts) > 1:
                # Stable branch identities determine replacement replay order.
                if any(type(row.spill_id) is not str or not row.spill_id.strip()
                       or type(row.spill_amount) is not int or row.spill_amount <= 0
                       for row in parts):
                    raise DamageError("Each excess destination needs a positive division and event ID")
                parts.sort(key=lambda row: row.spill_id)
            remaining = hit.amount
            overflow = []
            for row in parts:
                spill = row.spill_amount if divided else min(remaining, budget)
                if type(spill) is not int or not 0 <= spill <= min(remaining, budget):
                    raise DamageError("Invalid excess division")
                branch = _excess_branch(host, hit, row, reserved, spill)
                if branch is not None:
                    overflow.append(branch)
                remaining -= spill
                budget -= spill
            retained = (replace(hit, amount=remaining),) if remaining else ()
            splits[hit.proposal_id] = (*retained, *overflow)
        if budget:
            raise DamageError("Incomplete excess division")
        # A split cannot derive its budget from a lethal point it moved
        # elsewhere. Unrouted peers and retained original hits both count.
        if required_touch and not any(
            identity not in splits or any(part.proposal_id == identity for part in splits[identity])
            for identity in required_touch
        ):
            raise DamageError("Excess division must retain lethal deathtouch damage")
    return tuple(part for hit in proposals for part in splits.get(hit.proposal_id, (hit,)))


def _recipient_excess(host, proposals, hit):
    from .deathtouch import source_has_deathtouch
    from .excess_damage import ExcessThreshold

    target = hit.recipient
    peers = [p for p in proposals if p.recipient.object_id == target.object_id and p.amount]
    if any(p.recipient != target for p in peers):
        raise DamageError("Inconsistent simultaneous recipient snapshots")
    try:
        threshold = ExcessThreshold.capture(host, target.object_id, target.logical_object_id)
    except ValueError as exc:
        raise DamageError(str(exc)) from exc
    touch = {p.proposal_id for p in peers if source_has_deathtouch(p.source)}
    total = sum(p.amount for p in peers)
    excess = threshold.excess(total, bool(touch))
    if excess is None:
        raise DamageError("Excess routing requires a damageable permanent")
    # Reuse the same native multitype threshold for the counterfactual.
    if touch and excess == threshold.excess(total, False):
        touch.clear()
    return excess, touch


def _excess_branch(host, hit, route, reserved, spill):
    target = hit.recipient
    destination = route.destination
    for recipient in (target, destination):
        if recipient_snapshot(host, recipient.ref, actor=hit.source.controller) != recipient:
            raise DamageError("Stale excess damage recipient")
    if target == destination:
        raise DamageError("Excess requires a different destination")
    if not spill:
        return None
    spill_id = route.spill_id if route.spill_id is not None else f"{hit.proposal_id}:excess"
    if type(spill_id) is not str or not spill_id.strip():
        raise DamageError("Excess damage requires a nonempty event ID")
    if spill_id in reserved:
        raise DamageError("Duplicate excess damage event")
    reserved.add(spill_id)
    return replace(hit, proposal_id=spill_id, recipient=destination, amount=spill)


@characteristic_read_method
def prepare_damage_batch(
    host: DamageHost,
    proposals: Sequence[DamageProposal],
    *,
    selections: Sequence[str | None | Mapping[str, Any]] = (),
    sources: Sequence[Any] | None = None,
    source_zones: Mapping[str, str] | None = None,
    modifier_snapshot: DamageModifierSnapshot | None = None,
    aftermath_depth: int = 0,
    aftermath_effect_chain: tuple[str, ...] = (),
    require_all_selections: bool = True,
    excess_route: ExcessRoute | Sequence[ExcessRoute] | None = None,
) -> PreparedDamageBatch:
    """Resolve CR 120.4a-c damage and results before mutation."""

    current_modifiers = modifier_snapshot or damage_modifier_snapshot(host)
    _validate_modifier_turn(host, current_modifiers)
    if excess_route is not None:
        proposals = _route_excess(host, proposals, excess_route)
    nonzero = tuple(proposal for proposal in proposals if proposal.amount > 0)
    if not nonzero:
        if selections and require_all_selections:
            raise DamageError(
                "Replacement selections were supplied without damage"
            )
        # An empty damage batch is still prepared and committed through the
        # same atomic boundary. Pin the durable modifier state so commit can
        # distinguish a legitimate zero-event batch from a stale/default
        # PreparedDamageBatch assembled outside this function.
        try:
            modifier_plan = plan_damage_modifier_commit(
                host, (), snapshot=current_modifiers
            )
        except DamageModifierError as exc:
            raise DamageError(str(exc)) from exc
        return PreparedDamageBatch(
            events=(),
            effects=(),
            journal=(),
            modifier_plan=modifier_plan,
        )

    # Imported lazily to keep the immutable event model independent from the
    # CardProgram runtime registry that lowers ambient battlefield abilities.
    from .semantic_runtime.damage_replacements import (
        collect_damage_replacement_effects,
    )
    from .rules.combat_prevention_draw import combat_prevention_draw_replacements
    from .semantic_runtime.target_combat_damage_multiplier import collect_target_combat_damage_multipliers
    from .effect_runtime.replacement_shields import mirror_strike_replacement_effects

    permission = collect_damage_prevention_permissions(host,sources=sources,source_zones=source_zones)
    nonzero = tuple(replace(proposal,unpreventable=proposal.unpreventable or permission.unpreventable(
        proposal.source,combat=proposal.combat)) for proposal in nonzero)
    ambient = tuple(collect_damage_replacement_effects(
        host, sources=sources, source_zones=source_zones,
    ))
    effects = (
        *ambient,
        *collect_damage_modifier_effects(
            host, snapshot=current_modifiers, proposals=nonzero, ambient=ambient,
        ),
        *collect_shield_counter_effects(host),
        *combat_prevention_draw_replacements(host, nonzero),
        *collect_target_combat_damage_multipliers(host),
        *mirror_strike_replacement_effects(host, nonzero),
    )
    scoped_redirection_ids = frozenset(
        redirect.effect_id for redirect in current_modifiers.redirections
        if redirect.chosen_source_scope_version is not None
    )
    protection_proposals = protection_proposals_for_redirection(
        host, nonzero, effects, scoped_redirection_ids=scoped_redirection_ids,
    )
    effects = (*effects, *_protection_prevention_effects(host, protection_proposals))
    from .rules.first_combat_outcomes import seal_combat_source_power

    events = tuple(seal_combat_source_power(
        host, proposal.event(), effect_controller=proposal.effect_controller,
    ) for proposal in nonzero)
    if effects:
        damage_progress = advance_replacement_batch(
            ReplacementEventBatch(
                batch_id=(
                    f"replacement:damage:{host.state.revision}:"
                    f"{host.state.event_sequence + 1}"
                ),
                events=events,
                apnap_order=tuple(host.apnap_order()),
            ),
            effects,
            selections=selections,
            require_all_selections=False,
        )
        if damage_progress.pending is not None:
            raise ReplacementChoiceRequired(
                batch=damage_progress.batch,
                effects=effects,
                pending=damage_progress.pending,
            )
        events = damage_progress.batch.events
        damage_journal = damage_progress.batch.journal
        consumed = damage_progress.consumed_selections
    else:
        damage_journal = ()
        consumed = 0

    result_progress, requests = _prepare_damage_result_batch(
        host, events, damage_effects=effects, sources=sources, source_zones=source_zones,
        selections=tuple(selections[consumed:]),
    )
    aftermath_selection_offset = (
        consumed + result_progress.consumed_selections
    )
    from .damage_aftermath_preparation import prepare_damage_aftermath
    modifier_plan, aftermath = prepare_damage_aftermath(host, events, effects, current_modifiers,
        damage_port=_CanonicalDamageTransactionPort(host),
        selections=tuple(selections[aftermath_selection_offset:]), sources=sources, source_zones=source_zones,
        depth=aftermath_depth, effect_chain=aftermath_effect_chain,
        requests=requests, prepared_results=result_progress, require_all_selections=require_all_selections)
    return PreparedDamageBatch(
        events=events,
        effects=tuple(effects),
        journal=tuple(damage_journal),
        result_events=result_progress.events,
        result_effects=result_progress.effects,
        result_journal=result_progress.journal,
        modifier_plan=modifier_plan,
        aftermath=aftermath,
        consumed_selections=(
            aftermath_selection_offset + aftermath.consumed_selections
        ),
    )


def _permanent_result_plan(
    host: DamageHost,
    event: ReplaceableEvent,
    amount: int,
) -> tuple[Any, set[str]]:
    object_id = str(event.payload.get("target_object_id") or "")
    card = host.state.cards.get(object_id)
    if card is None or card.zone != "battlefield" or card.phased_out:
        raise DamageError("Damage recipient is no longer on the battlefield")
    if card.logical_object_id != str(
        event.payload.get("target_logical_object_id") or ""
    ):
        raise DamageError("Damage recipient changed object identity")
    data = host._effective_card_data(card)
    card_types, _subtypes, _supertypes = host._type_parts(
        str(data.get("type_line") or "")
    )
    damageable = damageable_types(card_types)
    if not damageable:
        raise DamageError(
            f"Damage cannot be dealt to {card.ref}; it is not damageable"
        )
    if amount < 0:
        raise DamageError("Resolved damage cannot be negative")
    return card, damageable


def apply_damage_results_to_permanent(
    host: DamageHost,
    card: Any,
    amount: int,
    *,
    source_keywords: Sequence[str] = (),
) -> dict[str, Any]:
    """Commit the represented CR 120.3 permanent results at one owner."""

    if type(amount) is not int:
        raise DamageError("Damage must be an integer")
    damage = amount
    if damage < 0:
        raise DamageError("Damage cannot be negative")
    data = host._effective_card_data(card)
    card_types, _subtypes, _supertypes = host._type_parts(
        str(data.get("type_line") or "")
    )
    damageable = damageable_types(card_types)
    if not damageable:
        raise DamageError(
            f"Damage cannot be dealt to {card.ref}; it is not a Battle, "
            "creature, or planeswalker"
        )
    keywords = set(_normalized_keywords(source_keywords))
    result: dict[str, Any] = {
        "amount": damage,
        "types": sorted(damageable),
    }
    if damage == 0:
        return result
    counter_changes: list[CounterChange] = []
    mark_damage = 0
    mark_deathtouch = False
    if "creature" in card_types:
        try:
            mark_deathtouch = deathtouch_damage_result_applies(
                amount=damage,
                source_keywords=source_keywords,
                target_types=card_types,
            )
        except DeathtouchError as exc:
            raise DamageError(str(exc)) from exc
        if keywords.intersection({"infect", "wither"}):
            counter_changes.append(
                CounterChange(
                    subject_kind="permanent",
                    subject_id=card.object_id,
                    counter_name="-1/-1",
                    amount=damage,
                    expected_zone=card.zone,
                    expected_logical_object_id=card.logical_object_id,
                )
            )
            result["minus_one_counters"] = damage
        else:
            mark_damage = damage
            result["marked_damage"] = damage
    for card_type, counter_name, result_name in (
        ("planeswalker", "loyalty", "loyalty_removed"),
        ("battle", "defense", "defense_removed"),
    ):
        if card_type not in card_types:
            continue
        counter_changes.append(
            CounterChange(
                subject_kind="permanent",
                subject_id=card.object_id,
                counter_name=counter_name,
                amount=-damage,
                expected_zone=card.zone,
                expected_logical_object_id=card.logical_object_id,
            )
        )
    try:
        transitions = commit_counter_changes(
            host, plan_counter_changes(host, tuple(counter_changes))
        )
    except CounterStateError as exc:
        raise DamageError(str(exc)) from exc
    for transition in transitions:
        if transition.counter_name == "loyalty":
            result["loyalty_removed"] = -transition.applied_delta
        elif transition.counter_name == "defense":
            result["defense_removed"] = -transition.applied_delta
            if transition.before > 0 and transition.after == 0:
                host._queue_siege_defeated_trigger(card)
    if "creature" in card_types:
        card.deathtouch_damage = (
            card.deathtouch_damage or mark_deathtouch
        )
        card.marked_damage += mark_damage
    return result


def _event_result(event: ReplaceableEvent) -> tuple[int, int, int]:
    proposed = int(event.payload.get("proposed_amount", -1))
    amount = int(event.payload.get("amount", -1))
    prevented = int(event.payload.get("prevented", 0))
    minimum = 0 if DAMAGE_SPLIT_ORIGIN in event.payload else 1
    if proposed < minimum or amount < 0 or prevented < 0:
        raise DamageError("Resolved damage event produced invalid amounts")
    return proposed, amount, prevented


def _final_event(
    event: ReplaceableEvent,
    *,
    proposed: int,
    dealt: int,
    prevented: int,
) -> DamageEvent:
    payload = event.payload
    target_kind = str(payload.get("target_kind") or "")
    if target_kind not in {"player", "permanent"}:
        raise DamageError("Resolved damage event lost its recipient kind")
    try:
        physical=(PhysicalCommanderDamageIdentities.from_dict(payload['source_physical_commander_identities'])
            if 'source_physical_commander_identities' in payload else None)
        source_state=damage_source_state_from_context(payload)
    except (ValueError,TypeError) as exc:raise DamageError(str(exc)) from exc
    return DamageEvent(
        **source_state,
        source_physical_commander_identities=physical,
        source=str(payload.get("source") or ""),
        source_object_id=str(payload.get("source_object_id") or ""),
        source_logical_object_id=str(
            payload.get("source_logical_object_id") or ""
        ),
        source_zone=str(payload.get("source_zone") or "unknown"),
        source_oracle_id=(
            str(payload["source_oracle_id"])
            if payload.get("source_oracle_id") is not None
            else None
        ),
        source_commander_designation_id=(
            str(payload["source_commander_designation_id"])
            if payload.get("source_commander_designation_id") is not None
            else None
        ),
        source_controller=str(payload.get("source_controller") or ""),
        source_owner=str(payload.get("source_owner") or ""),
        source_types=tuple(str(value) for value in payload.get("source_types", ())),
        source_subtypes=tuple(
            str(value) for value in payload.get("source_subtypes", ())
        ),
        source_supertypes=tuple(
            str(value) for value in payload.get("source_supertypes", ())
        ),
        source_colors=tuple(
            str(value) for value in payload.get("source_colors", ())
        ),
        source_keywords=tuple(
            str(value) for value in payload.get("source_keywords", ())
        ),
        source_is_commander=bool(payload.get("source_is_commander")),
        target=str(payload.get("target") or ""),
        target_kind=target_kind,  # type: ignore[arg-type]
        target_object_id=(
            str(payload["target_object_id"])
            if payload.get("target_object_id") is not None
            else None
        ),
        target_logical_object_id=(
            str(payload["target_logical_object_id"])
            if payload.get("target_logical_object_id") is not None
            else None
        ),
        target_controller=(
            str(payload["target_controller"])
            if payload.get("target_controller") is not None
            else None
        ),
        target_types=tuple(
            str(value) for value in payload.get("target_types", ())
        ),
        target_subtypes=tuple(
            str(value) for value in payload.get("target_subtypes", ())
        ),
        assigned_amount=proposed,
        dealt_amount=dealt,
        prevented_amount=prevented,
        combat=bool(payload.get("combat")),
        damage_step=(
            int(payload["damage_step"])
            if payload.get("damage_step") is not None
            else None
        ),
        first_strike_step=bool(payload.get("first_strike_step")),
        unpreventable=bool(payload.get("unpreventable")),
        applied_effects=event.applied_effects,
        split_origin=payload.get(DAMAGE_SPLIT_ORIGIN),
        source_toxic_value=(
            int(payload["source_toxic_value"])
            if payload.get("source_toxic_value") is not None
            else None
        ),
    )


def _log_replacement_journal(
    host: DamageHost,
    prepared: PreparedDamageBatch,
) -> None:
    effects = {effect.effect_id: effect for effect in prepared.effects}
    events = {event.event_id: event for event in prepared.events}
    for selection in prepared.journal:
        selected_id = str(selection.effect_id or "")
        if selected_id.startswith("decline:"):
            continue
        effect = effects.get(selected_id)
        event = events.get(selection.event_id)
        if effect is None or event is None:
            raise DamageError(
                "Damage replacement journal does not match its snapshot"
            )
        host._log(
            None,
            "replacement.apply",
            f"{effect.source_id} modified a damage event.",
            {
                "source": effect.source_id,
                "effect_id": effect.effect_id,
                "damage_source": event.payload.get("source"),
                "target": event.payload.get("target"),
                "proposed": event.payload.get("proposed_amount"),
                "dealt": event.payload.get("amount"),
                "prevented": event.payload.get("prevented"),
            },
            importance=2,
        )


def _prevention_applied_events(
    host: DamageHost,
    prepared: PreparedDamageBatch,
) -> tuple[PreventionAppliedEvent, ...]:
    from .rules.static_prevention_trigger import applied_static_prevention_trigger

    effects = {effect.effect_id: effect for effect in prepared.effects}
    shield_triggers = {
        shield.effect_id: shield.triggered_ability
        for shield in host.state.damage_prevention_shields
        if shield.triggered_ability is not None
    }
    amounts: dict[str, int] = {}
    event_ids: dict[str, list[str]] = {}
    source_controllers: dict[str, set[str]] = {}
    affected_players: dict[str, set[str]] = {}
    affected_permanents: dict[str, set[str]] = {}
    for event in prepared.events:
        by_effect = event.payload.get("prevention_applied") or {}
        if not isinstance(by_effect, Mapping):
            raise DamageError(
                "Resolved damage prevention journal is malformed"
            )
        for effect_id, raw_amount in by_effect.items():
            key = str(effect_id)
            if key not in effects or type(raw_amount) is not int or raw_amount < 0:
                raise DamageError(
                    "Resolved damage prevention journal is stale"
                )
            if raw_amount == 0:
                continue
            amounts[key] = amounts.get(key, 0) + raw_amount
            event_ids.setdefault(key, []).append(event.event_id)
            controller = str(event.payload.get("source_controller") or "")
            if not controller:
                raise DamageError(
                    "Resolved damage prevention lost source-controller LKI"
                )
            source_controllers.setdefault(key, set()).add(controller)
            target = str(event.payload.get("target") or "")
            target_kind = str(event.payload.get("target_kind") or "")
            if not target or target_kind not in {"player", "permanent"}:
                raise DamageError(
                    "Resolved damage prevention lost affected-subject identity"
                )
            destination = (
                affected_players
                if target_kind == "player"
                else affected_permanents
            )
            destination.setdefault(key, set()).add(target)
    result = tuple(
        PreventionAppliedEvent(
            effect_id=effect_id,
            source_id=effects[effect_id].source_id,
            prevented_amount=amounts[effect_id],
            damage_event_ids=tuple(sorted(event_ids[effect_id])),
            prevented_source_controllers=tuple(
                sorted(source_controllers[effect_id])
            ),
            affected_players=tuple(
                sorted(affected_players.get(effect_id, set()))
            ),
            affected_permanents=tuple(
                sorted(affected_permanents.get(effect_id, set()))
            ),
            triggered_ability=(shield_triggers.get(effect_id)
                               or applied_static_prevention_trigger(host, effects[effect_id])),
        )
        for effect_id in sorted(amounts)
    )
    try:
        for event in result:
            occurrence = event.trigger_occurrence()
            if occurrence is not None:
                occurrence.runtime_effects()
    except PreventionTriggerError as exc:
        raise DamageError(str(exc)) from exc
    return result


def _materialized_damage_events(host: DamageHost, prepared: PreparedDamageBatch) -> list[DamageEvent]:
    final_events: list[DamageEvent] = []
    for event in coalesce_redirected_damage(prepared.events):
        proposed, amount, prevented = _event_result(event)
        target_kind = str(event.payload.get("target_kind") or "")
        target = str(event.payload.get("target") or "")
        if target_kind == "player":
            if target not in host.active_seats:
                raise DamageError("Damage recipient is no longer in the game")
        elif target_kind == "permanent":
            _permanent_result_plan(host, event, amount)
        else:
            raise DamageError("Resolved damage event lost its recipient")
        final_events.append(
            _final_event(
                event,
                proposed=proposed,
                dealt=amount,
                prevented=prevented,
            )
        )
    return final_events


def _plan_batch_damage_results(host, prepared):
    has_results = any(
        int(event.payload.get("amount", 0)) > 0 or event.children
        for event in prepared.events
    )
    if has_results and not prepared.result_events:
        raise DamageError("Prepared damage is missing its result event batch")
    return plan_damage_result_commit(host, PreparedDamageResults(
        events=prepared.result_events,
        effects=prepared.result_effects,
        journal=prepared.result_journal,
    ))


def _validate_damage_result_life_snapshot(host, prepared):
    from .team import TeamLedger

    try:
        ledger = TeamLedger.read(host.state)
        for event in prepared.result_events:
            player = event.affected_player
            if player is None:
                continue
            before = event.payload.get("life_before")
            if type(before) is not int or before != ledger.value(host.state, player, "life"):
                raise DamageError("Prepared damage result life total changed before commit")
    except (KeyError, ValueError) as exc:
        raise DamageError("Invalid damage result life snapshot") from exc


def _projected_damage_port(host, plan, modifiers):
    result = project_damage_result_host(host, plan)
    result.state.damage_prevention_shields = list(modifiers.shields)
    result.state.damage_redirections = list(modifiers.redirections)
    return _CanonicalDamageTransactionPort(result)


def _project_nested_damage(port, aftermath):
    for instruction in aftermath.instructions:
        if instruction.nested_damage is not None:
            port = port.with_prepared_damage(instruction.nested_damage)
    return port


def commit_prepared_damage_batch(
    host: DamageHost,
    prepared: PreparedDamageBatch,
    *,
    log_replacements: bool = True,
    collect_excess: bool = False,
) -> DamageBatchResult:
    """Roll back the entire batch if an immediate prevention consequence fails."""
    if prepared.aftermath.instructions or prepared.aftermath.counter_removals:
        with host.transaction():
            return _commit_damage_batch(host, prepared, log_replacements, collect_excess)
    return _commit_damage_batch(host, prepared, log_replacements, collect_excess)


def _commit_damage_batch(host, prepared, log_replacements, collect_excess, discover=None):

    from .rules.combat_prevention_draw import combat_prevention_draws
    _validate_modifier_turn(host, damage_modifier_snapshot(host))

    try:
        draw_instructions = combat_prevention_draws(host, prepared.events)
    except (TypeError, ValueError) as exc:
        raise DamageError(str(exc)) from exc
    final_events = _materialized_damage_events(host, prepared)
    from .counter_prevention import projected_counter_prevention_host, commit_immediate_counter_prevention
    result_host = projected_counter_prevention_host(host, prepared.aftermath.counter_removals)
    try:
        # Damage-received dispatch needs the pre-marking threshold even when
        # the causing instruction has no explicit excess follow-up. Keep
        # collect_excess as a compatibility argument for existing callers.
        excess = committed_recipient_excess(result_host, final_events)
    except (TypeError, ValueError) as exc:
        raise DamageError(str(exc)) from exc
    try:
        result_plan = _plan_batch_damage_results(result_host, prepared)
    except (DamageResultError, ReplacementEffectError) as exc:
        raise DamageError(str(exc)) from exc

    validate_damage_replacement_journals(prepared)
    from .counter_prevention import validate_counter_prevention_snapshot
    validate_counter_prevention_snapshot(host, prepared)
    try:
        validate_damage_modifier_plan(host, prepared.modifier_plan)
    except DamageModifierError as exc:
        raise DamageError(str(exc)) from exc
    try:
        validate_prevention_aftermath(host, prepared.aftermath, result_records=result_plan.records)
        if prepared.aftermath.in_damage_results:
            _validate_damage_result_life_snapshot(host, prepared)
            if any(row.nested_damage is not None for row in prepared.aftermath.instructions):
                modifiers = project_damage_modifier_snapshot(damage_modifier_snapshot(host), prepared.modifier_plan)
                _project_nested_damage(_projected_damage_port(result_host, result_plan, modifiers), prepared.aftermath)
    except (PreventionAftermathError, DamageResultError, DamageModifierError) as exc:
        raise DamageError(str(exc)) from exc
    prevention_events = _prevention_applied_events(host, prepared)
    from .rules.combat_prevention_tokens import combat_prevention_token_requests

    try:
        token_instructions = combat_prevention_token_requests(host, prevention_events)
    except ValueError as exc:
        raise DamageError(str(exc)) from exc

    commander_updates: list[tuple[str, str, int]] = []
    history_events: list[DamageEvent] = []
    for final in final_events:
        if final.dealt_amount:
            history_events.append(final)
        if not (
            final.dealt_amount
            and final.target_kind == "player"
            and final.combat
            and final.source_is_commander
        ):
            continue
        try:
            commander_keys = commander_damage_keys(
                source_is_commander=final.source_is_commander,
                designation_id=final.source_commander_designation_id,
                oracle_id=final.source_oracle_id,
                identity_version=(
                    host.state.commander_damage_identity_version
                ),
                physical_identities=final.source_physical_commander_identities,
            )
        except CommanderIdentityError as exc:
            raise DamageError(str(exc)) from exc
        if not commander_keys:
            raise DamageError("Commander damage lost its source identity")
        commander_updates.extend((final.target,key,final.dealt_amount) for key in commander_keys)

    from .ring_triggers import ring_damage_stack_items
    ring_trigger_items = ring_damage_stack_items(host, final_events)
    from .rules.first_own_turn_life_loss import first_own_turn_loss_player_before_commit

    from .damage_prevention_aftermath import commit_prevention_mill
    commit_prevention_mill(host, prepared.events, prepared.effects)
    aftermath_prepared, counter_changed = commit_immediate_counter_prevention(host, prepared.aftermath)
    event_batch_id = hashlib.sha256(
            stable_json(
                sorted(event.event_id for event in prepared.events)
            ).encode("utf-8")
        ).hexdigest()
    if discover is not None:
        # CR 120.4b. Freeze the occurrence after immediate prevention but
        # before life, marks and counters. Admission waits for all results.
        discover(DamageBatchResult(
            events=tuple(final_events), event_batch_id=event_batch_id,
            changed_objects=(), changed_players=(), lifelink_gains=(),
            ring_trigger_items=ring_trigger_items, excess=excess,
        ))
    first_loss_player = first_own_turn_loss_player_before_commit(host)
    committed = commit_damage_result_plan(host, result_plan)
    try:
        commit_damage_modifier_plan(host, prepared.modifier_plan)
    except DamageModifierError as exc:
        raise DamageError(str(exc)) from exc
    try:
        aftermath = commit_prevention_aftermath(
            host,
            aftermath_prepared,
            damage_port=_CanonicalDamageTransactionPort(host, discover),
            result_records=committed.records,
        )
    except PreventionAftermathError as exc:
        raise DamageError(str(exc)) from exc
    changed_players = list(committed.changed_players)
    changed_objects = list((*committed.changed_objects, *counter_changed))
    changed_players.extend(aftermath.changed_players)
    changed_objects.extend(aftermath.changed_objects)
    for target, commander_key, amount in commander_updates:
        received = host.state.players[target].commander_damage_received
        received[commander_key] = received.get(commander_key, 0) + amount
        changed_players.append(target)
    for final in history_events:
        record_damage_turn_history(host, final)

    gains = [
        DamageLifeGain(
            player=str(record.player),
            source=str(record.source),
            amount=record.amount,
        )
        for record in committed.records
        if record.kind == "life.change"
        and record.direction == "gain"
        and record.cause == "lifelink"
        and record.amount > 0
        and record.player is not None
        and record.source is not None
    ]

    if log_replacements:
        _log_replacement_journal(host, prepared)
        from .damage_aftermath_preparation import log_damage_result_replacements

        log_damage_result_replacements(host, prepared)
    return DamageBatchResult(
        events=tuple(final_events),
        changed_objects=tuple(dict.fromkeys(changed_objects)),
        changed_players=tuple(dict.fromkeys(changed_players)),
        lifelink_gains=tuple(gains),
        event_batch_id=event_batch_id,
        result_events=committed.records,
        prevention_events=prevention_events,
        aftermath_events=aftermath.events,
        nested_damage_results=aftermath.nested_damage_results,
        counter_occurrences=(*committed.counter_occurrences,*aftermath.counter_occurrences),
        ring_trigger_items=ring_trigger_items,
        combat_prevention_draws=draw_instructions,
        combat_prevention_tokens=token_instructions,
        first_own_turn_loss_player=first_loss_player,
        excess=excess,
    )


def _collect_dealt_damage_triggers(host, context, *, sources, source_zones, trigger_batch):
    from .trigger_processing import (
        collect_combat_damage_controller_reflection_triggers,
        collect_eot_subtype_combat_damage_triggers,
        collect_watched_combat_draw_triggers,
    )

    host._dispatch_semantic_event("damage.dealt", context, sources=sources,
        source_zones=source_zones, trigger_batch=trigger_batch)
    if host._semantic_pause_annotation() is None:
        from .rules.delayed_counter_shapes import collect_combat_counters

        collect_combat_counters(host, context, trigger_batch)
        collect_watched_combat_draw_triggers(host, context, trigger_batch)
        collect_combat_damage_controller_reflection_triggers(host, context, trigger_batch)
        collect_eot_subtype_combat_damage_triggers(host, context, trigger_batch)
        from .semantic_runtime.tokens_counters_girl_master_runtime import collect_girl_in_fireplace_combat_damage_triggers
        collect_girl_in_fireplace_combat_damage_triggers(host, context, trigger_batch)


def _discover_dealt(host, result, trigger_sources, trigger_source_zones, trigger_batch):
    from .rules.first_combat_outcomes import collect_grouped_combat_damage
    collect_grouped_combat_damage(host, result, sources=trigger_sources,
        source_zones=trigger_source_zones, trigger_batch=trigger_batch)
    trigger_batch.extend(result.ring_trigger_items)
    if host._semantic_pause_annotation() is None:
        from .trigger_processing import additional_damage_batch_triggers
        trigger_batch.extend(additional_damage_batch_triggers(host, result.events))
        from .damage_results import damage_dealt_by_sources

        source_hits = {}
        for hit in result.events:
            if hit.was_dealt and hit.source_logical_object_id:
                source_hits.setdefault(hit.source_logical_object_id, []).append(hit)
        source_totals = {
            identity: damage_dealt_by_sources(hits, source_logical_object_ids=(identity,))
            for identity, hits in source_hits.items()
        }
        for event in result.events:
            if not event.was_dealt:
                continue
            if (
                host.state.monarch is not None
                and event.target_kind == "player"
                and event.target == host.state.monarch
                and event.combat
                and "creature" in event.source_types
                and event.source_controller in host.active_seats
            ):
                old_monarch = str(host.state.monarch)
                new_monarch = event.source_controller
                trigger_batch.append(
                    host._monarch_trigger(
                        controller=old_monarch,
                        label=(
                            "The monarch — "
                            f"{new_monarch} becomes the monarch"
                        ),
                        effects=(
                            {
                                "op": "become_monarch",
                                "player": new_monarch,
                                _DAMAGE_REASON_FIELD: (
                                    "a creature dealt combat damage to "
                                    "the monarch"
                                ),
                            },
                        ),
                        context={
                            "event": "damage.dealt",
                            "source": event.source,
                            "damaged_player": event.target,
                            "new_monarch": new_monarch,
                            "monarch_at_trigger": old_monarch,
                            "inherent_rule": "CR 725.2b",
                        },
                    )
                )
            event_context = event.semantic_context()
            # Preserve per-hit amount for recipient-specific triggers.
            if event.source_logical_object_id in source_totals:
                event_context["source_damage_dealt"] = source_totals[event.source_logical_object_id]
            event_context["event_id"] = result.event_batch_id
            if event.combat and event.target_kind == "player":
                from .semantic_runtime.combat_triggers_02_runtime import source_was_turned_face_up_this_turn
                event_context["damage_event_sequence"] = host.state.event_sequence
                event_context["source_turned_face_up_this_turn"] = source_was_turned_face_up_this_turn(
                    host, event.source_object_id,
                )
            _collect_dealt_damage_triggers(host, event_context, sources=trigger_sources,
                source_zones=trigger_source_zones, trigger_batch=trigger_batch)
            if host._semantic_pause_annotation() is not None:
                break
    if host._semantic_pause_annotation() is None:
        from .damage_received_events import dispatch_received_damage_events
        dispatch_received_damage_events(host, result, sources=trigger_sources,
            source_zones=trigger_source_zones, trigger_batch=trigger_batch)


def _collect_damage_result_triggers(
    host: DamageHost,
    result: DamageBatchResult,
    *,
    trigger_sources: Sequence[Any],
    trigger_source_zones: Mapping[str, str],
    trigger_batch: list[Any],
    dealt_collected: bool = False,
) -> None:
    from .counter_placement_events import dispatch_counter_placement_occurrences
    if not dealt_collected:
        _discover_dealt(host, result, trigger_sources, trigger_source_zones, trigger_batch)
    dispatch_counter_placement_occurrences(host,result.counter_occurrences,trigger_batch=trigger_batch)
    # Stock dispatch releases these reads before trigger admission changes
    # state. Both notifications consume results already committed above.
    with characteristic_read_frame(host):
        dispatch_lifelink_gain_events(host, result.lifelink_gains,
            sources=trigger_sources, source_zones=trigger_source_zones, trigger_batch=trigger_batch)
        dispatch_life_loss_records(host, result.result_events, trigger_batch=trigger_batch,
            sources=trigger_sources, source_zones=trigger_source_zones,
            first_loss_player=result.first_own_turn_loss_player)

    for prevention in result.prevention_events:
        occurrence = prevention.trigger_occurrence()
        if occurrence is not None:
            ref = host._next_ref("S")
            trigger_batch.append(
                prevention_trigger_stack_item(
                    occurrence,
                    ref=ref,
                    stack_id=host._stable_runtime_id("stack", ref),
                    visibility=host.seats,
                )
            )
        host._dispatch_semantic_event(
            "damage.prevented",
            prevention.semantic_context(),
            sources=trigger_sources,
            source_zones=trigger_source_zones,
            trigger_batch=trigger_batch,
        )
        if host._semantic_pause_annotation() is not None:
            break
    nested_index = 0
    if host._semantic_pause_annotation() is None:
        for aftermath in result.aftermath_events:
            host._log(
                None,
                "damage.prevention.aftermath",
                f"{aftermath.source_id} applied a prevention aftermath.",
                aftermath.semantic_context(),
                importance=2,
                changed_players=(
                    [aftermath.subject]
                    if aftermath.kind in {"gain_life", "deal_damage"}
                    and aftermath.subject in host.active_seats
                    else []
                ),
            )
            dispatch_prevention_life_gain_event(
                host,
                aftermath,
                sources=trigger_sources,
                source_zones=trigger_source_zones,
                trigger_batch=trigger_batch,
            )
            host._dispatch_semantic_event(
                "damage.prevention.aftermath",
                aftermath.semantic_context(),
                sources=trigger_sources,
                source_zones=trigger_source_zones,
                trigger_batch=trigger_batch,
            )
            if aftermath.kind != "deal_damage":
                continue
            if nested_index >= len(result.nested_damage_results):
                raise DamageError(
                    "Prevention aftermath lost its nested damage result"
                )
            _collect_damage_result_triggers(
                host,
                result.nested_damage_results[nested_index],
                trigger_sources=trigger_sources,
                trigger_source_zones=trigger_source_zones,
                trigger_batch=trigger_batch,
                dealt_collected=dealt_collected,
            )
            nested_index += 1
    if nested_index != len(result.nested_damage_results):
        raise DamageError("Unexpected nested prevention damage result")


def resolve_damage_batch(
    host: DamageHost,
    proposals: Sequence[DamageProposal],
    *,
    replacement_selections: Sequence[
        str | None | Mapping[str, Any]
    ] = (),
    collect_excess: bool = False,
    excess_route: ExcessRoute | Sequence[ExcessRoute] | None = None,
) -> DamageBatchResult:
    """Resolve one typed damage batch through results and trigger discovery."""

    # Pin split IDs before recording replacement-choice receipts.
    if excess_route is not None:
        proposals = _route_excess(host, proposals, excess_route)
    trigger_sources = host._semantic_event_sources()
    trigger_source_zones = {
        source.object_id: source.zone for source in trigger_sources
    }
    try:
        prepared = prepare_damage_batch(
            host,
            proposals,
            selections=replacement_selections,
            sources=trigger_sources,
            source_zones=trigger_source_zones,
        )
    except ReplacementChoiceRequired as required:
        if getattr(host.state, DAMAGE_PREVENTION_RESULT_VERSION_FIELD, None) == 1:
            proposal_ids = tuple(proposal.proposal_id for proposal in proposals)
            waiting_ids = tuple(event.event_id for event in required.batch.events)
            if waiting_ids != proposal_ids:
                raise DamageReplacementChoiceRequired(required, proposal_ids) from required
        raise
    from .zone_trigger_processing import committed_trigger_source_reads

    trigger_batch: list[Any] = []

    def discover(occurrence):
        with committed_trigger_source_reads(host):
            _discover_dealt(host, occurrence, trigger_sources, trigger_source_zones, trigger_batch)

    with host.transaction():
        result = _commit_damage_batch(host, prepared, True, collect_excess, discover)
        with committed_trigger_source_reads(host):
            _collect_damage_result_triggers(
                host, result, trigger_sources=trigger_sources,
                trigger_source_zones=trigger_source_zones,
                trigger_batch=trigger_batch, dealt_collected=True,
            )
        enqueue_trigger_batch(host, trigger_batch)
        from .effect_runtime.replacement_shields import apply_eye_for_an_eye_reflections
        apply_eye_for_an_eye_reflections(host, result.events)
    return result
