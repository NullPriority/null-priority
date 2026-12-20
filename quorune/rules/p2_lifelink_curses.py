from __future__ import annotations

"""Shared-mechanic rules helpers for the P2 Lifelink & Curse Auras family.

Covers the 7 cards in ``p2-lifelink-crs``:
- ``G'raha Tia, Scion Reborn`` (noncreature cast trigger, pay X=MV life, 1/1 Hero + X +1/+1 counters, once/turn)
- ``Glass-Cast Heart`` (Vampire attack batch -> Blood token, pay 1 life -> lifelink Vampire token, sac 13 Blood -> drain 13)
- ``Krile Baldesion`` (noncreature cast trigger, return GY creature with MV==spell MV, once/turn)
- ``Mog, Moogle Warrior`` (end step Dance: optional discard/draw, bool creature -> 1/2 lifelink Moogle, then bool noncreature -> +1/+1 to all Moogles)
- ``Curse of Vitality`` (enchant player, direct-attack trigger -> controller + each attacking opponent gain 2 life)
- ``Archnemesis`` (enchant opponent, attack enchanted -> lose 2/draw 1/gain 2; attacked by player -> optional reattach)
- ``Become the Pilot`` (enchant noncommander creature, control + +2/+2 + conditional unblockability vs non-owner)

This module is pure and deterministic (no mutation of external game state).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
import re
from typing import Any


FAMILY_ID = "p2-lifelink-crs"
FAMILY_CARDS: tuple[str, ...] = (
    "G'raha Tia, Scion Reborn",
    "Glass-Cast Heart",
    "Krile Baldesion",
    "Mog, Moogle Warrior",
    "Curse of Vitality",
    "Archnemesis",
    "Become the Pilot",
)

CAPABILITIES: dict[str, str] = {
    "graha_tia_noncreature_cast_hero": "trigger.cast.noncreature_pay_mv_life_hero_token_once_per_turn",
    "glass_cast_heart_vampire_blood": "trigger.attack.vampire_batch_create_blood_token",
    "glass_cast_heart_vampire_token": "activated.create_lifelink_vampire_token_pay_life",
    "glass_cast_heart_drain_thirteen": "activated.sacrifice_self_and_thirteen_blood_drain",
    "krile_baldesion_graveyard_return": "trigger.cast.noncreature_return_matching_mv_creature_once_per_turn",
    "mog_moogle_warrior_dance": "trigger.end_step.dance_discard_draw_moogle_counters",
    "curse_of_vitality_attack_life": "trigger.attack.enchanted_player_controller_and_attackers_gain_life",
    "archnemesis_attack_drain_draw": "trigger.attack.enchanted_opponent_lose_life_draw_gain_life",
    "archnemesis_reattach_attacker": "trigger.attack.attacked_player_optional_reattach_aura",
    "become_the_pilot_control_evasion": "continuous.aura.noncommander_control_pump_owner_only_block",
}

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


# ---------------------------------------------------------------------------
# Shared Helpers
# ---------------------------------------------------------------------------


def _require_nonneg_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {value!r}")
    return value


def _normalize_types(types: Iterable[str]) -> frozenset[str]:
    return frozenset(str(t).strip().casefold() for t in types if str(t).strip())


def is_noncreature_spell(type_line_types: Iterable[str]) -> bool:
    """Return True if a spell does not have the creature card type."""
    return "creature" not in _normalize_types(type_line_types)


def committed_spell_mana_value(mana_value: Any) -> int:
    """Validate and return a spell's committed mana value on the stack.

    Per CR 202.3e and card rulings, this value includes the chosen value of X
    for spells on the stack and ignores cost reductions, increases, and
    alternative/additional costs.
    """
    if isinstance(mana_value, bool) or not isinstance(mana_value, (int, float)):
        raise ValueError(f"Spell mana value must be numeric, got {mana_value!r}")
    if float(mana_value).is_integer() and mana_value >= 0:
        return int(mana_value)
    raise ValueError(f"Spell mana value must be a non-negative integer, got {mana_value!r}")


def graveyard_card_mana_value(mana_cost: str | None, *, fallback_mana_value: int | None = None) -> int:
    """Compute a card's mana value in a graveyard, treating ``{X}`` as 0 (CR 202.3e)."""
    if not mana_cost:
        if fallback_mana_value is not None:
            return _require_nonneg_int(fallback_mana_value, "fallback_mana_value")
        return 0
    total = 0
    for token in _MANA_SYMBOL_RE.findall(mana_cost):
        upper = token.strip().upper()
        if upper == "X" or upper == "Y" or upper == "Z":
            continue
        if upper.isdigit():
            total += int(upper)
            continue
        if "/" in upper:
            # Hybrid / Phyrexian / monocolored hybrid (e.g. 2/W -> 2, W/P -> 1, W/U -> 1)
            parts = upper.split("/")
            numeric = [int(p) for p in parts if p.isdigit()]
            total += max(numeric) if numeric else 1
            continue
        total += 1
    return total


@dataclass(frozen=True, slots=True)
class AttackDeclaration:
    """One creature's declared attack recipient."""

    attacker_id: str
    controller: str
    recipient_kind: str  # "player", "planeswalker", or "battle"
    recipient_id: str
    recipient_controller: str | None = None

    def attacks_player_directly(self, player_id: str) -> bool:
        return self.recipient_kind == "player" and self.recipient_id == player_id


@dataclass(frozen=True, slots=True)
class TokenSpec:
    """Immutable description of a token created by this mechanic family."""

    name: str
    types: tuple[str, ...]
    subtypes: tuple[str, ...]
    colors: tuple[str, ...]
    power: int | None = None
    toughness: int | None = None
    keywords: tuple[str, ...] = ()
    counters: Mapping[str, int] = field(default_factory=dict)
    activated_ability_text: str | None = None


def blood_token_spec() -> TokenSpec:
    """Standard Blood artifact token."""
    return TokenSpec(
        name="Blood",
        types=("Artifact",),
        subtypes=("Blood",),
        colors=(),
        activated_ability_text='{1}, {T}, Discard a card, Sacrifice this token: Draw a card.',
    )


def hero_token_spec(plus_one_counters: int = 0) -> TokenSpec:
    """1/1 colorless Hero creature token with X +1/+1 counters (G'raha Tia)."""
    count = _require_nonneg_int(plus_one_counters, "plus_one_counters")
    counters = {"+1/+1": count} if count > 0 else {}
    return TokenSpec(
        name="Hero",
        types=("Creature",),
        subtypes=("Hero",),
        colors=(),
        power=1,
        toughness=1,
        counters=counters,
    )


def lifelink_vampire_token_spec() -> TokenSpec:
    """1/1 white and black Vampire creature token with lifelink (Glass-Cast Heart)."""
    return TokenSpec(
        name="Vampire",
        types=("Creature",),
        subtypes=("Vampire",),
        colors=("W", "B"),
        power=1,
        toughness=1,
        keywords=("Lifelink",),
    )


def moogle_token_spec() -> TokenSpec:
    """1/2 white Moogle creature token with lifelink (Mog, Moogle Warrior)."""
    return TokenSpec(
        name="Moogle",
        types=("Creature",),
        subtypes=("Moogle",),
        colors=("W",),
        power=1,
        toughness=2,
        keywords=("Lifelink",),
    )


# ---------------------------------------------------------------------------
# 1. G'raha Tia, Scion Reborn
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GrahaTiaResolution:
    """Outcome of resolving G'raha Tia's Throw Wide the Gates trigger."""

    triggered: bool
    life_paid: int
    token: TokenSpec | None
    turn_limit_consumed: bool
    reason: str


def should_trigger_graha_tia(
    *,
    caster: str,
    source_controller: str,
    spell_types: Iterable[str],
    already_used_this_turn: bool,
) -> bool:
    """True when G'raha Tia's noncreature cast trigger should trigger."""
    return (
        not already_used_this_turn
        and caster == source_controller
        and is_noncreature_spell(spell_types)
    )


def resolve_graha_tia_trigger(
    *,
    spell_mana_value: int | float,
    controller_life: int,
    already_used_this_turn: bool,
    choose_to_pay: bool,
) -> GrahaTiaResolution:
    """Resolve G'raha Tia, Scion Reborn's Throw Wide the Gates ability.

    Paying X life is optional; ``turn_limit_consumed`` is only set when the
    controller actually pays X life and creates the Hero token ("If you do...
    Do this only once each turn").
    """
    mv = committed_spell_mana_value(spell_mana_value)
    if already_used_this_turn:
        return GrahaTiaResolution(False, 0, None, True, "already_used_this_turn")
    if not choose_to_pay:
        return GrahaTiaResolution(True, 0, None, False, "declined_payment")
    if mv > 0 and controller_life < mv:
        return GrahaTiaResolution(True, 0, None, False, "insufficient_life")
    return GrahaTiaResolution(
        triggered=True,
        life_paid=mv,
        token=hero_token_spec(mv),
        turn_limit_consumed=True,
        reason="paid_and_created_hero",
    )


# ---------------------------------------------------------------------------
# 2. Glass-Cast Heart
# ---------------------------------------------------------------------------


def should_trigger_glass_cast_heart(
    *,
    source_controller: str,
    attacking_permanents: Sequence[Mapping[str, Any]],
) -> bool:
    """True once per declaration when one or more controlled Vampires attack."""
    for perm in attacking_permanents:
        if perm.get("controller") != source_controller:
            continue
        subtypes = _normalize_types(perm.get("subtypes", ()))
        if "vampire" in subtypes:
            return True
    return False


def is_blood_artifact_token(permanent: Mapping[str, Any]) -> bool:
    """True for any artifact token with subtype Blood, even with extra subtypes."""
    if not permanent.get("is_token", False):
        return False
    types = _normalize_types(permanent.get("types", ()))
    subtypes = _normalize_types(permanent.get("subtypes", ()))
    return "artifact" in types and "blood" in subtypes


def can_activate_glass_cast_heart_vampire(
    *,
    is_tapped: bool,
    controller_life: int,
    has_black_mana: bool,
) -> tuple[bool, str]:
    """Check activation legality for ``{B}, {T}, Pay 1 life``."""
    if is_tapped:
        return False, "source_tapped"
    if not has_black_mana:
        return False, "insufficient_mana"
    if controller_life < 1:
        return False, "insufficient_life"
    return True, "ok"


def resolve_glass_cast_heart_drain(
    *,
    is_tapped: bool,
    has_double_black: bool,
    source_on_battlefield: bool,
    source_controller: str,
    controlled_permanents: Sequence[Mapping[str, Any]],
    selected_blood_ids: Sequence[str],
    opponents: Sequence[str],
) -> dict[str, Any]:
    """Validate and resolve Glass-Cast Heart's 13-Blood sacrifice ability."""
    if is_tapped:
        raise ValueError("Glass-Cast Heart is already tapped")
    if not source_on_battlefield:
        raise ValueError("Glass-Cast Heart must be on the battlefield")
    if not has_double_black:
        raise ValueError("Insufficient mana to pay {B}{B}")
    if len(selected_blood_ids) != 13:
        raise ValueError("Must sacrifice exactly thirteen Blood tokens")
    if len(set(selected_blood_ids)) != 13:
        raise ValueError("Cannot sacrifice the same Blood token to pay multiple costs")

    by_id = {str(p["id"]): p for p in controlled_permanents}
    for token_id in selected_blood_ids:
        perm = by_id.get(str(token_id))
        if perm is None or perm.get("controller") != source_controller:
            raise ValueError(f"Permanent {token_id!r} is not controlled by {source_controller!r}")
        if not is_blood_artifact_token(perm):
            raise ValueError(f"Permanent {token_id!r} is not a Blood artifact token")

    return {
        "sacrificed_source": True,
        "sacrificed_blood_ids": tuple(str(i) for i in selected_blood_ids),
        "life_loss": {opp: 13 for opp in opponents},
        "life_gain": {source_controller: 13},
    }


# ---------------------------------------------------------------------------
# 3. Krile Baldesion
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GraveyardCard:
    """Minimal representation of a graveyard card for Krile Baldesion."""

    card_id: str
    owner: str
    types: tuple[str, ...]
    mana_cost: str | None = None
    fallback_mana_value: int | None = None

    @property
    def is_creature(self) -> bool:
        return "creature" in _normalize_types(self.types)

    @property
    def mana_value(self) -> int:
        return graveyard_card_mana_value(self.mana_cost, fallback_mana_value=self.fallback_mana_value)


@dataclass(frozen=True, slots=True)
class KrileResolution:
    """Outcome of resolving Krile Baldesion's Trace Aether trigger."""

    triggered: bool
    returned_card_id: str | None
    turn_limit_consumed: bool
    reason: str


def krile_valid_targets(
    *,
    owner: str,
    graveyard: Sequence[GraveyardCard],
    spell_mana_value: int | float,
) -> tuple[GraveyardCard, ...]:
    """Return all legal creature card targets in ``owner``'s graveyard."""
    target_mv = committed_spell_mana_value(spell_mana_value)
    return tuple(
        card
        for card in graveyard
        if card.owner == owner and card.is_creature and card.mana_value == target_mv
    )


def resolve_krile_trigger(
    *,
    owner: str,
    spell_mana_value: int | float,
    target_card: GraveyardCard | None,
    still_in_graveyard: bool,
    already_used_this_turn: bool,
    accept: bool,
) -> KrileResolution:
    """Resolve Krile Baldesion's Trace Aether trigger with resolution revalidation."""
    target_mv = committed_spell_mana_value(spell_mana_value)
    if already_used_this_turn:
        return KrileResolution(False, None, True, "already_used_this_turn")
    if not accept or target_card is None:
        return KrileResolution(True, None, False, "declined_or_no_target")
    if not still_in_graveyard:
        return KrileResolution(True, None, False, "target_left_graveyard")
    if target_card.owner != owner or not target_card.is_creature:
        return KrileResolution(True, None, False, "invalid_target_type_or_owner")
    if target_card.mana_value != target_mv:
        return KrileResolution(True, None, False, "mana_value_mismatch")
    return KrileResolution(True, target_card.card_id, True, "returned_to_hand")


# ---------------------------------------------------------------------------
# 4. Mog, Moogle Warrior
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DiscardedCard:
    """One player's optional discard during Mog's Dance."""

    player: str
    card_id: str
    types: tuple[str, ...]

    @property
    def is_creature(self) -> bool:
        return "creature" in _normalize_types(self.types)


@dataclass(frozen=True, slots=True)
class MogDanceResolution:
    """Outcome of Mog, Moogle Warrior's Dance end-step trigger."""

    draws_by_player: Mapping[str, int]
    created_moogle_token: TokenSpec | None
    moogle_ids_receiving_counter: tuple[str, ...]
    creature_discarded: bool
    noncreature_discarded: bool


def should_trigger_mog_dance(*, active_player: str, source_controller: str, step: str) -> bool:
    """Dance triggers only at the beginning of its controller's end step."""
    return active_player == source_controller and step.casefold() == "end_step"


def resolve_mog_dance(
    *,
    player_order: Sequence[str],
    discards: Mapping[str, DiscardedCard | None],
    existing_moogle_ids: Sequence[str],
    new_moogle_token_id: str = "moogle-token-created",
) -> MogDanceResolution:
    """Resolve Mog, Moogle Warrior's Dance trigger.

    Per card rulings:
    - Each player may discard at most one card; each player who did draws 1 card.
    - At least one creature card discarded -> create ONE 1/2 white Moogle token with lifelink.
    - Then, if at least one noncreature card was discarded -> put ONE +1/+1 counter on each
      Moogle you control, including the Moogle token created earlier in the same resolution.
    """
    draws: dict[str, int] = {}
    creature_discarded = False
    noncreature_discarded = False

    for player in player_order:
        card = discards.get(player)
        if card is None:
            draws[player] = 0
            continue
        draws[player] = 1
        if card.is_creature:
            creature_discarded = True
        else:
            noncreature_discarded = True

    created_token = moogle_token_spec() if creature_discarded else None
    moogle_ids = list(existing_moogle_ids)
    if created_token is not None:
        moogle_ids.append(new_moogle_token_id)

    receiving_counters = tuple(moogle_ids) if noncreature_discarded else ()
    return MogDanceResolution(
        draws_by_player=draws,
        created_moogle_token=created_token,
        moogle_ids_receiving_counter=receiving_counters,
        creature_discarded=creature_discarded,
        noncreature_discarded=noncreature_discarded,
    )


# ---------------------------------------------------------------------------
# 5. Curse of Vitality
# ---------------------------------------------------------------------------


def should_trigger_curse_of_vitality(
    *,
    enchanted_player: str,
    declarations: Sequence[AttackDeclaration],
) -> bool:
    """Trigger once if >= 1 creature is declared attacking enchanted_player directly.

    Does NOT trigger if only planeswalkers or battles controlled by the
    enchanted player are attacked.
    """
    return any(d.attacks_player_directly(enchanted_player) for d in declarations)


def resolve_curse_of_vitality(
    *,
    curse_controller: str,
    enchanted_player: str,
    current_attack_declarations: Sequence[AttackDeclaration],
    opponent_seats: Iterable[str],
) -> dict[str, int]:
    """Compute life gained when Curse of Vitality's trigger resolves.

    ``curse_controller`` always gains 2 life even if no creatures remain
    attacking ``enchanted_player``. Each opponent attacking ``enchanted_player``
    also gains 2 life (once per attacking opponent, regardless of attacker count).
    """
    opponents = set(opponent_seats)
    life_gain: dict[str, int] = {curse_controller: 2}
    attacking_opponents = {
        d.controller
        for d in current_attack_declarations
        if d.attacks_player_directly(enchanted_player) and d.controller in opponents
    }
    for opp in sorted(attacking_opponents):
        life_gain[opp] = life_gain.get(opp, 0) + 2
    return life_gain


# ---------------------------------------------------------------------------
# 6. Archnemesis
# ---------------------------------------------------------------------------


def is_legal_archnemesis_enchant_target(*, aura_controller: str, candidate_player: str) -> bool:
    """Archnemesis has ``Enchant opponent``."""
    return candidate_player != aura_controller


def should_trigger_archnemesis_attack(
    *,
    aura_controller: str,
    enchanted_player: str,
    declarations: Sequence[AttackDeclaration],
) -> bool:
    """True once when aura_controller attacks enchanted_player directly."""
    return any(
        d.controller == aura_controller and d.attacks_player_directly(enchanted_player)
        for d in declarations
    )


def resolve_archnemesis_attack(
    *,
    aura_controller: str,
    enchanted_player: str,
) -> dict[str, Any]:
    """Effect of attacking the player enchanted by Archnemesis."""
    return {
        "life_loss": {enchanted_player: 2},
        "draw": {aura_controller: 1},
        "life_gain": {aura_controller: 2},
    }


def archnemesis_reattach_candidates(
    *,
    aura_controller: str,
    declarations: Sequence[AttackDeclaration],
) -> tuple[str, ...]:
    """Return distinct opponents attacking aura_controller directly for optional reattach."""
    attackers = {
        d.controller
        for d in declarations
        if d.attacks_player_directly(aura_controller)
        and is_legal_archnemesis_enchant_target(
            aura_controller=aura_controller, candidate_player=d.controller
        )
    }
    return tuple(sorted(attackers))


# ---------------------------------------------------------------------------
# 7. Become the Pilot
# ---------------------------------------------------------------------------


def is_legal_become_the_pilot_target(*, card_types: Iterable[str], is_commander: bool) -> bool:
    """Become the Pilot has ``Enchant noncommander creature``."""
    return "creature" in _normalize_types(card_types) and not bool(is_commander)


def become_the_pilot_static_effects(
    *,
    aura_controller: str,
    base_power: int,
    base_toughness: int,
) -> dict[str, Any]:
    """Control change (Layer 2) and +2/+2 modification (Layer 7c)."""
    return {
        "controller": aura_controller,
        "power": base_power + 2,
        "toughness": base_toughness + 2,
        "power_bonus": 2,
        "toughness_bonus": 2,
    }


def can_block_piloted_creature(
    *,
    creature_owner: str,
    declaration: AttackDeclaration,
) -> bool:
    """Return True only if the piloted creature is attacking its owner or owner's permanent.

    Per card ruling, only planeswalkers and battles can be attacked as permanents.
    """
    if declaration.recipient_kind == "player":
        return declaration.recipient_id == creature_owner
    if declaration.recipient_kind in {"planeswalker", "battle"}:
        return declaration.recipient_controller == creature_owner
    return False
