"""Shared-mechanic helpers for the P2 flash combat-trick & trigger-disruptor family.

Covers:
- Aboleth Spawn (CR 603.2, 707.10, 702.21): optional copy of opponent's entering
  creature's own triggered ability, placed above the original, preserving modes
  and allowing target reselection.
- Alms Collector (CR 614.5, 616.1, 121.2): replacement effect turning a single
  opponent draw of two or more cards into each player drawing one card.
- Portal Mage (CR 508.7): declare-attackers-only self-entry trigger that reuses
  ``quorune.rules.attack_reselection`` to optionally reselect an attacking
  creature's recipient without re-triggering attack abilities.
- Seht's Tiger (CR 702.16): self-entry trigger granting the controller
  protection from a chosen color until end of turn.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from ..ability_fragments import ProtectionQualityKind, ProtectionSpec
from .attack_reselection import (
    CAPABILITY as PORTAL_MAGE_CAPABILITY,
    DEPENDENCIES as PORTAL_MAGE_DEPENDENCIES,
    EFFECT as PORTAL_MAGE_EFFECT,
    TARGET as PORTAL_MAGE_TARGET,
)

FAMILY_ID = "p2-flash-trick"

ABOLETH_SPAWN_CAPABILITY = "trigger.copy.opponent_entering_creature_etb"
ALMS_COLLECTOR_CAPABILITY = "replacement.draw.opponent_multidraw_split"
SEHTS_TIGER_CAPABILITY = "protection.player.chosen_color_until_eot"

SUPPORTED_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")
COLOR_LABELS: Mapping[str, str] = {
    "W": "white",
    "U": "blue",
    "B": "black",
    "R": "red",
    "G": "green",
}
_COLOR_NAME_TO_SYMBOL: Mapping[str, str] = {
    **{symbol: symbol for symbol in SUPPORTED_COLORS},
    **{symbol.lower(): symbol for symbol in SUPPORTED_COLORS},
    **{name: symbol for symbol, name in COLOR_LABELS.items()},
}

FAMILY_CARDS: Mapping[str, Mapping[str, object]] = {
    "Aboleth Spawn": {
        "oracle_id": "d6ae77b3-59e7-475c-800c-930a5cb2e0ca",
        "mana_cost": "{2}{U}",
        "keywords": ("Flash", "Ward"),
        "capability": ABOLETH_SPAWN_CAPABILITY,
        "rules": ("702.8", "702.21", "603.2", "707.10"),
    },
    "Alms Collector": {
        "oracle_id": "278e51fe-3cd9-4c82-bd81-2164771f8611",
        "mana_cost": "{3}{W}",
        "keywords": ("Flash",),
        "capability": ALMS_COLLECTOR_CAPABILITY,
        "rules": ("702.8", "121.2", "614.5", "616.1"),
    },
    "Portal Mage": {
        "oracle_id": "4d19ea6d-cabe-4a25-a911-dd744517dd73",
        "mana_cost": "{2}{U}",
        "keywords": ("Flash",),
        "capability": PORTAL_MAGE_CAPABILITY,
        "rules": ("702.8", "508.7", "603.2"),
    },
    "Seht's Tiger": {
        "oracle_id": "7d71a78d-fda8-424d-b343-b901a0df3acf",
        "mana_cost": "{2}{W}{W}",
        "keywords": ("Flash",),
        "capability": SEHTS_TIGER_CAPABILITY,
        "rules": ("702.8", "702.16", "611.2a"),
    },
}


# ---------------------------------------------------------------------------
# Aboleth Spawn — copy triggered ability of opponent's entering creature
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AbolethSpawnTriggerSpec:
    """Normalized observation of an entering creature's ability for Aboleth Spawn."""

    spawn_object_id: str
    spawn_controller: str
    entering_creature_id: str
    entering_controller: str
    ability_source_id: str
    stack_item_id: str
    is_triggered_ability: bool = True
    is_entry_replacement_only: bool = False
    modes: tuple[str, ...] = ()
    targets: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AbolethSpawnCopyPlan:
    """Result of resolving Aboleth Spawn's optional copy trigger."""

    triggered: bool
    copy_created: bool
    original_stack_item_id: str
    copy_controller: str
    modes: tuple[str, ...] = ()
    targets: tuple[str, ...] = ()
    stack_placement: str = "above_original"
    resolves_before_original: bool = True
    unchanged_target_indices: tuple[int, ...] = ()


def should_trigger_aboleth_spawn(spec: AbolethSpawnTriggerSpec) -> bool:
    """Return True iff Aboleth Spawn triggers for the given entry ability.

    Matches only triggered abilities *of the entering creature itself* when it
    enters under an opponent's control. Excludes abilities of other permanents
    and static/replacement entry modifications (enters tapped, with counters,
    or as a copy).
    """
    return (
        spec.is_triggered_ability
        and not spec.is_entry_replacement_only
        and spec.entering_controller != spec.spawn_controller
        and spec.ability_source_id == spec.entering_creature_id
    )


def build_aboleth_spawn_copy_plan(
    spec: AbolethSpawnTriggerSpec,
    *,
    copy_accepted: bool,
    chosen_targets: Mapping[int, str] | None = None,
    legal_target_fn: Callable[[int, str], bool] | None = None,
) -> AbolethSpawnCopyPlan:
    """Build the copy plan for Aboleth Spawn (CR 707.10).

    - If the event does not qualify, returns ``triggered=False``.
    - If the player declines ("you may"), returns ``copy_created=False``.
    - Preserves modal choices verbatim (new modes cannot be chosen).
    - Updates any target slot where a legal new target is supplied; if a slot
      has no valid replacement, the original target remains unchanged.
    - The copy is placed above the original trigger so it resolves first.
    """
    if not should_trigger_aboleth_spawn(spec):
        return AbolethSpawnCopyPlan(
            triggered=False,
            copy_created=False,
            original_stack_item_id=spec.stack_item_id,
            copy_controller=spec.spawn_controller,
        )
    if not copy_accepted:
        return AbolethSpawnCopyPlan(
            triggered=True,
            copy_created=False,
            original_stack_item_id=spec.stack_item_id,
            copy_controller=spec.spawn_controller,
        )

    final_targets = list(spec.targets)
    unchanged: list[int] = []
    replacements = chosen_targets or {}
    for index, original_target in enumerate(spec.targets):
        if index not in replacements:
            unchanged.append(index)
            continue
        candidate = replacements[index]
        if legal_target_fn is not None and not legal_target_fn(index, candidate):
            # Per ruling: if no new legal target can be chosen, it remains unchanged.
            unchanged.append(index)
            continue
        final_targets[index] = candidate

    return AbolethSpawnCopyPlan(
        triggered=True,
        copy_created=True,
        original_stack_item_id=spec.stack_item_id,
        copy_controller=spec.spawn_controller,
        modes=spec.modes,
        targets=tuple(final_targets),
        stack_placement="above_original",
        resolves_before_original=True,
        unchanged_target_indices=tuple(unchanged),
    )


# ---------------------------------------------------------------------------
# Alms Collector — replace opponent's draw of 2+ cards
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DrawInstruction:
    """Single draw instruction event for replacement evaluation (CR 121.2 / 614.5)."""

    event_id: str
    player: str
    count: int
    is_draw_instruction: bool = True
    already_replaced_by: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True, slots=True)
class AlmsCollectorSource:
    """One active Alms Collector on the battlefield."""

    object_id: str
    controller: str
    timestamp: int = 0


@dataclass(frozen=True, slots=True)
class AlmsCollectorReplacementResult:
    """Outcome of evaluating Alms Collector replacement(s) on a draw instruction."""

    replaced: bool
    requires_choice: bool
    events: tuple[DrawInstruction, ...]
    eligible_collector_ids: tuple[str, ...] = ()
    applied_collector_id: str | None = None
    applied_before_per_card_replacements: bool = False


def eligible_alms_collectors(
    instruction: DrawInstruction,
    collectors: Iterable[AlmsCollectorSource],
) -> tuple[AlmsCollectorSource, ...]:
    """Return collectors whose replacement effect applies to ``instruction``."""
    if not instruction.is_draw_instruction or instruction.count < 2:
        return ()
    eligible = [
        collector
        for collector in collectors
        if collector.controller != instruction.player
        and collector.object_id not in instruction.already_replaced_by
    ]
    eligible.sort(key=lambda item: (item.timestamp, item.object_id))
    return tuple(eligible)


def apply_alms_collector_replacement(
    instruction: DrawInstruction,
    collectors: Iterable[AlmsCollectorSource],
    *,
    chosen_collector_id: str | None = None,
) -> AlmsCollectorReplacementResult:
    """Apply Alms Collector replacement to a single draw instruction.

    - Only intercepts a single ``draw`` instruction of 2+ cards for an opponent.
    - Non-draw hand moves (``is_draw_instruction=False``) pass through untouched.
    - If multiple opponents control an Alms Collector, the affected player must
      choose which one applies (CR 616.1); returns ``requires_choice=True`` when
      ``chosen_collector_id`` is not supplied.
    - Marks the applied collector in ``already_replaced_by`` on the resulting
      draw-1 events so it cannot apply again (CR 614.5).
    """
    eligible = eligible_alms_collectors(instruction, collectors)
    if not eligible:
        return AlmsCollectorReplacementResult(
            replaced=False,
            requires_choice=False,
            events=(instruction,),
        )

    if len(eligible) > 1 and chosen_collector_id is None:
        return AlmsCollectorReplacementResult(
            replaced=False,
            requires_choice=True,
            events=(instruction,),
            eligible_collector_ids=tuple(c.object_id for c in eligible),
        )

    selected: AlmsCollectorSource | None
    if chosen_collector_id is not None:
        selected = next((c for c in eligible if c.object_id == chosen_collector_id), None)
        if selected is None:
            raise ValueError(f"Alms Collector {chosen_collector_id!r} is not eligible for this draw event")
    else:
        selected = eligible[0]

    used = instruction.already_replaced_by | {selected.object_id}
    controller_draw = DrawInstruction(
        event_id=f"{instruction.event_id}:alms:{selected.object_id}:controller",
        player=selected.controller,
        count=1,
        is_draw_instruction=True,
        already_replaced_by=used,
    )
    opponent_draw = DrawInstruction(
        event_id=f"{instruction.event_id}:alms:{selected.object_id}:opponent",
        player=instruction.player,
        count=1,
        is_draw_instruction=True,
        already_replaced_by=used,
    )
    return AlmsCollectorReplacementResult(
        replaced=True,
        requires_choice=False,
        events=(controller_draw, opponent_draw),
        eligible_collector_ids=tuple(c.object_id for c in eligible),
        applied_collector_id=selected.object_id,
        applied_before_per_card_replacements=True,
    )


def resolve_multi_player_multidraw(
    instructions: Iterable[DrawInstruction],
    collectors: Iterable[AlmsCollectorSource],
    *,
    choices: Mapping[str, str] | None = None,
) -> dict[str, int]:
    """Resolve total cards drawn per player across simultaneous draw instructions.

    Handles both the two-player mirror ruling (A and B each control Alms Collector
    and each would draw 2+ -> both draw 2 cards) and the three-player choice
    ruling (A and B control Alms Collector, C would draw 2+ -> C chooses A or B).
    """
    collector_tuple = tuple(collectors)
    choice_map = choices or {}
    totals: dict[str, int] = {}
    for instruction in instructions:
        result = apply_alms_collector_replacement(
            instruction,
            collector_tuple,
            chosen_collector_id=choice_map.get(instruction.event_id),
        )
        if result.requires_choice:
            raise ValueError(
                f"Affected player {instruction.player!r} must choose an Alms Collector "
                f"from {result.eligible_collector_ids}"
            )
        for event in result.events:
            if event.is_draw_instruction:
                totals[event.player] = totals.get(event.player, 0) + event.count
    return totals


# ---------------------------------------------------------------------------
# Portal Mage — declare-attackers self-entry attack reselection (CR 508.7)
# ---------------------------------------------------------------------------

PORTAL_MAGE_ORACLE_LINE = (
    "when this creature enters during the declare attackers step, you may reselect which "
    "player or permanent target attacking creature is attacking."
)
ARTIFACT_RESELECTION_ORACLE_LINE = (
    "when this artifact enters during the declare attackers step, you may reselect which "
    "player or permanent target attacking creature is attacking."
)


def is_declare_attackers_entry_window(phase: str, step: str) -> bool:
    """Return True iff the game is currently in the declare attackers step."""
    return phase.casefold() == "combat" and step.casefold() in {"declare_attackers", "declare attackers"}


def should_trigger_portal_mage(phase: str, step: str) -> bool:
    """Portal Mage only triggers if it enters during the declare attackers step."""
    return is_declare_attackers_entry_window(phase, step)


def validate_portal_mage_oracle_line(material_line: str) -> bool:
    """Match either the creature (Portal Mage) or artifact reselection oracle sentence."""
    normalized = " ".join(material_line.casefold().split())
    return normalized in {PORTAL_MAGE_ORACLE_LINE, ARTIFACT_RESELECTION_ORACLE_LINE}


@dataclass(frozen=True, slots=True)
class PortalMageReselectionPlan:
    """Outcome of Portal Mage's optional CR 508.7 reselection."""

    triggered: bool
    reselected: bool
    attacker_id: str
    original_recipient: str
    new_recipient: str
    ignores_attack_requirements: bool = True
    ignores_attack_restrictions: bool = True
    ignores_attack_costs: bool = True
    triggers_attack_abilities: bool = False
    still_considered_attacked_original: bool = True


def build_portal_mage_reselection_plan(
    *,
    phase: str,
    step: str,
    attacker_id: str,
    attacker_controller: str,
    current_recipient: str,
    candidate_recipient: str | None,
    attacker_controller_permanents: Iterable[str] = (),
    accept: bool = True,
) -> PortalMageReselectionPlan:
    """Validate and build a Portal Mage reselection plan (CR 508.7)."""
    if not should_trigger_portal_mage(phase, step):
        return PortalMageReselectionPlan(
            triggered=False,
            reselected=False,
            attacker_id=attacker_id,
            original_recipient=current_recipient,
            new_recipient=current_recipient,
        )
    if not accept or candidate_recipient is None or candidate_recipient == current_recipient:
        return PortalMageReselectionPlan(
            triggered=True,
            reselected=False,
            attacker_id=attacker_id,
            original_recipient=current_recipient,
            new_recipient=current_recipient,
        )
    illegal_targets = {attacker_controller, *attacker_controller_permanents}
    if candidate_recipient in illegal_targets:
        raise ValueError(
            f"Attacking creature {attacker_id!r} cannot attack its controller "
            f"or their permanents ({candidate_recipient!r})"
        )
    return PortalMageReselectionPlan(
        triggered=True,
        reselected=True,
        attacker_id=attacker_id,
        original_recipient=current_recipient,
        new_recipient=candidate_recipient,
        ignores_attack_requirements=True,
        ignores_attack_restrictions=True,
        ignores_attack_costs=True,
        triggers_attack_abilities=False,
        still_considered_attacked_original=True,
    )


# ---------------------------------------------------------------------------
# Seht's Tiger — player protection from chosen color until end of turn
# ---------------------------------------------------------------------------

_PLAYER_PROTECTION_ACTIONS = frozenset({"target", "damage", "enchant", "attach"})


def normalize_protection_color(color: str) -> str:
    """Normalize a color name or WUBRG symbol to canonical uppercase symbol."""
    normalized = _COLOR_NAME_TO_SYMBOL.get(color.strip()) or _COLOR_NAME_TO_SYMBOL.get(color.strip().lower())
    if normalized is None:
        raise ValueError(f"Invalid protection color: {color!r}")
    return normalized


@dataclass(frozen=True, slots=True)
class PlayerColorProtectionGrant:
    """Temporary CR 702.16 protection from a chosen color granted to a player."""

    player: str
    color: str
    source_object_id: str
    granted_turn: int
    duration: str = "until_end_of_turn"
    protection_spec: ProtectionSpec = field(init=False)

    def __post_init__(self) -> None:
        canonical = normalize_protection_color(self.color)
        object.__setattr__(self, "color", canonical)
        if type(self.granted_turn) is not int or self.granted_turn < 0:
            raise ValueError("granted_turn must be a non-negative integer")
        if self.duration != "until_end_of_turn":
            raise ValueError("Seht's Tiger protection must last until_end_of_turn")
        object.__setattr__(
            self,
            "protection_spec",
            ProtectionSpec(ProtectionQualityKind.COLOR, canonical),
        )


def grant_sehts_tiger_protection(
    player: str,
    color: str,
    *,
    source_object_id: str,
    turn_number: int,
) -> PlayerColorProtectionGrant:
    """Create Seht's Tiger's until-end-of-turn protection grant for ``player``."""
    return PlayerColorProtectionGrant(
        player=player,
        color=color,
        source_object_id=source_object_id,
        granted_turn=turn_number,
    )


def protection_blocks_action(
    grant: PlayerColorProtectionGrant,
    *,
    action_kind: str,
    source_colors: Iterable[str],
    current_turn: int,
) -> bool:
    """Return True if ``grant`` prevents ``action_kind`` from a source with ``source_colors``."""
    if current_turn != grant.granted_turn:
        return False
    if action_kind.casefold() not in _PLAYER_PROTECTION_ACTIONS:
        return False
    normalized_sources = {normalize_protection_color(c) for c in source_colors if c}
    return grant.color in normalized_sources


def expire_eot_protections(
    grants: Iterable[PlayerColorProtectionGrant],
    *,
    ending_turn: int,
) -> tuple[PlayerColorProtectionGrant, ...]:
    """Return protection grants that remain active after ``ending_turn`` cleanup."""
    return tuple(g for g in grants if g.granted_turn > ending_turn)


__all__ = (
    "FAMILY_ID",
    "FAMILY_CARDS",
    "SUPPORTED_COLORS",
    "COLOR_LABELS",
    "ABOLETH_SPAWN_CAPABILITY",
    "ALMS_COLLECTOR_CAPABILITY",
    "PORTAL_MAGE_CAPABILITY",
    "PORTAL_MAGE_DEPENDENCIES",
    "PORTAL_MAGE_EFFECT",
    "PORTAL_MAGE_TARGET",
    "SEHTS_TIGER_CAPABILITY",
    "AbolethSpawnTriggerSpec",
    "AbolethSpawnCopyPlan",
    "should_trigger_aboleth_spawn",
    "build_aboleth_spawn_copy_plan",
    "DrawInstruction",
    "AlmsCollectorSource",
    "AlmsCollectorReplacementResult",
    "eligible_alms_collectors",
    "apply_alms_collector_replacement",
    "resolve_multi_player_multidraw",
    "PORTAL_MAGE_ORACLE_LINE",
    "ARTIFACT_RESELECTION_ORACLE_LINE",
    "is_declare_attackers_entry_window",
    "should_trigger_portal_mage",
    "validate_portal_mage_oracle_line",
    "PortalMageReselectionPlan",
    "build_portal_mage_reselection_plan",
    "normalize_protection_color",
    "PlayerColorProtectionGrant",
    "grant_sehts_tiger_protection",
    "protection_blocks_action",
    "expire_eot_protections",
)
