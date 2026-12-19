"""Typed rules helpers for Stage A ``sa-10`` (6 newest ``2026-11-13 TRC`` Commander cards).

Cards covered:
- ``The Promise of Kahless`` (optional Klingon/Warrior sacrifice, return all other Klingon/Warrior creatures)
- ``The Sword of Kahless`` (equipped +2/+2 and attack trigger: look top 5, optional Klingon/Warrior creature to battlefield, rest bottom random)
- ``Tribble Cluster`` (dies trigger: create X 1/1 white Tribble tokens with can't block, X = last-known power)
- ``Tuvok, Chief Tactical Officer`` (ETB during declare attackers: up to 2 target attacking creatures reselect defender)
- ``U.S.S. Defiant, Mirror Migrant`` (ETB: phase out self and up to 1 target creature you control)
- ``U.S.S. Enterprise-C, Time-Tossed`` (ETB or dies: optional discard hand, draw equal to discarded)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import random
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "The Promise of Kahless",
    "The Sword of Kahless",
    "Tribble Cluster",
    "Tuvok, Chief Tactical Officer",
    "U.S.S. Defiant, Mirror Migrant",
    "U.S.S. Enterprise-C, Time-Tossed",
)

PROMISE_OF_KAHLESS_CAPABILITY = (
    "spell.reanimate.optional_sac_klingon_or_warrior_return_all_other"
)
SWORD_OF_KAHLESS_CAPABILITY = (
    "static.equipped.plus2_attack_top5_klingon_or_warrior_to_battlefield"
)
TRIBBLE_CLUSTER_CAPABILITY = "trigger.dies.create_x_tribble_tokens_lki_power"
TUVOK_CAPABILITY = "trigger.etb.declare_attackers_reselect_up_to_two"
USS_DEFIANT_CAPABILITY = "trigger.etb.phase_out_self_and_up_to_one_creature"
USS_ENTERPRISE_C_CAPABILITY = (
    "trigger.etb_or_dies.optional_discard_hand_draw_equal"
)

_KLINGON_OR_WARRIOR = frozenset({"klingon", "warrior"})


def _normalize_subtypes(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _normalize_types(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _card_subtypes(card: Mapping[str, Any]) -> frozenset[str]:
    subtypes = card.get("subtypes")
    if isinstance(subtypes, (list, tuple, set, frozenset)):
        return _normalize_subtypes(subtypes)
    type_line = str(card.get("type_line") or "")
    for sep in ("—", "-"):
        if sep in type_line:
            return _normalize_subtypes(type_line.split(sep, 1)[1].split())
    return frozenset()


def _card_types(card: Mapping[str, Any]) -> frozenset[str]:
    card_types = card.get("card_types")
    if isinstance(card_types, (list, tuple, set, frozenset)):
        return _normalize_types(card_types)
    type_line = str(card.get("type_line") or "")
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return _normalize_types(left.split())


def is_klingon_or_warrior(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has the Klingon or Warrior subtype."""
    return bool(_card_subtypes(card) & _KLINGON_OR_WARRIOR)


def is_klingon_or_warrior_creature(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` is a creature with the Klingon or Warrior subtype."""
    return "creature" in _card_types(card) and is_klingon_or_warrior(card)


# ---------------------------------------------------------------------------
# The Promise of Kahless
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PromiseOfKahlessResult:
    sacrificed_id: str | None
    returned_ids: tuple[str, ...]


def resolve_promise_of_kahless(
    battlefield: Sequence[Mapping[str, Any]],
    graveyard: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    sacrifice_id: str | None = None,
) -> PromiseOfKahlessResult:
    """Resolve The Promise of Kahless.

    You may sacrifice a Klingon or Warrior you control. If you do, return all
    other Klingon and Warrior creature cards from your graveyard to the battlefield.
    The sacrificed permanent itself is excluded from the return set even if it
    already moved to your graveyard.
    """
    if sacrifice_id is None:
        return PromiseOfKahlessResult(sacrificed_id=None, returned_ids=())

    chosen = next((c for c in battlefield if c.get("object_id") == sacrifice_id), None)
    if chosen is None:
        raise ValueError(f"Sacrifice object {sacrifice_id!r} is not on the battlefield")
    if chosen.get("controller") != controller:
        raise ValueError("Can only sacrifice a Klingon or Warrior you control")
    if not is_klingon_or_warrior(chosen):
        raise ValueError("Sacrificed permanent must be a Klingon or Warrior")

    returned: list[str] = []
    for card in graveyard:
        oid = card.get("object_id")
        if oid == sacrifice_id:
            continue
        if card.get("owner") != controller:
            continue
        if is_klingon_or_warrior_creature(card):
            returned.append(str(oid))
    return PromiseOfKahlessResult(
        sacrificed_id=str(sacrifice_id),
        returned_ids=tuple(returned),
    )


# ---------------------------------------------------------------------------
# The Sword of Kahless
# ---------------------------------------------------------------------------


def sword_of_kahless_pump() -> tuple[int, int]:
    """Return the static power/toughness bonus granted to the equipped creature."""
    return (2, 2)


@dataclass(frozen=True, slots=True)
class SwordOfKahlessAttackResult:
    looked_ids: tuple[str, ...]
    put_onto_battlefield_id: str | None
    bottom_library_order: tuple[str, ...]


def resolve_sword_of_kahless_attack_trigger(
    library: Sequence[Mapping[str, Any]],
    *,
    chosen_card_id: str | None = None,
    rng_seed: int = 0,
) -> SwordOfKahlessAttackResult:
    """Resolve The Sword of Kahless's granted attack trigger.

    Look at the top five cards of your library. You may put a Klingon or Warrior
    creature card from among them onto the battlefield. Put the rest on the
    bottom of your library in a random order.
    """
    top = tuple(library[:5])
    looked_ids = tuple(str(c["object_id"]) for c in top)

    if chosen_card_id is not None:
        chosen = next((c for c in top if c.get("object_id") == chosen_card_id), None)
        if chosen is None:
            raise ValueError(
                f"Chosen card {chosen_card_id!r} is not among the top five cards"
            )
        if not is_klingon_or_warrior_creature(chosen):
            raise ValueError(
                "Chosen card must be a Klingon or Warrior creature card"
            )
        rest = [str(c["object_id"]) for c in top if c.get("object_id") != chosen_card_id]
    else:
        rest = list(looked_ids)

    rng = random.Random(rng_seed)
    rng.shuffle(rest)
    return SwordOfKahlessAttackResult(
        looked_ids=looked_ids,
        put_onto_battlefield_id=str(chosen_card_id) if chosen_card_id is not None else None,
        bottom_library_order=tuple(rest),
    )


# ---------------------------------------------------------------------------
# Tribble Cluster
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TribbleTokenSpec:
    token_id: str
    controller: str
    power: int = 1
    toughness: int = 1
    colors: tuple[str, ...] = ("white",)
    types: tuple[str, ...] = ("creature",)
    subtypes: tuple[str, ...] = ("tribble",)
    can_block: bool = False


def resolve_tribble_cluster_dies_trigger(
    *,
    last_known_power: int,
    controller: str,
    token_id_prefix: str = "tribble",
) -> tuple[TribbleTokenSpec, ...]:
    """Resolve Tribble Cluster's dies trigger using last-known battlefield power.

    Scryfall ruling (2026-10-07): Use Tribble Cluster's power as it last existed
    on the battlefield to determine the value of X. Non-positive power creates 0 tokens.
    """
    count = max(0, int(last_known_power))
    return tuple(
        TribbleTokenSpec(token_id=f"{token_id_prefix}-{i + 1}", controller=controller)
        for i in range(count)
    )


# ---------------------------------------------------------------------------
# Tuvok, Chief Tactical Officer
# ---------------------------------------------------------------------------

TUVOK_STEP_REQUIRED = "declare_attackers"


@dataclass(frozen=True, slots=True)
class TuvokReselection:
    creature_id: str
    original_defender: str
    new_defender: str
    triggers_attack_abilities: bool = False
    ignores_attack_requirements_restrictions_costs: bool = True
    preserves_declared_defender_history: bool = True


@dataclass(frozen=True, slots=True)
class TuvokETBResult:
    triggered: bool
    reselected: tuple[TuvokReselection, ...]
    defender_map: dict[str, str]


def resolve_tuvok_etb_trigger(
    *,
    step: str,
    attacking_creatures: Mapping[str, Mapping[str, Any]],
    targets: Sequence[str],
    new_defenders: Mapping[str, str],
) -> TuvokETBResult:
    """Resolve Tuvok, Chief Tactical Officer's ETB trigger.

    Only triggers if Tuvok enters during the declare attackers step.
    Choose up to two target attacking creatures. For each, you may reselect
    which player or permanent it is attacking (it cannot attack its controller).

    Enforces Scryfall rulings (2026-10-07):
    - Reselecting does not trigger "whenever this creature attacks" abilities.
    - Reselecting ignores requirements, restrictions, and costs for attacking.
    - The creature is still considered to have attacked its originally declared
      defender, while now attacking the newly selected defender.
    """
    if step != TUVOK_STEP_REQUIRED:
        return TuvokETBResult(triggered=False, reselected=(), defender_map={})

    if len(targets) > 2:
        raise ValueError("Tuvok can target at most two attacking creatures")
    if len(set(targets)) != len(targets):
        raise ValueError("Tuvok targets must be distinct attacking creatures")

    defender_map: dict[str, str] = {}
    reselected: list[TuvokReselection] = []

    for cid in targets:
        creature = attacking_creatures.get(cid)
        if creature is None or not creature.get("attacking", True):
            raise ValueError(f"Target {cid!r} is not an attacking creature")
        original = str(creature["defending"])
        new_def = str(new_defenders.get(cid, original))
        if new_def == creature.get("controller"):
            raise ValueError(
                f"Creature {cid!r} cannot attack its controller {new_def!r}"
            )
        defender_map[cid] = new_def
        if new_def != original:
            reselected.append(
                TuvokReselection(
                    creature_id=cid,
                    original_defender=original,
                    new_defender=new_def,
                )
            )

    return TuvokETBResult(
        triggered=True,
        reselected=tuple(reselected),
        defender_map=defender_map,
    )


def defending_player_target_still_legal(
    *,
    attacker_id: str,
    target_controller: str,
    original_defender: str,
    current_defenders: Mapping[str, str],
) -> bool:
    """Return False if defending-player change invalidated a pending target (ruling 1723)."""
    current = current_defenders.get(attacker_id, original_defender)
    return current == target_controller


# ---------------------------------------------------------------------------
# U.S.S. Defiant, Mirror Migrant
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class USSDefiantPhaseOutResult:
    fizzled: bool
    phased_out_ids: tuple[str, ...]
    removed_from_combat_ids: tuple[str, ...]
    triggers_ltb: bool = False
    triggers_etb: bool = False
    preserves_counters: bool = True
    preserves_etb_choices: bool = True


def resolve_uss_defiant_etb_trigger(
    source: Mapping[str, Any],
    *,
    controller: str,
    target_creature: Mapping[str, Any] | None = None,
    target_still_legal: bool = True,
    attachments_by_id: Mapping[str, Sequence[str]] | None = None,
) -> USSDefiantPhaseOutResult:
    """Resolve U.S.S. Defiant, Mirror Migrant's ETB phase-out trigger.

    Scryfall rulings (2026-10-07):
    - You don't have to choose a target, but if you do and that target is illegal
      at resolution, the ability won't resolve and nothing phases out.
    - Phasing out does not trigger LTB or ETB abilities.
    - Attached Auras and Equipment phase out simultaneously with the permanent.
    - Attacking or blocking creatures that phase out are removed from combat.
    - Counters and ETB choices are preserved when phasing back in.
    """
    if target_creature is not None and not target_still_legal:
        return USSDefiantPhaseOutResult(
            fizzled=True,
            phased_out_ids=(),
            removed_from_combat_ids=(),
        )

    if target_creature is not None:
        if target_creature.get("controller") != controller:
            raise ValueError("Target creature must be controlled by you")
        if "creature" not in _card_types(target_creature):
            raise ValueError("Target permanent must be a creature")

    attach_map = attachments_by_id or {}
    phased: list[str] = []
    removed_from_combat: list[str] = []

    def _collect(perm: Mapping[str, Any]) -> None:
        oid = str(perm["object_id"])
        if oid not in phased:
            phased.append(oid)
        if perm.get("attacking") or perm.get("blocking"):
            if oid not in removed_from_combat:
                removed_from_combat.append(oid)
        for att_id in attach_map.get(oid, ()):
            if att_id not in phased:
                phased.append(str(att_id))

    _collect(source)
    if target_creature is not None:
        _collect(target_creature)

    return USSDefiantPhaseOutResult(
        fizzled=False,
        phased_out_ids=tuple(phased),
        removed_from_combat_ids=tuple(removed_from_combat),
    )


# ---------------------------------------------------------------------------
# U.S.S. Enterprise-C, Time-Tossed
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class USSEnterpriseCResult:
    event_kind: str
    chose_discard: bool
    discarded_ids: tuple[str, ...]
    drawn_ids: tuple[str, ...]
    shortfall_draws: int


def resolve_uss_enterprise_c_trigger(
    event_kind: str,
    hand_cards: Sequence[Mapping[str, Any]],
    *,
    choose_discard: bool = False,
    library_cards: Sequence[Mapping[str, Any]] = (),
) -> USSEnterpriseCResult:
    """Resolve U.S.S. Enterprise-C, Time-Tossed's enters-or-dies trigger.

    Scryfall ruling (2026-10-07): You may choose to discard your hand even if
    your hand contains zero cards.
    """
    if event_kind not in ("enters", "dies"):
        raise ValueError(f"Unsupported event_kind {event_kind!r}; expected 'enters' or 'dies'")

    if not choose_discard:
        return USSEnterpriseCResult(
            event_kind=event_kind,
            chose_discard=False,
            discarded_ids=(),
            drawn_ids=(),
            shortfall_draws=0,
        )

    discarded = tuple(str(c["object_id"]) for c in hand_cards)
    draw_count = len(discarded)
    drawn = tuple(str(c["object_id"]) for c in library_cards[:draw_count])
    shortfall = max(0, draw_count - len(drawn))
    return USSEnterpriseCResult(
        event_kind=event_kind,
        chose_discard=True,
        discarded_ids=discarded,
        drawn_ids=drawn,
        shortfall_draws=shortfall,
    )


__all__ = [
    "FAMILY_CARDS",
    "PROMISE_OF_KAHLESS_CAPABILITY",
    "SWORD_OF_KAHLESS_CAPABILITY",
    "TRIBBLE_CLUSTER_CAPABILITY",
    "TUVOK_CAPABILITY",
    "TUVOK_STEP_REQUIRED",
    "USS_DEFIANT_CAPABILITY",
    "USS_ENTERPRISE_C_CAPABILITY",
    "PromiseOfKahlessResult",
    "SwordOfKahlessAttackResult",
    "TribbleTokenSpec",
    "TuvokETBResult",
    "TuvokReselection",
    "USSDefiantPhaseOutResult",
    "USSEnterpriseCResult",
    "defending_player_target_still_legal",
    "is_klingon_or_warrior",
    "is_klingon_or_warrior_creature",
    "resolve_promise_of_kahless",
    "resolve_sword_of_kahless_attack_trigger",
    "resolve_tribble_cluster_dies_trigger",
    "resolve_tuvok_etb_trigger",
    "resolve_uss_defiant_etb_trigger",
    "resolve_uss_enterprise_c_trigger",
    "sword_of_kahless_pump",
]
