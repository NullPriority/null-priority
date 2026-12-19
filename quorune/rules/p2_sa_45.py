"""Typed, rulings-faithful helpers for Stage A ``sa-45`` (6 Commander precon cards).

Cards covered (oracle texts and Scryfall rulings verified against ``candidate287``):
- **Worldsoul's Rage** (``{X}{R}{G}``, Sorcery):
  Deals X damage to any target. Put up to X land cards from your hand and/or
  graveyard onto the battlefield tapped.
- **Brenard, Ginger Sculptor** (``{1}{G}{W}{U}``, 3/3 Legendary Creature — Human Artificer):
  Each creature you control that's a Food or a Golem gets +2/+2 and has trample.
  Whenever another nontoken creature you control dies, you may exile it. If you do,
  create a token that's a copy of that creature, except it's a 1/1 Food Golem
  artifact creature in addition to its other types and it has
  ``"{2}, {T}, Sacrifice this token: You gain 3 life."``
- **Bruse Tarl, Roving Rancher** (``{2}{R}{W}``, 4/3 Legendary Creature — Human Warrior):
  ``Oxen you control have double strike.`` (already compiled ``exact=True`` by baseline).
  Whenever Bruse Tarl enters or attacks, exile the top card of your library. If it's a
  land card, create a 2/2 white Ox creature token. Otherwise, you may cast it until
  the end of your next turn.
- **Double Down** (``{3}{U}``, Enchantment):
  Whenever you cast an outlaw spell, copy that spell. (Assassins, Mercenaries,
  Pirates, Rogues, and Warlocks are outlaws. Copies of permanent spells become tokens.)
- **Realmbreaker, the Invasion Tree** (``{3}``, Legendary Artifact):
  ``{2}, {T}: Target opponent mills three cards. Put a land card from their graveyard
  onto the battlefield tapped under your control. It gains "If this land would leave
  the battlefield, exile it instead of putting it anywhere else."``
  ``{10}, {T}, Sacrifice Realmbreaker: ...`` (already compiled ``exact=True`` by baseline).
- **Shapesharer** (``{1}{U}``, 1/1 Creature — Shapeshifter):
  ``Changeling`` (already compiled ``exact=True`` by baseline).
  ``{2}{U}: Target Shapeshifter becomes a copy of target creature until your next turn.``

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError

FAMILY_ID = "p2-sa-45"
SCHEMA_VERSION = 1

FAMILY_CARDS: tuple[str, ...] = (
    "Worldsoul's Rage",
    "Brenard, Ginger Sculptor",
    "Bruse Tarl, Roving Rancher",
    "Double Down",
    "Realmbreaker, the Invasion Tree",
    "Shapesharer",
)

# Fragment capability IDs (one per residual node wired in p2_wire_sa_45.py).
CAPABILITY_WORLDSOULS_RAGE = "spell.damage_x_and_put_up_to_x_lands_hand_or_graveyard_tapped"
CAPABILITY_BRENARD_STATIC = "static.food_or_golem_anthem_plus_two_trample"
CAPABILITY_BRENARD_DIES_COPY = "trigger.dies.exile_create_food_golem_copy_token"
CAPABILITY_BRUSE_TARL_TRIGGER = "trigger.etb_or_attack.exile_top_land_ox_else_impulse_cast"
CAPABILITY_DOUBLE_DOWN_COPY = "trigger.cast.outlaw_spell_copy_permanent_becomes_token"
CAPABILITY_REALMBREAKER_MILL_LAND = "activated.mill_three_opponent_land_tapped_exile_rider"
CAPABILITY_SHAPESHARER_COPY = "activated.shapeshifter_becomes_copy_until_next_turn"

FOOD_SAC_ABILITY_TEXT = "{2}, {T}, Sacrifice this token: You gain 3 life."
REALMBREAKER_EXILE_RIDER_TEXT = (
    "If this land would leave the battlefield, exile it instead of putting it anywhere else."
)

OUTLAW_CREATURE_TYPES: frozenset[str] = frozenset(
    {"assassin", "mercenary", "pirate", "rogue", "warlock"}
)
PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)
INSTANT_SPEED_TYPES: frozenset[str] = frozenset({"instant"})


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


def _is_permanent_type_line(type_line: str) -> bool:
    primary, _ = _split_type_line(type_line)
    return bool(primary & PERMANENT_TYPES)


# ---------------------------------------------------------------------------
# 1. Worldsoul's Rage
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WorldsoulRageResolution:
    fizzled: bool
    damage_dealt: int
    target_ref: str | None
    lands_put_tapped: tuple[str, ...]
    land_sources: tuple[tuple[str, str], ...]


def validate_worldsoul_rage_x(announced_x: int) -> int:
    if isinstance(announced_x, bool) or not isinstance(announced_x, int) or announced_x < 0:
        raise GameRuleError("Worldsoul's Rage requires a non-negative integer X")
    return announced_x


def resolve_worldsoul_rage(
    *,
    announced_x: int,
    target_ref: str | None,
    target_is_legal: bool,
    hand_lands: Sequence[Mapping[str, Any]] = (),
    graveyard_lands: Sequence[Mapping[str, Any]] = (),
) -> WorldsoulRageResolution:
    """Resolve Worldsoul's Rage (CR 120.3, CR 608.2b).

    If the single damage target is illegal on resolution, the entire spell fizzles
    and no lands are put onto the battlefield. Otherwise deals X damage to the
    target and puts up to X distinct land cards from hand and/or graveyard onto
    the battlefield tapped.
    """
    x_value = validate_worldsoul_rage_x(announced_x)
    if not target_is_legal or not target_ref:
        return WorldsoulRageResolution(
            fizzled=True,
            damage_dealt=0,
            target_ref=None,
            lands_put_tapped=(),
            land_sources=(),
        )

    chosen_ids: list[str] = []
    chosen_sources: list[tuple[str, str]] = []
    seen: set[str] = set()
    for zone, candidates in (("hand", hand_lands), ("graveyard", graveyard_lands)):
        for card in candidates:
            card_id = str(card.get("object_id") or card.get("card_id") or "")
            if not card_id:
                raise GameRuleError("Worldsoul's Rage land candidate requires object_id")
            if not _is_land_type_line(str(card.get("type_line") or "")):
                raise GameRuleError(f"Worldsoul's Rage cannot put nonland card {card_id!r} onto the battlefield")
            if card_id in seen:
                raise GameRuleError(f"Worldsoul's Rage duplicate land selection: {card_id!r}")
            seen.add(card_id)
            chosen_ids.append(card_id)
            chosen_sources.append((card_id, zone))

    if len(chosen_ids) > x_value:
        raise GameRuleError(
            f"Worldsoul's Rage can put at most X={x_value} land cards, got {len(chosen_ids)}"
        )

    return WorldsoulRageResolution(
        fizzled=False,
        damage_dealt=x_value,
        target_ref=target_ref,
        lands_put_tapped=tuple(chosen_ids),
        land_sources=tuple(chosen_sources),
    )


# ---------------------------------------------------------------------------
# 2. Brenard, Ginger Sculptor
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BrenardStaticBuff:
    power_bonus: int
    toughness_bonus: int
    grants_trample: bool


def brenard_static_buff(type_line: str) -> BrenardStaticBuff:
    """Return Brenard's static buff for a creature you control.

    A creature that is both a Food and a Golem receives ``+2/+2`` and trample once
    (not ``+4/+4``). Food is an artifact subtype (ruling 2024-11-08).
    """
    primary, subtypes = _split_type_line(type_line)
    if "creature" not in primary:
        return BrenardStaticBuff(power_bonus=0, toughness_bonus=0, grants_trample=False)
    if "food" in subtypes or "golem" in subtypes:
        return BrenardStaticBuff(power_bonus=2, toughness_bonus=2, grants_trample=True)
    return BrenardStaticBuff(power_bonus=0, toughness_bonus=0, grants_trample=False)


def is_brenard_eligible_death(card: Mapping[str, Any], *, controller: str, brenard_ref: str) -> bool:
    """True if ``card`` is another nontoken creature controlled by ``controller``."""
    if not controller or str(card.get("controller") or "") != controller:
        return False
    if str(card.get("object_id") or "") == brenard_ref:
        return False
    if bool(card.get("is_token", False)):
        return False
    primary, _ = _split_type_line(str(card.get("type_line") or ""))
    return "creature" in primary


@dataclass(frozen=True, slots=True)
class BrenardFoodGolemCopyToken:
    name: str
    mana_cost: str
    mana_value_x_is_zero: bool
    primary_types: tuple[str, ...]
    subtypes: tuple[str, ...]
    base_power: int
    base_toughness: int
    abilities: tuple[str, ...]
    is_token: bool
    copies_counters: bool
    copies_tapped_state: bool
    copies_non_copy_effects: bool


def build_brenard_food_golem_copy_token(
    source_card: Mapping[str, Any],
    *,
    copying_override: Mapping[str, Any] | None = None,
) -> BrenardFoodGolemCopyToken:
    """Build Brenard's 1/1 Food Golem artifact creature token copy (rulings 2023-09-01).

    - Copies printed values of the original creature, or whatever it was copying
      if ``copying_override`` is supplied.
    - Does not copy counters, tapped state, Auras, or non-copy effects.
    - Any ``{X}`` in the copied mana cost is 0.
    - Adds ``artifact``, ``creature`` primary types and ``food``, ``golem`` subtypes.
    - Overrides base power/toughness to ``1/1`` and grants the Food sacrifice ability.
    """
    copiable = copying_override if copying_override is not None else source_card
    primary, subtypes = _split_type_line(str(copiable.get("type_line") or ""))
    merged_primary = tuple(sorted(primary | {"artifact", "creature"}))
    merged_subtypes = tuple(sorted(subtypes | {"food", "golem"}))
    raw_abilities = tuple(
        str(a) for a in (copiable.get("abilities") or ()) if isinstance(a, str) and a
    )
    abilities = raw_abilities if FOOD_SAC_ABILITY_TEXT in raw_abilities else raw_abilities + (FOOD_SAC_ABILITY_TEXT,)
    mana_cost = str(copiable.get("mana_cost") or "")
    return BrenardFoodGolemCopyToken(
        name=str(copiable.get("name") or ""),
        mana_cost=mana_cost,
        mana_value_x_is_zero="{X}" in mana_cost.upper(),
        primary_types=merged_primary,
        subtypes=merged_subtypes,
        base_power=1,
        base_toughness=1,
        abilities=abilities,
        is_token=True,
        copies_counters=False,
        copies_tapped_state=False,
        copies_non_copy_effects=False,
    )


# ---------------------------------------------------------------------------
# 3. Bruse Tarl, Roving Rancher
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BruseTarlCastPermission:
    controller: str
    card_id: str
    card_type_line: str
    granted_on_turn: int
    expires_after_turn: int


@dataclass(frozen=True, slots=True)
class BruseTarlTriggerResult:
    exiled_card_id: str | None
    created_ox_token: bool
    ox_token_spec: Mapping[str, Any] | None
    cast_permission: BruseTarlCastPermission | None
    allows_playing_land: bool


def resolve_bruse_tarl_trigger(
    top_card: Mapping[str, Any] | None,
    *,
    controller: str,
    current_turn: int,
    next_controller_turn: int | None = None,
) -> BruseTarlTriggerResult:
    """Resolve Bruse Tarl's ETB/attack trigger (rulings 2024-04-12).

    - If the library is empty, nothing happens.
    - If the exiled card is a land card, creates a 2/2 white Ox creature token
      (does NOT allow playing the land card).
    - Otherwise grants permission to cast the exiled card until the end of the
      controller's next turn (normal costs and timing rules apply).
    """
    if top_card is None:
        return BruseTarlTriggerResult(
            exiled_card_id=None,
            created_ox_token=False,
            ox_token_spec=None,
            cast_permission=None,
            allows_playing_land=False,
        )
    card_id = str(top_card.get("object_id") or top_card.get("card_id") or "")
    type_line = str(top_card.get("type_line") or "")
    if _is_land_type_line(type_line):
        return BruseTarlTriggerResult(
            exiled_card_id=card_id,
            created_ox_token=True,
            ox_token_spec={
                "name": "Ox",
                "colors": ("W",),
                "type_line": "Creature — Ox",
                "power": 2,
                "toughness": 2,
            },
            cast_permission=None,
            allows_playing_land=False,
        )
    expires_after = next_controller_turn if next_controller_turn is not None else current_turn + 1
    return BruseTarlTriggerResult(
        exiled_card_id=card_id,
        created_ox_token=False,
        ox_token_spec=None,
        cast_permission=BruseTarlCastPermission(
            controller=controller,
            card_id=card_id,
            card_type_line=type_line,
            granted_on_turn=current_turn,
            expires_after_turn=expires_after,
        ),
        allows_playing_land=False,
    )


def can_cast_bruse_tarl_exiled_card(
    permission: BruseTarlCastPermission | None,
    *,
    caster: str,
    current_turn: int,
    is_main_phase_empty_stack: bool,
    has_flash: bool = False,
) -> bool:
    """Enforce expiry, ownership, non-land, and normal timing rules (ruling 2024-04-12)."""
    if permission is None:
        return False
    if caster != permission.controller:
        return False
    if current_turn > permission.expires_after_turn:
        return False
    if _is_land_type_line(permission.card_type_line):
        return False
    primary, _ = _split_type_line(permission.card_type_line)
    if bool(primary & INSTANT_SPEED_TYPES) or has_flash:
        return True
    return is_main_phase_empty_stack


# ---------------------------------------------------------------------------
# 4. Double Down
# ---------------------------------------------------------------------------

def is_outlaw_spell(type_line: str) -> bool:
    """Return True if a spell has at least one outlaw creature type (CR 700.1 / ruling 2024-04-12).

    Assassins, Mercenaries, Pirates, Rogues, and Warlocks are outlaws.
    Works for kindred spells too. ``"outlaw"`` itself is NOT a creature type.
    """
    primary, subtypes = _split_type_line(type_line)
    if "creature" not in primary and "kindred" not in primary:
        return False
    return bool(subtypes & OUTLAW_CREATURE_TYPES)


@dataclass(frozen=True, slots=True)
class DoubleDownSpellCopy:
    source_spell_id: str
    controller: str
    type_line: str
    becomes_token_on_resolution: bool
    counts_as_created_token: bool
    resolves_even_if_original_countered: bool


def resolve_double_down_trigger(
    spell: Mapping[str, Any],
    *,
    controller: str,
    was_cast: bool = True,
) -> DoubleDownSpellCopy | None:
    """Resolve Double Down's cast trigger (rulings 2024-04-12).

    - Only triggers when a spell is cast (never when put onto the battlefield).
    - Copies of permanent spells become tokens on resolution, and those tokens
      are NOT considered "created".
    - The copy resolves before the original spell even if the original is countered.
    """
    if not was_cast:
        return None
    if str(spell.get("controller") or "") != controller:
        return None
    type_line = str(spell.get("type_line") or "")
    if not is_outlaw_spell(type_line):
        return None
    is_permanent = _is_permanent_type_line(type_line)
    return DoubleDownSpellCopy(
        source_spell_id=str(spell.get("object_id") or spell.get("spell_id") or ""),
        controller=controller,
        type_line=type_line,
        becomes_token_on_resolution=is_permanent,
        counts_as_created_token=False,
        resolves_even_if_original_countered=True,
    )


# ---------------------------------------------------------------------------
# 5. Realmbreaker, the Invasion Tree
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RealmbreakerLandState:
    card_id: str
    owner: str
    controller: str
    entered_tapped: bool
    exile_if_leaves_battlefield: bool
    rider_text: str


@dataclass(frozen=True, slots=True)
class RealmbreakerMillResult:
    milled_card_ids: tuple[str, ...]
    land_put_onto_battlefield: RealmbreakerLandState | None


def resolve_realmbreaker_mill_and_land(
    opponent_library: Sequence[Mapping[str, Any]],
    opponent_graveyard: Sequence[Mapping[str, Any]],
    *,
    opponent: str,
    controller: str,
    chosen_land_id: str | None = None,
) -> RealmbreakerMillResult:
    """Resolve Realmbreaker's ``{2}, {T}`` ability (rulings 2023-04-14).

    Target opponent mills up to 3 cards first; then a land card from their
    graveyard (including one just milled) is put onto the battlefield tapped
    under ``controller``'s control with the exile-if-it-would-leave rider.
    """
    milled = list(opponent_library[:3])
    milled_ids = tuple(str(c.get("object_id") or c.get("card_id") or "") for c in milled)
    combined_gy = list(opponent_graveyard) + milled
    land_cards = {
        str(c.get("object_id") or c.get("card_id") or ""): c
        for c in combined_gy
        if _is_land_type_line(str(c.get("type_line") or ""))
    }

    if chosen_land_id is None:
        return RealmbreakerMillResult(milled_card_ids=milled_ids, land_put_onto_battlefield=None)
    if chosen_land_id not in land_cards:
        raise GameRuleError(
            f"Realmbreaker chosen land {chosen_land_id!r} is not a land card in target opponent's graveyard"
        )
    return RealmbreakerMillResult(
        milled_card_ids=milled_ids,
        land_put_onto_battlefield=RealmbreakerLandState(
            card_id=chosen_land_id,
            owner=opponent,
            controller=controller,
            entered_tapped=True,
            exile_if_leaves_battlefield=True,
            rider_text=REALMBREAKER_EXILE_RIDER_TEXT,
        ),
    )


def realmbreaker_leave_battlefield_destination(
    land_state: RealmbreakerLandState,
    *,
    intended_destination: str,
) -> str:
    """Return the replacement destination when a Realmbreaker-stolen land would leave play."""
    if land_state.exile_if_leaves_battlefield:
        return "exile"
    return intended_destination


# ---------------------------------------------------------------------------
# 6. Shapesharer
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ShapesharerCopyEffect:
    fizzled: bool
    source_shapeshifter_id: str | None
    copied_name: str | None
    copied_type_line: str | None
    base_power: int | None
    base_toughness: int | None
    copied_abilities: tuple[str, ...]
    mana_cost: str | None
    colors: tuple[str, ...]
    duration: str
    is_face_down: bool
    preserves_prior_non_copy_effects: bool
    copies_counters: bool
    lost_changeling: bool
    lost_shapesharer_ability: bool


def _has_shapeshifter_type(card: Mapping[str, Any]) -> bool:
    _, subtypes = _split_type_line(str(card.get("type_line") or ""))
    if "shapeshifter" in subtypes:
        return True
    abilities = {str(a).casefold() for a in (card.get("abilities") or ())}
    return bool(card.get("has_changeling", False)) or "changeling" in abilities


def resolve_shapesharer_copy(
    shapeshifter_card: Mapping[str, Any],
    target_creature: Mapping[str, Any],
    *,
    is_shapeshifter_legal: bool = True,
    is_creature_legal: bool = True,
    copying_override: Mapping[str, Any] | None = None,
    is_face_down: bool = False,
) -> ShapesharerCopyEffect:
    """Resolve Shapesharer's ``{2}{U}`` copy ability (rulings 2007-10-01, 2017-09-29).

    - If either target becomes illegal, the ability resolves with no effect.
    - Copies printed values (or current copy values via ``copying_override``)
      until just before controller's next untap step (even if skipped).
    - If target is face-down, becomes a 2/2 creature with no name, creature type,
      abilities, mana cost, or color; remains face-up.
    - Does not copy counters or non-copy effects; prior non-copy effects on the
      Shapeshifter itself continue to apply.
    """
    shapeshifter_id = str(shapeshifter_card.get("object_id") or "")
    if not is_shapeshifter_legal or not is_creature_legal:
        return ShapesharerCopyEffect(
            fizzled=True,
            source_shapeshifter_id=None,
            copied_name=None,
            copied_type_line=None,
            base_power=None,
            base_toughness=None,
            copied_abilities=(),
            mana_cost=None,
            colors=(),
            duration="none",
            is_face_down=False,
            preserves_prior_non_copy_effects=True,
            copies_counters=False,
            lost_changeling=False,
            lost_shapesharer_ability=False,
        )
    if not _has_shapeshifter_type(shapeshifter_card):
        raise GameRuleError("Shapesharer's first target must be a Shapeshifter")

    if is_face_down:
        return ShapesharerCopyEffect(
            fizzled=False,
            source_shapeshifter_id=shapeshifter_id,
            copied_name="",
            copied_type_line="Creature",
            base_power=2,
            base_toughness=2,
            copied_abilities=(),
            mana_cost="",
            colors=(),
            duration="until_next_untap_step_start",
            is_face_down=False,
            preserves_prior_non_copy_effects=True,
            copies_counters=False,
            lost_changeling=True,
            lost_shapesharer_ability=True,
        )

    copiable = copying_override if copying_override is not None else target_creature
    copied_abilities = tuple(
        str(a) for a in (copiable.get("abilities") or ()) if isinstance(a, str) and a
    )
    abilities_cf = {a.casefold() for a in copied_abilities}
    has_changeling_now = bool(copiable.get("has_changeling", False)) or "changeling" in abilities_cf
    is_shapesharer_now = str(copiable.get("name") or "") == "Shapesharer"
    return ShapesharerCopyEffect(
        fizzled=False,
        source_shapeshifter_id=shapeshifter_id,
        copied_name=str(copiable.get("name") or ""),
        copied_type_line=str(copiable.get("type_line") or ""),
        base_power=copiable.get("power"),
        base_toughness=copiable.get("toughness"),
        copied_abilities=copied_abilities,
        mana_cost=str(copiable.get("mana_cost") or ""),
        colors=tuple(str(c) for c in (copiable.get("colors") or ())),
        duration="until_next_untap_step_start",
        is_face_down=False,
        preserves_prior_non_copy_effects=True,
        copies_counters=False,
        lost_changeling=not has_changeling_now,
        lost_shapesharer_ability=not is_shapesharer_now,
    )


__all__ = [
    "BrenardFoodGolemCopyToken",
    "BrenardStaticBuff",
    "BruseTarlCastPermission",
    "BruseTarlTriggerResult",
    "CAPABILITY_BRENARD_DIES_COPY",
    "CAPABILITY_BRENARD_STATIC",
    "CAPABILITY_BRUSE_TARL_TRIGGER",
    "CAPABILITY_DOUBLE_DOWN_COPY",
    "CAPABILITY_REALMBREAKER_MILL_LAND",
    "CAPABILITY_SHAPESHARER_COPY",
    "CAPABILITY_WORLDSOULS_RAGE",
    "DoubleDownSpellCopy",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "FOOD_SAC_ABILITY_TEXT",
    "OUTLAW_CREATURE_TYPES",
    "REALMBREAKER_EXILE_RIDER_TEXT",
    "RealmbreakerLandState",
    "RealmbreakerMillResult",
    "SCHEMA_VERSION",
    "ShapesharerCopyEffect",
    "WorldsoulRageResolution",
    "brenard_static_buff",
    "build_brenard_food_golem_copy_token",
    "can_cast_bruse_tarl_exiled_card",
    "is_brenard_eligible_death",
    "is_outlaw_spell",
    "realmbreaker_leave_battlefield_destination",
    "resolve_bruse_tarl_trigger",
    "resolve_double_down_trigger",
    "resolve_realmbreaker_mill_and_land",
    "resolve_shapesharer_copy",
    "resolve_worldsoul_rage",
    "validate_worldsoul_rage_x",
]
