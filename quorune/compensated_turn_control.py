"""Versioned current and pending grants over the existing turn queue."""

from collections.abc import Mapping
from dataclasses import dataclass

COMPENSATION_FIELD = "turn_control_compensation_version"
COMPENSATED_CONTROL_CAPABILITY = "turn.control.compensated_target_opponent"
PENDING_GRANTS = "next_turn_control_grants"
ACTIVE_GRANTS = "current_turn_control_grants"


@dataclass(frozen=True, slots=True)
class TurnControlGrant:
    controller: str
    compensation_source: str | None = None

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller:
            raise ValueError("A turn control grant requires its controller")
        source = self.compensation_source
        if source is not None and (type(source) is not str or not source or source.startswith("$")):
            raise ValueError("Compensation requires a public resolved source")

    def to_dict(self):
        return {"schema_version": 1, "controller": self.controller, "compensation_source": self.compensation_source}

    @classmethod
    def from_dict(cls, raw):
        if (not isinstance(raw, Mapping) or set(raw) != {"schema_version", "controller", "compensation_source"}
                or type(raw["schema_version"]) is not int or raw["schema_version"] != 1):
            raise ValueError("Turn-control grants have a closed versioned shape")
        return cls(raw["controller"], raw["compensation_source"])


def read_turn_control_grants(stats, field):
    if field not in stats:
        return ()
    rows = stats[field]
    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError("A present turn-control journal must contain its typed grants")
    return tuple(TurnControlGrant.from_dict(row) for row in rows)


def pending_grants_with_control(stats, grant):
    """Preserve the older grant on overlap so departure can restore it."""
    prior = stats.get("next_turn_controlled_by")
    if prior is None and grant.compensation_source is None and PENDING_GRANTS not in stats:
        return ()
    pending = read_turn_control_grants(stats, PENDING_GRANTS)
    if prior is not None:
        if pending:
            raise ValueError("Pending turn control has conflicting representations")
        pending = (TurnControlGrant(prior),)
    return (*pending, grant)


def current_compensated_turn_controller(state, actor, *, subject=None):
    player = state.players[actor]
    if state.game_over or state.current_turn is None or state.active_player != actor or state.current_turn.player != actor:
        return None
    grants = read_turn_control_grants(player.stats, ACTIVE_GRANTS)
    controller = next((grant.controller for grant in reversed(grants)
                       if grant.controller in state.players and state.players[grant.controller].in_game), None)
    # Suppress self-delegation only for the seat whose decision is at issue.
    return controller if controller != (actor if subject is None else subject) else None
