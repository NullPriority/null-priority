from __future__ import annotations

"""Checkpoint/record serialization and sidecar loading helpers for CommanderSession."""

import copy
import json
from pathlib import Path
from typing import Any, Mapping

from .errors import GameRuleError
from .projection import ProjectionCursor
from .sealed_journal import SealedJournal
from .session_plans import load_persisted_plans


_DERIVED_REVIEW_FILES = ("review.json", "review.md", "hidden-information-audit.json")


def validate_save_preconditions(session: Any) -> None:
    from .schemes import SchemeEngine
    from .semantic_choices.clash import validate_clash_events

    if isinstance(session.engine, SchemeEngine) or session.state._scheme_registration is not None:
        raise GameRuleError("Cannot checkpoint a private scheme supplement")
    if (session.state.planar_table is not None
            or session.state.config.format_name.strip().casefold() == "planechase"
            or getattr(type(session.engine), "finish_planar_opening", None) is not None):
        raise GameRuleError("Cannot checkpoint a private planar setup")
    if (session._draft_manifest or getattr(session.state, "_draft_colors", ())
            or getattr(session.state, "_registered_reveals", ())):
        raise GameRuleError("Cannot checkpoint private commander colors")
    if session.draft_notes or session._draft_registration is not None:
        raise GameRuleError("Cannot checkpoint private draft notes")
    if session._subgame_active or session._clash_active:
        raise GameRuleError("Cannot checkpoint a suspended main game")
    validate_clash_events(session.state.events)


def prepare_semantic_snapshot(
    session: Any,
    directory: Path,
    *,
    reuse_semantic_snapshot: bool,
    save_semantics: Any,
    provenance_fn: Any,
) -> tuple[Any, Any]:
    registry = session.engine.semantics
    registry.path = directory / "semantics.json"
    saved_semantics = save_semantics(registry, reuse_unchanged=reuse_semantic_snapshot)
    semantic_provenance = None
    if reuse_semantic_snapshot:
        session.state.seal_journals()
        if type(session.commands) is not SealedJournal:
            session.commands = SealedJournal(session.commands)
        if type(session.decisions) is not SealedJournal:
            session.decisions = SealedJournal(session.decisions)
        digest = registry.record_snapshot_digest
        cached = session._record_semantic_provenance
        if digest is not None and cached is not None and cached[0] == digest:
            semantic_provenance = cached[1]
        else:
            saved_semantics = json.loads(registry.path.read_bytes())
            semantic_provenance = provenance_fn(registry, saved_semantics)
            session._record_semantic_provenance = (digest, semantic_provenance) if digest is not None else None
    return saved_semantics, semantic_provenance


def write_session_sidecars(
    directory: Path,
    cursors: Mapping[str, ProjectionCursor],
    pilot_profiles: Mapping[str, Any],
    plans: Mapping[str, Any],
) -> None:
    cursor_payload = {
        principal: {
            "event_id": cursor.event_id,
            "snapshot": cursor.snapshot,
            "seen_oracles": sorted(cursor.seen_oracles),
            "packet_no": cursor.packet_no,
            "view_hash": cursor.view_hash,
        }
        for principal, cursor in cursors.items()
        if not principal.startswith("network:")
    }
    (directory / "cursors.json").write_text(
        json.dumps(cursor_payload, indent=2, sort_keys=True), encoding="utf-8"
    )
    (directory / "pilot-profiles.json").write_text(
        json.dumps(pilot_profiles, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    (directory / "plans.json").write_text(
        json.dumps(plans, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def write_or_clean_review_artifacts(
    directory: Path,
    engine: Any,
    decisions: Any,
    manifest: Mapping[str, Any],
    *,
    include_review: bool,
    write_privacy_audit: Any,
    write_review: Any,
) -> None:
    if include_review:
        write_privacy_audit(directory, decisions)
        write_review(
            directory,
            engine,
            decisions=decisions,
            manifest=manifest,
        )
        return
    # Reviews are derived analyst artifacts, not part of the durable
    # command commit.  Remove an older paused/final review after a
    # resumed live save rather than leaving a misleading snapshot.
    for name in _DERIVED_REVIEW_FILES:
        (directory / name).unlink(missing_ok=True)


def read_jsonl_entries(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def read_record_metadata(
    manifest: Mapping[str, Any],
    *,
    utc_now_fn: Any,
) -> tuple[str, str, str, dict[str, Any] | None]:
    created_at = str(manifest.get("created_at") or utc_now_fn())
    replay_mode = str(manifest.get("replay", {}).get("mode") or "command_replay")
    record_status = str(manifest.get("status") or "in_progress")
    pause_reason = (
        dict(manifest["pause_reason"])
        if isinstance(manifest.get("pause_reason"), Mapping)
        else None
    )
    return created_at, replay_mode, record_status, pause_reason


def read_session_sidecars(
    directory: Path,
    players: Mapping[str, Any],
) -> tuple[dict[str, ProjectionCursor], dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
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
    plans = load_persisted_plans(directory / "plans.json", players)
    return cursors, pilot_profiles, plans


def extract_manifest_provenance(
    manifest: Mapping[str, Any],
    pilot_profiles: Mapping[str, Any],
    *,
    has_record: bool,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any]]:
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
                "deck_list_fingerprint": player.get("deck_list_fingerprint") or player.get("deck_fingerprint"),
                "deck_source_fingerprint": player.get("deck_source_fingerprint"),
            }
            if player.get("profile_validation") is not None:
                profile_validation[f"pilot:{seat}"] = dict(player["profile_validation"])
        arena_metadata = dict(manifest.get("codex_arena") or {})
    for principal, profile in pilot_profiles.items():
        if (
            principal not in profile_validation
            and isinstance(profile, Mapping)
            and isinstance(profile.get("validation"), Mapping)
        ):
            profile_validation[str(principal)] = copy.deepcopy(dict(profile["validation"]))
    return deck_provenance, profile_validation, arena_metadata
