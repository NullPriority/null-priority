"""Shared-mechanic implementations for the P2 token-producer & cost-modifier family.

Covers:
  - Cobra Trap (conditional alternative cost + 4x 1/1 green Snake tokens)
  - Kitt Kanto, Mayhem Diva (ETB 1/1 GW Citizen token + combat tap-2 reflexive goad/+2/+2/trample)
  - Rukarumel, Biologist (as-enters creature type choice + Layer 4 type addition + {3},{T} 1/1 Sliver token)
  - Alistair, the Brigadier (historic cast 1/1 W Soldier token + attack optional {8} historic anthem)
  - Emet-Selch of the Third Seat (graveyard cast {2} reduction + once/turn opponent life-loss flashback w/ exile)
  - Advanced Reconstruction (Class L1 mill/random-exile play, L2 batched GY-leave 2 dmg, L3 non-hand {2} reduction)
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Mapping, Sequence

from ..util import mana_cost_to_vector, normalize_card_name

FAMILY_ID = "p2-tok-costmod"
COLOR_ORDER = ("W", "U", "B", "R", "G")
NON_CREATURE_SUBTYPES_DENYLIST = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
        "tribal",
        "aura",
        "background",
        "clue",
        "equipment",
        "food",
        "jace",
        "saga",
        "treasure",
        "vehicle",
    }
)


# ---------------------------------------------------------------------------
# Shared Primitive 1: Fixed Token Producers (CR 111.1, 111.6)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FixedTokenSpec:
    """Declarative specification for a fixed-characteristic token batch."""

    name: str
    quantity: int
    colors: tuple[str, ...]
    types: tuple[str, ...]
    subtypes: tuple[str, ...]
    power: int
    toughness: int
    supertypes: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.quantity) is not int or self.quantity <= 0:
            raise ValueError("FixedTokenSpec quantity must be a positive integer")
        if any(c not in COLOR_ORDER for c in self.colors):
            raise ValueError(f"Invalid color in FixedTokenSpec: {self.colors!r}")
        if not self.types:
            raise ValueError("FixedTokenSpec requires at least one card type")
        if type(self.power) is not int or type(self.toughness) is not int:
            raise ValueError("FixedTokenSpec power/toughness must be integers")


def token_creation_effect(
    spec: FixedTokenSpec,
    *,
    controller: str = "$controller",
) -> dict[str, Any]:
    """Build a canonical `create_token` effect dictionary matching repo shape."""
    characteristics: dict[str, Any] = {
        "name": spec.name,
        "colors": list(spec.colors),
        "supertypes": list(spec.supertypes),
        "types": list(spec.types),
        "subtypes": list(spec.subtypes),
        "power": spec.power,
        "toughness": spec.toughness,
        "keywords": list(spec.keywords),
    }
    return {
        "op": "create_token",
        "controller": controller,
        "quantity": spec.quantity,
        "characteristics": characteristics,
    }


def instantiate_fixed_tokens(
    spec: FixedTokenSpec,
    *,
    controller: str,
    owner: str | None = None,
    id_prefix: str = "tok",
    start_index: int = 1,
) -> tuple[dict[str, Any], ...]:
    """Create concrete immutable-shaped token records for deterministic resolution."""
    resolved_owner = controller if owner is None else owner
    created: list[dict[str, Any]] = []
    for offset in range(spec.quantity):
        created.append(
            {
                "object_id": f"{id_prefix}-{start_index + offset}",
                "name": spec.name,
                "is_token": True,
                "controller": controller,
                "owner": resolved_owner,
                "zone": "battlefield",
                "colors": tuple(spec.colors),
                "supertypes": tuple(spec.supertypes),
                "types": tuple(spec.types),
                "subtypes": tuple(spec.subtypes),
                "power": spec.power,
                "toughness": spec.toughness,
                "keywords": tuple(spec.keywords),
            }
        )
    return tuple(created)


COBRA_TRAP_TOKEN_SPEC = FixedTokenSpec(
    name="Snake",
    quantity=4,
    colors=("G",),
    types=("creature",),
    subtypes=("Snake",),
    power=1,
    toughness=1,
)

KITT_KANTO_TOKEN_SPEC = FixedTokenSpec(
    name="Citizen",
    quantity=1,
    colors=("G", "W"),
    types=("creature",),
    subtypes=("Citizen",),
    power=1,
    toughness=1,
)

RUKARUMEL_TOKEN_SPEC = FixedTokenSpec(
    name="Sliver",
    quantity=1,
    colors=(),
    types=("creature",),
    subtypes=("Sliver",),
    power=1,
    toughness=1,
)

ALISTAIR_TOKEN_SPEC = FixedTokenSpec(
    name="Soldier",
    quantity=1,
    colors=("W",),
    types=("creature",),
    subtypes=("Soldier",),
    power=1,
    toughness=1,
)


# ---------------------------------------------------------------------------
# Shared Primitive 2: Cost Modifiers & Total Cost Calculation (CR 601.2f, 118.7a, 118.9)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GenericCostReductionSpec:
    """Zone-scoped generic-mana cost reduction for spells cast by a player."""

    source_card: str
    amount: int
    allowed_zones: tuple[str, ...] | None = None
    excluded_zones: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.amount) is not int or self.amount <= 0:
            raise ValueError("GenericCostReductionSpec amount must be a positive integer")
        if self.allowed_zones is not None and self.excluded_zones:
            raise ValueError("Specify allowed_zones or excluded_zones, not both")

    def applies_to_zone(self, origin_zone: str) -> bool:
        zone = origin_zone.casefold()
        if self.allowed_zones is not None:
            return zone in {z.casefold() for z in self.allowed_zones}
        return zone not in {z.casefold() for z in self.excluded_zones}


EMET_SELCH_COST_REDUCTION = GenericCostReductionSpec(
    source_card="Emet-Selch of the Third Seat",
    amount=2,
    allowed_zones=("graveyard",),
)

ADVANCED_RECONSTRUCTION_L3_COST_REDUCTION = GenericCostReductionSpec(
    source_card="Advanced Reconstruction",
    amount=2,
    excluded_zones=("hand",),
)


def mana_value_of(mana_cost: str) -> int:
    """Compute mana value (CR 202.3) from an ordinary printed mana cost."""
    vec, complex_symbols = mana_cost_to_vector(mana_cost)
    if complex_symbols:
        raise ValueError(f"Unsupported complex mana symbols in {mana_cost!r}: {complex_symbols!r}")
    return sum(vec.values())


def apply_generic_cost_reduction(
    requirements: Mapping[str, int],
    reductions: Iterable[int],
) -> dict[str, int]:
    """Apply generic mana reductions clamped at zero without touching colored mana."""
    updated = dict(requirements)
    total_reduction = sum(r for r in reductions if type(r) is int and r > 0)
    updated["GENERIC"] = max(0, updated.get("GENERIC", 0) - total_reduction)
    return updated


def compute_total_spell_cost(
    printed_mana_cost: str,
    *,
    alternative_mana_cost: str | None = None,
    generic_increases: Iterable[int] = (),
    reduction_specs: Iterable[GenericCostReductionSpec] = (),
    extra_generic_reductions: Iterable[int] = (),
    origin_zone: str = "hand",
    caster_is_controller: bool = True,
) -> dict[str, Any]:
    """Determine total payable cost per CR 601.2f (base/alt -> increases -> reductions).

    Printed mana value is always derived strictly from `printed_mana_cost` (CR 202.3 / 118.9c).
    """
    printed_mv = mana_value_of(printed_mana_cost)
    chosen_cost = printed_mana_cost if alternative_mana_cost is None else alternative_mana_cost
    base_vec, complex_symbols = mana_cost_to_vector(chosen_cost)
    if complex_symbols:
        raise ValueError(f"Unsupported complex mana symbols in {chosen_cost!r}: {complex_symbols!r}")

    after_increases = dict(base_vec)
    after_increases["GENERIC"] = after_increases.get("GENERIC", 0) + sum(
        inc for inc in generic_increases if type(inc) is int and inc > 0
    )

    active_reductions: list[int] = []
    if caster_is_controller:
        for spec in reduction_specs:
            if spec.applies_to_zone(origin_zone):
                active_reductions.append(spec.amount)
    active_reductions.extend(r for r in extra_generic_reductions if type(r) is int and r > 0)

    total_vec = apply_generic_cost_reduction(after_increases, active_reductions)
    return {
        "printed_mana_cost": printed_mana_cost,
        "mana_value": printed_mv,
        "chosen_cost": chosen_cost,
        "used_alternative_cost": alternative_mana_cost is not None,
        "total_cost": total_vec,
        "total_generic_reduction": sum(active_reductions),
    }


# ---------------------------------------------------------------------------
# Card 1: Cobra Trap (CR 118.9, 601.2b, 601.2f, 111.1)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DestructionEvent:
    """Record of a permanent destruction attempt/event used for Trap conditions."""

    controller: str
    was_noncreature_permanent: bool
    cause_verb: str  # "destroy", "exile", "sacrifice", "sba_loyalty"
    cause_controller: str
    turn_number: int


COBRA_TRAP_PRINTED_COST = "{4}{G}{G}"
COBRA_TRAP_ALTERNATIVE_COST = "{G}"


def cobra_trap_alternative_cost_available(
    events: Sequence[DestructionEvent],
    *,
    caster: str,
    current_turn: int,
    opponents: Iterable[str],
) -> bool:
    """Check Cobra Trap's alternative cost condition per official 2009-10-01 rulings.

    Requires:
      - same turn (`current_turn`)
      - a noncreature permanent controlled by `caster`
      - specifically destroyed (`cause_verb == "destroy"`) — not exiled, sacrificed, or SBA
      - by a spell or ability controlled by an opponent (not caster)
    """
    opp_set = frozenset(opponents)
    for event in events:
        if event.turn_number != current_turn:
            continue
        if event.controller != caster:
            continue
        if not event.was_noncreature_permanent:
            continue
        if event.cause_verb.casefold() != "destroy":
            continue
        if event.cause_controller == caster or event.cause_controller not in opp_set:
            continue
        return True
    return False


def cast_cobra_trap(
    *,
    caster: str,
    events: Sequence[DestructionEvent],
    current_turn: int,
    opponents: Iterable[str],
    use_alternative_cost: bool = False,
    generic_increases: Iterable[int] = (),
    reduction_specs: Iterable[GenericCostReductionSpec] = (),
    extra_generic_reductions: Iterable[int] = (),
    origin_zone: str = "hand",
) -> dict[str, Any]:
    """Compute Cobra Trap cast cost and resolution token batch.

    Raises ValueError if alternative cost is requested without its condition met.
    Player may always decline the alternative cost and pay `{4}{G}{G}`.
    """
    alt_available = cobra_trap_alternative_cost_available(
        events, caster=caster, current_turn=current_turn, opponents=opponents
    )
    if use_alternative_cost and not alt_available:
        raise ValueError("Cobra Trap alternative cost condition has not been met this turn")
    alt_cost = COBRA_TRAP_ALTERNATIVE_COST if use_alternative_cost else None
    pricing = compute_total_spell_cost(
        COBRA_TRAP_PRINTED_COST,
        alternative_mana_cost=alt_cost,
        generic_increases=generic_increases,
        reduction_specs=reduction_specs,
        extra_generic_reductions=extra_generic_reductions,
        origin_zone=origin_zone,
    )
    return {
        "alternative_available": alt_available,
        "pricing": pricing,
        "effect": token_creation_effect(COBRA_TRAP_TOKEN_SPEC),
    }


# ---------------------------------------------------------------------------
# Card 2: Kitt Kanto, Mayhem Diva (CR 111.1, 603.12, 701.38)
# ---------------------------------------------------------------------------


def kitt_kanto_etb_effect() -> dict[str, Any]:
    """ETB trigger: create a 1/1 green and white Citizen creature token."""
    return token_creation_effect(KITT_KANTO_TOKEN_SPEC)


def kitt_kanto_combat_trigger(
    *,
    controller: str,
    active_player: str,
    creatures_to_tap: Sequence[Mapping[str, Any]],
    target_creature: Mapping[str, Any] | None = None,
    pay_cost: bool = True,
) -> dict[str, Any]:
    """Resolve Kitt Kanto's beginning-of-combat optional tap-2 reflexive trigger.

    If `pay_cost` is False, nothing happens. If True, requires exactly 2 distinct
    untapped creatures controlled by `controller` and targets a creature controlled
    by `active_player`.
    """
    if not pay_cost:
        return {"paid": False, "reflexive_triggered": False, "tapped_ids": ()}
    if len(creatures_to_tap) != 2:
        raise ValueError("Kitt Kanto requires tapping exactly two untapped creatures you control")
    seen_ids: set[str] = set()
    for creature in creatures_to_tap:
        obj_id = str(creature.get("object_id", ""))
        if not obj_id or obj_id in seen_ids:
            raise ValueError("Kitt Kanto requires two distinct creatures")
        if creature.get("controller") != controller:
            raise ValueError("Kitt Kanto tap cost requires creatures you control")
        if creature.get("tapped", False):
            raise ValueError("Kitt Kanto tap cost requires untapped creatures")
        if "creature" not in {str(t).casefold() for t in creature.get("types", ())}:
            raise ValueError("Kitt Kanto tap cost requires creature permanents")
        seen_ids.add(obj_id)

    if target_creature is None:
        return {"paid": True, "reflexive_triggered": False, "tapped_ids": tuple(seen_ids)}
    if target_creature.get("controller") != active_player:
        raise ValueError("Kitt Kanto reflexive target must be a creature the active player controls")
    if "creature" not in {str(t).casefold() for t in target_creature.get("types", ())}:
        raise ValueError("Kitt Kanto reflexive target must be a creature")

    return {
        "paid": True,
        "reflexive_triggered": True,
        "tapped_ids": tuple(seen_ids),
        "target_id": target_creature["object_id"],
        "power_bonus": 2,
        "toughness_bonus": 2,
        "granted_keywords": ("trample",),
        "duration": "until_end_of_turn",
        "goaded_by": controller,
        "goad_until": f"{active_player}_next_turn",
    }


# ---------------------------------------------------------------------------
# Card 3: Rukarumel, Biologist (CR 205.3m, 613.1d, 614.12, 111.1)
# ---------------------------------------------------------------------------


def validate_chosen_creature_type(
    chosen: str,
    *,
    known_creature_types: Iterable[str] | None = None,
) -> str:
    """Validate Rukarumel's as-enters creature type choice (CR 205.3m / 2023-07-28 ruling).

    Rejects empty strings, multi-word / multiple creature types, card types, and
    non-creature subtypes such as Jace, Vehicle, or Treasure.
    """
    if not isinstance(chosen, str) or not chosen.strip():
        raise ValueError("Chosen creature type must be a non-empty string")
    cleaned = chosen.strip()
    if any(ch.isspace() for ch in cleaned):
        raise ValueError(f"Cannot choose multiple creature types: {chosen!r}")
    folded = cleaned.casefold()
    if folded in NON_CREATURE_SUBTYPES_DENYLIST:
        raise ValueError(f"{chosen!r} is not a creature type")
    if known_creature_types is not None:
        canonical = {t.casefold(): t for t in known_creature_types}
        if folded not in canonical:
            raise ValueError(f"{chosen!r} is not a known creature type")
        return canonical[folded]
    return cleaned


def rukarumel_effective_subtypes(
    obj: Mapping[str, Any],
    *,
    chosen_type: str,
    source_controller: str,
) -> tuple[str, ...]:
    """Apply Rukarumel's Layer 4 creature-type addition (CR 613.1d).

    Applies to:
      - Slivers you control on the battlefield (including tokens)
      - Nontoken creatures you control on the battlefield
      - Creature spells you control on the stack
      - Creature cards you own that aren't on the battlefield
    """
    subtypes = tuple(obj.get("subtypes", ()))
    types = {str(t).casefold() for t in obj.get("types", ())}
    subtypes_lower = {s.casefold() for s in subtypes}
    zone = str(obj.get("zone", "battlefield")).casefold()
    is_token = bool(obj.get("is_token", False))
    controller = obj.get("controller")
    owner = obj.get("owner")

    qualifies = False
    if zone == "battlefield":
        if controller == source_controller:
            if "sliver" in subtypes_lower:
                qualifies = True
            elif "creature" in types and not is_token:
                qualifies = True
    elif zone == "stack":
        if controller == source_controller and "creature" in types:
            qualifies = True
    else:
        if owner == source_controller and "creature" in types:
            qualifies = True

    if not qualifies or chosen_type.casefold() in subtypes_lower:
        return subtypes
    return (*subtypes, chosen_type)


def rukarumel_activated_token_effect() -> dict[str, Any]:
    """Activated ability `{3}, {T}`: Create a 1/1 colorless Sliver creature token."""
    return token_creation_effect(RUKARUMEL_TOKEN_SPEC)


# ---------------------------------------------------------------------------
# Card 4: Alistair, the Brigadier (CR 700.6, 603.1, 608.2g, 111.1)
# ---------------------------------------------------------------------------


def is_historic(obj: Mapping[str, Any]) -> bool:
    """Return True if an object is historic (CR 700.6: artifact, legendary, or Saga)."""
    supertypes = {str(s).casefold() for s in obj.get("supertypes", ())}
    types = {str(t).casefold() for t in obj.get("types", ())}
    subtypes = {str(s).casefold() for s in obj.get("subtypes", ())}
    return "artifact" in types or "legendary" in supertypes or "saga" in subtypes


def alistair_historic_cast_trigger(spell: Mapping[str, Any], *, caster: str, controller: str) -> dict[str, Any] | None:
    """Whenever you cast a historic spell, create a 1/1 white Soldier creature token."""
    if caster != controller or not is_historic(spell):
        return None
    return token_creation_effect(ALISTAIR_TOKEN_SPEC)


def alistair_attack_anthem_resolution(
    *,
    permanents_you_control: Sequence[Mapping[str, Any]],
    pay_eight: bool,
    available_mana: int,
) -> dict[str, Any]:
    """Resolve Alistair's attack trigger (payment choice happens at resolution per 2023-10-13 ruling)."""
    if not pay_eight:
        return {"paid": False, "bonus": 0, "duration": None}
    if available_mana < 8:
        raise ValueError("Cannot pay {8} for Alistair attack trigger with insufficient mana")
    historic_count = sum(1 for perm in permanents_you_control if is_historic(perm))
    return {
        "paid": True,
        "mana_spent": 8,
        "bonus": historic_count,
        "power_bonus": historic_count,
        "toughness_bonus": historic_count,
        "duration": "until_end_of_turn",
    }


# ---------------------------------------------------------------------------
# Card 5: Emet-Selch of the Third Seat (CR 601.2f, 603.1, 614.1a)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EmetSelchTurnState:
    """Tracks Emet-Selch's once-each-turn graveyard cast permission."""

    turn_number: int
    used_this_turn: bool = False

    def reset_for_turn(self, new_turn: int) -> "EmetSelchTurnState":
        return EmetSelchTurnState(turn_number=new_turn, used_this_turn=False)


def emet_selch_opponent_life_loss_trigger(
    state: EmetSelchTurnState,
    *,
    current_turn: int,
    opponents_who_lost_life: Sequence[str],
    target_card: Mapping[str, Any] | None,
    controller: str,
    cast_now: bool,
) -> tuple[EmetSelchTurnState, dict[str, Any]]:
    """Evaluate Emet-Selch's batched opponent life-loss trigger.

    Multiple opponents losing life in one event triggers only once.
    Casting is performed while the ability resolves (ignoring card-type timing restrictions),
    and the cast spell is exiled instead of put into its owner's graveyard.
    """
    active_state = state if state.turn_number == current_turn else state.reset_for_turn(current_turn)
    if not opponents_who_lost_life or active_state.used_this_turn:
        return active_state, {"triggered": False, "cast": False, "reason": "no_event_or_already_used"}
    if not cast_now or target_card is None:
        return active_state, {"triggered": True, "cast": False, "reason": "declined"}
    if target_card.get("owner") != controller or str(target_card.get("zone", "")).casefold() != "graveyard":
        raise ValueError("Emet-Selch target must be a card in your graveyard")
    types = {str(t).casefold() for t in target_card.get("types", ())}
    if not (types & {"instant", "sorcery"}):
        raise ValueError("Emet-Selch target must be an instant or sorcery card")

    next_state = replace(active_state, used_this_turn=True)
    return next_state, {
        "triggered": True,
        "cast": True,
        "target_id": target_card["object_id"],
        "ignore_timing_restrictions": True,
        "replacement_destination_from_stack": "exile",
        "cost_reduction": EMET_SELCH_COST_REDUCTION.amount,
    }


# ---------------------------------------------------------------------------
# Card 6: Advanced Reconstruction (CR 716.2, 716.3, 601.2f, 118.7a)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AdvancedReconstructionState:
    """Level state for the Advanced Reconstruction Class enchantment."""

    level: int = 1
    controller: str = "p1"
    exiled_playable_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.level not in (1, 2, 3):
            raise ValueError("Class level must be 1, 2, or 3")


def advance_reconstruction_level(
    state: AdvancedReconstructionState,
    *,
    is_active_player_turn: bool,
    is_main_phase: bool,
    stack_empty: bool,
    available_red_mana: int,
    available_generic_mana: int,
) -> AdvancedReconstructionState:
    """Advance Advanced Reconstruction by one level (`{1}{R}` at sorcery speed)."""
    if state.level >= 3:
        raise ValueError("Advanced Reconstruction is already at maximum level 3")
    if not (is_active_player_turn and is_main_phase and stack_empty):
        raise ValueError("Class level abilities can only be activated at sorcery speed")
    if available_red_mana < 1 or (available_red_mana + available_generic_mana) < 2:
        raise ValueError("Insufficient mana to pay {1}{R} for Class level advancement")
    return replace(state, level=state.level + 1)


def advanced_reconstruction_main_phase_effect(
    state: AdvancedReconstructionState,
    *,
    library: Sequence[str],
    graveyard: Sequence[str],
    random_index: int = 0,
) -> tuple[AdvancedReconstructionState, dict[str, Any]]:
    """Level 1 trigger: mill 1, then exile a card from graveyard at random (playable this turn)."""
    new_library = list(library)
    new_graveyard = list(graveyard)
    milled: str | None = None
    if new_library:
        milled = new_library.pop(0)
        new_graveyard.append(milled)
    exiled: str | None = None
    playable = list(state.exiled_playable_ids)
    if new_graveyard:
        idx = random_index % len(new_graveyard)
        exiled = new_graveyard.pop(idx)
        playable.append(exiled)
    return (
        replace(state, exiled_playable_ids=tuple(playable)),
        {
            "milled": milled,
            "exiled": exiled,
            "playable_this_turn": exiled is not None,
            "follow_normal_timing_rules": True,
            "remaining_library": tuple(new_library),
            "remaining_graveyard": tuple(new_graveyard),
        },
    )


def advanced_reconstruction_graveyard_leave_trigger(
    state: AdvancedReconstructionState,
    *,
    cards_left_graveyard: Sequence[str],
    opponents: Sequence[str],
) -> dict[str, Any] | None:
    """Level 2 trigger: batched 'one or more cards leave your graveyard' -> 2 dmg to each opponent."""
    if state.level < 2 or not cards_left_graveyard:
        return None
    return {
        "trigger_count": 1,  # Batched per 2026-03-20 ruling
        "damage_each_opponent": 2,
        "damage_by_player": {opp: 2 for opp in opponents},
    }


def advanced_reconstruction_active_reductions(
    state: AdvancedReconstructionState,
) -> tuple[GenericCostReductionSpec, ...]:
    """Level 3 static ability: spells cast from anywhere other than hand cost {2} less."""
    if state.level < 3:
        return ()
    return (ADVANCED_RECONSTRUCTION_L3_COST_REDUCTION,)


# ---------------------------------------------------------------------------
# Family Registry
# ---------------------------------------------------------------------------


P2_TOK_COSTMOD_CARD_SPECS: dict[str, dict[str, Any]] = {
    normalize_card_name("Cobra Trap"): {
        "name": "Cobra Trap",
        "mana_cost": COBRA_TRAP_PRINTED_COST,
        "alternative_cost": COBRA_TRAP_ALTERNATIVE_COST,
        "token_spec": COBRA_TRAP_TOKEN_SPEC,
        "official_rules": ("111.1", "111.6", "118.9", "202.3", "601.2b", "601.2f"),
    },
    normalize_card_name("Kitt Kanto, Mayhem Diva"): {
        "name": "Kitt Kanto, Mayhem Diva",
        "mana_cost": "{1}{R}{G}{W}",
        "token_spec": KITT_KANTO_TOKEN_SPEC,
        "official_rules": ("111.1", "111.6", "603.1", "603.12", "701.38"),
    },
    normalize_card_name("Rukarumel, Biologist"): {
        "name": "Rukarumel, Biologist",
        "mana_cost": "{W}{U}{B}{R}{G}",
        "token_spec": RUKARUMEL_TOKEN_SPEC,
        "official_rules": ("111.1", "111.6", "205.3m", "602.1", "613.1d", "614.12"),
    },
    normalize_card_name("Alistair, the Brigadier"): {
        "name": "Alistair, the Brigadier",
        "mana_cost": "{1}{G}{W}{U}",
        "token_spec": ALISTAIR_TOKEN_SPEC,
        "official_rules": ("111.1", "111.6", "508.1", "603.1", "608.2g", "700.6"),
    },
    normalize_card_name("Emet-Selch of the Third Seat"): {
        "name": "Emet-Selch of the Third Seat",
        "mana_cost": "{2}{U}{B}",
        "cost_reduction": EMET_SELCH_COST_REDUCTION,
        "official_rules": ("118.7a", "202.3", "601.2f", "603.1", "614.1a"),
    },
    normalize_card_name("Advanced Reconstruction"): {
        "name": "Advanced Reconstruction",
        "mana_cost": "{3}{R}",
        "cost_reduction": ADVANCED_RECONSTRUCTION_L3_COST_REDUCTION,
        "official_rules": ("118.7a", "202.3", "601.2f", "716.2", "716.3"),
    },
}

__all__ = [
    "FAMILY_ID",
    "FixedTokenSpec",
    "GenericCostReductionSpec",
    "DestructionEvent",
    "EmetSelchTurnState",
    "AdvancedReconstructionState",
    "COBRA_TRAP_TOKEN_SPEC",
    "KITT_KANTO_TOKEN_SPEC",
    "RUKARUMEL_TOKEN_SPEC",
    "ALISTAIR_TOKEN_SPEC",
    "EMET_SELCH_COST_REDUCTION",
    "ADVANCED_RECONSTRUCTION_L3_COST_REDUCTION",
    "P2_TOK_COSTMOD_CARD_SPECS",
    "token_creation_effect",
    "instantiate_fixed_tokens",
    "mana_value_of",
    "apply_generic_cost_reduction",
    "compute_total_spell_cost",
    "cobra_trap_alternative_cost_available",
    "cast_cobra_trap",
    "kitt_kanto_etb_effect",
    "kitt_kanto_combat_trigger",
    "validate_chosen_creature_type",
    "rukarumel_effective_subtypes",
    "rukarumel_activated_token_effect",
    "is_historic",
    "alistair_historic_cast_trigger",
    "alistair_attack_anthem_resolution",
    "emet_selch_opponent_life_loss_trigger",
    "advance_reconstruction_level",
    "advanced_reconstruction_main_phase_effect",
    "advanced_reconstruction_graveyard_leave_trigger",
    "advanced_reconstruction_active_reductions",
]
