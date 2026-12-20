"""Semantic runtime handlers for Essence Backlash (counter target creature spell
and deal damage equal to that spell's power to its controller) and Tablet of the
Guilds (as it enters choose two different colors; whenever you cast a spell,
gain 1 life for each of the chosen colors it is).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ESSENCE_BACKLASH_NAME = "Essence Backlash"
ESSENCE_BACKLASH_ORACLE_ID = "f51ed0b4-c144-458e-b97c-618b9e1cf25d"
ESSENCE_BACKLASH_TEMPLATE_ID = "essence-backlash-counter-power-burn-v1"
ESSENCE_BACKLASH_OP = "essence_backlash_counter_power_burn"
ESSENCE_BACKLASH_HANDLER_ID = "choice.creature_counter_power_burn.essence_backlash.v1"
ESSENCE_BACKLASH_CAPABILITY = (
    "spell.counter_creature_deal_power_damage_to_controller"
)
ESSENCE_BACKLASH_EVENT = "creature_counter_power_burn.essence_backlash.resolved"
ESSENCE_BACKLASH_STATS_KEY = "essence_backlash_records"

TABLET_OF_THE_GUILDS_NAME = "Tablet of the Guilds"
TABLET_OF_THE_GUILDS_ORACLE_ID = "71ce7034-1400-4e7c-9ef3-37baed669faf"
TABLET_OF_THE_GUILDS_CHOOSE_TEMPLATE_ID = (
    "tablet-of-the-guilds-choose-two-colors-v1"
)
TABLET_OF_THE_GUILDS_CHOOSE_OP = "tablet_of_the_guilds_choose_colors"
TABLET_OF_THE_GUILDS_CHOOSE_HANDLER_ID = (
    "choice.color_pair_lifegain.tablet_choose_colors.v1"
)
TABLET_OF_THE_GUILDS_CAST_TEMPLATE_ID = (
    "tablet-of-the-guilds-cast-spell-lifegain-v1"
)
TABLET_OF_THE_GUILDS_CAST_OP = "tablet_of_the_guilds_cast_lifegain"
TABLET_OF_THE_GUILDS_CAST_HANDLER_ID = (
    "choice.color_pair_lifegain.tablet_cast_lifegain.v1"
)
TABLET_OF_THE_GUILDS_CAPABILITY = (
    "artifact.etb_choose_two_colors_cast_spell_gain_life"
)
TABLET_OF_THE_GUILDS_CHOOSE_EVENT = (
    "color_pair_lifegain.tablet_of_the_guilds.colors_chosen"
)
TABLET_OF_THE_GUILDS_CAST_EVENT = (
    "color_pair_lifegain.tablet_of_the_guilds.life_gained"
)
TABLET_OF_THE_GUILDS_STATS_KEY = "tablet_of_the_guilds_records"
TABLET_OF_THE_GUILDS_CHOICE_STATS_KEY = "tablet_of_the_guilds_choices"

LEGAL_MTG_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")
_COLOR_NAME_TO_CODE: dict[str, str] = {
    "w": "W",
    "white": "W",
    "u": "U",
    "blue": "U",
    "b": "B",
    "black": "B",
    "r": "R",
    "red": "R",
    "g": "G",
    "green": "G",
}
_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")
_INT_RE = re.compile(r"^[+-]?\d+$")

CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_OPS: frozenset[str] = frozenset(
    {
        ESSENCE_BACKLASH_OP,
        TABLET_OF_THE_GUILDS_CHOOSE_OP,
        TABLET_OF_THE_GUILDS_CAST_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EssenceBacklashIntent:
    """Intent for Essence Backlash: counter target creature spell and deal
    damage equal to that spell's power to its controller.

    Rulings (2012-10-01):
    - Abilities that change the power of a creature on the battlefield (such as
      Collective Blessing) do not affect a creature spell's power on the stack.
    - Essence Backlash can target a creature spell that can't be countered; on
      resolution it won't counter the spell, but it still deals damage.
    - If the creature's power is ``*`` and it has a characteristic-defining
      ability defining its power, use that ability to determine its power.
    """

    controller: str
    source_ref: str
    target_spell_ref: str = ""
    target_controller: str = ""
    spell_power: int = 0
    damage_dealt: int = 0
    prevented_damage: int = 0
    countered: bool = False
    uncounterable: bool = False
    had_target: bool = True
    target_illegal: bool = False


@dataclass(frozen=True)
class TabletOfTheGuildsChooseColorsIntent:
    """Intent for Tablet of the Guilds' as-it-enters choice of two distinct
    colors (Ruling 2012-10-01: colorless is not a color).
    """

    controller: str
    source_ref: str
    chosen_colors: tuple[str, ...] = ()


@dataclass(frozen=True)
class TabletOfTheGuildsCastLifegainIntent:
    """Intent for Tablet of the Guilds' cast trigger: whenever its controller
    casts a spell, gain 1 life for each of the chosen colors that spell is.
    """

    controller: str
    source_ref: str
    caster: str = ""
    spell_ref: str = ""
    chosen_colors: tuple[str, ...] = ()
    spell_colors: tuple[str, ...] = ()
    matching_colors: tuple[str, ...] = ()
    life_gained: int = 0
    triggered: bool = False


CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_INTENT_TYPES: tuple[
    type[Any], ...
] = (
    EssenceBacklashIntent,
    TabletOfTheGuildsChooseColorsIntent,
    TabletOfTheGuildsCastLifegainIntent,
)


# ---------------------------------------------------------------------------
# Color & card helpers
# ---------------------------------------------------------------------------


def normalize_mtg_color(value: Any) -> str | None:
    """Normalize a color name or symbol to ``W``, ``U``, ``B``, ``R``, or ``G``.

    Returns ``None`` for colorless (``C`` / ``colorless``) or any invalid token.
    """
    if value is None:
        return None
    token = str(value).strip().casefold()
    if token.startswith("{") and token.endswith("}"):
        token = token[1:-1].strip()
    return _COLOR_NAME_TO_CODE.get(token)


def normalize_chosen_color_pair(values: Sequence[Any] | Any) -> tuple[str, ...]:
    """Validate and canonicalize exactly two distinct MTG colors.

    Raises ``SemanticNodeError`` if fewer/more than two colors, duplicates, or
    non-colors (including colorless) are supplied.
    """
    if isinstance(values, (str, bytes)):
        raise SemanticNodeError(
            f"{TABLET_OF_THE_GUILDS_NAME}: must choose two distinct colors, got scalar {values!r}"
        )
    if not isinstance(values, Sequence):
        raise SemanticNodeError(
            f"{TABLET_OF_THE_GUILDS_NAME}: chosen colors must be a sequence"
        )
    raw = list(values)
    if len(raw) != 2:
        raise SemanticNodeError(
            f"{TABLET_OF_THE_GUILDS_NAME}: must choose exactly 2 different colors, got {len(raw)}"
        )
    normalized: list[str] = []
    for item in raw:
        code = normalize_mtg_color(item)
        if code is None:
            raise SemanticNodeError(
                f"{TABLET_OF_THE_GUILDS_NAME}: invalid color {item!r}; colorless is not a color"
            )
        normalized.append(code)
    if normalized[0] == normalized[1]:
        raise SemanticNodeError(
            f"{TABLET_OF_THE_GUILDS_NAME}: must choose two different colors, got duplicate {normalized[0]!r}"
        )
    return (normalized[0], normalized[1])


def _colors_from_mana_cost(mana_cost: str) -> frozenset[str]:
    found: set[str] = set()
    for match in _MANA_SYMBOL_RE.finditer(mana_cost or ""):
        parts = match.group(1).upper().split("/")
        for part in parts:
            if part in LEGAL_MTG_COLORS:
                found.add(part)
    return frozenset(found)


def _card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _stack_item_ref(item: Any) -> str:
    return str(getattr(item, "ref", "") or getattr(item, "stack_id", "") or "")


def _record_for(host_or_query: Any, card: Any) -> Any:
    if card is None:
        return None
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        return rec
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            rec = eff(card)
            if rec is not None:
                return rec
        except Exception:
            pass
    return None


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset(), frozenset()
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        rec = _record_for(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        types = frozenset(str(t).casefold() for t in (ann.get("types") or ()) if t)
        subtypes = frozenset(str(s).casefold() for s in (ann.get("subtypes") or ()) if s)
        supertypes = frozenset(
            str(s).casefold() for s in (ann.get("supertypes") or ()) if s
        )
        return types, subtypes, supertypes
    return frozenset(), frozenset(), frozenset()


def _card_for_stack_item(host_or_query: Any, item: Any) -> Any:
    if item is None:
        return None
    card_oid = str(
        getattr(item, "card_object_id", "") or getattr(item, "source_object_id", "") or ""
    )
    if card_oid:
        card = _card_by_ref(host_or_query, card_oid)
        if card is not None:
            return card
        state = _resolve_state(host_or_query)
        cards = getattr(state, "cards", None) if state is not None else None
        if isinstance(cards, Mapping):
            if card_oid in cards:
                return cards[card_oid]
            for c in cards.values():
                if str(getattr(c, "object_id", "") or "") == card_oid:
                    return c
    item_ref = _stack_item_ref(item)
    if item_ref:
        card = _card_by_ref(host_or_query, item_ref)
        if card is not None:
            return card
    return None


def _ensure_zone_list(pstate: Any, zone_name: str) -> list[str]:
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, dict):
        if zone_name not in zones or not isinstance(zones[zone_name], list):
            zones[zone_name] = list(zones.get(zone_name) or ())
        return zones[zone_name]
    raise SemanticNodeError(
        f"PlayerState for {getattr(pstate, 'seat', '?')!r} lacks mutable zones dict"
    )


def _iter_stack(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    stack = getattr(state, "stack", None)
    if isinstance(stack, (list, tuple)):
        return list(stack)
    return []


def find_stack_item_by_ref(host_or_query: Any, ref: str) -> Any:
    if not ref:
        return None
    for item in _iter_stack(host_or_query):
        if (
            str(getattr(item, "ref", "") or "") == ref
            or str(getattr(item, "stack_id", "") or "") == ref
            or str(getattr(item, "card_object_id", "") or "") == ref
        ):
            return item
    return None


def _is_stack_item_spell(item: Any) -> bool:
    if item is None:
        return False
    kind = str(getattr(item, "kind", "spell") or "spell").casefold()
    return kind == "spell"


def is_creature_spell(host_or_query: Any, item: Any) -> bool:
    """Return True if ``item`` is a creature spell on the stack."""
    if not _is_stack_item_spell(item):
        return False
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        ctx_tl = str(ctx.get("type_line") or "")
        if ctx_tl:
            types, _, _ = type_parts(ctx_tl)
            return "creature" in {str(t).casefold() for t in types}
        if "is_creature" in ctx:
            return bool(ctx["is_creature"])
    card = _card_for_stack_item(host_or_query, item)
    if card is not None:
        types, _, _ = _card_type_parts(host_or_query, card)
        return "creature" in types
    return False


def is_spell_uncounterable(host_or_query: Any, item: Any) -> bool:
    """Return True if the spell cannot be countered (Ruling 2012-10-01)."""
    if item is None:
        return False
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping) and bool(ctx.get("cant_be_countered", False)):
        return True
    card = _card_for_stack_item(host_or_query, item)
    if card is not None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping) and bool(ann.get("cant_be_countered", False)):
            return True
        rec = _record_for(host_or_query, card)
        if rec is not None:
            oracle = str(getattr(rec, "oracle_text", "") or "").casefold()
            if "this spell can't be countered" in oracle or "can't be countered" in oracle:
                return True
    return False


def legal_creature_spell_targets(
    host_or_query: Any,
    *,
    exclude_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of all legal creature spells on the stack.

    Ruling 2012-10-01: uncounterable creature spells ARE legal targets for
    Essence Backlash.
    """
    targets: list[str] = []
    for item in _iter_stack(host_or_query):
        ref = _stack_item_ref(item)
        if not ref or (exclude_ref and ref == exclude_ref):
            continue
        if is_creature_spell(host_or_query, item):
            targets.append(ref)
    return tuple(targets)


def resolve_creature_spell_power(
    host_or_query: Any,
    item: Any,
    effect: Mapping[str, Any] | None = None,
) -> int:
    """Determine a creature spell's power on the stack.

    Rulings (2012-10-01):
    - Abilities that change the power of a creature on the battlefield (such as
      Collective Blessing) do NOT affect a creature spell's power on the stack.
      All battlefield-only modifiers (``power_mod``, ``temp_pt_mods``,
      ``anthem_power``, ``battlefield_power_bonus``) are intentionally ignored.
    - If the creature's power is ``*`` and it has a characteristic-defining
      ability (CDA) defining its power, use that ability to determine its power.
    """
    eff = effect if isinstance(effect, Mapping) else {}
    ctx = getattr(item, "context", None) if item is not None else None
    ctx_map = ctx if isinstance(ctx, Mapping) else {}
    card = _card_for_stack_item(host_or_query, item)
    ann = getattr(card, "annotations", None) if card is not None else None
    ann_map = ann if isinstance(ann, Mapping) else {}
    rec = _record_for(host_or_query, card) if card is not None else None

    raw_power: Any = None
    if "power" in ctx_map and ctx_map["power"] is not None:
        raw_power = ctx_map["power"]
    elif rec is not None and getattr(rec, "power", None) is not None:
        raw_power = getattr(rec, "power")
    elif "power" in ann_map and ann_map["power"] is not None:
        raw_power = ann_map["power"]

    # Explicit CDA value takes precedence when power is characteristic-defined ("*").
    cda_raw = (
        eff.get("cda_power")
        if "cda_power" in eff
        else ctx_map.get("cda_power")
        if "cda_power" in ctx_map
        else ann_map.get("cda_power")
        if "cda_power" in ann_map
        else None
    )

    power_str = str(raw_power).strip() if raw_power is not None else ""
    if "*" in power_str:
        if callable(cda_raw):
            return int(cda_raw(host_or_query, item, card))
        if cda_raw is not None:
            base = int(cda_raw)
        else:
            # Fail-closed to 0 when CDA cannot be evaluated dynamically.
            base = 0
        # Handle simple offsets like "1+*" or "*+1"
        compact = power_str.replace(" ", "")
        if compact == "*":
            return base
        m_pre = re.match(r"^([+-]?\d+)\+\*$", compact)
        if m_pre:
            return int(m_pre.group(1)) + base
        m_post = re.match(r"^\*([+-]\d+)$", compact)
        if m_post:
            return base + int(m_post.group(1))
        return base

    if power_str and _INT_RE.match(power_str):
        return int(power_str)
    if cda_raw is not None and not callable(cda_raw):
        return int(cda_raw)
    if isinstance(raw_power, (int, float)) and not isinstance(raw_power, bool):
        return int(raw_power)
    return 0


def resolve_spell_colors(
    host_or_query: Any,
    item: Any = None,
    effect: Mapping[str, Any] | None = None,
) -> tuple[str, ...]:
    """Return canonical sorted colors (subset of W/U/B/R/G) of a spell."""
    eff = effect if isinstance(effect, Mapping) else {}
    ctx = getattr(item, "context", None) if item is not None else None
    ctx_map = ctx if isinstance(ctx, Mapping) else {}

    raw_colors: Any = None
    if "spell_colors" in eff:
        raw_colors = eff.get("spell_colors")
    elif "colors" in ctx_map:
        raw_colors = ctx_map.get("colors")
    elif item is not None and getattr(item, "colors", None) is not None:
        raw_colors = getattr(item, "colors")
    else:
        card = _card_for_stack_item(host_or_query, item)
        if card is not None:
            ann = getattr(card, "annotations", None)
            if isinstance(ann, Mapping) and "colors" in ann:
                raw_colors = ann.get("colors")
            else:
                rec = _record_for(host_or_query, card)
                if rec is not None:
                    rec_colors = getattr(rec, "colors", None)
                    if rec_colors is not None:
                        raw_colors = rec_colors
                    else:
                        mana_cost = str(getattr(rec, "mana_cost", "") or "")
                        return tuple(
                            c for c in LEGAL_MTG_COLORS if c in _colors_from_mana_cost(mana_cost)
                        )
    if raw_colors is None:
        return ()
    if isinstance(raw_colors, (str, bytes)):
        code = normalize_mtg_color(raw_colors)
        return (code,) if code else ()
    codes: set[str] = set()
    for entry in raw_colors:
        code = normalize_mtg_color(entry)
        if code is not None:
            codes.add(code)
    return tuple(c for c in LEGAL_MTG_COLORS if c in codes)


def get_tablet_chosen_colors(
    host_or_query: Any,
    controller: str,
    source_ref: str,
) -> tuple[str, ...]:
    """Read the two chosen colors recorded for a Tablet of the Guilds."""
    card = _card_by_ref(host_or_query, source_ref) if source_ref else None
    if card is not None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping) and "chosen_colors" in ann:
            raw = ann.get("chosen_colors") or ()
            codes = [normalize_mtg_color(c) for c in raw]
            clean = tuple(c for c in codes if c is not None)
            if len(clean) == 2 and clean[0] != clean[1]:
                return clean
    state = _resolve_state(host_or_query)
    if state is not None and controller:
        players = getattr(state, "players", None)
        pstate = players.get(controller) if isinstance(players, Mapping) else None
        if pstate is not None:
            stats = getattr(pstate, "stats", None)
            if isinstance(stats, Mapping):
                choices = stats.get(TABLET_OF_THE_GUILDS_CHOICE_STATS_KEY)
                if isinstance(choices, Sequence):
                    for rec in reversed(choices):
                        if (
                            isinstance(rec, Mapping)
                            and str(rec.get("source_ref") or "") == source_ref
                        ):
                            raw = rec.get("chosen_colors") or ()
                            codes = [normalize_mtg_color(c) for c in raw]
                            clean = tuple(c for c in codes if c is not None)
                            if len(clean) == 2 and clean[0] != clean[1]:
                                return clean
    return ()


def evaluate_tablet_lifegain(
    chosen_colors: Sequence[str],
    spell_colors: Sequence[str],
) -> tuple[tuple[str, ...], int]:
    """Compute matching colors and life gain for a spell cast under Tablet of the Guilds."""
    chosen_set = {
        c for c in (normalize_mtg_color(x) for x in chosen_colors) if c is not None
    }
    spell_set = {
        c for c in (normalize_mtg_color(x) for x in spell_colors) if c is not None
    }
    matching = tuple(c for c in LEGAL_MTG_COLORS if c in chosen_set and c in spell_set)
    return matching, len(matching)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_essence_backlash(sink: Any, intent: EssenceBacklashIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{ESSENCE_BACKLASH_NAME}: missing GameState")
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        raise SemanticNodeError(f"{ESSENCE_BACKLASH_NAME}: missing players map")
    controller_state = players.get(intent.controller)
    if controller_state is None:
        raise SemanticNodeError(
            f"{ESSENCE_BACKLASH_NAME}: unknown controller {intent.controller!r}"
        )

    countered = False
    uncounterable = bool(intent.uncounterable)
    damage_dealt = 0

    if not intent.target_illegal and intent.target_spell_ref:
        target_item = find_stack_item_by_ref(sink, intent.target_spell_ref)
        if target_item is not None and is_creature_spell(sink, target_item):
            uncounterable = uncounterable or is_spell_uncounterable(sink, target_item)
            target_ctrl = intent.target_controller or str(
                getattr(target_item, "controller", "") or ""
            )
            if not uncounterable:
                # Counter: remove from stack and move underlying card (if any) to owner's graveyard.
                stack = getattr(state, "stack", None)
                if isinstance(stack, list):
                    for idx, entry in enumerate(stack):
                        if entry is target_item:
                            stack.pop(idx)
                            break
                card = _card_for_stack_item(sink, target_item)
                if card is not None:
                    ctx = getattr(target_item, "context", None)
                    is_copy = bool(
                        getattr(target_item, "is_copy", False)
                        or (isinstance(ctx, Mapping) and ctx.get("is_copy"))
                    )
                    if not is_copy:
                        owner_seat = _card_owner(card) or target_ctrl
                        owner_state = players.get(owner_seat)
                        if owner_state is not None:
                            _remove_from_all_zones(state, card)
                            gy = _ensure_zone_list(owner_state, "graveyard")
                            ref = _card_ref(card)
                            if ref and ref not in gy:
                                gy.append(ref)
                            if hasattr(card, "zone"):
                                card.zone = "graveyard"
                countered = True

            raw_dmg = max(0, int(intent.spell_power))
            prevented = max(0, int(intent.prevented_damage))
            damage_dealt = max(0, raw_dmg - prevented)
            if damage_dealt > 0 and target_ctrl in players:
                target_pstate = players[target_ctrl]
                target_pstate.life = int(getattr(target_pstate, "life", 0)) - damage_dealt
        else:
            # Target vanished or stopped being a creature spell before resolution.
            uncounterable = False

    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_spell_ref": intent.target_spell_ref,
        "target_controller": intent.target_controller,
        "spell_power": int(intent.spell_power),
        "damage_dealt": damage_dealt,
        "prevented_damage": max(0, int(intent.prevented_damage)),
        "countered": countered,
        "uncounterable": uncounterable,
        "had_target": bool(intent.had_target),
        "target_illegal": bool(intent.target_illegal),
    }
    _ensure_stats_list(controller_state, ESSENCE_BACKLASH_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        ESSENCE_BACKLASH_EVENT,
        (
            f"{ESSENCE_BACKLASH_NAME}: countered={countered}, "
            f"uncounterable={uncounterable}, damage={damage_dealt}"
        ),
        record,
    )
    return record


def _execute_tablet_choose_colors(
    sink: Any,
    intent: TabletOfTheGuildsChooseColorsIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{TABLET_OF_THE_GUILDS_NAME}: missing GameState")
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        raise SemanticNodeError(f"{TABLET_OF_THE_GUILDS_NAME}: missing players map")
    controller_state = players.get(intent.controller)
    if controller_state is None:
        raise SemanticNodeError(
            f"{TABLET_OF_THE_GUILDS_NAME}: unknown controller {intent.controller!r}"
        )

    chosen = normalize_chosen_color_pair(intent.chosen_colors)
    card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    if card is not None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, dict):
            ann["chosen_colors"] = list(chosen)

    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "chosen_colors": list(chosen),
    }
    _ensure_stats_list(controller_state, TABLET_OF_THE_GUILDS_CHOICE_STATS_KEY).append(
        record
    )
    _log_event(
        sink,
        intent.controller,
        TABLET_OF_THE_GUILDS_CHOOSE_EVENT,
        f"{TABLET_OF_THE_GUILDS_NAME}: chose colors {chosen[0]} and {chosen[1]}",
        record,
    )
    return record


def _execute_tablet_cast_lifegain(
    sink: Any,
    intent: TabletOfTheGuildsCastLifegainIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{TABLET_OF_THE_GUILDS_NAME}: missing GameState")
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        raise SemanticNodeError(f"{TABLET_OF_THE_GUILDS_NAME}: missing players map")
    controller_state = players.get(intent.controller)
    if controller_state is None:
        raise SemanticNodeError(
            f"{TABLET_OF_THE_GUILDS_NAME}: unknown controller {intent.controller!r}"
        )

    triggered = bool(intent.triggered and intent.caster == intent.controller)
    matching: tuple[str, ...] = ()
    life_gained = 0
    if triggered:
        matching, life_gained = evaluate_tablet_lifegain(
            intent.chosen_colors, intent.spell_colors
        )
        if life_gained > 0:
            controller_state.life = int(getattr(controller_state, "life", 0)) + life_gained
        else:
            triggered = False

    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "caster": intent.caster,
        "spell_ref": intent.spell_ref,
        "chosen_colors": list(intent.chosen_colors),
        "spell_colors": list(intent.spell_colors),
        "matching_colors": list(matching),
        "life_gained": life_gained,
        "triggered": triggered,
    }
    _ensure_stats_list(controller_state, TABLET_OF_THE_GUILDS_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        TABLET_OF_THE_GUILDS_CAST_EVENT,
        f"{TABLET_OF_THE_GUILDS_NAME}: triggered={triggered}, life_gained={life_gained}",
        record,
    )
    return record


def execute_creature_counter_power_burn_and_color_pair_lifegain_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    """Dispatch execution of Essence Backlash and Tablet of the Guilds intents."""
    if isinstance(intent, EssenceBacklashIntent):
        return _execute_essence_backlash(sink, intent)
    if isinstance(intent, TabletOfTheGuildsChooseColorsIntent):
        return _execute_tablet_choose_colors(sink, intent)
    if isinstance(intent, TabletOfTheGuildsCastLifegainIntent):
        return _execute_tablet_cast_lifegain(sink, intent)
    raise SemanticNodeError(
        "Unsupported creature_counter_power_burn_and_color_pair_lifegain intent: "
        f"{type(intent).__name__}"
    )


def bind_creature_counter_power_burn_and_color_pair_lifegain_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind resolving StackItem metadata into effect dict for choice handlers."""
    op = str(raw_effect.get("op") or "")
    bound = dict(raw_effect)
    bound.setdefault("controller", str(getattr(item, "controller", "") or ""))
    bound.setdefault("source_ref", str(getattr(item, "ref", "") or ""))
    if op == ESSENCE_BACKLASH_OP:
        targets = getattr(item, "targets", None) or ()
        if targets and not bound.get("target_spell_ref"):
            bound["target_spell_ref"] = str(targets[0])
    elif op == TABLET_OF_THE_GUILDS_CAST_OP:
        if "caster" not in bound:
            bound["caster"] = str(getattr(item, "controller", "") or "")
        if "spell_ref" not in bound:
            bound["spell_ref"] = _stack_item_ref(item)
        if "spell_colors" not in bound:
            bound["spell_colors"] = list(resolve_spell_colors(host, item, raw_effect))
    return bound


__all__ = (
    "CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_INTENT_TYPES",
    "CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_OPS",
    "ESSENCE_BACKLASH_CAPABILITY",
    "ESSENCE_BACKLASH_EVENT",
    "ESSENCE_BACKLASH_HANDLER_ID",
    "ESSENCE_BACKLASH_NAME",
    "ESSENCE_BACKLASH_OP",
    "ESSENCE_BACKLASH_ORACLE_ID",
    "ESSENCE_BACKLASH_STATS_KEY",
    "ESSENCE_BACKLASH_TEMPLATE_ID",
    "LEGAL_MTG_COLORS",
    "TABLET_OF_THE_GUILDS_CAPABILITY",
    "TABLET_OF_THE_GUILDS_CAST_EVENT",
    "TABLET_OF_THE_GUILDS_CAST_HANDLER_ID",
    "TABLET_OF_THE_GUILDS_CAST_OP",
    "TABLET_OF_THE_GUILDS_CAST_TEMPLATE_ID",
    "TABLET_OF_THE_GUILDS_CHOICE_STATS_KEY",
    "TABLET_OF_THE_GUILDS_CHOOSE_EVENT",
    "TABLET_OF_THE_GUILDS_CHOOSE_HANDLER_ID",
    "TABLET_OF_THE_GUILDS_CHOOSE_OP",
    "TABLET_OF_THE_GUILDS_CHOOSE_TEMPLATE_ID",
    "TABLET_OF_THE_GUILDS_NAME",
    "TABLET_OF_THE_GUILDS_ORACLE_ID",
    "TABLET_OF_THE_GUILDS_STATS_KEY",
    "EssenceBacklashIntent",
    "TabletOfTheGuildsCastLifegainIntent",
    "TabletOfTheGuildsChooseColorsIntent",
    "bind_creature_counter_power_burn_and_color_pair_lifegain_effect",
    "evaluate_tablet_lifegain",
    "execute_creature_counter_power_burn_and_color_pair_lifegain_intent",
    "find_stack_item_by_ref",
    "get_tablet_chosen_colors",
    "is_creature_spell",
    "is_spell_uncounterable",
    "legal_creature_spell_targets",
    "normalize_chosen_color_pair",
    "normalize_mtg_color",
    "resolve_creature_spell_power",
    "resolve_spell_colors",
)
