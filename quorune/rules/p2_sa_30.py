"""Typed rules helpers for Stage A ``sa-30`` (6 newest Commander precon cards).

Residual cards wired (every pre-existing exact node is preserved untouched):
- ``W'Kabi, Shield of the Nation`` (``front:n2``; ``front:n1`` Vigilance preserved):
  Whenever you attack with your commander, if you control an artifact with mana value
  4 or greater, create a 4/4 green Rhino creature token with trample.
- ``War Machine, Avenging Arsenal`` (``front:n2``; ``front:n1`` Flying preserved):
  Whenever War Machine attacks, attacking modified creatures you control gain
  double strike until end of turn.
- ``West Coast Expansion`` (``front:n1``):
  Draw X cards. If X is 5 or more, you may cast a Hero spell from your hand without
  paying its mana cost.
- ``Willie Lumpkin, Postman`` (``front:n2``; ``front:n1`` unblockable preserved):
  Whenever Willie Lumpkin deals combat damage to an opponent, you draw a card and
  that player may draw a card. If they do, that player can't attack you or
  permanents you control during their next turn.
- ``Conspicuous Snoop`` (``front:n3``; ``front:n1`` reveal top and ``front:n2`` cast
  Goblin from top preserved):
  As long as the top card of your library is a Goblin card, this creature has all
  activated abilities of that card.
- ``Den of the Bugbear`` (``front:n3``; ``front:n1`` enters-tapped and ``front:n2``
  ``{T}: Add {R}`` preserved):
  ``{3}{R}``: Until end of turn, this land becomes a 3/2 red Goblin creature with
  "Whenever this creature attacks, create a 1/1 red Goblin creature token that's
  tapped and attacking." It's still a land.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "W'Kabi, Shield of the Nation",
    "War Machine, Avenging Arsenal",
    "West Coast Expansion",
    "Willie Lumpkin, Postman",
    "Conspicuous Snoop",
    "Den of the Bugbear",
)

WKABI_CAPABILITY = "trigger.attack_with_commander.artifact_mv4_rhino_token"
WAR_MACHINE_CAPABILITY = "trigger.attack.modified_creatures_gain_double_strike"
WEST_COAST_EXPANSION_CAPABILITY = "spell.draw_x.if_x_ge_5_free_cast_hero_from_hand"
WILLIE_LUMPKIN_CAPABILITY = (
    "trigger.combat_damage_opponent.draw_and_may_draw_for_attack_lock"
)
CONSPICUOUS_SNOOP_CAPABILITY = (
    "static.library_top_goblin_grants_activated_abilities"
)
DEN_OF_THE_BUGBEAR_CAPABILITY = (
    "activated.animate_land_goblin_attack_token_tapped_attacking"
)


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _card_types_and_subtypes(card: Mapping[str, Any]) -> tuple[frozenset[str], frozenset[str]]:
    type_line = str(card.get("type_line") or "")
    parts = type_line.replace("-", "—").split("—", 1)
    left = _normalize_tokens(parts[0].split())
    right = _normalize_tokens(parts[1].split()) if len(parts) > 1 else frozenset()
    raw_types = card.get("card_types")
    if isinstance(raw_types, (list, tuple, set, frozenset)):
        left = left | _normalize_tokens(raw_types)
    raw_subtypes = card.get("subtypes")
    if isinstance(raw_subtypes, (list, tuple, set, frozenset)):
        right = right | _normalize_tokens(raw_subtypes)
    return left, right


# ---------------------------------------------------------------------------
# W'Kabi, Shield of the Nation
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WKabiTokenSpec:
    name: str
    power: int
    toughness: int
    colors: tuple[str, ...]
    types: tuple[str, ...]
    subtypes: tuple[str, ...]
    keywords: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WKabiTriggerResult:
    triggered: bool
    token: WKabiTokenSpec | None
    reason: str


def _has_artifact_mv4_or_greater(permanents: Sequence[Mapping[str, Any]]) -> bool:
    for perm in permanents:
        types, _ = _card_types_and_subtypes(perm)
        if "artifact" not in types:
            continue
        mv = perm.get("mana_value", 0)
        if isinstance(mv, (int, float)) and mv >= 4:
            return True
    return False


def resolve_wkabi_attack_trigger(
    *,
    attacking_with_commander: bool,
    controlled_permanents: Sequence[Mapping[str, Any]],
) -> WKabiTriggerResult:
    """Resolve W'Kabi's intervening-if commander attack trigger (CR 508.1, 603.4, 903.3)."""
    if not attacking_with_commander:
        return WKabiTriggerResult(
            triggered=False,
            token=None,
            reason="commander_not_attacking",
        )
    if not _has_artifact_mv4_or_greater(controlled_permanents):
        return WKabiTriggerResult(
            triggered=False,
            token=None,
            reason="no_artifact_mv_4_or_greater",
        )
    return WKabiTriggerResult(
        triggered=True,
        token=WKabiTokenSpec(
            name="Rhino",
            power=4,
            toughness=4,
            colors=("G",),
            types=("creature",),
            subtypes=("Rhino",),
            keywords=("trample",),
        ),
        reason="created_rhino_token",
    )


# ---------------------------------------------------------------------------
# War Machine, Avenging Arsenal
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WarMachineAttackResult:
    affected_creature_ids: tuple[str, ...]
    granted_keyword: str
    duration: str


def is_modified_creature(
    creature: Mapping[str, Any],
    *,
    controller: str,
) -> bool:
    """Return True if a creature is modified per CR 700.9 (equipment, controlled Auras, counters)."""
    if creature.get("controller") != controller:
        return False
    types, _ = _card_types_and_subtypes(creature)
    if "creature" not in types:
        return False
    counters = int(creature.get("counters_count") or 0)
    equipment = int(creature.get("attached_equipment_count") or 0)
    controlled_auras = int(creature.get("attached_controlled_aura_count") or 0)
    return counters > 0 or equipment > 0 or controlled_auras > 0


def resolve_war_machine_attack_trigger(
    *,
    controller: str,
    attacking_source_id: str,
    creatures: Sequence[Mapping[str, Any]],
) -> WarMachineAttackResult:
    """Resolve War Machine's attack trigger (CR 508.1, 613.1f, 700.9, 702.4)."""
    if not attacking_source_id:
        return WarMachineAttackResult(
            affected_creature_ids=(),
            granted_keyword="double strike",
            duration="none",
        )
    affected = tuple(
        str(c.get("object_id") or "")
        for c in creatures
        if c.get("attacking")
        and is_modified_creature(c, controller=controller)
        and c.get("object_id")
    )
    return WarMachineAttackResult(
        affected_creature_ids=affected,
        granted_keyword="double strike",
        duration="until_end_of_turn" if affected else "none",
    )


# ---------------------------------------------------------------------------
# West Coast Expansion
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WestCoastExpansionResult:
    cards_drawn: int
    free_cast_hero_eligible: bool
    cast_card_id: str | None
    paid_mana_cost: bool


def is_hero_spell_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has subtype Hero and is not a land."""
    types, subtypes = _card_types_and_subtypes(card)
    if "land" in types:
        return False
    return "hero" in subtypes


def resolve_west_coast_expansion(
    *,
    x_value: int,
    hand_cards: Sequence[Mapping[str, Any]],
    chosen_hero_id: str | None = None,
) -> WestCoastExpansionResult:
    """Resolve West Coast Expansion (CR 107.3a, 118.9a, 121.1, 608.2c)."""
    if x_value < 0:
        raise ValueError(f"X must be non-negative, got {x_value}")
    if x_value < 5:
        return WestCoastExpansionResult(
            cards_drawn=x_value,
            free_cast_hero_eligible=False,
            cast_card_id=None,
            paid_mana_cost=False,
        )
    if chosen_hero_id is None:
        return WestCoastExpansionResult(
            cards_drawn=x_value,
            free_cast_hero_eligible=True,
            cast_card_id=None,
            paid_mana_cost=False,
        )
    match = next(
        (c for c in hand_cards if str(c.get("object_id") or "") == chosen_hero_id),
        None,
    )
    if match is None:
        raise ValueError(f"Chosen card {chosen_hero_id!r} is not in hand")
    if not is_hero_spell_card(match):
        raise ValueError(f"Chosen card {chosen_hero_id!r} is not a Hero spell")
    return WestCoastExpansionResult(
        cards_drawn=x_value,
        free_cast_hero_eligible=True,
        cast_card_id=chosen_hero_id,
        paid_mana_cost=False,
    )


# ---------------------------------------------------------------------------
# Willie Lumpkin, Postman
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WillieLumpkinTriggerResult:
    controller_drew: int
    opponent_drew: int
    attack_lock_player: str | None
    protected_player: str | None
    protects_permanents: bool
    duration: str


def resolve_willie_lumpkin_trigger(
    *,
    controller: str,
    damaged_opponent: str,
    opponent_chooses_draw: bool,
) -> WillieLumpkinTriggerResult:
    """Resolve Willie Lumpkin's combat-damage trigger (CR 121.1, 508.1a-b, 510.2, 608.2c)."""
    if damaged_opponent == controller:
        raise ValueError("Willie Lumpkin trigger requires an opponent, not its controller")
    if not opponent_chooses_draw:
        return WillieLumpkinTriggerResult(
            controller_drew=1,
            opponent_drew=0,
            attack_lock_player=None,
            protected_player=None,
            protects_permanents=False,
            duration="none",
        )
    return WillieLumpkinTriggerResult(
        controller_drew=1,
        opponent_drew=1,
        attack_lock_player=damaged_opponent,
        protected_player=controller,
        protects_permanents=True,
        duration="damaged_player_next_turn",
    )


# ---------------------------------------------------------------------------
# Conspicuous Snoop
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GrantedActivatedAbility:
    text: str
    source_card_name: str
    link_generation: int


@dataclass(frozen=True, slots=True)
class ConspicuousSnoopResult:
    grants_abilities: bool
    granted_abilities: tuple[GrantedActivatedAbility, ...]
    link_active: bool
    reason: str


def _is_goblin_card(card: Mapping[str, Any]) -> bool:
    _, subtypes = _card_types_and_subtypes(card)
    return "goblin" in subtypes


def _substitute_self_name(ability_text: str, printed_name: str) -> str:
    """Replace references to the printed card name with 'Conspicuous Snoop' (2020-06-23 ruling)."""
    if not printed_name:
        return ability_text
    pattern = re.compile(re.escape(printed_name), re.IGNORECASE)
    return pattern.sub("Conspicuous Snoop", ability_text)


def resolve_conspicuous_snoop_abilities(
    *,
    top_card: Mapping[str, Any] | None,
    top_card_revealed: bool,
    mid_action: bool = False,
    prior_top_card_id: str | None = None,
    prior_link_generation: int = 0,
) -> ConspicuousSnoopResult:
    """Compute activated abilities granted to Conspicuous Snoop (CR 401.3, 602.1, 613.1f).

    Models key Scryfall rulings (2020-06-23):
    - Mid-cast / mid-activation, the new top card isn't revealed yet, so Snoop has none
      of its activated abilities.
    - Only abilities containing a colon (activated abilities) are granted.
    - Printed self-name references become 'Conspicuous Snoop'.
    - Changing the top card resets the link generation (lost linked abilities lose their link).
    """
    if mid_action or not top_card_revealed or top_card is None:
        return ConspicuousSnoopResult(
            grants_abilities=False,
            granted_abilities=(),
            link_active=False,
            reason="top_card_not_revealed",
        )
    if not _is_goblin_card(top_card):
        return ConspicuousSnoopResult(
            grants_abilities=False,
            granted_abilities=(),
            link_active=False,
            reason="top_card_not_goblin",
        )
    card_id = str(top_card.get("object_id") or "")
    printed_name = str(top_card.get("name") or "")
    raw_abilities = top_card.get("activated_abilities") or ()
    same_card = prior_top_card_id is not None and prior_top_card_id == card_id
    link_gen = prior_link_generation if same_card else prior_link_generation + 1
    granted = tuple(
        GrantedActivatedAbility(
            text=_substitute_self_name(str(ab), printed_name),
            source_card_name=printed_name,
            link_generation=link_gen,
        )
        for ab in raw_abilities
        if ":" in str(ab)
    )
    return ConspicuousSnoopResult(
        grants_abilities=bool(granted),
        granted_abilities=granted,
        link_active=same_card and bool(granted),
        reason="granted_goblin_activated_abilities" if granted else "no_activated_abilities",
    )


# ---------------------------------------------------------------------------
# Den of the Bugbear
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DenOfTheBugbearAnimationState:
    is_creature: bool
    is_land: bool
    power: int
    toughness: int
    colors: tuple[str, ...]
    subtypes: tuple[str, ...]
    attack_trigger_count: int
    can_attack: bool
    can_tap_for_mana: bool


@dataclass(frozen=True, slots=True)
class DenOfTheBugbearAttackResult:
    tokens_created: int
    token_power: int
    token_toughness: int
    token_color: str
    token_subtype: str
    tapped_and_attacking: bool


def den_of_the_bugbear_enters_tapped(
    *,
    existing_other_lands_count: int,
) -> bool:
    """Simultaneous ETB lands do not count toward 'two or more other lands' (2021-07-23 ruling)."""
    return existing_other_lands_count >= 2


def resolve_den_of_the_bugbear_activation(
    *,
    prior_activation_count: int,
    controlled_continuously_since_turn_start: bool,
) -> DenOfTheBugbearAnimationState:
    """Resolve Den of the Bugbear's ``{3}{R}`` animation (CR 205.1a-b, 302.6, 613.1d-f, 613.4b).

    Models Scryfall rulings (2021-07-23):
    - Summoning sickness applies if not controlled continuously since turn start
      (cannot attack or tap for its mana ability while a creature).
    - Multiple activations in the same turn grant multiple instances of the attack trigger.
    """
    return DenOfTheBugbearAnimationState(
        is_creature=True,
        is_land=True,
        power=3,
        toughness=2,
        colors=("R",),
        subtypes=("Goblin",),
        attack_trigger_count=max(0, prior_activation_count) + 1,
        can_attack=controlled_continuously_since_turn_start,
        can_tap_for_mana=controlled_continuously_since_turn_start,
    )


def resolve_den_of_the_bugbear_attack_triggers(
    *,
    attack_trigger_count: int,
) -> DenOfTheBugbearAttackResult:
    """Create one 1/1 red Goblin token tapped and attacking per granted trigger instance."""
    count = max(0, attack_trigger_count)
    return DenOfTheBugbearAttackResult(
        tokens_created=count,
        token_power=1,
        token_toughness=1,
        token_color="R",
        token_subtype="Goblin",
        tapped_and_attacking=count > 0,
    )
