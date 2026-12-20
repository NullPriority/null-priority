"""Typed rules helpers for P2 Batch 1 bundle ``p2-b1-09`` (``p2-w03`` PIP family).

Covers the residual abilities for the 6 exclusive cards in bundle ``p2-b1-09``:
1. Legate Lanius, Caesar's Ace — Decimate ETB (each opponent sacrifices ceil(N/10)
   creatures of their choice) + +1/+1 counter trigger interaction.
2. Moira Brown, Guide Author — ETB creating the colorless Book Equipment token
   ``Wasteland Survival Guide`` (+1/+1 per quest counter among permanents you
   control, equip {1}).
3. Overseer of Vault 76 — Beginning of combat optional removal of exactly three
   quest counters from among permanents you control, reflexive +1/+1 counter and
   vigilance until end of turn to each creature you control; plus First Contact
   simultaneous-entry trigger helper.
4. Strong, the Brutish Thespian — Static radiation replacement (gain life rather
   than lose life from radiation, reusing ``p2_sa_77.resolve_rad_counter_trigger``)
   plus Enrage simultaneous/lethal damage helper.
5. The Master, Transcendent — ``{T}`` reanimate target creature card in a
   graveyard that was milled this turn onto the battlefield under your control as
   a green Mutant with base power and toughness 3/3 (layer-ordered P/T overriding
   CDAs while preserving counters/effects).
6. Vault 101: Birthday Party — Saga chapters II, III optional Aura or Equipment
   entry from hand or graveyard (Aura does not target, obeys enchant restrictions,
   and cannot be chosen if no legal host exists; Equipment may optionally attach
   to a creature you control).

No locked engine, compiler, or capability-registry shard files are modified.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .p2_common import (
    apnap_order,
    card_subtypes,
    card_types,
    is_creature,
    non_empty_str,
    require_nonneg_int,
    state_replay_hash,
)
from .p2_sa_77 import resolve_rad_counter_trigger
from ..rad_counter_model import RADIATION_CAUSE
from ..replacement.model import ReplacementClass, ReplacementEffect, SetField
from ..semantic_runtime.life_replacements import from_radiation

FAMILY_ID = "p2-b1-w03"

RESIDUAL_CARDS: tuple[str, ...] = (
    "Legate Lanius, Caesar's Ace",
    "Moira Brown, Guide Author",
    "Overseer of Vault 76",
    "Strong, the Brutish Thespian",
    "The Master, Transcendent",
    "Vault 101: Birthday Party",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ()

FAMILY_CARDS: tuple[str, ...] = tuple(sorted((*RESIDUAL_CARDS, *ALREADY_EXACT_CARDS)))

CAP_LEGATE_LANIUS = "trigger.etb.each_opponent_sacrifice_tenth_creatures_rounded_up"
CAP_MOIRA_BROWN = "token.creation.wasteland_survival_guide_equipment"
CAP_OVERSEER_VAULT_76 = "trigger.beginning_of_combat.remove_three_quest_counters_reflexive_team_buff"
CAP_STRONG_RADIATION = "replacement.life.radiation_loss_to_gain"
CAP_THE_MASTER = "activation.tap.reanimate_milled_creature_green_mutant_3_3"
CAP_VAULT_101 = "saga.chapter.optional_put_aura_or_equipment_from_hand_or_graveyard"

WASTELAND_SURVIVAL_GUIDE_NAME = "Wasteland Survival Guide"
WASTELAND_SURVIVAL_GUIDE_TYPE_LINE = "Token Artifact — Book Equipment"
WASTELAND_SURVIVAL_GUIDE_TEXT = (
    "Equipped creature gets +1/+1 for each quest counter among permanents you control."
)
WASTELAND_SURVIVAL_GUIDE_EQUIP_COST = "{1}"


def _require_int(value: Any, label: str) -> int:
    if type(value) is not int:
        raise ValueError(f"{label} must be an int")
    return value


def _require_bool(value: Any, label: str) -> bool:
    if type(value) is not bool:
        raise ValueError(f"{label} must be a bool")
    return value


# ---------------------------------------------------------------------------
# 1. Legate Lanius, Caesar's Ace ({2}{B}{R})
# ---------------------------------------------------------------------------


def decimate_sacrifice_count(creature_count: int) -> int:
    """Return how many creatures an opponent sacrifices under Decimate (CR 107.1a).

    Per Scryfall ruling (2024-03-08): 0 -> 0, 1..10 -> 1, 11..20 -> 2, etc.
    """
    n = require_nonneg_int(creature_count, "creature_count")
    if n == 0:
        return 0
    return (n + 9) // 10


@dataclass(frozen=True, slots=True)
class LegateLaniusDecimateResult:
    required_by_opponent: dict[str, int]
    sacrificed_by_opponent: dict[str, tuple[str, ...]]
    total_sacrificed: int
    counters_gained_by_lanius: int
    remaining_creature_ids: tuple[str, ...]
    order: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "required_by_opponent": dict(self.required_by_opponent),
            "sacrificed_by_opponent": {k: list(v) for k, v in self.sacrificed_by_opponent.items()},
            "total_sacrificed": self.total_sacrificed,
            "counters_gained_by_lanius": self.counters_gained_by_lanius,
            "remaining_creature_ids": list(self.remaining_creature_ids),
            "order": list(self.order),
        }


def resolve_legate_lanius_decimate(
    creatures: Sequence[Mapping[str, Any]],
    *,
    seats: Sequence[str],
    active_seat: str,
    controller: str,
    choices_by_opponent: Mapping[str, Sequence[str]],
    lanius_on_battlefield: bool = True,
) -> LegateLaniusDecimateResult:
    """Resolve Legate Lanius's Decimate ETB trigger across all opponents.

    Choices are collected in APNAP order starting with ``active_seat`` (CR 101.4),
    each opponent must choose exactly ``ceil(N / 10)`` distinct creatures they
    control, and all chosen creatures are sacrificed simultaneously. If Legate
    Lanius is still on the battlefield, its second ability triggers once for
    each creature sacrificed by an opponent.
    """
    non_empty_str(controller, "controller")
    _require_bool(lanius_on_battlefield, "lanius_on_battlefield")
    turn_order = apnap_order(seats, active_seat)
    if controller not in turn_order:
        raise ValueError(f"controller {controller!r} is not in seats")

    controlled_creatures: dict[str, list[str]] = {seat: [] for seat in turn_order}
    all_creature_ids: list[str] = []
    seen_ids: set[str] = set()
    for obj in creatures:
        oid = non_empty_str(obj.get("id"), "creature.id")
        if oid in seen_ids:
            raise ValueError(f"duplicate creature id: {oid!r}")
        seen_ids.add(oid)
        owner_ctrl = non_empty_str(obj.get("controller"), "creature.controller")
        if owner_ctrl not in controlled_creatures:
            raise ValueError(f"unknown controller {owner_ctrl!r} for creature {oid!r}")
        if is_creature(obj):
            controlled_creatures[owner_ctrl].append(oid)
            all_creature_ids.append(oid)

    opponents = tuple(seat for seat in turn_order if seat != controller)
    required_by_opponent: dict[str, int] = {}
    sacrificed_by_opponent: dict[str, tuple[str, ...]] = {}
    sacrificed_set: set[str] = set()

    for opp in opponents:
        pool = controlled_creatures[opp]
        pool_set = set(pool)
        req = decimate_sacrifice_count(len(pool))
        required_by_opponent[opp] = req
        raw_choice = tuple(choices_by_opponent.get(opp, ()))
        if len(raw_choice) != req:
            raise ValueError(
                f"opponent {opp!r} must choose exactly {req} creature(s) to sacrifice, got {len(raw_choice)}"
            )
        chosen_seen: set[str] = set()
        for cid in raw_choice:
            non_empty_str(cid, f"choices_by_opponent[{opp!r}]")
            if cid in chosen_seen:
                raise ValueError(f"opponent {opp!r} chose duplicate creature {cid!r}")
            if cid not in pool_set:
                raise ValueError(
                    f"opponent {opp!r} cannot sacrifice {cid!r}: not a creature they control"
                )
            chosen_seen.add(cid)
        sacrificed_by_opponent[opp] = raw_choice
        sacrificed_set.update(raw_choice)

    total_sacrificed = len(sacrificed_set)
    counters = total_sacrificed if lanius_on_battlefield else 0
    remaining = tuple(cid for cid in all_creature_ids if cid not in sacrificed_set)
    return LegateLaniusDecimateResult(
        required_by_opponent=required_by_opponent,
        sacrificed_by_opponent=sacrificed_by_opponent,
        total_sacrificed=total_sacrificed,
        counters_gained_by_lanius=counters,
        remaining_creature_ids=remaining,
        order=opponents,
    )


# ---------------------------------------------------------------------------
# 2. Moira Brown, Guide Author ({1}{R}{W})
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WastelandSurvivalGuideToken:
    token_id: str
    name: str
    controller: str
    owner: str
    colors: tuple[str, ...]
    type_line: str
    rules_text: str
    equip_cost: str
    is_token: bool
    attached_to: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "token_id": self.token_id,
            "name": self.name,
            "controller": self.controller,
            "owner": self.owner,
            "colors": list(self.colors),
            "type_line": self.type_line,
            "rules_text": self.rules_text,
            "equip_cost": self.equip_cost,
            "is_token": self.is_token,
            "attached_to": self.attached_to,
        }


def create_wasteland_survival_guide_token(
    *,
    token_id: str,
    controller: str,
) -> WastelandSurvivalGuideToken:
    """Create the colorless Book Equipment token from Moira Brown's ETB (CR 111.1, 301.5)."""
    non_empty_str(token_id, "token_id")
    non_empty_str(controller, "controller")
    return WastelandSurvivalGuideToken(
        token_id=token_id,
        name=WASTELAND_SURVIVAL_GUIDE_NAME,
        controller=controller,
        owner=controller,
        colors=(),
        type_line=WASTELAND_SURVIVAL_GUIDE_TYPE_LINE,
        rules_text=WASTELAND_SURVIVAL_GUIDE_TEXT,
        equip_cost=WASTELAND_SURVIVAL_GUIDE_EQUIP_COST,
        is_token=True,
        attached_to=None,
    )


def wasteland_survival_guide_bonus(
    permanents: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> tuple[int, int]:
    """Compute the +X/+X bonus granted by Wasteland Survival Guide (CR 613.4c).

    Counts all quest counters among permanents controlled by ``controller``
    (including lands, the Equipment itself if it has quest counters, and other
    permanents), ignoring opponents' permanents and non-quest counters.
    """
    non_empty_str(controller, "controller")
    total_quest = 0
    for perm in permanents:
        if perm.get("controller") != controller:
            continue
        counters = perm.get("counters") or {}
        if not isinstance(counters, Mapping):
            raise ValueError("permanent.counters must be a mapping")
        quest = counters.get("quest", 0)
        total_quest += require_nonneg_int(quest, "counters['quest']")
    return total_quest, total_quest


def moira_brown_attack_valid_target(target: Mapping[str, Any], *, controller: str) -> bool:
    """Validate Moira Brown's second ability target: nonland permanent you control."""
    non_empty_str(controller, "controller")
    if target.get("controller") != controller:
        return False
    if target.get("zone", "battlefield") != "battlefield":
        return False
    return "land" not in card_types(target)


# ---------------------------------------------------------------------------
# 3. Overseer of Vault 76 ({2}{W})
# ---------------------------------------------------------------------------


def overseer_first_contact_trigger_count(
    entering_permanents: Sequence[Mapping[str, Any]],
    *,
    overseer_id: str,
    controller: str,
) -> int:
    """Count First Contact triggers for a simultaneous entry batch (CR 603.6a).

    Per Scryfall ruling (2024-03-08): if Overseer of Vault 76 and one or more
    other creatures you control with power 3 or less enter at the same time,
    First Contact triggers for each of them.
    """
    non_empty_str(overseer_id, "overseer_id")
    non_empty_str(controller, "controller")
    triggers = 0
    for obj in entering_permanents:
        if obj.get("controller") != controller:
            continue
        oid = non_empty_str(obj.get("id"), "entering.id")
        if oid == overseer_id:
            triggers += 1
            continue
        if not is_creature(obj):
            continue
        power = _require_int(obj.get("power"), f"power of {oid!r}")
        if power <= 3:
            triggers += 1
    return triggers


@dataclass(frozen=True, slots=True)
class OverseerCombatResult:
    paid: bool
    quest_counters_removed: dict[str, int]
    buffed_creature_ids: tuple[str, ...]
    vigilance_granted_ids: tuple[str, ...]
    reflexive_triggered: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "paid": self.paid,
            "quest_counters_removed": dict(self.quest_counters_removed),
            "buffed_creature_ids": list(self.buffed_creature_ids),
            "vigilance_granted_ids": list(self.vigilance_granted_ids),
            "reflexive_triggered": self.reflexive_triggered,
        }


def resolve_overseer_beginning_of_combat(
    permanents: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    is_controllers_turn: bool,
    removals: Mapping[str, int] | None = None,
) -> OverseerCombatResult:
    """Resolve Overseer of Vault 76's beginning-of-combat ability (CR 603.12).

    Per Scryfall ruling (2024-03-08): you may choose to remove **exactly three**
    quest counters from among permanents you control. You cannot remove more to
    multiply the effect. Removing fewer than 3 (or declining) does not trigger
    the reflexive +1/+1 counter and vigilance-until-end-of-turn ability.
    """
    non_empty_str(controller, "controller")
    _require_bool(is_controllers_turn, "is_controllers_turn")
    if not is_controllers_turn:
        raise ValueError("Overseer of Vault 76 triggers only at the beginning of combat on your turn")

    by_id: dict[str, Mapping[str, Any]] = {}
    for perm in permanents:
        pid = non_empty_str(perm.get("id"), "permanent.id")
        if pid in by_id:
            raise ValueError(f"duplicate permanent id: {pid!r}")
        by_id[pid] = perm

    if not removals:
        return OverseerCombatResult(
            paid=False,
            quest_counters_removed={},
            buffed_creature_ids=(),
            vigilance_granted_ids=(),
            reflexive_triggered=False,
        )

    cleaned: dict[str, int] = {}
    total_removed = 0
    for pid, amount in removals.items():
        non_empty_str(pid, "removal permanent id")
        qty = require_nonneg_int(amount, f"removals[{pid!r}]")
        if qty == 0:
            continue
        perm = by_id.get(pid)
        if perm is None:
            raise ValueError(f"permanent {pid!r} not found on battlefield")
        if perm.get("controller") != controller:
            raise ValueError(f"cannot remove quest counters from opponent's permanent {pid!r}")
        available = require_nonneg_int((perm.get("counters") or {}).get("quest", 0), "counters['quest']")
        if qty > available:
            raise ValueError(
                f"permanent {pid!r} only has {available} quest counter(s), cannot remove {qty}"
            )
        cleaned[pid] = qty
        total_removed += qty

    if total_removed != 3:
        raise ValueError(
            f"Overseer of Vault 76 requires removing exactly 3 quest counters (not {total_removed})"
        )

    buffed = tuple(
        pid
        for pid, perm in by_id.items()
        if perm.get("controller") == controller and is_creature(perm)
    )
    return OverseerCombatResult(
        paid=True,
        quest_counters_removed=cleaned,
        buffed_creature_ids=buffed,
        vigilance_granted_ids=buffed,
        reflexive_triggered=True,
    )


# ---------------------------------------------------------------------------
# 4. Strong, the Brutish Thespian ({4}{G}{G})
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StrongEnrageResult:
    triggers: int
    rad_counters_gained: int
    plus_one_counters_placed: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "triggers": self.triggers,
            "rad_counters_gained": self.rad_counters_gained,
            "plus_one_counters_placed": self.plus_one_counters_placed,
        }


def resolve_strong_enrage_damage(
    damage_amounts_from_sources: Sequence[int],
    *,
    strong_still_on_battlefield: bool = True,
) -> StrongEnrageResult:
    """Resolve Strong's Enrage trigger for one simultaneous damage event.

    Per Scryfall rulings (2024-03-08):
    - Multiple sources dealing damage simultaneously trigger Enrage only once.
    - If Strong leaves the battlefield before resolution (e.g., lethal damage),
      you still get 3 rad counters, and 0 +1/+1 counters are placed on Strong.
    """
    _require_bool(strong_still_on_battlefield, "strong_still_on_battlefield")
    total_damage = 0
    for dmg in damage_amounts_from_sources:
        total_damage += require_nonneg_int(dmg, "damage amount")
    if total_damage == 0:
        return StrongEnrageResult(triggers=0, rad_counters_gained=0, plus_one_counters_placed=0)
    return StrongEnrageResult(
        triggers=1,
        rad_counters_gained=3,
        plus_one_counters_placed=3 if strong_still_on_battlefield else 0,
    )


def _normalize_lib_for_rad(library_top_to_bottom: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for card in library_top_to_bottom:
        raw_types = tuple(card.get("types") or ())
        if not raw_types and card.get("is_land") is True:
            raw_types = ("land",)
        elif not raw_types and isinstance(card.get("type_line"), str):
            raw_types = tuple(card_types(card))
        normalized.append({**card, "types": raw_types})
    return normalized


def build_strong_radiation_replacement_effect(
    *,
    source_ref: str,
    source_controller: str,
    component_id: str = "radiation-loss-to-gain",
) -> ReplacementEffect:
    """Build Strong's radiation life-loss-to-gain replacement via ``from_radiation``."""
    non_empty_str(source_ref, "source_ref")
    non_empty_str(source_controller, "source_controller")
    base = ReplacementEffect(
        effect_id=f"p2-b1-w03.strong:{source_ref}:{component_id}",
        source_id=source_ref,
        event_kind="life.change",
        replacement_class=ReplacementClass.OTHER,
        conditions={
            "direction": {"eq": "loss"},
            "affected_player": {"eq": source_controller},
            "amount": {"not_in": [0]},
        },
        operations=(SetField(field="direction", value="gain"),),
        label=f"{source_ref}: gain life rather than lose life from radiation",
    )
    return from_radiation(base)


def resolve_radiation_trigger_with_strong(
    library_top_to_bottom: Sequence[Mapping[str, Any]],
    *,
    rad_counters: int,
    strong_active: bool,
    starting_life: int,
) -> dict[str, Any]:
    """Resolve the inherent rad counter trigger with optional Strong replacement (CR 614.1, 725.1).

    Reuses ``p2_sa_77.resolve_rad_counter_trigger`` for the milling and rad-counter
    removal math. Per Scryfall ruling (2024-03-08): when ``strong_active`` is True,
    the player still mills cards equal to rad counters and removes 1 rad counter
    per nonland card milled, but gains 1 life per nonland card milled instead of
    losing 1 life.
    """
    _require_bool(strong_active, "strong_active")
    life_start = _require_int(starting_life, "starting_life")
    normalized_lib = _normalize_lib_for_rad(library_top_to_bottom)
    base = resolve_rad_counter_trigger(
        rad_counters=rad_counters,
        library_top_to_bottom=normalized_lib,
    )
    milled_count = base["milled_count"]
    nonland_milled = base["nonland_milled"]
    life_delta = nonland_milled if strong_active else -nonland_milled
    return {
        "milled_cards": tuple(library_top_to_bottom[:milled_count]),
        "milled_count": milled_count,
        "nonland_milled": nonland_milled,
        "rad_counters_removed": base["rad_counters_removed"],
        "rad_counters_remaining": base["rad_counters_remaining"],
        "life_delta": life_delta,
        "ending_life": life_start + life_delta,
        "replaced_by_strong": strong_active and nonland_milled > 0,
        "nonland_mill_trigger_count": 1 if base["triggers_nonland_mill_once"] else 0,
        "remaining_library": tuple(library_top_to_bottom[milled_count:]),
    }


def apply_strong_life_change_replacement(
    *,
    cause: str,
    direction: str,
    amount: int,
    strong_active: bool,
) -> tuple[str, int]:
    """Replace only radiation-caused life loss with life gain when Strong is active."""
    _require_bool(strong_active, "strong_active")
    qty = require_nonneg_int(amount, "amount")
    if strong_active and cause == RADIATION_CAUSE and direction == "loss" and qty > 0:
        return "gain", qty
    return direction, qty


# ---------------------------------------------------------------------------
# 5. The Master, Transcendent ({1}{B}{G}{U})
# ---------------------------------------------------------------------------


def is_legal_master_transcendent_target(card: Mapping[str, Any]) -> bool:
    """Validate The Master, Transcendent's target: creature card in a graveyard milled this turn.

    Per Scryfall ruling (2024-03-08): cards put into a graveyard from a library
    without the word "mill" are NOT legal targets.
    """
    if card.get("zone") != "graveyard":
        return False
    if not is_creature(card):
        return False
    return bool(card.get("milled_this_turn") is True)


@dataclass(frozen=True, slots=True)
class MasterTranscendentResult:
    card_id: str
    controller: str
    zone: str
    colors: tuple[str, ...]
    card_types: tuple[str, ...]
    creature_subtypes: tuple[str, ...]
    base_power: int
    base_toughness: int
    effective_power: int
    effective_toughness: int
    cda_overridden: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "card_id": self.card_id,
            "controller": self.controller,
            "zone": self.zone,
            "colors": list(self.colors),
            "card_types": list(self.card_types),
            "creature_subtypes": list(self.creature_subtypes),
            "base_power": self.base_power,
            "base_toughness": self.base_toughness,
            "effective_power": self.effective_power,
            "effective_toughness": self.effective_toughness,
            "cda_overridden": self.cda_overridden,
        }


def resolve_the_master_transcendent_activate(
    card: Mapping[str, Any],
    *,
    controller: str,
    plus_one_counters: int = 0,
    minus_one_counters: int = 0,
    temp_power_mod: int = 0,
    temp_toughness_mod: int = 0,
) -> MasterTranscendentResult:
    """Resolve The Master, Transcendent's ``{T}`` activated ability (CR 613.1d/e, 613.4b/c).

    Per Scryfall rulings (2024-03-08):
    - Card must be a creature card in a graveyard that was milled this turn.
    - Enters under ``controller``'s control as a green Mutant (loses other colors
      and creature types; preserves non-creature card types such as Artifact).
    - Base power and toughness become 3/3 (layer 7b), overriding any P/T CDAs
      (layer 7a, e.g., Robobrain War Mind).
    - Counters and P/T-modifying effects (layer 7c/7d) still apply on top of 3/3.
    """
    non_empty_str(controller, "controller")
    require_nonneg_int(plus_one_counters, "plus_one_counters")
    require_nonneg_int(minus_one_counters, "minus_one_counters")
    _require_int(temp_power_mod, "temp_power_mod")
    _require_int(temp_toughness_mod, "temp_toughness_mod")

    cid = non_empty_str(card.get("id"), "card.id")
    if not is_legal_master_transcendent_target(card):
        raise ValueError(
            f"card {cid!r} is not a legal target for The Master, Transcendent "
            "(must be a creature card in a graveyard that was milled this turn)"
        )

    types_sorted = tuple(sorted(card_types(card)))
    counter_delta = plus_one_counters - minus_one_counters
    eff_power = 3 + counter_delta + temp_power_mod
    eff_toughness = 3 + counter_delta + temp_toughness_mod
    return MasterTranscendentResult(
        card_id=cid,
        controller=controller,
        zone="battlefield",
        colors=("G",),
        card_types=types_sorted,
        creature_subtypes=("mutant",),
        base_power=3,
        base_toughness=3,
        effective_power=eff_power,
        effective_toughness=eff_toughness,
        cda_overridden=bool(card.get("has_pt_cda", False)),
    )


# ---------------------------------------------------------------------------
# 6. Vault 101: Birthday Party ({3}{W})
# ---------------------------------------------------------------------------


def _is_aura_or_equipment(card: Mapping[str, Any]) -> tuple[bool, bool]:
    subtypes = card_subtypes(card)
    types = card_types(card)
    is_aura = "enchantment" in types and "aura" in subtypes
    is_equipment = "artifact" in types and "equipment" in subtypes
    return is_aura, is_equipment


_COLOR_ALIASES: dict[str, str] = {
    "w": "white",
    "white": "white",
    "u": "blue",
    "blue": "blue",
    "b": "black",
    "black": "black",
    "r": "red",
    "red": "red",
    "g": "green",
    "green": "green",
}


def _normalize_color_tokens(values: Iterable[Any] | None) -> set[str]:
    result: set[str] = set()
    for raw in values or ():
        token = str(raw).strip().casefold()
        result.add(_COLOR_ALIASES.get(token, token))
    return result


def can_aura_legally_attach(aura: Mapping[str, Any], host: Mapping[str, Any]) -> bool:
    """Check whether ``aura`` can legally enchant ``host`` (ignoring hexproof/shroud).

    Per Scryfall ruling (2024-03-08): entering via Vault 101 does NOT target, so
    hexproof/shroud do NOT prevent attaching to an opponent's permanent. Only the
    Aura's enchant restriction (and protection) applies.
    """
    if host.get("zone", "battlefield") != "battlefield":
        return False
    enchant_type = str(aura.get("enchant_type") or "permanent").strip().casefold()
    host_types = card_types(host)
    if enchant_type != "permanent" and enchant_type not in host_types:
        return False
    host_controller_req = aura.get("enchant_controller")
    if host_controller_req == "you" and host.get("controller") != aura.get("controller"):
        return False
    if host_controller_req == "opponent" and host.get("controller") == aura.get("controller"):
        return False
    protected_from = _normalize_color_tokens(host.get("protection_from"))
    aura_colors = _normalize_color_tokens(aura.get("colors"))
    if "enchantment" in protected_from or "aura" in protected_from or (aura_colors & protected_from):
        return False
    return True


@dataclass(frozen=True, slots=True)
class Vault101ChapterResult:
    chapter: int
    put_onto_battlefield: bool
    card_id: str | None
    from_zone: str | None
    attached_to: str | None
    targeted: bool
    card_kind: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "chapter": self.chapter,
            "put_onto_battlefield": self.put_onto_battlefield,
            "card_id": self.card_id,
            "from_zone": self.from_zone,
            "attached_to": self.attached_to,
            "targeted": self.targeted,
            "card_kind": self.card_kind,
        }


def resolve_vault_101_chapter_2_or_3(
    *,
    chapter: int,
    controller: str,
    chosen_card: Mapping[str, Any] | None,
    battlefield: Sequence[Mapping[str, Any]],
    attach_to_id: str | None = None,
) -> Vault101ChapterResult:
    """Resolve chapter II or III of Vault 101: Birthday Party (CR 303.4f, 701.3a, 714.3b).

    Per Scryfall ruling (2024-03-08):
    - Optional: passing ``chosen_card=None`` declines to put anything onto the battlefield.
    - ``chosen_card`` must be an Aura or Equipment card in ``controller``'s hand or graveyard.
    - An Aura does NOT target (can attach to hexproof/shroud permanents), must satisfy
      its enchant restriction, and CANNOT be chosen if no legal host exists.
    - An Equipment may optionally be attached to a creature controlled by ``controller``.
    """
    if chapter not in (2, 3):
        raise ValueError(f"Vault 101 chapter handler only supports chapters 2 and 3, got {chapter}")
    non_empty_str(controller, "controller")

    if chosen_card is None:
        return Vault101ChapterResult(
            chapter=chapter,
            put_onto_battlefield=False,
            card_id=None,
            from_zone=None,
            attached_to=None,
            targeted=False,
            card_kind=None,
        )

    cid = non_empty_str(chosen_card.get("id"), "chosen_card.id")
    zone = chosen_card.get("zone")
    if zone not in ("hand", "graveyard"):
        raise ValueError(f"card {cid!r} must come from hand or graveyard, got {zone!r}")
    if chosen_card.get("owner") != controller:
        raise ValueError(f"card {cid!r} must be in your hand or graveyard")

    is_aura, is_equipment = _is_aura_or_equipment(chosen_card)
    if not is_aura and not is_equipment:
        raise ValueError(f"card {cid!r} must be an Aura or Equipment card")

    by_id = {non_empty_str(perm.get("id"), "perm.id"): perm for perm in battlefield}
    aura_with_ctrl = {**chosen_card, "controller": controller}

    if is_aura:
        legal_hosts = [pid for pid, perm in by_id.items() if can_aura_legally_attach(aura_with_ctrl, perm)]
        if not legal_hosts:
            raise ValueError(
                f"Aura {cid!r} cannot legally be attached to anything on the battlefield; "
                "you cannot choose to put it onto the battlefield"
            )
        if attach_to_id is None or attach_to_id not in legal_hosts:
            raise ValueError(
                f"Aura {cid!r} must be attached to a legal permanent on entry (got {attach_to_id!r})"
            )
        return Vault101ChapterResult(
            chapter=chapter,
            put_onto_battlefield=True,
            card_id=cid,
            from_zone=zone,
            attached_to=attach_to_id,
            targeted=False,
            card_kind="aura",
        )

    # Equipment: optional attach to a creature you control.
    attached_to: str | None = None
    if attach_to_id is not None:
        host = by_id.get(attach_to_id)
        if host is None:
            raise ValueError(f"cannot attach Equipment {cid!r} to missing permanent {attach_to_id!r}")
        if host.get("controller") != controller or not is_creature(host):
            raise ValueError(
                f"Equipment {cid!r} may only be attached to a creature you control (got {attach_to_id!r})"
            )
        attached_to = attach_to_id
    return Vault101ChapterResult(
        chapter=chapter,
        put_onto_battlefield=True,
        card_id=cid,
        from_zone=zone,
        attached_to=attached_to,
        targeted=False,
        card_kind="equipment",
    )


def build_bundle_replay_digest(results: Mapping[str, Any]) -> str:
    """Return a deterministic SHA-256 replay hash over bundle results."""
    return state_replay_hash(results)


__all__: list[str] = [
    "ALREADY_EXACT_CARDS",
    "CAP_LEGATE_LANIUS",
    "CAP_MOIRA_BROWN",
    "CAP_OVERSEER_VAULT_76",
    "CAP_STRONG_RADIATION",
    "CAP_THE_MASTER",
    "CAP_VAULT_101",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "LegateLaniusDecimateResult",
    "MasterTranscendentResult",
    "OverseerCombatResult",
    "RESIDUAL_CARDS",
    "StrongEnrageResult",
    "Vault101ChapterResult",
    "WASTELAND_SURVIVAL_GUIDE_EQUIP_COST",
    "WASTELAND_SURVIVAL_GUIDE_NAME",
    "WASTELAND_SURVIVAL_GUIDE_TEXT",
    "WASTELAND_SURVIVAL_GUIDE_TYPE_LINE",
    "WastelandSurvivalGuideToken",
    "apply_strong_life_change_replacement",
    "build_bundle_replay_digest",
    "build_strong_radiation_replacement_effect",
    "can_aura_legally_attach",
    "create_wasteland_survival_guide_token",
    "decimate_sacrifice_count",
    "is_legal_master_transcendent_target",
    "moira_brown_attack_valid_target",
    "overseer_first_contact_trigger_count",
    "resolve_legate_lanius_decimate",
    "resolve_overseer_beginning_of_combat",
    "resolve_radiation_trigger_with_strong",
    "resolve_strong_enrage_damage",
    "resolve_the_master_transcendent_activate",
    "resolve_vault_101_chapter_2_or_3",
    "wasteland_survival_guide_bonus",
]
