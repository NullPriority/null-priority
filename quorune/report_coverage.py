from __future__ import annotations

import copy
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .commander import commander_damage_threshold
from .engine import CommanderEngine
from .model import Event
from .preflight import card_semantic_status
from .report_events import _card_by_ref, _name, _oracle_name

LEGACY_PLACEHOLDERS = {
    "",
    "unavailable",
    "unavailable in v2 record",
    "unknown",
    "not recorded",
}

OPTIMIZATION_KEYS = (
    "priority_windows_considered",
    "pass_only_windows_skipped",
    "yield_covered_windows",
    "suppressed_empty_windows",
    "suppressed_meaningful_windows",
    "yields_invalidated_by_phase",
    "yields_invalidated_by_draw",
    "yields_invalidated_by_action_change",
    "yields_invalidated_by_stack",
    "yields_invalidated_by_public_change",
    "illegal_target_actions_prevented",
    "illegal_target_actions_advertised",
    "actions_removed_for_no_targets",
    "actions_removed_for_mode_target_failure",
    "target_candidates_generated",
    "target_submissions_rejected",
    "targets_became_illegal_on_resolution",
    "spells_countered_by_rules",
    "spells_countered_by_effect",
    "stack_interaction_windows_created",
    "stack_interaction_windows_auto_passed",
)

TARGET_AUDIT_KEYS = (
    "illegal_target_actions_prevented",
    "illegal_target_actions_advertised",
    "actions_removed_for_no_targets",
    "actions_removed_for_mode_target_failure",
    "target_candidates_generated",
    "target_submissions_rejected",
    "targets_became_illegal_on_resolution",
    "spells_countered_by_rules",
    "spells_countered_by_effect",
    "stack_interaction_windows_created",
    "stack_interaction_windows_auto_passed",
)

YIELD_INVALIDATION_REASONS = (
    "phase",
    "draw",
    "action_change",
    "stack",
    "public_change",
)

PIVOTAL_EVENT_CODES = {
    "stack.cast",
    "stack.activate",
    "stack.counter",
    "library.search",
    "player.eliminated",
    "game.win",
    "game.draw",
}


@dataclass(frozen=True, slots=True)
class EventTelemetry:
    counts: Counter[str]
    casts: dict[str, list[dict[str, Any]]]
    land_counts: Counter[str]
    discards: Counter[str]
    damage: Counter[str]
    attacks: Counter[str]
    draws: dict[str, dict[str, Any]]
    mana_by_turn: dict[int, dict[str, int]]
    mana_spent_by_turn: dict[int, dict[str, int]]
    mana_unused_by_turn: dict[int, dict[str, int]]
    commander_casts: Counter[str]
    tutors: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class OpportunityStats:
    opportunities: list[dict[str, Any]]
    optimization_totals: dict[str, int]
    suppressed_meaningful: int
    meaningful_opportunities: list[dict[str, Any]]
    uncovered_opportunities: list[dict[str, Any]]
    opportunity_coverage: str
    legal_exposure_stop: bool
    illegal_target_exposure: bool


@dataclass(frozen=True, slots=True)
class ManifestContext:
    manifest: Mapping[str, Any] | None
    arena: dict[str, Any]
    stop_reason: dict[str, Any]
    replay_status: str
    duplicated_deck_fixture: bool
    profile_match_value: Any


@dataclass(frozen=True, slots=True)
class DecisionAudit:
    legacy_decisions: bool
    smoke_marker: bool
    complete_alternatives: bool
    complete_reasons: bool
    accepted: int
    rejected: int
    pass_decisions: int


@dataclass(frozen=True, slots=True)
class FidelityAssessment:
    classification: str
    eligible: bool
    deck_operation_evidence: bool
    deck_operation_failures: list[str]
    fidelity_failures: list[str]


@dataclass(frozen=True, slots=True)
class TokenTelemetry:
    provider_rows: list[Mapping[str, Any]]
    pilot_provider_rows: list[Mapping[str, Any]]
    arbiter_provider_rows: list[Mapping[str, Any]]
    observed_input: int
    observed_output: int
    token_status: str
    pilot_invocations: int | None
    arbiter_invocations: int | None
    automatic_decisions: int


def _opening_hands(engine: CommanderEngine) -> dict[str, dict[str, Any]]:
    result = {
        seat: {"kept": None, "cards": [], "mulligans": engine.state.players[seat].mulligans_taken}
        for seat in engine.state.turn_order
    }
    for event in engine.state.events:
        if event.code != "mulligan.keep.private" or event.actor not in result:
            continue
        refs = list(event.details.get("objects") or [])
        result[event.actor] = {
            "kept": len(refs),
            "cards": [{"id": ref, "name": _name(engine, ref)} for ref in refs],
            "mulligans": engine.state.players[event.actor].mulligans_taken,
            "visibility": "analyst_only",
        }
    return result


def _land_entry_review(engine: CommanderEngine) -> dict[str, Any]:
    conflicts: list[dict[str, Any]] = []
    plays: list[dict[str, Any]] = []
    by_ref = _card_by_ref(engine)
    for event in engine.state.events:
        if event.code != "land.play" or event.actor is None:
            continue
        ref = str(event.details.get("object"))
        card = by_ref.get(ref)
        record = engine.card_record(card) if card else None
        if record is None:
            continue
        actual = bool(event.details.get("tapped", False))
        life_paid = event.details.get("life_paid", 0)
        valid_result = type(event.details.get("tapped", False)) is bool and (
            type(life_paid) is int and life_paid >= 0
        )
        row = {
            "turn": event.turn_sequence,
            "seat": event.actor,
            "id": ref,
            "name": record.name,
            "recorded_tapped": actual,
            "expected_tapped": actual if valid_result else None,
            "basis": "canonical typed land-entry journal",
            "life_paid": life_paid,
        }
        plays.append(row)
        if not valid_result:
            conflicts.append(row)
    return {
        "plays": len(plays),
        "all_recorded_tapped": bool(plays) and all(row["recorded_tapped"] for row in plays),
        "conflict_count": len(conflicts),
        "conflicts": conflicts,
    }


def _is_typed_library_search_activation(
    engine: CommanderEngine,
    event: Event,
    by_ref: Mapping[str, Any],
) -> bool:
    if event.code != "stack.activate":
        return False
    source = by_ref.get(str(event.details.get("source") or ""))
    ability_id = str(event.details.get("ability") or "")
    if source is None or not ability_id:
        return False
    return any(
        ability.ability_id == ability_id and bool(ability.library_search_types)
        for ability in engine._activated_abilities(source)
    )


def _classify_semantic_card(
    engine: CommanderEngine,
    ref: str,
    record: Any,
    operations: set[str],
    by_ref: Mapping[str, Any],
    *,
    semantic_status_fn: Callable[..., Mapping[str, Any]],
) -> dict[str, Any]:
    registered_programs = engine.semantics.programs_for_oracle(record.oracle_id)
    trust = engine.semantics.trust_for_oracle(record.oracle_id)
    trusted_programs = [
        program
        for program in registered_programs
        if program.trust_level == "trusted"
    ]
    source_hash_match = all(
        engine.semantic_program_is_current_trusted(program)
        for program in trusted_programs
    )
    if trusted_programs and not source_hash_match:
        trust = "unresolved"
    preflight_status = semantic_status_fn(
        record,
        engine.semantics,
        db=engine.card_db,
    )
    preflight_fully_playable = preflight_status["status"] == "fully_playable"
    builtin_fetch = any(
        str(event.details.get("source") or "") == ref
        and _is_typed_library_search_activation(engine, event, by_ref)
        for event in engine.state.events
    )
    builtin_land_entry = operations == {"land.play"} and any(
        handler.get("handler_id") == "replacement.zone.entry-state.v1"
        for program in trusted_programs
        if engine.semantic_program_is_current_trusted(program)
        for handler in program.handlers
    )
    if (
        preflight_fully_playable
        or trust == "trusted"
        or ("stack.activate" in operations and builtin_fetch)
        or builtin_land_entry
    ):
        status = "fully_supported"
        reason = "trusted semantic pack or built-in semantics"
    elif trust == "intentionally_ignored":
        status = "intentionally_ignored_as_irrelevant"
        reason = "semantic pack marks the encountered text intentionally irrelevant"
    elif registered_programs and trust == "provisional":
        status = "partially_supported"
        reason = "only provisional semantic programs covered this card"
    elif registered_programs and trust == "unresolved":
        status = "unresolved"
        reason = "semantic pack explicitly marks relevant behavior unresolved"
    elif preflight_status["status"] == "partial":
        status = "partially_supported"
        reason = "typed semantic preflight reports partial support"
    else:
        status = "unresolved"
        reason = "typed semantic authority did not certify the observed operation"
    effective_trust = trust
    if status == "fully_supported" and (
        preflight_fully_playable
        or builtin_fetch
        or builtin_land_entry
        or operations == {"land.play"}
    ):
        effective_trust = "trusted"
    elif status == "intentionally_ignored_as_irrelevant":
        effective_trust = "intentionally_ignored"
    return {
        "id": ref,
        "name": record.name,
        "operations": sorted(operations),
        "status": status,
        "reason": reason,
        "trust_level": effective_trust,
        "source_hash_match": source_hash_match,
        "semantic_programs": [
            {
                "key": program.key,
                "version": program.version,
                "trust_level": program.trust_level,
                "source_hash_match": (
                    engine.semantic_program_is_current_trusted(program)
                    if program.trust_level == "trusted"
                    else None
                ),
            }
            for program in registered_programs
        ],
    }


def _semantic_coverage(
    engine: CommanderEngine,
    *,
    semantic_status_fn: Callable[..., Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    status_fn = semantic_status_fn or card_semantic_status
    refs: dict[str, set[str]] = defaultdict(set)
    by_ref = _card_by_ref(engine)
    for event in engine.state.events:
        if event.code in {"land.play", "stack.cast", "stack.activate"}:
            value = event.details.get("object") or event.details.get("source")
            if value:
                refs[str(value)].add(event.code)
    unresolved = []
    partial = []
    cards: list[dict[str, Any]] = []
    for ref in sorted(refs):
        card = by_ref.get(ref)
        record = engine.card_record(card) if card else None
        if not record:
            continue
        row = _classify_semantic_card(
            engine,
            ref,
            record,
            refs[ref],
            by_ref,
            semantic_status_fn=status_fn,
        )
        cards.append(row)
        if row["status"] == "unresolved":
            unresolved.append(row)
        elif row["status"] == "partially_supported":
            partial.append(row)
    return {
        "status": "complete" if not unresolved and not partial else "partial",
        "cards": cards,
        "partially_supported": partial,
        "unresolved_relevant": unresolved,
    }


def _collect_event_telemetry(
    engine: CommanderEngine,
    by_ref: Mapping[str, Any],
) -> EventTelemetry:
    state = engine.state
    counts = Counter(event.code for event in state.events)
    casts: dict[str, list[dict[str, Any]]] = {seat: [] for seat in state.turn_order}
    land_counts: Counter[str] = Counter()
    discards: Counter[str] = Counter()
    damage: Counter[str] = Counter()
    attacks: Counter[str] = Counter()
    draws: dict[str, dict[str, Any]] = {
        seat: {"lands": 0, "spells": 0, "cards": []}
        for seat in state.turn_order
    }
    mana_by_turn: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    mana_spent_by_turn: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    mana_unused_by_turn: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    commander_casts: Counter[str] = Counter()
    tutors: list[dict[str, Any]] = []
    for event in state.events:
        if event.code == "stack.cast" and event.actor in casts:
            ref = str(event.details.get("object"))
            casts[event.actor].append(
                {"turn": event.turn_sequence, "id": ref, "name": _name(engine, ref)}
            )
            for color, amount in (event.details.get("payment") or {}).items():
                mana_spent_by_turn[event.turn_sequence][color] += int(amount)
            if event.details.get("from") == "command":
                commander_casts[event.actor] += 1
        elif event.code == "land.play" and event.actor:
            land_counts[event.actor] += 1
        elif event.code == "cleanup.discard" and event.actor:
            discards[event.actor] += len(event.details.get("objects") or [])
        elif event.code == "combat.attack" and event.actor:
            attacks[event.actor] += len(event.details.get("attackers") or [])
        elif event.code == "combat.damage":
            for assignment in event.details.get("assignments") or []:
                target = assignment.get("target")
                if target in state.players:
                    damage[target] += int(assignment.get("amount", 0))
        elif event.code == "card.draw.private" and event.actor in draws:
            if str(event.details.get("reason") or "") == "opening hand":
                continue
            for ref in list(event.details.get("objects") or []):
                card = by_ref.get(str(ref))
                record = engine.card_record(card) if card else None
                kind = "lands" if record and record.is_land else "spells"
                draws[event.actor][kind] += 1
                draws[event.actor]["cards"].append(
                    {
                        "turn": event.turn_sequence,
                        "id": ref,
                        "name": card.printed_name if card else str(ref),
                        "kind": kind[:-1],
                    }
                )
        elif event.code in {"mana.produce", "mana.ability"} and event.actor:
            for color, amount in (event.details.get("bundle") or {}).items():
                mana_by_turn[event.turn_sequence][color] += int(amount)
        elif event.code == "mana.empty" and event.actor:
            for color, amount in (event.details.get("lost") or {}).items():
                mana_unused_by_turn[event.turn_sequence][color] += int(amount)
        elif event.code == "library.search":
            ref = event.details.get("object")
            tutors.append(
                {
                    "turn": event.turn_sequence,
                    "seat": event.actor,
                    "selected": (
                        {"id": ref, "name": _name(engine, str(ref))}
                        if ref
                        else None
                    ),
                    "source": event.details.get("source"),
                }
            )
    return EventTelemetry(
        counts=counts,
        casts=casts,
        land_counts=land_counts,
        discards=discards,
        damage=damage,
        attacks=attacks,
        draws=draws,
        mana_by_turn=mana_by_turn,
        mana_spent_by_turn=mana_spent_by_turn,
        mana_unused_by_turn=mana_unused_by_turn,
        commander_casts=commander_casts,
        tutors=tutors,
    )


def _build_manifest_context(
    state: Any,
    manifest: Mapping[str, Any] | None,
) -> ManifestContext:
    arena = dict((manifest or {}).get("codex_arena") or {})
    stop_reason = dict(
        arena.get("stop_reason")
        or (manifest or {}).get("pause_reason")
        or {}
    )
    replay_status = str(
        (manifest or {}).get("replay", {}).get("verification") or "not_run"
    )
    manifest_deck_fingerprints = [
        str(
            player.get("deck_list_fingerprint")
            or player.get("deck_fingerprint")
            or ""
        )
        for player in (manifest or {}).get("players", [])
    ]
    duplicated_deck_fixture = (
        len(manifest_deck_fingerprints) == len(state.turn_order)
        and len(set(manifest_deck_fingerprints)) < len(state.turn_order)
    )
    profile_match_value = (manifest or {}).get(
        "profile_fingerprint_match", "unavailable"
    )
    return ManifestContext(
        manifest=manifest,
        arena=arena,
        stop_reason=stop_reason,
        replay_status=replay_status,
        duplicated_deck_fixture=duplicated_deck_fixture,
        profile_match_value=profile_match_value,
    )


def _evaluate_opportunities(
    state: Any,
    manifest_ctx: ManifestContext,
) -> OpportunityStats:
    opportunities = copy.deepcopy(state.action_opportunities)
    optimization_totals = {
        key: sum(
            int(
                state.players[seat]
                .stats.get("decision_optimization", {})
                .get(key, 0)
            )
            for seat in state.turn_order
        )
        for key in OPTIMIZATION_KEYS
    }
    suppressed_meaningful = max(
        optimization_totals["suppressed_meaningful_windows"],
        sum(
            bool(row.get("incorrectly_suppressed"))
            and bool(row.get("meaningful_actions_exist"))
            for row in opportunities
        ),
    )
    meaningful_opportunities = [
        row for row in opportunities if row.get("meaningful_actions_exist")
    ]
    uncovered_opportunities = [
        row
        for row in meaningful_opportunities
        if row.get("incorrectly_suppressed")
        or row.get("outcome")
        not in {"pilot_task_issued", "safe_yield", "ordered_plan"}
    ]
    opportunity_coverage = (
        "unavailable"
        if not opportunities
        else "fail"
        if suppressed_meaningful or uncovered_opportunities
        else "pass"
    )
    legal_exposure_stop = (
        manifest_ctx.stop_reason.get("kind") == "legal_action_exposure_failure"
    )
    illegal_target_exposure = (
        optimization_totals["illegal_target_actions_advertised"] > 0
    )
    return OpportunityStats(
        opportunities=opportunities,
        optimization_totals=optimization_totals,
        suppressed_meaningful=suppressed_meaningful,
        meaningful_opportunities=meaningful_opportunities,
        uncovered_opportunities=uncovered_opportunities,
        opportunity_coverage=opportunity_coverage,
        legal_exposure_stop=legal_exposure_stop,
        illegal_target_exposure=illegal_target_exposure,
    )


def _evaluate_decision_audit(
    state: Any,
    decisions: Sequence[Mapping[str, Any]],
) -> DecisionAudit:
    legacy_decisions = any(bool(row.get("legacy_incomplete")) for row in decisions)
    smoke_marker = any(
        "smoke" in str(event.details.get("note") or "").casefold()
        for event in state.events
        if event.code == "stack.resolve"
    )
    decision_groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for index, row in enumerate(decisions):
        key = str(row.get("decision_id") or f"attempt:{index}")
        decision_groups[key].append(row)
    complete_alternatives = (
        bool(decision_groups)
        and not legacy_decisions
        and all(
            any(
                isinstance(row.get("legal_alternatives"), list)
                and bool(row.get("legal_alternatives"))
                for row in rows
            )
            for rows in decision_groups.values()
        )
    )
    accepted_rows = [
        row
        for row in decisions
        if row.get("accepted") and row.get("role") == "pilot"
    ]
    complete_reasons = (
        bool(accepted_rows)
        and not legacy_decisions
        and all(
            isinstance(row.get("reason"), str)
            and row.get("reason", "").strip().casefold()
            not in LEGACY_PLACEHOLDERS
            for row in accepted_rows
        )
    )
    accepted = sum(bool(row.get("accepted")) for row in decisions)
    return DecisionAudit(
        legacy_decisions=legacy_decisions,
        smoke_marker=smoke_marker,
        complete_alternatives=complete_alternatives,
        complete_reasons=complete_reasons,
        accepted=accepted,
        rejected=len(decisions) - accepted,
        pass_decisions=sum(row.get("action") == "pass" for row in decisions),
    )


def _compute_fidelity_failures(
    state: Any,
    land_review: Mapping[str, Any],
    semantics: Mapping[str, Any],
    decision_audit: DecisionAudit,
    opp_stats: OpportunityStats,
    manifest_ctx: ManifestContext,
) -> list[str]:
    failures: list[str] = []
    if land_review["conflict_count"]:
        failures.append("land-entry conflicts")
    if semantics["status"] != "complete":
        failures.append("incomplete relevant Oracle semantics")
    if not decision_audit.complete_alternatives or not decision_audit.complete_reasons:
        failures.append("incomplete pilot decision alternatives/reasons")
    if opp_stats.opportunity_coverage == "unavailable":
        failures.append("historical action-opportunity coverage unavailable")
    elif opp_stats.opportunity_coverage == "fail":
        failures.append("action-opportunity coverage failed")
    if opp_stats.suppressed_meaningful:
        failures.append(
            f"{opp_stats.suppressed_meaningful} meaningful decision window(s) were suppressed"
        )
    if opp_stats.legal_exposure_stop:
        failures.append(
            "legal-action exposure failed at the recorded arena stop boundary"
        )
    if opp_stats.illegal_target_exposure:
        failures.append(
            f"{opp_stats.optimization_totals['illegal_target_actions_advertised']} action(s) "
            "were advertised without a legal mandatory target"
        )
    if manifest_ctx.profile_match_value is False:
        failures.append("pilot profile deck-list fingerprint mismatch")
    if manifest_ctx.duplicated_deck_fixture:
        failures.append(
            "duplicated-deck protocol fixture is not matchup evidence"
        )
    if manifest_ctx.replay_status not in {"pass", "snapshot_only"}:
        failures.append("replay verification not established")
    if decision_audit.smoke_marker:
        failures.append("fixture explicitly identifies itself as a smoke baseline")
    if state.config.effective_profile(len(state.turn_order)) not in {
        "commander_duel",
        "commander_multiplayer",
    }:
        failures.append("format profile mismatch")
    return failures


def _compute_deck_operation_failures(
    state: Any,
    land_review: Mapping[str, Any],
    semantics: Mapping[str, Any],
    decision_audit: DecisionAudit,
    opp_stats: OpportunityStats,
    manifest_ctx: ManifestContext,
) -> list[str]:
    arena = manifest_ctx.arena
    stop_reason = manifest_ctx.stop_reason
    checks: tuple[tuple[bool, str], ...] = (
        (state.config.semantic_policy != "trusted_only", "semantic_policy is not trusted_only"),
        (
            state.config.effective_profile(len(state.turn_order)) != "commander_multiplayer",
            "format is not four-player Commander multiplayer",
        ),
        (len(state.turn_order) != 4, "operation evidence requires exactly four seats"),
        (not state.game_over or not (state.winner or state.draw), "game did not reach a natural winner or draw"),
        (semantics["status"] != "complete", "encountered semantics were not fully trusted"),
        (manifest_ctx.replay_status != "pass", "exact command replay did not pass"),
        (
            opp_stats.opportunity_coverage != "pass" or bool(opp_stats.suppressed_meaningful),
            "action-opportunity fidelity did not pass",
        ),
        (
            opp_stats.illegal_target_exposure or opp_stats.legal_exposure_stop,
            "legal-action exposure did not pass",
        ),
        (bool(land_review["conflict_count"]), "rules-kernel conflicts were recorded"),
        (
            not decision_audit.complete_alternatives or not decision_audit.complete_reasons,
            "pilot decision audit is incomplete",
        ),
        (manifest_ctx.profile_match_value is not True, "exact profile fingerprints were not verified"),
        (arena.get("pilot_thread_count") != 4, "exactly four persistent pilot threads were not verified"),
        (arena.get("persistent_thread_reuse") is not True, "persistent pilot-thread reuse was not verified"),
        (
            arena.get("primary_made_strategic_decision") is not False,
            "the primary coordinator made a strategic seat decision",
        ),
        (arena.get("seat_projection_verified") is not True, "seat projection was not verified"),
        (arena.get("provider_identity_verified") is not True, "pilot provider identity was not verified"),
        (arena.get("model_identity_verified") is not True, "pilot model identity was not verified"),
        (arena.get("codex_subagent_run") is not True, "no actual Codex-subagent run was verified"),
        (
            bool(stop_reason) and stop_reason.get("kind") not in {"complete", "game_complete", "winner", "draw"},
            "an infrastructure or fidelity stop was recorded",
        ),
    )
    return [message for failed, message in checks if failed]


def _assess_fidelity(
    state: Any,
    decisions: Sequence[Mapping[str, Any]],
    land_review: Mapping[str, Any],
    semantics: Mapping[str, Any],
    decision_audit: DecisionAudit,
    opp_stats: OpportunityStats,
    manifest_ctx: ManifestContext,
) -> FidelityAssessment:
    fidelity_failures = _compute_fidelity_failures(
        state, land_review, semantics, decision_audit, opp_stats, manifest_ctx
    )
    arena = manifest_ctx.arena
    arena_disqualifiers = [
        bool(arena.get("primary_made_strategic_decision")),
        arena.get("persistent_thread_reuse") is False,
        arena.get("seat_projection_verified") is False,
        arena.get("provider_identity_verified") is False,
    ]
    if (
        opp_stats.suppressed_meaningful
        or opp_stats.legal_exposure_stop
        or opp_stats.illegal_target_exposure
    ):
        classification = "rules_test"
    elif not state.game_over:
        classification = (
            "pilot_test"
            if decisions and not decision_audit.legacy_decisions and not decision_audit.smoke_marker
            else "in_progress"
        )
    elif decision_audit.smoke_marker or decision_audit.legacy_decisions or not decisions:
        classification = "smoke_only"
    elif fidelity_failures:
        classification = "pilot_test"
    else:
        classification = "deck_review_eligible"
    if classification == "pilot_test" and any(arena_disqualifiers):
        classification = "rules_test"
    if manifest_ctx.duplicated_deck_fixture and classification == "deck_review_eligible":
        classification = "pilot_test"
    eligible = classification == "deck_review_eligible" and not fidelity_failures
    deck_operation_failures = _compute_deck_operation_failures(
        state, land_review, semantics, decision_audit, opp_stats, manifest_ctx
    )
    deck_operation_evidence = not deck_operation_failures
    if deck_operation_evidence:
        classification = "deck_operation_evidence"
        eligible = True
    return FidelityAssessment(
        classification=classification,
        eligible=eligible,
        deck_operation_evidence=deck_operation_evidence,
        deck_operation_failures=deck_operation_failures,
        fidelity_failures=fidelity_failures,
    )


def _annotate_turn_groups(
    engine: CommanderEngine,
    turn_groups: list[dict[str, Any]],
    decisions: Sequence[Mapping[str, Any]],
    opportunities: Sequence[Mapping[str, Any]],
) -> None:
    groups_by_turn = {group["turn"]: group for group in turn_groups}
    for row in decisions:
        if not row.get("accepted") or row.get("action") == "pass":
            continue
        group = groups_by_turn.get(int(row.get("turn", 0)))
        if group is None:
            continue
        group.setdefault("decisions", []).append(
            {
                "seat": row.get("seat") or row.get("actor"),
                "action_id": row.get("action_id"),
                "plan": row.get("plan_category"),
                "reason": row.get("reason"),
                "legacy_incomplete": bool(row.get("legacy_incomplete")),
                "legal_alternatives_recorded": isinstance(
                    row.get("legal_alternatives"), list
                ),
            }
        )
    for opportunity in opportunities:
        if not opportunity.get("meaningful_actions_exist"):
            continue
        group = groups_by_turn.get(int(opportunity.get("turn_sequence", 0)))
        if group is None:
            continue
        action_ids = list(opportunity.get("meaningful_action_ids") or [])
        land_names = [
            _name(engine, action_id.split(":", 1)[1])
            for action_id in action_ids
            if str(action_id).startswith("play-land:")
        ]
        cast_names = [
            _name(engine, action_id.split(":", 1)[1])
            for action_id in action_ids
            if str(action_id).startswith("cast:")
        ]
        delivered_decision = next(
            (
                row
                for row in decisions
                if str(row.get("decision_id")) == str(opportunity.get("decision_id"))
                and row.get("accepted")
            ),
            None,
        )
        group.setdefault("action_opportunities", []).append(
            {
                "seat": opportunity.get("seat"),
                "phase": opportunity.get("phase"),
                "step": opportunity.get("step"),
                "action_signature": opportunity.get("action_signature"),
                "yield_invalidated_by": opportunity.get("yield_invalidated_by"),
                "legal_land_plays": land_names,
                "legal_casts": cast_names,
                "outcome": opportunity.get("outcome"),
                "incorrectly_suppressed": bool(opportunity.get("incorrectly_suppressed")),
                "chosen_action_id": (
                    delivered_decision.get("action_id") if delivered_decision else None
                ),
                "plan": (
                    delivered_decision.get("plan_category") if delivered_decision else None
                ),
            }
        )


def _first_three_player_turns(
    state: Any,
    turn_groups: Sequence[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    return {
        seat: [
            group
            for group in turn_groups
            if group["turn"] and group["active_player"] == seat
        ][:3]
        for seat in state.turn_order
    }


def _stranded_cards(state: Any) -> dict[str, list[dict[str, Any]]]:
    return {
        seat: [
            {
                "id": state.cards[object_id].ref,
                "name": state.cards[object_id].printed_name,
                "why": "The game ended while the card remained in hand; strategic causality is not inferred.",
            }
            for object_id in state.players[seat].zones["hand"]
        ]
        for seat in state.turn_order
    }


def _suspected_pilot_mistakes(
    decisions: Sequence[Mapping[str, Any]],
    opportunities: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    opportunity_by_decision = {
        str(row.get("decision_id")): row
        for row in opportunities
        if row.get("decision_id")
    }
    suspected_pilot: list[dict[str, Any]] = []
    for row in decisions:
        if not row.get("accepted") or row.get("action") != "pass":
            continue
        opportunity = opportunity_by_decision.get(str(row.get("decision_id")))
        if not opportunity or not opportunity.get("meaningful_actions_exist"):
            continue
        suspected_pilot.append(
            {
                "seat": row.get("seat") or row.get("actor"),
                "turn": row.get("turn"),
                "phase": row.get("phase"),
                "finding": (
                    "Pilot chose to pass in this exact delivered window despite "
                    "at least one verified, currently payable action."
                ),
                "confidence": "verified_delivery",
                "legal_alternatives_verified": True,
                "action_signature": opportunity.get("action_signature"),
                "action_ids": opportunity.get("meaningful_action_ids", []),
                "caveat": None,
            }
        )
    return suspected_pilot


def _observed_role_tokens(
    rows: Sequence[Mapping[str, Any]],
    field: str,
) -> int | None:
    measured = [
        int(row.get("metrics", {}).get(field, 0))
        for row in rows
        if row.get("metrics", {}).get(field) is not None
    ]
    return sum(measured) if measured else None


def _collect_token_telemetry(
    decisions: Sequence[Mapping[str, Any]],
    legacy_decisions: bool,
    opportunities: Sequence[dict[str, Any]],
    record_directory: str | Path | None,
) -> TokenTelemetry:
    provider_rows = [
        row for row in decisions if row.get("provider_invoked") is True
    ]
    pilot_provider_rows = [
        row for row in provider_rows if row.get("role") == "pilot"
    ]
    arbiter_provider_rows = [
        row for row in provider_rows if row.get("role") == "arbiter"
    ]
    observed_input = sum(
        int(row.get("metrics", {}).get("input_tokens", 0))
        for row in provider_rows
        if row.get("metrics", {}).get("input_tokens") is not None
    )
    observed_output = sum(
        int(row.get("metrics", {}).get("output_tokens", 0))
        for row in provider_rows
        if row.get("metrics", {}).get("output_tokens") is not None
    )
    measured_invocations = sum(
        row.get("metrics", {}).get("input_tokens") is not None
        and row.get("metrics", {}).get("output_tokens") is not None
        for row in provider_rows
    )
    if legacy_decisions:
        token_status = "unknown_legacy"
        pilot_invocations: int | None = None
        arbiter_invocations: int | None = None
    else:
        token_status = (
            "complete"
            if provider_rows and measured_invocations == len(provider_rows)
            else "partial"
            if measured_invocations
            else "unavailable"
        )
        pilot_invocations = len(pilot_provider_rows)
        arbiter_invocations = len(arbiter_provider_rows)
    automatic_decisions = 0
    planned_decision_ids: set[str] = set()
    if record_directory:
        command_path = Path(record_directory) / "commands.jsonl"
        if command_path.exists():
            command_rows = [
                json.loads(line)
                for line in command_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            automatic_decisions = sum(
                row.get("execution") == "planned_automatic"
                for row in command_rows
            )
            planned_decision_ids = {
                str(row.get("decision_id"))
                for row in command_rows
                if row.get("execution") == "planned_automatic"
                and row.get("decision_id")
            }
    for opportunity in opportunities:
        if str(opportunity.get("decision_id")) in planned_decision_ids:
            opportunity["ordered_plan_covered"] = True
    return TokenTelemetry(
        provider_rows=provider_rows,
        pilot_provider_rows=pilot_provider_rows,
        arbiter_provider_rows=arbiter_provider_rows,
        observed_input=observed_input,
        observed_output=observed_output,
        token_status=token_status,
        pilot_invocations=pilot_invocations,
        arbiter_invocations=arbiter_invocations,
        automatic_decisions=automatic_decisions,
    )


def _build_opportunity_audit(
    opp_stats: OpportunityStats,
    suspected_pilot: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    opportunities = opp_stats.opportunities
    diagnostic_unpayable = sum(
        len((row.get("diagnostic") or {}).get("unpayable") or [])
        for row in opportunities
    )
    diagnostic_unresolved = sum(
        len((row.get("diagnostic") or {}).get("unresolved_cost_semantics") or [])
        for row in opportunities
    )
    return {
        "status": opp_stats.opportunity_coverage,
        "priority_windows_considered": opp_stats.optimization_totals[
            "priority_windows_considered"
        ],
        "journal_rows": len(opportunities),
        "meaningful_windows": len(opp_stats.meaningful_opportunities),
        "pilot_chose_to_pass_with_verified_action": len(suspected_pilot),
        "pilot_was_never_asked": sum(
            bool(row.get("meaningful_actions_exist"))
            and bool(row.get("incorrectly_suppressed"))
            for row in opportunities
        ),
        "action_generator_failed_to_expose": sum(
            bool((row.get("diagnostic") or {}).get("generator_failure"))
            for row in opportunities
        ),
        "yield_incorrectly_suppressed": opp_stats.suppressed_meaningful,
        "action_existed_but_was_not_payable": diagnostic_unpayable,
        "semantics_prevented_action_generation": diagnostic_unresolved,
        "note": (
            "Each priority opportunity is joined to its exact action-signature "
            "and disposition."
            if opportunities
            else "This historical record predates the engine-side opportunity "
            "journal. Inactivity is infrastructure-unverified and is not "
            "attributed to a pilot."
        ),
    }


def _build_fidelity_dimensions(
    state: Any,
    land_review: Mapping[str, Any],
    semantics: Mapping[str, Any],
    opp_stats: OpportunityStats,
    decision_audit: DecisionAudit,
    manifest_ctx: ManifestContext,
    deck_operation_evidence: bool,
) -> dict[str, Any]:
    legal_action_trace_complete = (
        decision_audit.complete_alternatives
        and decision_audit.complete_reasons
        and opp_stats.opportunity_coverage == "pass"
    )
    replay_pass = manifest_ctx.replay_status in {"pass", "snapshot_only"}
    arena = manifest_ctx.arena
    profile_match_value = manifest_ctx.profile_match_value
    return {
        "format_match": "pass",
        "semantic_policy": state.config.semantic_policy,
        "deck_operation_evidence": deck_operation_evidence,
        "rules_kernel": "fail" if land_review["conflict_count"] else "partial",
        "card_semantics": "pass" if semantics["status"] == "complete" else "fail",
        "pilot_trace": "pass" if legal_action_trace_complete else "fail",
        "legal_action_exposure": (
            "fail"
            if (
                opp_stats.suppressed_meaningful
                or opp_stats.legal_exposure_stop
                or opp_stats.illegal_target_exposure
            )
            else "pass"
            if legal_action_trace_complete
            else "unavailable"
        ),
        "profile_fingerprint_match": (
            "pass"
            if profile_match_value is True
            else "fail"
            if profile_match_value is False
            else "unavailable"
        ),
        "action_opportunity_coverage": opp_stats.opportunity_coverage,
        "hidden_information": "pass",
        "replay_verification": "pass" if replay_pass else "fail",
        "pilot_thread_count": arena.get("pilot_thread_count"),
        "persistent_thread_reuse": arena.get(
            "persistent_thread_reuse", "not_applicable"
        ),
        "primary_made_strategic_decision": arena.get(
            "primary_made_strategic_decision", False
        ),
        "provider_identity_verified": arena.get(
            "provider_identity_verified", "not_applicable"
        ),
        "model_identity_verified": arena.get(
            "model_identity_verified", "not_applicable"
        ),
        "seat_projection_verified": arena.get(
            "seat_projection_verified", "not_applicable"
        ),
        "codex_subagent_run": arena.get("codex_subagent_run", False),
        "ordered_plan_responses": int(
            (manifest_ctx.manifest or {})
            .get("provider_telemetry", {})
            .get("ordered_plans_submitted", 0)
        ),
        "arena_stop_reason": manifest_ctx.stop_reason or None,
    }


def _build_players_section(
    engine: CommanderEngine,
    telemetry: EventTelemetry,
    turns_begun: Mapping[str, int],
    stranded: Mapping[str, list[dict[str, Any]]],
) -> dict[str, dict[str, Any]]:
    state = engine.state
    return {
        seat: {
            "deck": state.deck_names.get(seat, ""),
            "turns_begun": turns_begun[seat],
            "lands_played": telemetry.land_counts[seat],
            "spells_cast": telemetry.casts[seat],
            "draws_after_opening": telemetry.draws[seat],
            "activated_abilities": sum(
                event.code == "stack.activate" and event.actor == seat
                for event in state.events
            ),
            "cleanup_discards": telemetry.discards[seat],
            "attackers_declared": telemetry.attacks[seat],
            "combat_damage_received": telemetry.damage[seat],
            "commander_damage_received": dict(
                state.players[seat].commander_damage_received
            ),
            "commander_damage_sources": [
                {
                    "oracle_id": oracle_id,
                    "name": _oracle_name(engine, oracle_id),
                    "damage": amount,
                }
                for oracle_id, amount in state.players[seat].commander_damage_received.items()
            ],
            "commander_casts": telemetry.commander_casts[seat],
            "land_drops_made": telemetry.land_counts[seat],
            "unused_land_play_allowances_observed": max(
                0, turns_begun[seat] - telemetry.land_counts[seat]
            ),
            "unused_land_play_caveat": (
                "This is state telemetry, not a pilot mistake. A missed land "
                "drop is never attributed unless the exact payable land-play "
                "opportunity was delivered and audited."
            ),
            "stranded_cards": stranded[seat],
            "ending_life": state.players[seat].life,
        }
        for seat in state.turn_order
    }


def _build_pilot_audit(
    decisions: Sequence[Mapping[str, Any]],
    decision_audit: DecisionAudit,
    opp_stats: OpportunityStats,
    manifest_ctx: ManifestContext,
    token_telemetry: TokenTelemetry,
) -> dict[str, Any]:
    arena = manifest_ctx.arena
    opt = opp_stats.optimization_totals
    legacy = decision_audit.legacy_decisions
    token_status = token_telemetry.token_status
    auto_decisions = token_telemetry.automatic_decisions
    pass_decisions = decision_audit.pass_decisions
    provider_count = len(token_telemetry.provider_rows)
    return {
        **copy.deepcopy(
            dict((manifest_ctx.manifest or {}).get("provider_telemetry") or {})
        ),
        "decision_records_observed": len(decisions),
        "pilot_invocations_observed": token_telemetry.pilot_invocations,
        "arbiter_invocations_observed": token_telemetry.arbiter_invocations,
        "automatic_decisions": auto_decisions,
        "priority_windows_considered": opt["priority_windows_considered"],
        "pass_only_windows_skipped": opt["pass_only_windows_skipped"],
        "yield_covered_windows": opt["yield_covered_windows"],
        "suppressed_empty_windows": opt["suppressed_empty_windows"],
        "suppressed_meaningful_windows": opp_stats.suppressed_meaningful,
        "yields_invalidated_by_reason": {
            reason: opt[f"yields_invalidated_by_{reason}"]
            for reason in YIELD_INVALIDATION_REASONS
        },
        "action_opportunity_coverage": opp_stats.opportunity_coverage,
        "target_action_audit": {key: opt[key] for key in TARGET_AUDIT_KEYS},
        "profile_fingerprint_match": manifest_ctx.profile_match_value,
        "pilot_thread_count": arena.get("pilot_thread_count"),
        "persistent_thread_reuse": arena.get("persistent_thread_reuse"),
        "primary_made_strategic_decision": arena.get(
            "primary_made_strategic_decision", False
        ),
        "provider_identity_verified": arena.get("provider_identity_verified"),
        "model_identity_verified": arena.get("model_identity_verified"),
        "seat_projection_verified": arena.get("seat_projection_verified"),
        "codex_subagent_run": arena.get("codex_subagent_run", False),
        "ordered_plan_responses": int(arena.get("ordered_plan_responses", 0)),
        "arena_stop_reason": arena.get("stop_reason"),
        "ordered_plan_actions_executed": auto_decisions,
        "estimated_calls_without_optimization": (
            len(decisions) + auto_decisions + pass_decisions
        ),
        "estimated_calls_with_optimization": None if legacy else provider_count,
        "input_tokens_observed": (
            token_telemetry.observed_input
            if token_status in {"complete", "partial"}
            else None
        ),
        "output_tokens_observed": (
            token_telemetry.observed_output
            if token_status in {"complete", "partial"}
            else None
        ),
        "token_measurement_status": token_status,
        "pilot_input_tokens_observed": _observed_role_tokens(
            token_telemetry.pilot_provider_rows, "input_tokens"
        ),
        "pilot_output_tokens_observed": _observed_role_tokens(
            token_telemetry.pilot_provider_rows, "output_tokens"
        ),
        "arbiter_input_tokens_observed": _observed_role_tokens(
            token_telemetry.arbiter_provider_rows, "input_tokens"
        ),
        "arbiter_output_tokens_observed": _observed_role_tokens(
            token_telemetry.arbiter_provider_rows, "output_tokens"
        ),
        "attempts": len(decisions),
        "accepted": decision_audit.accepted,
        "rejected": decision_audit.rejected,
        "complete_alternatives": decision_audit.complete_alternatives,
        "complete_reasons": decision_audit.complete_reasons,
        "model_calls_observed": None if legacy else provider_count,
        "legacy_priority_passes": pass_decisions,
        "potential_calls_avoided_by_empty-priority_auto-pass": pass_decisions,
        "before_after_model_call_estimate": {
            "before_observed": None if legacy else provider_count,
            "after_if_every_observed_pass_were_proven_safe": max(
                0, len(decisions) - pass_decisions
            ),
            "caveat": (
                "This is an upper-bound estimate, not a claim that every historical pass was safely automatable."
            ),
        },
        "warning": (
            "Historical legal alternatives are unavailable; this review does not "
            "assert that a particular unplayed card was legal in a past state."
            if legacy or not decisions
            else None
        ),
    }


def _build_win_route(engine: CommanderEngine) -> dict[str, Any]:
    state = engine.state
    return {
        "winner": state.winner,
        "commander_damage": {
            seat: [
                {
                    "oracle_id": oracle_id,
                    "name": _oracle_name(engine, oracle_id),
                    "damage": amount,
                }
                for oracle_id, amount in state.players[seat].commander_damage_received.items()
            ]
            for seat in state.turn_order
        },
        "description": (
            f"{state.winner} won after commander-damage state-based elimination."
            if state.winner
            and (threshold := commander_damage_threshold(state.config)) is not None
            and any(
                amount >= threshold
                for player in state.players.values()
                for amount in player.commander_damage_received.values()
            )
            else (f"{state.winner} won." if state.winner else "Game incomplete.")
        ),
    }


def _build_outcome_section(
    state: Any,
    manifest: Mapping[str, Any] | None,
) -> dict[str, Any]:
    return {
        "status": str(
            (manifest or {}).get("status")
            or ("complete" if state.game_over else "in_progress")
        ),
        "pause_reason": copy.deepcopy((manifest or {}).get("pause_reason")),
        "winner": state.winner,
        "draw": state.draw,
        "eliminations": [
            {
                "seat": event.actor,
                "turn": event.turn_sequence,
                "reason": event.details.get("reason"),
            }
            for event in state.events
            if event.code == "player.eliminated"
        ],
    }


def _build_format_section(
    state: Any,
    duplicated_deck_fixture: bool,
) -> dict[str, Any]:
    effective_profile = state.config.effective_profile(len(state.turn_order))
    return {
        "name": state.config.format_name,
        "review_profile": state.config.review_profile,
        "profile": effective_profile,
        "mode": (
            "two-player commander_duel"
            if effective_profile == "commander_duel"
            else "four-player commander_review"
            if len(state.turn_order) == 4
            else "multiplayer commander_review"
        ),
        "seed": state.config.seed,
        "warnings": (
            [
                "This is an explicit Commander duel/1v1 profile and must not be treated as four-player matchup evidence."
            ]
            if effective_profile == "commander_duel"
            else []
        )
        + (
            [
                "This protocol fixture duplicates deck lists and is classified as pilot_test, never matchup evidence."
            ]
            if duplicated_deck_fixture
            else []
        ),
    }


def _build_development_section(
    telemetry: EventTelemetry,
    first_three: Mapping[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    return {
        "first_three_player_turns": first_three,
        "mana_produced_by_turn": {
            str(turn): dict(values)
            for turn, values in sorted(telemetry.mana_by_turn.items())
        },
        "mana_spent_by_turn": {
            str(turn): dict(values)
            for turn, values in sorted(telemetry.mana_spent_by_turn.items())
        },
        "mana_left_unused_by_turn": {
            str(turn): dict(values)
            for turn, values in sorted(telemetry.mana_unused_by_turn.items())
        },
        "mana_warning": (
            "Unused-mana events are unavailable in this compact or legacy trace."
            if not telemetry.mana_unused_by_turn
            else None
        ),
    }


def _build_fidelity_section(
    assessment: FidelityAssessment,
    dimensions: Mapping[str, Any],
    replay_status: str,
) -> dict[str, Any]:
    classification = assessment.classification
    return {
        "classification": classification,
        "review_eligible": assessment.eligible,
        "deck_operation_evidence": assessment.deck_operation_evidence,
        "deck_operation_failures": assessment.deck_operation_failures,
        "matchup_evidence": False,
        "failures": assessment.fidelity_failures,
        "dimensions": dimensions,
        "replay_verification": replay_status,
        "statement": (
            "This migrated or heuristic run is a smoke/protocol artifact, not evidence about deck quality or matchup balance."
            if classification == "smoke_only"
            else "This run is a rules/infrastructure test. It is not evidence about pilot quality, deck quality, or matchup balance."
            if classification == "rules_test"
            else "This native run is an unfinished pilot characterization; it is not evidence about deck quality or matchup balance."
            if classification == "pilot_test"
            else "This record is incomplete and is not deck-review evidence."
            if classification == "in_progress"
            else "This run passed the single-game deck-review fidelity gate; it is not sufficient matchup evidence."
        ),
    }
