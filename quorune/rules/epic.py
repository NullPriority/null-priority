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

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any

from ..model import DelayedTrigger, StackItem
from .keyword_meta import (
    GrantedKeywordVariableSpec,
    reevaluate_granted_keyword_instance,
)

EPIC_MECHANIC = "epic"
EPIC_HANDLER_ID = "ability.spell.epic.v1"
EPIC_CAPABILITY = "ability.spell.epic"
EPIC_DELAYED_TRIGGER_KIND = "epic_upkeep_copy"
EPIC_UPKEEP_EVENT_KIND = "step.begin"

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

    def to_dict(self) -> dict[str, object]:
        return {
            "source_object_id": self.source_object_id,
            "source_logical_object_id": self.source_logical_object_id,
            "controller": self.controller,
            "name": self.name,
            "type_line": self.type_line,
            "mana_cost": self.mana_cost,
            "keywords": list(self.keywords),
            "oracle_lines": list(self.oracle_lines),
            "targets": list(self.targets),
            "has_targets": self.has_targets,
            "is_copy": self.is_copy,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> EpicSpellSnapshot:
        return cls(
            source_object_id=str(raw["source_object_id"]),
            source_logical_object_id=str(raw["source_logical_object_id"]),
            controller=str(raw["controller"]),
            name=str(raw["name"]),
            type_line=str(raw["type_line"]),
            mana_cost=str(raw["mana_cost"]),
            keywords=tuple(str(k) for k in raw.get("keywords", ())),
            oracle_lines=tuple(str(line) for line in raw.get("oracle_lines", ())),
            targets=tuple(str(t) for t in raw.get("targets", ())),
            has_targets=bool(raw.get("has_targets", False)),
            is_copy=bool(raw.get("is_copy", True)),
        )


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
    granted_keyword_variables: Sequence[GrantedKeywordVariableSpec] = (),
    state: Any = None,
) -> dict[str, object] | None:
    """Build the upkeep delayed-trigger spell copy payload (CR 702.50a, 702.50b).

    Returns ``None`` when it is not ``snapshot.controller``'s upkeep.
    If ``snapshot.has_targets`` is ``True`` and ``new_targets`` is supplied,
    the copy uses ``new_targets`` (must match target count); otherwise it retains
    the original ``snapshot.targets``. Copies are placed directly on the stack
    (not cast), so they remain legal under the epic cast prohibition.

    Any ``granted_keyword_variables`` are reevaluated live against ``state``
    (CR 702.1b) while preserving all existing snapshot keyword variants
    (CR 702.1c) and forbidding re-addition of ``epic``.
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
    keywords = snapshot.keywords
    if granted_keyword_variables:
        if state is None:
            raise ValueError("state is required to reevaluate granted keyword variables")
        evaluated: list[str] = []
        for spec in granted_keyword_variables:
            if spec.keyword.strip().casefold() == EPIC_MECHANIC:
                raise ValueError("Epic upkeep copy must not grant the epic keyword")
            evaluated.append(reevaluate_granted_keyword_instance(spec, state))
        keywords = (*keywords, *evaluated)
    return {
        "kind": "spell_copy",
        "is_cast": False,
        "controller": snapshot.controller,
        "source_object_id": snapshot.source_object_id,
        "source_logical_object_id": snapshot.source_logical_object_id,
        "name": snapshot.name,
        "type_line": snapshot.type_line,
        "mana_cost": snapshot.mana_cost,
        "keywords": keywords,
        "oracle_lines": snapshot.oracle_lines,
        "targets": chosen_targets,
        "has_epic": False,
    }


def schedule_epic_delayed_trigger(host, snapshot: EpicSpellSnapshot) -> DelayedTrigger:
    """Persist a rest-of-game upkeep delayed trigger for a resolved epic spell (CR 702.50a).

    Stored directly on ``host.state.delayed_triggers`` with ``once=False`` and
    ``expires_turn_sequence=None`` so the restriction and copy specification are
    transaction-safe, rollback-safe, and serialized with ``GameState``.
    """
    state = host.state
    index = sum(
        1
        for trigger in state.delayed_triggers
        if isinstance(trigger.stack_template, Mapping)
        and trigger.stack_template.get("kind") == EPIC_DELAYED_TRIGGER_KIND
    ) + 1
    ref = f"epic:{snapshot.controller}:{index}:{snapshot.source_object_id}"
    trigger = DelayedTrigger(
        trigger_id=ref,
        ref=ref,
        controller=snapshot.controller,
        label=f"Epic upkeep copy ({snapshot.name})",
        source_object_id=snapshot.source_object_id,
        source_logical_object_id=snapshot.source_logical_object_id,
        event_kind=EPIC_UPKEEP_EVENT_KIND,
        condition={"step": "upkeep", "active_player": snapshot.controller},
        stack_template={
            "kind": EPIC_DELAYED_TRIGGER_KIND,
            "epic_snapshot": snapshot.to_dict(),
        },
        once=False,
        created_turn_sequence=state.turn_sequence,
        expires_turn_sequence=None,
        active=True,
    )
    state.delayed_triggers.append(trigger)
    return trigger


def active_epic_triggers(state, seat: str) -> tuple[DelayedTrigger, ...]:
    """Return active rest-of-game epic delayed triggers controlled by ``seat``."""
    return tuple(
        trigger
        for trigger in state.delayed_triggers
        if trigger.active
        and trigger.controller == seat
        and isinstance(trigger.stack_template, Mapping)
        and trigger.stack_template.get("kind") == EPIC_DELAYED_TRIGGER_KIND
    )


def can_cast_spell_under_epic_state(state, seat: str) -> bool:
    """Return ``False`` once any epic spell controlled by ``seat`` has resolved (CR 702.50b)."""
    return not active_epic_triggers(state, seat)


def dispatch_epic_upkeep_copies(
    host,
    *,
    active_seat: str,
    new_targets_by_trigger_id: Mapping[str, tuple[str, ...]] | None = None,
    granted_keyword_variables_by_trigger_id: Mapping[str, Sequence[GrantedKeywordVariableSpec]] | None = None,
) -> tuple[StackItem, ...]:
    """Place non-cast upkeep spell copies on ``host.state.stack`` for ``active_seat`` (CR 702.50a, 702.50b)."""
    state = host.state
    triggers = active_epic_triggers(state, active_seat)
    if not triggers:
        return ()
    created: list[StackItem] = []
    target_overrides = new_targets_by_trigger_id or {}
    variable_overrides = granted_keyword_variables_by_trigger_id or {}
    with host.transaction():
        for trigger in triggers:
            snapshot = EpicSpellSnapshot.from_dict(trigger.stack_template["epic_snapshot"])
            payload = build_upkeep_epic_copy(
                snapshot,
                active_seat=active_seat,
                new_targets=target_overrides.get(trigger.trigger_id),
                granted_keyword_variables=variable_overrides.get(trigger.trigger_id, ()),
                state=state,
            )
            if payload is None:
                continue
            stack_ref = f"stack:epic:{state.turn_sequence}:{len(state.stack) + 1}:{trigger.trigger_id}"
            item = StackItem(
                stack_id=stack_ref,
                ref=stack_ref,
                kind="spell_copy",
                controller=snapshot.controller,
                label=snapshot.name,
                source_object_id=snapshot.source_object_id,
                semantic_key=EPIC_HANDLER_ID,
                targets=list(payload["targets"]),
                context={
                    "is_cast": False,
                    "has_epic": False,
                    "epic_trigger_id": trigger.trigger_id,
                    "keywords": list(payload["keywords"]),
                    "oracle_lines": list(snapshot.oracle_lines),
                    "type_line": snapshot.type_line,
                    "mana_cost": snapshot.mana_cost,
                },
            )
            state.stack.append(item)
            created.append(item)
    return tuple(created)


__all__ = [
    "EPIC_CAPABILITY",
    "EPIC_DELAYED_TRIGGER_KIND",
    "EPIC_HANDLER_ID",
    "EPIC_MECHANIC",
    "EPIC_UPKEEP_EVENT_KIND",
    "EpicSpellSnapshot",
    "active_epic_triggers",
    "build_upkeep_epic_copy",
    "can_cast_spell_under_epic_state",
    "create_epic_snapshot",
    "dispatch_epic_upkeep_copies",
    "parse_epic_line",
    "player_can_cast_spell_under_epic",
    "record_epic_resolution",
    "schedule_epic_delayed_trigger",
]
