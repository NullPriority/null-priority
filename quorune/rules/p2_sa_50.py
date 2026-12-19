"""Typed, rulings-faithful helpers for Stage A ``sa-50`` (6 Commander precon cards).

Cards covered (oracle texts and Scryfall rulings verified against ``candidate287``):
- **Steward of the Harvest** (``{3}{G}``, 3/3 Creature — Human Druid):
  ``When this creature enters, exile up to three target land cards from your graveyard.``
  (already compiled ``exact=True`` by baseline).
  ``Creatures you control have all activated abilities of all land cards exiled with this creature.``
- **Stormbreath Dragon** (``{3}{R}{R}``, 4/4 Creature — Dragon):
  ``Flying, haste, protection from white`` (already compiled ``exact=True`` by baseline).
  ``{5}{R}{R}: Monstrosity 3.`` (already compiled ``exact=True`` by baseline).
  ``When this creature becomes monstrous, it deals damage to each opponent equal to the number of cards in that player's hand.``
- **Tasigur, the Golden Fang** (``{5}{B}``, 4/5 Legendary Creature — Human Shaman):
  ``Delve`` (already compiled ``exact=True`` by baseline).
  ``{2}{G/U}{G/U}: Mill two cards, then return a nonland card of an opponent's choice from your graveyard to your hand.``
- **Temple of the Dragon Queen** (Land):
  Already compiled ``status="exact"`` by baseline (3/3 nodes exact, 0 residuals). Untouched.
- **Tip the Scales** (``{2}{B}``, Sorcery):
  ``Sacrifice a creature. When you do, all creatures get -X/-X until end of turn, where X is the sacrificed creature's toughness.``
- **Transcendent Dragon** (``{4}{U}{U}``, 4/3 Creature — Dragon):
  ``Flash`` (already compiled ``exact=True`` by baseline).
  ``Flying`` (already compiled ``exact=True`` by baseline).
  ``When this creature enters, if you cast it, counter target spell. If that spell is countered this way, exile it instead of putting it into its owner's graveyard, then you may cast it without paying its mana cost.``

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from ..errors import GameRuleError

FAMILY_ID = "p2-sa-50"
SCHEMA_VERSION = 1

FAMILY_CARDS: tuple[str, ...] = (
    "Steward of the Harvest",
    "Stormbreath Dragon",
    "Tasigur, the Golden Fang",
    "Temple of the Dragon Queen",
    "Tip the Scales",
    "Transcendent Dragon",
)

# Cards wired by p2_wire_sa_50.py (Temple of the Dragon Queen is already exact baseline).
WIRED_CARDS: tuple[str, ...] = (
    "Steward of the Harvest",
    "Stormbreath Dragon",
    "Tasigur, the Golden Fang",
    "Tip the Scales",
    "Transcendent Dragon",
)

# Fragment capability IDs (one per residual node wired in p2_wire_sa_50.py).
CAPABILITY_STEWARD_STATIC = "static.creatures_gain_exiled_land_activated_abilities"
CAPABILITY_STORMBREATH_MONSTROUS_TRIGGER = "trigger.becomes_monstrous.damage_opponents_hand_count"
CAPABILITY_TASIGUR_ACTIVATED = "activated.mill_two_opponent_choice_nonland_graveyard_return"
CAPABILITY_TIP_THE_SCALES_SPELL = "spell.sacrifice_creature_reflexive_minus_x_toughness"
CAPABILITY_TRANSCENDENT_DRAGON_TRIGGER = "trigger.etb_if_cast.counter_exile_free_cast"

BASIC_LAND_MANA_MAP: dict[str, str] = {
    "plains": "{W}",
    "island": "{U}",
    "swamp": "{B}",
    "mountain": "{R}",
    "forest": "{G}",
}


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        item.strip().casefold()
        for item in raw
        if isinstance(item, str) and item.strip()
    )


def _split_type_line(type_line: str) -> tuple[frozenset[str], frozenset[str]]:
    """Split a Magic type line into ``(primary_types, subtypes)`` lowercased sets."""
    text = str(type_line or "")
    if "—" in text:
        left, right = text.split("—", 1)
    elif " - " in text:
        left, right = text.split(" - ", 1)
    else:
        left, right = text, ""
    return _normalize_tokens(left.split()), _normalize_tokens(right.split())


def _is_land_type_line(type_line: str) -> bool:
    primary, _ = _split_type_line(type_line)
    return "land" in primary


# ---------------------------------------------------------------------------
# 1. Steward of the Harvest
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StewardGrantedAbility:
    source_land_ref: str
    source_land_name: str
    ability_text: str
    intrinsic_basic_mana: bool


def is_activated_ability_text(text: str) -> bool:
    """Return True if ``text`` represents an activated ability (contains a colon, CR 602.1).

    Triggered abilities, static abilities, and non-activated keywords do not contain ``:``.
    """
    return isinstance(text, str) and ":" in text.strip()


def intrinsic_basic_land_mana_abilities(type_line: str) -> tuple[str, ...]:
    """Return intrinsic ``{T}: Add [mana].`` abilities for basic land subtypes (CR 305.6)."""
    _, subtypes = _split_type_line(type_line)
    abilities: list[str] = []
    for subtype in ("plains", "island", "swamp", "mountain", "forest"):
        if subtype in subtypes:
            abilities.append(f"{{T}}: Add {BASIC_LAND_MANA_MAP[subtype]}.")
    return tuple(abilities)


def rewrite_self_reference_name(ability_text: str, source_name: str, recipient_name: str) -> str:
    """Replace references to ``source_name`` with ``recipient_name`` (CR 201.5 / ruling 8939)."""
    if not source_name or not recipient_name or source_name == recipient_name:
        return ability_text
    return ability_text.replace(source_name, recipient_name)


def collect_steward_granted_abilities(
    exiled_lands: Sequence[Mapping[str, object]],
    *,
    recipient_name: str,
) -> tuple[StewardGrantedAbility, ...]:
    """Collect activated abilities granted by Steward of the Harvest to a creature you control.

    - Only land cards exiled with this Steward contribute (ruling 8938).
    - Only activated abilities (containing ``:``) are granted; triggered/static are skipped (8938, 8941).
    - Basic land subtypes grant intrinsic mana abilities even if absent from text box (8940, CR 305.6).
    - References to the exiled land card's name are rewritten to ``recipient_name`` (8939, CR 201.5).
    """
    granted: list[StewardGrantedAbility] = []
    for card in exiled_lands:
        if not bool(card.get("exiled_with_steward", False)):
            continue
        type_line = str(card.get("type_line", ""))
        if not _is_land_type_line(type_line):
            continue
        land_ref = str(card.get("card_ref", ""))
        land_name = str(card.get("name", ""))
        seen_texts: set[str] = set()
        for intrinsic in intrinsic_basic_land_mana_abilities(type_line):
            seen_texts.add(intrinsic)
            granted.append(
                StewardGrantedAbility(
                    source_land_ref=land_ref,
                    source_land_name=land_name,
                    ability_text=intrinsic,
                    intrinsic_basic_mana=True,
                )
            )
        raw_abilities = card.get("abilities", ())
        if isinstance(raw_abilities, Sequence) and not isinstance(raw_abilities, (str, bytes)):
            for raw in raw_abilities:
                if not isinstance(raw, str):
                    continue
                if not is_activated_ability_text(raw):
                    continue
                if raw.strip() in seen_texts:
                    continue
                seen_texts.add(raw.strip())
                rewritten = rewrite_self_reference_name(raw.strip(), land_name, recipient_name)
                granted.append(
                    StewardGrantedAbility(
                        source_land_ref=land_ref,
                        source_land_name=land_name,
                        ability_text=rewritten,
                        intrinsic_basic_mana=False,
                    )
                )
    return tuple(granted)


# ---------------------------------------------------------------------------
# 2. Stormbreath Dragon
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MonstrosityResolution:
    became_monstrous: bool
    counters_added: int
    triggered_monstrous_ability: bool
    still_monstrous: bool


@dataclass(frozen=True, slots=True)
class StormbreathTriggerResolution:
    damage_by_opponent: tuple[tuple[str, int], ...]


def resolve_monstrosity_activation(
    *,
    already_monstrous: bool,
    on_battlefield: bool,
    n: int,
) -> MonstrosityResolution:
    """Resolve ``Monstrosity N`` per CR 701.37a-b and rulings 38703, 38704, 38706."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise GameRuleError(f"Monstrosity N must be a non-negative integer, got {n!r}")
    if not on_battlefield:
        # Ruling 38706: Won't trigger if creature isn't on the battlefield when monstrosity resolves.
        return MonstrosityResolution(
            became_monstrous=False,
            counters_added=0,
            triggered_monstrous_ability=False,
            still_monstrous=already_monstrous,
        )
    if already_monstrous:
        # Ruling 38703: Already monstrous -> nothing happens, does not trigger again.
        return MonstrosityResolution(
            became_monstrous=False,
            counters_added=0,
            triggered_monstrous_ability=False,
            still_monstrous=True,
        )
    return MonstrosityResolution(
        became_monstrous=True,
        counters_added=n,
        triggered_monstrous_ability=True,
        still_monstrous=True,
    )


def resolve_stormbreath_monstrous_trigger(
    opponent_hand_counts: Mapping[str, int],
) -> StormbreathTriggerResolution:
    """Resolve Stormbreath Dragon's monstrous trigger at resolution time (ruling 38705)."""
    results: list[tuple[str, int]] = []
    for opp_id, count in opponent_hand_counts.items():
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise GameRuleError(f"Hand count for {opp_id!r} must be a non-negative int, got {count!r}")
        results.append((str(opp_id), count))
    return StormbreathTriggerResolution(damage_by_opponent=tuple(results))


# ---------------------------------------------------------------------------
# 3. Tasigur, the Golden Fang
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TasigurResolution:
    milled_cards: tuple[str, ...]
    chosen_opponent: str | None
    returned_card: str | None
    targeted: bool = False


def validate_delve_exile_count(*, generic_mana_requirement: int, exiled_count: int) -> int:
    """Validate delve exile count (ruling 41412: cannot exceed generic mana requirement)."""
    if isinstance(generic_mana_requirement, bool) or not isinstance(generic_mana_requirement, int) or generic_mana_requirement < 0:
        raise GameRuleError("generic_mana_requirement must be a non-negative int")
    if isinstance(exiled_count, bool) or not isinstance(exiled_count, int) or exiled_count < 0:
        raise GameRuleError("exiled_count must be a non-negative int")
    if exiled_count > generic_mana_requirement:
        raise GameRuleError(
            f"Delve cannot exile {exiled_count} cards when generic mana requirement is {generic_mana_requirement}"
        )
    return exiled_count


def resolve_tasigur_activation(
    *,
    library_top_to_bottom: Sequence[str],
    graveyard: Sequence[Mapping[str, object]],
    opponents: Sequence[str],
    chosen_opponent: str,
    opponent_chosen_card_ref: str | None,
) -> TasigurResolution:
    """Resolve Tasigur's activated ability (rulings 41406, 41407, 41410, 41411).

    Does not target any card or player. Controller mills two cards first, then chooses
    an opponent, then that opponent chooses any nonland card from the controller's
    graveyard (including cards already there before the mill).
    """
    if chosen_opponent not in opponents:
        raise GameRuleError(f"Chosen player {chosen_opponent!r} is not an opponent")
    milled = tuple(str(card_ref) for card_ref in library_top_to_bottom[:2])
    gy_refs = {str(entry.get("card_ref", "")): entry for entry in graveyard}
    nonland_refs = {
        ref for ref, entry in gy_refs.items()
        if not _is_land_type_line(str(entry.get("type_line", "")))
    }
    if not nonland_refs:
        return TasigurResolution(
            milled_cards=milled,
            chosen_opponent=chosen_opponent,
            returned_card=None,
            targeted=False,
        )
    if opponent_chosen_card_ref is None or opponent_chosen_card_ref not in nonland_refs:
        raise GameRuleError(
            f"Opponent must choose a nonland card from graveyard; got {opponent_chosen_card_ref!r}"
        )
    return TasigurResolution(
        milled_cards=milled,
        chosen_opponent=chosen_opponent,
        returned_card=opponent_chosen_card_ref,
        targeted=False,
    )


# ---------------------------------------------------------------------------
# 4. Tip the Scales
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TipTheScalesResolution:
    sacrificed_ref: str | None
    reflexive_triggered: bool
    x_value: int
    delta_power: int
    delta_toughness: int


def resolve_tip_the_scales(
    *,
    controlled_creatures: Sequence[Mapping[str, object]],
    chosen_sacrifice_ref: str | None,
) -> TipTheScalesResolution:
    """Resolve Tip the Scales per CR 603.12, CR 608.2h, and rulings 78183-78184.

    - Sacrifice is chosen at resolution (not targeted).
    - If controller controls at least one creature, they must sacrifice exactly one.
    - Doing so causes a reflexive trigger with X = sacrificed creature's last-known toughness.
    """
    if not controlled_creatures:
        return TipTheScalesResolution(
            sacrificed_ref=None,
            reflexive_triggered=False,
            x_value=0,
            delta_power=0,
            delta_toughness=0,
        )
    by_ref = {str(c.get("card_ref", "")): c for c in controlled_creatures}
    if chosen_sacrifice_ref is None or chosen_sacrifice_ref not in by_ref:
        raise GameRuleError(
            f"Must sacrifice exactly one controlled creature; got {chosen_sacrifice_ref!r}"
        )
    lki_toughness = by_ref[chosen_sacrifice_ref].get("toughness")
    if isinstance(lki_toughness, bool) or not isinstance(lki_toughness, int):
        raise GameRuleError(f"Sacrificed creature toughness must be an int, got {lki_toughness!r}")
    return TipTheScalesResolution(
        sacrificed_ref=chosen_sacrifice_ref,
        reflexive_triggered=True,
        x_value=lki_toughness,
        delta_power=-lki_toughness,
        delta_toughness=-lki_toughness,
    )


# ---------------------------------------------------------------------------
# 5. Transcendent Dragon
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TranscendentDragonResolution:
    triggered: bool
    countered: bool
    exiled: bool
    cast_free_during_resolution: bool
    x_forced_zero: bool
    alternative_cost_allowed: bool
    additional_costs_allowed: bool
    mandatory_additional_costs_required: bool
    timing_ignored: bool


def resolve_transcendent_dragon_etb(
    *,
    was_cast: bool,
    target_spell_counterable: bool,
    target_spell_has_x: bool,
    choose_to_cast: bool,
    used_alternative_cost: bool = False,
    paid_mandatory_additional_costs: bool = True,
) -> TranscendentDragonResolution:
    """Resolve Transcendent Dragon's ETB trigger (CR 603.4, 118.9, 608.2g, rulings 73418-73420)."""
    if not was_cast:
        return TranscendentDragonResolution(
            triggered=False,
            countered=False,
            exiled=False,
            cast_free_during_resolution=False,
            x_forced_zero=False,
            alternative_cost_allowed=False,
            additional_costs_allowed=False,
            mandatory_additional_costs_required=False,
            timing_ignored=False,
        )
    if not target_spell_counterable:
        return TranscendentDragonResolution(
            triggered=True,
            countered=False,
            exiled=False,
            cast_free_during_resolution=False,
            x_forced_zero=False,
            alternative_cost_allowed=False,
            additional_costs_allowed=False,
            mandatory_additional_costs_required=False,
            timing_ignored=False,
        )
    if choose_to_cast and used_alternative_cost:
        raise GameRuleError(
            "Cannot choose an alternative cost when casting without paying mana cost (ruling 73420)"
        )
    if choose_to_cast and not paid_mandatory_additional_costs:
        raise GameRuleError(
            "Mandatory additional costs must be paid when casting without paying mana cost (ruling 73420)"
        )
    return TranscendentDragonResolution(
        triggered=True,
        countered=True,
        exiled=True,
        cast_free_during_resolution=choose_to_cast,
        x_forced_zero=bool(choose_to_cast and target_spell_has_x),
        alternative_cost_allowed=False,
        additional_costs_allowed=True,
        mandatory_additional_costs_required=True,
        timing_ignored=bool(choose_to_cast),
    )


__all__ = [
    "BASIC_LAND_MANA_MAP",
    "CAPABILITY_STEWARD_STATIC",
    "CAPABILITY_STORMBREATH_MONSTROUS_TRIGGER",
    "CAPABILITY_TASIGUR_ACTIVATED",
    "CAPABILITY_TIP_THE_SCALES_SPELL",
    "CAPABILITY_TRANSCENDENT_DRAGON_TRIGGER",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "SCHEMA_VERSION",
    "WIRED_CARDS",
    "MonstrosityResolution",
    "StewardGrantedAbility",
    "StormbreathTriggerResolution",
    "TasigurResolution",
    "TipTheScalesResolution",
    "TranscendentDragonResolution",
    "collect_steward_granted_abilities",
    "intrinsic_basic_land_mana_abilities",
    "is_activated_ability_text",
    "resolve_monstrosity_activation",
    "resolve_stormbreath_monstrous_trigger",
    "resolve_tasigur_activation",
    "resolve_tip_the_scales",
    "resolve_transcendent_dragon_etb",
    "rewrite_self_reference_name",
    "validate_delve_exile_count",
]
