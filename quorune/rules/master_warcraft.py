"""Typed rule contract and controller-override journal for Master Warcraft (#130).

Oracle text:
    Cast this spell only before attackers are declared.
    You choose which creatures attack this turn.
    You choose which creatures block this turn and how those creatures block.

This module is intentionally isolated (zero locked-file edits). See ``ENGINE_HOOKS``
for the exact 1-2 line hooks needed in ``quorune/engine.py`` to activate full live
delegation during declare attackers and declare blockers.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any, Literal

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap

OverrideScope = Literal["attack", "block"]

CAPABILITY = "combat.declaration.controller_override_attack_and_block"
CAST_RESTRICTION_CAPABILITY = "casting.restriction.declare_attackers_window"
MECHANIC = "master-warcraft-combat-override"
OPERATION = "grant_combat_controller_override_this_turn"
RULES_KEY = "combat_controller_overrides_v1"

MASTER_WARCRAFT_NAME = "Master Warcraft"
ATTACK_OVERRIDE_TEXT = "You choose which creatures attack this turn."
BLOCK_OVERRIDE_TEXT = "You choose which creatures block this turn and how those creatures block."

DEPENDENCIES = (
    CAPABILITY,
    CAST_RESTRICTION_CAPABILITY,
)

# Steps strictly before attackers are declared on any turn (CR 508.1).
# Note: priority is not granted in untap; declare_attackers grants priority
# only *after* attackers have been declared in this engine.
BEFORE_ATTACKERS_STEPS: frozenset[str] = frozenset({
    "upkeep",
    "draw",
    "main1",
    "beginning_of_combat",
})

CAST_RESTRICTION_PATTERN = re.compile(
    r"Cast this spell only before attackers are declared\.?",
    re.IGNORECASE,
)

EFFECT_PATTERN = re.compile(
    r"You choose which creatures attack this turn\.\s*"
    r"You choose which creatures block this turn and how those creatures block\.?",
    re.IGNORECASE,
)

ENGINE_HOOKS: dict[str, str] = {
    "quorune/engine.py::_issue_attackers": (
        "After computing `problem, costs, unresolved`, resolve "
        "`override = attack_override_chooser(self.state)`. When `override` is not None "
        "and `override != seat`, issue `combat.attackers` to `[override]` with "
        "`build_attack_override_offer(...)` and `continuation={'delegated_attacker_seat': seat}`."
    ),
    "quorune/engine.py::_complete_attackers": (
        "When `decision.continuation.get('delegated_attacker_seat')` is present, "
        "validate `attack_override_chooser(self.state) == decision.actors[0]` and call "
        "`validate_attack_override_submission(...)` before letting the attacking player "
        "assign defenders and pay optional attack costs."
    ),
    "quorune/engine.py::_issue_next_blocker": (
        "Line 5951: replace `block_chooser = block_control_chooser(self.state, defender)` "
        "with `block_chooser = effective_block_chooser(self.state, defender)`."
    ),
    "quorune/engine.py::_complete_blockers": (
        "Line 6002: replace `block_control_chooser(self.state, defender) != block_chooser` "
        "with `effective_block_chooser(self.state, defender) != block_chooser`."
    ),
    "quorune/rules/casting/base_cost_options.py": (
        "Gate Master Warcraft cast legality with `can_cast_before_attackers_declared(state)`."
    ),
}


@dataclass(frozen=True, slots=True)
class CombatControllerOverride:
    """Immutable journal entry granting one seat control over attack or block choices."""

    schema_version: int
    scope: OverrideScope
    turn_sequence: int
    chooser: str
    timestamp: int
    source_object_id: str

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("CombatControllerOverride requires schema_version == 1")
        if self.scope not in ("attack", "block"):
            raise ValueError("CombatControllerOverride scope must be 'attack' or 'block'")
        if type(self.turn_sequence) is not int or self.turn_sequence < 0:
            raise ValueError("CombatControllerOverride turn_sequence must be a non-negative int")
        if type(self.timestamp) is not int or self.timestamp < 0:
            raise ValueError("CombatControllerOverride timestamp must be a non-negative int")
        if type(self.chooser) is not str or not self.chooser:
            raise ValueError("CombatControllerOverride chooser must be a non-empty seat id")
        if type(self.source_object_id) is not str or not self.source_object_id:
            raise ValueError("CombatControllerOverride source_object_id must be non-empty")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "scope": self.scope,
            "turn_sequence": self.turn_sequence,
            "chooser": self.chooser,
            "timestamp": self.timestamp,
            "source_object_id": self.source_object_id,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> CombatControllerOverride:
        expected = {
            "schema_version",
            "scope",
            "turn_sequence",
            "chooser",
            "timestamp",
            "source_object_id",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("CombatControllerOverride record has a closed schema")
        return cls(
            schema_version=value["schema_version"],
            scope=value["scope"],
            turn_sequence=value["turn_sequence"],
            chooser=value["chooser"],
            timestamp=value["timestamp"],
            source_object_id=value["source_object_id"],
        )


def effect() -> dict[str, Any]:
    return {
        "op": OPERATION,
        "schema_version": 1,
        "player": "$controller",
        "scopes": ["attack", "block"],
    }


def template(text: str):
    """Compile Master Warcraft oracle body (without the cast-restriction line)."""
    normalized = " ".join(str(text or "").split())
    if not EFFECT_PATTERN.fullmatch(normalized):
        return None
    return "master-warcraft-combat-override-v1", (effect(),), None, (MECHANIC,)


def cast_restriction_template(text: str) -> str | None:
    """Recognize the cast timing restriction line on Master Warcraft."""
    normalized = " ".join(str(text or "").split())
    if not CAST_RESTRICTION_PATTERN.fullmatch(normalized):
        return None
    return "only_before_attackers_are_declared"


def node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    if (
        target_schema is None
        and MECHANIC in set(mechanic_ids or ())
        and len(effects) == 1
        and FrozenMap(effects[0]) == FrozenMap(effect())
    ):
        return DEPENDENCIES
    return ()


def can_cast_before_attackers_declared(state: Any) -> bool:
    """Return True iff the current game state is strictly before attackers are declared.

    CR 508.1: Master Warcraft may be cast on any player's turn before the declare
    attackers step begins (upkeep, draw, main1, beginning_of_combat). It may NOT be
    cast once attackers have been declared or in any later step of the turn.
    """
    step = getattr(state, "step", None)
    if type(step) is not str or not step:
        return False
    return step in BEFORE_ATTACKERS_STEPS


def cast_restriction_status(state: Any) -> tuple[str, str | None]:
    """Return ``('payable', None)`` or ``('unavailable', reason_code)``."""
    if can_cast_before_attackers_declared(state):
        return ("payable", None)
    return ("unavailable", "only_before_attackers_are_declared")


def _active_seat_set(state: Any) -> set[str]:
    active = getattr(state, "active_seats", None)
    if callable(active):
        return set(active())
    players = getattr(state, "players", {})
    return {seat for seat, player in players.items() if getattr(player, "in_game", False)}


def _read_overrides_for_player(player: Any) -> tuple[CombatControllerOverride, ...]:
    stats = getattr(player, "stats", None)
    if not isinstance(stats, Mapping):
        return ()
    raw = stats.get(RULES_KEY, ())
    if not raw:
        return ()
    if not isinstance(raw, (list, tuple)):
        raise GameRuleError("Combat controller override history is malformed")
    result: list[CombatControllerOverride] = []
    for item in raw:
        try:
            result.append(CombatControllerOverride.from_dict(item))
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError("Combat controller override entry is malformed") from exc
    return tuple(result)


def record_override(
    state: Any,
    *,
    affected_seat: str,
    scope: OverrideScope,
    chooser: str,
    timestamp: int,
    source_object_id: str,
) -> CombatControllerOverride:
    """Append a CombatControllerOverride for ``affected_seat`` on the current turn."""
    player = state.players.get(affected_seat)
    if player is None or not getattr(player, "in_game", False):
        raise GameRuleError(f"Cannot record combat override for inactive seat: {affected_seat}")
    entry = CombatControllerOverride(
        schema_version=1,
        scope=scope,
        turn_sequence=state.turn_sequence,
        chooser=chooser,
        timestamp=timestamp,
        source_object_id=source_object_id,
    )
    rows = list(player.stats.get(RULES_KEY) or ())
    rows.append(entry.to_dict())
    player.stats[RULES_KEY] = rows
    return entry


def current_overrides(
    state: Any,
    seat: str,
    *,
    scope: OverrideScope,
) -> tuple[CombatControllerOverride, ...]:
    """Return active-turn overrides for ``seat`` matching ``scope``."""
    player = state.players.get(seat)
    if player is None or not getattr(player, "in_game", False):
        return ()
    turn = state.turn_sequence
    return tuple(
        row
        for row in _read_overrides_for_player(player)
        if row.turn_sequence == turn and row.scope == scope
    )


def _latest_active_override(
    state: Any,
    seat: str,
    *,
    scope: OverrideScope,
) -> CombatControllerOverride | None:
    rows = current_overrides(state, seat, scope=scope)
    if not rows:
        return None
    active = _active_seat_set(state)
    eligible = [row for row in rows if row.chooser in active]
    if not eligible:
        return None
    return max(eligible, key=lambda row: row.timestamp)


def attack_override_chooser(state: Any, attacking_seat: str) -> str:
    """Return the seat that chooses which of ``attacking_seat``'s creatures attack."""
    latest = _latest_active_override(state, attacking_seat, scope="attack")
    return latest.chooser if latest is not None else attacking_seat


def block_override_chooser(state: Any, defender: str) -> str:
    """Return the seat that chooses blockers for ``defender`` from Master Warcraft overrides."""
    latest = _latest_active_override(state, defender, scope="block")
    return latest.chooser if latest is not None else defender


def effective_block_chooser(state: Any, defender: str) -> str:
    """Return the winning blocker chooser comparing Master Warcraft and opponent_block_control.

    Latest timestamp among still-active choosers wins (CR 613.7 timestamp order).
    """
    from .opponent_block_control import current_rules as opponent_block_rules

    active = _active_seat_set(state)
    candidates: list[tuple[int, str]] = []

    mw = _latest_active_override(state, defender, scope="block")
    if mw is not None:
        candidates.append((mw.timestamp, mw.chooser))

    for row in opponent_block_rules(state, defender):
        chooser_seat = row["chooser"]
        if chooser_seat in active:
            candidates.append((row["timestamp"], chooser_seat))

    if not candidates:
        return defender
    return max(candidates, key=lambda pair: pair[0])[1]


def compile_master_warcraft_faces(
    faces: tuple[Any, ...],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    """Lower Master Warcraft's attack and block override spell nodes under strict capability gating."""
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual

    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != MASTER_WARCRAFT_NAME or len(nodes) != 3:
            updated.append(face)
            continue
        if nodes[0].residual_ids:
            updated.append(face)
            continue
        line1 = " ".join(material_line_for(nodes[1].text).split())
        line2 = " ".join(material_line_for(nodes[2].text).split())
        if (
            line1.casefold() != ATTACK_OVERRIDE_TEXT.casefold()
            or line2.casefold() != BLOCK_OVERRIDE_TEXT.casefold()
        ):
            updated.append(face)
            continue

        residuals: list[Any] = []
        gate = explicit_capabilities_gate(
            DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span1 = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
        text1 = face.oracle_text[span1.start:span1.end]
        blocked1 = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text1,
                span=span1,
                reason="Master Warcraft requires combat attack controller override authority.",
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        span2 = SourceSpan(nodes[2].span.start, nodes[2].span.end, nodes[2].span.line)
        text2 = face.oracle_text[span2.start:span2.end]
        blocked2 = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text2,
                span=span2,
                reason="Master Warcraft requires combat block controller override authority.",
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        node1 = OracleNode(
            node_id=nodes[1].node_id,
            kind="spell_ability",
            text=text1,
            span=span1,
            active_zone="stack",
            event="resolve",
            # Attack/block override resolution lives in dedicated engine.py / semantic_choices hooks.
            lowerable=False,
            exact=not blocked1,
            template_id="master-warcraft-attack-override-v1",
            effects=(
                {
                    "op": OPERATION,
                    "schema_version": 1,
                    "player": "$controller",
                    "scopes": ["attack"],
                },
            ),
            mechanics=(MECHANIC, "cr-508-1-declare-attackers"),
            residual_ids=blocked1,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        node2 = OracleNode(
            node_id=nodes[2].node_id,
            kind="spell_ability",
            text=text2,
            span=span2,
            active_zone="stack",
            event="resolve",
            # Attack/block override resolution lives in dedicated engine.py / semantic_choices hooks.
            lowerable=False,
            exact=not blocked2,
            template_id="master-warcraft-block-override-v1",
            effects=(
                {
                    "op": OPERATION,
                    "schema_version": 1,
                    "player": "$controller",
                    "scopes": ["block"],
                },
            ),
            mechanics=(MECHANIC, "cr-509-1-declare-blockers"),
            residual_ids=blocked2,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], node1, node2),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)
