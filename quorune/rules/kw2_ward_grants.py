"""Closed typed helpers and runtime specs for the 8 remaining CR 702.21a
non-sticker Ward grant, animation, token, and suppression cards.

Already-closed directly in core compiler/runtime (reusing existing trusted caps):
- 7 printed Ward costs: Axebane Ferox, Emrakul, the Exigent Doom, Phyrexian
  Fleshgorger, Raubahn, Bull of Ala Mhigo, Sauron, the Dark Lord, The Serpent
  Society, Titania, Rugged Rumbler.
- 6 grant/modifier cards: Minthara, Merciless Soul; Ulamog, the Defiler;
  Valgavoth, Terror Eater; Codsworth, Handy Helper; Winter, Cursed Rider;
  Mishra, Tamer of Mak Fawa.

Excluded un-set/sticker sheet: Squishy Sphinx Ninja.
"""

from __future__ import annotations
from ..value_codec import record_to_dict as _value_record_to_dict

from dataclasses import dataclass
from typing import Any

from ..ability_fragments import ability_fragment_to_dict
from ..trigger_participation import WardSpec

WARD_SUPPRESSION_ANNOTATION = "ward_suppression"
NOWHERE_TO_RUN_CAPABILITY = "trigger.keyword.ward.suppression_opponent_creatures"
TRANSFORMED_WARD_GRANT_CAPABILITY = "continuous.ability.transformed_permanents_ward_grant"
CONDITIONAL_CAST_WARD_CAPABILITY = "continuous.ability.self_cast_haste_and_ward"
CULTIST_GRANT_CAPABILITY = "continuous.ability.commander_compound_ward_grant"
DANCING_SWORD_CAPABILITY = "trigger.animation.equipment_become_creature_with_ward"
JUDOON_TOKEN_CAPABILITY = "token.creation.saga_human_with_ward"
HALL_OF_STORM_GIANTS_CAPABILITY = "activation.animation.land_become_creature_with_ward"
LEYLINE_IMMERSION_CAPABILITY = "continuous.attached.ward_and_restricted_five_mana"

WARD_2 = WardSpec(generic_cost=2)
WARD_1 = WardSpec(generic_cost=1)
WARD_3 = WardSpec(generic_cost=3)
WARD_10 = WardSpec(generic_cost=10)
WARD_PAY_3_LIFE = WardSpec(life_payment=3)


@dataclass(frozen=True, slots=True)
class WardSuppressionSpec:
    """CR 702.21a static suppression of Ward triggers (e.g. Nowhere to Run)."""

    scope: str = "opponent_creatures"
    ignores_hexproof: bool = True

    def __post_init__(self) -> None:
        if self.scope != "opponent_creatures":
            raise ValueError("Unsupported Ward suppression scope")
        if type(self.ignores_hexproof) is not bool:
            raise ValueError("ignores_hexproof must be a boolean")

    def to_dict(self) -> dict[str, Any]:
        return _value_record_to_dict(self, __class__)


def _active_battlefield_suppressors(host: Any) -> list[tuple[Any, dict[str, Any]]]:
    state = getattr(host, "state", None)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        return []
    found: list[tuple[Any, dict[str, Any]]] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
            continue
        annotations = getattr(card, "annotations", None) or {}
        raw = annotations.get(WARD_SUPPRESSION_ANNOTATION)
        if isinstance(raw, dict) and raw.get("scope") == "opponent_creatures":
            found.append((card, raw))
    return found


def ward_abilities_suppressed(host: Any, permanent: Any) -> bool:
    """Return True if an active battlefield effect stops ``permanent``'s Ward from triggering.

    Per *Nowhere to Run*'s ruling (CR 702.21a multiplayer): if Alice controls
    *Nowhere to Run*, Ward abilities of creatures controlled by Alice's opponents
    do not trigger regardless of which player targeted them.
    """

    suppressors = _active_battlefield_suppressors(host)
    if not suppressors:
        return False
    perm_controller = getattr(permanent, "controller", None)
    if not perm_controller:
        return False
    effective = host._effective_card_data(permanent)
    type_line = str(effective.get("type_line") or "").casefold()
    card_types = {str(t).casefold() for t in effective.get("card_types", ())}
    is_creature = "creature" in card_types or "creature" in type_line.split("—", 1)[0]
    if not is_creature:
        return False
    return any(
        getattr(suppressor, "controller", None) not in {None, perm_controller}
        for suppressor, _spec in suppressors
    )


def hexproof_ignored_by_ward_suppressor(host: Any, permanent: Any) -> bool:
    """Return True if an active *Nowhere to Run*-style effect ignores ``permanent``'s hexproof."""

    suppressors = _active_battlefield_suppressors(host)
    if not suppressors:
        return False
    perm_controller = getattr(permanent, "controller", None)
    if not perm_controller:
        return False
    effective = host._effective_card_data(permanent)
    type_line = str(effective.get("type_line") or "").casefold()
    card_types = {str(t).casefold() for t in effective.get("card_types", ())}
    is_creature = "creature" in card_types or "creature" in type_line.split("—", 1)[0]
    if not is_creature:
        return False
    return any(
        spec.get("ignores_hexproof") is True
        and getattr(suppressor, "controller", None) not in {None, perm_controller}
        for suppressor, spec in suppressors
    )


def is_transformed_permanent(card: Any) -> bool:
    """CR 712.14: True when a double-faced permanent is currently on its back face."""

    if getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
        return False
    if getattr(card, "face_down", False):
        return False
    if int(getattr(card, "transform_count", 0) or 0) > 0:
        return True
    active_face = getattr(card, "active_face", None)
    if active_face == 1:
        return True
    faces = getattr(card, "faces", None)
    if isinstance(faces, (tuple, list)) and len(faces) == 2:
        back = faces[1].get("name") if isinstance(faces[1], dict) else getattr(faces[1], "name", None)
        if back and active_face == back:
            return True
    return bool(getattr(card, "is_back_face", False))


def transformed_ward_grant_applies(source: Any, candidate: Any) -> bool:
    """CR 702.21a + CR 712.14: Gargantuan Slabhorn grants trample and ward {2}."""

    if getattr(source, "zone", None) != "battlefield" or getattr(source, "phased_out", False):
        return False
    if getattr(candidate, "object_id", None) == getattr(source, "object_id", None):
        return False
    if getattr(candidate, "controller", None) != getattr(source, "controller", None):
        return False
    return is_transformed_permanent(candidate)


def permanent_was_cast(host: Any, permanent: Any) -> bool:
    """Return True if ``permanent`` entered the battlefield from a cast spell (The Tarrasque)."""

    from ..source_entry_cast_information import SOURCE_ENTRY_CAST_INFORMATION_FIELD, EntryCastInformation

    if getattr(permanent, "zone", None) != "battlefield":
        return False
    annotations = getattr(permanent, "annotations", None) or {}
    raw = annotations.get(SOURCE_ENTRY_CAST_INFORMATION_FIELD)
    if raw is None:
        return False
    try:
        info = EntryCastInformation.from_dict(raw)
    except Exception:
        return False
    return info.cast is not None


def tarrasque_conditional_grant(host: Any, permanent: Any) -> tuple[tuple[str, ...], tuple[dict[str, Any], ...]]:
    """The Tarrasque has haste and ward {10} as long as it was cast."""

    if not permanent_was_cast(host, permanent):
        return (), ()
    return ("Haste", "Ward {10}"), (ability_fragment_to_dict(WARD_10),)


def cultist_grant_spec() -> dict[str, Any]:
    """Cultist of the Absolute Background compound grant descriptor."""

    return {
        "handler_id": "continuous.ability.commander-compound-ward-grant.v1",
        "schema_version": 1,
        "event": "characteristics.evaluate",
        "condition": {
            "target_controller": "source_owner",
            "predicate": {"zones": ["battlefield"], "types_all": ["creature"], "commander": True},
            "exclude_source": False,
        },
        "modifier": {
            "power": 3,
            "toughness": 3,
            "add_abilities": ["Flying", "Deathtouch", "Ward—Pay 3 life"],
            "add_ability_fragments": [ability_fragment_to_dict(WARD_PAY_3_LIFE)],
            "granted_upkeep_trigger": "At the beginning of your upkeep, sacrifice a creature.",
        },
    }


def dancing_sword_animation_spec() -> dict[str, Any]:
    """Dancing Sword optional triggered animation descriptor."""

    return {
        "handler_id": "trigger.animation.equipment-become-creature-ward.v1",
        "schema_version": 1,
        "event": "zone.change",
        "optional": True,
        "power": 2,
        "toughness": 1,
        "card_types": ["artifact", "creature"],
        "subtypes": ["construct"],
        "remove_subtypes": ["equipment"],
        "add_abilities": ["Flying", "Ward {1}"],
        "add_ability_fragments": [ability_fragment_to_dict(WARD_1)],
    }


def judoon_chapter_one_spec() -> dict[str, Any]:
    """Fugitive of the Judoon Saga chapter I token-creation descriptor."""

    return {
        "handler_id": "token.creation.saga-chapter-ward.v1",
        "schema_version": 1,
        "event": "saga.chapter",
        "chapter": 1,
        "tokens": [
            {
                "count": 1,
                "power": 1,
                "toughness": 1,
                "colors": ["W"],
                "card_types": ["creature"],
                "subtypes": ["human"],
                "abilities": ["Ward {2}"],
                "ability_fragments": [ability_fragment_to_dict(WARD_2)],
            },
            {
                "count": 1,
                "power": 4,
                "toughness": 4,
                "colors": ["W"],
                "card_types": ["creature"],
                "subtypes": ["alien", "rhino"],
                "abilities": [],
                "ability_fragments": [],
            },
        ],
    }


def hall_of_storm_giants_animation_spec() -> dict[str, Any]:
    """Hall of Storm Giants activated land-animation descriptor."""

    return {
        "handler_id": "activation.animation.land-become-creature-ward.v1",
        "schema_version": 1,
        "event": "activated.ability",
        "mana_cost": {"GENERIC": 5, "U": 1},
        "duration": "until_end_of_turn",
        "power": 7,
        "toughness": 7,
        "colors": ["U"],
        "add_card_types": ["creature"],
        "keep_card_types": ["land"],
        "add_subtypes": ["giant"],
        "add_abilities": ["Ward {3}"],
        "add_ability_fragments": [ability_fragment_to_dict(WARD_3)],
    }


def leyline_immersion_grant_spec() -> dict[str, Any]:
    """Leyline Immersion Aura grant descriptor."""

    return {
        "handler_id": "continuous.attached.ward-and-restricted-five-mana.v1",
        "schema_version": 1,
        "event": "characteristics.evaluate",
        "add_abilities": ["Ward {2}"],
        "add_ability_fragments": [ability_fragment_to_dict(WARD_2)],
        "granted_mana_ability": {
            "cost": {"tap": True},
            "amount": 5,
            "any_combination_of_colors": True,
            "spend_restriction": "cast_spells_only",
        },
    }


def slabhorn_grant_spec() -> dict[str, Any]:
    """Gargantuan Slabhorn static grant descriptor."""

    return {
        "handler_id": "continuous.ability.transformed-permanents-ward-grant.v1",
        "schema_version": 1,
        "event": "characteristics.evaluate",
        "condition": {
            "target_controller": "source_controller",
            "transformed": True,
            "exclude_source": True,
        },
        "modifier": {
            "add_abilities": ["Trample", "Ward {2}"],
            "add_ability_fragments": [ability_fragment_to_dict(WARD_2)],
        },
    }


def tarrasque_grant_spec() -> dict[str, Any]:
    """The Tarrasque self-cast conditional grant descriptor."""

    return {
        "handler_id": "continuous.ability.self-cast-haste-and-ward.v1",
        "schema_version": 1,
        "event": "characteristics.evaluate",
        "condition": {"self_was_cast": True},
        "modifier": {
            "add_abilities": ["Haste", "Ward {10}"],
            "add_ability_fragments": [ability_fragment_to_dict(WARD_10)],
        },
    }


def nowhere_to_run_suppression_spec() -> dict[str, Any]:
    """Nowhere to Run static suppression descriptor."""

    return {
        "handler_id": "continuous.suppression.opponent-creatures-hexproof-and-ward.v1",
        "schema_version": 1,
        "event": "targeting.and.ward",
        "annotation": WARD_SUPPRESSION_ANNOTATION,
        "suppression": WardSuppressionSpec().to_dict(),
    }


__all__ = [
    "CONDITIONAL_CAST_WARD_CAPABILITY",
    "CULTIST_GRANT_CAPABILITY",
    "DANCING_SWORD_CAPABILITY",
    "HALL_OF_STORM_GIANTS_CAPABILITY",
    "JUDOON_TOKEN_CAPABILITY",
    "LEYLINE_IMMERSION_CAPABILITY",
    "NOWHERE_TO_RUN_CAPABILITY",
    "TRANSFORMED_WARD_GRANT_CAPABILITY",
    "WARD_SUPPRESSION_ANNOTATION",
    "WardSuppressionSpec",
    "cultist_grant_spec",
    "dancing_sword_animation_spec",
    "hall_of_storm_giants_animation_spec",
    "hexproof_ignored_by_ward_suppressor",
    "is_transformed_permanent",
    "judoon_chapter_one_spec",
    "leyline_immersion_grant_spec",
    "nowhere_to_run_suppression_spec",
    "permanent_was_cast",
    "slabhorn_grant_spec",
    "tarrasque_conditional_grant",
    "tarrasque_grant_spec",
    "transformed_ward_grant_applies",
    "ward_abilities_suppressed",
]
