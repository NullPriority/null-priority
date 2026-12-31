from __future__ import annotations

from typing import Any, Mapping


def _render_size_comparison(size: Mapping[str, Any]) -> list[str]:
    return [
        "",
        "### Record size",
        "",
        f"- Legacy monolith: {size.get('legacy_game_json_bytes')} bytes.",
        f"- Current checkpoint: {size.get('checkpoint_bytes')} bytes.",
        f"- Command/event/decision journals: {size.get('command_journal_bytes')}/"
        f"{size.get('event_journal_bytes')}/{size.get('decision_journal_bytes')} bytes.",
        f"- Manifest: {size.get('manifest_bytes')} bytes; derived review: "
        f"{size.get('review_artifact_bytes')} bytes.",
        f"- Resumable core: {size.get('resumable_core_bytes')} bytes; "
        f"complete record: {size.get('complete_record_bytes')} bytes.",
        f"- Reduction before derived review: {size.get('percent_smaller_before_derived_review')}%.",
    ]


def _render_turn_section(turn: Mapping[str, Any]) -> list[str]:
    label = (
        "Setup"
        if turn["turn"] == 0
        else f"Turn {turn['turn']} ({turn['active_player']})"
    )
    lines = [f"### {label}", ""]
    for event in turn["events"]:
        lines.append(f"- {event['summary']}")
    for opportunity in turn.get("action_opportunities", []):
        if (
            opportunity.get("seat") != turn.get("active_player")
            or opportunity.get("phase") not in {"precombat_main", "postcombat_main"}
        ):
            continue
        invalidated = opportunity.get("yield_invalidated_by")
        if invalidated:
            lines.append(
                f"- Previous yield expired by {invalidated} before "
                f"{opportunity['phase'].replace('_', ' ')}."
            )
        if opportunity.get("legal_land_plays"):
            lines.append(
                "- Legal land plays: "
                + ", ".join(opportunity["legal_land_plays"])
                + "."
            )
        if opportunity.get("legal_casts"):
            lines.append(
                "- Currently payable casts: "
                + ", ".join(opportunity["legal_casts"])
                + "."
            )
        if opportunity.get("chosen_action_id"):
            lines.append(
                f"- Pilot chose {opportunity['chosen_action_id']}. "
                f"Plan: {opportunity.get('plan') or 'UNSPECIFIED'}."
            )
        lines.append(
            "- No meaningful decision window was suppressed."
            if not opportunity.get("incorrectly_suppressed")
            else "- Infrastructure failure: this meaningful decision window was suppressed."
        )
    for decision in turn.get("decisions", []):
        if decision.get("legacy_incomplete"):
            lines.append(
                "- Decision audit: migrated v2 entry; no historical reason "
                "or complete legal-action catalog is available."
            )
            continue
        plan = decision.get("plan") or "UNSPECIFIED"
        reason = decision.get("reason") or "No reason recorded."
        lines.append(f"- Decision — Plan: {plan}. Reason: {reason}")
    lines.append("")
    return lines


def review_markdown(review: Mapping[str, Any]) -> str:
    fidelity = review["fidelity"]
    lines = [
        "# Commander game review",
        "",
        f"Game: {review['game_id']}",
        f"Outcome: {review['outcome']['winner'] or review['outcome']['status']}",
        f"Profile: {review['format']['profile']}",
        f"Fidelity: **{fidelity['classification']}** — review eligible: **{str(fidelity['review_eligible']).lower()}**",
        "",
        fidelity["statement"],
        "",
        "## Players",
        "",
    ]
    for seat, player in review["players"].items():
        spells = ", ".join(item["name"] for item in player["spells_cast"]) or "none"
        commander_damage = sum(player["commander_damage_received"].values())
        commander_sources = (
            ", ".join(
                f"{item['damage']} from {item['name']}"
                for item in player["commander_damage_sources"]
            )
            or "none"
        )
        lines.append(
            f"- {seat} ({player['deck']}): {player['turns_begun']} turns, "
            f"{player['lands_played']} lands, spells {spells}, "
            f"{player['cleanup_discards']} cleanup discards, "
            f"{commander_damage} commander damage received ({commander_sources})."
        )
    lines.extend(
        [
            "",
            "## Audit findings",
            "",
            f"- Land plays: {review['land_entry']['plays']}; entry-state conflicts: {review['land_entry']['conflict_count']}.",
            f"- Fetchland activations: {review['fetchlands']['activations']}; resolved searches: {review['fetchlands']['searches_resolved']}.",
            f"- Pilot decision attempts: {review['pilot_audit']['attempts']}; accepted: {review['pilot_audit']['accepted']}; rejected: {review['pilot_audit']['rejected']}.",
            f"- Provider calls observed: pilots {review['pilot_audit']['pilot_invocations_observed']}; "
            f"arbiter {review['pilot_audit']['arbiter_invocations_observed']}; "
            f"token status {review['pilot_audit']['token_measurement_status']}.",
            f"- Semantic coverage: {review['semantic_coverage']['status']}.",
        ]
    )
    pause = review["outcome"].get("pause_reason")
    if review["outcome"].get("status") == "paused" and pause:
        lines.extend(
            [
                f"- Infrastructure status: paused for {pause.get('kind')} "
                f"at {pause.get('decision_id')} "
                f"({pause.get('label') or 'unlabeled decision'}).",
                "- Replay verification applies to the accepted-command prefix; "
                "it does not imply that the game ended.",
            ]
        )
    lines.extend(["", "### Fidelity dimensions", ""])
    lines.extend(
        f"- {name}: {value}"
        for name, value in fidelity["dimensions"].items()
    )
    if review.get("size_comparison"):
        lines.extend(_render_size_comparison(review["size_comparison"]))
    if review["land_entry"]["conflicts"]:
        lines.extend(["", "### Land-entry conflicts", ""])
        for conflict in review["land_entry"]["conflicts"]:
            lines.append(
                f"- Turn {conflict['turn']} {conflict['seat']} — {conflict['name']}: "
                f"recorded tapped={conflict['recorded_tapped']}, "
                f"expected={conflict['expected_tapped']} ({conflict['basis']})."
            )
    if fidelity["failures"]:
        lines.extend(["", "### Fidelity gate failures", ""])
        lines.extend(f"- {failure}" for failure in fidelity["failures"])
    lines.extend(["", "## Meaningful turn history", ""])
    for turn in review["turns"]:
        lines.extend(_render_turn_section(turn))
    return "\n".join(lines).rstrip() + "\n"
