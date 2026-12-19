from __future__ import annotations

"""CR 701.34b — Two-Headed Giant shared-team poison recipient selection for Proliferate.

In a Two-Headed Giant game, poison counters are shared by the team. If more
than one player on a team is chosen while proliferating, only one of those
players can be given an additional poison counter, and the player who
proliferates chooses which player that is.
"""

from typing import Any, Mapping, Sequence

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import ProliferateIntent, ProliferateSubject
from ..team import TeamLedger


SHARED_POISON_PENDING_TEAMS = "_thg_poison_pending_teams"
SHARED_POISON_RECIPIENTS = "_thg_poison_recipients"
SHARED_POISON_SUBJECTS = "_thg_poison_subjects"
SHARED_POISON_CHOOSE_PHASE_OUT = "_thg_poison_choose_phase_out"
SHARED_POISON_CHOICE_FIELD = "poison_recipient"


def _team_key(team: Sequence[str]) -> str:
    return "|".join(sorted(team))


def _team_for_seat(
    shared_poison_groups: Sequence[Sequence[str]],
    seat: str,
) -> tuple[str, ...] | None:
    for group in shared_poison_groups:
        if seat in group:
            return tuple(sorted(group))
    return None


def _poisoned_player_groups(
    subjects: Sequence[ProliferateSubject],
    shared_poison_groups: Sequence[Sequence[str]],
) -> dict[tuple[str, ...], list[str]]:
    grouped: dict[tuple[str, ...], list[str]] = {}
    if not shared_poison_groups:
        return grouped
    for subject in subjects:
        if subject.subject_kind != "player" or "poison" not in subject.counter_names:
            continue
        team = _team_for_seat(shared_poison_groups, subject.subject_id)
        if team is None:
            continue
        grouped.setdefault(team, []).append(subject.subject_id)
    return grouped


def shared_poison_conflicts(
    subjects: Sequence[ProliferateSubject],
    shared_poison_groups: Sequence[Sequence[str]],
) -> tuple[tuple[str, ...], ...]:
    """Return each 2HG team where more than one poisoned teammate was chosen."""
    grouped = _poisoned_player_groups(subjects, shared_poison_groups)
    conflicts = [
        tuple(sorted(set(seats)))
        for _team, seats in sorted(grouped.items())
        if len(set(seats)) > 1
    ]
    return tuple(conflicts)


def validate_no_duplicate_team_poison_subjects(
    subjects: Sequence[ProliferateSubject],
    ledger: TeamLedger,
) -> None:
    """Fail closed if a ProliferateIntent would give poison to >1 teammate in 2HG."""
    if not ledger.pairs:
        return
    conflicts = shared_poison_conflicts(subjects, ledger.pairs)
    if conflicts:
        joined = ", ".join("/".join(team) for team in conflicts)
        raise ValueError(
            f"CR 701.34b: only one player on a Two-Headed Giant team may receive "
            f"an additional poison counter when proliferating (conflict: {joined})"
        )


def teams_receiving_poison(
    subjects: Sequence[ProliferateSubject],
    ledger: TeamLedger,
) -> set[tuple[str, ...]]:
    """Return 2HG teams that have an explicit poison recipient in ``subjects``."""
    if not ledger.pairs:
        return set()
    return set(_poisoned_player_groups(subjects, ledger.pairs))


def dedupe_team_poison_subjects(
    subjects: Sequence[ProliferateSubject],
    shared_poison_groups: Sequence[Sequence[str]],
    recipients_by_team: Mapping[str, str],
) -> tuple[ProliferateSubject, ...]:
    """Strip poison from non-chosen teammates, preserving all other counters."""
    conflicts = shared_poison_conflicts(subjects, shared_poison_groups)
    if not conflicts:
        if recipients_by_team:
            raise ValueError("Unexpected Two-Headed Giant poison recipient choices")
        return tuple(subjects)

    conflict_by_key = {_team_key(members): set(members) for members in conflicts}
    if set(recipients_by_team) != set(conflict_by_key):
        raise ValueError(
            "CR 701.34b requires exactly one poison recipient choice per conflicting team"
        )
    chosen_by_team_key: dict[str, str] = {}
    for key, members in conflict_by_key.items():
        seat = recipients_by_team[key]
        if type(seat) is not str or seat not in members:
            raise ValueError(
                f"CR 701.34b poison recipient {seat!r} is not a chosen poisoned teammate"
            )
        chosen_by_team_key[key] = seat

    result: list[ProliferateSubject] = []
    for subject in subjects:
        if subject.subject_kind == "player" and "poison" in subject.counter_names:
            matching_key = next(
                (key for key, members in conflict_by_key.items() if subject.subject_id in members),
                None,
            )
            if matching_key is not None and chosen_by_team_key[matching_key] != subject.subject_id:
                remaining = tuple(name for name in subject.counter_names if name != "poison")
                if not remaining:
                    continue
                result.append(
                    ProliferateSubject(
                        subject_kind=subject.subject_kind,
                        subject_id=subject.subject_id,
                        ref=subject.ref,
                        counter_names=remaining,
                        logical_object_id=subject.logical_object_id,
                    )
                )
                continue
        result.append(subject)
    return tuple(result)


def serialize_proliferate_subjects(
    subjects: Sequence[ProliferateSubject],
) -> tuple[dict[str, Any], ...]:
    return tuple(
        {
            "subject_kind": subject.subject_kind,
            "subject_id": subject.subject_id,
            "ref": subject.ref,
            "counter_names": list(subject.counter_names),
            "logical_object_id": subject.logical_object_id,
        }
        for subject in subjects
    )


def deserialize_proliferate_subjects(
    raw: Any,
) -> tuple[ProliferateSubject, ...]:
    if not isinstance(raw, (list, tuple)):
        raise ValueError("Serialized Proliferate subjects must be a sequence")
    subjects: list[ProliferateSubject] = []
    for entry in raw:
        if not isinstance(entry, Mapping) or set(entry) != {
            "subject_kind",
            "subject_id",
            "ref",
            "counter_names",
            "logical_object_id",
        }:
            raise ValueError("Serialized Proliferate subject fields are malformed")
        subjects.append(
            ProliferateSubject(
                subject_kind=entry["subject_kind"],
                subject_id=entry["subject_id"],
                ref=entry["ref"],
                counter_names=tuple(entry["counter_names"]),
                logical_object_id=entry["logical_object_id"],
            )
        )
    return tuple(subjects)


def is_team_poison_repeat_effect(effect: Mapping[str, Any]) -> bool:
    return isinstance(effect, Mapping) and SHARED_POISON_PENDING_TEAMS in effect


def build_team_poison_repeat_effect(
    *,
    subjects: Sequence[ProliferateSubject],
    conflicts: Sequence[tuple[str, ...]],
    actor: str,
    stack_label: str,
    source_ref: str | None,
    choose_phase_out: bool,
) -> FrozenMap:
    return FrozenMap(
        {
            "op": "proliferate",
            "_choice_actor": actor,
            "_stack_label": stack_label,
            "_source_ref": source_ref,
            SHARED_POISON_CHOOSE_PHASE_OUT: choose_phase_out,
            SHARED_POISON_SUBJECTS: serialize_proliferate_subjects(subjects),
            SHARED_POISON_PENDING_TEAMS: tuple(tuple(team) for team in conflicts),
            SHARED_POISON_RECIPIENTS: {},
        }
    )


def prepare_team_poison_choice(effect: Mapping[str, Any], context: Any):
    from ..semantic_choices.model import (
        ScalarChoice,
        SemanticChoiceError,
        SemanticChoicePreparation,
        SemanticChoiceRequest,
    )

    pending = effect.get(SHARED_POISON_PENDING_TEAMS)
    if (
        not isinstance(pending, (list, tuple))
        or not pending
        or any(
            not isinstance(team, (list, tuple))
            or len(team) < 2
            or any(type(seat) is not str or not seat for seat in team)
            for team in pending
        )
    ):
        raise SemanticChoiceError("Two-Headed Giant poison recipient choice state is malformed")
    current_team = tuple(pending[0])
    if any(seat not in context.query.active_seats for seat in current_team):
        raise SemanticChoiceError("A chosen Two-Headed Giant teammate is no longer in the game")
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt=(
                "CR 701.34b: Choose which player on the team receives the "
                "additional poison counter."
            ),
            choice=ScalarChoice(
                field_name=SHARED_POISON_CHOICE_FIELD,
                legal_values=current_team,
            ),
            public_context=FrozenMap(
                {
                    "stack": context.stack_ref,
                    "operation": "proliferate",
                    "rule": "701.34b",
                    "team": current_team,
                }
            ),
        ),
        continuation_effect=FrozenMap(dict(effect)),
    )


def complete_team_poison_choice(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
):
    from ..semantic_choices.model import (
        SemanticChoiceCompletion,
        SemanticChoiceError,
    )

    effect = continuation.effect
    pending = effect.get(SHARED_POISON_PENDING_TEAMS)
    if not isinstance(pending, (list, tuple)) or not pending:
        raise SemanticChoiceError("Two-Headed Giant poison recipient choice state is malformed")
    current_team = tuple(pending[0])
    chosen = response.get(SHARED_POISON_CHOICE_FIELD)
    if type(chosen) is not str or chosen not in current_team:
        raise SemanticChoiceError(
            "Chosen Two-Headed Giant poison recipient is not one of the selected teammates"
        )
    if chosen not in query.active_seats or "poison" not in query.player_counters(chosen):
        raise SemanticChoiceError(
            "Chosen Two-Headed Giant poison recipient no longer has poison counters"
        )
    existing_recipients = effect.get(SHARED_POISON_RECIPIENTS)
    if not isinstance(existing_recipients, Mapping):
        raise SemanticChoiceError("Two-Headed Giant poison recipients mapping is malformed")
    updated_recipients = dict(existing_recipients)
    updated_recipients[_team_key(current_team)] = chosen
    remaining_teams = tuple(tuple(team) for team in pending[1:])
    if remaining_teams:
        return SemanticChoiceCompletion(
            repeat_effect=FrozenMap(
                {
                    **dict(effect),
                    SHARED_POISON_PENDING_TEAMS: remaining_teams,
                    SHARED_POISON_RECIPIENTS: updated_recipients,
                }
            )
        )
    try:
        raw_subjects = deserialize_proliferate_subjects(effect.get(SHARED_POISON_SUBJECTS))
        shared_groups = getattr(query, "shared_poison_groups", ())
        deduped = dedupe_team_poison_subjects(raw_subjects, shared_groups, updated_recipients)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    actor = str(effect["_choice_actor"])
    source_ref = effect.get("_source_ref")
    choose_phase_out = bool(effect.get(SHARED_POISON_CHOOSE_PHASE_OUT, False))
    return SemanticChoiceCompletion(
        intents=(
            ProliferateIntent(
                actor=actor,
                subjects=deduped,
                choose_phase_out=choose_phase_out,
                reason=str(effect["_stack_label"]),
                source_ref=str(source_ref) if source_ref is not None else None,
            ),
        )
    )


__all__ = [
    "SHARED_POISON_CHOOSE_PHASE_OUT",
    "SHARED_POISON_CHOICE_FIELD",
    "SHARED_POISON_PENDING_TEAMS",
    "SHARED_POISON_RECIPIENTS",
    "SHARED_POISON_SUBJECTS",
    "build_team_poison_repeat_effect",
    "complete_team_poison_choice",
    "dedupe_team_poison_subjects",
    "deserialize_proliferate_subjects",
    "is_team_poison_repeat_effect",
    "prepare_team_poison_choice",
    "serialize_proliferate_subjects",
    "shared_poison_conflicts",
    "teams_receiving_poison",
    "validate_no_duplicate_team_poison_subjects",
]
