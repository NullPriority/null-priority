"""Rules helpers for Stage A ``sa-59`` (6 newest Commander precon cards).

Cards covered:
- Cache Grab
- Communal Brewing
- Domri, Anarch of Bolas
- Echoing Assault
- Evercoat Ursine
- Fisher's Talent

All helpers model the exact oracle text and pinned Scryfall rulings, failing
closed via ``GameRuleError`` on invalid inputs or illegal selections.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError

FAMILY_CARDS: tuple[str, ...] = (
    "Cache Grab",
    "Communal Brewing",
    "Domri, Anarch of Bolas",
    "Echoing Assault",
    "Evercoat Ursine",
    "Fisher's Talent",
)

CAPABILITY_CACHE_GRAB = "spell.mill_four_optional_permanent_squirrel_food"
CAPABILITY_COMMUNAL_BREWING_ETB = "trigger.etb.any_opponents_draw_ingredient_counters"
CAPABILITY_COMMUNAL_BREWING_CAST = "trigger.spell_cast.creature_enters_with_ingredient_counters"
CAPABILITY_DOMRI_PLUS_ONE = "activation.loyalty.add_red_or_green_creature_spells_cant_be_countered"
CAPABILITY_ECHOING_ASSAULT_TRIGGER = (
    "trigger.attack_player.copy_nontoken_attacker_1_1_tapped_attacking_sac"
)
CAPABILITY_EVERCOAT_HIDEAWAY = "static.double_hideaway_three"
CAPABILITY_EVERCOAT_DAMAGE = "trigger.combat_damage_player.play_linked_hideaway_free"
CAPABILITY_FISHERS_TALENT_UPKEEP = "trigger.upkeep.look_top_reveal_land_fish_then_draw"
CAPABILITY_FISHERS_TALENT_FISH_TO_SHARK = "replacement.token_creation.fish_to_shark"
CAPABILITY_FISHERS_TALENT_SHARK_TO_OCTOPUS = "replacement.token_creation.shark_to_octopus"

FOOD_ABILITY_TEXT = '{2}, {T}, Sacrifice this token: You gain 3 life.'

FOOD_TOKEN_SPEC: dict[str, Any] = {
    "name": "Food",
    "card_types": ("artifact",),
    "subtypes": ("Food",),
    "colors": (),
    "power": None,
    "toughness": None,
    "abilities": (FOOD_ABILITY_TEXT,),
}

FISH_TOKEN_SPEC: dict[str, Any] = {
    "name": "Fish",
    "card_types": ("creature",),
    "subtypes": ("Fish",),
    "colors": ("U",),
    "power": 1,
    "toughness": 1,
    "abilities": (),
}

SHARK_TOKEN_SPEC: dict[str, Any] = {
    "name": "Shark",
    "card_types": ("creature",),
    "subtypes": ("Shark",),
    "colors": ("U",),
    "power": 3,
    "toughness": 3,
    "abilities": (),
}

OCTOPUS_TOKEN_SPEC: dict[str, Any] = {
    "name": "Octopus",
    "card_types": ("creature",),
    "subtypes": ("Octopus",),
    "colors": ("U",),
    "power": 8,
    "toughness": 8,
    "abilities": (),
}

_PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})


def _has_type(card: Mapping[str, Any], target_type: str) -> bool:
    needle = target_type.casefold()
    raw_types = card.get("card_types", ())
    if any(str(t).casefold() == needle for t in raw_types):
        return True
    type_line = str(card.get("type_line", "")).split("—", 1)[0].split("-", 1)[0]
    return any(tok.casefold() == needle for tok in type_line.split())


def _has_subtype(card: Mapping[str, Any], subtype: str) -> bool:
    needle = subtype.casefold()
    raw_subs = card.get("subtypes", ())
    if any(str(s).casefold() == needle for s in raw_subs):
        return True
    type_line = str(card.get("type_line", ""))
    for sep in ("—", "-"):
        if sep in type_line:
            right = type_line.split(sep, 1)[1]
            if any(tok.casefold() == needle for tok in right.split()):
                return True
    return False


def is_permanent_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has at least one permanent card type."""
    return any(_has_type(card, t) for t in _PERMANENT_TYPES)


def resolve_cache_grab(
    library_top_to_bottom: Sequence[Mapping[str, Any]],
    *,
    selected_index: int | None = None,
    controls_squirrel: bool = False,
) -> dict[str, Any]:
    """Resolve ``Cache Grab``: mill 4, optionally return a permanent, maybe create Food."""
    milled = tuple(library_top_to_bottom[:4])
    remaining_library = tuple(library_top_to_bottom[4:])
    returned_card: Mapping[str, Any] | None = None
    graveyard_cards = list(milled)
    if selected_index is not None:
        if not (0 <= selected_index < len(milled)):
            raise GameRuleError("Cache Grab selected index must be among the milled cards")
        candidate = milled[selected_index]
        if not is_permanent_card(candidate):
            raise GameRuleError("Cache Grab can only return a permanent card from among milled cards")
        returned_card = candidate
        graveyard_cards.pop(selected_index)

    returned_squirrel = returned_card is not None and _has_subtype(returned_card, "Squirrel")
    create_food = bool(controls_squirrel or returned_squirrel)
    return {
        "milled": milled,
        "returned_card": returned_card,
        "graveyard_cards": tuple(graveyard_cards),
        "remaining_library": remaining_library,
        "created_food": dict(FOOD_TOKEN_SPEC) if create_food else None,
        "returned_squirrel": returned_squirrel,
    }


def resolve_communal_brewing_etb(
    chosen_target_opponents: Sequence[str],
    *,
    legal_target_opponents: Iterable[str],
) -> dict[str, Any]:
    """Resolve ``Communal Brewing``'s ETB trigger.

    Rulings:
    - Choosing 0 target opponents is legal: 0 cards drawn, 1 ingredient counter added.
    - If 1+ target opponents were chosen and ALL become illegal on resolution, the
      ability does not resolve: 0 cards drawn, 0 ingredient counters added.
    """
    chosen = tuple(chosen_target_opponents)
    legal_set = set(legal_target_opponents)
    if chosen and not any(opp in legal_set for opp in chosen):
        return {
            "fizzled": True,
            "drawn_by": (),
            "ingredient_counters_added": 0,
        }
    drawn_by = tuple(opp for opp in chosen if opp in legal_set)
    return {
        "fizzled": False,
        "drawn_by": drawn_by,
        "ingredient_counters_added": 1 + len(drawn_by),
    }


def communal_brewing_counters_for_cast(
    *,
    on_battlefield: bool,
    current_ingredient_counters: int,
    last_known_ingredient_counters: int,
) -> int:
    """Calculate X for ``Communal Brewing``'s second trigger as it resolves.

    Uses current battlefield counter count, or last-known information (LKI) if
    Communal Brewing left the battlefield before resolution.
    """
    count = current_ingredient_counters if on_battlefield else last_known_ingredient_counters
    if count < 0:
        raise GameRuleError("Ingredient counter count cannot be negative")
    return count


def resolve_domri_plus_one(
    color_choice: str,
    *,
    is_sorcery_timing: bool,
) -> dict[str, Any]:
    """Resolve ``Domri, Anarch of Bolas``'s +1 loyalty ability.

    Rulings:
    - Not a mana ability: uses the stack and requires sorcery timing.
    - Adds {R} or {G}.
    - ALL creature spells you cast this turn can't be countered (not just the
      one you spend the mana on).
    """
    if not is_sorcery_timing:
        raise GameRuleError("Domri +1 is a loyalty ability (not a mana ability) and requires sorcery timing")
    color = color_choice.strip().upper()
    if color not in {"R", "G"}:
        raise GameRuleError(f"Domri +1 must add {{R}} or {{G}}, got {color_choice!r}")
    return {
        "mana_added": color,
        "is_mana_ability": False,
        "uses_stack": True,
        "creature_spells_cant_be_countered_this_turn": True,
    }


def can_counter_spell_under_domri(
    *,
    is_creature_spell: bool,
    domri_plus_one_active: bool,
) -> dict[str, bool]:
    """Evaluate a counter spell/ability targeting a spell while Domri's +1 shield is active."""
    countered = not (domri_plus_one_active and is_creature_spell)
    return {
        "legal_target": True,
        "spell_countered": countered,
        "additional_effects_still_happen": True,
    }


@dataclass(frozen=True, slots=True)
class EchoingAssaultCopyToken:
    """Typed token copy produced by ``Echoing Assault``'s attack-player trigger."""

    name: str
    card_types: tuple[str, ...]
    subtypes: tuple[str, ...]
    colors: tuple[str, ...]
    abilities: tuple[str, ...]
    power: int
    toughness: int
    tapped: bool
    attacking_player: str
    declared_as_attacker: bool
    triggers_attack_abilities: bool
    triggers_etb_abilities: bool
    sacrifice_at_next_end_step: bool


def resolve_echoing_assault_trigger(
    target: Mapping[str, Any],
    *,
    attacked_player: str,
) -> EchoingAssaultCopyToken:
    """Create the 1/1 tapped-and-attacking token copy for ``Echoing Assault``.

    Rulings:
    - Target must be a nontoken creature attacking ``attacked_player``.
    - Copies copiable values (or what target is currently copying) except P/T is 1/1.
    - Does NOT copy tap state, counters, auras/equipment, or non-copy effects.
    - Enters tapped and attacking without firing "whenever a creature attacks" triggers.
    - Copied ETB / "as enters" / "enters with" abilities still work.
    - Sacrificed at the beginning of the next end step.
    """
    if bool(target.get("is_token", False)):
        raise GameRuleError("Echoing Assault can only target a nontoken creature")
    if not _has_type(target, "creature"):
        raise GameRuleError("Echoing Assault target must be a creature")
    if target.get("attacking_player") != attacked_player:
        raise GameRuleError("Echoing Assault target must be attacking the attacked player")

    copiable = target.get("copying")
    base = copiable if isinstance(copiable, Mapping) else target
    return EchoingAssaultCopyToken(
        name=str(base.get("name", "")),
        card_types=tuple(base.get("card_types", ("creature",))),
        subtypes=tuple(base.get("subtypes", ())),
        colors=tuple(base.get("colors", ())),
        abilities=tuple(base.get("abilities", ())),
        power=1,
        toughness=1,
        tapped=True,
        attacking_player=attacked_player,
        declared_as_attacker=False,
        triggers_attack_abilities=False,
        triggers_etb_abilities=True,
        sacrifice_at_next_end_step=True,
    )


def evercoat_hideaway_specs() -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the two independent Hideaway 3 ETB specifications for ``Evercoat Ursine``."""
    spec = {
        "keyword": "hideaway",
        "look_count": 3,
        "exile_count": 1,
        "face_down": True,
        "rest_destination": "library_bottom_random",
    }
    return (dict(spec), dict(spec))


def can_controller_view_hideaway_card(
    player_id: str,
    *,
    historical_controllers: Iterable[str],
) -> bool:
    """Return True if ``player_id`` has controlled the Hideaway permanent since exile."""
    return player_id in set(historical_controllers)


def resolve_evercoat_play_exiled(
    card: Mapping[str, Any],
    *,
    during_resolution: bool,
    land_plays_remaining: int = 0,
    chosen_alternative_cost: str | None = None,
    chosen_x: int | None = None,
    mandatory_additional_costs_paid: bool = True,
) -> dict[str, Any]:
    """Validate playing an exiled Hideaway card via ``Evercoat Ursine``'s trigger."""
    if not during_resolution:
        raise GameRuleError(
            "Evercoat Ursine requires playing the exiled card while its trigger is resolving"
        )
    is_land = _has_type(card, "land")
    if is_land:
        if land_plays_remaining <= 0:
            raise GameRuleError("Playing an exiled land requires an available land play remaining")
        return {
            "played_as": "land",
            "mana_cost_paid": False,
            "land_plays_remaining": land_plays_remaining - 1,
            "chosen_x": None,
        }
    if chosen_alternative_cost is not None:
        raise GameRuleError(
            "Cannot choose an alternative cost when casting without paying mana cost"
        )
    if not mandatory_additional_costs_paid:
        raise GameRuleError("Mandatory additional costs must still be paid when casting for free")
    has_x = "{X}" in str(card.get("mana_cost", ""))
    effective_x = 0 if has_x else chosen_x
    if has_x and chosen_x not in (None, 0):
        raise GameRuleError("Must choose X = 0 when casting without paying mana cost")
    return {
        "played_as": "spell",
        "mana_cost_paid": False,
        "land_plays_remaining": land_plays_remaining,
        "chosen_x": effective_x,
    }


def resolve_fishers_talent_upkeep(
    library_top_to_bottom: Sequence[Mapping[str, Any]],
    *,
    reveal_if_land: bool = False,
) -> dict[str, Any]:
    """Resolve ``Fisher's Talent``'s level 1 upkeep trigger."""
    if not library_top_to_bottom:
        return {
            "looked_at": None,
            "revealed": False,
            "created_token": None,
            "drew_card": None,
        }
    top = library_top_to_bottom[0]
    is_land = _has_type(top, "land")
    revealed = bool(reveal_if_land and is_land)
    return {
        "looked_at": top,
        "revealed": revealed,
        "created_token": dict(FISH_TOKEN_SPEC) if revealed else None,
        "drew_card": top,
    }


def apply_fishers_talent_token_replacement(
    token: Mapping[str, Any],
    *,
    class_level: int,
    modifiers: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply ``Fisher's Talent`` level 2 (Fish -> Shark) and level 3 (Shark -> Octopus) replacements.

    Rulings:
    - Applies to ANY Fish or Shark token you would create, not just Fisher's Talent's own.
    - Completely replaces the token's characteristics (dropping any original abilities).
    - Preserves external modifiers (tapped, attacking, haste, exile at end of combat, etc.).
    """
    if class_level not in (1, 2, 3):
        raise GameRuleError(f"Fisher's Talent class level must be 1, 2, or 3, got {class_level!r}")
    current = dict(token)
    applied: list[str] = []
    if class_level >= 2 and _has_subtype(current, "Fish"):
        current = dict(SHARK_TOKEN_SPEC)
        applied.append("fish_to_shark")
    if class_level >= 3 and _has_subtype(current, "Shark"):
        current = dict(OCTOPUS_TOKEN_SPEC)
        applied.append("shark_to_octopus")
    return {
        "token": current,
        "replacements_applied": tuple(applied),
        "modifiers": dict(modifiers or {}),
    }


__all__ = [
    "CAPABILITY_CACHE_GRAB",
    "CAPABILITY_COMMUNAL_BREWING_CAST",
    "CAPABILITY_COMMUNAL_BREWING_ETB",
    "CAPABILITY_DOMRI_PLUS_ONE",
    "CAPABILITY_ECHOING_ASSAULT_TRIGGER",
    "CAPABILITY_EVERCOAT_DAMAGE",
    "CAPABILITY_EVERCOAT_HIDEAWAY",
    "CAPABILITY_FISHERS_TALENT_FISH_TO_SHARK",
    "CAPABILITY_FISHERS_TALENT_SHARK_TO_OCTOPUS",
    "CAPABILITY_FISHERS_TALENT_UPKEEP",
    "EchoingAssaultCopyToken",
    "FAMILY_CARDS",
    "FISH_TOKEN_SPEC",
    "FOOD_ABILITY_TEXT",
    "FOOD_TOKEN_SPEC",
    "OCTOPUS_TOKEN_SPEC",
    "SHARK_TOKEN_SPEC",
    "apply_fishers_talent_token_replacement",
    "can_controller_view_hideaway_card",
    "can_counter_spell_under_domri",
    "communal_brewing_counters_for_cast",
    "evercoat_hideaway_specs",
    "is_permanent_card",
    "resolve_cache_grab",
    "resolve_communal_brewing_etb",
    "resolve_domri_plus_one",
    "resolve_echoing_assault_trigger",
    "resolve_evercoat_play_exiled",
    "resolve_fishers_talent_upkeep",
]
