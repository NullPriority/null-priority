from __future__ import annotations

"""Bind authoritative look-back facts for one closed damage-loop cycle."""

from dataclasses import dataclass, replace

from .turn_history_model import TurnHistoryEvent


# This recipe accepts the current native occurrence order. Historical records
# and other loop shapes still use their existing engine execution path.
_CYCLE_KINDS = (
    "crime_committed",
    "card_arrived_graveyard",
    "permanent_died",
    "creature_died",
    "permanent_arrived_graveyard",
    "permanent_left",
    "permanent_sacrificed",
    "card_left_graveyard",
    "permanent_counter_received",
    "creature_counters_placed",
    "permanent_plus_one_counters_placed",
    "controlled_creature_plus_one_counters_placed",
    "permanent_entered",
    "creature_counters_placed",
    "permanent_plus_one_counters_placed",
    "controlled_creature_plus_one_counters_placed",
    "player_lost_life",
    "player_damaged",
)


@dataclass(frozen=True, slots=True)
class LoopTurnFactBindings:
    activation_stack_id: str
    target: str
    departing: str
    graveyard: str
    returning: str

    def __post_init__(self) -> None:
        incarnations = (self.departing, self.graveyard, self.returning)
        if any(type(value) is not str or not value for value in (self.activation_stack_id, self.target, *incarnations)):
            raise ValueError("Native loop facts require named participants and object incarnations.")
        identity, separator, ordinal = self.departing.rpartition("@")
        if (not identity or not separator or not ordinal.isascii() or not ordinal.isdecimal()
                or str(int(ordinal)) != ordinal
                or self.graveyard != f"{identity}@{int(ordinal) + 1}"
                or self.returning != f"{identity}@{int(ordinal) + 2}"):
            raise ValueError("Native loop facts require consecutive incarnations of one physical object.")


@dataclass(frozen=True, slots=True)
class LoopTurnFactProgram:
    """A native fact witness with slots whose runtime identities can change.

    The closed-loop executor must establish the semantic equivalence of later
    cycles and allocate their bindings using the current native owners. This
    object makes no state mutations and supplies no consent or replay authority.
    """

    witness: tuple[TurnHistoryEvent, ...]
    bindings: LoopTurnFactBindings

    @classmethod
    def from_native_cycle(cls, rows: tuple[TurnHistoryEvent, ...]) -> LoopTurnFactProgram:
        if tuple(row.kind for row in rows) != _CYCLE_KINDS:
            raise ValueError("Native turn facts do not match this loop's history program.")

        crime, loss, damage = rows[0], rows[-2], rows[-1]
        bindings = LoopTurnFactBindings(
            activation_stack_id=crime.target, target=loss.target,
            departing=rows[2].object_incarnation, graveyard=rows[1].object_incarnation,
            returning=rows[8].object_incarnation,
        )
        feeder = rows[13].object_incarnation
        expected_incarnations = (
            None, bindings.graveyard, bindings.departing, bindings.departing,
            bindings.departing, bindings.departing, bindings.departing, bindings.graveyard,
            bindings.returning, bindings.returning, bindings.returning, bindings.returning,
            bindings.returning, feeder, feeder, feeder, None, bindings.departing,
        )
        scoped_rows = rows[1:-2]
        if (feeder is None or feeder in (bindings.departing, bindings.graveyard, bindings.returning)
                or tuple(row.object_incarnation for row in rows) != expected_incarnations
                or any(row.target is not None or row.target_kind is not None for row in scoped_rows)
                or any(row.target_object_incarnation is not None for row in rows)
                or (crime.target_kind, loss.target_kind, damage.target_kind) != ("stack_object", "player", "player")
                or damage.target != bindings.target or loss.amount != 1 or damage.amount != 1):
            raise ValueError("Native turn facts have a different source, recipient, or incarnation layout.")
        return cls(rows, bindings)

    def bind(self, occurrence: LoopTurnFactBindings) -> tuple[TurnHistoryEvent, ...]:
        prior = self.bindings
        feeder = self.witness[13].object_incarnation
        if (feeder in (occurrence.departing, occurrence.graveyard, occurrence.returning)
                or occurrence.target == self.witness[-1].actor):
            raise ValueError("Loop fact bindings overlap with the fixed source or participant.")
        mapping = {
            prior.departing: occurrence.departing,
            prior.graveyard: occurrence.graveyard,
            prior.returning: occurrence.returning,
        }
        return tuple(
            replace(
                row,
                object_incarnation=mapping.get(row.object_incarnation, row.object_incarnation),
                target=(
                    occurrence.activation_stack_id if row.target_kind == "stack_object" else
                    occurrence.target if row.target_kind == "player" else row.target
                ),
            )
            for row in self.witness
        )


def prior_native_cycle(
    history: list[TurnHistoryEvent], *, proposer: str, moving_object: str, feeder_incarnation: str,
) -> LoopTurnFactProgram | None:
    """Find a prior rules-history witness for the same physical sources."""
    size = len(_CYCLE_KINDS)
    for end in range(len(history), size - 1, -1):
        if history[end - 1].kind != _CYCLE_KINDS[-1] or history[end - 1].actor != proposer:
            continue
        rows = tuple(history[end - size:end])
        if rows[0].actor != proposer or rows[13].object_incarnation != feeder_incarnation:
            continue
        try:
            candidate = LoopTurnFactProgram.from_native_cycle(rows)
        except ValueError:
            continue
        if candidate.bindings.departing.rpartition("@")[0] == moving_object:
            return candidate
    return None
