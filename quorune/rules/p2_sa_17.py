"""Typed rules helpers for Stage A ``sa-17`` (6 Commander precon cards).

Cards covered (5 wired residual faces; 1 already-exact preserved untouched):
- ``Soothsaying`` (front:n2 ``{X}: Look at the top X cards of your library, then put them back in any order.``; front:n1 shuffle preserved)
- ``Space Beleren`` (front:n1 Space sculptor, front:n2 +1 sector-blocking restriction, front:n3 -1 +1/+1 counters in chosen sector, front:n4 -5 destroy all creatures in chosen sector)
- ``Vesuvan Drifter`` (front:n3 beginning-of-combat optional reveal & copy until EOT with flying; front:n1 Flying and front:n2 top-card look preserved)
- ``Ancient Cornucopia`` (front:n1 once-each-turn colored spell cast trigger gain 1 life per color; front:n2 any-color mana ability preserved)
- ``Grove of the Guardian`` (already ``exact=True`` — NOT modified or registered in ``P2_FACE_HANDLERS``)
- ``Gruff Triplets`` (front:n2 nontoken ETB create two token copies, front:n3 dies trigger +1/+1 counters equal to LKI power on each controlled creature named Gruff Triplets; front:n1 Trample preserved)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Soothsaying",
    "Space Beleren",
    "Vesuvan Drifter",
    "Ancient Cornucopia",
    "Grove of the Guardian",
    "Gruff Triplets",
)

WIRED_CARDS: tuple[str, ...] = (
    "Soothsaying",
    "Space Beleren",
    "Vesuvan Drifter",
    "Ancient Cornucopia",
    "Gruff Triplets",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Grove of the Guardian",)

SOOTHSAING_CAPABILITY = "activation.announced_x.look_top_x_reorder"
SOOTHSAYING_CAPABILITY = SOOTHSAING_CAPABILITY
SPACE_BELEREN_CAPABILITY = "planeswalker.space_sculptor.sector_abilities"
VESUVAN_DRIFTER_CAPABILITY = "trigger.combat_begin.reveal_top_copy_until_eot_with_flying"
ANCIENT_CORNUCOPIA_CAPABILITY = (
    "trigger.spell_cast.colored_gain_life_per_color_once_each_turn"
)
GRUFF_TRIPLETS_CAPABILITY = (
    "trigger.etb_nontoken_copy_two_and_dies_counters_named"
)

SECTORS: tuple[str, ...] = ("alpha", "beta", "gamma")
_SECTOR_SET = frozenset(SECTORS)
_VALID_COLORS = frozenset({"W", "U", "B", "R", "G"})


def _normalize_types(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _card_types(card: Mapping[str, Any]) -> frozenset[str]:
    card_types = card.get("card_types")
    if isinstance(card_types, (list, tuple, set, frozenset)):
        return _normalize_types(card_types)
    type_line = str(card.get("type_line") or "")
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return _normalize_types(left.split())


def _is_creature(card: Mapping[str, Any]) -> bool:
    return "creature" in _card_types(card)


def _has_space_sculptor(card: Mapping[str, Any]) -> bool:
    if card.get("space_sculptor"):
        return True
    if card.get("name") == "Space Beleren":
        return True
    oracle_text = str(card.get("oracle_text") or "")
    return "space sculptor" in oracle_text.casefold()


# ---------------------------------------------------------------------------
# Soothsaying
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SoothsayingReorderResult:
    """Result of resolving Soothsaying's ``{X}: Look at the top X cards`` ability."""

    announced_x: int
    looked_count: int
    reordered_top: tuple[str, ...]
    library_after: tuple[str, ...]


def resolve_soothsaying_look_reorder(
    library: Sequence[str],
    *,
    announced_x: int,
    new_order: Sequence[str] | None = None,
) -> SoothsayingReorderResult:
    """Look at the top ``announced_x`` cards of ``library`` and put them back in any order.

    If ``announced_x`` exceeds the library size, looks at all cards in the library.
    The top slice is index ``0:looked_count``.
    """
    if isinstance(announced_x, bool) or not isinstance(announced_x, int) or announced_x < 0:
        raise ValueError(f"announced_x must be a non-negative integer, got {announced_x!r}")
    lib = tuple(library)
    looked_count = min(announced_x, len(lib))
    top = lib[:looked_count]
    rest = lib[looked_count:]
    if new_order is None:
        ordered = top
    else:
        ordered = tuple(new_order)
        if len(ordered) != looked_count or sorted(ordered) != sorted(top):
            raise ValueError(
                "new_order must be a permutation of the exact top cards looked at"
            )
    return SoothsayingReorderResult(
        announced_x=announced_x,
        looked_count=looked_count,
        reordered_top=ordered,
        library_after=ordered + rest,
    )


# ---------------------------------------------------------------------------
# Space Beleren
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SpaceBelerenState:
    """Tracks sector assignments and Space Beleren's +1 blocking restriction."""

    assignments: Mapping[str, str] = field(default_factory=dict)
    blocking_restricted_this_turn: bool = False

    def sector_of(self, object_id: str) -> str | None:
        return self.assignments.get(object_id)


def assign_sectors_sba(
    battlefield: Sequence[Mapping[str, Any]],
    state: SpaceBelerenState,
    *,
    turn_order: Sequence[str],
    choices: Mapping[str, str],
) -> tuple[SpaceBelerenState, tuple[str, ...]]:
    """Apply Space Beleren's space sculptor state-based action.

    Returns ``(new_state, assignment_order)`` where ``assignment_order`` lists the
    object IDs newly assigned in exact ruling order:
    - If no permanent with space sculptor is on the battlefield, all sector
      assignments are cleared immediately (and the +1 restriction stops applying).
    - Otherwise, unassigned creatures are assigned by their controllers:
      non-controllers of any space sculptor permanent assign first in ``turn_order``,
      then controllers of a space sculptor permanent assign in ``turn_order``.
    - Existing assignments are preserved (even across controller changes or when
      a second Space Beleren enters).
    - Copying a creature does not copy its sector assignment (new object ID starts
      unassigned and may be assigned to any sector).
    """
    sculptor_controllers = {
        str(perm.get("controller") or "")
        for perm in battlefield
        if _has_space_sculptor(perm)
    }
    if not sculptor_controllers:
        return SpaceBelerenState(assignments={}, blocking_restricted_this_turn=False), ()

    live_creature_ids = {
        str(perm["object_id"])
        for perm in battlefield
        if _is_creature(perm) and perm.get("object_id") is not None
    }
    kept: dict[str, str] = {
        oid: sec
        for oid, sec in state.assignments.items()
        if oid in live_creature_ids and sec in _SECTOR_SET
    }

    unassigned_by_controller: dict[str, list[str]] = {}
    for perm in battlefield:
        if not _is_creature(perm):
            continue
        oid = str(perm["object_id"])
        if oid in kept:
            continue
        ctrl = str(perm.get("controller") or "")
        unassigned_by_controller.setdefault(ctrl, []).append(oid)

    non_controllers = [p for p in turn_order if p not in sculptor_controllers]
    controllers = [p for p in turn_order if p in sculptor_controllers]
    ordered_players = non_controllers + controllers

    assigned_order: list[str] = []
    for player in ordered_players:
        for oid in unassigned_by_controller.get(player, ()):
            sector = choices.get(oid)
            if sector not in _SECTOR_SET:
                raise ValueError(
                    f"Missing or invalid sector choice {sector!r} for creature {oid!r}; "
                    f"expected one of {SECTORS}"
                )
            kept[oid] = sector
            assigned_order.append(oid)

    return (
        SpaceBelerenState(
            assignments=kept,
            blocking_restricted_this_turn=state.blocking_restricted_this_turn,
        ),
        tuple(assigned_order),
    )


def activate_space_beleren_plus_one(
    state: SpaceBelerenState,
    *,
    has_space_sculptor_on_battlefield: bool,
) -> SpaceBelerenState:
    """Resolve Space Beleren's +1 loyalty ability."""
    if not has_space_sculptor_on_battlefield:
        return SpaceBelerenState(assignments={}, blocking_restricted_this_turn=False)
    return SpaceBelerenState(
        assignments=dict(state.assignments),
        blocking_restricted_this_turn=True,
    )


def space_beleren_can_block(
    state: SpaceBelerenState,
    attacker_id: str,
    blocker_id: str,
    *,
    has_space_sculptor_on_battlefield: bool,
) -> bool:
    """Return True if ``blocker_id`` may block ``attacker_id`` under Space Beleren's rules.

    Sectors never restrict blocking unless both:
    - a permanent with space sculptor is currently on the battlefield, AND
    - Space Beleren's +1 ability has been activated this turn.
    """
    if not has_space_sculptor_on_battlefield or not state.blocking_restricted_this_turn:
        return True
    attacker_sector = state.sector_of(attacker_id)
    blocker_sector = state.sector_of(blocker_id)
    if attacker_sector is None or blocker_sector is None:
        return True
    return attacker_sector == blocker_sector


def resolve_space_beleren_minus_one(
    battlefield: Sequence[Mapping[str, Any]],
    state: SpaceBelerenState,
    *,
    chosen_sector: str,
) -> tuple[str, ...]:
    """Resolve Space Beleren's -1 ability (sector chosen as the ability resolves)."""
    if chosen_sector not in _SECTOR_SET:
        raise ValueError(f"Invalid sector {chosen_sector!r}; expected one of {SECTORS}")
    return tuple(
        str(perm["object_id"])
        for perm in battlefield
        if _is_creature(perm) and state.sector_of(str(perm["object_id"])) == chosen_sector
    )


def resolve_space_beleren_minus_five(
    battlefield: Sequence[Mapping[str, Any]],
    state: SpaceBelerenState,
    *,
    chosen_sector: str,
) -> tuple[str, ...]:
    """Resolve Space Beleren's -5 ability (destroy all creatures in chosen sector)."""
    if chosen_sector not in _SECTOR_SET:
        raise ValueError(f"Invalid sector {chosen_sector!r}; expected one of {SECTORS}")
    return tuple(
        str(perm["object_id"])
        for perm in battlefield
        if _is_creature(perm) and state.sector_of(str(perm["object_id"])) == chosen_sector
    )


def space_beleren_change_controller(
    state: SpaceBelerenState,
    object_id: str,
) -> SpaceBelerenState:
    """Changing controllers keeps a creature's existing sector assignment."""
    return SpaceBelerenState(
        assignments=dict(state.assignments),
        blocking_restricted_this_turn=state.blocking_restricted_this_turn,
    )


# ---------------------------------------------------------------------------
# Vesuvan Drifter
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VesuvanDrifterCopyResult:
    """Outcome of Vesuvan Drifter's beginning-of-combat reveal trigger."""

    revealed_card: Mapping[str, Any] | None
    became_copy: bool
    copied_name: str
    copied_power: int | str | None
    copied_toughness: int | str | None
    copied_mana_cost: str
    x_value_in_mana_cost: int
    has_flying: bool
    has_look_at_top_ability: bool
    duration: str


def vesuvan_drifter_can_look_at_top(
    *,
    is_copying_other: bool,
    in_action_lock: bool = False,
    other_look_effect: bool = False,
) -> bool:
    """Return True if the controller may look at the top card of their library.

    Per Scryfall rulings:
    - While copying another creature card, Vesuvan Drifter loses its own look ability
      unless another effect grants it.
    - While casting a spell, playing a land, or activating an ability (``in_action_lock``),
      the player cannot look at a newly exposed top card until finished.
    """
    if in_action_lock:
        return False
    if is_copying_other:
        return other_look_effect
    return True


def resolve_vesuvan_drifter_combat_trigger(
    top_card: Mapping[str, Any] | None,
    *,
    choose_reveal: bool,
) -> VesuvanDrifterCopyResult:
    """Resolve Vesuvan Drifter's beginning-of-combat trigger.

    Copies only what is printed on the revealed creature card plus flying until end
    of turn. Non-copy effects (counters, Auras, Equipment) remain applied separately.
    """
    if not choose_reveal or top_card is None or not _is_creature(top_card):
        return VesuvanDrifterCopyResult(
            revealed_card=top_card if choose_reveal else None,
            became_copy=False,
            copied_name="Vesuvan Drifter",
            copied_power=2,
            copied_toughness=4,
            copied_mana_cost="{2}{U}",
            x_value_in_mana_cost=0,
            has_flying=True,
            has_look_at_top_ability=True,
            duration="default",
        )
    mana_cost = str(top_card.get("mana_cost") or "")
    return VesuvanDrifterCopyResult(
        revealed_card=top_card,
        became_copy=True,
        copied_name=str(top_card.get("name") or ""),
        copied_power=top_card.get("power"),
        copied_toughness=top_card.get("toughness"),
        copied_mana_cost=mana_cost,
        x_value_in_mana_cost=0 if "{X}" in mana_cost else 0,
        has_flying=True,
        has_look_at_top_ability=False,
        duration="until_end_of_turn",
    )


# ---------------------------------------------------------------------------
# Ancient Cornucopia
# ---------------------------------------------------------------------------


def spell_color_count(colors: Iterable[str]) -> int:
    """Count distinct WUBRG colors on a spell (0 to 5), not mana symbols or mana spent."""
    normalized = {
        c.strip().upper()
        for c in colors
        if isinstance(c, str) and c.strip().upper() in _VALID_COLORS
    }
    return len(normalized)


@dataclass(frozen=True, slots=True)
class AncientCornucopiaResult:
    triggered: bool
    life_gained: int
    used_this_turn_after: bool
    used_last_known_info: bool


def resolve_ancient_cornucopia_cast(
    *,
    spell_colors: Iterable[str],
    used_this_turn: bool,
    choose_gain: bool,
    spell_countered_before_resolution: bool = False,
) -> AncientCornucopiaResult:
    """Resolve Ancient Cornucopia's triggered ability on spell cast.

    - Only triggers for spells that are one or more colors.
    - If ``used_this_turn`` is True, the ability does not trigger again that turn.
    - If the controller chooses NOT to gain life, ``used_this_turn_after`` stays False,
      so it can trigger on a later colored spell the same turn.
    - Resolves before the spell and uses last known information if countered.
    """
    if used_this_turn:
        return AncientCornucopiaResult(
            triggered=False,
            life_gained=0,
            used_this_turn_after=True,
            used_last_known_info=False,
        )
    count = spell_color_count(spell_colors)
    if count == 0:
        return AncientCornucopiaResult(
            triggered=False,
            life_gained=0,
            used_this_turn_after=False,
            used_last_known_info=False,
        )
    if not choose_gain:
        return AncientCornucopiaResult(
            triggered=True,
            life_gained=0,
            used_this_turn_after=False,
            used_last_known_info=spell_countered_before_resolution,
        )
    return AncientCornucopiaResult(
        triggered=True,
        life_gained=count,
        used_this_turn_after=True,
        used_last_known_info=spell_countered_before_resolution,
    )


# ---------------------------------------------------------------------------
# Gruff Triplets
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GruffTripletsEtbResult:
    triggered: bool
    tokens_created: int
    token_definition: Mapping[str, Any] | None


def resolve_gruff_triplets_etb(
    *,
    is_token: bool,
    source_name: str = "Gruff Triplets",
) -> GruffTripletsEtbResult:
    """Resolve Gruff Triplets' intervening-if ETB trigger."""
    if is_token:
        return GruffTripletsEtbResult(
            triggered=False,
            tokens_created=0,
            token_definition=None,
        )
    return GruffTripletsEtbResult(
        triggered=True,
        tokens_created=2,
        token_definition={
            "name": source_name,
            "is_token": True,
            "copy_of": source_name,
            "power": 3,
            "toughness": 3,
            "keywords": ("Trample",),
        },
    )


@dataclass(frozen=True, slots=True)
class GruffTripletsDiesResult:
    counters_per_creature: int
    recipient_ids: tuple[str, ...]


def resolve_gruff_triplets_dies(
    battlefield: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    last_known_power: int,
) -> GruffTripletsDiesResult:
    """Resolve Gruff Triplets' dies trigger.

    Puts a number of +1/+1 counters equal to last-known power (minimum 0) on each
    creature ``controller`` controls named ``Gruff Triplets``.
    """
    counters = max(0, int(last_known_power))
    recipients = tuple(
        str(perm["object_id"])
        for perm in battlefield
        if _is_creature(perm)
        and str(perm.get("controller") or "") == controller
        and str(perm.get("name") or "") == "Gruff Triplets"
    )
    return GruffTripletsDiesResult(
        counters_per_creature=counters,
        recipient_ids=recipients,
    )
