"""Typed rule contract and controller-override journal for Master Warcraft (#130).

Oracle text:
    Cast this spell only before attackers are declared.
    You choose which creatures attack this turn.
    You choose which creatures block this turn and how those creatures block.

The spell supplies two source-spanned instructions. The active player retains
defender assignments and payment decisions under the normal combat rules.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any, Literal

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from .rdup_1_common import GatedNodeSpec, compile_gated_faces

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
    "quorune/rules/casting/proposal.py": (
        "The intrinsic cast restriction checks the first combat before the price is offered."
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
    if not hasattr(state, "phase"):
        return step in BEFORE_ATTACKERS_STEPS
    from .combat_window import CombatPoint, CombatWindow, Direction

    return CombatWindow(CombatPoint.ATTACKERS, Direction.BEFORE).permits(state, None)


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


def runtime_dependencies(program):
    """Admit both ordered clauses together and pin the independent source spans."""
    if (CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not any(row.get("op") == OPERATION for row in program.effects)):
        return ()
    provenance = program.provenance
    components = provenance.get("components") or ()
    spans = provenance.get("source_spans") or ()
    if ((program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:")
            or program.target_schema is not None or program.handlers or program.cost_schema is not None
            or program.event_condition is not None or program.trigger_limit is not None
            or MECHANIC not in program.coverage or len(program.effects) != 2
            or len(components) != 2 or len(spans) != 2):
        raise ValueError("Combat declaration control requires both original untargeted spell instructions")
    previous = -1
    for scope, instruction, component, span in zip(("attack", "block"), program.effects, components, spans, strict=True):
        if (not isinstance(component, Mapping) or not isinstance(span, Mapping)
                or type(instruction.get("schema_version")) is not int
                or FrozenMap(instruction) != FrozenMap({**effect(), "scopes": [scope]})
                or component.get("template_id") != f"master-warcraft-{scope}-override-v1"
                or component.get("source_span") != span or component.get("effect_count") != 1
                or type(span.get("start")) is not int or type(span.get("end")) is not int
                or not previous <= span["start"] < span["end"]):
            raise ValueError("Combat declaration control requires distinct ordered attack and block clauses")
        previous = span["end"]
    return DEPENDENCIES


def apply_declaration_override(host, instruction, *, actor, reason):
    from ..semantic_choices.master_warcraft import resolve_master_warcraft

    source = instruction.get("_runtime_source")
    ref = source.get("stack_ref") if isinstance(source, Mapping) else None
    item = next((row for row in host.state.stack if row.ref == ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    fields = {k: v for k, v in instruction.items() if k not in {"_runtime_source", "reason"}}
    if (item is None or item.kind not in {"spell", "spell_copy"} or item.controller != actor
            or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not set(DEPENDENCIES) <= set(program.capability_dependencies)
            or type(fields.get("schema_version")) is not int
            or not any(FrozenMap(fields) == FrozenMap({**row, "player": actor}) for row in program.effects)):
        raise GameRuleError("Combat declaration control requires a trusted resolving spell")
    resolve_master_warcraft(host, actor=actor, source_object_id=item.card_object_id or item.stack_id,
                            reason=reason, scopes=tuple(fields["scopes"]))


def compile_master_warcraft_faces(
    faces: tuple[Any, ...],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    """Lower Master Warcraft's attack and block override spell nodes under strict capability gating."""
    return compile_gated_faces(
        faces,
        face_name=MASTER_WARCRAFT_NAME,
        expected_node_count=3,
        require_clean_node_indices=(0,),
        dependencies=DEPENDENCIES,
        node_specs=(
            GatedNodeSpec(
                index=1,
                match_text=ATTACK_OVERRIDE_TEXT,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                lowerable=True,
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
                blocked_reason="Master Warcraft requires combat attack controller override authority.",
            ),
            GatedNodeSpec(
                index=2,
                match_text=BLOCK_OVERRIDE_TEXT,
                kind="spell_ability",
                active_zone="stack",
                event="resolve",
                lowerable=True,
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
                blocked_reason="Master Warcraft requires combat block controller override authority.",
            ),
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
