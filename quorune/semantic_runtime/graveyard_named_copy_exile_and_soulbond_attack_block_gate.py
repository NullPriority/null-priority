"""Semantic runtime handlers for Surgical Extraction (choose target nonbasic
land card in a graveyard, search its owner's graveyard, hand, and library for
any number of cards with the same name, exile them, then that player shuffles)
and Flowering Lumberknot (can't attack or block unless paired with a creature
with soulbond).
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import random
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SURGICAL_EXTRACTION_NAME = "Surgical Extraction"
SURGICAL_EXTRACTION_ORACLE_ID = "3bfa088c-9a47-4123-aee5-4de44e355bef"
SURGICAL_EXTRACTION_TEMPLATE_ID = "surgical-extraction-exile-named-copies-v1"
SURGICAL_EXTRACTION_OP = "surgical_extraction_exile_named_copies"
SURGICAL_EXTRACTION_HANDLER_ID = "choice.graveyard_named_copy_exile.surgical_extraction.v1"
SURGICAL_EXTRACTION_CAPABILITY = "spell.graveyard.exile_named_copies_from_gy_hand_library"
SURGICAL_EXTRACTION_EVENT = "graveyard_named_copy_exile.surgical_extraction.resolved"
SURGICAL_EXTRACTION_STATS_KEY = "surgical_extraction_exile_records"
SURGICAL_EXTRACTION_SEARCH_ZONES: tuple[str, ...] = ("graveyard", "hand", "library")
SURGICAL_EXTRACTION_PHYREXIAN_LIFE_COST = 2
SURGICAL_EXTRACTION_MANA_VALUE = 1
SURGICAL_EXTRACTION_COLORS: frozenset[str] = frozenset({"B"})

FLOWERING_LUMBERKNOT_NAME = "Flowering Lumberknot"
FLOWERING_LUMBERKNOT_ORACLE_ID = "97e0190d-a9a5-432d-9694-7576477bf65e"
FLOWERING_LUMBERKNOT_TEMPLATE_ID = "flowering-lumberknot-soulbond-attack-block-gate-v1"
FLOWERING_LUMBERKNOT_OP = "flowering_lumberknot_soulbond_attack_block_gate"
FLOWERING_LUMBERKNOT_HANDLER_ID = "choice.soulbond_attack_block_gate.flowering_lumberknot.v1"
FLOWERING_LUMBERKNOT_CAPABILITY = "static.combat.attack_block_gate_paired_with_soulbond"
FLOWERING_LUMBERKNOT_EVENT = "soulbond_attack_block_gate.flowering_lumberknot.evaluated"
FLOWERING_LUMBERKNOT_STATS_KEY = "flowering_lumberknot_gate_records"
FLOWERING_LUMBERKNOT_VALID_ACTIONS: frozenset[str] = frozenset(
    {"declare_attack", "declare_block", "post_declaration_check"}
)

GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_OPS: frozenset[str] = frozenset(
    {
        SURGICAL_EXTRACTION_OP,
        FLOWERING_LUMBERKNOT_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SurgicalExtractionIntent:
    """Intent for Surgical Extraction: exile any number of cards with the same
    name as the targeted nonbasic land card from its owner's graveyard, hand,
    and library, then that player shuffles their library.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    target_owner: str = ""
    target_name: str = ""
    selected_refs: tuple[str, ...] = ()
    fizzled: bool = False
    phyrexian_payment_mode: str = "mana"


@dataclass(frozen=True)
class FloweringLumberknotGateIntent:
    """Intent for evaluating Flowering Lumberknot's static attack/block gate:
    it can't attack or block unless it is paired with a creature with soulbond
    at the moment attackers or blockers are declared.
    """

    controller: str
    source_ref: str
    action_type: str = "declare_attack"
    partner_ref: str = ""
    paired: bool = False
    partner_has_soulbond: bool = False
    allowed: bool = False
    reason: str = ""


GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_INTENT_TYPES: tuple[type, ...] = (
    SurgicalExtractionIntent,
    FloweringLumberknotGateIntent,
)


# ---------------------------------------------------------------------------
# Shared card/zone helpers
# ---------------------------------------------------------------------------


def _card_name(host: Any, card: Any) -> str:
    if card is None:
        return ""
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                n = data.get("name")
                if isinstance(n, str) and n.strip():
                    return n.strip()
        except Exception:
            pass
    for attr in ("printed_name", "name"):
        val = getattr(card, attr, None)
        if isinstance(val, str) and val.strip():
            return val.strip()
    rec = _card_record_for(host, card)
    if rec is not None:
        rn = getattr(rec, "name", None)
        if isinstance(rn, str) and rn.strip():
            return rn.strip()
    return ""


def _resolve_card_from_zone_entry(state: Any, entry: Any) -> Any | None:
    if entry is None:
        return None
    if not isinstance(entry, str):
        return entry
    cards = getattr(state, "cards", None) or {}
    if entry in cards:
        return cards[entry]
    for card in cards.values():
        if str(getattr(card, "ref", "") or "") == entry:
            return card
        if str(getattr(card, "object_id", "") or "") == entry:
            return card
    return None


def _card_in_player_zone(state: Any, player_id: str, zone_name: str, card: Any) -> bool:
    players = getattr(state, "players", None) or {}
    pstate = players.get(player_id)
    if pstate is None:
        return False
    zones = getattr(pstate, "zones", None) or {}
    zone_list = zones.get(zone_name) or []
    cid = str(getattr(card, "object_id", "") or "")
    cref = str(getattr(card, "ref", "") or "")
    for entry in zone_list:
        if entry is card:
            return True
        if isinstance(entry, str) and (entry == cid or entry == cref):
            return True
        if not isinstance(entry, str):
            eid = str(getattr(entry, "object_id", "") or "")
            eref = str(getattr(entry, "ref", "") or "")
            if (cid and eid == cid) or (cref and eref == cref):
                return True
    return False


def _card_zone_owner(state: Any, card: Any) -> tuple[str, str]:
    """Return ``(owner_player_id, zone_name)`` if card is found in any player's
    zone, else ``("", "")``.
    """
    players = getattr(state, "players", None) or {}
    for pid, pstate in players.items():
        zones = getattr(pstate, "zones", None) or {}
        for zname in ("graveyard", "hand", "library", "exile", "battlefield"):
            if _card_in_player_zone(state, str(pid), zname, card):
                return str(pid), zname
    return "", str(getattr(card, "zone", "") or "")


def _safe_type_parts(host: Any, card: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host, card)
    if not tl:
        rec = _card_record_for(host, card)
        if rec is not None:
            tl = str(getattr(rec, "type_line", "") or "")
    if not tl:
        tl = str(getattr(card, "type_line", "") or "")
    parts_fn = getattr(host, "_type_parts", None)
    if callable(parts_fn):
        try:
            res = parts_fn(tl)
            if isinstance(res, tuple) and len(res) == 3:
                return frozenset(res[0]), frozenset(res[1]), frozenset(res[2])
        except Exception:
            pass
    types, subtypes, supertypes = type_parts(tl)
    return frozenset(types), frozenset(subtypes), frozenset(supertypes)


# ---------------------------------------------------------------------------
# Surgical Extraction helpers
# ---------------------------------------------------------------------------


def is_basic_land_card(host: Any, card: Any) -> bool:
    """Return True iff ``card`` has both the Basic supertype and Land type."""
    if card is None:
        return False
    types, _subtypes, supertypes = _safe_type_parts(host, card)
    return "basic" in supertypes and "land" in types


def is_legal_surgical_extraction_target(host: Any, card_ref: str) -> bool:
    """Return True iff ``card_ref`` refers to a card currently in a graveyard
    that is not a basic land card.
    """
    state = _resolve_state(host)
    if state is None or not card_ref:
        return False
    card = _card_by_ref(host, card_ref)
    if card is None:
        return False
    owner_id, zone_name = _card_zone_owner(state, card)
    if not owner_id or zone_name != "graveyard":
        return False
    return not is_basic_land_card(host, card)


def legal_surgical_extraction_target_refs(host: Any) -> tuple[str, ...]:
    """Return all legal target card refs in any player's graveyard (excluding
    basic land cards).
    """
    state = _resolve_state(host)
    if state is None:
        return ()
    players = getattr(state, "players", None) or {}
    refs: list[str] = []
    seen: set[str] = set()
    for pid, pstate in players.items():
        zones = getattr(pstate, "zones", None) or {}
        for entry in zones.get("graveyard") or ():
            card = _resolve_card_from_zone_entry(state, entry)
            if card is None:
                continue
            ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
            if not ref or ref in seen:
                continue
            if not is_basic_land_card(host, card):
                seen.add(ref)
                refs.append(ref)
    return tuple(refs)


def matching_copy_refs_in_owner_zones(
    host: Any,
    owner_id: str,
    target_name: str,
) -> tuple[str, ...]:
    """Return all card refs in ``owner_id``'s graveyard, hand, and library
    whose exact name matches ``target_name``.
    """
    state = _resolve_state(host)
    if state is None or not owner_id or not target_name:
        return ()
    players = getattr(state, "players", None) or {}
    pstate = players.get(owner_id)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    matched: list[str] = []
    seen: set[str] = set()
    for zname in SURGICAL_EXTRACTION_SEARCH_ZONES:
        for entry in zones.get(zname) or ():
            card = _resolve_card_from_zone_entry(state, entry)
            if card is None:
                continue
            if _card_name(host, card) != target_name:
                continue
            ref = str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")
            if ref and ref not in seen:
                seen.add(ref)
                matched.append(ref)
    return tuple(matched)


def can_pay_phyrexian_black_with_life(host: Any, player_id: str) -> bool:
    """Ruling 2011-06-01: If you're at 1 life or less, you can't pay 2 life."""
    state = _resolve_state(host)
    if state is None or not player_id:
        return False
    pstate = (getattr(state, "players", None) or {}).get(player_id)
    if pstate is None:
        return False
    life = int(getattr(pstate, "life", 0))
    return life >= SURGICAL_EXTRACTION_PHYREXIAN_LIFE_COST


def validate_phyrexian_payment_mode(host: Any, player_id: str, mode: str) -> str:
    """Validate payment choice for {B/P}: either 'mana' ({B}) or 'life' (2 life).
    Rejects 'life' if the player has 1 life or less.
    """
    norm = str(mode or "mana").strip().casefold()
    if norm not in ("mana", "life"):
        raise SemanticNodeError(
            f"{SURGICAL_EXTRACTION_NAME}: invalid Phyrexian payment mode {mode!r}; expected 'mana' or 'life'"
        )
    if norm == "life" and not can_pay_phyrexian_black_with_life(host, player_id):
        raise SemanticNodeError(
            f"{SURGICAL_EXTRACTION_NAME}: player {player_id!r} cannot pay 2 life with 1 or less life"
        )
    return norm


def surgical_extraction_mana_value() -> int:
    """Ruling 2011-06-01: Each Phyrexian mana symbol counts as 1 for mana value."""
    return SURGICAL_EXTRACTION_MANA_VALUE


def surgical_extraction_colors() -> frozenset[str]:
    """Ruling 2011-06-01: A card with {B/P} in its mana cost is black regardless
    of how the cost was paid.
    """
    return SURGICAL_EXTRACTION_COLORS


def _shuffle_library_deterministic(host: Any, state: Any, player_id: str, source_ref: str) -> None:
    pstate = (getattr(state, "players", None) or {}).get(player_id)
    if pstate is None:
        return
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library")
    if not isinstance(library, list):
        return
    if len(library) > 1:
        host_rng = getattr(host, "rng", None)
        if host_rng is not None and hasattr(host_rng, "shuffle"):
            host_rng.shuffle(library)
        else:
            seed_material = f"{player_id}:{source_ref}:{len(library)}:{','.join(str(x) for x in library)}"
            digest = hashlib.sha256(seed_material.encode("utf-8")).digest()
            seed_int = int.from_bytes(digest[:8], "big")
            random.Random(seed_int).shuffle(library)
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    stats["library_shuffle_count"] = int(stats.get("library_shuffle_count", 0)) + 1


def _find_card_for_owner_zone(state: Any, owner_id: str, ref: str) -> tuple[Any | None, str]:
    pstate = (getattr(state, "players", None) or {}).get(owner_id)
    if pstate is None:
        return None, ""
    zones = getattr(pstate, "zones", None) or {}
    for zname in SURGICAL_EXTRACTION_SEARCH_ZONES:
        for entry in zones.get(zname) or ():
            card = _resolve_card_from_zone_entry(state, entry)
            if card is None:
                continue
            cref = str(getattr(card, "ref", "") or "")
            cid = str(getattr(card, "object_id", "") or "")
            if ref and (cref == ref or cid == ref):
                return card, zname
    return None, ""


# ---------------------------------------------------------------------------
# Flowering Lumberknot / Soulbond helpers
# ---------------------------------------------------------------------------


def _card_is_on_battlefield(state: Any, card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    zone = str(getattr(card, "zone", "") or "").casefold()
    if zone == "battlefield":
        return True
    players = getattr(state, "players", None) or {}
    for pid in players:
        if _card_in_player_zone(state, str(pid), "battlefield", card):
            return True
    return False


def _card_is_creature(host: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _subtypes, _supertypes = _safe_type_parts(host, card)
    return "creature" in types


def _collect_card_keywords(host: Any, card: Any) -> set[str]:
    kws: set[str] = set()
    # Check explicit suppression flags first (e.g., partner lost soulbond).
    if bool(getattr(card, "abilities_removed", False)) or bool(
        getattr(card, "soulbond_suppressed", False)
    ):
        return kws
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("abilities_removed", False)) or bool(ann.get("soulbond_suppressed", False)):
            return kws
        ann_removed = ann.get("removed_keywords") or ()
        removed_set = {str(x).strip().casefold() for x in ann_removed}
        for k in ann.get("granted_keywords") or ():
            ks = str(k).strip().casefold()
            if ks and ks not in removed_set:
                kws.add(ks)
    else:
        removed_set = set()
    card_removed = getattr(card, "removed_keywords", None) or ()
    removed_set |= {str(x).strip().casefold() for x in card_removed}

    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                for k in data.get("keywords") or ():
                    ks = str(k).strip().casefold()
                    if ks and ks not in removed_set:
                        kws.add(ks)
        except Exception:
            pass
    for attr in ("keywords", "granted_keywords"):
        raw = getattr(card, attr, None)
        if raw:
            for k in raw:
                ks = str(k).strip().casefold()
                if ks and ks not in removed_set:
                    kws.add(ks)
    if not kws:
        rec = _card_record_for(host, card)
        if rec is not None:
            for k in getattr(rec, "keywords", None) or ():
                ks = str(k).strip().casefold()
                if ks and ks not in removed_set:
                    kws.add(ks)
    return kws


def card_has_soulbond(host: Any, card: Any) -> bool:
    """Return True iff ``card`` currently has the soulbond keyword ability
    (respecting ability removal such as losing soulbond).
    """
    if card is None:
        return False
    return "soulbond" in _collect_card_keywords(host, card)


def find_soulbond_partner(host: Any, source_card: Any) -> Any | None:
    """Locate the battlefield creature currently paired with ``source_card``
    via Soulbond. Returns ``None`` if unpaired or if the partner left the
    battlefield or phased out.
    """
    state = _resolve_state(host)
    if state is None or source_card is None:
        return None
    src_ref = str(getattr(source_card, "ref", "") or "")
    src_oid = str(getattr(source_card, "object_id", "") or "")
    src_controller = _card_controller(source_card)

    def _resolve_partner_id(candidate_id: str) -> Any | None:
        if not candidate_id or candidate_id == src_ref or candidate_id == src_oid:
            return None
        partner = _card_by_ref(host, candidate_id)
        if partner is None:
            partner = _resolve_card_from_zone_entry(state, candidate_id)
        if partner is None:
            return None
        if not _card_is_on_battlefield(state, partner):
            return None
        if not _card_is_creature(host, partner):
            return None
        return partner

    # 1. Check GameState.soulbond_pairs (real engine SoulbondPair records).
    for pair in getattr(state, "soulbond_pairs", None) or ():
        first = getattr(pair, "first", None)
        second = getattr(pair, "second", None)
        if first is None or second is None:
            continue
        f_oid = str(getattr(getattr(first, "identity", None), "object_id", "") or "")
        s_oid = str(getattr(getattr(second, "identity", None), "object_id", "") or "")
        if src_oid and f_oid == src_oid:
            p = _resolve_partner_id(s_oid)
            if p is not None:
                return p
        elif src_oid and s_oid == src_oid:
            p = _resolve_partner_id(f_oid)
            if p is not None:
                return p

    # 2. Check direct pairing attribute on the card instance (if set by runtime/tests).
    for attr in ("paired_with", "soulbond_partner_ref", "soulbond_partner_id"):
        val = getattr(source_card, attr, None)
        if isinstance(val, str) and val.strip():
            p = _resolve_partner_id(val.strip())
            if p is not None:
                return p

    # 3. Check PlayerState.stats["soulbond_pairs"] records.
    if src_controller:
        pstate = (getattr(state, "players", None) or {}).get(src_controller)
        stats = getattr(pstate, "stats", None) if pstate is not None else None
        if isinstance(stats, Mapping):
            for rec in stats.get("soulbond_pairs") or ():
                if not isinstance(rec, Mapping):
                    continue
                if not bool(rec.get("active", True)):
                    continue
                a = str(rec.get("first_ref") or rec.get("first") or "")
                b = str(rec.get("second_ref") or rec.get("second") or "")
                if a in (src_ref, src_oid) and a:
                    p = _resolve_partner_id(b)
                    if p is not None:
                        return p
                elif b in (src_ref, src_oid) and b:
                    p = _resolve_partner_id(a)
                    if p is not None:
                        return p
    return None


def evaluate_lumberknot_gate(
    host: Any,
    source_card: Any,
    *,
    action_type: str = "declare_attack",
) -> tuple[bool, str, str, bool, bool]:
    """Evaluate Flowering Lumberknot's restriction.

    Returns ``(allowed, reason, partner_ref, paired, partner_has_soulbond)``.

    Rulings enforced:
    - 2012-05-01 (a): Checked only when attackers or blockers are declared.
      After that point (``action_type == "post_declaration_check"``), becoming
      unpaired does NOT remove it from combat.
    - 2012-05-01 (b): If the creature Flowering Lumberknot is paired with
      loses soulbond, Flowering Lumberknot REMAINS paired (``paired=True``)
      but CANNOT attack or block (``partner_has_soulbond=False, allowed=False``).
    """
    norm_action = str(action_type or "declare_attack").strip().casefold()
    if norm_action not in FLOWERING_LUMBERKNOT_VALID_ACTIONS:
        raise SemanticNodeError(
            f"{FLOWERING_LUMBERKNOT_NAME}: invalid action_type {action_type!r}"
        )
    partner = find_soulbond_partner(host, source_card)
    paired = partner is not None
    partner_ref = (
        str(getattr(partner, "ref", "") or getattr(partner, "object_id", "") or "")
        if partner is not None
        else ""
    )
    has_sb = card_has_soulbond(host, partner) if partner is not None else False

    if norm_action == "post_declaration_check":
        return True, "already_declared_remains_in_combat", partner_ref, paired, has_sb
    if not paired:
        return False, "not_paired", "", False, False
    if not has_sb:
        return False, "partner_lacks_soulbond", partner_ref, True, False
    return True, "paired_with_soulbond_creature", partner_ref, True, True


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_surgical_extraction(sink: Any, intent: SurgicalExtractionIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{SURGICAL_EXTRACTION_NAME}: missing game state")
    players = getattr(state, "players", None) or {}
    controller_state = players.get(intent.controller)
    if controller_state is None:
        raise SemanticNodeError(
            f"{SURGICAL_EXTRACTION_NAME}: unknown controller {intent.controller!r}"
        )

    if intent.fizzled:
        record = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "target_owner": intent.target_owner,
            "target_name": intent.target_name,
            "exiled_refs": (),
            "exiled_from_zones": {},
            "shuffled": False,
            "fizzled": True,
            "phyrexian_payment_mode": intent.phyrexian_payment_mode,
        }
        _ensure_stats_list(controller_state, SURGICAL_EXTRACTION_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            SURGICAL_EXTRACTION_EVENT,
            f"{SURGICAL_EXTRACTION_NAME} fizzled; no search or shuffle occurred.",
            record,
        )
        return record

    owner_id = intent.target_owner
    owner_state = players.get(owner_id)
    if owner_state is None:
        raise SemanticNodeError(
            f"{SURGICAL_EXTRACTION_NAME}: unknown target owner {owner_id!r}"
        )
    owner_zones = getattr(owner_state, "zones", None)
    if not isinstance(owner_zones, dict):
        raise SemanticNodeError(
            f"{SURGICAL_EXTRACTION_NAME}: owner {owner_id!r} missing zones dict"
        )
    exile_zone = owner_zones.setdefault("exile", [])

    exiled_refs: list[str] = []
    exiled_from_zones: dict[str, str] = {}
    seen: set[str] = set()
    for ref in intent.selected_refs:
        if not ref or ref in seen:
            continue
        seen.add(ref)
        card, origin_zone = _find_card_for_owner_zone(state, owner_id, ref)
        if card is None:
            raise SemanticNodeError(
                f"{SURGICAL_EXTRACTION_NAME}: selected card {ref!r} not found in "
                f"{owner_id!r}'s graveyard, hand, or library"
            )
        actual_name = _card_name(sink, card)
        if actual_name != intent.target_name:
            raise SemanticNodeError(
                f"{SURGICAL_EXTRACTION_NAME}: selected card {ref!r} has name "
                f"{actual_name!r}, expected {intent.target_name!r}"
            )
        cid = str(getattr(card, "object_id", "") or getattr(card, "ref", "") or ref)
        _remove_from_all_zones(state, cid)
        if ref and ref != cid:
            _remove_from_all_zones(state, ref)
        if cid not in exile_zone:
            exile_zone.append(cid)
        try:
            card.zone = "exile"
        except Exception:
            pass
        exiled_refs.append(ref)
        exiled_from_zones[ref] = origin_zone

    # Always shuffle the owner's library if the spell resolved (even if 0 cards exiled).
    _shuffle_library_deterministic(sink, state, owner_id, intent.source_ref)

    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_owner": owner_id,
        "target_name": intent.target_name,
        "exiled_refs": tuple(exiled_refs),
        "exiled_from_zones": exiled_from_zones,
        "shuffled": True,
        "fizzled": False,
        "phyrexian_payment_mode": intent.phyrexian_payment_mode,
    }
    _ensure_stats_list(controller_state, SURGICAL_EXTRACTION_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        SURGICAL_EXTRACTION_EVENT,
        f"{SURGICAL_EXTRACTION_NAME} exiled {len(exiled_refs)} copy/copies of "
        f"{intent.target_name!r} and {owner_id} shuffled.",
        record,
    )
    return record


def _execute_flowering_lumberknot_gate(
    sink: Any,
    intent: FloweringLumberknotGateIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{FLOWERING_LUMBERKNOT_NAME}: missing game state")
    players = getattr(state, "players", None) or {}
    controller_state = players.get(intent.controller)
    if controller_state is None:
        raise SemanticNodeError(
            f"{FLOWERING_LUMBERKNOT_NAME}: unknown controller {intent.controller!r}"
        )
    record = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "action_type": intent.action_type,
        "partner_ref": intent.partner_ref,
        "paired": intent.paired,
        "partner_has_soulbond": intent.partner_has_soulbond,
        "allowed": intent.allowed,
        "reason": intent.reason,
    }
    _ensure_stats_list(controller_state, FLOWERING_LUMBERKNOT_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        FLOWERING_LUMBERKNOT_EVENT,
        f"{FLOWERING_LUMBERKNOT_NAME} ({intent.action_type}): "
        f"{'allowed' if intent.allowed else 'denied'} ({intent.reason}).",
        record,
    )
    return record


def execute_graveyard_named_copy_exile_and_soulbond_attack_block_gate_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    if isinstance(intent, SurgicalExtractionIntent):
        return _execute_surgical_extraction(sink, intent)
    if isinstance(intent, FloweringLumberknotGateIntent):
        return _execute_flowering_lumberknot_gate(sink, intent)
    raise SemanticNodeError(
        f"Unsupported intent type for graveyard_named_copy_exile_and_soulbond_attack_block_gate: "
        f"{type(intent).__name__}"
    )


def bind_graveyard_named_copy_exile_and_soulbond_attack_block_gate_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind stack-item context into raw effect mappings for Surgical Extraction
    and Flowering Lumberknot.
    """
    op = raw_effect.get("op")
    if op not in GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_OPS:
        return None
    bound = dict(raw_effect)
    controller = getattr(item, "controller", None) or bound.get("player") or ""
    if controller:
        bound["player"] = str(controller)
    source_ref = ""
    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        source_ref = str(item_ctx.get("source_ref") or "")
    if not source_ref:
        source_ref = str(getattr(item, "ref", "") or getattr(item, "source_object_id", "") or "")
    if source_ref and not bound.get("source_ref"):
        bound["source_ref"] = source_ref
    if op == SURGICAL_EXTRACTION_OP:
        targets = getattr(item, "targets", None) or ()
        if targets and not bound.get("target_ref"):
            bound["target_ref"] = str(targets[0])
    return bound


__all__ = [
    "FLOWERING_LUMBERKNOT_CAPABILITY",
    "FLOWERING_LUMBERKNOT_EVENT",
    "FLOWERING_LUMBERKNOT_HANDLER_ID",
    "FLOWERING_LUMBERKNOT_NAME",
    "FLOWERING_LUMBERKNOT_OP",
    "FLOWERING_LUMBERKNOT_ORACLE_ID",
    "FLOWERING_LUMBERKNOT_STATS_KEY",
    "FLOWERING_LUMBERKNOT_TEMPLATE_ID",
    "FLOWERING_LUMBERKNOT_VALID_ACTIONS",
    "FloweringLumberknotGateIntent",
    "GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_INTENT_TYPES",
    "GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_OPS",
    "SURGICAL_EXTRACTION_CAPABILITY",
    "SURGICAL_EXTRACTION_COLORS",
    "SURGICAL_EXTRACTION_EVENT",
    "SURGICAL_EXTRACTION_HANDLER_ID",
    "SURGICAL_EXTRACTION_MANA_VALUE",
    "SURGICAL_EXTRACTION_NAME",
    "SURGICAL_EXTRACTION_OP",
    "SURGICAL_EXTRACTION_ORACLE_ID",
    "SURGICAL_EXTRACTION_PHYREXIAN_LIFE_COST",
    "SURGICAL_EXTRACTION_SEARCH_ZONES",
    "SURGICAL_EXTRACTION_STATS_KEY",
    "SURGICAL_EXTRACTION_TEMPLATE_ID",
    "SurgicalExtractionIntent",
    "bind_graveyard_named_copy_exile_and_soulbond_attack_block_gate_effect",
    "can_pay_phyrexian_black_with_life",
    "card_has_soulbond",
    "evaluate_lumberknot_gate",
    "execute_graveyard_named_copy_exile_and_soulbond_attack_block_gate_intent",
    "find_soulbond_partner",
    "is_basic_land_card",
    "is_legal_surgical_extraction_target",
    "legal_surgical_extraction_target_refs",
    "matching_copy_refs_in_owner_zones",
    "surgical_extraction_colors",
    "surgical_extraction_mana_value",
    "validate_phyrexian_payment_mode",
]
