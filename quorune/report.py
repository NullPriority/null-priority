from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from .commander import commander_damage_threshold
from .engine import CommanderEngine
from .model import Event
from .preflight import card_semantic_status
from .report_coverage import (
    LEGACY_PLACEHOLDERS,
    PIVOTAL_EVENT_CODES,
    _assess_fidelity,
    _build_manifest_context,
    _collect_event_telemetry,
    _evaluate_decision_audit,
    _evaluate_opportunities,
    _is_typed_library_search_activation,
    _land_entry_review,
    _opening_hands,
    _semantic_coverage as _compute_semantic_coverage,
)
from .report_sections import (
    _annotate_turn_groups,
    _build_development_section,
    _build_fidelity_dimensions,
    _build_fidelity_section,
    _build_format_section,
    _build_opportunity_audit,
    _build_outcome_section,
    _build_pilot_audit,
    _build_players_section,
    _build_win_route,
    _collect_token_telemetry,
    _first_three_player_turns,
    _stranded_cards,
    _suspected_pilot_mistakes,
)
from .report_events import (
    MEANINGFUL_CODES,
    _card_by_ref,
    _event_description,
    _format_mana,
    _name,
    _oracle_name,
    _turn_groups,
)
from .report_markdown import review_markdown


def _semantic_coverage(engine: CommanderEngine) -> dict[str, Any]:
    return _compute_semantic_coverage(
        engine,
        semantic_status_fn=card_semantic_status,
    )


def derive_review(
    engine: CommanderEngine,
    *,
    decisions: Sequence[Mapping[str, Any]] = (),
    manifest: Mapping[str, Any] | None = None,
    record_directory: str | Path | None = None,
) -> dict[str, Any]:
    state = engine.state
    by_ref = _card_by_ref(engine)
    telemetry = _collect_event_telemetry(engine, by_ref)
    land_review = _land_entry_review(engine)
    semantics = _semantic_coverage(engine)
    manifest_ctx = _build_manifest_context(state, manifest)
    opp_stats = _evaluate_opportunities(state, manifest_ctx)
    decision_audit = _evaluate_decision_audit(state, decisions)
    assessment = _assess_fidelity(
        state,
        decisions,
        land_review,
        semantics,
        decision_audit,
        opp_stats,
        manifest_ctx,
    )
    turns_begun = {
        seat: state.players[seat].turns_begun for seat in state.turn_order
    }
    turn_groups = _turn_groups(state.events, engine)
    _annotate_turn_groups(engine, turn_groups, decisions, opp_stats.opportunities)
    first_three = _first_three_player_turns(state, turn_groups)
    stranded = _stranded_cards(state)
    suspected_pilot = _suspected_pilot_mistakes(
        decisions, opp_stats.opportunities
    )
    dimensions = _build_fidelity_dimensions(
        state,
        land_review,
        semantics,
        opp_stats,
        decision_audit,
        manifest_ctx,
        assessment.deck_operation_evidence,
    )
    token_telemetry = _collect_token_telemetry(
        decisions,
        decision_audit.legacy_decisions,
        opp_stats.opportunities,
        record_directory,
    )
    report: dict[str, Any] = {
        "schema_version": 1,
        "game_id": state.game_id,
        "outcome": _build_outcome_section(state, manifest),
        "format": _build_format_section(
            state, manifest_ctx.duplicated_deck_fixture
        ),
        "opening_hands": _opening_hands(engine),
        "players": _build_players_section(
            engine, telemetry, turns_begun, stranded
        ),
        "land_entry": land_review,
        "fetchlands": {
            "activations": sum(
                _is_typed_library_search_activation(engine, event, by_ref)
                for event in state.events
            ),
            "searches_resolved": telemetry.counts["library.search"],
        },
        "development": _build_development_section(telemetry, first_three),
        "tutors_and_searches": telemetry.tutors,
        "interaction_opportunities": {
            **_build_opportunity_audit(opp_stats, suspected_pilot),
        },
        "pivotal_timeline": [
            {
                "turn": event.turn_sequence,
                "actor": event.actor,
                "code": event.code,
                "summary": event.summary,
            }
            for event in state.events
            if event.code in PIVOTAL_EVENT_CODES
        ],
        "suspected_pilot_mistakes": suspected_pilot,
        "suspected_rules_or_semantics_failures": {
            "land_entry_conflicts": land_review["conflicts"],
            "unresolved_relevant_semantics": semantics["unresolved_relevant"],
            "decision_opportunity_infrastructure": [
                {
                    "turn": row.get("turn_sequence"),
                    "seat": row.get("seat"),
                    "phase": row.get("phase"),
                    "action_signature": row.get("action_signature"),
                    "finding": "Meaningful action window was not delivered.",
                }
                for row in opp_stats.opportunities
                if row.get("incorrectly_suppressed")
            ],
        },
        "win_route": _build_win_route(engine),
        "semantic_coverage": semantics,
        "pilot_audit": _build_pilot_audit(
            decisions, decision_audit, opp_stats, manifest_ctx, token_telemetry
        ),
        "trace": {
            "authoritative_events_in_memory": len(state.events),
            "events_by_code": dict(sorted(telemetry.counts.items())),
        },
        "turns": turn_groups,
        "fidelity": _build_fidelity_section(
            assessment, dimensions, manifest_ctx.replay_status
        ),
    }
    if record_directory:
        from .review_artifacts import record_size_comparison

        report["size_comparison"] = record_size_comparison(
            record_directory,
            manifest=manifest,
        )
    return report


def write_review_artifacts(
    directory: str | Path,
    engine: CommanderEngine,
    *,
    decisions: Sequence[Mapping[str, Any]] = (),
    manifest: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compatibility facade for the derived review-artifact owner."""

    from .review_artifacts import write_review_artifacts as write_artifacts

    return write_artifacts(
        directory,
        engine,
        decisions=decisions,
        manifest=manifest,
    )


def concise_report(engine: CommanderEngine) -> str:
    return review_markdown(derive_review(engine))


def load_review(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    if path.is_dir():
        path = path / "review.json"
    return json.loads(path.read_text(encoding="utf-8"))
