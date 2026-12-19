"""Typed rule helpers for Stage A ``sa-09`` (6 TRC 2026-11-13 Commander precon cards).

Cards:
- Sins of the Father (oracle_id: bce974a2-d9ad-4ef5-bc2e-7aa2833a39f5)
- Starfleet Communicator (oracle_id: d5560aaa-7459-498f-b3c5-e096d8c75b51)
- T'Pring, Never Parted (oracle_id: 29775eb6-f658-4839-a434-2fa063069f1c)
- The Best of Both Worlds (oracle_id: a53d9c36-a033-450b-a095-7645876c9ef3)
- The Borg Queen (oracle_id: b03d6bc2-d9f1-4d03-b1b3-77993bec6547)
- The Guardian of Forever (oracle_id: 5144361a-0308-49b8-96e6-c948d4beae09)

The Best of Both Worlds and The Borg Queen share ``apply_assimilate_type_change``
so both preserve supertypes, non-creature card types, and non-creature subtypes
(e.g., Dryad Arbor becomes ``Artifact Land Creature — Forest Borg``).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import random
from typing import Any

# ---------------------------------------------------------------------------
# Card names, oracle IDs, and capability IDs
# ---------------------------------------------------------------------------

SINS_OF_THE_FATHER_NAME = "Sins of the Father"
SINS_OF_THE_FATHER_ORACLE_ID = "bce974a2-d9ad-4ef5-bc2e-7aa2833a39f5"
SINS_OF_THE_FATHER_CAPABILITY = "saga.result.klingon_tokens_and_graveyard_exile_drain"

STARFLEET_COMMUNICATOR_NAME = "Starfleet Communicator"
STARFLEET_COMMUNICATOR_ORACLE_ID = "d5560aaa-7459-498f-b3c5-e096d8c75b51"
STARFLEET_COMMUNICATOR_CAPABILITY = "equipment.grant.attack_draw_and_lands_by_communicators"

TPRING_NAME = "T'Pring, Never Parted"
TPRING_ORACLE_ID = "29775eb6-f658-4839-a434-2fa063069f1c"
TPRING_CAPABILITY = "trigger.etb.optional_fight_delayed_die_draw"

BEST_OF_BOTH_WORLDS_NAME = "The Best of Both Worlds"
BEST_OF_BOTH_WORLDS_ORACLE_ID = "a53d9c36-a033-450b-a095-7645876c9ef3"
BEST_OF_BOTH_WORLDS_CAPABILITY = "saga.result.assimilate_linked_flicker_return"

BORG_QUEEN_NAME = "The Borg Queen"
BORG_QUEEN_ORACLE_ID = "b03d6bc2-d9f1-4d03-b1b3-77993bec6547"
BORG_QUEEN_CAPABILITY = "trigger.etb_or_attack.exile_until_creature_assimilate"

GUARDIAN_OF_FOREVER_NAME = "The Guardian of Forever"
GUARDIAN_OF_FOREVER_ORACLE_ID = "5144361a-0308-49b8-96e6-c948d4beae09"
GUARDIAN_OF_FOREVER_CAPABILITY = "activation.sacrifice_nontoken.delayed_end_step_return"

P2_SA_09_CAPABILITIES: dict[str, str] = {
    SINS_OF_THE_FATHER_NAME: SINS_OF_THE_FATHER_CAPABILITY,
    STARFLEET_COMMUNICATOR_NAME: STARFLEET_COMMUNICATOR_CAPABILITY,
    TPRING_NAME: TPRING_CAPABILITY,
    BEST_OF_BOTH_WORLDS_NAME: BEST_OF_BOTH_WORLDS_CAPABILITY,
    BORG_QUEEN_NAME: BORG_QUEEN_CAPABILITY,
    GUARDIAN_OF_FOREVER_NAME: GUARDIAN_OF_FOREVER_CAPABILITY,
}

P2_SA_09_ORACLE_IDS: dict[str, str] = {
    SINS_OF_THE_FATHER_NAME: SINS_OF_THE_FATHER_ORACLE_ID,
    STARFLEET_COMMUNICATOR_NAME: STARFLEET_COMMUNICATOR_ORACLE_ID,
    TPRING_NAME: TPRING_ORACLE_ID,
    BEST_OF_BOTH_WORLDS_NAME: BEST_OF_BOTH_WORLDS_ORACLE_ID,
    BORG_QUEEN_NAME: BORG_QUEEN_ORACLE_ID,
    GUARDIAN_OF_FOREVER_NAME: GUARDIAN_OF_FOREVER_ORACLE_ID,
}

# Known non-creature subtypes preserved during Assimilate (CR 205.3 / TRC ruling).
_BASIC_LAND_SUBTYPES = frozenset({"plains", "island", "swamp", "mountain", "forest"})
_NONBASIC_LAND_SUBTYPES = frozenset(
    {
        "cave",
        "desert",
        "gate",
        "lair",
        "locus",
        "mine",
        "power-plant",
        "sphere",
        "tower",
        "urza's",
    }
)
_ARTIFACT_SUBTYPES = frozenset(
    {
        "attraction",
        "blood",
        "bobblehead",
        "clue",
        "communicator",
        "contraption",
        "equipment",
        "food",
        "fortification",
        "gold",
        "incubator",
        "junk",
        "map",
        "powerstone",
        "treasure",
        "vehicle",
    }
)
_ENCHANTMENT_SUBTYPES = frozenset(
    {"aura", "background", "case", "class", "curse", "role", "room", "rune", "saga", "shard", "shrine"}
)
_SUPERTYPES = frozenset({"basic", "legendary", "ongoing", "snow", "world"})
_CARD_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "instant", "kindred", "land", "planeswalker", "sorcery"}
)
_NON_CREATURE_SUBTYPES = (
    _BASIC_LAND_SUBTYPES | _NONBASIC_LAND_SUBTYPES | _ARTIFACT_SUBTYPES | _ENCHANTMENT_SUBTYPES
)

ASSIMILATED_CREATURE_SUBTYPE = "Borg"
KLINGON_WARRIOR_TOKEN_NAME = "Klingon Warrior"
COMMUNICATOR_SUBTYPE = "Communicator"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _next_object_id(state: Any, prefix: str) -> str:
    counter = int(getattr(state, "_sa09_seq", 0)) + 1
    state._sa09_seq = counter
    return f"{prefix}-{counter}"


def _extract_primary_types(type_line: str) -> set[str]:
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return {tok.strip().casefold() for tok in left.split() if tok.strip()}


def _is_creature_card(card: Any) -> bool:
    return "creature" in _extract_primary_types(str(getattr(card, "type_line", "") or ""))


def _is_land_card(card: Any) -> bool:
    return "land" in _extract_primary_types(str(getattr(card, "type_line", "") or ""))


def _is_artifact(card: Any) -> bool:
    return "artifact" in _extract_primary_types(str(getattr(card, "type_line", "") or ""))


def _has_subtype(card: Any, subtype: str) -> bool:
    raw = str(getattr(card, "type_line", "") or "")
    parts = raw.split("—", 1)
    if len(parts) < 2:
        parts = raw.split("-", 1)
    if len(parts) < 2:
        return False
    target = subtype.casefold()
    return any(tok.strip().casefold() == target for tok in parts[1].split())


def _add_plus_one_counter(card: Any, count: int = 1) -> None:
    counters = getattr(card, "counters", None)
    if counters is None:
        card.counters = {"+1/+1": count}
    else:
        counters["+1/+1"] = int(counters.get("+1/+1", 0)) + count


# ---------------------------------------------------------------------------
# Shared Assimilate helper (The Best of Both Worlds & The Borg Queen)
# ---------------------------------------------------------------------------


def apply_assimilate_type_change(
    type_line: str,
    *,
    extra_non_creature_subtypes: Iterable[str] = (),
) -> str:
    """Apply Assimilate's type-changing effect per official TRC Scryfall rulings.

    Rules / Rulings (2026-10-07):
    - Becomes an ``Artifact Creature`` in addition to its existing supertypes and non-creature types.
    - Loses all other creature types and gains the ``Borg`` creature type.
    - Keeps all non-creature subtypes (e.g., ``Land Creature — Forest Dryad`` becomes
      ``Artifact Land Creature — Forest Borg``).
    """
    if "—" in type_line:
        left_raw, right_raw = type_line.split("—", 1)
    elif " - " in type_line:
        left_raw, right_raw = type_line.split(" - ", 1)
    else:
        left_raw, right_raw = type_line, ""

    left_tokens = [tok.strip() for tok in left_raw.split() if tok.strip()]
    supertypes: list[str] = []
    card_types: list[str] = []
    for tok in left_tokens:
        low = tok.casefold()
        if low in _SUPERTYPES and tok not in supertypes:
            supertypes.append(tok)
        elif low in _CARD_TYPES and tok not in card_types:
            card_types.append(tok)

    lower_types = {t.casefold() for t in card_types}
    if "artifact" not in lower_types:
        card_types.append("Artifact")
    if "creature" not in lower_types:
        card_types.append("Creature")
    # Canonical type order: Artifact, Enchantment, Land, Creature, then any others.
    order = {"artifact": 0, "enchantment": 1, "land": 2, "creature": 3}
    card_types = sorted(card_types, key=lambda t: (order.get(t.casefold(), 99), t.casefold()))

    preserved_extra = {s.casefold() for s in extra_non_creature_subtypes}
    kept_subtypes: list[str] = []
    for tok in right_raw.split():
        cleaned = tok.strip()
        if not cleaned:
            continue
        low = cleaned.casefold()
        if (low in _NON_CREATURE_SUBTYPES or low in preserved_extra) and cleaned not in kept_subtypes:
            kept_subtypes.append(cleaned)
    kept_subtypes.append(ASSIMILATED_CREATURE_SUBTYPE)

    left_out = " ".join(supertypes + card_types)
    right_out = " ".join(kept_subtypes)
    return f"{left_out} — {right_out}"


def assimilate_permanent(
    card: Any,
    *,
    new_controller: str,
    extra_non_creature_subtypes: Iterable[str] = (),
) -> str:
    """Assimilate a permanent or entering creature card onto the battlefield."""
    card.controller = new_controller
    card.zone = "battlefield"
    _add_plus_one_counter(card, 1)
    card.type_line = apply_assimilate_type_change(
        str(getattr(card, "type_line", "") or "Creature"),
        extra_non_creature_subtypes=extra_non_creature_subtypes,
    )
    return card.type_line


# ---------------------------------------------------------------------------
# 1. Sins of the Father
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class KlingonWarriorTokenSpec:
    name: str = KLINGON_WARRIOR_TOKEN_NAME
    power: int = 2
    toughness: int = 1
    colors: tuple[str, ...] = ("red",)
    type_line: str = "Creature — Klingon Warrior"
    keywords: tuple[str, ...] = ("haste",)
    is_token: bool = True


def resolve_sins_of_the_father_chapter_2(
    state: Any,
    *,
    controller: str,
    opponents: Sequence[str],
    token_factory: Any = None,
) -> tuple[Any, ...]:
    """Chapter II: For each opponent, create a 2/1 red Klingon Warrior creature token with haste."""
    created: list[Any] = []
    spec = KlingonWarriorTokenSpec()
    for _opp in opponents:
        if token_factory is not None:
            token = token_factory(controller, spec)
        else:
            tid = _next_object_id(state, "klingon-warrior")
            token = type(state._card_cls)(
                object_id=tid,
                logical_object_id=tid,
                printed_name=spec.name,
                owner=controller,
                controller=controller,
                zone="battlefield",
                type_line=spec.type_line,
                power=spec.power,
                toughness=spec.toughness,
                keywords=frozenset(spec.keywords),
                is_token=True,
                counters={},
            )
            state.cards[tid] = token
        created.append(token)
    return tuple(created)


def resolve_sins_of_the_father_chapter_3(
    state: Any,
    *,
    target_player: str,
    opponents: Sequence[str],
) -> dict[str, Any]:
    """Chapter III: Exile target player's graveyard; each opponent loses life equal to creature cards exiled."""
    gy_cards = [
        c
        for c in list(state.cards.values())
        if getattr(c, "owner", None) == target_player and getattr(c, "zone", None) == "graveyard"
    ]
    creature_cards_exiled = 0
    exiled_ids: list[str] = []
    for card in gy_cards:
        card.zone = "exile"
        exiled_ids.append(card.object_id)
        if _is_creature_card(card):
            creature_cards_exiled += 1
    for opp in opponents:
        state.life[opp] = int(state.life.get(opp, 0)) - creature_cards_exiled
    return {
        "exiled_ids": tuple(exiled_ids),
        "creature_cards_exiled": creature_cards_exiled,
        "life_lost_each_opponent": creature_cards_exiled,
    }


# ---------------------------------------------------------------------------
# 2. Starfleet Communicator
# ---------------------------------------------------------------------------


def count_other_communicator_creatures(
    state: Any,
    *,
    controller: str,
    attacking_creature_id: str,
) -> int:
    """Count other creatures ``controller`` controls with a Communicator attached."""
    qualifying: set[str] = set()
    for perm in state.cards.values():
        if getattr(perm, "zone", None) != "battlefield":
            continue
        if not _has_subtype(perm, COMMUNICATOR_SUBTYPE):
            continue
        host_id = getattr(perm, "attached_to", None)
        if not host_id or host_id == attacking_creature_id:
            continue
        host = state.cards.get(host_id)
        if (
            host is not None
            and getattr(host, "zone", None) == "battlefield"
            and getattr(host, "controller", None) == controller
            and _is_creature_card(host)
        ):
            qualifying.add(host_id)
    return len(qualifying)


def resolve_starfleet_communicator_attack(
    state: Any,
    *,
    controller: str,
    attacking_creature_id: str,
    chosen_land_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Resolve the granted attack trigger.

    Scryfall ruling (2026-10-07):
    - ``X`` is calculated ONLY ONCE, as the ability resolves.
    - Draw ``X`` cards, then may put up to ``X`` land cards from hand onto the battlefield tapped.
    """
    x_value = count_other_communicator_creatures(
        state,
        controller=controller,
        attacking_creature_id=attacking_creature_id,
    )
    drawn_ids: list[str] = []
    library = state.libraries.get(controller, [])
    for _ in range(x_value):
        if not library:
            break
        card_id = library.pop(0)
        card = state.cards[card_id]
        card.zone = "hand"
        drawn_ids.append(card_id)

    placed_land_ids: list[str] = []
    for land_id in chosen_land_ids:
        if len(placed_land_ids) >= x_value:
            break
        card = state.cards.get(land_id)
        if (
            card is None
            or getattr(card, "owner", None) != controller
            or getattr(card, "zone", None) != "hand"
            or not _is_land_card(card)
        ):
            raise ValueError(f"Illegal land choice for Starfleet Communicator: {land_id!r}")
        card.zone = "battlefield"
        card.controller = controller
        card.tapped = True
        placed_land_ids.append(land_id)

    return {
        "x_calculated_once": x_value,
        "drawn_ids": tuple(drawn_ids),
        "placed_land_ids": tuple(placed_land_ids),
    }


# ---------------------------------------------------------------------------
# 3. T'Pring, Never Parted
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TPringFightDelayedBinding:
    source_id: str
    controller: str
    fought_logical_ids: frozenset[str]
    turn_number: int


def resolve_tpring_fight(
    state: Any,
    *,
    source_id: str,
    controller: str,
    own_creature_id: str,
    opponent_creature_id: str,
    choose_to_fight: bool,
    turn_number: int,
) -> TPringFightDelayedBinding | None:
    """Resolve Kal-if-fee ETB trigger: choose another creature you control and an opponent's creature."""
    if own_creature_id == source_id:
        raise ValueError("T'Pring must choose another creature you control")
    own = state.cards.get(own_creature_id)
    opp = state.cards.get(opponent_creature_id)
    if own is None or opp is None:
        raise ValueError("Both fight targets must exist")
    if getattr(own, "zone", None) != "battlefield" or getattr(opp, "zone", None) != "battlefield":
        raise ValueError("Both fight targets must be on the battlefield")
    if getattr(own, "controller", None) != controller:
        raise ValueError("First target must be a creature you control")
    if getattr(opp, "controller", None) == controller:
        raise ValueError("Second target must be a creature an opponent controls")
    if not (_is_creature_card(own) and _is_creature_card(opp)):
        raise ValueError("Both fight targets must be creatures")

    if not choose_to_fight:
        return None

    own_power = max(0, int(getattr(own, "power", 0) or 0))
    opp_power = max(0, int(getattr(opp, "power", 0) or 0))
    own.damage_marked = int(getattr(own, "damage_marked", 0) or 0) + opp_power
    opp.damage_marked = int(getattr(opp, "damage_marked", 0) or 0) + own_power

    binding = TPringFightDelayedBinding(
        source_id=source_id,
        controller=controller,
        fought_logical_ids=frozenset({own.logical_object_id, opp.logical_object_id}),
        turn_number=turn_number,
    )
    if not hasattr(state, "tpring_bindings"):
        state.tpring_bindings = []
    state.tpring_bindings.append(binding)
    return binding


def resolve_tpring_delayed_die_draw(
    state: Any,
    *,
    died_logical_id: str,
    turn_number: int,
) -> int:
    """Draw a card for each active T'Pring delayed binding whose fought creature dies this turn."""
    draws = 0
    for binding in getattr(state, "tpring_bindings", ()):
        if binding.turn_number != turn_number:
            continue
        if died_logical_id in binding.fought_logical_ids:
            library = state.libraries.get(binding.controller, [])
            if library:
                card_id = library.pop(0)
                state.cards[card_id].zone = "hand"
                draws += 1
    return draws


# ---------------------------------------------------------------------------
# 4. The Best of Both Worlds
# ---------------------------------------------------------------------------


def _linked_assimilated_ids(state: Any, saga_id: str) -> list[str]:
    mapping = getattr(state, "assimilated_by_saga", None)
    if mapping is None:
        mapping = {}
        state.assimilated_by_saga = mapping
    return mapping.setdefault(saga_id, [])


def resolve_best_of_both_worlds_chapter_1(
    state: Any,
    *,
    saga_id: str,
    controller: str,
    target_creature_id: str,
    extra_non_creature_subtypes: Iterable[str] = (),
) -> str:
    """Chapter I: Assimilate target nonartifact creature an opponent controls and link it to the Saga."""
    target = state.cards.get(target_creature_id)
    if target is None or getattr(target, "zone", None) != "battlefield":
        raise ValueError("Target creature must be on the battlefield")
    if not _is_creature_card(target):
        raise ValueError("Target must be a creature")
    if _is_artifact(target):
        raise ValueError("Target must be a nonartifact creature")
    if getattr(target, "controller", None) == controller:
        raise ValueError("Target must be controlled by an opponent")

    new_type = assimilate_permanent(
        target,
        new_controller=controller,
        extra_non_creature_subtypes=extra_non_creature_subtypes,
    )
    linked = _linked_assimilated_ids(state, saga_id)
    if target.object_id not in linked:
        linked.append(target.object_id)
    return new_type


def resolve_best_of_both_worlds_chapter_3(
    state: Any,
    *,
    saga_id: str,
) -> dict[str, Any]:
    """Chapter III: Exile all linked assimilated permanents, then return them under owners' control.

    Scryfall rulings (2026-10-07):
    - If chapter I assimilated more than one creature (e.g., copied), exile and return ALL of them.
    - Exiles each linked permanent even if no longer a Borg, no longer a creature, or no longer
      under the Saga controller's control.
    - Auras attached to an exiled permanent go to their owners' graveyards; Equipment becomes
      unattached and remains on the battlefield; counters cease to exist.
    - Returned permanents are new objects (new ``logical_object_id``) under their owners' control.
    """
    linked = list(_linked_assimilated_ids(state, saga_id))
    exiled_ids: list[str] = []
    returned_ids: list[str] = []
    detached_auras: list[str] = []
    unattached_equipment: list[str] = []

    for perm_id in linked:
        perm = state.cards.get(perm_id)
        if perm is None or getattr(perm, "zone", None) != "battlefield":
            continue
        # Detach Auras (to owner's GY) and Equipment (unattached on battlefield).
        for other in list(state.cards.values()):
            if getattr(other, "zone", None) != "battlefield":
                continue
            if getattr(other, "attached_to", None) != perm_id:
                continue
            other.attached_to = None
            if _has_subtype(other, "Aura"):
                other.zone = "graveyard"
                detached_auras.append(other.object_id)
            elif _has_subtype(other, "Equipment"):
                unattached_equipment.append(other.object_id)

        # Exile and clear counters / temporary state.
        perm.zone = "exile"
        perm.counters = {}
        perm.damage_marked = 0
        exiled_ids.append(perm_id)

    # Return all exiled cards to the battlefield under their owners' control as new objects.
    for perm_id in exiled_ids:
        perm = state.cards[perm_id]
        perm.zone = "battlefield"
        perm.controller = perm.owner
        perm.logical_object_id = _next_object_id(state, "obj")
        if hasattr(perm, "base_type_line") and perm.base_type_line:
            perm.type_line = perm.base_type_line
        returned_ids.append(perm_id)

    state.assimilated_by_saga[saga_id] = []
    return {
        "exiled_ids": tuple(exiled_ids),
        "returned_ids": tuple(returned_ids),
        "detached_auras": tuple(detached_auras),
        "unattached_equipment": tuple(unattached_equipment),
    }


# ---------------------------------------------------------------------------
# 5. The Borg Queen
# ---------------------------------------------------------------------------


def resolve_borg_queen_trigger(
    state: Any,
    *,
    controller: str,
    target_opponent: str,
    rng: random.Random | None = None,
    extra_non_creature_subtypes: Iterable[str] = (),
) -> dict[str, Any]:
    """Whenever The Borg Queen enters or attacks: target opponent exiles until a creature card;
    assimilate that card and put the rest on the bottom in a random order.
    """
    library = state.libraries.get(target_opponent, [])
    exiled_other_ids: list[str] = []
    assimilated_id: str | None = None
    assimilated_type_line: str | None = None

    while library:
        card_id = library.pop(0)
        card = state.cards[card_id]
        card.zone = "exile"
        if _is_creature_card(card):
            assimilated_id = card_id
            assimilated_type_line = assimilate_permanent(
                card,
                new_controller=controller,
                extra_non_creature_subtypes=extra_non_creature_subtypes,
            )
            break
        exiled_other_ids.append(card_id)

    if exiled_other_ids:
        shuffled = list(exiled_other_ids)
        if rng is not None:
            rng.shuffle(shuffled)
        else:
            random.Random(0).shuffle(shuffled)
        for cid in shuffled:
            state.cards[cid].zone = "library"
            library.append(cid)

    return {
        "assimilated_id": assimilated_id,
        "assimilated_type_line": assimilated_type_line,
        "bottomed_ids": tuple(exiled_other_ids),
    }


# ---------------------------------------------------------------------------
# 6. The Guardian of Forever
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GuardianDelayedReturnBinding:
    card_id: str
    logical_object_id: str
    owner: str


def activate_guardian_of_forever(
    state: Any,
    *,
    source_id: str,
    controller: str,
    sacrificed_creature_id: str,
) -> GuardianDelayedReturnBinding:
    """``{4}``, Sacrifice another nontoken creature: schedule return at the beginning of next end step."""
    if sacrificed_creature_id == source_id:
        raise ValueError("The Guardian of Forever cannot sacrifice itself")
    card = state.cards.get(sacrificed_creature_id)
    if card is None or getattr(card, "zone", None) != "battlefield":
        raise ValueError("Sacrificed creature must be on the battlefield")
    if getattr(card, "controller", None) != controller:
        raise ValueError("Sacrificed creature must be controlled by you")
    if not _is_creature_card(card):
        raise ValueError("Sacrificed permanent must be a creature")
    if getattr(card, "is_token", False):
        raise ValueError("Sacrificed creature must be nontoken")

    card.zone = "graveyard"
    card.counters = {}
    card.damage_marked = 0
    card.logical_object_id = _next_object_id(state, "obj")
    binding = GuardianDelayedReturnBinding(
        card_id=card.object_id,
        logical_object_id=card.logical_object_id,
        owner=card.owner,
    )
    if not hasattr(state, "guardian_returns"):
        state.guardian_returns = []
    state.guardian_returns.append(binding)
    return binding


def resolve_guardian_of_forever_delayed_return(
    state: Any,
    *,
    binding: GuardianDelayedReturnBinding,
) -> bool:
    """At the beginning of the next end step, return that card under its owner's control if still in GY."""
    card = state.cards.get(binding.card_id)
    if (
        card is None
        or getattr(card, "zone", None) != "graveyard"
        or getattr(card, "logical_object_id", None) != binding.logical_object_id
    ):
        return False
    card.zone = "battlefield"
    card.controller = binding.owner
    card.logical_object_id = _next_object_id(state, "obj")
    return True


__all__ = [
    "ASSIMILATED_CREATURE_SUBTYPE",
    "BEST_OF_BOTH_WORLDS_CAPABILITY",
    "BEST_OF_BOTH_WORLDS_NAME",
    "BEST_OF_BOTH_WORLDS_ORACLE_ID",
    "BORG_QUEEN_CAPABILITY",
    "BORG_QUEEN_NAME",
    "BORG_QUEEN_ORACLE_ID",
    "COMMUNICATOR_SUBTYPE",
    "GUARDIAN_OF_FOREVER_CAPABILITY",
    "GUARDIAN_OF_FOREVER_NAME",
    "GUARDIAN_OF_FOREVER_ORACLE_ID",
    "KLINGON_WARRIOR_TOKEN_NAME",
    "P2_SA_09_CAPABILITIES",
    "P2_SA_09_ORACLE_IDS",
    "SINS_OF_THE_FATHER_CAPABILITY",
    "SINS_OF_THE_FATHER_NAME",
    "SINS_OF_THE_FATHER_ORACLE_ID",
    "STARFLEET_COMMUNICATOR_CAPABILITY",
    "STARFLEET_COMMUNICATOR_NAME",
    "STARFLEET_COMMUNICATOR_ORACLE_ID",
    "TPRING_CAPABILITY",
    "TPRING_NAME",
    "TPRING_ORACLE_ID",
    "GuardianDelayedReturnBinding",
    "KlingonWarriorTokenSpec",
    "TPringFightDelayedBinding",
    "activate_guardian_of_forever",
    "apply_assimilate_type_change",
    "assimilate_permanent",
    "count_other_communicator_creatures",
    "resolve_best_of_both_worlds_chapter_1",
    "resolve_best_of_both_worlds_chapter_3",
    "resolve_borg_queen_trigger",
    "resolve_guardian_of_forever_delayed_return",
    "resolve_sins_of_the_father_chapter_2",
    "resolve_sins_of_the_father_chapter_3",
    "resolve_starfleet_communicator_attack",
    "resolve_tpring_delayed_die_draw",
    "resolve_tpring_fight",
]
