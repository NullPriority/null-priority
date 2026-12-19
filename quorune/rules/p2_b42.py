"""Shared-mechanic helpers for the ``p2-b42`` Commander staple batch.

Cards covered:
- Shared Trauma (join forces X mill from library in seating order)
- Shield Broker (shield counter + control for as long as it has a shield counter)
- Silkguard ({X}{G} +1/+1 counters + hexproof for Auras, Equipment, and modified creatures)
- Silverquill Lecturer (grants demonstrate to creature spells you cast)
- Slippery Bogbonder (flash/hexproof, ETB hexproof counter + move counters onto target)
- SOLDIER Military Program (begin-combat modal, choose both if you control a commander)
- Spectacular Showdown (double strike counter + goad, overload {4}{R}{R}{R})

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b42"

FAMILY_CARDS = (
    "Shared Trauma",
    "Shield Broker",
    "Silkguard",
    "Silverquill Lecturer",
    "Slippery Bogbonder",
    "SOLDIER Military Program",
    "Spectacular Showdown",
)


# ---------------------------------------------------------------------------
# Shared turn-order & replay helpers
# ---------------------------------------------------------------------------


def seating_order_from(seats: Sequence[str], starting_seat: str) -> tuple[str, ...]:
    """Return player seats in turn order starting with ``starting_seat``."""
    if not seats:
        raise ValueError("seats must be non-empty")
    if starting_seat not in seats:
        raise ValueError(f"starting_seat {starting_seat!r} is not in seats")
    idx = seats.index(starting_seat)
    return tuple(seats[idx:]) + tuple(seats[:idx])


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _require_non_empty_str(value: Any, field: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _require_non_negative_int(value: Any, field: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _copy_counters(counters: Mapping[str, int] | None) -> dict[str, int]:
    if not counters:
        return {}
    result: dict[str, int] = {}
    for key, val in counters.items():
        if type(val) is not int or val < 0:
            raise ValueError(f"counter count for {key!r} must be a non-negative integer")
        if val > 0:
            result[str(key)] = val
    return result


def _is_creature(obj: Mapping[str, Any]) -> bool:
    if "is_creature" in obj:
        return bool(obj["is_creature"])
    type_line = str(obj.get("type_line", "")).casefold()
    return "creature" in type_line


def _has_subtype(obj: Mapping[str, Any], subtype: str) -> bool:
    want = subtype.casefold()
    subtypes = obj.get("subtypes")
    if subtypes is not None:
        return any(str(s).casefold() == want for s in subtypes)
    type_line = str(obj.get("type_line", "")).casefold()
    return want in type_line.replace("—", " ").replace("-", " ").split()


def _has_keyword(obj: Mapping[str, Any], keyword: str) -> bool:
    want = keyword.casefold()
    keywords = obj.get("keywords", ())
    return any(str(k).casefold() == want for k in keywords)


# ---------------------------------------------------------------------------
# 1. Shared Trauma ({B} Sorcery — Join forces mill)
# ---------------------------------------------------------------------------


def resolve_shared_trauma(
    source_ref: str,
    seats: Sequence[str],
    caster_seat: str,
    payments: Mapping[str, int],
    libraries: Mapping[str, Sequence[str]],
) -> dict[str, Any]:
    """Resolve Shared Trauma in seating order starting with ``caster_seat``.

    Each player may pay any non-negative amount of mana. Each player then mills
    ``X`` cards, where ``X`` is the total amount of mana paid by all players.
    Input mappings and library sequences are never mutated.
    """
    _require_non_empty_str(source_ref, "source_ref")
    order = seating_order_from(seats, caster_seat)

    normalized_payments: dict[str, int] = {}
    for seat in order:
        raw_paid = payments.get(seat, 0)
        normalized_payments[seat] = _require_non_negative_int(raw_paid, f"payments[{seat!r}]")

    extra_payers = set(payments) - set(order)
    if extra_payers:
        raise ValueError(f"Unknown seats in payments: {sorted(extra_payers)}")

    total_paid = sum(normalized_payments.values())
    milled_by_seat: dict[str, list[str]] = {}
    remaining_libraries: dict[str, list[str]] = {}
    for seat in order:
        lib = list(libraries.get(seat, ()))
        actual = min(total_paid, len(lib))
        milled_by_seat[seat] = lib[:actual]
        remaining_libraries[seat] = lib[actual:]

    return {
        "source_ref": source_ref,
        "caster_seat": caster_seat,
        "join_forces_order": list(order),
        "payments": normalized_payments,
        "total_mana_paid": total_paid,
        "milled_by_seat": milled_by_seat,
        "remaining_libraries": remaining_libraries,
    }


# ---------------------------------------------------------------------------
# 2. Shield Broker ({3}{U}{U} Creature — Octopus Advisor, 3/4)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShieldBrokerControlEffect:
    """Control-changing effect tied to a target having a shield counter."""

    source_ref: str
    controller: str
    target_ref: str
    previous_controller: str
    active: bool = True
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("ShieldBrokerControlEffect requires schema_version=1")
        _require_non_empty_str(self.source_ref, "source_ref")
        _require_non_empty_str(self.controller, "controller")
        _require_non_empty_str(self.target_ref, "target_ref")
        _require_non_empty_str(self.previous_controller, "previous_controller")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_ref": self.source_ref,
            "controller": self.controller,
            "target_ref": self.target_ref,
            "previous_controller": self.previous_controller,
            "active": self.active,
        }

    @classmethod
    def from_dict(cls, value: Any) -> ShieldBrokerControlEffect:
        expected = {
            "schema_version",
            "source_ref",
            "controller",
            "target_ref",
            "previous_controller",
            "active",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("ShieldBrokerControlEffect fields are closed")
        return cls(
            schema_version=value["schema_version"],
            source_ref=value["source_ref"],
            controller=value["controller"],
            target_ref=value["target_ref"],
            previous_controller=value["previous_controller"],
            active=bool(value["active"]),
        )


def is_legal_shield_broker_target(
    permanent: Mapping[str, Any],
    caster_seat: str,
) -> tuple[bool, str | None]:
    """Validate Shield Broker's target: noncommander creature you don't control."""
    _require_non_empty_str(caster_seat, "caster_seat")
    if permanent.get("zone", "battlefield") != "battlefield":
        return False, "not_on_battlefield"
    if not _is_creature(permanent):
        return False, "not_a_creature"
    if permanent.get("is_commander", False):
        return False, "is_commander"
    if permanent.get("controller") == caster_seat:
        return False, "controlled_by_caster"
    return True, None


def resolve_shield_broker_etb(
    source_ref: str,
    caster_seat: str,
    target: Mapping[str, Any],
) -> tuple[dict[str, int], ShieldBrokerControlEffect]:
    """Resolve Shield Broker's ETB trigger on ``target``.

    Adds one ``shield`` counter and returns the updated counter map along with
    the continuous control effect (active for as long as the creature has a
    shield counter on it, independent of Shield Broker remaining on board).
    """
    legal, reason = is_legal_shield_broker_target(target, caster_seat)
    if not legal:
        raise ValueError(f"Illegal Shield Broker target: {reason}")
    target_ref = _require_non_empty_str(target.get("id"), "target['id']")
    previous_controller = _require_non_empty_str(
        target.get("controller"), "target['controller']"
    )
    counters = _copy_counters(target.get("counters"))
    counters["shield"] = counters.get("shield", 0) + 1
    effect = ShieldBrokerControlEffect(
        source_ref=source_ref,
        controller=caster_seat,
        target_ref=target_ref,
        previous_controller=previous_controller,
        active=True,
    )
    return counters, effect


def evaluate_shield_broker_control(
    effect: ShieldBrokerControlEffect,
    target_counters: Mapping[str, int],
    *,
    target_in_combat: bool = False,
    combat_damage_assigned: bool = False,
) -> dict[str, Any]:
    """Re-evaluate Shield Broker's control effect given current shield counters.

    Per ruling (2022-04-29): if the creature loses its last shield counter
    during combat before assigning combat damage, changing controllers removes
    it from combat.
    """
    has_shield = target_counters.get("shield", 0) > 0
    if has_shield and effect.active:
        return {
            "active": True,
            "current_controller": effect.controller,
            "removed_from_combat": False,
        }
    removed = bool(effect.active and not has_shield and target_in_combat and not combat_damage_assigned)
    return {
        "active": False,
        "current_controller": effect.previous_controller,
        "removed_from_combat": removed,
    }


def apply_shield_damage_replacement(
    counters: Mapping[str, int],
    damage_amount: int,
    *,
    unpreventable: bool = False,
) -> dict[str, Any]:
    """Apply shield counter damage replacement (removes exactly 1 counter).

    Per ruling (2022-04-29): if damage is unpreventable, the damage is still
    dealt and one shield counter is still removed.
    """
    _require_non_negative_int(damage_amount, "damage_amount")
    updated = _copy_counters(counters)
    shield_count = updated.get("shield", 0)
    if damage_amount == 0 or shield_count <= 0:
        return {
            "counters": updated,
            "damage_dealt": damage_amount,
            "damage_prevented": 0,
            "shield_removed": False,
        }
    if shield_count == 1:
        del updated["shield"]
    else:
        updated["shield"] = shield_count - 1
    if unpreventable:
        return {
            "counters": updated,
            "damage_dealt": damage_amount,
            "damage_prevented": 0,
            "shield_removed": True,
        }
    return {
        "counters": updated,
        "damage_dealt": 0,
        "damage_prevented": damage_amount,
        "shield_removed": True,
    }


def apply_shield_destroy_replacement(
    counters: Mapping[str, int],
) -> dict[str, Any]:
    """Apply shield counter destroy replacement (not regeneration)."""
    updated = _copy_counters(counters)
    shield_count = updated.get("shield", 0)
    if shield_count <= 0:
        return {
            "counters": updated,
            "destroyed": True,
            "shield_removed": False,
        }
    if shield_count == 1:
        del updated["shield"]
    else:
        updated["shield"] = shield_count - 1
    return {
        "counters": updated,
        "destroyed": False,
        "shield_removed": True,
    }


def can_sacrifice_with_shield(counters: Mapping[str, int]) -> bool:
    """Shield counters never prevent a creature from being sacrificed."""
    _ = counters
    return True


# ---------------------------------------------------------------------------
# 3. Silkguard ({X}{G} Instant — +1/+1 counters + hexproof for modified)
# ---------------------------------------------------------------------------


def is_modified_creature(
    permanent: Mapping[str, Any],
    controller: str,
) -> bool:
    """Return True if ``permanent`` is a modified creature controlled by ``controller``.

    Per rulings (2022-02-18):
    - Any counter counts, regardless of kind or who placed it.
    - Any attached Equipment counts, regardless of who controls it.
    - An Aura only counts if controlled by ``controller``.
    """
    if permanent.get("controller") != controller:
        return False
    if not _is_creature(permanent):
        return False
    counters = permanent.get("counters", {})
    if any(int(v) > 0 for v in counters.values()):
        return True
    if permanent.get("attached_equipment"):
        return True
    for aura in permanent.get("attached_auras", ()):
        if isinstance(aura, Mapping) and aura.get("controller") == controller:
            return True
    return False


def resolve_silkguard(
    source_ref: str,
    caster_seat: str,
    x_value: int,
    target_ids: Sequence[str],
    permanents: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Silkguard: counters on up to X target creatures, then hexproof.

    Grants hexproof until end of turn to Auras you control, Equipment you
    control, and modified creatures you control (evaluated after placing the
    +1/+1 counters).
    """
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(caster_seat, "caster_seat")
    _require_non_negative_int(x_value, "x_value")
    if len(target_ids) > x_value:
        raise ValueError(f"Silkguard allows at most {x_value} targets, got {len(target_ids)}")
    if len(set(target_ids)) != len(target_ids):
        raise ValueError("Silkguard targets must be distinct")

    by_id: dict[str, dict[str, Any]] = {}
    ordered_ids: list[str] = []
    for perm in permanents:
        pid = _require_non_empty_str(perm.get("id"), "permanent['id']")
        copied = dict(perm)
        copied["counters"] = _copy_counters(perm.get("counters"))
        by_id[pid] = copied
        ordered_ids.append(pid)

    countered_ids: list[str] = []
    for tid in target_ids:
        if tid not in by_id:
            raise ValueError(f"Unknown Silkguard target {tid!r}")
        perm = by_id[tid]
        if perm.get("controller") != caster_seat or not _is_creature(perm):
            raise ValueError(f"Illegal Silkguard target {tid!r}: must be a creature you control")
        perm["counters"]["+1/+1"] = perm["counters"].get("+1/+1", 0) + 1
        countered_ids.append(tid)

    hexproof_ids: list[str] = []
    for pid in ordered_ids:
        perm = by_id[pid]
        if perm.get("controller") != caster_seat:
            continue
        is_aura = _has_subtype(perm, "Aura")
        is_equipment = _has_subtype(perm, "Equipment")
        if is_aura or is_equipment or is_modified_creature(perm, caster_seat):
            perm["hexproof_until_eot"] = True
            hexproof_ids.append(pid)

    return {
        "source_ref": source_ref,
        "caster_seat": caster_seat,
        "x_value": x_value,
        "countered_ids": countered_ids,
        "hexproof_until_eot_ids": hexproof_ids,
        "permanents": [by_id[pid] for pid in ordered_ids],
    }


# ---------------------------------------------------------------------------
# 4. Silverquill Lecturer ({4}{W} Creature — Kor Wizard, 3/3 — Demonstrate)
# ---------------------------------------------------------------------------


def grants_demonstrate(
    spell: Mapping[str, Any],
    caster_seat: str,
    lecturer_controller: str,
) -> bool:
    """Return True if Silverquill Lecturer grants demonstrate to ``spell``."""
    return caster_seat == lecturer_controller and _is_creature(spell)


def resolve_demonstrate_trigger(
    spell: Mapping[str, Any],
    caster_seat: str,
    seats: Sequence[str],
    *,
    controller_copies: bool,
    chosen_opponent: str | None = None,
    opponent_copies: bool = False,
) -> dict[str, Any]:
    """Resolve a demonstrate trigger on ``spell``.

    Per rulings (2024-06-07):
    - If the controller declines to copy, no opponent gets to copy.
    - Copies inherit cast choices (``x_value``, ``kicked``, ``additional_costs``,
      ``alternative_cost``, ``targets``).
    - Stack resolution order (LIFO): opponent's copy -> controller's copy -> original.
    - Copies of permanent spells become tokens on ETB and are NOT "created".
    """
    _require_non_empty_str(caster_seat, "caster_seat")
    if caster_seat not in seats:
        raise ValueError(f"caster_seat {caster_seat!r} is not in seats")

    original_entry = {
        "kind": "original",
        "controller": caster_seat,
        "spell_id": _require_non_empty_str(spell.get("id"), "spell['id']"),
        "name": spell.get("name"),
        "x_value": spell.get("x_value"),
        "kicked": bool(spell.get("kicked", False)),
        "additional_costs": list(spell.get("additional_costs", ())),
        "alternative_cost": spell.get("alternative_cost"),
        "targets": list(spell.get("targets", ())),
        "becomes_token_on_etb": False,
        "is_created_token": False,
    }
    stack: list[dict[str, Any]] = [original_entry]

    if not controller_copies:
        return {
            "controller_copied": False,
            "chosen_opponent": None,
            "opponent_copied": False,
            "stack_bottom_to_top": stack,
            "resolution_order": list(reversed([e["kind"] for e in stack])),
        }

    if chosen_opponent is None or chosen_opponent not in seats:
        raise ValueError("chosen_opponent must be a valid seat when controller copies")
    if chosen_opponent == caster_seat:
        raise ValueError("chosen_opponent must be an opponent, not the spell's controller")

    def _make_copy(kind: str, controller: str) -> dict[str, Any]:
        return {
            "kind": kind,
            "controller": controller,
            "spell_id": f"{original_entry['spell_id']}::{kind}",
            "name": original_entry["name"],
            "x_value": original_entry["x_value"],
            "kicked": original_entry["kicked"],
            "additional_costs": list(original_entry["additional_costs"]),
            "alternative_cost": original_entry["alternative_cost"],
            "targets": list(original_entry["targets"]),
            "becomes_token_on_etb": _is_creature(spell) or bool(spell.get("is_permanent", False)),
            "is_created_token": False,
        }

    stack.append(_make_copy("controller_copy", caster_seat))
    if opponent_copies:
        stack.append(_make_copy("opponent_copy", chosen_opponent))

    return {
        "controller_copied": True,
        "chosen_opponent": chosen_opponent,
        "opponent_copied": bool(opponent_copies),
        "stack_bottom_to_top": stack,
        "resolution_order": list(reversed([e["kind"] for e in stack])),
    }


# ---------------------------------------------------------------------------
# 5. Slippery Bogbonder ({3}{G} Creature — Human Druid, 3/3)
# ---------------------------------------------------------------------------

SLIPPERY_BOGBONDER_KEYWORDS = ("Flash", "Hexproof")


@dataclass(frozen=True, slots=True)
class CounterMove:
    """Single counter-movement instruction for Slippery Bogbonder."""

    from_creature_id: str
    counter_type: str
    count: int

    def __post_init__(self) -> None:
        _require_non_empty_str(self.from_creature_id, "from_creature_id")
        _require_non_empty_str(self.counter_type, "counter_type")
        if type(self.count) is not int or self.count <= 0:
            raise ValueError("count must be a positive integer")


def resolve_slippery_bogbonder_etb(
    source_ref: str,
    caster_seat: str,
    target_id: str,
    creatures: Sequence[Mapping[str, Any]],
    moves: Sequence[CounterMove | Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Resolve Slippery Bogbonder's ETB trigger.

    Per rulings (2020-04-17):
    - Puts a hexproof counter on ``target_id`` (may be an opponent's creature).
    - May move zero or more counters from any number of other creatures you
      control onto ``target_id``.
    - Cannot move counters from ``target_id`` onto itself.
    """
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(caster_seat, "caster_seat")
    _require_non_empty_str(target_id, "target_id")

    by_id: dict[str, dict[str, Any]] = {}
    ordered_ids: list[str] = []
    for creature in creatures:
        cid = _require_non_empty_str(creature.get("id"), "creature['id']")
        copied = dict(creature)
        copied["counters"] = _copy_counters(creature.get("counters"))
        by_id[cid] = copied
        ordered_ids.append(cid)

    if target_id not in by_id or not _is_creature(by_id[target_id]):
        raise ValueError(f"Illegal Slippery Bogbonder target {target_id!r}")

    # Step 1: Put a hexproof counter on target creature.
    target = by_id[target_id]
    target["counters"]["hexproof"] = target["counters"].get("hexproof", 0) + 1

    # Step 2: Validate and apply counter moves.
    applied_moves: list[dict[str, Any]] = []
    for raw in moves:
        if isinstance(raw, CounterMove):
            move = raw
        else:
            move = CounterMove(
                from_creature_id=raw["from_creature_id"],
                counter_type=raw["counter_type"],
                count=raw["count"],
            )
        if move.from_creature_id == target_id:
            raise ValueError("Cannot move counters from the target creature onto itself")
        src = by_id.get(move.from_creature_id)
        if src is None or not _is_creature(src):
            raise ValueError(f"Unknown source creature {move.from_creature_id!r}")
        if src.get("controller") != caster_seat:
            raise ValueError(
                f"Cannot move counters from creature {move.from_creature_id!r} not controlled by {caster_seat!r}"
            )
        avail = src["counters"].get(move.counter_type, 0)
        if avail < move.count:
            raise ValueError(
                f"Creature {move.from_creature_id!r} only has {avail} {move.counter_type!r} counters"
            )
        if avail == move.count:
            del src["counters"][move.counter_type]
        else:
            src["counters"][move.counter_type] = avail - move.count
        target["counters"][move.counter_type] = target["counters"].get(move.counter_type, 0) + move.count
        applied_moves.append(
            {
                "from_creature_id": move.from_creature_id,
                "to_creature_id": target_id,
                "counter_type": move.counter_type,
                "count": move.count,
            }
        )

    return {
        "source_ref": source_ref,
        "caster_seat": caster_seat,
        "target_id": target_id,
        "applied_moves": applied_moves,
        "creatures": [by_id[cid] for cid in ordered_ids],
    }


# ---------------------------------------------------------------------------
# 6. SOLDIER Military Program ({2}{W} Enchantment)
# ---------------------------------------------------------------------------

SOLDIER_MODE_CREATE = "create_soldier_token"
SOLDIER_MODE_BUFF = "buff_soldiers"
SOLDIER_MODES = (SOLDIER_MODE_CREATE, SOLDIER_MODE_BUFF)

SOLDIER_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Soldier",
    "characteristics": {
        "type_line": "Token Creature — Soldier",
        "power": "1",
        "toughness": "1",
        "colors": ["W"],
        "keywords": [],
    },
}


def controls_a_commander(
    permanents: Iterable[Mapping[str, Any]],
    controller: str,
) -> bool:
    """Return True if ``controller`` controls any commander (need not own it)."""
    return any(
        p.get("controller") == controller and bool(p.get("is_commander", False))
        for p in permanents
    )


def should_trigger_soldier_program(step: str, active_seat: str, controller: str) -> bool:
    """Return True at the beginning of combat on ``controller``'s turn."""
    return step.strip().casefold() == "beginning_of_combat" and active_seat == controller


def resolve_soldier_military_program(
    source_ref: str,
    controller: str,
    chosen_modes: Sequence[str],
    permanents: Sequence[Mapping[str, Any]],
    *,
    buff_target_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Resolve SOLDIER Military Program's beginning-of-combat modal trigger.

    Per rulings (2025-06-06):
    - Controlling a commander allows choosing both modes instead of one.
    - Controlling multiple commanders grants no extra bonus.
    - The commander doesn't have to be your commander.
    """
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(controller, "controller")
    if not chosen_modes:
        raise ValueError("Must choose at least one mode")
    if len(set(chosen_modes)) != len(chosen_modes):
        raise ValueError("Chosen modes must be distinct")
    for mode in chosen_modes:
        if mode not in SOLDIER_MODES:
            raise ValueError(f"Unknown mode {mode!r}")

    has_commander = controls_a_commander(permanents, controller)
    if len(chosen_modes) == 2 and not has_commander:
        raise ValueError("Cannot choose both modes without controlling a commander")

    tokens_created: list[dict[str, Any]] = []
    buffed_ids: list[str] = []
    by_id = {str(p.get("id")): p for p in permanents if p.get("id") is not None}

    if SOLDIER_MODE_BUFF in chosen_modes:
        if len(buff_target_ids) > 2:
            raise ValueError("SOLDIER Military Program can buff at most two Soldiers")
        if len(set(buff_target_ids)) != len(buff_target_ids):
            raise ValueError("Buff targets must be distinct")
        for tid in buff_target_ids:
            perm = by_id.get(tid)
            if perm is None:
                raise ValueError(f"Unknown buff target {tid!r}")
            if perm.get("controller") != controller or not _has_subtype(perm, "Soldier"):
                raise ValueError(f"Illegal buff target {tid!r}: must be a Soldier you control")
            buffed_ids.append(tid)
    elif buff_target_ids:
        raise ValueError("buff_target_ids provided without choosing buff_soldiers mode")

    if SOLDIER_MODE_CREATE in chosen_modes:
        tokens_created.append(
            {
                "controller": controller,
                "quantity": 1,
                "token": dict(SOLDIER_TOKEN_DEFINITION),
            }
        )

    return {
        "source_ref": source_ref,
        "controller": controller,
        "controls_commander": has_commander,
        "chosen_modes": list(chosen_modes),
        "tokens_created": tokens_created,
        "buffed_soldier_ids": buffed_ids,
    }


# ---------------------------------------------------------------------------
# 7. Spectacular Showdown ({1}{R} Sorcery — Overload {4}{R}{R}{R})
# ---------------------------------------------------------------------------

SPECTACULAR_SHOWDOWN_MANA_COST = "{1}{R}"
SPECTACULAR_SHOWDOWN_MANA_VALUE = 2
SPECTACULAR_SHOWDOWN_OVERLOAD_COST = "{4}{R}{R}{R}"


@dataclass(frozen=True, slots=True)
class GoadDirective:
    """Goad restriction lasting until the goading player's next turn."""

    goaded_by: str
    creature_id: str
    until_next_turn_of: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("GoadDirective requires schema_version=1")
        _require_non_empty_str(self.goaded_by, "goaded_by")
        _require_non_empty_str(self.creature_id, "creature_id")
        _require_non_empty_str(self.until_next_turn_of, "until_next_turn_of")


def can_use_overload(*, without_paying_mana_cost: bool = False) -> bool:
    """Per ruling (2024-01-12): overload cannot be used when casting for free."""
    return not without_paying_mana_cost


def compute_spectacular_showdown_cost(
    *,
    overloaded: bool = False,
    cost_increases: int = 0,
    cost_reductions: int = 0,
) -> dict[str, Any]:
    """Compute total cost while preserving mana value of 2."""
    _require_non_negative_int(cost_increases, "cost_increases")
    _require_non_negative_int(cost_reductions, "cost_reductions")
    base_generic = 4 if overloaded else 1
    red_pips = 3 if overloaded else 1
    generic = max(0, base_generic + cost_increases - cost_reductions)
    total_cost = (f"{{{generic}}}" if generic > 0 else "") + ("{R}" * red_pips)
    return {
        "overloaded": overloaded,
        "total_cost": total_cost,
        "mana_value": SPECTACULAR_SHOWDOWN_MANA_VALUE,
    }


def evaluate_goad_attack(
    directive: GoadDirective,
    defender_seat: str,
    available_opponents: Sequence[str],
) -> tuple[bool, str | None]:
    """Check whether attacking ``defender_seat`` satisfies ``directive``."""
    others = [s for s in available_opponents if s != directive.goaded_by]
    if defender_seat == directive.goaded_by and others:
        return False, "must_attack_other_player_if_able"
    return True, None


def resolve_spectacular_showdown(
    source_ref: str,
    caster_seat: str,
    creatures: Sequence[Mapping[str, Any]],
    *,
    overloaded: bool = False,
    target_id: str | None = None,
    without_paying_mana_cost: bool = False,
) -> dict[str, Any]:
    """Resolve Spectacular Showdown (targeted or overloaded).

    Per rulings (2024-01-12):
    - Overloaded spells have no targets and bypass hexproof / protection from red.
    - Cannot overload when cast without paying its mana cost.
    - Only creatures that actually received a double strike counter are goaded.
    """
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(caster_seat, "caster_seat")

    if overloaded and not can_use_overload(without_paying_mana_cost=without_paying_mana_cost):
        raise ValueError("Cannot pay overload cost when casting without paying mana cost")

    by_id: dict[str, dict[str, Any]] = {}
    ordered_ids: list[str] = []
    for creature in creatures:
        cid = _require_non_empty_str(creature.get("id"), "creature['id']")
        copied = dict(creature)
        copied["counters"] = _copy_counters(creature.get("counters"))
        by_id[cid] = copied
        ordered_ids.append(cid)

    if overloaded:
        if target_id is not None:
            raise ValueError("Overloaded Spectacular Showdown must not have a target")
        affected_ids = [cid for cid in ordered_ids if _is_creature(by_id[cid])]
    else:
        if target_id is None:
            raise ValueError("Non-overloaded Spectacular Showdown requires a target")
        if target_id not in by_id or not _is_creature(by_id[target_id]):
            raise ValueError(f"Illegal Spectacular Showdown target {target_id!r}")
        target = by_id[target_id]
        if target.get("controller") != caster_seat and _has_keyword(target, "hexproof"):
            raise ValueError(f"Target {target_id!r} has hexproof")
        if _has_keyword(target, "protection from red"):
            raise ValueError(f"Target {target_id!r} has protection from red")
        affected_ids = [target_id]

    counter_added_ids: list[str] = []
    goad_directives: list[GoadDirective] = []
    for cid in affected_ids:
        creature = by_id[cid]
        if creature.get("prevent_counters", False):
            continue
        creature["counters"]["double strike"] = creature["counters"].get("double strike", 0) + 1
        counter_added_ids.append(cid)
        goad_directives.append(
            GoadDirective(
                goaded_by=caster_seat,
                creature_id=cid,
                until_next_turn_of=caster_seat,
            )
        )

    return {
        "source_ref": source_ref,
        "caster_seat": caster_seat,
        "overloaded": overloaded,
        "mana_value": SPECTACULAR_SHOWDOWN_MANA_VALUE,
        "counter_added_ids": counter_added_ids,
        "goaded_ids": [d.creature_id for d in goad_directives],
        "goad_directives": goad_directives,
        "creatures": [by_id[cid] for cid in ordered_ids],
    }
