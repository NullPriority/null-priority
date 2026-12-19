from __future__ import annotations

"""Closed variable ``Suspend X—{X}... . X can't be 0.`` model and runtime (CR 702.62a).

Handles all five printed Commander-legal variable Suspend X cards:
- Benalish Commander (``Suspend X—{X}{W}{W}. X can't be 0.``)
- Roiling Horror (``Suspend X—{X}{B}{B}{B}. X can't be 0.``)
- Fungal Behemoth (``Suspend X—{X}{G}{G}. X can't be 0.``)
- Aeon Chronicler (``Suspend X—{X}{3}{U}. X can't be 0.``)
- Detritivore (``Suspend X—{X}{3}{R}. X can't be 0.``)

Strictly rejects bare ``Suspend X—{X}...`` without the printed ``X can't be 0.``
clause so existing negative compiler assertions remain intact.
"""

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import re
from typing import Any

from ..cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
    FIXED_CAST_LIFECYCLE_RUNTIME_EVENT,
    FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
)
from ..counter_placement import (
    CounterPlacementError,
    CounterPlacementRequest,
    commit_prepared_counter_placements,
    prepare_counter_placements,
)
from ..errors import GameRuleError, StateInvariantError
from ..mana_undo import clear_mana_undo_stack
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import mana_cost_to_vector, stable_json
from .action_proposals import ActionOffer, freeze_json
from .cast_spell_suspend import CastSuspendedExile, EXILE_MARKER


VARIABLE_SUSPEND_CAPABILITY_ID = "casting.suspend.variable_x"
VARIABLE_SUSPEND_HANDLER_ID = "casting.suspend.variable-x.v1"
VARIABLE_SUSPEND_TEMPLATE_ID = "variable-suspend-x-cast-lifecycle-v1"
VARIABLE_SUSPEND_MECHANIC_ID = "variable-suspend-x"
VARIABLE_SUSPEND_EXILE_MARKER = "variable_suspend_exile"

VARIABLE_SUSPEND_DEPENDENCIES: tuple[str, ...] = (
    VARIABLE_SUSPEND_CAPABILITY_ID,
    FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
    FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
    "counter.placement.quantity_replacement",
    "zone.change.destination_replacement",
)

_ABILITY_ID = re.compile(r"^ab[1-9][0-9]*$")
_MANA_FIELDS = ("GENERIC", "W", "U", "B", "R", "G", "C")
_ORDINARY_TAIL = r"(?:\{(?:0|[1-9][0-9]*|[WUBRGC])\})+"
_VARIABLE_SUSPEND = re.compile(
    rf"^Suspend X[\-\u2013\u2014\ufffd]"
    rf"(?P<cost>\{{X\}}{_ORDINARY_TAIL})\.\s+"
    r"X can['\u2019]t be 0\.(?:\s+\(.*\))?$",
    re.IGNORECASE,
)


class VariableSuspendError(ValueError):
    """A variable Suspend descriptor or submitted X choice is invalid."""


def is_variable_suspend_value(value: str) -> bool:
    """Return True only for the closed ``X—{X}... . X can't be 0.`` form."""
    if not isinstance(value, str):
        return False
    return _VARIABLE_SUSPEND.fullmatch(f"Suspend {value.strip()}") is not None


@dataclass(frozen=True, slots=True)
class VariableSuspendSpec:
    """One closed printed ``Suspend X—{X}<mana>. X can't be 0.`` ability."""

    ability_id: str
    line_index: int
    oracle_line: str
    cost_text: str
    fixed_mana_cost: FrozenMap
    min_x: int = 1
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise VariableSuspendError("Unsupported variable Suspend schema version")
        if type(self.ability_id) is not str or _ABILITY_ID.fullmatch(self.ability_id) is None:
            raise VariableSuspendError("Variable Suspend ability ID must be abN")
        if type(self.line_index) is not int or self.line_index < 0:
            raise VariableSuspendError("Variable Suspend line index must be nonnegative")
        if self.ability_id != f"ab{self.line_index + 1}":
            raise VariableSuspendError("Variable Suspend ability ID must match its line index")
        if type(self.oracle_line) is not str or not self.oracle_line:
            raise VariableSuspendError("Variable Suspend oracle_line is required")
        if type(self.min_x) is not int or self.min_x != 1:
            raise VariableSuspendError("Variable Suspend requires X >= 1")
        match = _VARIABLE_SUSPEND.fullmatch(self.oracle_line.strip())
        if match is None:
            raise VariableSuspendError("Oracle line is not a closed variable Suspend X ability")
        if (
            type(self.cost_text) is not str
            or match.group("cost").upper() != self.cost_text
            or not self.cost_text.startswith("{X}")
        ):
            raise VariableSuspendError("Variable Suspend cost_text must match its printed {X} cost")
        tail_cost = self.cost_text[3:]
        expected, complex_symbols = mana_cost_to_vector(tail_cost)
        if complex_symbols:
            raise VariableSuspendError("Variable Suspend fixed mana tail contains unsupported symbols")
        if not isinstance(self.fixed_mana_cost, FrozenMap):
            if not isinstance(self.fixed_mana_cost, Mapping):
                raise VariableSuspendError("Variable Suspend fixed_mana_cost must be a mapping")
            object.__setattr__(self, "fixed_mana_cost", FrozenMap(self.fixed_mana_cost))
        mana = thaw_value(self.fixed_mana_cost)
        if (
            set(mana) != set(_MANA_FIELDS)
            or any(type(v) is not int or v < 0 for v in mana.values())
            or mana != expected
        ):
            raise VariableSuspendError("Variable Suspend fixed_mana_cost does not match printed tail")

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(stable_json(self.to_dict()).encode("utf-8")).hexdigest()

    def requirements_for_x(self, x_value: Any) -> dict[str, int]:
        """Compute total mana requirements for a chosen ``X >= 1`` (CR 107.3a)."""
        if type(x_value) is not int or x_value < self.min_x:
            raise VariableSuspendError(
                f"Suspend X requires an integer X >= {self.min_x}, got {x_value!r}"
            )
        reqs = {field: int(self.fixed_mana_cost[field]) for field in _MANA_FIELDS}
        reqs["GENERIC"] += x_value
        return reqs

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "kind": "variable_suspend_x",
            "ability_id": self.ability_id,
            "line_index": self.line_index,
            "oracle_line": self.oracle_line,
            "cost_text": self.cost_text,
            "fixed_mana_cost": thaw_value(self.fixed_mana_cost),
            "min_x": self.min_x,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "VariableSuspendSpec":
        expected = {
            "schema_version",
            "kind",
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "fixed_mana_cost",
            "min_x",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise VariableSuspendError("Variable Suspend descriptor fields are closed")
        if value.get("kind") != "variable_suspend_x":
            raise VariableSuspendError("Variable Suspend descriptor kind mismatch")
        return cls(
            ability_id=value["ability_id"],
            line_index=value["line_index"],
            oracle_line=value["oracle_line"],
            cost_text=value["cost_text"],
            fixed_mana_cost=FrozenMap(value["fixed_mana_cost"]),
            min_x=value["min_x"],
            schema_version=value["schema_version"],
        )

    def handler_descriptor(self) -> dict[str, Any]:
        return {
            "handler_id": VARIABLE_SUSPEND_HANDLER_ID,
            "schema_version": 1,
            "event": FIXED_CAST_LIFECYCLE_RUNTIME_EVENT,
            "lifecycle": self.to_dict(),
        }


def compile_variable_suspend(
    *,
    material_line: str,
    oracle_line: str,
    line_index: int,
) -> VariableSuspendSpec | None:
    """Compile one closed ``Suspend X—{X}<mana>. X can't be 0.`` line."""
    if type(material_line) is not str or type(oracle_line) is not str:
        return None
    if type(line_index) is not int or line_index < 0:
        return None
    match = _VARIABLE_SUSPEND.fullmatch(material_line.strip())
    if match is None:
        return None
    cost_text = match.group("cost").upper()
    tail_cost = cost_text[3:]
    mana, complex_symbols = mana_cost_to_vector(tail_cost)
    if complex_symbols:
        return None
    return VariableSuspendSpec(
        ability_id=f"ab{line_index + 1}",
        line_index=line_index,
        oracle_line=material_line.strip(),
        cost_text=cost_text,
        fixed_mana_cost=FrozenMap(mana),
        min_x=1,
    )


def variable_suspend_handler_dependencies(handler: Mapping[str, Any]) -> tuple[str, ...]:
    if not isinstance(handler, Mapping):
        return ()
    if handler.get("handler_id") != VARIABLE_SUSPEND_HANDLER_ID:
        return ()
    raw = handler.get("lifecycle")
    if not isinstance(raw, Mapping):
        return ()
    try:
        VariableSuspendSpec.from_dict(raw)
    except (VariableSuspendError, TypeError, ValueError):
        return ()
    return VARIABLE_SUSPEND_DEPENDENCIES


def validate_variable_suspend_choice(spec: VariableSuspendSpec, x_value: Any) -> dict[str, int]:
    """Validate chosen X and return exact mana requirements."""
    return spec.requirements_for_x(x_value)


def build_variable_suspend_offer(
    host: Any,
    seat: str,
    card: Any,
    spec: VariableSuspendSpec,
    *,
    x_value: int,
) -> ActionOffer | None:
    """Build a Suspend X offer for an explicit integer ``x_value >= 1``."""
    from ..suspend import _suspend_timing_is_legal

    if card.zone != "hand" or card.owner != seat or card.object_kind != "card":
        return None
    if card.object_id not in host.state.players[seat].zones["hand"]:
        return None
    if card.annotations.get("copy_overrides") is not None:
        return None
    reqs = spec.requirements_for_x(x_value)
    if not _suspend_timing_is_legal(host, seat, card):
        return None
    if not host._cost_is_affordable(seat, reqs, spend_context=None):
        return None
    return ActionOffer(
        action_id=f"suspend_x:{card.ref}:{spec.ability_id}:{x_value}",
        action="suspend",
        seat=seat,
        label=(
            f"Suspend {card.printed_name} with X={x_value} time counter(s) "
            f"— {spec.cost_text} (X can't be 0)"
        ),
        expiry_revision=host.state.revision,
        payload=freeze_json(
            {
                "kind": "variable_suspend_x",
                "card": card.ref,
                "ability": spec.ability_id,
                "cost": spec.cost_text,
                "announced_x": x_value,
                "requirements": reqs,
                "counter_count": x_value,
                "auto_pay": True,
            }
        ),
    )


def commit_variable_suspend(
    host: Any,
    *,
    seat: str,
    card: Any,
    spec: VariableSuspendSpec,
    response: Mapping[str, Any],
) -> int:
    """Commit a variable Suspend X special action (CR 702.62a, 702.62c).

    Moves ``card`` from hand to face-up exile, places ``X`` time counters via
    the canonical counter placement pipeline, and binds a typed exile marker
    so upkeep counter removal (CR 702.62b) and last-counter free cast with
    haste (CR 702.62d) fire identically to fixed Suspend.
    """
    host._check_priority(seat)
    x_value = response.get("announced_x")
    reqs = validate_variable_suspend_choice(spec, x_value)
    offer = build_variable_suspend_offer(host, seat, card, spec, x_value=x_value)
    if offer is None:
        raise GameRuleError("This card cannot currently be suspended with that X value")
    if not offer.matches_submission(response, revision=host.state.revision):
        raise GameRuleError("The advertised Suspend X action is stale")
    if response.get("ability") != spec.ability_id:
        raise GameRuleError("The Suspend X contract changed before payment")
    clear_mana_undo_stack(host.state.players[seat].stats)
    mana_payment = host._pay_for_cost(seat, reqs, response, spend_context=None)
    host.move_card(
        card.object_id,
        "exile",
        reason=f"Suspend X={x_value} special action",
        semantic_events=True,
    )
    placed = 0
    if card.zone == "exile":
        try:
            prepared = prepare_counter_placements(
                host,
                (
                    CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=card.object_id,
                        counter_name="time",
                        amount=x_value,
                        placing_player=seat,
                        source_ref=card.ref,
                        effect_generated=True,
                    ),
                ),
                event_ids=(f"counter.place:{offer.fingerprint}:{card.ref}:suspend_x",),
            )
            results = commit_prepared_counter_placements(
                host,
                prepared,
                reason=f"Suspend X={x_value} special action",
            )
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc
        if len(results) != 1:
            raise StateInvariantError("Suspend X counter placement produced the wrong result")
        placed = results[0].placed
        # Bind typed exile receipt so upkeep / last-counter triggers recognize this card.
        marker = CastSuspendedExile(card.logical_object_id, grants_suspend=True)
        card.annotations[EXILE_MARKER] = marker.to_dict()
        card.annotations[VARIABLE_SUSPEND_EXILE_MARKER] = {
            "logical_object_id": card.logical_object_id,
            "ability_id": spec.ability_id,
            "cost_text": spec.cost_text,
            "announced_x": x_value,
            "time_counters_placed": placed,
        }
    host._log(
        seat,
        "card.suspend",
        f"{seat} suspended {card.ref} with X={x_value}.",
        {
            "card": card.ref,
            "destination": card.zone,
            "announced_x": x_value,
            "time_counters": placed,
            "requirements": reqs,
            "payment": {k: v for k, v in mana_payment.spent.items() if v},
        },
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[seat],
    )
    host.turn_priority.complete_special_action(seat)
    return placed


__all__ = [
    "VARIABLE_SUSPEND_CAPABILITY_ID",
    "VARIABLE_SUSPEND_DEPENDENCIES",
    "VARIABLE_SUSPEND_EXILE_MARKER",
    "VARIABLE_SUSPEND_HANDLER_ID",
    "VARIABLE_SUSPEND_MECHANIC_ID",
    "VARIABLE_SUSPEND_TEMPLATE_ID",
    "VariableSuspendError",
    "VariableSuspendSpec",
    "build_variable_suspend_offer",
    "commit_variable_suspend",
    "compile_variable_suspend",
    "is_variable_suspend_value",
    "validate_variable_suspend_choice",
    "variable_suspend_handler_dependencies",
]
