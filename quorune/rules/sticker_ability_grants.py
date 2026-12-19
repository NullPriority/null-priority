"""Typed, fail-closed CR 123.7 ability-sticker grant definitions across all 10 P1 sticker sheets.

The 10 Unfinity sticker sheets in ``quorune.rules.name_stickers._ABILITIES`` contain
20 printed ability sticker slots (plus 20 stats slots already covered by
``name_stickers._STATS``):

* 5 simple keyword grants already in ``name_stickers._GRANTS``
  (Flying, Haste, Hexproof, Vigilance/reach, Indestructible).
* 2 keyword grants with existing engine capabilities
  (Afflict 2 -> ``trigger.keyword.afflict.fixed``, Undying -> ``counter.producer.undying``).
* 11 standalone abilities that already compile ``exact`` via ``compile_oracle_card``
  (including off-battlefield graveyard casting on Eldrazi Guacamole Tightrope slot 1
  per CR 123.7).
* 1 generic-mana-cost cast trigger on Misunderstood Trapeze Elf slot 0:
  ``Whenever you cast a spell, this creature gets +X/+X until end of turn, where X is
  the amount of generic mana in that spell's mana cost.``
* 1 restricted colorless mana ability on Unglued Pea-Brained Dinosaur slot 0:
  ``{T}: Add {2}. Spend this mana only to cast creature spells.``

This module stays isolated from ``engine.py``, ``oracle_ir.py``,
``program_generation.py``, ``rules/casting/commit.py``, ``capability-registry.json``,
and ``name_stickers.py`` (preserving ``test_p1_w1_stickers.py`` invariants).

Exact 3-line wiring hooks required when promoting:
  1. ``quorune/rules/name_stickers.py`` (inside ``_slots`` / ``characteristic_effects``):
       from .sticker_ability_grants import build_sticker_ability_continuous_effect
       effect = build_sticker_ability_continuous_effect(card, sticker.sheet, sticker.slot, timestamp=row.timestamp, insert=sticker.insert)
       if effect is not None: effects.append(effect)
  2. ``quorune/compiler/sticker_nodes.py`` (inside ``_compile_single_sticker_face``):
       from ..rules.sticker_ability_grants import sticker_ability_slot_spec
       slot_spec = sticker_ability_slot_spec(spec.oracle_id, slot_index) if slot.kind is MarkerKind.ABILITY else None
       # promote residual from sticker_ability_unimplemented -> sticker_slot_outside_game when slot_spec is not None
  3. ``quorune/abilities.py`` (inside ``_parse_activated_line``):
       from .rules.sticker_ability_grants import normalize_sticker_mana_ability_text, UNGLUED_DINOSAUR_SLOT0_TEXT
       if effect_text == UNGLUED_DINOSAUR_SLOT0_TEXT.split(": ", 1)[1]:
           effect_text = normalize_sticker_mana_ability_text(UNGLUED_DINOSAUR_SLOT0_TEXT).split(": ", 1)[1]
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re
from typing import Any

from ..errors import GameRuleError
from ..mana_restrictions import mana_restriction_allows
from .name_sticker_sheets import NAME_STICKER_SHEETS
from .name_stickers import _ABILITIES, _GRANTS, _insert_key

STICKER_ABILITY_GRANTS_CAPABILITY = "characteristic.sticker.ability_slot_grants"
STICKER_GENERIC_MANA_PUMP_CAPABILITY = "trigger.spell_cast.self_pump_generic_mana_in_cost"
STICKER_CREATURE_MANA_TWO_CAPABILITY = "mana.activated.colorless_two_creature_spells_only"

# Canonical pinned sheet oracle IDs (match name_stickers._ABILITIES verbatim).
ANCESTRAL_HOT_DOG_MINOTAUR_ID = "481c3bfe-2293-447d-aa03-3ea6ed9321aa"
DEEP_FRIED_PLAGUE_MYR_ID = "43f5ce56-6ad1-4a42-b1d7-26f1c7933693"
ELDRAZI_GUACAMOLE_TIGHTROPE_ID = "6614c21f-080e-441c-9ebb-c7369c1f52e1"
MISUNDERSTOOD_TRAPEZE_ELF_ID = "658252ed-7f52-4a31-834b-c39cee1d5e00"
NARROW_MINDED_BALONEY_FIREWORKS_ID = "366e0a62-ff95-48d1-bc63-7995a393bc34"
PHYREXIAN_MIDWAY_BAMBOOZLE_ID = "dde09abb-e3d3-4c76-b7e8-812949dd67f3"
PLAYABLE_DELUSIONARY_HYDRA_ID = "065cdf8d-6874-4ab6-a08e-79bd88b245bd"
UNASSUMING_GELATINOUS_SERPENT_ID = "6ad4d181-21ce-47f3-9c00-2aa8c307e7fe"
UNGLUED_PEA_BRAINED_DINOSAUR_ID = "eb1c4f0a-b993-4aa1-8b13-1695b5f63653"
UNSANCTIONED_ANCIENT_JUGGLER_ID = "4413cb03-d6e9-4e6c-b5fe-9240ca0ebd13"

ALL_TEN_STICKER_SHEET_IDS: tuple[str, ...] = (
    ANCESTRAL_HOT_DOG_MINOTAUR_ID,
    DEEP_FRIED_PLAGUE_MYR_ID,
    ELDRAZI_GUACAMOLE_TIGHTROPE_ID,
    MISUNDERSTOOD_TRAPEZE_ELF_ID,
    NARROW_MINDED_BALONEY_FIREWORKS_ID,
    PHYREXIAN_MIDWAY_BAMBOOZLE_ID,
    PLAYABLE_DELUSIONARY_HYDRA_ID,
    UNASSUMING_GELATINOUS_SERPENT_ID,
    UNGLUED_PEA_BRAINED_DINOSAUR_ID,
    UNSANCTIONED_ANCIENT_JUGGLER_ID,
)

UNGLUED_DINOSAUR_SLOT0_TEXT = "{T}: Add {2}. Spend this mana only to cast creature spells."
UNGLUED_DINOSAUR_SLOT0_NORMALIZED = "{T}: Add {C}{C}. Spend this mana only to cast creature spells."
UNGLUED_DINOSAUR_RESTRICTION = "creature_spell_only"

MISUNDERSTOOD_ELF_SLOT0_TEXT = (
    "Whenever you cast a spell, this creature gets +X/+X until end of turn, "
    "where X is the amount of generic mana in that spell's mana cost."
)

WIRING_HOOKS: dict[str, dict[str, Any]] = {
    "name_stickers_characteristic_effects": {
        "file": "quorune/rules/name_stickers.py",
        "function": "characteristic_effects",
        "lines": (
            "from .sticker_ability_grants import build_sticker_ability_continuous_effect",
            "effect = build_sticker_ability_continuous_effect(card, sticker.sheet, sticker.slot, timestamp=row.timestamp, insert=sticker.insert)",
            "if effect is not None: effects.append(effect)",
        ),
    },
    "sticker_nodes_coverage": {
        "file": "quorune/compiler/sticker_nodes.py",
        "function": "_compile_single_sticker_face",
        "lines": (
            "from ..rules.sticker_ability_grants import sticker_ability_slot_spec",
            "slot_spec = sticker_ability_slot_spec(spec.oracle_id, slot_index) if slot.kind is MarkerKind.ABILITY else None",
            "# Treat non-None slot_spec as sticker_slot_outside_game (represented) instead of sticker_ability_unimplemented.",
        ),
    },
    "abilities_mana_two_normalization": {
        "file": "quorune/abilities.py",
        "function": "_parse_activated_line",
        "lines": (
            "from .rules.sticker_ability_grants import UNGLUED_DINOSAUR_SLOT0_TEXT, normalize_sticker_mana_ability_text",
            "if effect_text == UNGLUED_DINOSAUR_SLOT0_TEXT.split(': ', 1)[1]:",
            "    effect_text = normalize_sticker_mana_ability_text(UNGLUED_DINOSAUR_SLOT0_TEXT).split(': ', 1)[1]",
        ),
    },
}

_MANA_TOKEN_RE = re.compile(r"\{([^{}]+)\}")
_SIMPLE_SYMBOL_RE = re.compile(r"^[WUBRGCS]$")
_HYBRID_SYMBOL_RE = re.compile(r"^(?:[WUBRG]|2)/(?:[WUBRG]|P)$|^[WUBRG]/[WUBRG]/P$")
_GENERIC_INT_RE = re.compile(r"^[0-9]+$")


class StickerAbilityKind(str, Enum):
    """Execution classification for one CR 123 ability sticker slot."""

    SIMPLE_KEYWORD = "simple_keyword"
    TRIGGERED_KEYWORD = "triggered_keyword"
    COMPILED_ABILITY = "compiled_ability"
    GENERIC_MANA_CAST_PUMP = "generic_mana_cast_pump"
    RESTRICTED_CREATURE_MANA = "restricted_creature_mana"


@dataclass(frozen=True, slots=True)
class StickerAbilityGrantSpec:
    """Closed, typed specification for one printed CR 123 ability sticker slot."""

    sheet_oracle_id: str
    sheet_name: str
    slot: int
    ticket_cost: int
    printed_text: str
    kind: StickerAbilityKind
    active_zones: tuple[str, ...]
    capabilities: tuple[str, ...]
    keywords: tuple[str, ...] = ()
    normalized_text: str | None = None
    mana_production: tuple[tuple[str, int], ...] = ()
    mana_restriction: str | None = None

    def __post_init__(self) -> None:
        if type(self.sheet_oracle_id) is not str or self.sheet_oracle_id not in NAME_STICKER_SHEETS:
            raise ValueError("Sticker ability grant requires a reviewed sheet oracle ID")
        if type(self.slot) is not int or self.slot not in (0, 1):
            raise ValueError("Sticker ability grant slot must be 0 or 1")
        if type(self.ticket_cost) is not int or self.ticket_cost <= 0:
            raise ValueError("Sticker ability grant ticket cost must be a positive integer")
        if type(self.kind) is not StickerAbilityKind:
            raise ValueError("Sticker ability grant requires a StickerAbilityKind")
        if not self.active_zones or any(type(z) is not str or not z for z in self.active_zones):
            raise ValueError("Sticker ability grant requires non-empty active_zones")
        if not self.capabilities or any(type(c) is not str or not c for c in self.capabilities):
            raise ValueError("Sticker ability grant requires non-empty capabilities")
        if self.kind is StickerAbilityKind.RESTRICTED_CREATURE_MANA:
            if not self.mana_production or self.mana_restriction != UNGLUED_DINOSAUR_RESTRICTION:
                raise ValueError("Restricted creature mana grant requires exact production and restriction")
        elif self.mana_production or self.mana_restriction is not None:
            raise ValueError("Only restricted mana sticker slots may carry mana production/restriction")

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "sheet_oracle_id": self.sheet_oracle_id,
            "sheet_name": self.sheet_name,
            "slot": self.slot,
            "ticket_cost": self.ticket_cost,
            "printed_text": self.printed_text,
            "kind": self.kind.value,
            "active_zones": list(self.active_zones),
            "capabilities": list(self.capabilities),
        }
        if self.keywords:
            payload["keywords"] = list(self.keywords)
        if self.normalized_text is not None:
            payload["normalized_text"] = self.normalized_text
        if self.mana_production:
            payload["mana_production"] = {k: v for k, v in self.mana_production}
        if self.mana_restriction is not None:
            payload["mana_restriction"] = self.mana_restriction
        return payload


def _spec(
    sheet_id: str,
    slot: int,
    kind: StickerAbilityKind,
    capabilities: tuple[str, ...],
    *,
    active_zones: tuple[str, ...] = ("battlefield",),
    keywords: tuple[str, ...] = (),
    normalized_text: str | None = None,
    mana_production: tuple[tuple[str, int], ...] = (),
    mana_restriction: str | None = None,
) -> StickerAbilityGrantSpec:
    ticket_cost, printed_text = _ABILITIES[sheet_id][slot]
    sheet_name = NAME_STICKER_SHEETS[sheet_id][0]
    return StickerAbilityGrantSpec(
        sheet_oracle_id=sheet_id,
        sheet_name=sheet_name,
        slot=slot,
        ticket_cost=ticket_cost,
        printed_text=printed_text,
        kind=kind,
        active_zones=active_zones,
        capabilities=capabilities,
        keywords=keywords,
        normalized_text=normalized_text,
        mana_production=mana_production,
        mana_restriction=mana_restriction,
    )


_SLOT_SPECS: dict[tuple[str, int], StickerAbilityGrantSpec] = {
    # Ancestral Hot Dog Minotaur (#75)
    (ANCESTRAL_HOT_DOG_MINOTAUR_ID, 0): _spec(
        ANCESTRAL_HOT_DOG_MINOTAUR_ID, 0, StickerAbilityKind.TRIGGERED_KEYWORD,
        (STICKER_ABILITY_GRANTS_CAPABILITY, "trigger.keyword.afflict.fixed"),
        keywords=("Afflict 2",),
    ),
    (ANCESTRAL_HOT_DOG_MINOTAUR_ID, 1): _spec(
        ANCESTRAL_HOT_DOG_MINOTAUR_ID, 1, StickerAbilityKind.SIMPLE_KEYWORD,
        (STICKER_ABILITY_GRANTS_CAPABILITY, "combat.block.flying"),
        keywords=("Flying",),
    ),
    # Deep-Fried Plague Myr (#102)
    (DEEP_FRIED_PLAGUE_MYR_ID, 0): _spec(
        DEEP_FRIED_PLAGUE_MYR_ID, 0, StickerAbilityKind.COMPILED_ABILITY,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            "library.scry.fixed_controller",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
        ),
    ),
    (DEEP_FRIED_PLAGUE_MYR_ID, 1): _spec(
        DEEP_FRIED_PLAGUE_MYR_ID, 1, StickerAbilityKind.COMPILED_ABILITY,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            "effect.choice.optional_fixed",
            "permanent.destroy.effect",
            "target.permanent.characteristic_predicate",
            "target.revalidate_resolution",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        ),
    ),
    # Eldrazi Guacamole Tightrope (#104)
    (ELDRAZI_GUACAMOLE_TIGHTROPE_ID, 0): _spec(
        ELDRAZI_GUACAMOLE_TIGHTROPE_ID, 0, StickerAbilityKind.SIMPLE_KEYWORD,
        (STICKER_ABILITY_GRANTS_CAPABILITY, "combat.summoning_sickness.haste"),
        keywords=("Haste",),
    ),
    (ELDRAZI_GUACAMOLE_TIGHTROPE_ID, 1): _spec(
        ELDRAZI_GUACAMOLE_TIGHTROPE_ID, 1, StickerAbilityKind.COMPILED_ABILITY,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            "casting.additional_cost.fixed_life_payment",
            "casting.zone.self_graveyard.fixed_payment",
            "casting.zone.self_public_repeatable",
        ),
        active_zones=("battlefield", "graveyard"),
    ),
    # Misunderstood Trapeze Elf (#134)
    (MISUNDERSTOOD_TRAPEZE_ELF_ID, 0): _spec(
        MISUNDERSTOOD_TRAPEZE_ELF_ID, 0, StickerAbilityKind.GENERIC_MANA_CAST_PUMP,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            STICKER_GENERIC_MANA_PUMP_CAPABILITY,
            "trigger.placement.apnap",
        ),
    ),
    (MISUNDERSTOOD_TRAPEZE_ELF_ID, 1): _spec(
        MISUNDERSTOOD_TRAPEZE_ELF_ID, 1, StickerAbilityKind.SIMPLE_KEYWORD,
        (STICKER_ABILITY_GRANTS_CAPABILITY, "target.legality.hexproof"),
        keywords=("Hexproof",),
    ),
    # Narrow-Minded Baloney Fireworks (#137)
    (NARROW_MINDED_BALONEY_FIREWORKS_ID, 0): _spec(
        NARROW_MINDED_BALONEY_FIREWORKS_ID, 0, StickerAbilityKind.COMPILED_ABILITY,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            "life.change.effect",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
        ),
    ),
    (NARROW_MINDED_BALONEY_FIREWORKS_ID, 1): _spec(
        NARROW_MINDED_BALONEY_FIREWORKS_ID, 1, StickerAbilityKind.SIMPLE_KEYWORD,
        (STICKER_ABILITY_GRANTS_CAPABILITY, "combat.attack.vigilance", "combat.block.reach"),
        keywords=("Vigilance", "Reach"),
    ),
    # Phyrexian Midway Bamboozle (#143)
    (PHYREXIAN_MIDWAY_BAMBOOZLE_ID, 0): _spec(
        PHYREXIAN_MIDWAY_BAMBOOZLE_ID, 0, StickerAbilityKind.COMPILED_ABILITY,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            "counter.producer.fixed_event_trigger",
            "counter.producer.fixed_player_effect",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
        ),
    ),
    (PHYREXIAN_MIDWAY_BAMBOOZLE_ID, 1): _spec(
        PHYREXIAN_MIDWAY_BAMBOOZLE_ID, 1, StickerAbilityKind.TRIGGERED_KEYWORD,
        (STICKER_ABILITY_GRANTS_CAPABILITY, "counter.producer.undying"),
        keywords=("Undying",),
    ),
    # Playable Delusionary Hydra (#145)
    (PLAYABLE_DELUSIONARY_HYDRA_ID, 0): _spec(
        PLAYABLE_DELUSIONARY_HYDRA_ID, 0, StickerAbilityKind.COMPILED_ABILITY,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            "choice.affected_player.fixed_controller_discard",
            "choice.affected_player.fixed_discard",
            "resolution.effect_sequence.fixed_controller",
            "zone.change.destination_replacement",
            "zone.draw.library_to_hand",
        ),
    ),
    (PLAYABLE_DELUSIONARY_HYDRA_ID, 1): _spec(
        PLAYABLE_DELUSIONARY_HYDRA_ID, 1, StickerAbilityKind.COMPILED_ABILITY,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            "life.change.effect",
            "resolution.effect_sequence.fixed_controller",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
        ),
    ),
    # Unassuming Gelatinous Serpent (#179)
    (UNASSUMING_GELATINOUS_SERPENT_ID, 0): _spec(
        UNASSUMING_GELATINOUS_SERPENT_ID, 0, StickerAbilityKind.COMPILED_ABILITY,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            "card.return.own_graveyard_to_owner_hand",
            "target.revalidate_resolution",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        ),
    ),
    (UNASSUMING_GELATINOUS_SERPENT_ID, 1): _spec(
        UNASSUMING_GELATINOUS_SERPENT_ID, 1, StickerAbilityKind.COMPILED_ABILITY,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            "quantity_expression.declared_effect_amount",
            "quantity_expression.scalar_effect_amount",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
            "zone.mill.event_recipient",
            "zone.mill.fixed",
        ),
    ),
    # Unglued Pea-Brained Dinosaur (#180)
    (UNGLUED_PEA_BRAINED_DINOSAUR_ID, 0): _spec(
        UNGLUED_PEA_BRAINED_DINOSAUR_ID, 0, StickerAbilityKind.RESTRICTED_CREATURE_MANA,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            STICKER_CREATURE_MANA_TWO_CAPABILITY,
            "mana.activated.fixed_output",
        ),
        normalized_text=UNGLUED_DINOSAUR_SLOT0_NORMALIZED,
        mana_production=(("C", 2),),
        mana_restriction=UNGLUED_DINOSAUR_RESTRICTION,
    ),
    (UNGLUED_PEA_BRAINED_DINOSAUR_ID, 1): _spec(
        UNGLUED_PEA_BRAINED_DINOSAUR_ID, 1, StickerAbilityKind.COMPILED_ABILITY,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            "combat.block.flying",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
            "target.permanent.characteristic_predicate",
            "target.revalidate_resolution",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
        ),
    ),
    # Unsanctioned Ancient Juggler (#181)
    (UNSANCTIONED_ANCIENT_JUGGLER_ID, 0): _spec(
        UNSANCTIONED_ANCIENT_JUGGLER_ID, 0, StickerAbilityKind.COMPILED_ABILITY,
        (
            STICKER_ABILITY_GRANTS_CAPABILITY,
            "counter.producer.bolster",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
        ),
    ),
    (UNSANCTIONED_ANCIENT_JUGGLER_ID, 1): _spec(
        UNSANCTIONED_ANCIENT_JUGGLER_ID, 1, StickerAbilityKind.SIMPLE_KEYWORD,
        (STICKER_ABILITY_GRANTS_CAPABILITY, "damage.destruction.indestructible"),
        keywords=("Indestructible",),
    ),
}

# Verify exact 1:1 coverage with name_stickers._ABILITIES and _GRANTS at import time.
_expected_keys = {(sheet_id, slot) for sheet_id in ALL_TEN_STICKER_SHEET_IDS for slot in (0, 1)}
if set(_SLOT_SPECS) != _expected_keys:
    raise RuntimeError("Sticker ability grant matrix does not match the 10 P1 sticker sheets")
for (_sheet_id, _slot), _entry in _SLOT_SPECS.items():
    _is_simple = _entry.printed_text in _GRANTS
    if _is_simple != (_entry.kind is StickerAbilityKind.SIMPLE_KEYWORD):
        raise RuntimeError(f"Sticker grant classification drift for {_sheet_id}:{_slot}")
if _SLOT_SPECS[(MISUNDERSTOOD_TRAPEZE_ELF_ID, 0)].printed_text != MISUNDERSTOOD_ELF_SLOT0_TEXT:
    raise RuntimeError("Misunderstood Trapeze Elf slot 0 text drifted from name_stickers._ABILITIES")
if _SLOT_SPECS[(UNGLUED_PEA_BRAINED_DINOSAUR_ID, 0)].printed_text != UNGLUED_DINOSAUR_SLOT0_TEXT:
    raise RuntimeError("Unglued Pea-Brained Dinosaur slot 0 text drifted from name_stickers._ABILITIES")


def sticker_ability_slot_spec(sheet_oracle_id: str, slot: int) -> StickerAbilityGrantSpec | None:
    """Return the typed grant spec for a reviewed ability sticker slot, or None."""
    if type(sheet_oracle_id) is not str or type(slot) is not int:
        return None
    return _SLOT_SPECS.get((sheet_oracle_id, slot))


def sticker_ability_grants_matrix() -> tuple[StickerAbilityGrantSpec, ...]:
    """Return all 20 ability sticker grant specs in deterministic sheet/slot order."""
    return tuple(
        _SLOT_SPECS[(sheet_id, slot)]
        for sheet_id in ALL_TEN_STICKER_SHEET_IDS
        for slot in (0, 1)
    )


def sticker_ability_grant_capabilities(sheet_oracle_id: str, slot: int) -> tuple[str, ...]:
    """Return required capability IDs for a reviewed ability sticker slot (fail-closed)."""
    spec = sticker_ability_slot_spec(sheet_oracle_id, slot)
    if spec is None:
        raise ValueError(f"Unrepresented ability sticker slot: {sheet_oracle_id}:{slot}")
    return spec.capabilities


def active_zones_for_ability_slot(sheet_oracle_id: str, slot: int) -> tuple[str, ...]:
    """Return public zones where this ability sticker functions per CR 123.7."""
    spec = sticker_ability_slot_spec(sheet_oracle_id, slot)
    if spec is None:
        raise ValueError(f"Unrepresented ability sticker slot: {sheet_oracle_id}:{slot}")
    return spec.active_zones


def generic_mana_in_mana_cost(mana_cost: str, *, chosen_x: int = 0) -> int:
    """Return generic mana in *mana_cost* per CR 107.3a, 107.4b, and 202.1.

    Pure integer symbols (``{2}``) contribute their integer value. ``{X}`` symbols
    contribute *chosen_x* (the value chosen for X while the spell is on the stack).
    Colored (``{W}{U}{B}{R}{G}``), colorless (``{C}``), snow (``{S}``), hybrid
    (``{2/R}``, ``{W/U}``), and Phyrexian symbols contribute 0. Fails closed on
    malformed tokens or non-integer/negative *chosen_x*.
    """
    if type(mana_cost) is not str:
        raise ValueError("Mana cost must be a string")
    if type(chosen_x) is not int or chosen_x < 0:
        raise ValueError("chosen_x must be a nonnegative integer")
    stripped = mana_cost.strip()
    if not stripped:
        return 0
    remainder = _MANA_TOKEN_RE.sub("", stripped)
    if remainder.strip():
        raise ValueError(f"Malformed mana cost string: {mana_cost!r}")
    total = 0
    for token in _MANA_TOKEN_RE.findall(stripped):
        upper = token.upper()
        if _GENERIC_INT_RE.fullmatch(upper):
            total += int(upper)
        elif upper == "X":
            total += chosen_x
        elif _SIMPLE_SYMBOL_RE.fullmatch(upper) or _HYBRID_SYMBOL_RE.fullmatch(upper):
            continue
        else:
            raise ValueError(f"Unsupported mana cost symbol: {{{token}}}")
    return total


def evaluate_generic_mana_pump_effect(
    spell_mana_cost: str,
    *,
    chosen_x: int = 0,
    spell_controller: str,
    host_controller: str,
    host_zone: str,
    host_phased_out: bool = False,
) -> tuple[int, int] | None:
    """Evaluate Misunderstood Trapeze Elf slot 0 (+X/+X until EOT) for one cast spell."""
    if any(type(seat) is not str or not seat for seat in (spell_controller, host_controller)):
        raise ValueError("Controllers must be non-empty seat identifiers")
    if type(host_zone) is not str or not host_zone:
        raise ValueError("host_zone must be a non-empty zone name")
    if type(host_phased_out) is not bool:
        raise ValueError("host_phased_out must be a boolean")
    amount = generic_mana_in_mana_cost(spell_mana_cost, chosen_x=chosen_x)
    if host_zone != "battlefield" or host_phased_out or spell_controller != host_controller:
        return None
    return (amount, amount)


def normalize_sticker_mana_ability_text(text: str) -> str:
    """Normalize Unglued Pea-Brained Dinosaur slot 0 ``Add {2}.`` to ``Add {C}{C}.``."""
    if type(text) is not str:
        raise ValueError("Sticker mana ability text must be a string")
    normalized = " ".join(text.strip().split())
    if normalized != UNGLUED_DINOSAUR_SLOT0_TEXT:
        raise ValueError(f"Unexpected sticker mana ability text: {text!r}")
    return UNGLUED_DINOSAUR_SLOT0_NORMALIZED


def sticker_mana_allowed_for_spell(spend_context: str | None) -> bool:
    """Delegate ``creature_spell_only`` spend legality to the canonical mana owner."""
    return mana_restriction_allows(UNGLUED_DINOSAUR_RESTRICTION, spend_context)


def build_sticker_ability_continuous_effect(
    card: Any,
    sheet_oracle_id: str,
    slot: int,
    *,
    timestamp: int,
    insert: int = 1,
):
    """Build a Layer 6 ``ContinuousEffect`` for any of the 20 ability sticker slots.

    Enforces CR 123.3/400.2 (hidden zones fail closed with ``GameRuleError``) and
    CR 123.7 (off-battlefield non-cards and inactive zones return ``None``).
    """
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..object_predicate import ObjectQuerySpec
    from ..zone_transition_model import PUBLIC_ZONES

    insert_key = _insert_key(sheet_oracle_id, insert)
    spec = sticker_ability_slot_spec(sheet_oracle_id, slot)
    if spec is None:
        raise GameRuleError(f"Unrepresented ability sticker slot: {sheet_oracle_id}:{slot}")
    if type(timestamp) is not int or timestamp <= 0:
        raise GameRuleError("Sticker ability grant requires a positive integer timestamp")
    zone = getattr(card, "zone", None)
    if zone not in PUBLIC_ZONES:
        raise GameRuleError("Stickers cannot remain active on hidden objects (CR 123.3 / 400.2)")
    if zone != "battlefield" and not getattr(card, "is_card_object", False):
        return None
    if zone not in spec.active_zones:
        return None

    if spec.kind is StickerAbilityKind.SIMPLE_KEYWORD:
        operations = tuple(ContinuousOperation("add_ability", kw) for kw in spec.keywords)
    elif spec.kind is StickerAbilityKind.TRIGGERED_KEYWORD:
        operations = (
            *(ContinuousOperation("add_ability", kw) for kw in spec.keywords),
            ContinuousOperation("add_rules_text", spec.printed_text),
        )
    else:
        operations = (
            ContinuousOperation("add_rules_text", spec.normalized_text or spec.printed_text),
        )

    identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    return ContinuousEffect(
        effect_id=f"sticker-ability:{insert_key}:{slot}:{card.object_id}",
        source_id=card.object_id,
        layer=Layer.ABILITY,
        sublayer="6",
        timestamp=timestamp,
        locked_objects=(identity,),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        operations=operations,
        applies=ObjectQuerySpec(zones=spec.active_zones),
    )
