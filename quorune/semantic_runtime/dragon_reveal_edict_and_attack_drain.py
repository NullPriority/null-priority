"""Semantic runtime handlers for dragon-reveal edict spells
(Foul-Tongue Invocation) and attacking-creature drain spells
(Foul-Tongue Shriek).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from .op_guarded_effect_binder import make_op_guarded_host_effect_binder

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_is_in_game_player_22edccac as _is_player_in_game,
    shared_resolve_state_87928090 as _resolve_state,
)
from .zone_move_intent import remove_from_all_player_zones as _remove_from_all_zones
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)
from .semantic_runtime_helpers_03 import (
    shared_log_event_1bf4bccd as _log_event,
)
from .semantic_runtime_helpers_03 import shared_bind_controller_source_fields as _bind_source_fields
from .card_type_queries import card_type_parts_resolved as shared_card_type_parts_resolved
from .zone_move_intent import ZoneMoveRequest, dispatch_zone_move
from ..object_query import is_battlefield_creature

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FOUL_TONGUE_INVOCATION_NAME = "Foul-Tongue Invocation"
FOUL_TONGUE_INVOCATION_ORACLE_ID = "fbf27d1b-2b2a-49f3-abcd-20a6c79c44ee"
FOUL_TONGUE_INVOCATION_TEMPLATE_ID = "foul-tongue-invocation-dragon-reveal-edict-v1"
FOUL_TONGUE_INVOCATION_OP = "foul_tongue_invocation_dragon_reveal_edict"
FOUL_TONGUE_INVOCATION_HANDLER_ID = "choice.dragon_reveal_edict.foul_tongue_invocation.v1"
FOUL_TONGUE_INVOCATION_CAPABILITY = "spell.edict.dragon_reveal_or_control_gain_life"
FOUL_TONGUE_INVOCATION_EVENT = "dragon_reveal_edict.foul_tongue_invocation.resolved"
FOUL_TONGUE_INVOCATION_STATS_KEY = "foul_tongue_invocation_records"

FOUL_TONGUE_SHRIEK_NAME = "Foul-Tongue Shriek"
FOUL_TONGUE_SHRIEK_ORACLE_ID = "a4dc1fea-427c-424c-99c8-af2e6d3ad2a9"
FOUL_TONGUE_SHRIEK_TEMPLATE_ID = "foul-tongue-shriek-attacking-drain-v1"
FOUL_TONGUE_SHRIEK_OP = "foul_tongue_shriek_attacking_drain"
FOUL_TONGUE_SHRIEK_HANDLER_ID = "choice.attack_drain.foul_tongue_shriek.v1"
FOUL_TONGUE_SHRIEK_CAPABILITY = "spell.drain.attacking_creatures_you_control"
FOUL_TONGUE_SHRIEK_EVENT = "attack_drain.foul_tongue_shriek.resolved"
FOUL_TONGUE_SHRIEK_STATS_KEY = "foul_tongue_shriek_records"

DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_OPS: frozenset[str] = frozenset(
    {
        FOUL_TONGUE_INVOCATION_OP,
        FOUL_TONGUE_SHRIEK_OP,
    }
)

# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FoulTongueInvocationIntent:
    """Intent for Foul-Tongue Invocation: target player sacrifices a creature
    of their choice; if controller revealed a Dragon card as an additional cost
    or (when not a copy) controlled a Dragon as they finished casting the spell,
    controller gains 4 life.
    """

    controller: str
    source_ref: str
    target_player: str
    sacrifice_ref: str = ""
    revealed_dragon: bool = False
    revealed_dragon_ref: str = ""
    controlled_dragon_on_cast: bool = False
    is_copy: bool = False


@dataclass(frozen=True)
class FoulTongueShriekIntent:
    """Intent for Foul-Tongue Shriek: target opponent loses 1 life for each
    attacking creature controller controls, and controller gains that much life.
    """

    controller: str
    source_ref: str
    target_opponent: str


DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_INTENT_TYPES: tuple[type[Any], ...] = (
    FoulTongueInvocationIntent,
    FoulTongueShriekIntent,
)

# ---------------------------------------------------------------------------
# Shared classification & state helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[tuple[str, Any]]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return [(str(k), v) for k, v in sorted(cards.items())]
    if isinstance(cards, (list, tuple)):
        return [(str(getattr(c, "ref", i)), c) for i, c in enumerate(cards)]
    return []


def _card_type_parts(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    return shared_card_type_parts_resolved(host_or_query, card, steps=("type_line_fn",), type_parts_fn=type_parts, type_line_fn=_card_type_line, normalize="none")


def legal_players_in_game(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted seat ids of all players currently in the game."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", None) or {}
    return tuple(sorted(str(seat) for seat in players if _is_player_in_game(state, str(seat))))


def legal_opponents_of(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted seat ids of all opponents currently in the game."""
    return tuple(p for p in legal_players_in_game(host_or_query) if p != seat)


def is_dragon_card(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has the Dragon subtype (case-insensitive)."""
    if card is None:
        return False
    _types, subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "dragon" in subtypes


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is a creature permanent on the battlefield."""
    return is_battlefield_creature(host_or_query, card, type_parts_fn=_card_type_parts)


def is_dragon_on_battlefield(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is a Dragon permanent on the battlefield."""
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    return is_dragon_card(host_or_query, card)


def is_dragon_card_in_hand(host_or_query: Any, card: Any, seat: str) -> bool:
    """Return True if ``card`` is a Dragon card in ``seat``'s hand."""
    if card is None or str(getattr(card, "zone", "") or "") != "hand":
        return False
    owner = _card_owner(card)
    if owner != seat:
        return False
    return is_dragon_card(host_or_query, card)


def controls_dragon(host_or_query: Any, seat: str) -> bool:
    """Return True if ``seat`` currently controls at least one Dragon permanent."""
    for _ref, card in _iter_state_cards(host_or_query):
        if _card_controller(card) == seat and is_dragon_on_battlefield(host_or_query, card):
            return True
    return False


def legal_hand_dragon_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of Dragon cards in ``seat``'s hand."""
    refs: list[str] = []
    for ref, card in _iter_state_cards(host_or_query):
        if is_dragon_card_in_hand(host_or_query, card, seat):
            refs.append(str(getattr(card, "ref", ref) or ref))
    return tuple(sorted(set(refs)))


def legal_creature_refs_for_player(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of creature permanents on the battlefield controlled by ``seat``."""
    refs: list[str] = []
    for ref, card in _iter_state_cards(host_or_query):
        if _card_controller(card) == seat and is_creature_on_battlefield(host_or_query, card):
            refs.append(str(getattr(card, "ref", ref) or ref))
    return tuple(sorted(set(refs)))


def _is_attacking(state: Any, card: Any, ref: str) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "attacking", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("attacking", False)) or bool(ann.get("in_combat_attacking", False)):
            return True
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping) and ref in attackers:
            return True
        if isinstance(attackers, (set, frozenset, list, tuple)) and ref in attackers:
            return True
    return False


def attacking_creature_refs_for_player(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of attacking creatures on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    refs: list[str] = []
    for ref, card in _iter_state_cards(host_or_query):
        card_ref = str(getattr(card, "ref", ref) or ref)
        if _card_controller(card) != seat:
            continue
        if is_creature_on_battlefield(host_or_query, card) and _is_attacking(state, card, card_ref):
            refs.append(card_ref)
    return tuple(sorted(set(refs)))


def qualifies_for_dragon_bonus(
    *,
    revealed_dragon: bool,
    controlled_dragon_on_cast: bool,
    is_copy: bool,
) -> bool:
    """Apply Foul-Tongue Invocation's Dragon bonus rule.

    Rulings:
    - Revealing more than one Dragon or both revealing and controlling a Dragon
      still grants only a single 4-life bonus (boolean condition).
    - If copied on the stack (not cast), ``controlled_dragon_on_cast`` does NOT
      qualify the copy; only ``revealed_dragon`` from the original cast does.
    """
    return bool(revealed_dragon) or (bool(controlled_dragon_on_cast) and not bool(is_copy))


def _move_to_graveyard(sink: Any, card: Any) -> None:
    if card is None:
        return
    oid = str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")
    if not oid:
        return
    owner = _card_owner(card)
    outcome = dispatch_zone_move(
        sink,
        card,
        ZoneMoveRequest(oid, "graveyard", controller=owner or None),
    )
    if outcome.backend == "minimal_state":
        if hasattr(card, "attacking"):
            card.attacking = False
        ann = getattr(card, "annotations", None)
        if isinstance(ann, dict):
            ann.pop("attacking", None)
            ann.pop("in_combat_attacking", None)
        state = _resolve_state(sink)
        pstate = (getattr(state, "players", None) or {}).get(owner)
        if pstate is not None:
            gy = getattr(pstate, "graveyard", None)
            card_ref = str(getattr(card, "ref", "") or "")
            if isinstance(gy, list) and card_ref and card_ref not in gy:
                gy.append(card_ref)


def _change_life(state: Any, seat: str, delta: int) -> tuple[int, int]:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return (0, 0)
    before = int(getattr(pstate, "life", 0))
    after = before + int(delta)
    pstate.life = after
    return (before, after)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def _execute_foul_tongue_invocation(
    sink: Any,
    intent: FoulTongueInvocationIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{FOUL_TONGUE_INVOCATION_NAME}: missing game state")

    players = getattr(state, "players", None) or {}
    target_state = players.get(intent.target_player)
    if target_state is None:
        raise SemanticNodeError(
            f"{FOUL_TONGUE_INVOCATION_NAME}: unknown target player {intent.target_player!r}"
        )

    sacrificed_ref = ""
    sacrificed_name = ""
    if intent.sacrifice_ref:
        card = _card_by_ref(sink, intent.sacrifice_ref)
        if card is not None and _card_controller(card) == intent.target_player and is_creature_on_battlefield(sink, card):
            sacrificed_ref = str(getattr(card, "ref", intent.sacrifice_ref) or intent.sacrifice_ref)
            sacrificed_name = str(getattr(card, "name", "") or "")
            _move_to_graveyard(sink, card)

    bonus = qualifies_for_dragon_bonus(
        revealed_dragon=intent.revealed_dragon,
        controlled_dragon_on_cast=intent.controlled_dragon_on_cast,
        is_copy=intent.is_copy,
    )
    life_gained = 4 if bonus else 0
    life_before, life_after = _change_life(state, intent.controller, life_gained)

    details: dict[str, Any] = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_player": intent.target_player,
        "sacrificed_ref": sacrificed_ref,
        "sacrificed_name": sacrificed_name,
        "revealed_dragon": bool(intent.revealed_dragon),
        "revealed_dragon_ref": intent.revealed_dragon_ref,
        "controlled_dragon_on_cast": bool(intent.controlled_dragon_on_cast),
        "is_copy": bool(intent.is_copy),
        "dragon_bonus": bonus,
        "life_gained": life_gained,
        "controller_life_before": life_before,
        "controller_life_after": life_after,
    }
    controller_state = players.get(intent.controller)
    if controller_state is not None:
        _ensure_stats_list(controller_state, FOUL_TONGUE_INVOCATION_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        FOUL_TONGUE_INVOCATION_EVENT,
        f"{FOUL_TONGUE_INVOCATION_NAME}: target={intent.target_player} sacrificed={sacrificed_ref or 'none'} gain={life_gained}",
        details,
    )
    return intent.controller, details


def _execute_foul_tongue_shriek(
    sink: Any,
    intent: FoulTongueShriekIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{FOUL_TONGUE_SHRIEK_NAME}: missing game state")

    players = getattr(state, "players", None) or {}
    if intent.target_opponent == intent.controller:
        raise SemanticNodeError(f"{FOUL_TONGUE_SHRIEK_NAME}: target must be an opponent")
    opponent_state = players.get(intent.target_opponent)
    if opponent_state is None:
        raise SemanticNodeError(
            f"{FOUL_TONGUE_SHRIEK_NAME}: unknown target opponent {intent.target_opponent!r}"
        )

    attacking_refs = attacking_creature_refs_for_player(sink, intent.controller)
    amount = len(attacking_refs)
    opp_before, opp_after = _change_life(state, intent.target_opponent, -amount)
    ctrl_before, ctrl_after = _change_life(state, intent.controller, amount)

    details: dict[str, Any] = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_opponent": intent.target_opponent,
        "attacking_refs": list(attacking_refs),
        "amount": amount,
        "opponent_life_lost": amount,
        "opponent_life_before": opp_before,
        "opponent_life_after": opp_after,
        "controller_life_gained": amount,
        "controller_life_before": ctrl_before,
        "controller_life_after": ctrl_after,
    }
    controller_state = players.get(intent.controller)
    if controller_state is not None:
        _ensure_stats_list(controller_state, FOUL_TONGUE_SHRIEK_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        FOUL_TONGUE_SHRIEK_EVENT,
        f"{FOUL_TONGUE_SHRIEK_NAME}: opponent={intent.target_opponent} drain={amount}",
        details,
    )
    return intent.controller, details


def execute_dragon_reveal_edict_and_attack_drain_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FoulTongueInvocationIntent):
        return _execute_foul_tongue_invocation(sink, intent)
    if isinstance(intent, FoulTongueShriekIntent):
        return _execute_foul_tongue_shriek(sink, intent)
    raise TypeError(
        f"Unsupported dragon_reveal_edict_and_attack_drain intent: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def _bind_dragon_reveal_edict_and_attack_drain_effect_impl(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
    op: Any,
) -> dict[str, Any]:
    controller, source_ref, bound = _bind_source_fields(item, raw_effect, op)

    item_ctx = getattr(item, "context", None)
    item_targets = getattr(item, "targets", None) or ()

    if op == FOUL_TONGUE_INVOCATION_OP:
        if "target_player" not in bound:
            if isinstance(item_ctx, Mapping) and item_ctx.get("target_player"):
                bound["target_player"] = str(item_ctx["target_player"])
            elif item_targets:
                bound["target_player"] = str(item_targets[0])
        if isinstance(item_ctx, Mapping):
            for key in (
                "sacrifice_ref",
                "revealed_dragon",
                "revealed_dragon_ref",
                "controlled_dragon_on_cast",
                "is_copy",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "is_copy" not in bound:
            bound["is_copy"] = bool(getattr(item, "kind", "") in {"spell_copy", "copy"})
        if "controlled_dragon_on_cast" not in bound:
            # Snapshot at bind/cast time only if this is not a copy.
            bound["controlled_dragon_on_cast"] = (
                False if bool(bound["is_copy"]) else controls_dragon(host, controller)
            )
    elif op == FOUL_TONGUE_SHRIEK_OP:
        if "target_opponent" not in bound:
            if isinstance(item_ctx, Mapping) and item_ctx.get("target_opponent"):
                bound["target_opponent"] = str(item_ctx["target_opponent"])
            elif item_targets:
                bound["target_opponent"] = str(item_targets[0])

    return bound


bind_dragon_reveal_edict_and_attack_drain_effect = make_op_guarded_host_effect_binder(
    DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_OPS,
    _bind_dragon_reveal_edict_and_attack_drain_effect_impl,
)


__all__: Sequence[str] = (
    "DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_INTENT_TYPES",
    "DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_OPS",
    "FOUL_TONGUE_INVOCATION_CAPABILITY",
    "FOUL_TONGUE_INVOCATION_EVENT",
    "FOUL_TONGUE_INVOCATION_HANDLER_ID",
    "FOUL_TONGUE_INVOCATION_NAME",
    "FOUL_TONGUE_INVOCATION_OP",
    "FOUL_TONGUE_INVOCATION_ORACLE_ID",
    "FOUL_TONGUE_INVOCATION_STATS_KEY",
    "FOUL_TONGUE_INVOCATION_TEMPLATE_ID",
    "FOUL_TONGUE_SHRIEK_CAPABILITY",
    "FOUL_TONGUE_SHRIEK_EVENT",
    "FOUL_TONGUE_SHRIEK_HANDLER_ID",
    "FOUL_TONGUE_SHRIEK_NAME",
    "FOUL_TONGUE_SHRIEK_OP",
    "FOUL_TONGUE_SHRIEK_ORACLE_ID",
    "FOUL_TONGUE_SHRIEK_STATS_KEY",
    "FOUL_TONGUE_SHRIEK_TEMPLATE_ID",
    "FoulTongueInvocationIntent",
    "FoulTongueShriekIntent",
    "attacking_creature_refs_for_player",
    "bind_dragon_reveal_edict_and_attack_drain_effect",
    "controls_dragon",
    "execute_dragon_reveal_edict_and_attack_drain_intent",
    "is_creature_on_battlefield",
    "is_dragon_card",
    "is_dragon_card_in_hand",
    "is_dragon_on_battlefield",
    "legal_creature_refs_for_player",
    "legal_hand_dragon_refs",
    "legal_opponents_of",
    "legal_players_in_game",
    "qualifies_for_dragon_bonus",
)
