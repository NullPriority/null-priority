"""Runtime semantics for block-pair burn triggers and fixed-mana Escalate modes.

Covers:
1. Assembled Alphas (``151a681d-a350-4d1d-86cd-b80d58602810``) —
   "Whenever this creature blocks or becomes blocked by a creature, this creature
   deals 3 damage to that creature and 3 damage to that creature's controller."
2. Blessed Alliance (``48b67778-6616-4563-8456-62f302649768``) —
   "Escalate {2} / Choose one or more —
    • Target player gains 4 life.
    • Untap up to two target creatures.
    • Target opponent sacrifices an attacking creature of their choice."
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..escalate_mana_model import EscalateManaModeSpec
from ..escalate_tap_model import ESCALATE_MODE_IDS
from ..rules.p2_common import non_empty_str
from ..util import mana_cost_to_vector
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)
from .semantic_runtime_helpers_01 import (
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)

# ---------------------------------------------------------------------------
# Assembled Alphas constants
# ---------------------------------------------------------------------------

ASSEMBLED_ALPHAS_NAME = "Assembled Alphas"
ASSEMBLED_ALPHAS_ORACLE_ID = "151a681d-a350-4d1d-86cd-b80d58602810"
ASSEMBLED_ALPHAS_TEMPLATE_ID = "block-burn-creature-and-controller-v1"
ASSEMBLED_ALPHAS_OP = "block_burn_creature_and_controller"
ASSEMBLED_ALPHAS_CAPABILITY = "trigger.block_pair.damage_creature_and_controller"
ASSEMBLED_ALPHAS_EVENT = "combat.block_burn.resolved"
ASSEMBLED_ALPHAS_STATS_KEY = "block_burn_records"
ASSEMBLED_ALPHAS_DAMAGE = 3
VALID_BLOCK_ROLES: frozenset[str] = frozenset({"blocks", "becomes_blocked"})

# ---------------------------------------------------------------------------
# Blessed Alliance constants (CR 702.120 Escalate)
# ---------------------------------------------------------------------------

BLESSED_ALLIANCE_NAME = "Blessed Alliance"
BLESSED_ALLIANCE_ORACLE_ID = "48b67778-6616-4563-8456-62f302649768"
BLESSED_ALLIANCE_TEMPLATE_ID = "escalate-blessed-alliance-v1"
BLESSED_ALLIANCE_OP = "escalate_blessed_alliance_resolve"
BLESSED_ALLIANCE_SACRIFICE_OP = "escalate_blessed_alliance_sacrifice"
BLESSED_ALLIANCE_HANDLER_ID = "choice.escalate_blessed_alliance.modes.v1"
BLESSED_ALLIANCE_SACRIFICE_HANDLER_ID = "choice.escalate_blessed_alliance.sacrifice.v1"
BLESSED_ALLIANCE_CAPABILITY = "spell.escalate.life_untap_or_sacrifice_attacker"
BLESSED_ALLIANCE_EVENT = "spell.escalate_blessed_alliance.resolved"
BLESSED_ALLIANCE_STATS_KEY = "escalate_blessed_alliance_records"

BLESSED_ALLIANCE_BASE_MANA_COST = "{1}{W}"
BLESSED_ALLIANCE_ESCALATE_COST = "{2}"
BLESSED_ALLIANCE_BASE_MANA_VALUE = 2
BLESSED_ALLIANCE_LIFE_GAIN = 4
BLESSED_ALLIANCE_MAX_UNTAP_TARGETS = 2

BLESSED_ALLIANCE_MODE_GAIN_LIFE = "gain_life"
BLESSED_ALLIANCE_MODE_UNTAP_CREATURES = "untap_creatures"
BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER = "sacrifice_attacker"
BLESSED_ALLIANCE_MODES: tuple[str, ...] = (
    BLESSED_ALLIANCE_MODE_GAIN_LIFE,
    BLESSED_ALLIANCE_MODE_UNTAP_CREATURES,
    BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER,
)

_BASE_VECTOR, _ = mana_cost_to_vector(BLESSED_ALLIANCE_BASE_MANA_COST)
_ESCALATE_VECTOR, _ = mana_cost_to_vector(BLESSED_ALLIANCE_ESCALATE_COST)
_MODE_TO_ESCALATE_ID: dict[str, str] = dict(zip(BLESSED_ALLIANCE_MODES, ESCALATE_MODE_IDS))
BLESSED_ALLIANCE_ESCALATE_SPEC = EscalateManaModeSpec(
    mode_ids=ESCALATE_MODE_IDS,
    mana=_ESCALATE_VECTOR,
)

BLOCK_BURN_AND_ESCALATE_OPS: frozenset[str] = frozenset(
    {
        ASSEMBLED_ALPHAS_OP,
        BLESSED_ALLIANCE_OP,
        BLESSED_ALLIANCE_SACRIFICE_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared local helpers
# ---------------------------------------------------------------------------


def _is_creature_on_battlefield(host: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    type_line = _card_type_line(host, card)
    if not type_line:
        return False
    _supertypes, card_types, _subtypes = type_parts(type_line)
    return "creature" in card_types


def _is_attacking(card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "attacking", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("attacking", False)) or bool(ann.get("in_combat_attacking", False)):
            return True
    return False


def _is_tapped(card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "tapped", False)):
        return True
    ann = getattr(card, "annotations", None)
    return isinstance(ann, Mapping) and bool(ann.get("tapped", False))


def _set_untapped(card: Any) -> None:
    if hasattr(card, "tapped"):
        card.tapped = False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        ann["tapped"] = False


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _move_to_graveyard(sink: Any, state: Any, card: Any) -> None:
    owner = str(getattr(card, "owner", "") or _card_controller(card))
    _remove_from_all_zones(state, card)
    card.zone = "graveyard"
    card.controller = owner
    if hasattr(card, "attacking"):
        card.attacking = False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        ann.pop("attacking", None)
        ann.pop("in_combat_attacking", None)
    pstate = (getattr(state, "players", None) or {}).get(owner)
    if pstate is not None:
        gy = getattr(pstate, "graveyard", None)
        if isinstance(gy, list) and card.ref not in gy:
            gy.append(card.ref)


def _is_player_in_game(state: Any, seat: str) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    return pstate is not None and bool(getattr(pstate, "in_game", True))


def attacking_creatures_controlled_by(host: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of attacking creatures on the battlefield controlled by ``seat``."""
    state = _resolve_state(host)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for ref, card in sorted(cards.items()):
        if _card_controller(card) != seat:
            continue
        if _is_creature_on_battlefield(host, card) and _is_attacking(card):
            refs.append(str(ref))
    return tuple(refs)


# ---------------------------------------------------------------------------
# Assembled Alphas (block / becomes-blocked burn trigger)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BlockBurnIntent:
    """One trigger instance of Assembled Alphas blocking or being blocked by a creature."""

    controller: str
    source_ref: str
    counterpart_ref: str
    counterpart_controller: str
    damage: int = ASSEMBLED_ALPHAS_DAMAGE
    block_role: str = "blocks"
    damage_prevented: bool = False
    capability: str = ASSEMBLED_ALPHAS_CAPABILITY

    def __post_init__(self) -> None:
        non_empty_str(self.controller, "controller")
        non_empty_str(self.source_ref, "source_ref")
        non_empty_str(self.counterpart_ref, "counterpart_ref")
        non_empty_str(self.counterpart_controller, "counterpart_controller")
        if self.block_role not in VALID_BLOCK_ROLES:
            raise SemanticNodeError(f"Invalid block_role for {ASSEMBLED_ALPHAS_NAME}: {self.block_role!r}")
        if type(self.damage) is not int or self.damage < 0:
            raise SemanticNodeError(f"damage must be a non-negative integer, got {self.damage!r}")


def remains_blocked_after_blocker_destruction(*, had_blockers: bool, blockers_remaining: int) -> bool:
    """Ruling 2 (2016-07-13): Destroying all blockers before combat damage keeps the attacker blocked."""
    del blockers_remaining
    return bool(had_blockers)


def build_block_burn_intents(
    *,
    controller: str,
    source_ref: str,
    block_pairs: Sequence[Mapping[str, Any]],
    block_role: str,
    damage: int = ASSEMBLED_ALPHAS_DAMAGE,
) -> tuple[BlockBurnIntent, ...]:
    """Create one ``BlockBurnIntent`` per distinct counterpart creature (Ruling 2)."""
    if block_role not in VALID_BLOCK_ROLES:
        raise SemanticNodeError(f"Invalid block_role: {block_role!r}")
    seen_counterparts: set[str] = set()
    intents: list[BlockBurnIntent] = []
    for pair in block_pairs:
        cref = str(pair.get("counterpart_ref") or pair.get("creature_ref") or "").strip()
        cctrl = str(pair.get("counterpart_controller") or pair.get("controller") or "").strip()
        if not cref or not cctrl or cref in seen_counterparts:
            continue
        seen_counterparts.add(cref)
        intents.append(
            BlockBurnIntent(
                controller=controller,
                source_ref=source_ref,
                counterpart_ref=cref,
                counterpart_controller=cctrl,
                damage=damage,
                block_role=block_role,
                damage_prevented=bool(pair.get("damage_prevented", False)),
            )
        )
    return tuple(intents)


def _execute_block_burn(sink: Any, intent: BlockBurnIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    creature = _card_by_ref(sink, intent.counterpart_ref)
    creature_damage_dealt = 0
    creature_reason = "creature_left_battlefield"

    if creature is not None and _is_creature_on_battlefield(sink, creature):
        if intent.damage_prevented:
            creature_reason = "creature_damage_prevented"
        else:
            creature.marked_damage = int(getattr(creature, "marked_damage", 0) or 0) + intent.damage
            creature_damage_dealt = intent.damage
            creature_reason = "damaged_creature"

    # Ruling 1 (2016-07-13): Deals 3 damage to the creature's controller even if the
    # creature isn't dealt damage (left the battlefield or damage was prevented).
    controller_damage_dealt = 0
    players = getattr(state, "players", None) or {}
    cplayer = players.get(intent.counterpart_controller)
    if cplayer is not None and bool(getattr(cplayer, "in_game", True)):
        cplayer.life = int(getattr(cplayer, "life", 40)) - intent.damage
        controller_damage_dealt = intent.damage

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "counterpart_ref": intent.counterpart_ref,
        "counterpart_controller": intent.counterpart_controller,
        "block_role": intent.block_role,
        "creature_damage_dealt": creature_damage_dealt,
        "controller_damage_dealt": controller_damage_dealt,
        "creature_reason": creature_reason,
        "damage_prevented": bool(intent.damage_prevented),
    }
    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, ASSEMBLED_ALPHAS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        ASSEMBLED_ALPHAS_EVENT,
        f"{ASSEMBLED_ALPHAS_NAME}: {creature_reason} (creature={creature_damage_dealt}, controller={controller_damage_dealt})",
        details,
    )
    return intent.controller, details


# ---------------------------------------------------------------------------
# Blessed Alliance (CR 702.120 Escalate modal instant)
# ---------------------------------------------------------------------------


def validate_blessed_alliance_modes(modes: Sequence[str]) -> tuple[str, ...]:
    """Validate Escalate mode selection (1-3 distinct modes, chosen all at once)."""
    if isinstance(modes, (str, bytes)):
        raise SemanticNodeError("modes must be a sequence of mode IDs, not a bare string")
    selected = tuple(str(m).strip() for m in modes if str(m).strip())
    if not selected:
        raise SemanticNodeError("Blessed Alliance requires at least one mode")
    if len(set(selected)) != len(selected):
        raise SemanticNodeError("You can't choose any one mode multiple times (Escalate ruling)")
    invalid = [m for m in selected if m not in BLESSED_ALLIANCE_MODES]
    if invalid:
        raise SemanticNodeError(f"Unknown Blessed Alliance mode(s): {invalid!r}")
    return selected


def blessed_alliance_mana_value() -> int:
    """Ruling (2016-07-13): Additional costs don't affect a spell's mana value."""
    return BLESSED_ALLIANCE_BASE_MANA_VALUE


def blessed_alliance_total_cost(
    modes: Sequence[str],
    *,
    generic_reduction: int = 0,
    without_paying_mana_cost: bool = False,
) -> dict[str, int]:
    """Compute total mana cost for Blessed Alliance under CR 702.120 Escalate.

    Handles:
    - Base cost ``{1}{W}`` plus ``{2}`` for each mode chosen beyond the first.
    - ``without_paying_mana_cost=True``: omits base cost, still charges Escalate cost!
    - ``generic_reduction``: reduces total generic mana cost (including Escalate).
    """
    selected = validate_blessed_alliance_modes(modes)
    total: dict[str, int] = {}
    if not without_paying_mana_cost:
        for sym, amt in _BASE_VECTOR.items():
            if amt:
                total[sym] = total.get(sym, 0) + int(amt)
    ordered_ids = tuple(
        _MODE_TO_ESCALATE_ID[m] for m in BLESSED_ALLIANCE_MODES if m in selected
    )
    extra = BLESSED_ALLIANCE_ESCALATE_SPEC.additional_mana(ordered_ids)
    for sym, amt in extra.items():
        if amt:
            total[sym] = total.get(sym, 0) + int(amt)
    reduction = max(0, int(generic_reduction))
    if reduction and total.get("generic", 0):
        total["generic"] = max(0, total["generic"] - reduction)
        if total["generic"] == 0:
            total.pop("generic", None)
    return {k: v for k, v in total.items() if v}


@dataclass(frozen=True, slots=True)
class BlessedAllianceIntent:
    """Bound resolution intent for Blessed Alliance."""

    controller: str
    source_ref: str
    modes: tuple[str, ...]
    target_player: str = ""
    untap_target_refs: tuple[str, ...] = ()
    target_opponent: str = ""
    sacrifice_ref: str = ""
    capability: str = BLESSED_ALLIANCE_CAPABILITY

    def __post_init__(self) -> None:
        non_empty_str(self.controller, "controller")
        non_empty_str(self.source_ref, "source_ref")
        validated = validate_blessed_alliance_modes(self.modes)
        object.__setattr__(self, "modes", validated)
        untap = tuple(str(r).strip() for r in self.untap_target_refs if str(r).strip())
        if len(untap) > BLESSED_ALLIANCE_MAX_UNTAP_TARGETS:
            raise SemanticNodeError(
                f"Blessed Alliance untap mode allows at most {BLESSED_ALLIANCE_MAX_UNTAP_TARGETS} targets"
            )
        if len(set(untap)) != len(untap):
            raise SemanticNodeError("Untap target creatures must be distinct")
        object.__setattr__(self, "untap_target_refs", untap)
        if BLESSED_ALLIANCE_MODE_GAIN_LIFE in validated and not self.target_player.strip():
            raise SemanticNodeError("Mode 'gain_life' requires a target_player")
        if BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER in validated:
            opp = self.target_opponent.strip()
            if not opp:
                raise SemanticNodeError("Mode 'sacrifice_attacker' requires a target_opponent")
            if opp == self.controller:
                raise SemanticNodeError("Mode 'sacrifice_attacker' must target an opponent")


def _execute_blessed_alliance(
    sink: Any,
    intent: BlessedAllianceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}

    # Revalidate every announced target across all chosen modes (CR 608.2b / Ruling 1).
    announced_target_count = 0
    legal_player_target = False
    legal_untap_refs: list[str] = []
    legal_opponent_target = False

    if BLESSED_ALLIANCE_MODE_GAIN_LIFE in intent.modes:
        announced_target_count += 1
        legal_player_target = _is_player_in_game(state, intent.target_player)

    if BLESSED_ALLIANCE_MODE_UNTAP_CREATURES in intent.modes:
        announced_target_count += len(intent.untap_target_refs)
        for ref in intent.untap_target_refs:
            card = _card_by_ref(sink, ref)
            if card is not None and _is_creature_on_battlefield(sink, card):
                legal_untap_refs.append(ref)

    if BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER in intent.modes:
        announced_target_count += 1
        legal_opponent_target = (
            intent.target_opponent != intent.controller
            and _is_player_in_game(state, intent.target_opponent)
        )

    total_legal = (
        (1 if legal_player_target else 0)
        + len(legal_untap_refs)
        + (1 if legal_opponent_target else 0)
    )
    if announced_target_count > 0 and total_legal == 0:
        details = {
            "source_ref": intent.source_ref,
            "modes": list(intent.modes),
            "fizzled": True,
            "reason": "all_targets_illegal",
            "life_gained": 0,
            "untapped_refs": [],
            "sacrificed_ref": "",
        }
        pstate = players.get(intent.controller)
        if pstate is not None:
            _ensure_stats_list(pstate, BLESSED_ALLIANCE_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            BLESSED_ALLIANCE_EVENT,
            f"{BLESSED_ALLIANCE_NAME}: fizzled (all targets illegal)",
            details,
        )
        return intent.controller, details

    life_gained = 0
    untapped_refs: list[str] = []
    sacrificed_ref = ""
    sacrifice_reason = ""

    # Mode 1: Target player gains 4 life.
    if BLESSED_ALLIANCE_MODE_GAIN_LIFE in intent.modes and legal_player_target:
        tp = players[intent.target_player]
        tp.life = int(getattr(tp, "life", 40)) + BLESSED_ALLIANCE_LIFE_GAIN
        life_gained = BLESSED_ALLIANCE_LIFE_GAIN

    # Mode 2: Untap up to two target creatures.
    # Ruling (2016-07-13): Untapping an attacking creature does NOT remove it from combat.
    if BLESSED_ALLIANCE_MODE_UNTAP_CREATURES in intent.modes:
        for ref in legal_untap_refs:
            card = _card_by_ref(sink, ref)
            if card is not None and _is_tapped(card):
                _set_untapped(card)
                untapped_refs.append(ref)

    # Mode 3: Target opponent sacrifices an attacking creature of their choice.
    # Ruling (2016-07-13): The targeted opponent chooses which attacking creature to sacrifice.
    if BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER in intent.modes and legal_opponent_target:
        legal_attackers = attacking_creatures_controlled_by(sink, intent.target_opponent)
        if not legal_attackers:
            sacrifice_reason = "no_attacking_creatures"
        elif intent.sacrifice_ref and intent.sacrifice_ref in legal_attackers:
            victim = _card_by_ref(sink, intent.sacrifice_ref)
            if victim is not None:
                _move_to_graveyard(sink, state, victim)
                sacrificed_ref = intent.sacrifice_ref
                sacrifice_reason = "sacrificed_chosen_attacker"
        elif len(legal_attackers) == 1:
            chosen = legal_attackers[0]
            victim = _card_by_ref(sink, chosen)
            if victim is not None:
                _move_to_graveyard(sink, state, victim)
                sacrificed_ref = chosen
                sacrifice_reason = "sacrificed_only_attacker"
        else:
            raise SemanticNodeError(
                f"Target opponent {intent.target_opponent!r} must choose one of their attacking creatures: {legal_attackers!r}"
            )

    details = {
        "source_ref": intent.source_ref,
        "modes": list(intent.modes),
        "fizzled": False,
        "reason": "resolved",
        "target_player": intent.target_player,
        "life_gained": life_gained,
        "untap_target_refs": list(intent.untap_target_refs),
        "untapped_refs": untapped_refs,
        "target_opponent": intent.target_opponent,
        "sacrificed_ref": sacrificed_ref,
        "sacrifice_reason": sacrifice_reason,
    }
    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BLESSED_ALLIANCE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BLESSED_ALLIANCE_EVENT,
        f"{BLESSED_ALLIANCE_NAME}: resolved modes={list(intent.modes)}",
        details,
    )
    return intent.controller, details


def execute_block_burn_or_escalate_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BlockBurnIntent):
        return _execute_block_burn(sink, intent)
    if isinstance(intent, BlessedAllianceIntent):
        return _execute_blessed_alliance(sink, intent)
    raise TypeError(f"Unsupported block_burn_and_escalate intent: {type(intent).__name__}")


def bind_block_burn_or_escalate_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in BLOCK_BURN_AND_ESCALATE_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        for key in (
            "counterpart_ref",
            "counterpart_controller",
            "block_role",
            "damage_prevented",
            "modes",
            "target_player",
            "untap_target_refs",
            "target_opponent",
            "sacrifice_ref",
        ):
            if key not in bound and key in item_ctx:
                bound[key] = item_ctx[key]
    return bound


__all__ = [
    "ASSEMBLED_ALPHAS_CAPABILITY",
    "ASSEMBLED_ALPHAS_DAMAGE",
    "ASSEMBLED_ALPHAS_EVENT",
    "ASSEMBLED_ALPHAS_NAME",
    "ASSEMBLED_ALPHAS_OP",
    "ASSEMBLED_ALPHAS_ORACLE_ID",
    "ASSEMBLED_ALPHAS_STATS_KEY",
    "ASSEMBLED_ALPHAS_TEMPLATE_ID",
    "BLESSED_ALLIANCE_BASE_MANA_COST",
    "BLESSED_ALLIANCE_BASE_MANA_VALUE",
    "BLESSED_ALLIANCE_CAPABILITY",
    "BLESSED_ALLIANCE_ESCALATE_COST",
    "BLESSED_ALLIANCE_ESCALATE_SPEC",
    "BLESSED_ALLIANCE_EVENT",
    "BLESSED_ALLIANCE_HANDLER_ID",
    "BLESSED_ALLIANCE_LIFE_GAIN",
    "BLESSED_ALLIANCE_MAX_UNTAP_TARGETS",
    "BLESSED_ALLIANCE_MODES",
    "BLESSED_ALLIANCE_MODE_GAIN_LIFE",
    "BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER",
    "BLESSED_ALLIANCE_MODE_UNTAP_CREATURES",
    "BLESSED_ALLIANCE_NAME",
    "BLESSED_ALLIANCE_OP",
    "BLESSED_ALLIANCE_ORACLE_ID",
    "BLESSED_ALLIANCE_SACRIFICE_HANDLER_ID",
    "BLESSED_ALLIANCE_SACRIFICE_OP",
    "BLESSED_ALLIANCE_STATS_KEY",
    "BLESSED_ALLIANCE_TEMPLATE_ID",
    "BLOCK_BURN_AND_ESCALATE_OPS",
    "BlessedAllianceIntent",
    "BlockBurnIntent",
    "attacking_creatures_controlled_by",
    "bind_block_burn_or_escalate_effect",
    "blessed_alliance_mana_value",
    "blessed_alliance_total_cost",
    "build_block_burn_intents",
    "execute_block_burn_or_escalate_intent",
    "remains_blocked_after_blocker_destruction",
    "validate_blessed_alliance_modes",
]
