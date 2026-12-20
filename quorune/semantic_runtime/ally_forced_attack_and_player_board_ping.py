"""Runtime semantics for conditional Ally forced-attack and player/planeswalker board ping.

Covers:
1. Reckless Cohort (``015b1006-decb-4d94-940e-bca550e0ad5b``, ``{1}{R}``, Creature — Human Warrior Ally):
   "This creature attacks each combat if able unless you control another Ally."
   Rulings (2015-08-25):
   - Checks whether you control another Ally as attacking creatures are declared (CR 508.1d).
   - If you control another Ally, it may still attack; it just isn't forced to do so.
   - If you don't control another Ally, it doesn't attack if it's tapped, affected by a can't-attack
     effect, summoning sick without haste, or if attacking requires paying a cost you choose not to pay.

2. Chandra's Fury (``eb16f188-fe12-4a13-9947-d43cd6ce270c``, ``{4}{R}``, Instant):
   "Chandra's Fury deals 4 damage to target player or planeswalker and 1 damage to each creature
   that player or that planeswalker's controller controls."
   Ruling (2015-06-22):
   - If the target player or planeswalker becomes illegal before resolution, the spell doesn't
     resolve and no creature is dealt 1 damage (CR 608.2b).
   - Creatures themselves are not targeted, so hexproof/shroud on individual creatures does not
     prevent the 1 damage.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import non_empty_str
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Reckless Cohort constants
# ---------------------------------------------------------------------------

RECKLESS_COHORT_NAME = "Reckless Cohort"
RECKLESS_COHORT_ORACLE_ID = "015b1006-decb-4d94-940e-bca550e0ad5b"
RECKLESS_COHORT_TEMPLATE_ID = "ally-forced-attack-reckless-cohort-v1"
RECKLESS_COHORT_OP = "ally_forced_attack_requirement"
RECKLESS_COHORT_CAPABILITY = "combat.attack_requirement.unless_control_another_ally"
RECKLESS_COHORT_EVENT = "combat.ally_forced_attack.evaluated"
RECKLESS_COHORT_STATS_KEY = "ally_forced_attack_records"

# ---------------------------------------------------------------------------
# Chandra's Fury constants
# ---------------------------------------------------------------------------

CHANDRAS_FURY_NAME = "Chandra's Fury"
CHANDRAS_FURY_ORACLE_ID = "eb16f188-fe12-4a13-9947-d43cd6ce270c"
CHANDRAS_FURY_TEMPLATE_ID = "player-or-planeswalker-board-ping-v1"
CHANDRAS_FURY_OP = "chandras_fury_damage_and_sweep"
CHANDRAS_FURY_HANDLER_ID = "choice.chandras_fury.target.v1"
CHANDRAS_FURY_CAPABILITY = "spell.chandras_fury.player_or_planeswalker_and_controller_creatures"
CHANDRAS_FURY_EVENT = "spell.chandras_fury.resolved"
CHANDRAS_FURY_STATS_KEY = "chandras_fury_records"
CHANDRAS_FURY_PRIMARY_DAMAGE = 4
CHANDRAS_FURY_CREATURE_DAMAGE = 1
VALID_FURY_TARGET_KINDS: frozenset[str] = frozenset({"player", "planeswalker"})

ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_OPS: frozenset[str] = frozenset(
    {
        RECKLESS_COHORT_OP,
        CHANDRAS_FURY_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared local helpers
# ---------------------------------------------------------------------------


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_zone(card: Any) -> str:
    return str(getattr(card, "zone", "") or "")


def _card_type_parts(host: Any, card: Any) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    type_line = _card_type_line(host, card)
    if not type_line:
        return ((), (), ())
    card_types, subtypes, supertypes = type_parts(type_line)
    return (tuple(card_types), tuple(subtypes), tuple(supertypes))


def _is_creature_on_battlefield(host: Any, card: Any) -> bool:
    if card is None or _card_zone(card) != "battlefield":
        return False
    card_types, _subtypes, _supertypes = _card_type_parts(host, card)
    return "creature" in card_types


def _is_planeswalker_on_battlefield(host: Any, card: Any) -> bool:
    if card is None or _card_zone(card) != "battlefield":
        return False
    card_types, _subtypes, _supertypes = _card_type_parts(host, card)
    return "planeswalker" in card_types


def _is_ally_permanent(host: Any, card: Any) -> bool:
    if card is None or _card_zone(card) != "battlefield":
        return False
    _card_types, subtypes, _supertypes = _card_type_parts(host, card)
    if "ally" in subtypes:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("all_creature_types", False)):
            return True
        extra_subtypes = ann.get("subtypes") or ()
        if any(str(s).casefold() == "ally" for s in extra_subtypes):
            return True
    return False


def _is_tapped(card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "tapped", False)):
        return True
    ann = getattr(card, "annotations", None)
    return isinstance(ann, Mapping) and bool(ann.get("tapped", False))


def _has_keyword(card: Any, keyword: str) -> bool:
    needle = keyword.casefold()
    kws = getattr(card, "keywords", None) or ()
    if any(str(k).casefold() == needle for k in kws):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get(needle, False)):
            return True
        ann_kws = ann.get("keywords") or ()
        if any(str(k).casefold() == needle for k in ann_kws):
            return True
    return False


def _is_summoning_sick(card: Any) -> bool:
    if bool(getattr(card, "summoning_sick", False)):
        return True
    ann = getattr(card, "annotations", None)
    return isinstance(ann, Mapping) and bool(ann.get("summoning_sick", False))


def _is_player_in_game(state: Any, seat: str) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    return pstate is not None and bool(getattr(pstate, "in_game", True))


def _player_has_target_protection(pstate: Any, spell_controller: str) -> bool:
    if pstate is None:
        return False
    seat = str(getattr(pstate, "seat", "") or "")
    ann = getattr(pstate, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("shroud", False)):
            return True
        if bool(ann.get("hexproof", False)) and seat != spell_controller:
            return True
    return False


def _permanent_has_target_protection(card: Any, spell_controller: str) -> bool:
    if card is None:
        return False
    if _has_keyword(card, "shroud"):
        return True
    if _has_keyword(card, "hexproof") and _card_controller(card) != spell_controller:
        return True
    return False


def _mark_damage_on_creature(card: Any, amount: int) -> int:
    if amount <= 0:
        return 0
    if hasattr(card, "damage"):
        current = int(getattr(card, "damage", 0) or 0)
        card.damage = current + amount
    if hasattr(card, "damage_marked"):
        current_marked = int(getattr(card, "damage_marked", 0) or 0)
        card.damage_marked = current_marked + amount
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        ann["damage_marked"] = int(ann.get("damage_marked", 0) or 0) + amount
    return amount


def _remove_loyalty_from_planeswalker(card: Any, amount: int) -> tuple[int, int]:
    """Apply ``amount`` damage to a planeswalker by removing up to that many loyalty counters (CR 120.3c)."""
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict) and "loyalty" in counters:
        before = int(counters.get("loyalty", 0) or 0)
        after = max(0, before - amount)
        counters["loyalty"] = after
        if hasattr(card, "loyalty"):
            card.loyalty = after
        return before, after
    if hasattr(card, "loyalty") and getattr(card, "loyalty") is not None:
        before = int(getattr(card, "loyalty") or 0)
        after = max(0, before - amount)
        card.loyalty = after
        return before, after
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        before = int(ann.get("loyalty", 0) or 0)
        after = max(0, before - amount)
        ann["loyalty"] = after
        return before, after
    return 0, 0


# ---------------------------------------------------------------------------
# Reckless Cohort (conditional forced attack unless controlling another Ally)
# ---------------------------------------------------------------------------


def controller_controls_another_ally(host: Any, controller: str, source_ref: str) -> bool:
    """Return True if ``controller`` controls any Ally permanent on the battlefield other than ``source_ref``."""
    state = _resolve_state(host)
    cards = getattr(state, "cards", None) or {}
    for ref, card in cards.items():
        if str(ref) == source_ref:
            continue
        if _card_controller(card) != controller:
            continue
        if _is_ally_permanent(host, card):
            return True
    return False


def evaluate_reckless_cohort_attack_requirement(
    host: Any,
    *,
    source_ref: str,
    controller: str,
    is_tapped: bool | None = None,
    summoning_sick: bool | None = None,
    has_haste: bool | None = None,
    cant_attack: bool = False,
    attack_cost_required: bool = False,
    willing_to_pay_cost: bool = False,
) -> dict[str, Any]:
    """Evaluate Reckless Cohort's attack requirement as attackers are declared (CR 508.1d)."""
    state = _resolve_state(host)
    card = _card_by_ref(state, source_ref)
    if card is None or _card_zone(card) != "battlefield":
        return {
            "source_ref": source_ref,
            "controller": controller,
            "controls_other_ally": False,
            "can_attack": False,
            "must_attack": False,
            "reason": "not_on_battlefield",
            "capability": RECKLESS_COHORT_CAPABILITY,
        }

    tapped = _is_tapped(card) if is_tapped is None else bool(is_tapped)
    sick = _is_summoning_sick(card) if summoning_sick is None else bool(summoning_sick)
    haste = _has_keyword(card, "haste") if has_haste is None else bool(has_haste)
    controls_other_ally = controller_controls_another_ally(host, controller, source_ref)

    if tapped:
        return {
            "source_ref": source_ref,
            "controller": controller,
            "controls_other_ally": controls_other_ally,
            "can_attack": False,
            "must_attack": False,
            "reason": "tapped",
            "capability": RECKLESS_COHORT_CAPABILITY,
        }
    if sick and not haste:
        return {
            "source_ref": source_ref,
            "controller": controller,
            "controls_other_ally": controls_other_ally,
            "can_attack": False,
            "must_attack": False,
            "reason": "summoning_sick",
            "capability": RECKLESS_COHORT_CAPABILITY,
        }
    if cant_attack or _has_keyword(card, "cant_attack"):
        return {
            "source_ref": source_ref,
            "controller": controller,
            "controls_other_ally": controls_other_ally,
            "can_attack": False,
            "must_attack": False,
            "reason": "cant_attack",
            "capability": RECKLESS_COHORT_CAPABILITY,
        }
    if controls_other_ally:
        return {
            "source_ref": source_ref,
            "controller": controller,
            "controls_other_ally": True,
            "can_attack": True,
            "must_attack": False,
            "reason": "controls_another_ally",
            "capability": RECKLESS_COHORT_CAPABILITY,
        }
    if attack_cost_required and not willing_to_pay_cost:
        return {
            "source_ref": source_ref,
            "controller": controller,
            "controls_other_ally": False,
            "can_attack": True,
            "must_attack": False,
            "reason": "attack_cost_unpaid",
            "capability": RECKLESS_COHORT_CAPABILITY,
        }
    return {
        "source_ref": source_ref,
        "controller": controller,
        "controls_other_ally": False,
        "can_attack": True,
        "must_attack": True,
        "reason": "no_other_ally",
        "capability": RECKLESS_COHORT_CAPABILITY,
    }


@dataclass(frozen=True, slots=True)
class AllyForcedAttackIntent:
    """Evaluates Reckless Cohort's forced-attack static ability at declare attackers."""

    controller: str
    source_ref: str
    cant_attack: bool = False
    attack_cost_required: bool = False
    willing_to_pay_cost: bool = False
    capability: str = RECKLESS_COHORT_CAPABILITY

    def __post_init__(self) -> None:
        non_empty_str(self.controller, "controller")
        non_empty_str(self.source_ref, "source_ref")


def execute_ally_forced_attack_intent(sink: Any, intent: AllyForcedAttackIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    result = evaluate_reckless_cohort_attack_requirement(
        sink,
        source_ref=intent.source_ref,
        controller=intent.controller,
        cant_attack=intent.cant_attack,
        attack_cost_required=intent.attack_cost_required,
        willing_to_pay_cost=intent.willing_to_pay_cost,
    )
    card = _card_by_ref(state, intent.source_ref)
    if card is not None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, dict):
            ann["must_attack"] = bool(result["must_attack"])
            ann["forced_attack_reason"] = str(result["reason"])
    records = _ensure_stats_list(state, RECKLESS_COHORT_STATS_KEY)
    records.append(dict(result))
    _log_event(sink, intent.controller, RECKLESS_COHORT_EVENT, "Reckless Cohort forced attack evaluation", result)
    return result


# ---------------------------------------------------------------------------
# Chandra's Fury (4 damage to target player/planeswalker + 1 to their creatures)
# ---------------------------------------------------------------------------


def legal_player_and_planeswalker_targets(host: Any, *, spell_controller: str = "") -> tuple[str, ...]:
    """Return sorted refs of all legal target players and battlefield planeswalkers."""
    state = _resolve_state(host)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    for seat in sorted(players):
        pstate = players[seat]
        if not bool(getattr(pstate, "in_game", True)):
            continue
        if spell_controller and _player_has_target_protection(pstate, spell_controller):
            continue
        targets.append(str(seat))
    cards = getattr(state, "cards", None) or {}
    for ref, card in sorted(cards.items()):
        if not _is_planeswalker_on_battlefield(host, card):
            continue
        if spell_controller and _permanent_has_target_protection(card, spell_controller):
            continue
        targets.append(str(ref))
    return tuple(targets)


def creatures_controlled_by(host: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures controlled by ``seat``.

    Chandra's Fury does not target these creatures, so hexproof and shroud are ignored.
    """
    state = _resolve_state(host)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for ref, card in sorted(cards.items()):
        if _card_controller(card) != seat:
            continue
        if _is_creature_on_battlefield(host, card):
            refs.append(str(ref))
    return tuple(refs)


def resolve_fury_target_kind(host: Any, target_ref: str) -> str:
    """Infer whether ``target_ref`` refers to a player seat or a planeswalker permanent."""
    state = _resolve_state(host)
    players = getattr(state, "players", None) or {}
    if target_ref in players:
        return "player"
    card = _card_by_ref(state, target_ref)
    if card is not None and _is_planeswalker_on_battlefield(host, card):
        return "planeswalker"
    return ""


@dataclass(frozen=True, slots=True)
class ChandrasFuryIntent:
    """Deals 4 damage to target player or planeswalker and 1 to each creature they control."""

    controller: str
    source_ref: str
    target_kind: str
    target_ref: str
    primary_damage: int = CHANDRAS_FURY_PRIMARY_DAMAGE
    creature_damage: int = CHANDRAS_FURY_CREATURE_DAMAGE
    capability: str = CHANDRAS_FURY_CAPABILITY

    def __post_init__(self) -> None:
        non_empty_str(self.controller, "controller")
        non_empty_str(self.source_ref, "source_ref")
        non_empty_str(self.target_ref, "target_ref")
        if self.target_kind not in VALID_FURY_TARGET_KINDS:
            raise SemanticNodeError(
                f"Invalid target_kind for {CHANDRAS_FURY_NAME}: {self.target_kind!r}"
            )
        if type(self.primary_damage) is not int or self.primary_damage < 0:
            raise SemanticNodeError(f"primary_damage must be non-negative int, got {self.primary_damage!r}")
        if type(self.creature_damage) is not int or self.creature_damage < 0:
            raise SemanticNodeError(f"creature_damage must be non-negative int, got {self.creature_damage!r}")


def execute_chandras_fury_intent(sink: Any, intent: ChandrasFuryIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    affected_controller = ""
    loyalty_before: int | None = None
    loyalty_after: int | None = None
    life_before: int | None = None
    life_after: int | None = None

    if intent.target_kind == "player":
        if not _is_player_in_game(state, intent.target_ref):
            result = {
                "source_ref": intent.source_ref,
                "controller": intent.controller,
                "target_kind": "player",
                "target_ref": intent.target_ref,
                "resolved": False,
                "fizzled": True,
                "reason": "illegal_player_target",
                "damaged_creatures": [],
                "capability": intent.capability,
            }
            _ensure_stats_list(state, CHANDRAS_FURY_STATS_KEY).append(dict(result))
            _log_event(sink, intent.controller, CHANDRAS_FURY_EVENT, "Chandra's Fury resolved", result)
            return result
        pstate = state.players[intent.target_ref]
        if _player_has_target_protection(pstate, intent.controller):
            result = {
                "source_ref": intent.source_ref,
                "controller": intent.controller,
                "target_kind": "player",
                "target_ref": intent.target_ref,
                "resolved": False,
                "fizzled": True,
                "reason": "protected_player_target",
                "damaged_creatures": [],
                "capability": intent.capability,
            }
            _ensure_stats_list(state, CHANDRAS_FURY_STATS_KEY).append(dict(result))
            _log_event(sink, intent.controller, CHANDRAS_FURY_EVENT, "Chandra's Fury resolved", result)
            return result
        life_before = int(getattr(pstate, "life", 0))
        life_after = life_before - intent.primary_damage
        pstate.life = life_after
        affected_controller = intent.target_ref
    else:
        pw_card = _card_by_ref(state, intent.target_ref)
        if pw_card is None or not _is_planeswalker_on_battlefield(sink, pw_card):
            result = {
                "source_ref": intent.source_ref,
                "controller": intent.controller,
                "target_kind": "planeswalker",
                "target_ref": intent.target_ref,
                "resolved": False,
                "fizzled": True,
                "reason": "illegal_planeswalker_target",
                "damaged_creatures": [],
                "capability": intent.capability,
            }
            _ensure_stats_list(state, CHANDRAS_FURY_STATS_KEY).append(dict(result))
            _log_event(sink, intent.controller, CHANDRAS_FURY_EVENT, "Chandra's Fury resolved", result)
            return result
        if _permanent_has_target_protection(pw_card, intent.controller):
            result = {
                "source_ref": intent.source_ref,
                "controller": intent.controller,
                "target_kind": "planeswalker",
                "target_ref": intent.target_ref,
                "resolved": False,
                "fizzled": True,
                "reason": "protected_planeswalker_target",
                "damaged_creatures": [],
                "capability": intent.capability,
            }
            _ensure_stats_list(state, CHANDRAS_FURY_STATS_KEY).append(dict(result))
            _log_event(sink, intent.controller, CHANDRAS_FURY_EVENT, "Chandra's Fury resolved", result)
            return result
        loyalty_before, loyalty_after = _remove_loyalty_from_planeswalker(pw_card, intent.primary_damage)
        affected_controller = _card_controller(pw_card)

    damaged_creatures: list[str] = []
    for cref in creatures_controlled_by(sink, affected_controller):
        creature = _card_by_ref(state, cref)
        if creature is not None:
            _mark_damage_on_creature(creature, intent.creature_damage)
            damaged_creatures.append(cref)

    result = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_kind": intent.target_kind,
        "target_ref": intent.target_ref,
        "affected_controller": affected_controller,
        "primary_damage": intent.primary_damage,
        "creature_damage": intent.creature_damage,
        "life_before": life_before,
        "life_after": life_after,
        "loyalty_before": loyalty_before,
        "loyalty_after": loyalty_after,
        "damaged_creatures": damaged_creatures,
        "resolved": True,
        "fizzled": False,
        "capability": intent.capability,
    }
    _ensure_stats_list(state, CHANDRAS_FURY_STATS_KEY).append(dict(result))
    _log_event(sink, intent.controller, CHANDRAS_FURY_EVENT, "Chandra's Fury resolved", result)
    return result


# ---------------------------------------------------------------------------
# Dispatcher & Stack-Effect Binder
# ---------------------------------------------------------------------------

ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_INTENT_TYPES: tuple[type[Any], ...] = (
    AllyForcedAttackIntent,
    ChandrasFuryIntent,
)


def execute_ally_forced_attack_and_player_board_ping_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, AllyForcedAttackIntent):
        return execute_ally_forced_attack_intent(sink, intent)
    if isinstance(intent, ChandrasFuryIntent):
        return execute_chandras_fury_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported ally_forced_attack_and_player_board_ping intent: {type(intent).__name__}")


def bind_ally_forced_attack_and_player_board_ping_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> tuple[Any, ...] | None:
    op = str(raw_effect.get("op") or "")
    if op not in ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    if op == RECKLESS_COHORT_OP:
        return (
            AllyForcedAttackIntent(
                controller=controller,
                source_ref=source_ref,
                cant_attack=bool(raw_effect.get("cant_attack", False)),
                attack_cost_required=bool(raw_effect.get("attack_cost_required", False)),
                willing_to_pay_cost=bool(raw_effect.get("willing_to_pay_cost", False)),
            ),
        )
    if op == CHANDRAS_FURY_OP:
        ctx = getattr(item, "context", None) or {}
        targets = getattr(item, "targets", None) or ()
        target_ref = str(
            raw_effect.get("target_ref")
            or (ctx.get("target_ref") if isinstance(ctx, Mapping) else "")
            or (targets[0] if targets else "")
            or ""
        )
        if not target_ref:
            return ()
        target_kind = str(
            raw_effect.get("target_kind")
            or (ctx.get("target_kind") if isinstance(ctx, Mapping) else "")
            or resolve_fury_target_kind(host, target_ref)
            or "player"
        )
        return (
            ChandrasFuryIntent(
                controller=controller,
                source_ref=source_ref,
                target_kind=target_kind,
                target_ref=target_ref,
            ),
        )
    return None
