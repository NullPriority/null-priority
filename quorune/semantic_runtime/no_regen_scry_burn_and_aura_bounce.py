"""Semantic runtime handlers for Rage of Purphoros (4 damage to target creature;
it can't be regenerated this turn; scry 1) and Hubris (return target creature
and all Auras attached to it to their owners' hands).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .no_regen_burn_and_unblocked_draw import (
    _apply_creature_damage,
    _apply_player_damage,
    _card_identity_key,
    _card_ref_of,
    _ensure_annotations_dict,
    _iter_battlefield_cards,
    _remove_counter,
    _turn_key,
    classify_any_target,
)
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RAGE_OF_PURPHOROS_NAME = "Rage of Purphoros"
RAGE_OF_PURPHOROS_ORACLE_ID = "d6667a93-c706-451f-a83d-ffe5b9b9e53e"
RAGE_OF_PURPHOROS_TEMPLATE_ID = "rage-of-purphoros-creature-burn-no-regen-scry-v1"
RAGE_OF_PURPHOROS_OP = "rage_of_purphoros_creature_burn_no_regen_scry"
RAGE_OF_PURPHOROS_HANDLER_ID = "choice.no_regen_scry_burn.rage_of_purphoros.v1"
RAGE_OF_PURPHOROS_CAPABILITY = "spell.target_creature_damage_no_regeneration_scry_1"
RAGE_OF_PURPHOROS_EVENT = "no_regen_scry_burn.rage_of_purphoros.resolved"
RAGE_OF_PURPHOROS_STATS_KEY = "rage_of_purphoros_records"
RAGE_OF_PURPHOROS_NO_REGEN_KEY = "rage_of_purphoros_regeneration_prohibited_turn"
RAGE_OF_PURPHOROS_DAMAGE_AMOUNT = 4
RAGE_OF_PURPHOROS_SCRY_AMOUNT = 1

HUBRIS_NAME = "Hubris"
HUBRIS_ORACLE_ID = "95fbd573-c04c-408a-a8c3-f7e1ad5ddac0"
HUBRIS_TEMPLATE_ID = "hubris-bounce-creature-and-auras-v1"
HUBRIS_OP = "hubris_bounce_creature_and_auras"
HUBRIS_HANDLER_ID = "choice.aura_bounce.hubris.v1"
HUBRIS_CAPABILITY = "spell.return_target_creature_and_attached_auras_to_owners_hands"
HUBRIS_EVENT = "aura_bounce.hubris.resolved"
HUBRIS_STATS_KEY = "hubris_records"

NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_OPS: frozenset[str] = frozenset(
    {
        RAGE_OF_PURPHOROS_OP,
        HUBRIS_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RageOfPurphorosIntent:
    """Intent for Rage of Purphoros: deals 4 damage to target creature. It
    can't be regenerated this turn (even if damage is prevented or redirected
    per the 2013-09-15 WotC ruling). Then scry 1 (unless the spell fizzles).
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    had_target: bool = True
    target_illegal: bool = False
    prevented_damage: int = 0
    redirected_to_ref: str = ""
    redirected_to_kind: str = ""
    scry_put_bottom: bool | None = None
    turn_sequence: int | None = None


@dataclass(frozen=True)
class HubrisIntent:
    """Intent for Hubris: return target creature and all Auras attached to it
    to their owners' hands. Auras are not targeted (so hexproof/shroud on an
    Aura does not prevent it from being returned).
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    had_target: bool = True
    target_illegal: bool = False
    turn_sequence: int | None = None


NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_INTENT_TYPES: tuple[type[Any], ...] = (
    RageOfPurphorosIntent,
    HubrisIntent,
)


# ---------------------------------------------------------------------------
# Target & Aura classification helpers
# ---------------------------------------------------------------------------


def _is_phased_out(card: Any) -> bool:
    return bool(getattr(card, "phased_out", False))


def is_legal_creature_target(host_or_query: Any, card_ref: str) -> bool:
    """True iff ``card_ref`` is a non-phased-out creature on the battlefield."""
    if not card_ref:
        return False
    card = _card_by_ref(host_or_query, card_ref)
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "").lower() != "battlefield":
        return False
    if _is_phased_out(card):
        return False
    tl = _card_type_line(host_or_query, card)
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def legal_creature_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return all legal creature target refs on the battlefield in order."""
    out: list[str] = []
    for card in _iter_battlefield_cards(host_or_query):
        ref = _card_ref_of(card)
        if ref and is_legal_creature_target(host_or_query, ref):
            out.append(ref)
    return tuple(dict.fromkeys(out))


def is_rage_of_purphoros_regen_prohibited(
    host_or_query: Any,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """True if the current incarnation of ``card_ref`` was targeted by a
    resolved Rage of Purphoros during the given turn.
    """
    state = _resolve_state(host_or_query)
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, Mapping):
        return False
    bucket = annotations.get(RAGE_OF_PURPHOROS_NO_REGEN_KEY)
    if not isinstance(bucket, Mapping):
        return False
    tk = str(_turn_key(host_or_query, turn_sequence))
    entries = bucket.get(tk)
    if not entries:
        return False
    card = _card_by_ref(host_or_query, card_ref)
    if card is None:
        return False
    key = _card_identity_key(card, card_ref)
    return key in entries


def is_aura_card(host_or_query: Any, card: Any) -> bool:
    """True iff ``card`` has type Enchantment and subtype Aura."""
    if card is None:
        return False
    tl = _card_type_line(host_or_query, card)
    types, subtypes, _supertypes = type_parts(tl)
    return "enchantment" in types and "aura" in subtypes


def attached_aura_refs(host_or_query: Any, target_ref: str) -> tuple[str, ...]:
    """Return refs of all non-phased-out Auras currently attached to the
    target creature on the battlefield. Non-Aura attachments (e.g. Equipment)
    are excluded.
    """
    target_card = _card_by_ref(host_or_query, target_ref)
    if target_card is None:
        return ()
    target_ids = {target_ref}
    card_ref = _card_ref_of(target_card)
    if card_ref:
        target_ids.add(card_ref)
    id_key = _card_identity_key(target_card, target_ref)
    if id_key:
        target_ids.add(id_key)

    out: list[str] = []
    for card in _iter_battlefield_cards(host_or_query):
        if _is_phased_out(card):
            continue
        if not is_aura_card(host_or_query, card):
            continue
        attached_to = str(
            getattr(card, "attached_to", None)
            or getattr(card, "enchanted_ref", None)
            or ""
        )
        if attached_to and attached_to in target_ids:
            ref = _card_ref_of(card)
            if ref:
                out.append(ref)
    return tuple(dict.fromkeys(out))


# ---------------------------------------------------------------------------
# Library scry & zone-move helpers
# ---------------------------------------------------------------------------


def _perform_scry_one(
    state: Any,
    controller: str,
    put_bottom: bool | None,
) -> tuple[str, str]:
    """Scry 1 on ``controller``'s library.

    Returns ``(scried_card_ref, destination)`` where destination is
    ``'bottom'``, ``'top'``, or ``'none'`` (if library is empty).
    """
    libraries = getattr(state, "libraries", None)
    if not isinstance(libraries, dict):
        return "", "none"
    lib = libraries.get(controller)
    if not isinstance(lib, list) or not lib:
        return "", "none"
    top_ref = str(lib[0])
    if put_bottom:
        card_obj = lib.pop(0)
        lib.append(card_obj)
        return top_ref, "bottom"
    return top_ref, "top"


def _card_owner(host_or_query: Any, card: Any) -> str:
    owner = getattr(card, "owner", None)
    if owner:
        return str(owner)
    return str(_card_controller(host_or_query, card) or "")


def _move_card_to_owner_hand(
    host_or_query: Any,
    state: Any,
    card_ref: str,
) -> tuple[str, bool]:
    """Move a permanent from the battlefield to its owner's hand.

    Returns ``(owner, ceased_token)``. Tokens leave the battlefield and cease
    to exist instead of entering a hand (CR 111.7).
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None:
        return "", False
    owner = _card_owner(host_or_query, card)
    is_token = bool(getattr(card, "is_token", False))

    # Detach cleanly before changing zones
    if hasattr(card, "attached_to"):
        try:
            setattr(card, "attached_to", None)
        except Exception:
            pass
    if hasattr(card, "enchanted_ref"):
        try:
            setattr(card, "enchanted_ref", None)
        except Exception:
            pass
    if hasattr(card, "attachments"):
        existing_att = getattr(card, "attachments", None)
        if isinstance(existing_att, list):
            existing_att.clear()

    if is_token:
        try:
            setattr(card, "zone", "ceased")
        except Exception:
            pass
        return owner, True

    try:
        setattr(card, "zone", "hand")
    except Exception:
        pass
    hands = getattr(state, "hands", None)
    if isinstance(hands, dict) and owner:
        hand = hands.setdefault(owner, [])
        if isinstance(hand, list) and card_ref not in hand:
            hand.append(card_ref)
    return owner, False


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def _execute_rage_of_purphoros(
    host_or_query: Any,
    intent: RageOfPurphorosIntent,
) -> dict[str, Any]:
    state = _resolve_state(host_or_query)
    tk = _turn_key(host_or_query, intent.turn_sequence)
    target_ref = str(intent.target_ref or "")

    legal = (
        intent.had_target
        and not intent.target_illegal
        and bool(target_ref)
        and is_legal_creature_target(host_or_query, target_ref)
    )
    if not legal:
        # Ruling 2013-09-15 (67903): If the target creature is illegal when
        # Rage of Purphoros tries to resolve, it won't resolve and none of its
        # effects happen. Controller does NOT scry.
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "fizzled": True,
            "damage_dealt": 0,
            "prevented_damage": 0,
            "redirected_to_ref": "",
            "redirected_to_kind": "",
            "regeneration_prohibited": False,
            "scry_destination": "none",
            "turn_sequence": tk,
        }
        _ensure_stats_list(state, RAGE_OF_PURPHOROS_STATS_KEY).append(record)
        _log_event(
            host_or_query,
            intent.controller,
            RAGE_OF_PURPHOROS_EVENT,
            f"{RAGE_OF_PURPHOROS_NAME} fizzled: target creature illegal or missing.",
            record,
        )
        return record

    prevented = max(
        0, min(RAGE_OF_PURPHOROS_DAMAGE_AMOUNT, int(intent.prevented_damage or 0))
    )
    actual_damage = RAGE_OF_PURPHOROS_DAMAGE_AMOUNT - prevented
    redirected_ref = str(intent.redirected_to_ref or "")
    redirected_kind = ""

    if actual_damage > 0:
        if redirected_ref:
            redirected_kind = str(
                intent.redirected_to_kind
                or classify_any_target(host_or_query, redirected_ref)
            )
            if redirected_kind == "player":
                _apply_player_damage(state, redirected_ref, actual_damage)
            elif redirected_kind == "creature":
                redir_card = _card_by_ref(host_or_query, redirected_ref)
                if redir_card is not None:
                    _apply_creature_damage(redir_card, actual_damage)
            elif redirected_kind == "planeswalker":
                redir_card = _card_by_ref(host_or_query, redirected_ref)
                if redir_card is not None:
                    _remove_counter(redir_card, "loyalty", actual_damage)
            elif redirected_kind == "battle":
                redir_card = _card_by_ref(host_or_query, redirected_ref)
                if redir_card is not None:
                    _remove_counter(redir_card, "defense", actual_damage)
        else:
            target_card = _card_by_ref(host_or_query, target_ref)
            if target_card is not None:
                _apply_creature_damage(target_card, actual_damage)

    # Ruling 2013-09-15 (67904): Even if the damage is prevented or redirected
    # to a different creature or to a player, the target creature still can't
    # be regenerated this turn.
    target_card = _card_by_ref(host_or_query, target_ref)
    if target_card is not None:
        key = _card_identity_key(target_card, target_ref)
        bucket = _ensure_annotations_dict(state, RAGE_OF_PURPHOROS_NO_REGEN_KEY)
        entries = bucket.setdefault(str(tk), [])
        if key not in entries:
            entries.append(key)

    # Scry 1 happens last (ruling 67905) and only when the spell resolves.
    scried_ref, scry_dest = _perform_scry_one(
        state, intent.controller, intent.scry_put_bottom
    )

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "fizzled": False,
        "damage_dealt": actual_damage,
        "prevented_damage": prevented,
        "redirected_to_ref": redirected_ref if actual_damage > 0 else "",
        "redirected_to_kind": redirected_kind,
        "regeneration_prohibited": True,
        "scry_destination": scry_dest,
        "scried_card_ref": scried_ref,
        "turn_sequence": tk,
    }
    _ensure_stats_list(state, RAGE_OF_PURPHOROS_STATS_KEY).append(record)
    public_details = {k: v for k, v in record.items() if k != "scried_card_ref"}
    _log_event(
        host_or_query,
        intent.controller,
        RAGE_OF_PURPHOROS_EVENT,
        f"{RAGE_OF_PURPHOROS_NAME} dealt {actual_damage} damage and prohibited regeneration on {target_ref}; scried 1 ({scry_dest}).",
        public_details,
    )
    return record


def _execute_hubris(
    host_or_query: Any,
    intent: HubrisIntent,
) -> dict[str, Any]:
    state = _resolve_state(host_or_query)
    tk = _turn_key(host_or_query, intent.turn_sequence)
    target_ref = str(intent.target_ref or "")

    legal = (
        intent.had_target
        and not intent.target_illegal
        and bool(target_ref)
        and is_legal_creature_target(host_or_query, target_ref)
    )
    if not legal:
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "fizzled": True,
            "returned_refs": [],
            "returned_auras": [],
            "tokens_ceased": [],
            "owners_by_ref": {},
            "turn_sequence": tk,
        }
        _ensure_stats_list(state, HUBRIS_STATS_KEY).append(record)
        _log_event(
            host_or_query,
            intent.controller,
            HUBRIS_EVENT,
            f"{HUBRIS_NAME} fizzled: target creature illegal or missing.",
            record,
        )
        return record

    aura_refs = attached_aura_refs(host_or_query, target_ref)
    to_return = (target_ref,) + aura_refs
    returned_refs: list[str] = []
    tokens_ceased: list[str] = []
    owners_by_ref: dict[str, str] = {}

    for ref in to_return:
        owner, ceased = _move_card_to_owner_hand(host_or_query, state, ref)
        if owner:
            owners_by_ref[ref] = owner
        if ceased:
            tokens_ceased.append(ref)
        else:
            returned_refs.append(ref)

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "fizzled": False,
        "returned_refs": returned_refs,
        "returned_auras": [r for r in aura_refs if r in returned_refs],
        "tokens_ceased": tokens_ceased,
        "owners_by_ref": owners_by_ref,
        "turn_sequence": tk,
    }
    _ensure_stats_list(state, HUBRIS_STATS_KEY).append(record)
    _log_event(
        host_or_query,
        intent.controller,
        HUBRIS_EVENT,
        f"{HUBRIS_NAME} returned {len(returned_refs)} permanent(s) to their owners' hands.",
        record,
    )
    return record


def execute_no_regen_scry_burn_and_aura_bounce_intent(
    host_or_query: Any,
    intent: Any,
) -> dict[str, Any]:
    if isinstance(intent, RageOfPurphorosIntent):
        return _execute_rage_of_purphoros(host_or_query, intent)
    if isinstance(intent, HubrisIntent):
        return _execute_hubris(host_or_query, intent)
    raise SemanticNodeError(
        f"Unsupported intent type for no_regen_scry_burn_and_aura_bounce: {type(intent).__name__}"
    )


def bind_no_regen_scry_burn_and_aura_bounce_effect(
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == RAGE_OF_PURPHOROS_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "target_ref",
                "had_target",
                "target_illegal",
                "prevented_damage",
                "redirected_to_ref",
                "redirected_to_kind",
                "scry_put_bottom",
                "turn_sequence",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
    elif op == HUBRIS_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "target_ref",
                "had_target",
                "target_illegal",
                "turn_sequence",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
    return bound


__all__: Sequence[str] = (
    "HUBRIS_CAPABILITY",
    "HUBRIS_EVENT",
    "HUBRIS_HANDLER_ID",
    "HUBRIS_NAME",
    "HUBRIS_OP",
    "HUBRIS_ORACLE_ID",
    "HUBRIS_STATS_KEY",
    "HUBRIS_TEMPLATE_ID",
    "HubrisIntent",
    "NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_INTENT_TYPES",
    "NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_OPS",
    "RAGE_OF_PURPHOROS_CAPABILITY",
    "RAGE_OF_PURPHOROS_DAMAGE_AMOUNT",
    "RAGE_OF_PURPHOROS_EVENT",
    "RAGE_OF_PURPHOROS_HANDLER_ID",
    "RAGE_OF_PURPHOROS_NAME",
    "RAGE_OF_PURPHOROS_NO_REGEN_KEY",
    "RAGE_OF_PURPHOROS_OP",
    "RAGE_OF_PURPHOROS_ORACLE_ID",
    "RAGE_OF_PURPHOROS_SCRY_AMOUNT",
    "RAGE_OF_PURPHOROS_STATS_KEY",
    "RAGE_OF_PURPHOROS_TEMPLATE_ID",
    "RageOfPurphorosIntent",
    "attached_aura_refs",
    "bind_no_regen_scry_burn_and_aura_bounce_effect",
    "execute_no_regen_scry_burn_and_aura_bounce_intent",
    "is_aura_card",
    "is_legal_creature_target",
    "is_rage_of_purphoros_regen_prohibited",
    "legal_creature_target_refs",
)
