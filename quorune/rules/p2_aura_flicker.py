from __future__ import annotations

"""Isolated typed helpers for P2 shared-mechanic family ``p2-aura-flick``.

Covers five cards from the candidate287 catalog (Aura flicker/enchant +
imprint/end-step token):

1. Flickerform (``e5345c28-7046-4ff3-a5d6-eeb7a0fb230b``)
   Enchant creature
   {2}{W}{W}: Exile enchanted creature and all Auras attached to it. At the
   beginning of the next end step, return that card to the battlefield under
   its owner's control. If you do, return the other cards exiled this way to
   the battlefield under their owners' control attached to that creature.

2. Shifting Shadow (``564b1253-2e1f-46c5-b5ae-3932127ca614``)
   Enchant creature
   Enchanted creature has haste and "At the beginning of your upkeep, destroy
   this creature. Reveal cards from the top of your library until you reveal a
   creature card. Put that card onto the battlefield and attach Shifting Shadow
   to it, then put all other cards revealed this way on the bottom of your
   library in a random order."

3. Songbirds' Blessing (``2598294c-a9a7-4bef-a562-23f297a80536``)
   Enchant creature
   Whenever enchanted creature attacks, reveal cards from the top of your
   library until you reveal an Aura card. You may put that card onto the
   battlefield. If you don't, put it into your hand. Put the rest on the bottom
   of your library in a random order.

4. Rite of the Raging Storm (``984f92dd-cb9b-4421-a8e6-75bfe566be10``, #198)
   Creatures named Lightning Rager can't attack you or planeswalkers you control.
   At the beginning of each player's upkeep, that player creates a 5/1 red
   Elemental creature token named Lightning Rager. It has trample, haste, and
   "At the beginning of the end step, sacrifice this token."

5. Mimic Vat (``6ebdc9f3-6b23-4716-8011-48f00d7e30c8``, #200)
   Imprint — Whenever a nontoken creature dies, you may exile that card. If you
   do, return each other card exiled with this artifact to its owner's graveyard.
   {3}, {T}: Create a token that's a copy of a card exiled with this artifact.
   It gains haste. Exile it at the beginning of the next end step.

This module makes zero edits to locked files (``capability-registry.json``,
``capability-evidence.json``, ``rules/conformance-reviews/*.json``, ``engine.py``,
``oracle_ir.py``, ``casting/commit.py``, or ``rw-303-514`` Aura files). Minimal
wiring hooks are documented in ``p2_aura_flicker_hook_spec()``.
"""

from dataclasses import dataclass, field
import hashlib
import json
import random
from typing import Any, Mapping, Sequence


# ---------------------------------------------------------------------------
# Catalog identity & capability constants (verified against candidate287 DB)
# ---------------------------------------------------------------------------

FLICKERFORM_ORACLE_ID = "e5345c28-7046-4ff3-a5d6-eeb7a0fb230b"
FLICKERFORM_NAME = "Flickerform"
FLICKERFORM_CAPABILITY = "zone.exile.flicker_enchanted_with_auras_delayed_return"

SHIFTING_SHADOW_ORACLE_ID = "564b1253-2e1f-46c5-b5ae-3932127ca614"
SHIFTING_SHADOW_NAME = "Shifting Shadow"
SHIFTING_SHADOW_CAPABILITY = "aura.grant.upkeep_destroy_reveal_creature_reattach"

SONGBIRDS_BLESSING_ORACLE_ID = "2598294c-a9a7-4bef-a562-23f297a80536"
SONGBIRDS_BLESSING_NAME = "Songbirds' Blessing"
SONGBIRDS_BLESSING_CAPABILITY = "aura.trigger.attack_reveal_aura_put_or_hand"

RITE_OF_THE_RAGING_STORM_ORACLE_ID = "984f92dd-cb9b-4421-a8e6-75bfe566be10"
RITE_OF_THE_RAGING_STORM_NAME = "Rite of the Raging Storm"
RITE_OF_THE_RAGING_STORM_CAPABILITY = "combat.restriction.named_token_and_each_upkeep_create"
LIGHTNING_RAGER_TOKEN_NAME = "Lightning Rager"

MIMIC_VAT_ORACLE_ID = "6ebdc9f3-6b23-4716-8011-48f00d7e30c8"
MIMIC_VAT_NAME = "Mimic Vat"
MIMIC_VAT_CAPABILITY = "zone.exile.imprint_death_swap_and_delayed_exile_token_copy"
MIMIC_VAT_IMPRINT_PAIR = "mimic_vat:imprint"

FAMILY_ID = "p2-aura-flick"

P2_AURA_FLICKER_ORACLE_IDS: dict[str, str] = {
    FLICKERFORM_NAME: FLICKERFORM_ORACLE_ID,
    SHIFTING_SHADOW_NAME: SHIFTING_SHADOW_ORACLE_ID,
    SONGBIRDS_BLESSING_NAME: SONGBIRDS_BLESSING_ORACLE_ID,
    RITE_OF_THE_RAGING_STORM_NAME: RITE_OF_THE_RAGING_STORM_ORACLE_ID,
    MIMIC_VAT_NAME: MIMIC_VAT_ORACLE_ID,
}

P2_AURA_FLICKER_CAPABILITIES: dict[str, str] = {
    FLICKERFORM_NAME: FLICKERFORM_CAPABILITY,
    SHIFTING_SHADOW_NAME: SHIFTING_SHADOW_CAPABILITY,
    SONGBIRDS_BLESSING_NAME: SONGBIRDS_BLESSING_CAPABILITY,
    RITE_OF_THE_RAGING_STORM_NAME: RITE_OF_THE_RAGING_STORM_CAPABILITY,
    MIMIC_VAT_NAME: MIMIC_VAT_CAPABILITY,
}

_NONPERMANENT_TYPES = frozenset({"instant", "sorcery"})
_PROTECTION_COLOR_WORD = {
    "W": "white",
    "U": "blue",
    "B": "black",
    "R": "red",
    "G": "green",
}


# ---------------------------------------------------------------------------
# Generic safe card / state inspection helpers
# ---------------------------------------------------------------------------


def _card_record(host: Any, card: Any) -> Any | None:
    fn = getattr(host, "card_record", None)
    if callable(fn):
        return fn(card)
    return None


def _card_oracle_id(host: Any, card: Any) -> str:
    oid = getattr(card, "oracle_id", None)
    if oid:
        return str(oid)
    rec = _card_record(host, card)
    if rec is not None and getattr(rec, "oracle_id", None):
        return str(rec.oracle_id)
    return ""


def _card_name(host: Any, card: Any) -> str:
    effective_fn = getattr(host, "_effective_card_data", None)
    if callable(effective_fn):
        data = effective_fn(card)
        if isinstance(data, Mapping) and data.get("name"):
            return str(data["name"])
    name = getattr(card, "name", None)
    if name:
        return str(name)
    rec = _card_record(host, card)
    if rec is not None and getattr(rec, "name", None):
        return str(rec.name)
    return ""


def _card_type_line(host: Any, card: Any) -> str:
    effective_fn = getattr(host, "_effective_card_data", None)
    if callable(effective_fn):
        data = effective_fn(card)
        if isinstance(data, Mapping) and data.get("type_line"):
            return str(data["type_line"])
    tl = getattr(card, "type_line", None)
    if tl:
        return str(tl)
    rec = _card_record(host, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    return ""


def _card_mana_cost(host: Any, card: Any) -> str:
    effective_fn = getattr(host, "_effective_card_data", None)
    if callable(effective_fn):
        data = effective_fn(card)
        if isinstance(data, Mapping) and data.get("mana_cost") is not None:
            return str(data["mana_cost"])
    mc = getattr(card, "mana_cost", None)
    if mc is not None:
        return str(mc)
    rec = _card_record(host, card)
    if rec is not None and getattr(rec, "mana_cost", None) is not None:
        return str(rec.mana_cost)
    return ""


def _card_colors(host: Any, card: Any) -> frozenset[str]:
    effective_fn = getattr(host, "_effective_card_data", None)
    if callable(effective_fn):
        data = effective_fn(card)
        if isinstance(data, Mapping) and data.get("colors") is not None:
            return frozenset(str(c).upper() for c in data["colors"])
    colors = getattr(card, "colors", None)
    if colors is not None:
        return frozenset(str(c).upper() for c in colors)
    mc = _card_mana_cost(host, card)
    inferred = {ch for ch in _PROTECTION_COLOR_WORD if f"{{{ch}}}" in mc}
    return frozenset(inferred)


def _card_keywords(host: Any, card: Any) -> frozenset[str]:
    kws: set[str] = set()
    raw = getattr(card, "keywords", None)
    if raw:
        kws.update(str(k).casefold() for k in raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        granted = ann.get("granted_keywords")
        if granted:
            kws.update(str(k).casefold() for k in granted)
    return frozenset(kws)


def _parse_type_parts(host: Any, type_line: str) -> tuple[set[str], set[str], set[str]]:
    type_parts_fn = getattr(host, "_type_parts", None)
    if callable(type_parts_fn):
        types, subtypes, supertypes = type_parts_fn(type_line)
        return (
            {str(t).casefold() for t in types},
            {str(s).casefold() for s in subtypes},
            {str(p).casefold() for p in supertypes},
        )
    parts = type_line.split("—", 1) if "—" in type_line else type_line.split("-", 1)
    left = {w.casefold() for w in parts[0].split() if w}
    right = {w.casefold() for w in parts[1].split() if w} if len(parts) > 1 else set()
    supertypes = left & {"basic", "legendary", "ongoing", "snow", "world"}
    types = left - supertypes
    return types, right, supertypes


def _is_aura(host: Any, card: Any) -> bool:
    types, subtypes, _ = _parse_type_parts(host, _card_type_line(host, card))
    return "aura" in subtypes or ("enchantment" in types and "aura" in _card_type_line(host, card).casefold())


def _is_creature(host: Any, card: Any) -> bool:
    types, _, _ = _parse_type_parts(host, _card_type_line(host, card))
    return "creature" in types


def _is_nonpermanent_card(host: Any, card: Any) -> bool:
    types, _, _ = _parse_type_parts(host, _card_type_line(host, card))
    return bool(types) and types.issubset(_NONPERMANENT_TYPES)


def _has_protection_from(host: Any, target: Any, source: Any) -> bool:
    kws = _card_keywords(host, target)
    source_colors = _card_colors(host, source)
    source_types, _, _ = _parse_type_parts(host, _card_type_line(host, source))
    for code, word in _PROTECTION_COLOR_WORD.items():
        if code in source_colors and f"protection from {word}" in kws:
            return True
    for t in source_types:
        if f"protection from {t}" in kws:
            return True
    if "protection from everything" in kws:
        return True
    return False


def _enchant_restriction(host: Any, aura: Any) -> str:
    """Return the normalized 'enchant <what>' restriction for an Aura."""
    ann = getattr(aura, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("enchant_restriction"):
        return str(ann["enchant_restriction"]).strip().casefold()
    oracle = str(getattr(aura, "oracle_text", "") or "")
    for line in oracle.splitlines():
        stripped = line.strip()
        if stripped.casefold().startswith("enchant "):
            return stripped[8:].strip().casefold()
    return "creature"


def can_aura_legally_attach(host: Any, aura: Any, target: Any) -> bool:
    """Check whether ``aura`` can legally enchant battlefield permanent ``target``.

    Does NOT check hexproof/shroud because attaching via Flickerform / Shifting
    Shadow / Songbirds' Blessing does not target (CR 303.4f).
    """
    if target is None or target.zone != "battlefield" or getattr(target, "phased_out", False):
        return False
    if _has_protection_from(host, target, aura):
        return False
    restriction = _enchant_restriction(host, aura)
    target_types, target_subtypes, _ = _parse_type_parts(host, _card_type_line(host, target))
    if restriction in ("permanent", "any permanent"):
        return True
    if restriction == "creature":
        return "creature" in target_types
    if restriction == "artifact":
        return "artifact" in target_types
    if restriction == "enchantment":
        return "enchantment" in target_types
    if restriction == "land":
        return "land" in target_types
    if restriction == "planeswalker":
        return "planeswalker" in target_types
    if restriction == "nonland permanent":
        return "land" not in target_types
    if restriction == "creature or planeswalker":
        return "creature" in target_types or "planeswalker" in target_types
    if restriction == "artifact or creature":
        return "artifact" in target_types or "creature" in target_types
    if restriction == "artifact or enchantment":
        return "artifact" in target_types or "enchantment" in target_types
    if restriction in target_types or restriction in target_subtypes:
        return True
    return False


def _move_card(host: Any, card: Any, *, to_zone: str, to_player: str | None = None, controller: str | None = None) -> None:
    """Move ``card`` between zone lists on ``host.state`` cleanly."""
    owner_seat = to_player or card.owner
    # Remove from old zone list across all players (handles cross-controller battlefield moves)
    for player in host.state.players.values():
        zone_list = player.zones.get(card.zone)
        if zone_list is not None and card.object_id in zone_list:
            zone_list.remove(card.object_id)
    dest_seat = controller if (to_zone == "battlefield" and controller is not None) else owner_seat
    dest_player = host.state.players[dest_seat]
    dest_list = dest_player.zones.setdefault(to_zone, [])
    if card.object_id not in dest_list:
        dest_list.append(card.object_id)
    card.zone = to_zone
    if to_zone == "battlefield" and controller is not None:
        card.controller = controller
    else:
        card.controller = card.owner
    if to_zone != "battlefield":
        ann = getattr(card, "annotations", None)
        if isinstance(ann, dict):
            ann.pop("attached_to", None)


def _deterministic_shuffle(items: Sequence[str], *, seed_key: str) -> tuple[str, ...]:
    """Deterministically shuffle ``items`` using a SHA-256 derived PRNG seed."""
    digest = hashlib.sha256(seed_key.encode("utf-8")).digest()
    seed_int = int.from_bytes(digest[:8], "big")
    rng = random.Random(seed_int)
    ordered = list(items)
    rng.shuffle(ordered)
    return tuple(ordered)


def _attached_auras(host: Any, target_object_id: str) -> tuple[Any, ...]:
    """Return all live, unphased Auras currently attached to ``target_object_id``."""
    found: list[Any] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, Mapping):
            continue
        if ann.get("attached_to") == target_object_id and (
            _is_aura(host, card)
            or "bestow" in _card_keywords(host, card)
            or bool(ann.get("is_bestowed"))
        ):
            found.append(card)
    found.sort(key=lambda c: (c.owner, c.logical_object_id, c.object_id))
    return tuple(found)


def _next_token_id(host: Any, prefix: str) -> str:
    seq = int(getattr(host.state, "token_sequence", 0)) + 1
    setattr(host.state, "token_sequence", seq)
    return f"{prefix}-{seq}"


def _active_sources_by_oracle(host: Any, seat: str | None, oracle_id: str) -> tuple[Any, ...]:
    seats = (seat,) if seat is not None else tuple(sorted(host.state.players.keys()))
    found: list[Any] = []
    for s in seats:
        player = host.state.players.get(s)
        if player is None or not player.in_game:
            continue
        for oid in player.zones.get("battlefield", ()):
            card = host.state.cards.get(oid)
            if (
                card is None
                or card.zone != "battlefield"
                or getattr(card, "phased_out", False)
                or card.controller != s
                or _card_oracle_id(host, card) != oracle_id
            ):
                continue
            found.append(card)
    found.sort(key=lambda c: (c.controller, c.logical_object_id, c.object_id))
    return tuple(found)


def _is_active_end_step(state: Any) -> bool:
    return (
        getattr(state, "phase", None) == "ending"
        and getattr(state, "step", None) == "end_step"
    )


# ---------------------------------------------------------------------------
# 1. Flickerform
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FlickerformDelayedReturn:
    """One-shot next-end-step return record created by Flickerform."""

    trigger_id: str
    source_object_id: str
    source_logical_object_id: str
    activator: str
    enchanted_object_id: str
    enchanted_logical_object_id: str
    enchanted_owner: str
    enchanted_was_token: bool
    aura_entries: tuple[tuple[str, str, str], ...]  # (object_id, logical_object_id, owner)
    created_turn: int
    created_during_end_step: bool
    resolved: bool = False


@dataclass(frozen=True, slots=True)
class FlickerformExileResult:
    exiled_creature_id: str
    exiled_aura_ids: tuple[str, ...]
    delayed_return: FlickerformDelayedReturn


@dataclass(frozen=True, slots=True)
class FlickerformReturnResult:
    returned_creature_id: str | None
    returned_attached_aura_ids: tuple[str, ...]
    returned_unattached_aura_ids: tuple[str, ...]
    remained_exiled_aura_ids: tuple[str, ...]


def activate_flickerform(host: Any, source_card: Any) -> FlickerformExileResult | None:
    """Resolve Flickerform's ``{2}{W}{W}`` activated ability.

    Exiles the enchanted creature and all Auras attached to it (excluding
    non-Aura attachments like Equipment). Schedules a one-shot delayed return
    at the beginning of the next end step.
    """
    if (
        source_card is None
        or source_card.zone != "battlefield"
        or getattr(source_card, "phased_out", False)
        or _card_oracle_id(host, source_card) != FLICKERFORM_ORACLE_ID
    ):
        return None
    ann = getattr(source_card, "annotations", None)
    enchanted_id = ann.get("attached_to") if isinstance(ann, Mapping) else None
    if not enchanted_id:
        return None
    enchanted = host.state.cards.get(enchanted_id)
    if enchanted is None or enchanted.zone != "battlefield" or getattr(enchanted, "phased_out", False):
        return None

    auras = _attached_auras(host, enchanted.object_id)
    was_token = bool(getattr(enchanted, "is_token", False) or not getattr(enchanted, "is_card_object", True))
    aura_entries: list[tuple[str, str, str]] = []

    # Exile enchanted creature first (if token, remove from battlefield and mark ceased)
    if was_token:
        for player in host.state.players.values():
            bf = player.zones.get("battlefield")
            if bf is not None and enchanted.object_id in bf:
                bf.remove(enchanted.object_id)
        enchanted.zone = "ceased"
    else:
        _move_card(host, enchanted, to_zone="exile", to_player=enchanted.owner)

    exiled_aura_ids: list[str] = []
    for aura in auras:
        aura_is_token = bool(getattr(aura, "is_token", False) or not getattr(aura, "is_card_object", True))
        if aura_is_token:
            for player in host.state.players.values():
                bf = player.zones.get("battlefield")
                if bf is not None and aura.object_id in bf:
                    bf.remove(aura.object_id)
            aura.zone = "ceased"
            continue
        _move_card(host, aura, to_zone="exile", to_player=aura.owner)
        exiled_aura_ids.append(aura.object_id)
        aura_entries.append((aura.object_id, aura.logical_object_id, aura.owner))

    trigger_id = f"flickerform-return:{source_card.logical_object_id}:{host.state.turn_sequence}:{enchanted.logical_object_id}"
    delayed = FlickerformDelayedReturn(
        trigger_id=trigger_id,
        source_object_id=source_card.object_id,
        source_logical_object_id=source_card.logical_object_id,
        activator=source_card.controller,
        enchanted_object_id=enchanted.object_id,
        enchanted_logical_object_id=enchanted.logical_object_id,
        enchanted_owner=enchanted.owner,
        enchanted_was_token=was_token,
        aura_entries=tuple(aura_entries),
        created_turn=host.state.turn_sequence,
        created_during_end_step=_is_active_end_step(host.state),
    )
    return FlickerformExileResult(
        exiled_creature_id=enchanted.object_id,
        exiled_aura_ids=tuple(exiled_aura_ids),
        delayed_return=delayed,
    )


def resolve_flickerform_delayed_return(
    host: Any,
    delayed: FlickerformDelayedReturn,
    *,
    is_next_end_step: bool = True,
) -> FlickerformReturnResult:
    """Resolve Flickerform's delayed end-step return trigger.

    Rules enforced:
    - If the enchanted object was a token (or is no longer in exile with the
      same ``logical_object_id``), nothing returns; all Auras remain exiled.
    - The formerly enchanted card returns first under its owner's control,
      regardless of whether it is still a creature.
    - Each exiled Aura card returns under its owner's control attached to that
      permanent ONLY if it can legally enchant it; otherwise it remains exiled.
    - Bestow/Licid cards (annotated ``returns_unattached_as_creature`` or with
      ``bestow`` keyword) return unattached as creatures.
    """
    if delayed.resolved or not is_next_end_step:
        return FlickerformReturnResult(None, (), (), tuple(e[0] for e in delayed.aura_entries))

    if delayed.created_during_end_step and host.state.turn_sequence == delayed.created_turn:
        # Must wait for the *following* turn's end step.
        return FlickerformReturnResult(None, (), (), tuple(e[0] for e in delayed.aura_entries))

    if delayed.enchanted_was_token:
        return FlickerformReturnResult(None, (), (), tuple(e[0] for e in delayed.aura_entries))

    creature = host.state.cards.get(delayed.enchanted_object_id)
    if (
        creature is None
        or creature.zone != "exile"
        or creature.logical_object_id != delayed.enchanted_logical_object_id
    ):
        return FlickerformReturnResult(None, (), (), tuple(e[0] for e in delayed.aura_entries))

    owner_player = host.state.players.get(delayed.enchanted_owner)
    if owner_player is None or not owner_player.in_game:
        return FlickerformReturnResult(None, (), (), tuple(e[0] for e in delayed.aura_entries))

    # Return the previously enchanted card first under its owner's control.
    _move_card(host, creature, to_zone="battlefield", controller=delayed.enchanted_owner)

    attached_ids: list[str] = []
    unattached_ids: list[str] = []
    remained_exiled_ids: list[str] = []

    for aura_oid, aura_lid, aura_owner in delayed.aura_entries:
        aura = host.state.cards.get(aura_oid)
        if aura is None or aura.zone != "exile" or aura.logical_object_id != aura_lid:
            remained_exiled_ids.append(aura_oid)
            continue
        aura_owner_player = host.state.players.get(aura_owner)
        if aura_owner_player is None or not aura_owner_player.in_game:
            remained_exiled_ids.append(aura_oid)
            continue
        kws = _card_keywords(host, aura)
        ann = getattr(aura, "annotations", None)
        is_bestow_or_licid = (
            "bestow" in kws
            or "licid" in kws
            or (isinstance(ann, Mapping) and bool(ann.get("returns_unattached_as_creature")))
        )
        if is_bestow_or_licid:
            _move_card(host, aura, to_zone="battlefield", controller=aura_owner)
            if isinstance(aura.annotations, dict):
                aura.annotations.pop("attached_to", None)
            unattached_ids.append(aura_oid)
            continue

        if can_aura_legally_attach(host, aura, creature):
            _move_card(host, aura, to_zone="battlefield", controller=aura_owner)
            if isinstance(aura.annotations, dict):
                aura.annotations["attached_to"] = creature.object_id
            attached_ids.append(aura_oid)
        else:
            # Per ruling 2005-10-01: Auras that can't legally enchant it remain exiled.
            remained_exiled_ids.append(aura_oid)

    return FlickerformReturnResult(
        returned_creature_id=creature.object_id,
        returned_attached_aura_ids=tuple(attached_ids),
        returned_unattached_aura_ids=tuple(unattached_ids),
        remained_exiled_aura_ids=tuple(remained_ids if (remained_ids := remained_exiled_ids) else ()),
    )


# ---------------------------------------------------------------------------
# 2. Shifting Shadow
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShiftingShadowResult:
    creature_controller: str
    destroyed_creature_id: str | None
    revealed_card_ids: tuple[str, ...]
    put_onto_battlefield_id: str | None
    attached_shifting_shadow: bool
    shifting_shadow_pending_sba_graveyard: bool
    bottomed_card_ids: tuple[str, ...]


def shifting_shadow_granted_keywords(host: Any, creature: Any) -> frozenset[str]:
    """Return ``{'haste'}`` when an active Shifting Shadow enchants ``creature``."""
    if creature is None or creature.zone != "battlefield" or getattr(creature, "phased_out", False):
        return frozenset()
    for aura in _attached_auras(host, creature.object_id):
        if _card_oracle_id(host, aura) == SHIFTING_SHADOW_ORACLE_ID:
            return frozenset({"haste"})
    return frozenset()


def resolve_shifting_shadow_upkeep(
    host: Any,
    aura_object_id: str,
    aura_logical_object_id: str,
    enchanted_creature_id: str,
    creature_controller: str,
    *,
    seed_salt: str = "",
) -> ShiftingShadowResult:
    """Resolve the upkeep trigger granted by Shifting Shadow to the enchanted creature.

    Because the trigger is granted to the enchanted creature, ``creature_controller``
    is the player who destroys the creature, reveals from their own library, and
    puts the revealed creature card onto the battlefield under their control.
    """
    player = host.state.players.get(creature_controller)
    if player is None or not player.in_game:
        return ShiftingShadowResult(creature_controller, None, (), None, False, False, ())

    # 1. Destroy the enchanted creature if still present and not indestructible.
    destroyed_id: str | None = None
    enchanted = host.state.cards.get(enchanted_creature_id)
    if (
        enchanted is not None
        and enchanted.zone == "battlefield"
        and not getattr(enchanted, "phased_out", False)
    ):
        kws = _card_keywords(host, enchanted)
        if "indestructible" not in kws:
            if getattr(enchanted, "is_token", False) or not getattr(enchanted, "is_card_object", True):
                for p in host.state.players.values():
                    bf = p.zones.get("battlefield")
                    if bf is not None and enchanted.object_id in bf:
                        bf.remove(enchanted.object_id)
                enchanted.zone = "ceased"
            else:
                _move_card(host, enchanted, to_zone="graveyard", to_player=enchanted.owner)
            destroyed_id = enchanted.object_id

    # 2. Reveal from top of creature_controller's library until a creature card.
    library = player.zones.setdefault("library", [])
    revealed: list[str] = []
    found_creature: Any | None = None
    others: list[str] = []
    while library:
        top_id = library.pop()
        top_card = host.state.cards[top_id]
        revealed.append(top_id)
        if _is_creature(host, top_card):
            found_creature = top_card
            break
        others.append(top_id)

    # 3. Put creature onto battlefield & attempt to attach Shifting Shadow.
    aura = host.state.cards.get(aura_object_id)
    aura_live = (
        aura is not None
        and aura.zone == "battlefield"
        and not getattr(aura, "phased_out", False)
        and aura.logical_object_id == aura_logical_object_id
        and _card_oracle_id(host, aura) == SHIFTING_SHADOW_ORACLE_ID
    )

    put_id: str | None = None
    attached = False
    pending_sba = False
    if found_creature is not None:
        found_creature.zone = "battlefield"
        found_creature.controller = creature_controller
        bf = player.zones.setdefault("battlefield", [])
        if found_creature.object_id not in bf:
            bf.append(found_creature.object_id)
        put_id = found_creature.object_id
        if aura_live:
            if can_aura_legally_attach(host, aura, found_creature):
                if isinstance(aura.annotations, dict):
                    aura.annotations["attached_to"] = found_creature.object_id
                attached = True
            else:
                if isinstance(aura.annotations, dict):
                    aura.annotations.pop("attached_to", None)
                pending_sba = True
    else:
        if aura_live:
            if isinstance(aura.annotations, dict):
                aura.annotations.pop("attached_to", None)
            pending_sba = True

    # 4. Put all other revealed cards on the bottom in deterministic random order.
    seed_key = (
        f"shifting_shadow:{host.state.turn_sequence}:{aura_logical_object_id}:"
        f"{creature_controller}:{seed_salt}:{','.join(sorted(others))}"
    )
    bottomed = _deterministic_shuffle(others, seed_key=seed_key)
    # In this engine, library[-1] is the top and library[0] is the bottom.
    player.zones["library"] = list(bottomed) + list(library)

    return ShiftingShadowResult(
        creature_controller=creature_controller,
        destroyed_creature_id=destroyed_id,
        revealed_card_ids=tuple(revealed),
        put_onto_battlefield_id=put_id,
        attached_shifting_shadow=attached,
        shifting_shadow_pending_sba_graveyard=pending_sba,
        bottomed_card_ids=bottomed,
    )


# ---------------------------------------------------------------------------
# 3. Songbirds' Blessing
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SongbirdsBlessingResult:
    aura_controller: str
    revealed_card_ids: tuple[str, ...]
    found_aura_id: str | None
    destination: str | None  # "battlefield", "hand", or None
    attached_to_id: str | None
    bottomed_card_ids: tuple[str, ...]


def resolve_songbirds_blessing_attack(
    host: Any,
    blessing_card: Any,
    *,
    put_on_battlefield: bool = True,
    attach_target_id: str | None = None,
    seed_salt: str = "",
) -> SongbirdsBlessingResult | None:
    """Resolve Songbirds' Blessing's attack trigger.

    Unlike Shifting Shadow, the triggered ability belongs to Songbirds'
    Blessing's controller (``blessing_card.controller``).
    Putting the revealed Aura onto the battlefield does NOT target, so it may
    attach to a permanent with hexproof or shroud, provided it satisfies the
    Aura's ``enchant`` restriction and has no protection from the Aura.
    """
    if (
        blessing_card is None
        or _card_oracle_id(host, blessing_card) != SONGBIRDS_BLESSING_ORACLE_ID
    ):
        return None
    controller = blessing_card.controller
    player = host.state.players.get(controller)
    if player is None or not player.in_game:
        return None

    library = player.zones.setdefault("library", [])
    revealed: list[str] = []
    found_aura: Any | None = None
    others: list[str] = []
    while library:
        top_id = library.pop()
        top_card = host.state.cards[top_id]
        revealed.append(top_id)
        if _is_aura(host, top_card):
            found_aura = top_card
            break
        others.append(top_id)

    destination: str | None = None
    attached_to_id: str | None = None
    if found_aura is not None:
        chosen_target = host.state.cards.get(attach_target_id) if attach_target_id else None
        if put_on_battlefield and chosen_target is None:
            # Find deterministic first legal permanent if caller didn't specify one.
            candidates = [
                c for c in host.state.cards.values()
                if can_aura_legally_attach(host, found_aura, c)
            ]
            candidates.sort(key=lambda c: (c.controller, c.logical_object_id, c.object_id))
            chosen_target = candidates[0] if candidates else None

        if put_on_battlefield and chosen_target is not None and can_aura_legally_attach(host, found_aura, chosen_target):
            found_aura.zone = "battlefield"
            found_aura.controller = controller
            bf = player.zones.setdefault("battlefield", [])
            if found_aura.object_id not in bf:
                bf.append(found_aura.object_id)
            if isinstance(found_aura.annotations, dict):
                found_aura.annotations["attached_to"] = chosen_target.object_id
            destination = "battlefield"
            attached_to_id = chosen_target.object_id
        else:
            # Per ruling 2023-09-01: if declined or can't legally attach, put into hand.
            found_aura.zone = "hand"
            found_aura.controller = found_aura.owner
            hand = player.zones.setdefault("hand", [])
            if found_aura.object_id not in hand:
                hand.append(found_aura.object_id)
            destination = "hand"

    seed_key = (
        f"songbirds_blessing:{host.state.turn_sequence}:{blessing_card.logical_object_id}:"
        f"{controller}:{seed_salt}:{','.join(sorted(others))}"
    )
    bottomed = _deterministic_shuffle(others, seed_key=seed_key)
    player.zones["library"] = list(bottomed) + list(library)

    return SongbirdsBlessingResult(
        aura_controller=controller,
        revealed_card_ids=tuple(revealed),
        found_aura_id=found_aura.object_id if found_aura is not None else None,
        destination=destination,
        attached_to_id=attached_to_id,
        bottomed_card_ids=bottomed,
    )


# ---------------------------------------------------------------------------
# 4. Rite of the Raging Storm (#198)
# ---------------------------------------------------------------------------


def can_attack_defender_under_rite(
    host: Any,
    attacker: Any,
    defender_seat: str,
    defender_planeswalker: Any | None = None,
) -> bool:
    """Return False if an active Rite of the Raging Storm blocks this attack.

    Per oracle text and ruling 2015-11-04:
    - Applies to ANY creature named ``Lightning Rager`` (token or nontoken).
    - Blocks attacking the Rite controller or planeswalkers they control.
    - Stops applying immediately if Rite leaves the battlefield or phases out.
    """
    if attacker is None or _card_name(host, attacker) != LIGHTNING_RAGER_TOKEN_NAME:
        return True
    protected_seat = defender_planeswalker.controller if defender_planeswalker is not None else defender_seat
    if _active_sources_by_oracle(host, protected_seat, RITE_OF_THE_RAGING_STORM_ORACLE_ID):
        return False
    return True


def create_lightning_rager_token(host: Any, seat: str, card_cls: type | None = None) -> Any | None:
    """Create a 5/1 red Elemental creature token named ``Lightning Rager``.

    Has trample, haste, and "At the beginning of the end step, sacrifice this token."
    Returns None if ``seat`` is not in the game.
    """
    player = host.state.players.get(seat)
    if player is None or not player.in_game:
        return None
    token_id = _next_token_id(host, "tok-lightning-rager")
    if card_cls is None:
        # Reuse an existing card object's class if available.
        sample = next(iter(host.state.cards.values()), None)
        if sample is None:
            raise ValueError("card_cls is required when state.cards is empty")
        card_cls = type(sample)
    token = card_cls(
        object_id=token_id,
        ref=token_id,
        logical_object_id=f"log-{token_id}",
        owner=seat,
        controller=seat,
        zone="battlefield",
        name=LIGHTNING_RAGER_TOKEN_NAME,
        type_line="Creature — Elemental",
        mana_cost="",
        power=5,
        toughness=1,
        colors=("R",),
        keywords=("trample", "haste"),
        is_token=True,
        is_card_object=False,
        annotations={
            "end_step_sacrifice": True,
            "created_by_oracle_id": RITE_OF_THE_RAGING_STORM_ORACLE_ID,
        },
    )
    host.state.cards[token_id] = token
    player.zones.setdefault("battlefield", []).append(token_id)
    return token


def resolve_rite_end_step_sacrifices(host: Any) -> tuple[str, ...]:
    """Sacrifice all battlefield Lightning Rager tokens carrying ``end_step_sacrifice``."""
    sacrificed: list[str] = []
    for card in sorted(host.state.cards.values(), key=lambda c: (c.controller, c.logical_object_id, c.object_id)):
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, Mapping) or not ann.get("end_step_sacrifice"):
            continue
        if not getattr(card, "is_token", False):
            continue
        for player in host.state.players.values():
            bf = player.zones.get("battlefield")
            if bf is not None and card.object_id in bf:
                bf.remove(card.object_id)
        card.zone = "ceased"
        sacrificed.append(card.object_id)
    return tuple(sacrificed)


# ---------------------------------------------------------------------------
# 5. Mimic Vat (#200)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MimicVatDelayedExile:
    """One-shot next-end-step exile trigger for a Mimic Vat token copy."""

    trigger_id: str
    token_object_id: str
    token_logical_object_id: str
    created_turn: int
    created_during_end_step: bool


@dataclass(frozen=True, slots=True)
class MimicVatImprintResult:
    imprinted_card_id: str | None
    returned_to_graveyard_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MimicVatActivationResult:
    token_id: str | None
    copied_card_id: str | None
    delayed_exile: MimicVatDelayedExile | None


def _mimic_vat_imprinted_ids(vat_card: Any) -> list[str]:
    ann = vat_card.annotations
    raw = ann.get("imprinted_cards")
    if isinstance(raw, list):
        return list(raw)
    if isinstance(raw, tuple):
        return list(raw)
    return []


def resolve_mimic_vat_imprint(
    host: Any,
    vat_card: Any,
    dying_card: Any,
    *,
    exile_card: bool = True,
) -> MimicVatImprintResult:
    """Resolve Mimic Vat's imprint trigger when a nontoken creature dies.

    Per rulings (2011-01-01, 2016-07-13, 2018-07-13):
    - Triggers for nontoken creatures put into ANY graveyard from the battlefield.
    - Exiling is optional; declining or missing the card leaves existing imprints intact.
    - Exiling a new card returns each previously imprinted card to its OWNER's graveyard.
    """
    if (
        vat_card is None
        or _card_oracle_id(host, vat_card) != MIMIC_VAT_ORACLE_ID
        or not exile_card
        or dying_card is None
        or getattr(dying_card, "is_token", False)
        or not getattr(dying_card, "is_card_object", True)
        or dying_card.zone != "graveyard"
    ):
        return MimicVatImprintResult(None, ())

    previous_ids = _mimic_vat_imprinted_ids(vat_card)
    returned: list[str] = []
    for old_id in previous_ids:
        old_card = host.state.cards.get(old_id)
        if old_card is not None and old_card.zone == "exile":
            _move_card(host, old_card, to_zone="graveyard", to_player=old_card.owner)
            returned.append(old_id)

    _move_card(host, dying_card, to_zone="exile", to_player=dying_card.owner)
    vat_card.annotations["imprinted_cards"] = [dying_card.object_id]
    if isinstance(dying_card.annotations, dict):
        dying_card.annotations["exiled_with_source"] = vat_card.logical_object_id
        dying_card.annotations["imprint_pair"] = MIMIC_VAT_IMPRINT_PAIR

    return MimicVatImprintResult(
        imprinted_card_id=dying_card.object_id,
        returned_to_graveyard_ids=tuple(returned),
    )


def resolve_mimic_vat_activate(
    host: Any,
    vat_card: Any,
    *,
    activator: str | None = None,
    chosen_imprint_id: str | None = None,
    card_cls: type | None = None,
) -> MimicVatActivationResult:
    """Resolve Mimic Vat's ``{3}, {T}`` activated ability at resolution time.

    Rules enforced:
    - May be activated with no card imprinted; resolves doing nothing.
    - Reads whatever card is currently exiled with Mimic Vat at resolution time.
    - If the chosen imprinted card is a nonpermanent (instant/sorcery), no token
      is created (ruling 2018-07-13).
    - If the imprinted card has ``{X}`` in its mana cost, X is treated as 0.
    - Token gains ``haste`` (even if noncreature) and schedules a one-shot
      delayed exile trigger at the beginning of the next end step.
    """
    seat = activator or (vat_card.controller if vat_card is not None else "")
    player = host.state.players.get(seat)
    if vat_card is None or player is None or not player.in_game:
        return MimicVatActivationResult(None, None, None)

    current_ids = [
        cid for cid in _mimic_vat_imprinted_ids(vat_card)
        if (c := host.state.cards.get(cid)) is not None and c.zone == "exile"
    ]
    if not current_ids:
        return MimicVatActivationResult(None, None, None)

    target_id = chosen_imprint_id if chosen_imprint_id in current_ids else current_ids[0]
    imprinted = host.state.cards[target_id]
    if _is_nonpermanent_card(host, imprinted):
        return MimicVatActivationResult(None, target_id, None)

    token_id = _next_token_id(host, "tok-mimic-vat")
    if card_cls is None:
        card_cls = type(imprinted)
    base_kws = set(_card_keywords(host, imprinted))
    base_kws.add("haste")
    token = card_cls(
        object_id=token_id,
        ref=token_id,
        logical_object_id=f"log-{token_id}",
        owner=seat,
        controller=seat,
        zone="battlefield",
        name=_card_name(host, imprinted),
        type_line=_card_type_line(host, imprinted),
        mana_cost=_card_mana_cost(host, imprinted),
        power=getattr(imprinted, "power", None),
        toughness=getattr(imprinted, "toughness", None),
        colors=tuple(sorted(_card_colors(host, imprinted))),
        keywords=tuple(sorted(base_kws)),
        is_token=True,
        is_card_object=False,
        annotations={
            "copy_of_object_id": imprinted.object_id,
            "copy_x_value": 0,
            "granted_keywords": ["haste"],
            "created_by_oracle_id": MIMIC_VAT_ORACLE_ID,
        },
    )
    host.state.cards[token_id] = token
    player.zones.setdefault("battlefield", []).append(token_id)

    delayed = MimicVatDelayedExile(
        trigger_id=f"mimic-vat-exile:{vat_card.logical_object_id}:{host.state.turn_sequence}:{token_id}",
        token_object_id=token_id,
        token_logical_object_id=token.logical_object_id,
        created_turn=host.state.turn_sequence,
        created_during_end_step=_is_active_end_step(host.state),
    )
    return MimicVatActivationResult(
        token_id=token_id,
        copied_card_id=imprinted.object_id,
        delayed_exile=delayed,
    )


def resolve_mimic_vat_delayed_exile(
    host: Any,
    delayed: MimicVatDelayedExile,
    *,
    countered: bool = False,
) -> bool:
    """Exile the Mimic Vat token at the beginning of the next end step.

    Applies regardless of who controls the token, whether the imprinted card is
    still exiled, or whether Mimic Vat is still on the battlefield.
    If ``countered`` (e.g., Stifle), returns False and leaves the token on the
    battlefield with haste permanently.
    """
    if countered:
        return False
    if delayed.created_during_end_step and host.state.turn_sequence == delayed.created_turn:
        return False
    token = host.state.cards.get(delayed.token_object_id)
    if (
        token is None
        or token.zone != "battlefield"
        or token.logical_object_id != delayed.token_logical_object_id
    ):
        return False
    for player in host.state.players.values():
        bf = player.zones.get("battlefield")
        if bf is not None and token.object_id in bf:
            bf.remove(token.object_id)
    token.zone = "exile"
    return True


# ---------------------------------------------------------------------------
# Privacy projection & canonical replay digest
# ---------------------------------------------------------------------------


def public_view_for_seat(host: Any, viewer_seat: str) -> dict[str, Any]:
    """Build a privacy-safe projection of zones for ``viewer_seat``.

    - Battlefield, graveyard, and exile are public (ordered object ids visible).
    - Library contents are ALWAYS redacted to a count for every player (so
      neither opponents nor the owner learn randomized bottom ordering).
    - Hand contents are visible only to the hand's owner; others see only count.
    """
    players_view: dict[str, Any] = {}
    for seat in sorted(host.state.players.keys()):
        p = host.state.players[seat]
        bf = sorted(p.zones.get("battlefield", ()))
        gy = list(p.zones.get("graveyard", ()))
        ex = list(p.zones.get("exile", ()))
        hand_list = list(p.zones.get("hand", ()))
        lib_list = list(p.zones.get("library", ()))
        players_view[seat] = {
            "in_game": bool(p.in_game),
            "battlefield": bf,
            "graveyard": gy,
            "exile": ex,
            "hand": hand_list if seat == viewer_seat else None,
            "hand_count": len(hand_list),
            "library_count": len(lib_list),
        }
    return {
        "turn_sequence": host.state.turn_sequence,
        "viewer_seat": viewer_seat,
        "players": players_view,
    }


def compute_p2_aura_flicker_replay_digest(host: Any) -> str:
    """Compute a deterministic SHA-256 replay hash of the full game state."""
    players_snap: dict[str, Any] = {}
    for seat in sorted(host.state.players.keys()):
        p = host.state.players[seat]
        players_snap[seat] = {
            "in_game": bool(p.in_game),
            "zones": {z: list(p.zones.get(z, ())) for z in sorted(p.zones.keys())},
        }
    cards_snap: dict[str, Any] = {}
    for oid in sorted(host.state.cards.keys()):
        c = host.state.cards[oid]
        cards_snap[oid] = {
            "logical_object_id": c.logical_object_id,
            "owner": c.owner,
            "controller": c.controller,
            "zone": c.zone,
            "name": getattr(c, "name", ""),
            "is_token": bool(getattr(c, "is_token", False)),
            "phased_out": bool(getattr(c, "phased_out", False)),
            "attached_to": (
                c.annotations.get("attached_to")
                if isinstance(getattr(c, "annotations", None), Mapping)
                else None
            ),
            "imprinted_cards": (
                list(c.annotations.get("imprinted_cards", ()))
                if isinstance(getattr(c, "annotations", None), Mapping)
                else []
            ),
        }
    payload = {
        "family": FAMILY_ID,
        "turn_sequence": host.state.turn_sequence,
        "players": players_snap,
        "cards": cards_snap,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


# ---------------------------------------------------------------------------
# Hook specification (for later coordinator integration)
# ---------------------------------------------------------------------------


def p2_aura_flicker_hook_spec() -> dict[str, str]:
    """Exact minimal hooks to wire ``p2-aura-flick`` into core modules later."""
    return {
        FLICKERFORM_NAME: (
            "Wire activated ability to activate_flickerform() and register one-shot "
            "end-step delayed trigger calling resolve_flickerform_delayed_return()."
        ),
        SHIFTING_SHADOW_NAME: (
            "Grant haste via shifting_shadow_granted_keywords() and grant upkeep "
            "trigger on enchanted creature calling resolve_shifting_shadow_upkeep()."
        ),
        SONGBIRDS_BLESSING_NAME: (
            "On enchanted creature attack trigger, call resolve_songbirds_blessing_attack() "
            "using blessing controller's library and choice."
        ),
        RITE_OF_THE_RAGING_STORM_NAME: (
            "Consult can_attack_defender_under_rite() in attacker legality checks; "
            "call create_lightning_rager_token() on each player's upkeep and "
            "resolve_rite_end_step_sacrifices() at each end step."
        ),
        MIMIC_VAT_NAME: (
            "On nontoken creature death trigger, call resolve_mimic_vat_imprint(); "
            "on {3},{T} resolution, call resolve_mimic_vat_activate() and register "
            "delayed end-step trigger calling resolve_mimic_vat_delayed_exile()."
        ),
    }


__all__ = [
    "FAMILY_ID",
    "FLICKERFORM_CAPABILITY",
    "FLICKERFORM_NAME",
    "FLICKERFORM_ORACLE_ID",
    "LIGHTNING_RAGER_TOKEN_NAME",
    "MIMIC_VAT_CAPABILITY",
    "MIMIC_VAT_IMPRINT_PAIR",
    "MIMIC_VAT_NAME",
    "MIMIC_VAT_ORACLE_ID",
    "P2_AURA_FLICKER_CAPABILITIES",
    "P2_AURA_FLICKER_ORACLE_IDS",
    "RITE_OF_THE_RAGING_STORM_CAPABILITY",
    "RITE_OF_THE_RAGING_STORM_NAME",
    "RITE_OF_THE_RAGING_STORM_ORACLE_ID",
    "SHIFTING_SHADOW_CAPABILITY",
    "SHIFTING_SHADOW_NAME",
    "SHIFTING_SHADOW_ORACLE_ID",
    "SONGBIRDS_BLESSING_CAPABILITY",
    "SONGBIRDS_BLESSING_NAME",
    "SONGBIRDS_BLESSING_ORACLE_ID",
    "FlickerformDelayedReturn",
    "FlickerformExileResult",
    "FlickerformReturnResult",
    "MimicVatActivationResult",
    "MimicVatDelayedExile",
    "MimicVatImprintResult",
    "ShiftingShadowResult",
    "SongbirdsBlessingResult",
    "activate_flickerform",
    "can_attack_defender_under_rite",
    "can_aura_legally_attach",
    "compute_p2_aura_flicker_replay_digest",
    "create_lightning_rager_token",
    "p2_aura_flicker_hook_spec",
    "public_view_for_seat",
    "resolve_flickerform_delayed_return",
    "resolve_mimic_vat_activate",
    "resolve_mimic_vat_delayed_exile",
    "resolve_mimic_vat_imprint",
    "resolve_rite_end_step_sacrifices",
    "resolve_shifting_shadow_upkeep",
    "resolve_songbirds_blessing_attack",
    "shifting_shadow_granted_keywords",
]
