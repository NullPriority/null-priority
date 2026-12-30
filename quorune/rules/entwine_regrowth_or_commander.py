"""Neutral owner for modal Entwine spells pairing graveyard regrowth with commander return.

CR 115.1, 608.2b, 700.2, 702.42, 903.3, 903.8:
- Reuses four existing trusted capabilities (zero new capabilities):
  ``casting.additional_cost.entwine_fixed_modes``,
  ``choice.modal.fixed_nonrepeating``,
  ``card.return.own_graveyard_to_owner_hand``, and
  ``zone.return.own_commander_choice``.
- Mode 1 returns one targeted permanent card from the controller's graveyard to
  its owner's hand through ``return_graveyard_card_to_owner_hand``.
- Mode 2 puts one commander owned by the controller from the command zone into
  its owner's hand without adding or incurring commander tax. If multiple
  commanders are in the command zone, the controller chooses one (not both).
- If no commander is in the command zone, mode 2 does nothing.
- When entwined, mode 2 is untargeted and still resolves even if mode 1's
  graveyard target leaves legality before resolution (CR 608.2b).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import effective_type_line, type_parts
from ..entwine_model import (
    ENTWINE_FIXED_CAPABILITY,
    ENTWINE_FIXED_MECHANIC,
    EntwineModeCost,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..return_to_hand import (
    ReturnToHandError,
    return_graveyard_card_to_owner_hand,
)
from ..rules.commander_return_choice import (
    COMMANDER_RETURN_CAPABILITY,
    COMMANDER_RETURN_MECHANIC,
    commander_return_effect,
    is_commander_return_effect,
)
from ..rules.rdup_5_common import is_closed_native_program
from ..util import mana_cost_to_vector


ACTIVE_ZONE = "stack"
EVENT = "resolve"
MECHANIC = "entwine-regrowth-or-commander"
FIELD = "entwine_regrowth_or_commander_version"
VERSION = 1

TEMPLATE_ID = "fixed-entwine-regrowth-or-commander-v1"
OPERATION = "entwine_regrowth_or_commander"
MODE_GRAVEYARD = "mode_1"
MODE_COMMANDER = "mode_2"
MODE_BOTH = "both"
LEGAL_MODE_SELECTIONS: tuple[tuple[str, ...], ...] = (
    (MODE_GRAVEYARD,),
    (MODE_COMMANDER,),
    (MODE_GRAVEYARD, MODE_COMMANDER),
)

GRAVEYARD_RETURN_CAPABILITY = "card.return.own_graveyard_to_owner_hand"
MODAL_NONREPEATING_CAPABILITY = "choice.modal.fixed_nonrepeating"

DEPENDENCIES: tuple[str, ...] = (
    ENTWINE_FIXED_CAPABILITY,
    MODAL_NONREPEATING_CAPABILITY,
    GRAVEYARD_RETURN_CAPABILITY,
    COMMANDER_RETURN_CAPABILITY,
)

CORE_MECHANICS: tuple[str, ...] = (
    "fixed-nonrepeating-modal",
    ENTWINE_FIXED_MECHANIC,
    "return-to-owner-hand",
    "cr-115-targets",
    COMMANDER_RETURN_MECHANIC,
    MECHANIC,
)

PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)
EVENT_CODE = "spell.entwine_regrowth_or_commander.resolved"
GRAVEYARD_RETURN_OP = "return_graveyard_card_to_owner_hand"


@dataclass(frozen=True, slots=True)
class ModalRegrowthCommanderResult:
    """Outcome of resolving a modal Entwine regrowth/commander-return spell."""

    actor: str
    modes: tuple[str, ...]
    entwined: bool
    returned_graveyard_ref: str
    returned_commander_ref: str
    graveyard_fizzled: bool
    commander_noop: bool


def entwine_cost_for_mana(cost_text: str = "{2}") -> EntwineModeCost:
    """Build the closed fixed-mana Entwine cost over the two printed modes."""
    vector, complex_symbols = mana_cost_to_vector(cost_text)
    if complex_symbols:
        raise ValueError(f"Unsupported complex Entwine cost: {cost_text!r}")
    return EntwineModeCost((MODE_GRAVEYARD, MODE_COMMANDER), vector)


def graveyard_mode_schema() -> dict[str, Any]:
    """Return the closed target schema for mode 1 (own graveyard permanent card)."""
    return {
        "zones": ["graveyard"],
        "categories": ["card"],
        "owner_relation": "you",
        "count": 1,
        "types_any": sorted(PERMANENT_TYPES),
    }


def modal_target_schema() -> dict[str, Any]:
    """Return the closed two-mode nonrepeating modal target schema."""
    return {
        "mode_count": 1,
        "min_modes": 1,
        "max_modes": 2,
        "modes": {
            MODE_GRAVEYARD: {
                "effects": [{"op": GRAVEYARD_RETURN_OP, "card": "$target.0"}],
                "target_schema": graveyard_mode_schema(),
                "mechanics": ["return-to-owner-hand", "cr-115-targets"],
            },
            MODE_COMMANDER: {
                "effects": [commander_return_effect()],
                "target_schema": None,
                "mechanics": [COMMANDER_RETURN_MECHANIC],
            },
        },
    }


def modal_cost_schema(entwine_mana: str = "{2}") -> dict[str, Any]:
    """Return the closed ``cost_schema`` mapping for the Entwine price."""
    price = entwine_cost_for_mana(entwine_mana)
    price.validate_schema(modal_target_schema())
    return {"entwine": price.to_dict()}


def _is_permanent_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tline = str(effective_type_line(host, card) or "")
    if not tline:
        annotations = getattr(card, "annotations", None) or {}
        if isinstance(annotations, Mapping):
            tline = str(annotations.get("type_line") or "")
    card_types, _, _ = type_parts(tline)
    return bool({t.casefold() for t in card_types} & PERMANENT_TYPES)


def _player_zone_cards(state: Any, owner: str, zone_name: str) -> list[Any]:
    player = state.players.get(owner)
    if player is None:
        return []
    out: list[Any] = []
    seen: set[str] = set()
    for oid in player.zones.get(zone_name, ()):
        card = state.cards.get(oid)
        if card is not None and card.zone == zone_name and card.object_id not in seen:
            seen.add(card.object_id)
            out.append(card)
    return out


def _card_by_ref(state: Any, ref: str) -> Any | None:
    if not ref:
        return None
    for card in state.cards.values():
        if getattr(card, "ref", None) == ref:
            return card
    return None


def eligible_graveyard_permanents(host: Any, owner: str) -> tuple[Any, ...]:
    """Return permanent cards currently in ``owner``'s graveyard, sorted by ref."""
    state = getattr(host, "state", host)
    rows = [
        card
        for card in _player_zone_cards(state, owner, "graveyard")
        if card.owner == owner and not getattr(card, "token", False) and _is_permanent_card(host, card)
    ]
    rows.sort(key=lambda c: c.ref)
    return tuple(rows)


def eligible_command_zone_commanders(host: Any, owner: str) -> tuple[Any, ...]:
    """Return non-token commander cards owned by ``owner`` in the command zone."""
    state = getattr(host, "state", host)
    player = state.players.get(owner)
    if player is None:
        return ()
    commander_ids = set(getattr(player, "commanders", ()) or ())
    commander_oracle_map = getattr(state, "commander_oracle_ids", None) or {}
    commander_oracle_ids = set(commander_oracle_map.get(owner, ()) or ())
    rows: list[Any] = []
    for card in _player_zone_cards(state, owner, "command"):
        if card.owner != owner or getattr(card, "token", False):
            continue
        annotations = getattr(card, "annotations", None) or {}
        is_cmd = (
            card.object_id in commander_ids
            or card.ref in commander_ids
            or (bool(getattr(card, "oracle_id", None)) and card.oracle_id in commander_oracle_ids)
            or bool(getattr(card, "is_commander", False))
            or bool(getattr(card, "commander", False))
            or (isinstance(annotations, Mapping) and bool(annotations.get("is_commander", False)))
        )
        if is_cmd:
            rows.append(card)
    rows.sort(key=lambda c: c.ref)
    return tuple(rows)


def normalize_selected_modes(
    modes: str | Sequence[str],
    *,
    entwined: bool = False,
) -> tuple[str, ...]:
    """Validate and canonicalize mode selection against CR 700.2 / CR 702.42."""
    if isinstance(modes, str):
        raw = (MODE_GRAVEYARD, MODE_COMMANDER) if modes == MODE_BOTH else (modes,)
    else:
        raw = tuple(str(m) for m in modes)
    if not raw or any(m not in (MODE_GRAVEYARD, MODE_COMMANDER) for m in raw):
        raise GameRuleError(f"Invalid modal selection: {modes!r}")
    if len(set(raw)) != len(raw):
        raise GameRuleError("Duplicate modes are not permitted without repeat text")
    ordered = tuple(m for m in (MODE_GRAVEYARD, MODE_COMMANDER) if m in raw)
    if len(ordered) == 2 and not entwined:
        raise GameRuleError("Choosing both modes requires paying the Entwine cost")
    return ordered


def _move_commander_to_hand(host: Any, card: Any, owner: str, *, reason: str) -> None:
    if hasattr(host, "move_card"):
        try:
            host.move_card(card.object_id, "hand", controller=owner, reason=reason)
            return
        except Exception as exc:
            if type(exc).__name__ == "ReplacementChoiceRequired" and hasattr(exc, "pending"):
                optional = tuple(getattr(exc.pending.choice, "optional_options", ()) or ())
                if not optional:
                    raise
                selections = tuple(f"decline:{opt}" for opt in optional[:1])
                host.move_card(
                    card.object_id,
                    "hand",
                    controller=owner,
                    reason=reason,
                    replacement_selections=selections,
                )
                return
            raise
    state = getattr(host, "state", host)
    old_list = state.players[card.owner].zones.get("command")
    if isinstance(old_list, list) and card.object_id in old_list:
        old_list.remove(card.object_id)
    hand_list = state.players[owner].zones.setdefault("hand", [])
    if card.object_id not in hand_list:
        hand_list.append(card.object_id)
    card.zone = "hand"
    card.controller = owner


def _return_graveyard_permanent(
    host: Any,
    actor: str,
    target_ref: str,
    *,
    expected_logical_id: str,
    reason: str,
) -> tuple[str, bool]:
    state = getattr(host, "state", host)
    card = _card_by_ref(state, target_ref)
    if (
        card is None
        or card.zone != "graveyard"
        or card.owner != actor
        or getattr(card, "token", False)
        or (expected_logical_id and card.logical_object_id != expected_logical_id)
        or not _is_permanent_card(host, card)
    ):
        return "", True
    if hasattr(host, "_resolve_object") and hasattr(host, "move_card"):
        try:
            result = return_graveyard_card_to_owner_hand(
                host, str(card.ref), actor=actor, reason=reason
            )
            if result is None:
                return "", True
            return (result.object_ref if result.returned_to_hand else ""), False
        except ReturnToHandError:
            return "", True
    _move_card_fallback(state, card, actor, from_zone="graveyard")
    return str(card.ref), False


def _move_card_fallback(state: Any, card: Any, owner: str, *, from_zone: str) -> None:
    old_list = state.players[card.owner].zones.get(from_zone)
    if isinstance(old_list, list) and card.object_id in old_list:
        old_list.remove(card.object_id)
    hand_list = state.players[owner].zones.setdefault("hand", [])
    if card.object_id not in hand_list:
        hand_list.append(card.object_id)
    card.zone = "hand"
    card.controller = owner


def resolve_entwine_regrowth_or_commander(
    host: Any,
    *,
    actor: str,
    modes: str | Sequence[str],
    entwined: bool = False,
    target_ref: str = "",
    target_logical_id: str = "",
    commander_ref: str = "",
    reason: str = "Modal regrowth or commander return",
) -> ModalRegrowthCommanderResult:
    """Resolve mode 1, mode 2, or both (when entwined) for ``actor``."""
    state = getattr(host, "state", host)
    player = state.players.get(actor)
    if player is None or not getattr(player, "in_game", True):
        raise GameRuleError(f"Actor {actor!r} is not an active player")

    selected = normalize_selected_modes(modes, entwined=entwined or modes == MODE_BOTH)
    is_entwined = len(selected) == 2

    returned_gy = ""
    gy_fizzled = False
    if MODE_GRAVEYARD in selected:
        returned_gy, gy_fizzled = _return_graveyard_permanent(
            host,
            actor,
            target_ref,
            expected_logical_id=target_logical_id,
            reason=reason,
        )

    returned_cmd = ""
    cmd_noop = False
    if MODE_COMMANDER in selected:
        candidates = eligible_command_zone_commanders(host, actor)
        if not candidates:
            cmd_noop = True
        elif len(candidates) == 1:
            chosen = candidates[0]
            if commander_ref and commander_ref != chosen.ref:
                raise GameRuleError(f"Commander ref {commander_ref!r} is not eligible")
            _move_commander_to_hand(host, chosen, actor, reason=reason)
            returned_cmd = str(chosen.ref)
        else:
            if not commander_ref:
                raise GameRuleError("Multiple commanders in command zone require an explicit choice")
            chosen = next((c for c in candidates if c.ref == commander_ref), None)
            if chosen is None:
                raise GameRuleError(f"Commander ref {commander_ref!r} is not an eligible commander")
            _move_commander_to_hand(host, chosen, actor, reason=reason)
            returned_cmd = str(chosen.ref)

    return ModalRegrowthCommanderResult(
        actor=actor,
        modes=selected,
        entwined=is_entwined,
        returned_graveyard_ref=returned_gy,
        returned_commander_ref=returned_cmd,
        graveyard_fizzled=gy_fizzled,
        commander_noop=cmd_noop,
    )


def entwine_regrowth_or_commander_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanics: Sequence[str],
    cost_schema: Mapping[str, Any] | None = None,
    active_zone: str = ACTIVE_ZONE,
    event: str | None = EVENT,
) -> tuple[str, ...]:
    """Return the exact trusted capability tuple for valid modal Entwine nodes."""
    if effects or active_zone != ACTIVE_ZONE or event != EVENT:
        return ()
    mech_set = set(mechanics)
    if not {MECHANIC, ENTWINE_FIXED_MECHANIC, COMMANDER_RETURN_MECHANIC} <= mech_set:
        return ()
    if not isinstance(cost_schema, Mapping) or set(cost_schema) != {"entwine"}:
        return ()
    try:
        price = EntwineModeCost.from_dict(thaw_value(cost_schema["entwine"]))
        price.validate_schema(target_schema)
    except (TypeError, ValueError, KeyError):
        return ()
    if thaw_value(target_schema) != modal_target_schema():
        return ()
    return DEPENDENCIES


def entwine_regrowth_or_commander_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a lowered ``CardProgram`` and return its trusted dependency tuple."""
    if MECHANIC not in getattr(program, "coverage", ()):
        return ()
    deps = entwine_regrowth_or_commander_node_capabilities(
        effects=program.effects,
        target_schema=program.target_schema,
        mechanics=program.coverage,
        cost_schema=program.cost_schema,
        active_zone=program.active_zone,
        event=program.event,
    )
    if not deps:
        raise ValueError("Invalid modal Entwine regrowth/commander program shape")
    return deps


def is_closed_entwine_regrowth_or_commander_program(program: Any) -> bool:
    return is_closed_native_program(entwine_regrowth_or_commander_runtime_dependencies, program)


__all__ = [
    "ACTIVE_ZONE",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "EVENT_CODE",
    "FIELD",
    "GRAVEYARD_RETURN_CAPABILITY",
    "LEGAL_MODE_SELECTIONS",
    "MECHANIC",
    "MODAL_NONREPEATING_CAPABILITY",
    "MODE_BOTH",
    "MODE_COMMANDER",
    "MODE_GRAVEYARD",
    "ModalRegrowthCommanderResult",
    "OPERATION",
    "PERMANENT_TYPES",
    "TEMPLATE_ID",
    "VERSION",
    "eligible_command_zone_commanders",
    "eligible_graveyard_permanents",
    "entwine_cost_for_mana",
    "entwine_regrowth_or_commander_node_capabilities",
    "entwine_regrowth_or_commander_runtime_dependencies",
    "graveyard_mode_schema",
    "is_closed_entwine_regrowth_or_commander_program",
    "modal_cost_schema",
    "modal_target_schema",
    "normalize_selected_modes",
    "resolve_entwine_regrowth_or_commander",
]
