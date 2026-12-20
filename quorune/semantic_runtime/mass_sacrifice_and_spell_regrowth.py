"""Semantic runtime handlers for mass non-Eldrazi sacrifice token generation
(Emrakul's Evangel) and dual-type spell regrowth with discard and self-exile
(Shreds of Sanity).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..entity_models import CardInstance
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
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

EMRAKULS_EVANGEL_NAME = "Emrakul's Evangel"
EMRAKULS_EVANGEL_ORACLE_ID = "99eb572b-85b1-4d78-aea8-4400a5b7e508"
EMRAKULS_EVANGEL_TEMPLATE_ID = "emrakuls-evangel-mass-sacrifice-tokens-v1"
EMRAKULS_EVANGEL_OP = "emrakuls_evangel_mass_sacrifice_tokens"
EMRAKULS_EVANGEL_HANDLER_ID = "choice.mass_sacrifice.emrakuls_evangel.v1"
EMRAKULS_EVANGEL_CAPABILITY = (
    "activated.sacrifice.self_and_any_non_eldrazi_create_eldrazi_horror_tokens"
)
EMRAKULS_EVANGEL_EVENT = "mass_sacrifice.emrakuls_evangel.resolved"
EMRAKULS_EVANGEL_STATS_KEY = "emrakuls_evangel_records"

SHREDS_OF_SANITY_NAME = "Shreds of Sanity"
SHREDS_OF_SANITY_ORACLE_ID = "6eaa343d-0097-4f05-80ab-deb016d4e15e"
SHREDS_OF_SANITY_TEMPLATE_ID = "shreds-of-sanity-regrow-discard-exile-v1"
SHREDS_OF_SANITY_OP = "shreds_of_sanity_regrow_discard_exile"
SHREDS_OF_SANITY_HANDLER_ID = "choice.spell_regrowth.shreds_of_sanity.v1"
SHREDS_OF_SANITY_CAPABILITY = (
    "spell.graveyard_return.up_to_one_instant_and_sorcery_discard_exile_self"
)
SHREDS_OF_SANITY_EVENT = "spell_regrowth.shreds_of_sanity.resolved"
SHREDS_OF_SANITY_STATS_KEY = "shreds_of_sanity_records"

MASS_SACRIFICE_AND_SPELL_REGROWTH_OPS: frozenset[str] = frozenset(
    {
        EMRAKULS_EVANGEL_OP,
        SHREDS_OF_SANITY_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EmrakulsEvangelSacrificeTokensIntent:
    """Intent for Emrakul's Evangel: tap, sacrifice self and N other non-Eldrazi
    creatures, then create (self + N) 3/2 colorless Eldrazi Horror tokens.
    """

    controller: str
    source_ref: str
    additional_sacrifice_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class ShredsOfSanityIntent:
    """Intent for Shreds of Sanity: return up to one target instant and up to one
    target sorcery from controller's graveyard to hand, discard a card, and exile
    Shreds of Sanity (unless all chosen targets became illegal).
    """

    controller: str
    source_ref: str
    instant_target_ref: str = ""
    sorcery_target_ref: str = ""
    discard_ref: str = ""
    had_targets: bool = False
    fizzled: bool = False


MASS_SACRIFICE_AND_SPELL_REGROWTH_INTENT_TYPES: tuple[type[Any], ...] = (
    EmrakulsEvangelSacrificeTokensIntent,
    ShredsOfSanityIntent,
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


def _card_type_line_and_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        rec = _card_record_for(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(x).casefold() for x in supertypes),
            frozenset(str(x).casefold() for x in types),
            frozenset(str(x).casefold() for x in subtypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        types_raw = ann.get("types") or ()
        subtypes_raw = ann.get("subtypes") or ()
        supertypes_raw = ann.get("supertypes") or ()
        return (
            frozenset(str(x).casefold() for x in supertypes_raw),
            frozenset(str(x).casefold() for x in types_raw),
            frozenset(str(x).casefold() for x in subtypes_raw),
        )
    return frozenset(), frozenset(), frozenset()


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    _supertypes, types, _subtypes = _card_type_line_and_parts(host_or_query, card)
    return "creature" in types


def is_eldrazi(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    _supertypes, _types, subtypes = _card_type_line_and_parts(host_or_query, card)
    return "eldrazi" in subtypes


def is_non_eldrazi_creature_controlled_by(
    host_or_query: Any,
    card: Any,
    controller: str,
) -> bool:
    if not is_creature_on_battlefield(host_or_query, card):
        return False
    if _card_controller(card) != controller:
        return False
    return not is_eldrazi(host_or_query, card)


def legal_other_non_eldrazi_creature_refs(
    host_or_query: Any,
    controller: str,
    source_ref: str,
) -> tuple[str, ...]:
    """Return sorted refs of other non-Eldrazi creatures on the battlefield
    controlled by ``controller`` (excluding ``source_ref``).
    """
    source_card = _card_by_ref(host_or_query, source_ref) if source_ref else None
    source_oid = str(getattr(source_card, "object_id", "") or "")
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        oid = str(getattr(card, "object_id", "") or "")
        if not ref or ref in seen:
            continue
        if (source_ref and ref == source_ref) or (source_oid and oid == source_oid):
            continue
        if is_non_eldrazi_creature_controlled_by(host_or_query, card, controller):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def is_graveyard_card_owned_by(card: Any, owner: str) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "graveyard":
        return False
    return _card_owner(card) == owner


def is_instant_card(host_or_query: Any, card: Any) -> bool:
    _supertypes, types, _subtypes = _card_type_line_and_parts(host_or_query, card)
    return "instant" in types


def is_sorcery_card(host_or_query: Any, card: Any) -> bool:
    _supertypes, types, _subtypes = _card_type_line_and_parts(host_or_query, card)
    return "sorcery" in types


def legal_graveyard_instant_refs(host_or_query: Any, owner: str) -> tuple[str, ...]:
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_graveyard_card_owned_by(card, owner) and is_instant_card(host_or_query, card):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def legal_graveyard_sorcery_refs(host_or_query: Any, owner: str) -> tuple[str, ...]:
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_graveyard_card_owned_by(card, owner) and is_sorcery_card(host_or_query, card):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def hand_refs_for(host_or_query: Any, player: str) -> tuple[str, ...]:
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if str(getattr(card, "zone", "") or "") == "hand" and _card_owner(card) == player:
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


# ---------------------------------------------------------------------------
# Zone mutation helpers
# ---------------------------------------------------------------------------


def _move_card_to_zone(state: Any, card: Any, zone: str, *, owner_zone: bool = True) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if oid:
        _remove_from_all_zones(state, oid)
    card.zone = zone
    if zone == "battlefield":
        ctrl = _card_controller(card)
        pstate = (getattr(state, "players", None) or {}).get(ctrl)
        zone_list = getattr(pstate, "battlefield", None) if pstate is not None else None
        if isinstance(zone_list, list) and oid and oid not in zone_list:
            zone_list.append(oid)
        bf_list = getattr(state, "battlefield", None)
        if isinstance(bf_list, list) and oid and oid not in bf_list:
            bf_list.append(oid)
    elif owner_zone:
        owner = _card_owner(card)
        pstate = (getattr(state, "players", None) or {}).get(owner)
        zone_list = getattr(pstate, zone, None) if pstate is not None else None
        if isinstance(zone_list, list) and oid and oid not in zone_list:
            zone_list.append(oid)
        global_list = getattr(state, zone, None)
        if isinstance(global_list, list) and oid and oid not in global_list:
            global_list.append(oid)
    else:
        global_list = getattr(state, zone, None)
        if isinstance(global_list, list) and oid and oid not in global_list:
            global_list.append(oid)


def _create_eldrazi_horror_token(state: Any, controller: str, index: int) -> CardInstance:
    cards = getattr(state, "cards", None)
    seq = len(cards) + 1 if isinstance(cards, (dict, list, tuple)) else index + 1
    oid = f"tok-eldrazi-horror-{seq}-{index}"
    ref = f"tok-eldrazi-horror-{seq}-{index}"
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=f"token:eldrazi-horror:3-2:{seq}:{index}",
        printed_name="Eldrazi Horror",
        marked_damage=0,
        annotations={
            "is_token": True,
            "token": True,
            "type_line": "Creature — Eldrazi Horror",
            "types": ["Creature"],
            "subtypes": ["Eldrazi", "Horror"],
            "colors": [],
            "power": 3,
            "toughness": 2,
            "printed_power": "3",
            "printed_toughness": "2",
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    if isinstance(cards, dict):
        cards[oid] = token
    pstate = (getattr(state, "players", None) or {}).get(controller)
    bf_list = getattr(pstate, "battlefield", None) if pstate is not None else None
    if isinstance(bf_list, list) and oid not in bf_list:
        bf_list.append(oid)
    global_bf = getattr(state, "battlefield", None)
    if isinstance(global_bf, list) and oid not in global_bf:
        global_bf.append(oid)
    return token


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_emrakuls_evangel(
    sink: Any,
    intent: EmrakulsEvangelSacrificeTokensIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    sacrificed_refs: list[str] = []
    seen_oids: set[str] = set()

    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    if source_card is not None:
        if hasattr(source_card, "tapped"):
            source_card.tapped = True
        if (
            str(getattr(source_card, "zone", "") or "") == "battlefield"
            and _card_controller(source_card) == intent.controller
        ):
            _move_card_to_zone(state, source_card, "graveyard", owner_zone=True)
            seen_oids.add(str(getattr(source_card, "object_id", "") or ""))
            sacrificed_refs.append(intent.source_ref)

    for ref in intent.additional_sacrifice_refs:
        if not ref:
            continue
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        oid = str(getattr(card, "object_id", "") or "")
        if oid in seen_oids:
            continue
        if not is_non_eldrazi_creature_controlled_by(sink, card, intent.controller):
            continue
        _move_card_to_zone(state, card, "graveyard", owner_zone=True)
        seen_oids.add(oid)
        sacrificed_refs.append(ref)

    created_token_refs: list[str] = []
    for idx in range(len(sacrificed_refs)):
        token = _create_eldrazi_horror_token(state, intent.controller, idx)
        created_token_refs.append(token.ref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "sacrificed_refs": sacrificed_refs,
        "sacrificed_count": len(sacrificed_refs),
        "created_token_refs": created_token_refs,
        "created_token_count": len(created_token_refs),
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, EMRAKULS_EVANGEL_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        EMRAKULS_EVANGEL_EVENT,
        f"{EMRAKULS_EVANGEL_NAME}: sacrificed {len(sacrificed_refs)} creature(s), created {len(created_token_refs)} Eldrazi Horror token(s)",
        details,
    )
    return intent.controller, details


def _execute_shreds_of_sanity(
    sink: Any,
    intent: ShredsOfSanityIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    declared_instant = str(intent.instant_target_ref or "")
    declared_sorcery = str(intent.sorcery_target_ref or "")
    had_targets = bool(intent.had_targets or declared_instant or declared_sorcery)

    legal_targets: list[Any] = []
    seen_oids: set[str] = set()

    if declared_instant:
        inst_card = _card_by_ref(sink, declared_instant)
        if (
            inst_card is not None
            and is_graveyard_card_owned_by(inst_card, intent.controller)
            and is_instant_card(sink, inst_card)
        ):
            oid = str(getattr(inst_card, "object_id", "") or "")
            if oid not in seen_oids:
                seen_oids.add(oid)
                legal_targets.append(inst_card)

    if declared_sorcery:
        sorc_card = _card_by_ref(sink, declared_sorcery)
        if (
            sorc_card is not None
            and is_graveyard_card_owned_by(sorc_card, intent.controller)
            and is_sorcery_card(sink, sorc_card)
        ):
            oid = str(getattr(sorc_card, "object_id", "") or "")
            if oid not in seen_oids:
                seen_oids.add(oid)
                legal_targets.append(sorc_card)

    fizzled = bool(intent.fizzled or (had_targets and not legal_targets))
    returned_refs: list[str] = []
    discarded_ref = ""
    exiled_self = False

    if not fizzled:
        for card in legal_targets:
            _move_card_to_zone(state, card, "hand", owner_zone=True)
            returned_refs.append(str(getattr(card, "ref", "") or ""))

        if intent.discard_ref:
            discard_card = _card_by_ref(sink, intent.discard_ref)
            if (
                discard_card is not None
                and str(getattr(discard_card, "zone", "") or "") == "hand"
                and _card_owner(discard_card) == intent.controller
            ):
                _move_card_to_zone(state, discard_card, "graveyard", owner_zone=True)
                discarded_ref = intent.discard_ref

        source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
        if source_card is not None:
            _move_card_to_zone(state, source_card, "exile", owner_zone=True)
            exiled_self = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "instant_target_ref": declared_instant,
        "sorcery_target_ref": declared_sorcery,
        "had_targets": had_targets,
        "fizzled": fizzled,
        "returned_refs": returned_refs,
        "discarded_ref": discarded_ref,
        "exiled_self": exiled_self,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, SHREDS_OF_SANITY_STATS_KEY).append(dict(details))
    reason = "fizzled_all_targets_illegal" if fizzled else "resolved"
    _log_event(
        sink,
        intent.controller,
        SHREDS_OF_SANITY_EVENT,
        f"{SHREDS_OF_SANITY_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_mass_sacrifice_and_spell_regrowth_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, EmrakulsEvangelSacrificeTokensIntent):
        return _execute_emrakuls_evangel(sink, intent)
    if isinstance(intent, ShredsOfSanityIntent):
        return _execute_shreds_of_sanity(sink, intent)
    raise TypeError(
        f"Unsupported mass_sacrifice_and_spell_regrowth intent: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_mass_sacrifice_and_spell_regrowth_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in MASS_SACRIFICE_AND_SPELL_REGROWTH_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == EMRAKULS_EVANGEL_OP:
        if (
            isinstance(item_ctx, Mapping)
            and "additional_sacrifice_refs" not in bound
            and "additional_sacrifice_refs" in item_ctx
        ):
            bound["additional_sacrifice_refs"] = list(item_ctx["additional_sacrifice_refs"])
    elif op == SHREDS_OF_SANITY_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "instant_target_ref",
                "sorcery_target_ref",
                "discard_ref",
                "had_targets",
                "targets_explicit",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    return bound


__all__: Sequence[str] = (
    "EMRAKULS_EVANGEL_CAPABILITY",
    "EMRAKULS_EVANGEL_EVENT",
    "EMRAKULS_EVANGEL_HANDLER_ID",
    "EMRAKULS_EVANGEL_NAME",
    "EMRAKULS_EVANGEL_OP",
    "EMRAKULS_EVANGEL_ORACLE_ID",
    "EMRAKULS_EVANGEL_STATS_KEY",
    "EMRAKULS_EVANGEL_TEMPLATE_ID",
    "EmrakulsEvangelSacrificeTokensIntent",
    "MASS_SACRIFICE_AND_SPELL_REGROWTH_INTENT_TYPES",
    "MASS_SACRIFICE_AND_SPELL_REGROWTH_OPS",
    "SHREDS_OF_SANITY_CAPABILITY",
    "SHREDS_OF_SANITY_EVENT",
    "SHREDS_OF_SANITY_HANDLER_ID",
    "SHREDS_OF_SANITY_NAME",
    "SHREDS_OF_SANITY_OP",
    "SHREDS_OF_SANITY_ORACLE_ID",
    "SHREDS_OF_SANITY_STATS_KEY",
    "SHREDS_OF_SANITY_TEMPLATE_ID",
    "ShredsOfSanityIntent",
    "bind_mass_sacrifice_and_spell_regrowth_effect",
    "execute_mass_sacrifice_and_spell_regrowth_intent",
    "hand_refs_for",
    "is_creature_on_battlefield",
    "is_eldrazi",
    "is_graveyard_card_owned_by",
    "is_instant_card",
    "is_non_eldrazi_creature_controlled_by",
    "is_sorcery_card",
    "legal_graveyard_instant_refs",
    "legal_graveyard_sorcery_refs",
    "legal_other_non_eldrazi_creature_refs",
)
