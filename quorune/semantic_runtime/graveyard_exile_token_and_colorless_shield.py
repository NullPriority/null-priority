"""Semantic runtime handlers for graveyard-exile-cost X/X tapped Zombie Horror
token creation (Corpseweft) and temporary +2/+2 pump with dynamic colorless
damage prevention shield (Lithomancer's Focus).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..entity_models import CardInstance
from ..util import mana_cost_to_vector
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)
from .semantic_runtime_helpers_03 import (
    shared_log_event_1bf4bccd as _log_event,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CORPSEWEFT_NAME = "Corpseweft"
CORPSEWEFT_ORACLE_ID = "9ffb5615-124e-4848-9e0d-120851bd50e5"
CORPSEWEFT_TEMPLATE_ID = "corpseweft-exile-gy-zombie-horror-v1"
CORPSEWEFT_OP = "corpseweft_exile_graveyard_zombie_horror"
CORPSEWEFT_HANDLER_ID = "choice.graveyard_exile_token.corpseweft.v1"
CORPSEWEFT_CAPABILITY = (
    "activated.exile_graveyard_creatures.create_tapped_double_x_zombie_horror"
)
CORPSEWEFT_ACTIVATION_MANA_COST = "{1}{B}"
CORPSEWEFT_EVENT = "graveyard_exile_token.corpseweft.resolved"
CORPSEWEFT_STATS_KEY = "corpseweft_records"

LITHOMANCERS_FOCUS_NAME = "Lithomancer's Focus"
LITHOMANCERS_FOCUS_ORACLE_ID = "a8a27a87-fc4c-44b5-9ba8-505bbf42164e"
LITHOMANCERS_FOCUS_TEMPLATE_ID = "lithomancers-focus-pump-colorless-shield-v1"
LITHOMANCERS_FOCUS_OP = "lithomancers_focus_pump_colorless_shield"
LITHOMANCERS_FOCUS_HANDLER_ID = "choice.colorless_shield.lithomancers_focus.v1"
LITHOMANCERS_FOCUS_CAPABILITY = (
    "spell.target_creature.pump_plus_two_prevent_colorless_damage_eot"
)
LITHOMANCERS_FOCUS_EVENT = "colorless_shield.lithomancers_focus.resolved"
LITHOMANCERS_FOCUS_STATS_KEY = "lithomancers_focus_records"
LITHOMANCERS_FOCUS_SHIELD_KEY = "damage_prevention_shields"
LITHOMANCERS_FOCUS_STAT_MOD_KEY = "temporary_stat_modifiers"

GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_OPS: frozenset[str] = frozenset(
    {
        CORPSEWEFT_OP,
        LITHOMANCERS_FOCUS_OP,
    }
)


def corpseweft_activation_mana_vector() -> dict[str, int]:
    """Return the canonical mana vector for Corpseweft's {1}{B} activation cost."""
    vec, _complex = mana_cost_to_vector(CORPSEWEFT_ACTIVATION_MANA_COST)
    return dict(vec)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CorpseweftExileTokenIntent:
    """Intent for Corpseweft: exile one or more creature cards from controller's
    graveyard as part of the activation cost, then create a single tapped X/X
    black Zombie Horror creature token where X is twice the number exiled by
    this activation.
    """

    controller: str
    source_ref: str
    exiled_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class LithomancersFocusIntent:
    """Intent for Lithomancer's Focus: target creature gets +2/+2 until end of
    turn and gains a dynamic shield preventing all damage from colorless sources
    this turn.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    fizzled: bool = False


GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_INTENT_TYPES: tuple[type[Any], ...] = (
    CorpseweftExileTokenIntent,
    LithomancersFocusIntent,
)


# ---------------------------------------------------------------------------
# Shared classification helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Return (types, subtypes, supertypes) in casefolded lowercase."""
    tl = _card_type_line(host_or_query, card)
    if not tl:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            raw_types = annotations.get("types") or ()
            raw_subtypes = annotations.get("subtypes") or ()
            raw_supertypes = annotations.get("supertypes") or ()
            return (
                frozenset(str(t).casefold() for t in raw_types if str(t)),
                frozenset(str(s).casefold() for s in raw_subtypes if str(s)),
                frozenset(str(sp).casefold() for sp in raw_supertypes if str(sp)),
            )
        return (frozenset(), frozenset(), frozenset())
    types, subtypes, supertypes = type_parts(tl)
    return (frozenset(types), frozenset(subtypes), frozenset(supertypes))


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def is_graveyard_creature_owned_by(
    host_or_query: Any,
    card: Any,
    owner: str,
) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "graveyard":
        return False
    if _card_owner(card) != owner:
        return False
    return is_creature_card(host_or_query, card)


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    return is_creature_card(host_or_query, card)


def legal_graveyard_creature_refs(
    host_or_query: Any,
    owner: str,
) -> tuple[str, ...]:
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_graveyard_creature_owned_by(host_or_query, card, owner):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def legal_battlefield_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_creature_on_battlefield(host_or_query, card):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


# ---------------------------------------------------------------------------
# Colorless source evaluation & dynamic damage prevention (Lithomancer's Focus)
# ---------------------------------------------------------------------------


_VALID_COLORS = frozenset({"W", "U", "B", "R", "G"})


def current_colors_for_source(
    host_or_query: Any,
    source_card_or_ref: Any,
) -> frozenset[str]:
    """Read the source object's current colors at evaluation time.

    Reads mutable/layered annotations first (so color-changing effects after
    Lithomancer's Focus resolves are respected per the Scryfall ruling), then
    falls back to card attributes and mana cost symbols.
    """
    card = (
        _card_by_ref(host_or_query, source_card_or_ref)
        if isinstance(source_card_or_ref, str)
        else source_card_or_ref
    )
    if card is None:
        return frozenset()

    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        # Explicit color override (e.g. from Devoid, Painter's Servant, etc.)
        if "colors" in annotations and annotations["colors"] is not None:
            raw_colors = annotations["colors"]
            return frozenset(
                str(c).upper() for c in raw_colors if str(c).upper() in _VALID_COLORS
            )
        if "color_indicator" in annotations and annotations["color_indicator"]:
            raw_ind = annotations["color_indicator"]
            return frozenset(
                str(c).upper() for c in raw_ind if str(c).upper() in _VALID_COLORS
            )
        if annotations.get("is_colorless") is True:
            return frozenset()

    card_colors = getattr(card, "colors", None)
    if card_colors is not None:
        return frozenset(
            str(c).upper() for c in card_colors if str(c).upper() in _VALID_COLORS
        )

    mana_cost = getattr(card, "mana_cost", None)
    if isinstance(mana_cost, str) and mana_cost:
        vec, _complex = mana_cost_to_vector(mana_cost)
        return frozenset(c for c in _VALID_COLORS if int(vec.get(c, 0) or 0) > 0)

    return frozenset()


def is_source_currently_colorless(
    host_or_query: Any,
    source_card_or_ref: Any,
) -> bool:
    """Return True iff the source currently has no colors."""
    return len(current_colors_for_source(host_or_query, source_card_or_ref)) == 0


def _ensure_annotation_list(card: Any, key: str) -> list[dict[str, Any]]:
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, dict):
        annotations = dict(annotations) if isinstance(annotations, Mapping) else {}
        card.annotations = annotations
    existing = annotations.get(key)
    if not isinstance(existing, list):
        existing = list(existing) if isinstance(existing, (list, tuple)) else []
        annotations[key] = existing
    return existing


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    if state is None:
        return 0
    return int(getattr(state, "turn_sequence", 0) or 0)


def apply_colorless_damage_prevention(
    host_or_query: Any,
    target_ref: str,
    source_card_or_ref: Any,
    amount: int,
    *,
    current_turn: int | None = None,
) -> tuple[int, int]:
    """Apply any active Lithomancer's Focus colorless-source prevention shield.

    Returns ``(remaining_damage, prevented_damage)``. Evaluated dynamically
    against the source's current colorlessness at damage time so sources that
    entered or became colorless after resolution are prevented, and sources that
    became colored after resolution are not prevented.
    """
    dmg = max(0, int(amount))
    if dmg == 0:
        return 0, 0
    target_card = _card_by_ref(host_or_query, target_ref)
    if target_card is None:
        return dmg, 0
    turn = _current_turn_sequence(host_or_query) if current_turn is None else int(current_turn)
    annotations = getattr(target_card, "annotations", None)
    if not isinstance(annotations, Mapping):
        return dmg, 0
    shields = annotations.get(LITHOMANCERS_FOCUS_SHIELD_KEY) or ()
    has_active_shield = any(
        isinstance(s, Mapping)
        and s.get("filter") == "colorless_sources"
        and s.get("expires") == "end_of_turn"
        and int(s.get("turn_sequence", turn)) == turn
        for s in shields
    )
    if not has_active_shield:
        return dmg, 0
    if is_source_currently_colorless(host_or_query, source_card_or_ref):
        return 0, dmg
    return dmg, 0


def expire_lithomancers_focus_effects(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Remove expired Lithomancer's Focus +2/+2 modifiers and shields at cleanup."""
    removed = 0
    for card in _iter_state_cards(host_or_query):
        annotations = getattr(card, "annotations", None)
        if not isinstance(annotations, dict):
            continue
        for key in (LITHOMANCERS_FOCUS_SHIELD_KEY, LITHOMANCERS_FOCUS_STAT_MOD_KEY):
            entries = annotations.get(key)
            if not isinstance(entries, list) or not entries:
                continue
            kept: list[Any] = []
            for entry in entries:
                if (
                    isinstance(entry, Mapping)
                    and entry.get("effect_op") == LITHOMANCERS_FOCUS_OP
                    and entry.get("expires") == "end_of_turn"
                    and (
                        turn_sequence is None
                        or int(entry.get("turn_sequence", -1)) == int(turn_sequence)
                    )
                ):
                    removed += 1
                    continue
                kept.append(entry)
            annotations[key] = kept
    return removed


# ---------------------------------------------------------------------------
# Zone mutation & token helpers
# ---------------------------------------------------------------------------


def _move_card_to_exile(state: Any, card: Any) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if oid:
        _remove_from_all_zones(state, oid)
    card.zone = "exile"
    owner = _card_owner(card)
    pstate = (getattr(state, "players", None) or {}).get(owner)
    if pstate is not None:
        player_exile = getattr(pstate, "exile", None)
        if isinstance(player_exile, list) and oid and oid not in player_exile:
            player_exile.append(oid)
    global_exile = getattr(state, "exile", None)
    if isinstance(global_exile, list) and oid and oid not in global_exile:
        global_exile.append(oid)


def _create_tapped_zombie_horror_token(
    state: Any,
    controller: str,
    size: int,
) -> CardInstance:
    cards = getattr(state, "cards", None)
    seq = len(cards) + 1 if isinstance(cards, (dict, list, tuple)) else 1
    oid = f"tok-zombie-horror-{seq}"
    ref = f"tok-zombie-horror-{seq}"
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=f"token:zombie-horror:black:{size}-{size}:{seq}",
        printed_name="Zombie Horror",
        marked_damage=0,
        tapped=True,
        annotations={
            "is_token": True,
            "token": True,
            "tapped": True,
            "type_line": "Creature — Zombie Horror",
            "types": ["Creature"],
            "subtypes": ["Zombie", "Horror"],
            "colors": ["B"],
            "power": size,
            "toughness": size,
            "printed_power": str(size),
            "printed_toughness": str(size),
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    if isinstance(cards, dict):
        cards[oid] = token
    elif isinstance(cards, list):
        cards.append(token)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is not None:
        bf = getattr(pstate, "battlefield", None)
        if isinstance(bf, list) and oid not in bf:
            bf.append(oid)
    global_bf = getattr(state, "battlefield", None)
    if isinstance(global_bf, list) and oid not in global_bf:
        global_bf.append(oid)
    return token


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_corpseweft(
    sink: Any,
    intent: CorpseweftExileTokenIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{CORPSEWEFT_NAME}: missing GameState")
    if not intent.exiled_refs:
        raise SemanticNodeError(
            f"{CORPSEWEFT_NAME}: must exile one or more creature cards from your graveyard"
        )

    seen: set[str] = set()
    cards_to_exile: list[Any] = []
    for ref in intent.exiled_refs:
        if not ref or ref in seen:
            raise SemanticNodeError(
                f"{CORPSEWEFT_NAME}: duplicate or empty exile ref {ref!r}"
            )
        seen.add(ref)
        card = _card_by_ref(sink, ref)
        if not is_graveyard_creature_owned_by(sink, card, intent.controller):
            raise SemanticNodeError(
                f"{CORPSEWEFT_NAME}: illegal exile ref {ref!r} (must be a creature card in your graveyard)"
            )
        cards_to_exile.append(card)

    # Exile as activation cost; only cards exiled by THIS activation count for X.
    exiled_refs: list[str] = []
    for card in cards_to_exile:
        _move_card_to_exile(state, card)
        exiled_refs.append(str(getattr(card, "ref", "") or ""))

    exiled_count = len(exiled_refs)
    token_size = 2 * exiled_count
    token = _create_tapped_zombie_horror_token(state, intent.controller, token_size)

    details: dict[str, Any] = {
        "op": CORPSEWEFT_OP,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "mana_cost_vector": corpseweft_activation_mana_vector(),
        "exiled_refs": tuple(exiled_refs),
        "exiled_count": exiled_count,
        "token_ref": token.ref,
        "token_object_id": token.object_id,
        "token_power": token_size,
        "token_toughness": token_size,
        "token_tapped": True,
        "token_colors": ("B",),
        "token_subtypes": ("Zombie", "Horror"),
        "tokens_created": 1,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, CORPSEWEFT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        CORPSEWEFT_EVENT,
        f"{CORPSEWEFT_NAME}: exiled {exiled_count} creature card(s), created tapped {token_size}/{token_size} black Zombie Horror token",
        details,
    )
    return intent.controller, details


def _execute_lithomancers_focus(
    sink: Any,
    intent: LithomancersFocusIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{LITHOMANCERS_FOCUS_NAME}: missing GameState")

    target_card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None
    fizzled = intent.fizzled or not is_creature_on_battlefield(sink, target_card)
    turn_sequence = _current_turn_sequence(sink)

    if fizzled or target_card is None:
        details: dict[str, Any] = {
            "op": LITHOMANCERS_FOCUS_OP,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "fizzled": True,
            "power_delta": 0,
            "toughness_delta": 0,
            "shield_applied": False,
            "turn_sequence": turn_sequence,
        }
        reason = "fizzled_illegal_target"
    else:
        stat_mods = _ensure_annotation_list(target_card, LITHOMANCERS_FOCUS_STAT_MOD_KEY)
        stat_mods.append(
            {
                "effect_op": LITHOMANCERS_FOCUS_OP,
                "source_ref": intent.source_ref,
                "controller": intent.controller,
                "power_delta": 2,
                "toughness_delta": 2,
                "turn_sequence": turn_sequence,
                "expires": "end_of_turn",
            }
        )
        shields = _ensure_annotation_list(target_card, LITHOMANCERS_FOCUS_SHIELD_KEY)
        shields.append(
            {
                "effect_op": LITHOMANCERS_FOCUS_OP,
                "source_ref": intent.source_ref,
                "controller": intent.controller,
                "target_ref": str(getattr(target_card, "ref", "") or ""),
                "filter": "colorless_sources",
                "prevent_all": True,
                "dynamic_source_check": True,
                "turn_sequence": turn_sequence,
                "expires": "end_of_turn",
            }
        )
        details = {
            "op": LITHOMANCERS_FOCUS_OP,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": str(getattr(target_card, "ref", "") or ""),
            "target_object_id": str(getattr(target_card, "object_id", "") or ""),
            "fizzled": False,
            "power_delta": 2,
            "toughness_delta": 2,
            "shield_applied": True,
            "shield_filter": "colorless_sources",
            "dynamic_source_check": True,
            "turn_sequence": turn_sequence,
        }
        reason = "resolved"

    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, LITHOMANCERS_FOCUS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        LITHOMANCERS_FOCUS_EVENT,
        f"{LITHOMANCERS_FOCUS_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_graveyard_exile_token_and_colorless_shield_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CorpseweftExileTokenIntent):
        return _execute_corpseweft(sink, intent)
    if isinstance(intent, LithomancersFocusIntent):
        return _execute_lithomancers_focus(sink, intent)
    raise TypeError(
        f"Unsupported graveyard_exile_token_and_colorless_shield intent: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_graveyard_exile_token_and_colorless_shield_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == CORPSEWEFT_OP:
        if (
            isinstance(item_ctx, Mapping)
            and "exiled_refs" not in bound
            and "exiled_refs" in item_ctx
        ):
            bound["exiled_refs"] = list(item_ctx["exiled_refs"])
    elif op == LITHOMANCERS_FOCUS_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("target_ref", "target_explicit"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound:
            item_targets = getattr(item, "targets", ()) or ()
            if item_targets:
                first = item_targets[0]
                bound["target_ref"] = str(first)
                bound.setdefault("target_explicit", True)
    return bound


__all__: Sequence[str] = (
    "CORPSEWEFT_ACTIVATION_MANA_COST",
    "CORPSEWEFT_CAPABILITY",
    "CORPSEWEFT_EVENT",
    "CORPSEWEFT_HANDLER_ID",
    "CORPSEWEFT_NAME",
    "CORPSEWEFT_OP",
    "CORPSEWEFT_ORACLE_ID",
    "CORPSEWEFT_STATS_KEY",
    "CORPSEWEFT_TEMPLATE_ID",
    "CorpseweftExileTokenIntent",
    "GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_INTENT_TYPES",
    "GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_OPS",
    "LITHOMANCERS_FOCUS_CAPABILITY",
    "LITHOMANCERS_FOCUS_EVENT",
    "LITHOMANCERS_FOCUS_HANDLER_ID",
    "LITHOMANCERS_FOCUS_NAME",
    "LITHOMANCERS_FOCUS_OP",
    "LITHOMANCERS_FOCUS_ORACLE_ID",
    "LITHOMANCERS_FOCUS_SHIELD_KEY",
    "LITHOMANCERS_FOCUS_STATS_KEY",
    "LITHOMANCERS_FOCUS_STAT_MOD_KEY",
    "LITHOMANCERS_FOCUS_TEMPLATE_ID",
    "LithomancersFocusIntent",
    "apply_colorless_damage_prevention",
    "bind_graveyard_exile_token_and_colorless_shield_effect",
    "corpseweft_activation_mana_vector",
    "current_colors_for_source",
    "execute_graveyard_exile_token_and_colorless_shield_intent",
    "expire_lithomancers_focus_effects",
    "is_creature_card",
    "is_creature_on_battlefield",
    "is_graveyard_creature_owned_by",
    "is_source_currently_colorless",
    "legal_battlefield_creature_refs",
    "legal_graveyard_creature_refs",
)
