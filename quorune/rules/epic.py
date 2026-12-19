"""Isolated Epic keyword owner (CR 702.50a, 702.50b).

CR 702.50a: Epic represents two spell abilities, one of which creates a
delayed triggered ability. "Epic" means "For the rest of the game, you can't
cast spells," and "At the beginning of each of your upkeeps for the rest of
the game, copy this spell except for its epic ability. If the spell has any
targets, you may choose new targets for the copy." See rule 707.10.
CR 702.50b: A player can't cast spells once a spell with epic they control
resolves, but effects (such as the epic ability itself) can still put copies
of spells onto the stack.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

EPIC_MECHANIC = "epic"
EPIC_HANDLER_ID = "ability.spell.epic.v1"

_EPIC_LINE = re.compile(r"Epic\.?", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class EpicSpellSnapshot:
    """Copiable spell snapshot sealed when an epic spell resolves (CR 702.50a, 707.10).

    The ``epic`` keyword and any epic ability lines are excluded from the copy
    specification so upkeep copies never grant a second stacked epic restriction.
    """

    source_object_id: str
    source_logical_object_id: str
    controller: str
    name: str
    type_line: str
    mana_cost: str
    keywords: tuple[str, ...]
    oracle_lines: tuple[str, ...]
    targets: tuple[str, ...] = ()
    has_targets: bool = False
    is_copy: bool = True

    def __post_init__(self) -> None:
        if any(k.casefold() == "epic" for k in self.keywords):
            raise ValueError("Epic upkeep copy snapshot must strip the epic keyword")
        if any(_EPIC_LINE.fullmatch(line.strip()) for line in self.oracle_lines):
            raise ValueError("Epic upkeep copy snapshot must strip the epic ability line")
        if not self.controller:
            raise ValueError("Epic restriction requires a controller seat")


def parse_epic_line(material_line: str) -> bool:
    """Return ``True`` iff ``material_line`` is the standalone ``Epic`` keyword."""
    return _EPIC_LINE.fullmatch(" ".join(material_line.strip().split())) is not None


def _strip_epic_lines(oracle_text: str) -> tuple[str, ...]:
    lines = []
    for raw in oracle_text.splitlines():
        text = raw.strip()
        if not text or _EPIC_LINE.fullmatch(text):
            continue
        lines.append(text)
    return tuple(lines)


def create_epic_snapshot(
    *,
    source_object_id: str,
    source_logical_object_id: str,
    controller: str,
    name: str,
    type_line: str,
    mana_cost: str,
    keywords: tuple[str, ...],
    oracle_text: str,
    targets: tuple[str, ...] = (),
) -> EpicSpellSnapshot:
    """Seal the copiable snapshot of a resolving epic spell without epic (CR 702.50a)."""
    filtered_keywords = tuple(k for k in keywords if str(k).casefold() != "epic")
    filtered_lines = _strip_epic_lines(oracle_text)
    return EpicSpellSnapshot(
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
        controller=controller,
        name=name,
        type_line=type_line,
        mana_cost=mana_cost,
        keywords=filtered_keywords,
        oracle_lines=filtered_lines,
        targets=tuple(targets),
        has_targets=bool(targets),
        is_copy=True,
    )


def record_epic_resolution(active_restrictions: dict[str, list[EpicSpellSnapshot]], snapshot: EpicSpellSnapshot) -> None:
    """Record one resolved epic spell for ``snapshot.controller``."""
    active_restrictions.setdefault(snapshot.controller, []).append(snapshot)


def player_can_cast_spell_under_epic(
    active_restrictions: dict[str, list[EpicSpellSnapshot]],
    seat: str,
) -> bool:
    """Return ``False`` once a spell with epic controlled by ``seat`` has resolved (CR 702.50b)."""
    return not active_restrictions.get(seat)


def build_upkeep_epic_copy(
    snapshot: EpicSpellSnapshot,
    *,
    active_seat: str,
    new_targets: tuple[str, ...] | None = None,
) -> dict[str, object] | None:
    """Build the upkeep delayed-trigger spell copy payload (CR 702.50a, 702.50b).

    Returns ``None`` when it is not ``snapshot.controller``'s upkeep.
    If ``snapshot.has_targets`` is ``True`` and ``new_targets`` is supplied,
    the copy uses ``new_targets`` (must match target count); otherwise it retains
    the original ``snapshot.targets``. Copies are placed directly on the stack
    (not cast), so they remain legal under the epic cast prohibition.
    """
    if active_seat != snapshot.controller:
        return None
    if new_targets is not None:
        if not snapshot.has_targets:
            raise ValueError("Cannot choose new targets for an untargeted epic spell copy")
        if len(new_targets) != len(snapshot.targets):
            raise ValueError("Epic copy retargeting must preserve target count")
        chosen_targets = tuple(new_targets)
    else:
        chosen_targets = snapshot.targets
    return {
        "kind": "spell_copy",
        "is_cast": False,
        "controller": snapshot.controller,
        "source_object_id": snapshot.source_object_id,
        "source_logical_object_id": snapshot.source_logical_object_id,
        "name": snapshot.name,
        "type_line": snapshot.type_line,
        "mana_cost": snapshot.mana_cost,
        "keywords": snapshot.keywords,
        "oracle_lines": snapshot.oracle_lines,
        "targets": chosen_targets,
        "has_epic": False,
    }


__all__ = [
    "EPIC_HANDLER_ID",
    "EPIC_MECHANIC",
    "EpicSpellSnapshot",
    "build_upkeep_epic_copy",
    "create_epic_snapshot",
    "parse_epic_line",
    "player_can_cast_spell_under_epic",
    "record_epic_resolution",
]
