"""Runtime semantics for Invigorate (CMD Mirror Mastery).

Invigorate (``9264c198-76c7-4ac0-9334-37c691de1b54``, ``{2}{G}``, Instant):
"If you control a Forest, rather than pay this spell's mana cost, you may have an
opponent gain 3 life.
Target creature gets +4/+4 until end of turn."

Official rulings (2020-08-07):
- To determine the total cost of a spell, start with the mana cost or alternative
  cost you're paying (such as the alternative cost of Invigorate), add any cost
  increases, then apply any cost reductions. The mana value of the spell remains
  unchanged (3), no matter what the total cost to cast it was.
- If an effect says that an opponent can't gain life, you can't have that player
  gain life to pay Invigorate's alternative cost. If an effect instead replaces
  life gain, such as that of Sulfuric Vortex, you may choose to pay the cost even
  though the cost's action is replaced with nothing.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..entity_models import CardInstance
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
# Constants
# ---------------------------------------------------------------------------

INVIGORATE_NAME = "Invigorate"
INVIGORATE_ORACLE_ID = "9264c198-76c7-4ac0-9334-37c691de1b54"
INVIGORATE_BASE_MANA_COST = "{2}{G}"
INVIGORATE_MANA_VALUE = 3
INVIGORATE_ALT_COST_LIFE_GAIN = 3
INVIGORATE_POWER_MOD = 4
INVIGORATE_TOUGHNESS_MOD = 4

INVIGORATE_ALT_COST_TEMPLATE_ID = "invigorate-alt-cost-opponent-life-gain-v1"
INVIGORATE_PUMP_TEMPLATE_ID = "invigorate-pump-plus4-plus4-eot-v1"

INVIGORATE_ALT_COST_OP = "invigorate_alt_cost"
INVIGORATE_PUMP_OP = "invigorate_pump_eot"

INVIGORATE_ALT_COST_HANDLER_ID = "choice.invigorate.alt_cost_opponent.v1"
INVIGORATE_TARGET_HANDLER_ID = "choice.invigorate.target_creature.v1"

INVIGORATE_ALT_COST_CAPABILITY = "cost.alternative.control_forest_opponent_gain_life"
INVIGORATE_PUMP_CAPABILITY = "spell.invigorate.target_creature_plus4_eot"

INVIGORATE_ALT_COST_EVENT = "cost.invigorate.alternative_paid"
INVIGORATE_PUMP_EVENT = "spell.invigorate.resolved"
INVIGORATE_STATS_KEY = "invigorate_records"

INVIGORATE_OPS: frozenset[str] = frozenset(
    {
        INVIGORATE_ALT_COST_OP,
        INVIGORATE_PUMP_OP,
    }
)


# ---------------------------------------------------------------------------
# Pure state inspection helpers
# ---------------------------------------------------------------------------


def _card_controller(card: CardInstance | Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_zone(card: CardInstance | Any) -> str:
    return str(getattr(card, "zone", "") or "")


def _card_type_parts(host: Any, card: CardInstance | Any) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    type_line = _card_type_line(host, card)
    if not type_line:
        return ((), (), ())
    card_types, subtypes, supertypes = type_parts(type_line)
    return (tuple(card_types), tuple(subtypes), tuple(supertypes))


def _is_creature_on_battlefield(host: Any, card: CardInstance | Any) -> bool:
    if card is None or _card_zone(card) != "battlefield":
        return False
    card_types, _subtypes, _supertypes = _card_type_parts(host, card)
    if "creature" in card_types:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("is_creature", False)):
            return True
        extra_types = ann.get("card_types") or ()
        if any(str(t).casefold() == "creature" for t in extra_types):
            return True
    return False


def _is_forest_on_battlefield(host: Any, card: CardInstance | Any) -> bool:
    if card is None or _card_zone(card) != "battlefield":
        return False
    _card_types, subtypes, _supertypes = _card_type_parts(host, card)
    if "forest" in subtypes:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("is_forest", False)):
            return True
        extra_subtypes = ann.get("subtypes") or ()
        if any(str(s).casefold() == "forest" for s in extra_subtypes):
            return True
    return False


def _permanent_has_target_protection(card: CardInstance | Any, spell_controller: str) -> bool:
    if card is None:
        return False
    kws = getattr(card, "keywords", None) or ()
    kw_set = {str(k).casefold() for k in kws}
    if "shroud" in kw_set:
        return True
    controller = _card_controller(card)
    if "hexproof" in kw_set and controller != spell_controller:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("shroud", False)):
            return True
        if bool(ann.get("hexproof", False)) and controller != spell_controller:
            return True
        ann_kws = {str(k).casefold() for k in (ann.get("keywords") or ())}
        if "shroud" in ann_kws:
            return True
        if "hexproof" in ann_kws and controller != spell_controller:
            return True
    return False


def _is_player_in_game(state: Any, seat: str) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    return pstate is not None and bool(getattr(pstate, "in_game", True))


def player_cant_gain_life(pstate: Any) -> bool:
    """Return True if an effect forbids ``pstate`` from gaining life (CR 119.7, 119.8)."""
    if pstate is None:
        return True
    if bool(getattr(pstate, "cant_gain_life", False)):
        return True
    if bool(getattr(pstate, "life_total_cant_change", False)):
        return True
    ann = getattr(pstate, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("cant_gain_life", False)):
            return True
        if bool(ann.get("life_total_cant_change", False)):
            return True
        if bool(ann.get("torment_active", False)):
            return True
    return False


def player_life_gain_replaced(pstate: Any) -> bool:
    """Return True if an effect replaces life gain for ``pstate`` (e.g. Sulfuric Vortex)."""
    if pstate is None:
        return False
    ann = getattr(pstate, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("life_gain_replaced_with_nothing", False)):
            return True
        if ann.get("life_gain_replacement") is not None:
            return True
    return False


def controls_forest(host_or_state: Any, controller: str) -> bool:
    """Return True iff ``controller`` controls a permanent with the Forest subtype."""
    state = _resolve_state(host_or_state)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if _card_controller(card) == controller and _is_forest_on_battlefield(host_or_state, card):
            return True
    return False


def legal_invigorate_alt_cost_opponents(host_or_state: Any, controller: str) -> tuple[str, ...]:
    """Return in-game opponents who may gain 3 life to pay Invigorate's alternative cost.

    Opponents prohibited from gaining life are excluded (ruling 2020-08-07).
    Opponents whose life gain is merely replaced (e.g. Sulfuric Vortex) remain legal.
    """
    state = _resolve_state(host_or_state)
    players = getattr(state, "players", None) or {}
    seats: list[str] = []
    for seat in sorted(players):
        if seat == controller:
            continue
        pstate = players[seat]
        if not bool(getattr(pstate, "in_game", True)):
            continue
        if player_cant_gain_life(pstate):
            continue
        seats.append(str(seat))
    return tuple(seats)


def legal_invigorate_creature_targets(host_or_state: Any, controller: str) -> tuple[str, ...]:
    """Return legal creature target refs on the battlefield for Invigorate."""
    state = _resolve_state(host_or_state)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for ref in sorted(cards):
        card = cards[ref]
        if not _is_creature_on_battlefield(host_or_state, card):
            continue
        if _permanent_has_target_protection(card, controller):
            continue
        refs.append(str(getattr(card, "ref", ref) or ref))
    return tuple(refs)


def compute_invigorate_total_cost(
    *,
    use_alternative_cost: bool,
    cost_increases: int = 0,
    cost_reductions: int = 0,
) -> dict[str, Any]:
    """Compute Invigorate's total cost while preserving mana value 3 (CR 202.3, 601.2f)."""
    if cost_increases < 0 or cost_reductions < 0:
        raise SemanticNodeError("Cost increases and reductions must be non-negative integers")
    base_generic = 0 if use_alternative_cost else 2
    base_green = 0 if use_alternative_cost else 1
    generic_after_modifiers = max(0, base_generic + int(cost_increases) - int(cost_reductions))
    return {
        "base_cost": "alt:opponent_gain_3_life" if use_alternative_cost else INVIGORATE_BASE_MANA_COST,
        "use_alternative_cost": bool(use_alternative_cost),
        "generic_mana": generic_after_modifiers,
        "green_mana": base_green,
        "opponent_life_gain": INVIGORATE_ALT_COST_LIFE_GAIN if use_alternative_cost else 0,
        "cost_increases": int(cost_increases),
        "cost_reductions": int(cost_reductions),
        "mana_value": INVIGORATE_MANA_VALUE,
    }


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class InvigorateAltCostIntent:
    """Pay Invigorate's cost (normal {2}{G} or alternative opponent +3 life)."""

    controller: str
    source_ref: str
    use_alternative_cost: bool
    opponent_seat: str = ""
    life_gain: int = INVIGORATE_ALT_COST_LIFE_GAIN
    cost_increases: int = 0
    cost_reductions: int = 0
    capability: str = INVIGORATE_ALT_COST_CAPABILITY

    def __post_init__(self) -> None:
        non_empty_str(self.controller, "controller")
        non_empty_str(self.source_ref, "source_ref")
        if int(self.life_gain) <= 0:
            raise SemanticNodeError(f"life_gain must be positive, got {self.life_gain!r}")


@dataclass(frozen=True, slots=True)
class InvigoratePumpIntent:
    """Resolve Invigorate's +4/+4 until end of turn effect with target revalidation."""

    controller: str
    source_ref: str
    target_ref: str
    power_mod: int = INVIGORATE_POWER_MOD
    toughness_mod: int = INVIGORATE_TOUGHNESS_MOD
    capability: str = INVIGORATE_PUMP_CAPABILITY

    def __post_init__(self) -> None:
        non_empty_str(self.controller, "controller")
        non_empty_str(self.source_ref, "source_ref")
        non_empty_str(self.target_ref, "target_ref")


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------


def execute_invigorate_alt_cost_intent(sink: Any, intent: InvigorateAltCostIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    total_cost = compute_invigorate_total_cost(
        use_alternative_cost=intent.use_alternative_cost,
        cost_increases=intent.cost_increases,
        cost_reductions=intent.cost_reductions,
    )
    if not intent.use_alternative_cost:
        result = {
            "kind": "alt_cost",
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "use_alternative_cost": False,
            "paid": True,
            "opponent_seat": "",
            "life_before": None,
            "life_after": None,
            "life_gained": 0,
            "life_gain_replaced": False,
            "total_cost": total_cost,
            "mana_value": INVIGORATE_MANA_VALUE,
            "capability": intent.capability,
        }
        _ensure_stats_list(state, INVIGORATE_STATS_KEY).append(dict(result))
        _log_event(sink, intent.controller, INVIGORATE_ALT_COST_EVENT, "Invigorate cast with mana cost", result)
        return result

    if not controls_forest(sink, intent.controller):
        raise SemanticNodeError(
            f"{INVIGORATE_NAME} alternative cost requires controlling a Forest"
        )
    opponent_seat = str(intent.opponent_seat or "")
    if not opponent_seat or opponent_seat == intent.controller:
        raise SemanticNodeError(
            f"{INVIGORATE_NAME} alternative cost requires choosing an opponent"
        )
    if not _is_player_in_game(state, opponent_seat):
        raise SemanticNodeError(
            f"{INVIGORATE_NAME} alternative cost opponent {opponent_seat!r} is not in game"
        )
    pstate = state.players[opponent_seat]
    if player_cant_gain_life(pstate):
        raise SemanticNodeError(
            f"{INVIGORATE_NAME} alternative cost cannot be paid: opponent {opponent_seat!r} can't gain life"
        )

    life_before = int(getattr(pstate, "life", 0))
    replaced = player_life_gain_replaced(pstate)
    if replaced:
        life_gained = 0
        life_after = life_before
    else:
        life_gained = int(intent.life_gain)
        life_after = life_before + life_gained
        pstate.life = life_after

    result = {
        "kind": "alt_cost",
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "use_alternative_cost": True,
        "paid": True,
        "opponent_seat": opponent_seat,
        "life_before": life_before,
        "life_after": life_after,
        "life_gained": life_gained,
        "life_gain_replaced": replaced,
        "total_cost": total_cost,
        "mana_value": INVIGORATE_MANA_VALUE,
        "capability": intent.capability,
    }
    _ensure_stats_list(state, INVIGORATE_STATS_KEY).append(dict(result))
    _log_event(sink, intent.controller, INVIGORATE_ALT_COST_EVENT, "Invigorate alternative cost paid", result)
    return result


def execute_invigorate_pump_intent(sink: Any, intent: InvigoratePumpIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    creature = _card_by_ref(state, intent.target_ref)
    if creature is None or not _is_creature_on_battlefield(sink, creature):
        result = {
            "kind": "pump",
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "resolved": False,
            "fizzled": True,
            "reason": "illegal_creature_target",
            "power_mod": 0,
            "toughness_mod": 0,
            "capability": intent.capability,
        }
        _ensure_stats_list(state, INVIGORATE_STATS_KEY).append(dict(result))
        _log_event(sink, intent.controller, INVIGORATE_PUMP_EVENT, "Invigorate fizzled", result)
        return result

    if _permanent_has_target_protection(creature, intent.controller):
        result = {
            "kind": "pump",
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "resolved": False,
            "fizzled": True,
            "reason": "protected_creature_target",
            "power_mod": 0,
            "toughness_mod": 0,
            "capability": intent.capability,
        }
        _ensure_stats_list(state, INVIGORATE_STATS_KEY).append(dict(result))
        _log_event(sink, intent.controller, INVIGORATE_PUMP_EVENT, "Invigorate fizzled", result)
        return result

    ann = getattr(creature, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        creature.annotations = ann
    modifiers = ann.get("eot_stat_modifiers")
    if not isinstance(modifiers, list):
        modifiers = list(modifiers) if modifiers else []
        ann["eot_stat_modifiers"] = modifiers
    modifiers.append(
        {
            "source_ref": intent.source_ref,
            "source_name": INVIGORATE_NAME,
            "power": int(intent.power_mod),
            "toughness": int(intent.toughness_mod),
            "duration": "until_end_of_turn",
        }
    )
    ann["power_bonus"] = int(ann.get("power_bonus", 0)) + int(intent.power_mod)
    ann["toughness_bonus"] = int(ann.get("toughness_bonus", 0)) + int(intent.toughness_mod)

    result = {
        "kind": "pump",
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "resolved": True,
        "fizzled": False,
        "reason": "",
        "power_mod": int(intent.power_mod),
        "toughness_mod": int(intent.toughness_mod),
        "duration": "until_end_of_turn",
        "capability": intent.capability,
    }
    _ensure_stats_list(state, INVIGORATE_STATS_KEY).append(dict(result))
    _log_event(sink, intent.controller, INVIGORATE_PUMP_EVENT, "Invigorate resolved", result)
    return result


# ---------------------------------------------------------------------------
# Dispatcher & Stack-Effect Binder
# ---------------------------------------------------------------------------

INVIGORATE_INTENT_TYPES: tuple[type[Any], ...] = (
    InvigorateAltCostIntent,
    InvigoratePumpIntent,
)


def execute_invigorate_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, InvigorateAltCostIntent):
        return execute_invigorate_alt_cost_intent(sink, intent)
    if isinstance(intent, InvigoratePumpIntent):
        return execute_invigorate_pump_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported invigorate intent: {type(intent).__name__}")


def bind_invigorate_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> tuple[Any, ...] | None:
    op = str(raw_effect.get("op") or "")
    if op not in INVIGORATE_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    ctx = getattr(item, "context", None) or {}
    if op == INVIGORATE_ALT_COST_OP:
        use_alt = bool(
            raw_effect.get(
                "use_alternative_cost",
                ctx.get("use_alternative_cost", False) if isinstance(ctx, Mapping) else False,
            )
        )
        opponent_seat = str(
            raw_effect.get("opponent_seat")
            or (ctx.get("opponent_seat") if isinstance(ctx, Mapping) else "")
            or ""
        )
        cost_increases = int(
            raw_effect.get(
                "cost_increases",
                ctx.get("cost_increases", 0) if isinstance(ctx, Mapping) else 0,
            )
        )
        cost_reductions = int(
            raw_effect.get(
                "cost_reductions",
                ctx.get("cost_reductions", 0) if isinstance(ctx, Mapping) else 0,
            )
        )
        return (
            InvigorateAltCostIntent(
                controller=controller,
                source_ref=source_ref,
                use_alternative_cost=use_alt,
                opponent_seat=opponent_seat,
                life_gain=int(raw_effect.get("life_gain", INVIGORATE_ALT_COST_LIFE_GAIN)),
                cost_increases=cost_increases,
                cost_reductions=cost_reductions,
            ),
        )
    if op == INVIGORATE_PUMP_OP:
        targets = getattr(item, "targets", None) or ()
        target_ref = str(
            raw_effect.get("target_ref")
            or (ctx.get("target_ref") if isinstance(ctx, Mapping) else "")
            or (targets[0] if targets else "")
            or ""
        )
        if not target_ref:
            return ()
        return (
            InvigoratePumpIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                power_mod=int(raw_effect.get("power", INVIGORATE_POWER_MOD)),
                toughness_mod=int(raw_effect.get("toughness", INVIGORATE_TOUGHNESS_MOD)),
            ),
        )
    return None
