"""Typed rules helpers for Stage A ``sa-19`` (6 newest ``2026-06-26`` Commander cards).

Cards covered:
- ``Batroc the Leaper`` (multikicker entry +1/+1 counters; ETB damage = power to up to X targets)
- ``Black Bolt, Inhuman King`` (Lethal Voice: becomes target of opponent spell/ability -> destroy target nonland permanent that player controls)
- ``Captain America, Team Leader`` (another Hero you control enters -> vigilance + haste EOT, +1/+1 counter on it and on Captain America)
- ``Captain Marvel, Apex Avenger`` (put counters on another non-Kree creature -> optional same number and kind on Captain Marvel)
- ``Crystal, Inhuman Princess`` (cast noncreature spell -> X damage to each opponent, X = number of colors that spell is)
- ``Damocles Base, Sword of Kang`` (combat damage to player -> villainous choice: sac nontoken creature or lose 2 life and you draw 2 cards)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Batroc the Leaper",
    "Black Bolt, Inhuman King",
    "Captain America, Team Leader",
    "Captain Marvel, Apex Avenger",
    "Crystal, Inhuman Princess",
    "Damocles Base, Sword of Kang",
)

BATROC_ENTRY_COUNTERS_CAPABILITY = (
    "replacement.etb.batroc_multikicker_plus_one_counters"
)
BATROC_ETB_DAMAGE_CAPABILITY = (
    "trigger.etb.batroc_damage_power_up_to_x_kicked_targets"
)
BLACK_BOLT_LETHAL_VOICE_CAPABILITY = (
    "trigger.becomes_target.opponent_destroy_nonland_permanent"
)
CAPTAIN_AMERICA_HERO_ETB_CAPABILITY = (
    "trigger.etb.other_hero_vigilance_haste_and_plus_one_counters"
)
CAPTAIN_MARVEL_COPY_COUNTERS_CAPABILITY = (
    "trigger.counters.copy_non_kree_creature_counters_optional"
)
CRYSTAL_NONCREATURE_DAMAGE_CAPABILITY = (
    "trigger.cast.noncreature_damage_each_opponent_spell_colors"
)
DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPABILITY = (
    "trigger.combat_damage.villainous_choice_sac_nontoken_or_drain_draw"
)

_MTG_COLORS = frozenset({"W", "U", "B", "R", "G"})


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _card_subtypes(card: Mapping[str, Any]) -> frozenset[str]:
    subtypes = card.get("subtypes")
    if isinstance(subtypes, (list, tuple, set, frozenset)):
        return _normalize_tokens(subtypes)
    type_line = str(card.get("type_line") or "")
    for sep in ("—", "-"):
        if sep in type_line:
            return _normalize_tokens(type_line.split(sep, 1)[1].split())
    return frozenset()


def _card_types(card: Mapping[str, Any]) -> frozenset[str]:
    card_types = card.get("card_types")
    if isinstance(card_types, (list, tuple, set, frozenset)):
        return _normalize_tokens(card_types)
    type_line = str(card.get("type_line") or "")
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return _normalize_tokens(left.split())


def is_hero(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has the Hero subtype."""
    return "hero" in _card_subtypes(card)


def is_kree(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has the Kree subtype."""
    return "kree" in _card_subtypes(card)


def is_creature(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has the Creature card type."""
    return "creature" in _card_types(card)


def is_nonland_permanent(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` is a nonland permanent."""
    return "land" not in _card_types(card)


# ---------------------------------------------------------------------------
# Batroc the Leaper
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BatrocETBDamageResult:
    damage_per_target: int
    targets: tuple[str, ...]


def batroc_entry_plus_one_counters(times_kicked: int) -> int:
    """Return the number of +1/+1 counters Batroc enters with."""
    return max(0, int(times_kicked))


def resolve_batroc_etb_damage(
    *,
    times_kicked: int,
    power: int,
    target_ids: Sequence[str],
) -> BatrocETBDamageResult:
    """Resolve Batroc's ETB trigger: deal damage equal to power to up to X targets.

    X is the number of times Batroc was kicked. Duplicate targets are rejected
    because Magic targets are distinct instances of the word 'target' (here
    'each of up to X targets' selects up to X distinct objects/players).
    """
    max_targets = max(0, int(times_kicked))
    deduped = list(dict.fromkeys(str(tid) for tid in target_ids))
    if len(deduped) != len(target_ids):
        raise ValueError("Batroc ETB targets must be distinct")
    if len(deduped) > max_targets:
        raise ValueError(
            f"Batroc can target at most {max_targets} targets (kicked {max_targets} times)"
        )
    dmg = max(0, int(power))
    return BatrocETBDamageResult(damage_per_target=dmg, targets=tuple(deduped))


# ---------------------------------------------------------------------------
# Black Bolt, Inhuman King
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BlackBoltLethalVoiceResult:
    triggered: bool
    destroyed_id: str | None


def resolve_black_bolt_lethal_voice(
    *,
    source_controller: str,
    black_bolt_controller: str,
    target_permanent: Mapping[str, Any] | None = None,
) -> BlackBoltLethalVoiceResult:
    """Resolve Black Bolt's Lethal Voice trigger.

    Triggers only when Black Bolt becomes the target of a spell or ability an
    opponent controls. Destroys target nonland permanent that player controls.
    """
    if source_controller == black_bolt_controller:
        return BlackBoltLethalVoiceResult(triggered=False, destroyed_id=None)
    if target_permanent is None:
        return BlackBoltLethalVoiceResult(triggered=True, destroyed_id=None)
    if target_permanent.get("controller") != source_controller:
        raise ValueError("Target permanent must be controlled by the targeting opponent")
    if not is_nonland_permanent(target_permanent):
        raise ValueError("Target permanent must be a nonland permanent")
    return BlackBoltLethalVoiceResult(
        triggered=True,
        destroyed_id=str(target_permanent["object_id"]),
    )


# ---------------------------------------------------------------------------
# Captain America, Team Leader
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CaptainAmericaHeroETBResult:
    triggered: bool
    granted_keywords_eot: tuple[str, ...]
    counters_on_hero: int
    counters_on_captain_america: int


def resolve_captain_america_hero_etb(
    *,
    entering_permanent: Mapping[str, Any],
    captain_america_id: str,
    controller: str,
) -> CaptainAmericaHeroETBResult:
    """Resolve Captain America, Team Leader's Hero ETB trigger.

    Whenever another Hero you control enters, it gains vigilance and haste until
    end of turn. Put a +1/+1 counter on that Hero and a +1/+1 counter on Captain America.
    """
    entering_id = str(entering_permanent.get("object_id") or "")
    if (
        entering_id == captain_america_id
        or entering_permanent.get("controller") != controller
        or not is_hero(entering_permanent)
    ):
        return CaptainAmericaHeroETBResult(
            triggered=False,
            granted_keywords_eot=(),
            counters_on_hero=0,
            counters_on_captain_america=0,
        )
    return CaptainAmericaHeroETBResult(
        triggered=True,
        granted_keywords_eot=("vigilance", "haste"),
        counters_on_hero=1,
        counters_on_captain_america=1,
    )


# ---------------------------------------------------------------------------
# Captain Marvel, Apex Avenger
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CaptainMarvelCounterCopyResult:
    triggered: bool
    copied_counters: tuple[tuple[str, int], ...]


def resolve_captain_marvel_counter_copy(
    *,
    actor: str,
    controller: str,
    target_creature: Mapping[str, Any],
    captain_marvel_id: str,
    counters_put: Mapping[str, int],
    accept: bool = True,
) -> CaptainMarvelCounterCopyResult:
    """Resolve Captain Marvel, Apex Avenger's counter-copy trigger.

    Whenever you put one or more counters on another creature, if it's not a Kree,
    you may put the same number and kind of counters on Captain Marvel.
    """
    positive = tuple(
        (str(kind), int(count))
        for kind, count in counters_put.items()
        if int(count) > 0
    )
    if (
        actor != controller
        or not positive
        or str(target_creature.get("object_id") or "") == captain_marvel_id
        or not is_creature(target_creature)
        or is_kree(target_creature)
    ):
        return CaptainMarvelCounterCopyResult(triggered=False, copied_counters=())
    if not accept:
        return CaptainMarvelCounterCopyResult(triggered=True, copied_counters=())
    return CaptainMarvelCounterCopyResult(triggered=True, copied_counters=positive)


# ---------------------------------------------------------------------------
# Crystal, Inhuman Princess
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CrystalNoncreatureTriggerResult:
    triggered: bool
    damage_per_opponent: int
    damage_by_opponent: tuple[tuple[str, int], ...]


def count_spell_colors(colors: Iterable[str]) -> int:
    """Count the distinct MTG colors (W, U, B, R, G) of a spell."""
    normalized = {
        c.strip().upper()
        for c in colors
        if isinstance(c, str) and c.strip().upper() in _MTG_COLORS
    }
    return len(normalized)


def resolve_crystal_noncreature_trigger(
    *,
    spell_card_types: Iterable[str],
    spell_colors: Iterable[str],
    opponents: Sequence[str],
) -> CrystalNoncreatureTriggerResult:
    """Resolve Crystal, Inhuman Princess's noncreature spell cast trigger.

    Whenever you cast a noncreature spell, Crystal deals X damage to each opponent,
    where X is the number of colors that spell is. Colorless spells deal 0 damage.
    """
    types_norm = _normalize_tokens(spell_card_types)
    if "creature" in types_norm:
        return CrystalNoncreatureTriggerResult(
            triggered=False,
            damage_per_opponent=0,
            damage_by_opponent=(),
        )
    dmg = count_spell_colors(spell_colors)
    return CrystalNoncreatureTriggerResult(
        triggered=True,
        damage_per_opponent=dmg,
        damage_by_opponent=tuple((str(opp), dmg) for opp in opponents),
    )


# ---------------------------------------------------------------------------
# Damocles Base, Sword of Kang
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DamoclesBaseChoiceResult:
    choice: str
    sacrificed_id: str | None
    defender_life_loss: int
    controller_cards_drawn: int


def resolve_damocles_base_villainous_choice(
    *,
    choice: str,
    defender: str,
    battlefield: Sequence[Mapping[str, Any]],
    sacrifice_id: str | None = None,
) -> DamoclesBaseChoiceResult:
    """Resolve Damocles Base's villainous choice trigger.

    - ``"sacrifice"``: defender sacrifices a nontoken creature they control.
      If they control no nontoken creatures, they may still choose this option
      (Rule 701.54a / impossible action) and sacrifice nothing.
    - ``"lose_life_draw"``: defender loses 2 life and Damocles Base's controller draws 2 cards.
    """
    if choice == "sacrifice":
        eligible = [
            c
            for c in battlefield
            if c.get("controller") == defender
            and is_creature(c)
            and not bool(c.get("is_token", False))
        ]
        if not eligible:
            if sacrifice_id is not None:
                raise ValueError("Defender controls no nontoken creatures to sacrifice")
            return DamoclesBaseChoiceResult(
                choice="sacrifice",
                sacrificed_id=None,
                defender_life_loss=0,
                controller_cards_drawn=0,
            )
        chosen = next((c for c in eligible if c.get("object_id") == sacrifice_id), None)
        if chosen is None:
            raise ValueError(
                f"Sacrifice target {sacrifice_id!r} must be a nontoken creature controlled by defender"
            )
        return DamoclesBaseChoiceResult(
            choice="sacrifice",
            sacrificed_id=str(chosen["object_id"]),
            defender_life_loss=0,
            controller_cards_drawn=0,
        )
    if choice == "lose_life_draw":
        return DamoclesBaseChoiceResult(
            choice="lose_life_draw",
            sacrificed_id=None,
            defender_life_loss=2,
            controller_cards_drawn=2,
        )
    raise ValueError(f"Unknown villainous choice: {choice!r}")
