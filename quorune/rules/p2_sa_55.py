"""Dedicated rules helpers for the ``sa-55`` Commander precon batch.

Covers the 5 residual cards in the ``sa-55`` batch:
- Plaza of Harmony (``front:n3``: mana of any type a Gate you control could produce)
- Barbflare Gremlin (``front:n2``: triggered mana ability when a player taps a land for mana)
- Carrion Grub (``front:n1``: +X/+0 where X is greatest power among creature cards in graveyard)
- Convert to Slime (``front:n1``, ``front:n2``: up to one artifact/creature/enchantment + delirium Ooze)
- Demonic Covenant (``front:n2``: end step Demon token, mill two, sacrifice if exact shared card types)

Curator Beastie is already ``status == "exact"`` and is intentionally left untouched.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

VALID_MANA_TYPES: frozenset[str] = frozenset({"W", "U", "B", "R", "G", "C"})

CARD_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
    }
)

BASIC_LAND_MANA_MAP: dict[str, str] = {
    "plains": "W",
    "island": "U",
    "swamp": "B",
    "mountain": "R",
    "forest": "G",
}

FAMILY_CARDS: tuple[str, ...] = (
    "Plaza of Harmony",
    "Barbflare Gremlin",
    "Carrion Grub",
    "Convert to Slime",
    "Demonic Covenant",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Curator Beastie",)

PLAZA_OF_HARMONY_CAPABILITY = "mana.activated.any_type_controlled_gate_could_produce"
BARBFLARE_GREMLIN_CAPABILITY = "trigger.mana_ability.tapped_land_bonus_mana_and_damage"
CARRION_GRUB_CAPABILITY = "static.pump.self_greatest_graveyard_creature_power"
CONVERT_TO_SLIME_CAPABILITY = "spell.destroy_up_to_three_types_delirium_ooze_token"
DEMONIC_COVENANT_CAPABILITY = "trigger.end_step.demon_token_mill_two_shared_types_sacrifice"


def _normalize_mana_symbol(raw: str) -> str:
    symbol = raw.strip().strip("{}").upper()
    if symbol not in VALID_MANA_TYPES:
        raise ValueError(f"Invalid mana type symbol: {raw!r}; expected one of {sorted(VALID_MANA_TYPES)}")
    return symbol


def _extract_tokens(raw: str | Iterable[str]) -> list[str]:
    if isinstance(raw, str):
        cleaned = raw.replace("—", " ").replace("-", " ")
        return [tok.strip().casefold() for tok in cleaned.split() if tok.strip()]
    return [str(tok).strip().casefold() for tok in raw if str(tok).strip()]


def card_type_signature(type_line_or_types: str | Iterable[str]) -> frozenset[str]:
    """Return the exact frozenset of Magic card types (excluding supertypes and subtypes)."""
    if isinstance(type_line_or_types, str):
        left = type_line_or_types.split("—", 1)[0].split("-", 1)[0]
        tokens = _extract_tokens(left)
    else:
        tokens = _extract_tokens(type_line_or_types)
    return frozenset(tok for tok in tokens if tok in CARD_TYPES)


def _is_gate(permanent: Mapping[str, Any]) -> bool:
    subtypes = permanent.get("subtypes")
    if isinstance(subtypes, Iterable) and not isinstance(subtypes, str):
        if any(str(s).strip().casefold() == "gate" for s in subtypes):
            return True
    type_line = str(permanent.get("type_line") or "")
    return "gate" in _extract_tokens(type_line)


# ---------------------------------------------------------------------------
# 1. Plaza of Harmony (CR 106.1a, 106.7, 305.7, 605.1a)
# ---------------------------------------------------------------------------

def plaza_of_harmony_producible_types(
    controlled_gates: Sequence[Mapping[str, Any]],
    *,
    land_type_additions: Mapping[str, Iterable[str]] | None = None,
) -> tuple[str, ...]:
    """Return sorted mana types any controlled Gate could produce.

    Checks effects of all mana-producing abilities (including abilities gained or
    granted by added basic land types) without checking costs or legality such as
    whether a Gate is untapped (2019-01-25 ruling).
    """
    producible: set[str] = set()
    additions = land_type_additions or {}
    for perm in controlled_gates:
        if not _is_gate(perm):
            continue
        for raw_mana in perm.get("produced_mana") or ():
            producible.add(_normalize_mana_symbol(str(raw_mana)))
        for raw_mana in perm.get("gained_mana_types") or ():
            producible.add(_normalize_mana_symbol(str(raw_mana)))
        # Basic land subtypes on the Gate itself.
        type_line_tokens = set(_extract_tokens(str(perm.get("type_line") or "")))
        for raw_sub in perm.get("subtypes") or ():
            type_line_tokens.add(str(raw_sub).strip().casefold())
        ref = str(perm.get("ref") or perm.get("object_id") or "")
        for extra_type in additions.get(ref, ()):
            type_line_tokens.add(str(extra_type).strip().casefold())
        for land_type, mana_symbol in BASIC_LAND_MANA_MAP.items():
            if land_type in type_line_tokens:
                producible.add(mana_symbol)
    return tuple(sorted(producible))


def resolve_plaza_of_harmony_mana(
    chosen_type: str,
    controlled_gates: Sequence[Mapping[str, Any]],
    *,
    land_type_additions: Mapping[str, Iterable[str]] | None = None,
) -> dict[str, int]:
    """Resolve Plaza of Harmony's second mana ability; fails closed if unproducible."""
    symbol = _normalize_mana_symbol(chosen_type)
    producible = plaza_of_harmony_producible_types(
        controlled_gates,
        land_type_additions=land_type_additions,
    )
    if symbol not in producible:
        raise ValueError(
            f"Plaza of Harmony cannot add {symbol!r}; producible Gate mana types are {producible!r}"
        )
    return {symbol: 1}


# ---------------------------------------------------------------------------
# 2. Barbflare Gremlin (CR 603.4, 605.1b, 605.3b, 605.4a)
# ---------------------------------------------------------------------------

def is_barbflare_gremlin_mana_ability() -> bool:
    """Barbflare Gremlin's last ability is a mana ability (2024-09-20 ruling)."""
    return True


@dataclass(frozen=True, slots=True)
class BarbflareTriggerResult:
    triggered: bool
    uses_stack: bool
    player: str | None = None
    mana_added: dict[str, int] | None = None
    damage_source: str | None = None
    damage_target: str | None = None
    damage_amount: int = 0


def resolve_barbflare_gremlin_mana_trigger(
    *,
    source_tapped: bool,
    player: str,
    land_ref: str,
    produced_types: Iterable[str],
    chosen_type: str | None = None,
) -> BarbflareTriggerResult:
    """Resolve Barbflare Gremlin's triggered mana ability without using the stack."""
    if not source_tapped:
        return BarbflareTriggerResult(triggered=False, uses_stack=False)
    normalized_produced = tuple(sorted({_normalize_mana_symbol(str(t)) for t in produced_types}))
    if not normalized_produced:
        raise ValueError("Barbflare Gremlin requires at least one mana type produced by the tapped land")
    if chosen_type is None:
        if len(normalized_produced) != 1:
            raise ValueError(
                f"Barbflare Gremlin requires an explicit chosen mana type from {normalized_produced!r}"
            )
        symbol = normalized_produced[0]
    else:
        symbol = _normalize_mana_symbol(chosen_type)
        if symbol not in normalized_produced:
            raise ValueError(
                f"Chosen mana type {symbol!r} was not produced by land {land_ref!r} ({normalized_produced!r})"
            )
    return BarbflareTriggerResult(
        triggered=True,
        uses_stack=False,
        player=player,
        mana_added={symbol: 1},
        damage_source=land_ref,
        damage_target=player,
        damage_amount=1,
    )


# ---------------------------------------------------------------------------
# 3. Carrion Grub (CR 613.1g, 613.4c)
# ---------------------------------------------------------------------------

def carrion_grub_power_bonus(
    graveyard_cards: Sequence[Mapping[str, Any]],
    *,
    zone: str = "battlefield",
) -> int:
    """Return +X for Carrion Grub's static ability (battlefield only; 2020-06-23 rulings).

    Uses each creature card's printed/base graveyard power, ignoring counters or
    temporary effects that existed while it was on the battlefield.
    """
    if zone.strip().casefold() != "battlefield":
        return 0
    powers: list[int] = []
    for card in graveyard_cards:
        types = card_type_signature(card.get("type_line") or card.get("card_types") or "")
        if "creature" not in types:
            continue
        raw_power = card.get("power")
        if raw_power is None:
            continue
        try:
            powers.append(int(raw_power))
        except (TypeError, ValueError):
            continue
    return max(powers) if powers else 0


def project_carrion_grub_stats(
    graveyard_cards: Sequence[Mapping[str, Any]],
    *,
    zone: str = "battlefield",
    base_power: int = 0,
    base_toughness: int = 5,
) -> tuple[int, int]:
    """Return ``(power, toughness)`` for Carrion Grub in the given zone."""
    return (
        base_power + carrion_grub_power_bonus(graveyard_cards, zone=zone),
        base_toughness,
    )


# ---------------------------------------------------------------------------
# 4. Convert to Slime (CR 205.2a, 608.2b, 608.2g, 608.2h, 701.8)
# ---------------------------------------------------------------------------

_SLIME_SLOTS: tuple[str, ...] = ("artifact", "creature", "enchantment")


@dataclass(frozen=True, slots=True)
class ConvertToSlimeResult:
    destroyed_refs: tuple[str, ...]
    total_mana_value: int
    graveyard_card_types: frozenset[str]
    delirium_active: bool
    ooze_token: dict[str, Any] | None


def resolve_convert_to_slime(
    *,
    targets: Mapping[str, Mapping[str, Any] | None],
    controller: str,
    graveyard_cards: Sequence[Mapping[str, Any]],
    indestructible_refs: Iterable[str] = (),
) -> ConvertToSlimeResult:
    """Resolve Convert to Slime with LKI mana values and timely own-permanent delirium check."""
    unknown_slots = set(targets) - set(_SLIME_SLOTS)
    if unknown_slots:
        raise ValueError(f"Convert to Slime received unknown target slot(s): {sorted(unknown_slots)!r}")
    indestructible = {str(ref) for ref in indestructible_refs}
    destroyed: list[str] = []
    destroyed_cards_seen: set[str] = set()
    total_mv = 0
    post_graveyard = list(graveyard_cards)

    for slot in _SLIME_SLOTS:
        target = targets.get(slot)
        if target is None:
            continue
        types = card_type_signature(target.get("type_line") or target.get("card_types") or "")
        if slot not in types:
            raise ValueError(f"Target in slot {slot!r} does not have card type {slot!r}: {types!r}")
        ref = str(target.get("ref") or target.get("object_id") or "")
        if ref in indestructible or ref in destroyed_cards_seen:
            continue
        destroyed_cards_seen.add(ref)
        destroyed.append(ref)
        # Use last-known mana value on the battlefield (2024-09-20 ruling).
        total_mv += int(target.get("mana_value") or 0)
        # Own destroyed permanents enter your graveyard in time for delirium (2024-09-20 ruling).
        owner = str(target.get("owner") or "")
        if owner == controller:
            post_graveyard.append(target)

    gy_types: set[str] = set()
    for card in post_graveyard:
        gy_types.update(card_type_signature(card.get("type_line") or card.get("card_types") or ""))
    frozen_gy_types = frozenset(gy_types)
    delirium = len(frozen_gy_types) >= 4
    token = (
        {
            "name": "Ooze",
            "power": total_mv,
            "toughness": total_mv,
            "colors": ("G",),
            "types": ("Creature",),
            "subtypes": ("Ooze",),
        }
        if delirium
        else None
    )
    return ConvertToSlimeResult(
        destroyed_refs=tuple(destroyed),
        total_mana_value=total_mv,
        graveyard_card_types=frozen_gy_types,
        delirium_active=delirium,
        ooze_token=token,
    )


# ---------------------------------------------------------------------------
# 5. Demonic Covenant (CR 205.2a, 513.1, 603.2, 701.13a)
# ---------------------------------------------------------------------------

def cards_share_all_card_types(card_a: Mapping[str, Any], card_b: Mapping[str, Any]) -> bool:
    """Return True iff both cards have the exact same combination of card types (2024-09-20 ruling)."""
    types_a = card_type_signature(card_a.get("type_line") or card_a.get("card_types") or "")
    types_b = card_type_signature(card_b.get("type_line") or card_b.get("card_types") or "")
    return bool(types_a) and types_a == types_b


@dataclass(frozen=True, slots=True)
class DemonicCovenantEndStepResult:
    demon_token: dict[str, Any]
    milled_cards: tuple[Mapping[str, Any], ...]
    sacrifice_self: bool


def resolve_demonic_covenant_end_step(
    *,
    library_top_two: Sequence[Mapping[str, Any]],
) -> DemonicCovenantEndStepResult:
    """Resolve Demonic Covenant's end-step trigger: 5/5 Demon token, mill 2, conditional sacrifice."""
    milled = tuple(library_top_two[:2])
    sacrifice = len(milled) == 2 and cards_share_all_card_types(milled[0], milled[1])
    return DemonicCovenantEndStepResult(
        demon_token={
            "name": "Demon",
            "power": 5,
            "toughness": 5,
            "colors": ("B",),
            "types": ("Creature",),
            "subtypes": ("Demon",),
            "keywords": ("Flying",),
        },
        milled_cards=milled,
        sacrifice_self=sacrifice,
    )


__all__ = [
    "ALREADY_EXACT_CARDS",
    "BASIC_LAND_MANA_MAP",
    "BARBFLARE_GREMLIN_CAPABILITY",
    "BarbflareTriggerResult",
    "CARD_TYPES",
    "CARRION_GRUB_CAPABILITY",
    "CONVERT_TO_SLIME_CAPABILITY",
    "ConvertToSlimeResult",
    "DEMONIC_COVENANT_CAPABILITY",
    "DemonicCovenantEndStepResult",
    "FAMILY_CARDS",
    "PLAZA_OF_HARMONY_CAPABILITY",
    "VALID_MANA_TYPES",
    "card_type_signature",
    "cards_share_all_card_types",
    "carrion_grub_power_bonus",
    "is_barbflare_gremlin_mana_ability",
    "plaza_of_harmony_producible_types",
    "project_carrion_grub_stats",
    "resolve_barbflare_gremlin_mana_trigger",
    "resolve_convert_to_slime",
    "resolve_demonic_covenant_end_step",
    "resolve_plaza_of_harmony_mana",
]
