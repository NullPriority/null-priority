from __future__ import annotations

import copy
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from .engine import CommanderEngine
from .model import Event
from .preflight import card_semantic_status
from .report_events import _card_by_ref, _name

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
