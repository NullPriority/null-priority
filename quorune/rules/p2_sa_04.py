"""Typed rules helpers for Stage A ``sa-04`` (2026-11-13 TRC Commander precon cards).

Covers the 5 cards with baseline compiler residuals:
- Extraction Integrant (static menace + per-blocker -1/-1 trigger on artifact creatures you control)
- Ezri Dax, Newly Joined (enter as copy of creature card put into graveyard from battlefield this turn)
- Gift of Perfection (reveal until creature, assimilate one as Borg artifact creature, bottom rest randomly)
- Grilka, Widowed Warrior (ETB steal until EOT, untap, trample, haste, tapped Treasure saboteur trigger)
- Guinan, Ancient Advisor ({1}, {T}: +1/+1 counter on creatures entered this turn, draw if >= 2 placed)

``Geordi La Forge, Innovator`` is already ``exact`` in baseline compilation and is intentionally
left untouched (no handler registered).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import random
import re
from typing import Any

from .p2_common import (
    STANDARD_CARD_TYPES as _BASE_CARD_TYPES,
    mana_value_from_cost as _mana_value_with_x_zero,
    primary_types as _primary_types_lower,
)
from .p2_sa_col_1_common import (
    ASSIMILATE_BASE_ARTIFACT_SUBTYPES as _BASE_ARTIFACT_SUBTYPES,
    ASSIMILATE_BASE_LAND_SUBTYPES as _BASE_LAND_SUBTYPES,
    ASSIMILATE_ENCHANTMENT_SUBTYPES as _ENCHANTMENT_SUBTYPES,
    ASSIMILATE_SUPERTYPES as _SUPERTYPES,
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Geordi La Forge, Innovator",)

FAMILY_CARDS: tuple[str, ...] = (
    "Extraction Integrant",
    "Ezri Dax, Newly Joined",
    "Gift of Perfection",
    "Grilka, Widowed Warrior",
    "Guinan, Ancient Advisor",
)

EXTRACTION_INTEGRANT_NAME = "Extraction Integrant"
EXTRACTION_INTEGRANT_ORACLE_ID = "24964ce8-1eec-49b3-9db1-b895bc686ec5"
EXTRACTION_INTEGRANT_CAPABILITY = "static.artifact_creatures.menace_and_block_shrink"

EZRI_DAX_NAME = "Ezri Dax, Newly Joined"
EZRI_DAX_ORACLE_ID = "d4fb650a-94fd-4361-9648-45d6ad64b7a2"
EZRI_DAX_CAPABILITY = "replacement.entry.graveyard_this_turn_copy_legendary_trill"

GIFT_OF_PERFECTION_NAME = "Gift of Perfection"
GIFT_OF_PERFECTION_ORACLE_ID = "b44026ae-eaf1-4daf-99c6-2663db674ff7"
GIFT_OF_PERFECTION_CAPABILITY = "spell.library.reveal_creature_assimilate_borg_bottom_random"

GRILKA_NAME = "Grilka, Widowed Warrior"
GRILKA_ORACLE_ID = "d8366080-dd0c-40cf-84e9-f628dfe8f45c"
GRILKA_CAPABILITY = "trigger.etb.steal_untap_trample_haste_treasure_saboteur"

GUINAN_NAME = "Guinan, Ancient Advisor"
GUINAN_ORACLE_ID = "b93915ac-744b-4b59-8f16-ae68d6d898c6"
GUINAN_CAPABILITY = "activation.counters.entered_this_turn_threshold_draw"

GUINAN_ACTIVATION_COST: tuple[str, ...] = ("{1}", "{T}")

# Known Magic supertypes (CR 205.4a) and card types (CR 205.2a) for type-line manipulation.
_CARD_TYPES: frozenset[str] = _BASE_CARD_TYPES | {
    "conspiracy",
    "dungeon",
    "phenomenon",
    "plane",
    "scheme",
    "tribal",
    "vanguard",
}
# Non-creature subtypes preserved when assimilating (CR 205.3; e.g. Dryad Arbor keeps Forest).
_LAND_SUBTYPES: frozenset[str] = _BASE_LAND_SUBTYPES | {"planet"}
_ARTIFACT_SUBTYPES: frozenset[str] = _BASE_ARTIFACT_SUBTYPES | {"lander", "spacecraft"}
_NON_CREATURE_SUBTYPES: frozenset[str] = (
    _LAND_SUBTYPES | _ARTIFACT_SUBTYPES | _ENCHANTMENT_SUBTYPES
)


def _split_type_line(type_line: str) -> tuple[list[str], list[str]]:
    parts = re.split(r"\s+[—-]\s+", type_line.strip(), maxsplit=1)
    left = [tok for tok in parts[0].split() if tok]
    right = [tok for tok in parts[1].split() if tok] if len(parts) == 2 else []
    return left, right


def _is_creature_type_line(type_line: str) -> bool:
    return "creature" in _primary_types_lower(type_line)


def _is_artifact_creature_type_line(type_line: str) -> bool:
    types = _primary_types_lower(type_line)
    return "artifact" in types and "creature" in types


# ---------------------------------------------------------------------------
# Extraction Integrant
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ExtractionIntegrantGrant:
    """Granted static keyword and triggered ability for an artifact creature you control."""

    keywords: tuple[str, ...]
    grants_block_shrink_trigger: bool


@dataclass(frozen=True, slots=True)
class BlockShrinkTrigger:
    """Single triggered ability instance when a creature blocks a granted artifact creature."""

    attacker_id: str
    blocker_id: str
    power_delta: int = -1
    toughness_delta: int = -1
    duration: str = "end_of_turn"


def extraction_integrant_grants(
    type_line: str,
    controller: str,
    source_controller: str,
    *,
    is_battlefield: bool = True,
) -> ExtractionIntegrantGrant:
    """Return abilities granted by Extraction Integrant to a permanent."""
    if not is_battlefield or controller != source_controller:
        return ExtractionIntegrantGrant(keywords=(), grants_block_shrink_trigger=False)
    if not _is_artifact_creature_type_line(type_line):
        return ExtractionIntegrantGrant(keywords=(), grants_block_shrink_trigger=False)
    return ExtractionIntegrantGrant(keywords=("menace",), grants_block_shrink_trigger=True)


def extraction_integrant_block_triggers(
    *,
    attacker_id: str,
    attacker_type_line: str,
    attacker_controller: str,
    blocker_ids: Sequence[str],
    source_controller: str,
) -> tuple[BlockShrinkTrigger, ...]:
    """Emit one -1/-1 trigger per blocking creature (2026-10-07 WotC ruling)."""
    grant = extraction_integrant_grants(
        attacker_type_line,
        attacker_controller,
        source_controller,
        is_battlefield=True,
    )
    if not grant.grants_block_shrink_trigger:
        return ()
    return tuple(
        BlockShrinkTrigger(attacker_id=attacker_id, blocker_id=blocker_id)
        for blocker_id in blocker_ids
    )


def apply_blocker_shrink(
    power: int,
    toughness: int,
    *,
    trigger_count: int = 1,
) -> tuple[int, int]:
    """Apply ``trigger_count`` instances of -1/-1 until end of turn."""
    if trigger_count < 0:
        raise ValueError("trigger_count must be non-negative")
    return (power - trigger_count, toughness - trigger_count)


# ---------------------------------------------------------------------------
# Ezri Dax, Newly Joined
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EzriDaxCopyEntry:
    """Resolved entry characteristics for Ezri Dax copying a graveyard creature card."""

    name: str
    type_line: str
    mana_cost: str
    mana_value: int
    power: str | None
    toughness: str | None
    colors: tuple[str, ...]
    as_enters_abilities: tuple[str, ...]
    enters_with_abilities: tuple[str, ...]
    when_enters_abilities: tuple[str, ...]
    source_card_id: str


def eligible_ezri_dax_targets(
    graveyard_cards: Sequence[Mapping[str, Any]],
    *,
    owner: str,
    current_turn: int,
) -> tuple[Mapping[str, Any], ...]:
    """Return creature cards in ``owner``'s graveyard put there from battlefield this turn."""
    eligible: list[Mapping[str, Any]] = []
    for card in graveyard_cards:
        if card.get("owner") != owner:
            continue
        if card.get("zone") != "graveyard":
            continue
        if card.get("from_zone") != "battlefield":
            continue
        if card.get("entered_graveyard_turn") != current_turn:
            continue
        if not _is_creature_type_line(str(card.get("type_line", ""))):
            continue
        eligible.append(card)
    return tuple(sorted(eligible, key=lambda c: str(c.get("id", ""))))


def _ezri_copy_type_line(copied_type_line: str) -> str:
    left, right = _split_type_line(copied_type_line)
    if not any(tok.casefold() == "legendary" for tok in left):
        left = ["Legendary", *left]
    if not any(tok.casefold() == "trill" for tok in right):
        right = [*right, "Trill"]
    left_str = " ".join(left)
    return f"{left_str} — {' '.join(right)}" if right else left_str


def build_ezri_dax_copy_entry(chosen_card: Mapping[str, Any]) -> EzriDaxCopyEntry:
    """Build Ezri Dax's copy entry preserving ETB abilities and treating {X} as 0."""
    type_line = str(chosen_card.get("type_line", ""))
    if not _is_creature_type_line(type_line):
        raise ValueError(f"Ezri Dax can only copy a creature card, got {type_line!r}")
    mana_cost = str(chosen_card.get("mana_cost", ""))
    return EzriDaxCopyEntry(
        name=EZRI_DAX_NAME,
        type_line=_ezri_copy_type_line(type_line),
        mana_cost=mana_cost,
        mana_value=_mana_value_with_x_zero(mana_cost),
        power=chosen_card.get("power"),
        toughness=chosen_card.get("toughness"),
        colors=tuple(str(c) for c in chosen_card.get("colors", ())),
        as_enters_abilities=tuple(str(a) for a in chosen_card.get("as_enters_abilities", ())),
        enters_with_abilities=tuple(str(a) for a in chosen_card.get("enters_with_abilities", ())),
        when_enters_abilities=tuple(str(a) for a in chosen_card.get("when_enters_abilities", ())),
        source_card_id=str(chosen_card.get("id", "")),
    )


# ---------------------------------------------------------------------------
# Gift of Perfection (Assimilate)
# ---------------------------------------------------------------------------


def assimilate_type_line(type_line: str) -> str:
    """Apply assimilate type change (2026-10-07 WotC ruling).

    The assimilated permanent becomes a Borg artifact creature and loses all other creature
    types, while keeping all other supertypes, card types, and non-creature subtypes.
    Example: ``Land Creature — Forest Dryad`` -> ``Artifact Land Creature — Forest Borg``.
    """
    left, right = _split_type_line(type_line)
    supertypes: list[str] = []
    card_types: list[str] = []
    for tok in left:
        low = tok.casefold()
        if low in _SUPERTYPES:
            if not any(s.casefold() == low for s in supertypes):
                supertypes.append(tok)
        elif low in _CARD_TYPES:
            if not any(t.casefold() == low for t in card_types):
                card_types.append(tok)
    if not any(t.casefold() == "artifact" for t in card_types):
        card_types.insert(0, "Artifact")
    if not any(t.casefold() == "creature" for t in card_types):
        card_types.append("Creature")

    kept_subtypes: list[str] = [
        tok for tok in right if tok.casefold() in _NON_CREATURE_SUBTYPES
    ]
    if not any(s.casefold() == "borg" for s in kept_subtypes):
        kept_subtypes.append("Borg")

    left_str = " ".join([*supertypes, *card_types])
    return f"{left_str} — {' '.join(kept_subtypes)}" if kept_subtypes else left_str


@dataclass(frozen=True, slots=True)
class AssimilatedPermanent:
    """A creature card assimilated onto the battlefield under the caster's control."""

    card_id: str
    from_opponent: str
    controller: str
    type_line: str
    plus_one_counters: int = 1


@dataclass(frozen=True, slots=True)
class GiftOfPerfectionResolution:
    """Resolution outcome for Gift of Perfection."""

    revealed_by_opponent: dict[str, tuple[str, ...]]
    assimilated: AssimilatedPermanent | None
    bottomed_by_opponent: dict[str, tuple[str, ...]]


def resolve_gift_of_perfection(
    opponents_libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    caster: str,
    chosen_opponent: str | None = None,
    rng_seed: int = 0,
) -> GiftOfPerfectionResolution:
    """Resolve Gift of Perfection deterministically per opponent."""
    revealed_cards: dict[str, list[Mapping[str, Any]]] = {}
    hit_by_opponent: dict[str, Mapping[str, Any]] = {}
    for opp in sorted(opponents_libraries):
        if opp == caster:
            raise ValueError("opponents_libraries must not include the caster")
        prefix: list[Mapping[str, Any]] = []
        for card in opponents_libraries[opp]:
            prefix.append(card)
            if _is_creature_type_line(str(card.get("type_line", ""))):
                hit_by_opponent[opp] = card
                break
        revealed_cards[opp] = prefix

    assimilated: AssimilatedPermanent | None = None
    if hit_by_opponent:
        if chosen_opponent is None:
            pick_opp = sorted(hit_by_opponent)[0]
        elif chosen_opponent in hit_by_opponent:
            pick_opp = chosen_opponent
        else:
            raise ValueError(
                f"Opponent {chosen_opponent!r} did not reveal a creature card"
            )
        card = hit_by_opponent[pick_opp]
        assimilated = AssimilatedPermanent(
            card_id=str(card.get("id", "")),
            from_opponent=pick_opp,
            controller=caster,
            type_line=assimilate_type_line(str(card.get("type_line", ""))),
            plus_one_counters=1,
        )

    bottomed: dict[str, tuple[str, ...]] = {}
    for opp in sorted(revealed_cards):
        others = [
            str(card.get("id", ""))
            for card in revealed_cards[opp]
            if assimilated is None
            or not (
                opp == assimilated.from_opponent
                and str(card.get("id", "")) == assimilated.card_id
            )
        ]
        rng = random.Random(f"{rng_seed}:{opp}")
        rng.shuffle(others)
        bottomed[opp] = tuple(others)

    return GiftOfPerfectionResolution(
        revealed_by_opponent={
            opp: tuple(str(c.get("id", "")) for c in cards)
            for opp, cards in revealed_cards.items()
        },
        assimilated=assimilated,
        bottomed_by_opponent=bottomed,
    )


# ---------------------------------------------------------------------------
# Grilka, Widowed Warrior
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GrilkaControlGrant:
    """Temporary control + keyword + saboteur trigger grant from Grilka's ETB."""

    target_id: str
    previous_controller: str
    controller: str
    untapped: bool
    active_turn: int
    duration: str = "end_of_turn"
    granted_keywords: tuple[str, ...] = ("haste", "trample")
    grants_treasure_saboteur: bool = True


@dataclass(frozen=True, slots=True)
class TreasureTokenSpec:
    """Tapped Treasure token created by Grilka's granted saboteur trigger."""

    controller: str
    name: str = "Treasure"
    type_line: str = "Artifact — Treasure"
    tapped: bool = True


def validate_grilka_target(
    target_type_line: str,
    target_controller: str,
    source_controller: str,
    *,
    is_battlefield: bool = True,
) -> bool:
    """Return True iff the permanent is a legal target for Grilka's ETB trigger."""
    if not is_battlefield:
        return False
    if target_controller == source_controller:
        return False
    return _is_creature_type_line(target_type_line)


def resolve_grilka_etb(
    *,
    target_id: str,
    target_type_line: str,
    target_controller: str,
    source_controller: str,
    current_turn: int,
    is_battlefield: bool = True,
) -> GrilkaControlGrant:
    """Resolve Grilka, Widowed Warrior's ETB trigger onto a validated opponent creature."""
    if not validate_grilka_target(
        target_type_line,
        target_controller,
        source_controller,
        is_battlefield=is_battlefield,
    ):
        raise ValueError("Grilka target must be a creature an opponent controls on the battlefield")
    return GrilkaControlGrant(
        target_id=target_id,
        previous_controller=target_controller,
        controller=source_controller,
        untapped=True,
        active_turn=current_turn,
    )


def grilka_saboteur_treasure_tokens(
    damage_amount: int,
    *,
    grant: GrilkaControlGrant,
    current_turn: int,
) -> tuple[TreasureTokenSpec, ...]:
    """Create ``damage_amount`` tapped Treasure tokens when the granted trigger resolves."""
    if damage_amount <= 0 or not grant.grants_treasure_saboteur:
        return ()
    if current_turn != grant.active_turn:
        return ()
    return tuple(TreasureTokenSpec(controller=grant.controller) for _ in range(damage_amount))


# ---------------------------------------------------------------------------
# Guinan, Ancient Advisor
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GuinanActivationResult:
    """Resolution outcome for Guinan, Ancient Advisor's {1}, {T} ability."""

    recipient_ids: tuple[str, ...]
    counters_placed: int
    cards_drawn: int


def resolve_guinan_activation(
    permanents: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    current_turn: int,
) -> GuinanActivationResult:
    """Put a +1/+1 counter on each creature you control that entered this turn; draw if >= 2."""
    recipients: list[str] = []
    for perm in permanents:
        if perm.get("zone") != "battlefield":
            continue
        if perm.get("controller") != controller:
            continue
        if perm.get("entered_battlefield_turn") != current_turn:
            continue
        if not _is_creature_type_line(str(perm.get("type_line", ""))):
            continue
        recipients.append(str(perm.get("id", "")))
    recipients.sort()
    placed = len(recipients)
    return GuinanActivationResult(
        recipient_ids=tuple(recipients),
        counters_placed=placed,
        cards_drawn=1 if placed >= 2 else 0,
    )


__all__ = [
    "ALREADY_EXACT_CARDS",
    "AssimilatedPermanent",
    "BlockShrinkTrigger",
    "EXTRACTION_INTEGRANT_CAPABILITY",
    "EXTRACTION_INTEGRANT_NAME",
    "EXTRACTION_INTEGRANT_ORACLE_ID",
    "EZRI_DAX_CAPABILITY",
    "EZRI_DAX_NAME",
    "EZRI_DAX_ORACLE_ID",
    "ExtractionIntegrantGrant",
    "EzriDaxCopyEntry",
    "FAMILY_CARDS",
    "GIFT_OF_PERFECTION_CAPABILITY",
    "GIFT_OF_PERFECTION_NAME",
    "GIFT_OF_PERFECTION_ORACLE_ID",
    "GRILKA_CAPABILITY",
    "GRILKA_NAME",
    "GRILKA_ORACLE_ID",
    "GUINAN_ACTIVATION_COST",
    "GUINAN_CAPABILITY",
    "GUINAN_NAME",
    "GUINAN_ORACLE_ID",
    "GiftOfPerfectionResolution",
    "GrilkaControlGrant",
    "GuinanActivationResult",
    "TreasureTokenSpec",
    "apply_blocker_shrink",
    "assimilate_type_line",
    "build_ezri_dax_copy_entry",
    "eligible_ezri_dax_targets",
    "extraction_integrant_block_triggers",
    "extraction_integrant_grants",
    "grilka_saboteur_treasure_tokens",
    "resolve_gift_of_perfection",
    "resolve_grilka_etb",
    "resolve_guinan_activation",
    "validate_grilka_target",
]

ENTRY_GRANT_TEMPLATE = "entry-temporary-control-combat-reward-v1"
ENTRY_GRANT_TARGET = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                      "types_any": ["creature"], "controller_relation": "opponent"}
ENTRY_GRANT_CAPS = (
    GRILKA_CAPABILITY, "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    "continuous.control.fixed_resolution", "permanent.untap.effect", "target.revalidate_resolution",
    "continuous.ability.temporary_quoted_grant", "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "activation.tap_untap_cost.haste", "combat.attack.haste", "combat.damage.assignment.trample",
)


def entry_control_grant_effects(fragment):
    return (
        {"op": "gain_control", "card": "$target.0", "controller": "$controller",
         "duration": "until_end_of_turn", "source": "$source"},
        {"op": "untap", "card": "$target.0"},
        {"op": "apply_source_characteristics_until_end_of_turn", "schema_version": 7,
         "card": "$target.0", "keywords": ["Trample", "Haste"], "ability_fragments": [fragment],
         "exclude_source": False, "printed_only": False},
    )


def entry_control_grant_dependencies(program):
    from ..replacement.immutable import FrozenMap
    from .temporary_ability_grant import decode_temporary_ability_grant
    if (program.provenance.get("template_id") != ENTRY_GRANT_TEMPLATE
            and GRILKA_CAPABILITY not in program.capability_dependencies):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.event_condition is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or len(program.effects) != 3
            or FrozenMap(program.target_schema or {}) != FrozenMap(ENTRY_GRANT_TARGET)
            or type(program.target_schema["count"]) is not int):
        raise ValueError("Control and combat reward require one opposing creature on source entry")
    _, fragments = decode_temporary_ability_grant(program.effects[2])
    if (len(fragments) != 1 or fragments[0]["kind"] != "granted_triggered"
            or fragments[0]["value"]["event"] != "damage.dealt.self"
            or tuple(map(FrozenMap, program.effects)) != tuple(map(FrozenMap, entry_control_grant_effects(fragments[0])))):
        raise ValueError("Control, untap and temporary combat reward must resolve in order")
    return ENTRY_GRANT_CAPS


def validate_entry_control_child(program, lookup):
    if program is None or not entry_control_grant_dependencies(program):
        return
    from ..fixed_token_production import treasure_token_effect
    from ..replacement.immutable import FrozenMap
    from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec
    from .combat_damage_library_access import COMBAT_DAMAGE_LIBRARY_CONDITION
    fragment = program.effects[2]["ability_fragments"][0]["value"]
    child = lookup(fragment["semantic_key"])
    expected = {**treasure_token_effect(1), "tapped": True,
                "quantity": ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict()}
    if (child is None or child.oracle_id != program.oracle_id or child.ability_id != fragment["ability_id"]
            or child.provenance.get("granted_only") is not True or "granted_triggered_ability" not in child.coverage
            or (child.event, child.active_zone) != ("damage.dealt.self", "battlefield")
            or child.handlers or child.cost_schema is not None or child.target_schema is not None
            or child.trigger_limit is not None or FrozenMap(child.event_condition or {}) != COMBAT_DAMAGE_LIBRARY_CONDITION
            or tuple(map(FrozenMap, child.effects)) != (FrozenMap(expected),)
            or child.effects[0]["tapped"] is not True
            or not set(child.capability_dependencies) <= set(program.capability_dependencies)):
        raise ValueError("Temporary grant requires its original tapped Treasure combat-damage result")
