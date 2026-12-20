"""P2 shared-mechanic family: announced-X mana sinks & life effects.

Covers:
  - Geth, Lord of the Vault
  - Heroes' Podium
  - Hydra Broodmaster
  - Killer Service
  - Urianger Augurelt
  - Avenge

This module is pure and deterministic: every helper accepts plain state mappings
(or copies) and returns validated, replay-safe result dicts without mutating
global state or calling unseeded randomness.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import random
from typing import Any

from ..errors import GameRuleError


# ---------------------------------------------------------------------------
# Capability & operation constants
# ---------------------------------------------------------------------------

FAMILY_NAME = "p2-x-sinks"

GETH_CAPABILITY = "activation.announced_x.geth_reanimate_and_mill"
HEROES_PODIUM_CAPABILITY = "activation.announced_x.heroes_podium_look_reveal_legend"
HYDRA_BROODMASTER_CAPABILITY = "activation.announced_x.hydra_broodmaster_monstrosity"
KILLER_SERVICE_CAPABILITY = "trigger.end_step.killer_service_food_and_rhino"
URIANGER_AUGURELT_CAPABILITY = "activation.linked_exile.urianger_arcanum_discount"
AVENGE_CAPABILITY = "spell.self_discount.avenge_wrath_gain_life"

GETH_OPERATION = "geth_reanimate_and_mill"
HEROES_PODIUM_OPERATION = "heroes_podium_look_reveal_legend"
HYDRA_BROODMASTER_OPERATION = "hydra_broodmaster_monstrosity"
KILLER_SERVICE_ETB_OPERATION = "killer_service_create_food_tokens"
KILLER_SERVICE_END_STEP_OPERATION = "killer_service_optional_sacrifice_token_for_rhino"
URIANGER_DRAW_ARCANUM_OPERATION = "urianger_draw_arcanum"
URIANGER_PLAY_ARCANUM_OPERATION = "urianger_play_arcanum"
URIANGER_EXILE_LIFE_OPERATION = "urianger_exile_play_gain_life"
AVENGE_OPERATION = "avenge_destroy_all_creatures_gain_life"

ALL_CAPABILITIES: tuple[str, ...] = (
    GETH_CAPABILITY,
    HEROES_PODIUM_CAPABILITY,
    HYDRA_BROODMASTER_CAPABILITY,
    KILLER_SERVICE_CAPABILITY,
    URIANGER_AUGURELT_CAPABILITY,
    AVENGE_CAPABILITY,
)

DEPENDENCIES: dict[str, tuple[str, ...]] = {
    GETH_CAPABILITY: (
        GETH_CAPABILITY,
        "activation.mana_cost.announced_x",
        "zone.graveyard.reanimate_tapped",
        "library.mill.target_player",
    ),
    HEROES_PODIUM_CAPABILITY: (
        HEROES_PODIUM_CAPABILITY,
        "continuous.power_toughness.fixed_anthem",
        "activation.mana_cost.announced_x",
        "library.look.top_x_random_bottom",
    ),
    HYDRA_BROODMASTER_CAPABILITY: (
        HYDRA_BROODMASTER_CAPABILITY,
        "activation.mana_cost.double_x",
        "keyword_action.monstrosity.fixed",
        "token.creation.variable_pt",
    ),
    KILLER_SERVICE_CAPABILITY: (
        KILLER_SERVICE_CAPABILITY,
        "token.creation.food_per_opponent",
        "trigger.end_step.optional_payment_sacrifice",
    ),
    URIANGER_AUGURELT_CAPABILITY: (
        URIANGER_AUGURELT_CAPABILITY,
        "zone.exile.linked_face_down",
        "casting.permission.exile_generic_discount",
        "life.change.effect",
    ),
    AVENGE_CAPABILITY: (
        AVENGE_CAPABILITY,
        "casting.cost_reduction.attacked_last_turn",
        "permanent.destroy.all_creatures",
        "life.change.effect",
    ),
}


# ---------------------------------------------------------------------------
# Shared helpers for announced-X mana sinks & generic cost reduction
# ---------------------------------------------------------------------------

def validate_announced_x(value: Any, *, label: str = "X") -> int:
    """Validate that an announced X value is a strict non-negative integer."""
    if type(value) is not int or value < 0:
        raise GameRuleError(f"{label} must be a non-negative integer, got {value!r}")
    return value


def announced_x_mana_cost(
    *,
    generic_base: int = 0,
    x_count: int = 1,
    x_value: int,
    colored: Mapping[str, int] | None = None,
) -> dict[str, int]:
    """Compute the concrete mana cost dict for an ability/spell with X symbols."""
    if type(generic_base) is not int or generic_base < 0:
        raise GameRuleError(f"generic_base must be a non-negative int, got {generic_base!r}")
    if type(x_count) is not int or x_count < 0:
        raise GameRuleError(f"x_count must be a non-negative int, got {x_count!r}")
    x = validate_announced_x(x_value)
    cost: dict[str, int] = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": generic_base + x_count * x}
    if colored:
        for symbol, amount in colored.items():
            if symbol not in cost or symbol == "GENERIC":
                raise GameRuleError(f"Invalid colored mana symbol: {symbol!r}")
            if type(amount) is not int or amount < 0:
                raise GameRuleError(f"Mana amount for {symbol} must be a non-negative int, got {amount!r}")
            cost[symbol] += amount
    return cost


def apply_generic_cost_reduction(cost: Mapping[str, int], reduction: int) -> dict[str, int]:
    """Apply generic-only cost reduction (CR 601.2f): never reduces colored mana or below 0."""
    if type(reduction) is not int or reduction < 0:
        raise GameRuleError(f"Cost reduction must be a non-negative int, got {reduction!r}")
    result = dict(cost)
    result["GENERIC"] = max(0, int(result.get("GENERIC", 0)) - reduction)
    return result


def card_mana_value_in_non_stack_zone(card: Mapping[str, Any]) -> int:
    """Return a card's mana value outside the stack (CR 202.3e: {X} in mana cost counts as 0)."""
    if "mana_value" in card and card["mana_value"] is not None:
        mv = card["mana_value"]
        if type(mv) is int and mv >= 0:
            return mv
    mana_cost = card.get("mana_cost")
    if isinstance(mana_cost, Mapping):
        return sum(int(v) for k, v in mana_cost.items() if k != "X" and type(v) is int and v > 0)
    raise GameRuleError(f"Cannot determine mana value for card {card.get('ref', card)!r}")


def _is_artifact_or_creature(card: Mapping[str, Any]) -> bool:
    types = {str(t).lower() for t in card.get("types", ())}
    return "artifact" in types or "creature" in types


def _is_legendary_creature(card: Mapping[str, Any]) -> bool:
    supertypes = {str(s).lower() for s in card.get("supertypes", ())}
    types = {str(t).lower() for t in card.get("types", ())}
    return ("legendary" in supertypes or "legendary" in types) and "creature" in types


def _deterministic_shuffle(items: Sequence[str], *, seed: str) -> tuple[str, ...]:
    """Deterministically shuffle a sequence of refs using a SHA-256-derived seed."""
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:16], "big"))
    out = list(items)
    rng.shuffle(out)
    return tuple(out)


def _require_nonempty_str(value: Any, label: str) -> str:
    if type(value) is not str or not value:
        raise GameRuleError(f"{label} must be a non-empty string, got {value!r}")
    return value


def _require_int(value: Any, label: str, *, minimum: int | None = None) -> int:
    if type(value) is not int:
        raise GameRuleError(f"{label} must be an integer, got {value!r}")
    if minimum is not None and value < minimum:
        raise GameRuleError(f"{label} must be >= {minimum}, got {value}")
    return value


# ---------------------------------------------------------------------------
# 1. Geth, Lord of the Vault
# ---------------------------------------------------------------------------

def geth_activation_cost(x_value: int) -> dict[str, int]:
    """Return concrete mana cost for Geth's `{X}{B}` ability."""
    return announced_x_mana_cost(x_count=1, x_value=x_value, colored={"B": 1})


def geth_effect_spec(*, x_value: int, target_ref: str, target_owner: str) -> dict[str, object]:
    """Return closed effect descriptor for Geth's activated ability."""
    x = validate_announced_x(x_value)
    return {
        "op": GETH_OPERATION,
        "schema_version": 1,
        "controller": "$controller",
        "x_value": x,
        "target_ref": _require_nonempty_str(target_ref, "target_ref"),
        "target_owner": _require_nonempty_str(target_owner, "target_owner"),
        "tapped": True,
    }


def validate_geth_target(
    *,
    activator: str,
    x_value: int,
    target_card: Mapping[str, Any],
    active_opponents: Sequence[str],
) -> None:
    """Validate Geth's target legality: artifact/creature card in opponent's GY with MV == X."""
    x = validate_announced_x(x_value)
    _require_nonempty_str(activator, "activator")
    owner = _require_nonempty_str(target_card.get("owner"), "target_card.owner")
    zone = target_card.get("zone")
    if zone != "graveyard":
        raise GameRuleError(f"Geth target must be in a graveyard, got zone={zone!r}")
    if owner == activator or owner not in set(active_opponents):
        raise GameRuleError(f"Geth target must be in an opponent's graveyard, got owner={owner!r}")
    if not _is_artifact_or_creature(target_card):
        raise GameRuleError(f"Geth target must be an artifact or creature card: {target_card.get('ref')!r}")
    mv = card_mana_value_in_non_stack_zone(target_card)
    if mv != x:
        raise GameRuleError(
            f"Geth target must have mana value exactly X={x} (cannot overpay), got mana value {mv}"
        )


def execute_geth_ability(
    *,
    activator: str,
    x_value: int,
    target_card: Mapping[str, Any] | None,
    active_opponents: Sequence[str],
    opponent_library: Sequence[str],
) -> dict[str, Any]:
    """Resolve Geth's `{X}{B}` ability: reanimate tapped under activator's control, then mill X."""
    x = validate_announced_x(x_value)
    _require_nonempty_str(activator, "activator")
    if target_card is None or target_card.get("zone") != "graveyard":
        return {
            "op": GETH_OPERATION,
            "fizzled": True,
            "reanimated_ref": None,
            "new_controller": None,
            "tapped": False,
            "milled_player": None,
            "milled_cards": (),
            "remaining_library": tuple(opponent_library),
        }
    owner = _require_nonempty_str(target_card.get("owner"), "target_card.owner")
    if owner == activator or owner not in set(active_opponents):
        return {
            "op": GETH_OPERATION,
            "fizzled": True,
            "reanimated_ref": None,
            "new_controller": None,
            "tapped": False,
            "milled_player": None,
            "milled_cards": (),
            "remaining_library": tuple(opponent_library),
        }
    if not _is_artifact_or_creature(target_card) or card_mana_value_in_non_stack_zone(target_card) != x:
        return {
            "op": GETH_OPERATION,
            "fizzled": True,
            "reanimated_ref": None,
            "new_controller": None,
            "tapped": False,
            "milled_player": None,
            "milled_cards": (),
            "remaining_library": tuple(opponent_library),
        }
    ref = _require_nonempty_str(target_card.get("ref"), "target_card.ref")
    mill_count = min(x, len(opponent_library))
    milled = tuple(opponent_library[:mill_count])
    remaining = tuple(opponent_library[mill_count:])
    return {
        "op": GETH_OPERATION,
        "fizzled": False,
        "reanimated_ref": ref,
        "new_controller": activator,
        "tapped": True,
        "milled_player": owner,
        "milled_cards": milled,
        "remaining_library": remaining,
    }


# ---------------------------------------------------------------------------
# 2. Heroes' Podium
# ---------------------------------------------------------------------------

def heroes_podium_bonus(
    *,
    controller: str,
    battlefield: Sequence[Mapping[str, Any]],
) -> dict[str, int]:
    """Compute Layer 7c +1/+1 bonus per legendary creature controlled by `controller`.

    Each legendary creature gets +1/+1 for each *other* legendary creature you control.
    Heroes' Podium itself is only counted (and buffed) if it is currently a creature.
    """
    _require_nonempty_str(controller, "controller")
    legendary_creatures = [
        perm for perm in battlefield
        if perm.get("zone", "battlefield") == "battlefield"
        and perm.get("controller") == controller
        and _is_legendary_creature(perm)
    ]
    count = len(legendary_creatures)
    bonus = max(0, count - 1)
    return {
        _require_nonempty_str(perm.get("ref"), "perm.ref"): bonus
        for perm in legendary_creatures
    }


def heroes_podium_activation_cost(x_value: int) -> dict[str, int]:
    """Return concrete mana cost for Heroes' Podium's `{X}, {T}` ability."""
    return announced_x_mana_cost(x_count=1, x_value=x_value)


def heroes_podium_effect_spec(*, x_value: int) -> dict[str, object]:
    x = validate_announced_x(x_value)
    return {
        "op": HEROES_PODIUM_OPERATION,
        "schema_version": 1,
        "controller": "$controller",
        "x_value": x,
        "reveal_filter": "legendary_creature",
        "bottom_order": "random",
    }


def execute_heroes_podium_look(
    *,
    x_value: int,
    library: Sequence[Mapping[str, Any]],
    chosen_ref: str | None = None,
    seed: str,
) -> dict[str, Any]:
    """Resolve Heroes' Podium's `{X}, {T}` ability deterministically."""
    x = validate_announced_x(x_value)
    _require_nonempty_str(seed, "seed")
    look_count = min(x, len(library))
    looked = list(library[:look_count])
    untouched = [card["ref"] for card in library[look_count:]]

    revealed_ref: str | None = None
    if chosen_ref is not None:
        _require_nonempty_str(chosen_ref, "chosen_ref")
        matches = [c for c in looked if c.get("ref") == chosen_ref]
        if not matches:
            raise GameRuleError(f"Chosen card {chosen_ref!r} is not among the top {look_count} looked-at cards")
        if not _is_legendary_creature(matches[0]):
            raise GameRuleError(f"Heroes' Podium can only reveal a legendary creature card, got {chosen_ref!r}")
        revealed_ref = chosen_ref

    rest_refs = [c["ref"] for c in looked if c.get("ref") != revealed_ref]
    bottom_refs = _deterministic_shuffle(rest_refs, seed=f"heroes-podium:{seed}")
    new_library = tuple(untouched) + bottom_refs
    return {
        "op": HEROES_PODIUM_OPERATION,
        "looked_refs": tuple(c["ref"] for c in looked),
        "revealed_to_hand": revealed_ref,
        "bottomed_refs_random": bottom_refs,
        "new_library": new_library,
    }


# ---------------------------------------------------------------------------
# 3. Hydra Broodmaster
# ---------------------------------------------------------------------------

def hydra_broodmaster_activation_cost(x_value: int) -> dict[str, int]:
    """Return concrete mana cost for Hydra Broodmaster's `{X}{X}{G}` ability."""
    return announced_x_mana_cost(x_count=2, x_value=x_value, colored={"G": 1})


def hydra_broodmaster_effect_spec(*, x_value: int) -> dict[str, object]:
    x = validate_announced_x(x_value)
    return {
        "op": HYDRA_BROODMASTER_OPERATION,
        "schema_version": 1,
        "source": "$source",
        "x_value": x,
        "counter_type": "+1/+1",
    }


def resolve_hydra_broodmaster_monstrosity(
    *,
    x_value: int,
    on_battlefield: bool,
    already_monstrous: bool,
    controller: str,
    counter_multiplier: int = 1,
) -> dict[str, Any]:
    """Resolve `{X}{X}{G}: Monstrosity X` and its triggered Hydra token creation.

    Per ruling 2014-04-26:
      - If not on battlefield when resolving, nothing happens and trigger doesn't fire.
      - If already monstrous when resolving, nothing happens.
      - Trigger creates X X/X green Hydra tokens using the announced X value
        (independent of counter placement replacements).
    """
    x = validate_announced_x(x_value)
    _require_nonempty_str(controller, "controller")
    _require_int(counter_multiplier, "counter_multiplier", minimum=0)
    if not on_battlefield or already_monstrous:
        return {
            "op": HYDRA_BROODMASTER_OPERATION,
            "became_monstrous": False,
            "monstrous": already_monstrous,
            "counters_added": 0,
            "triggered": False,
            "trigger_x": None,
            "tokens_created": (),
        }
    counters_added = x * counter_multiplier
    tokens = tuple(
        {
            "controller": controller,
            "is_token": True,
            "name": "Hydra",
            "types": ("creature",),
            "subtypes": ("Hydra",),
            "colors": ("G",),
            "power": x,
            "toughness": x,
        }
        for _ in range(x)
    )
    return {
        "op": HYDRA_BROODMASTER_OPERATION,
        "became_monstrous": True,
        "monstrous": True,
        "counters_added": counters_added,
        "triggered": True,
        "trigger_x": x,
        "tokens_created": tokens,
    }


# ---------------------------------------------------------------------------
# 4. Killer Service
# ---------------------------------------------------------------------------

def killer_service_etb_effect_spec() -> dict[str, object]:
    return {
        "op": KILLER_SERVICE_ETB_OPERATION,
        "schema_version": 1,
        "controller": "$controller",
        "token_kind": "food",
        "count_source": "opponent_count",
    }


def killer_service_end_step_effect_spec() -> dict[str, object]:
    return {
        "op": KILLER_SERVICE_END_STEP_OPERATION,
        "schema_version": 1,
        "controller": "$controller",
        "optional": True,
        "generic_cost": 2,
        "sacrifice_filter": "any_controlled_token",
    }


def resolve_killer_service_etb(
    *,
    controller: str,
    active_opponents: Sequence[str],
) -> dict[str, Any]:
    """Create Food tokens equal to the number of living opponents."""
    _require_nonempty_str(controller, "controller")
    opponents = tuple(p for p in active_opponents if p != controller)
    tokens = tuple(
        {
            "controller": controller,
            "is_token": True,
            "name": "Food",
            "types": ("artifact",),
            "subtypes": ("Food",),
            "colors": (),
            "ability": '{2}, {T}, Sacrifice this token: You gain 3 life.',
        }
        for _ in opponents
    )
    return {
        "op": KILLER_SERVICE_ETB_OPERATION,
        "opponent_count": len(opponents),
        "tokens_created": tokens,
    }


def resolve_killer_service_end_step(
    *,
    controller: str,
    pay: bool,
    available_mana: int,
    sacrifice_token: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Resolve Killer Service's optional end step trigger.

    Per ruling 2022-04-29: any controlled token may be sacrificed, not just Food.
    """
    _require_nonempty_str(controller, "controller")
    _require_int(available_mana, "available_mana", minimum=0)
    if not pay:
        return {
            "op": KILLER_SERVICE_END_STEP_OPERATION,
            "paid": False,
            "mana_spent": 0,
            "sacrificed_ref": None,
            "token_created": None,
        }
    if available_mana < 2:
        raise GameRuleError(f"Killer Service end step requires {{2}} mana to pay, have {available_mana}")
    if sacrifice_token is None:
        raise GameRuleError("Killer Service end step requires a controlled token to sacrifice")
    if not sacrifice_token.get("is_token", False):
        raise GameRuleError(f"Killer Service sacrifice must be a token, got {sacrifice_token.get('ref')!r}")
    if sacrifice_token.get("controller") != controller:
        raise GameRuleError(
            f"Killer Service sacrifice must be controlled by {controller!r}, got {sacrifice_token.get('controller')!r}"
        )
    if sacrifice_token.get("zone", "battlefield") != "battlefield":
        raise GameRuleError(
            f"Killer Service sacrifice token must be on the battlefield, got {sacrifice_token.get('zone')!r}"
        )
    sac_ref = _require_nonempty_str(sacrifice_token.get("ref"), "sacrifice_token.ref")
    rhino = {
        "controller": controller,
        "is_token": True,
        "name": "Rhino Warrior",
        "types": ("creature",),
        "subtypes": ("Rhino", "Warrior"),
        "colors": ("G",),
        "power": 4,
        "toughness": 4,
    }
    return {
        "op": KILLER_SERVICE_END_STEP_OPERATION,
        "paid": True,
        "mana_spent": 2,
        "sacrificed_ref": sac_ref,
        "token_created": rhino,
    }


# ---------------------------------------------------------------------------
# 5. Urianger Augurelt
# ---------------------------------------------------------------------------

def urianger_draw_arcanum_effect_spec() -> dict[str, object]:
    return {
        "op": URIANGER_DRAW_ARCANUM_OPERATION,
        "schema_version": 1,
        "source": "$source",
        "controller": "$controller",
        "face_down": True,
    }


def urianger_play_arcanum_effect_spec() -> dict[str, object]:
    return {
        "op": URIANGER_PLAY_ARCANUM_OPERATION,
        "schema_version": 1,
        "source": "$source",
        "controller": "$controller",
        "generic_discount": 2,
        "duration": "until_end_of_turn",
    }


def resolve_urianger_draw_arcanum(
    *,
    source_incarnation: str,
    controller: str,
    library: Sequence[str],
    exile_card: bool,
    existing_linked_exile: Mapping[str, tuple[str, ...]] | None = None,
) -> dict[str, Any]:
    """Look at the top card of library and optionally exile it face down linked to `source_incarnation`."""
    _require_nonempty_str(source_incarnation, "source_incarnation")
    _require_nonempty_str(controller, "controller")
    linked = {k: tuple(v) for k, v in (existing_linked_exile or {}).items()}
    if not library:
        return {
            "op": URIANGER_DRAW_ARCANUM_OPERATION,
            "looked_ref": None,
            "exiled_ref": None,
            "face_down": False,
            "remaining_library": (),
            "linked_exile": linked,
        }
    top = library[0]
    if not exile_card:
        return {
            "op": URIANGER_DRAW_ARCANUM_OPERATION,
            "looked_ref": top,
            "exiled_ref": None,
            "face_down": False,
            "remaining_library": tuple(library),
            "linked_exile": linked,
        }
    linked[source_incarnation] = linked.get(source_incarnation, ()) + (top,)
    return {
        "op": URIANGER_DRAW_ARCANUM_OPERATION,
        "looked_ref": top,
        "exiled_ref": top,
        "face_down": True,
        "visible_to": (controller,),
        "remaining_library": tuple(library[1:]),
        "linked_exile": linked,
    }


def resolve_urianger_play_arcanum(
    *,
    source_incarnation: str,
    controller: str,
    turn_number: int,
    linked_exile: Mapping[str, Sequence[str]],
) -> dict[str, Any]:
    """Grant until-end-of-turn permission to play cards exiled with this Urianger incarnation."""
    _require_nonempty_str(source_incarnation, "source_incarnation")
    _require_nonempty_str(controller, "controller")
    _require_int(turn_number, "turn_number", minimum=1)
    permitted = tuple(linked_exile.get(source_incarnation, ()))
    return {
        "op": URIANGER_PLAY_ARCANUM_OPERATION,
        "source_incarnation": source_incarnation,
        "controller": controller,
        "turn_number": turn_number,
        "expires_at": "cleanup",
        "permitted_refs": permitted,
        "generic_discount": 2,
    }


def urianger_cast_cost_from_arcanum(
    base_cost: Mapping[str, int],
    *,
    card_ref: str,
    permission: Mapping[str, Any],
    current_turn: int,
    is_land: bool = False,
    land_plays_remaining: int | None = None,
) -> dict[str, Any]:
    """Check permission and apply `{2}` generic reduction (CR 601.2f) for a card played via Play Arcanum."""
    _require_nonempty_str(card_ref, "card_ref")
    _require_int(current_turn, "current_turn", minimum=1)
    if permission.get("turn_number") != current_turn:
        raise GameRuleError("Urianger Play Arcanum permission has expired")
    if card_ref not in set(permission.get("permitted_refs", ())):
        raise GameRuleError(f"Card {card_ref!r} was not exiled with this Urianger Augurelt incarnation")
    if is_land:
        if land_plays_remaining is not None:
            _require_int(land_plays_remaining, "land_plays_remaining", minimum=0)
            if land_plays_remaining < 1:
                raise GameRuleError("Urianger Play Arcanum cannot play a land without an available land play")
        return {"allowed": True, "is_land": True, "effective_cost": None, "triggers_life_gain": True}
    discount = int(permission.get("generic_discount", 2))
    return {
        "allowed": True,
        "is_land": False,
        "effective_cost": apply_generic_cost_reduction(base_cost, discount),
        "triggers_life_gain": True,
    }


def resolve_urianger_exile_play_trigger(
    *,
    controller: str,
    origin_zone: str,
    action: str,
) -> dict[str, Any]:
    """Trigger: whenever you play a land from exile or cast a spell from exile, gain 2 life."""
    _require_nonempty_str(controller, "controller")
    if origin_zone != "exile" or action not in ("play_land", "cast_spell"):
        return {
            "op": URIANGER_EXILE_LIFE_OPERATION,
            "triggered": False,
            "controller": controller,
            "life_gained": 0,
        }
    return {
        "op": URIANGER_EXILE_LIFE_OPERATION,
        "triggered": True,
        "controller": controller,
        "life_gained": 2,
    }


# ---------------------------------------------------------------------------
# 6. Avenge
# ---------------------------------------------------------------------------

AVENGE_BASE_COST: dict[str, int] = {"W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 4}


def avenge_effect_spec() -> dict[str, object]:
    return {
        "op": AVENGE_OPERATION,
        "schema_version": 1,
        "controller": "$controller",
        "self_generic_discount": 2,
        "life_per_destroyed": 1,
    }


def avenge_effective_cost(
    *,
    caster: str,
    attacked_you_on_last_turn: Mapping[str, bool],
) -> dict[str, int]:
    """Return `{4}{W}{W}`, or `{2}{W}{W}` if any opponent attacked `caster` during their last turn."""
    _require_nonempty_str(caster, "caster")
    discounted = any(
        bool(attacked)
        for player, attacked in attacked_you_on_last_turn.items()
        if player != caster
    )
    return apply_generic_cost_reduction(AVENGE_BASE_COST, 2 if discounted else 0)


def resolve_avenge(
    *,
    controller: str,
    battlefield: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Destroy all non-indestructible, non-regenerated creatures; gain 1 life per creature actually destroyed."""
    _require_nonempty_str(controller, "controller")
    destroyed_refs: list[str] = []
    survived_refs: list[str] = []
    regenerated_refs: list[str] = []

    for perm in battlefield:
        if perm.get("zone", "battlefield") != "battlefield":
            continue
        types = {str(t).lower() for t in perm.get("types", ())}
        if "creature" not in types:
            continue
        ref = _require_nonempty_str(perm.get("ref"), "perm.ref")
        if perm.get("indestructible", False) or perm.get("destroy_prevented", False):
            survived_refs.append(ref)
        elif perm.get("regeneration_shield", False):
            regenerated_refs.append(ref)
            survived_refs.append(ref)
        else:
            destroyed_refs.append(ref)

    return {
        "op": AVENGE_OPERATION,
        "controller": controller,
        "destroyed_refs": tuple(destroyed_refs),
        "regenerated_refs": tuple(regenerated_refs),
        "survived_refs": tuple(survived_refs),
        "life_gained": len(destroyed_refs),
    }


__all__ = [
    "ALL_CAPABILITIES",
    "AVENGE_BASE_COST",
    "AVENGE_CAPABILITY",
    "AVENGE_OPERATION",
    "DEPENDENCIES",
    "FAMILY_NAME",
    "GETH_CAPABILITY",
    "GETH_OPERATION",
    "HEROES_PODIUM_CAPABILITY",
    "HEROES_PODIUM_OPERATION",
    "HYDRA_BROODMASTER_CAPABILITY",
    "HYDRA_BROODMASTER_OPERATION",
    "KILLER_SERVICE_CAPABILITY",
    "KILLER_SERVICE_END_STEP_OPERATION",
    "KILLER_SERVICE_ETB_OPERATION",
    "URIANGER_AUGURELT_CAPABILITY",
    "URIANGER_DRAW_ARCANUM_OPERATION",
    "URIANGER_EXILE_LIFE_OPERATION",
    "URIANGER_PLAY_ARCANUM_OPERATION",
    "announced_x_mana_cost",
    "apply_generic_cost_reduction",
    "avenge_effect_spec",
    "avenge_effective_cost",
    "card_mana_value_in_non_stack_zone",
    "execute_geth_ability",
    "execute_heroes_podium_look",
    "geth_activation_cost",
    "geth_effect_spec",
    "heroes_podium_activation_cost",
    "heroes_podium_bonus",
    "heroes_podium_effect_spec",
    "hydra_broodmaster_activation_cost",
    "hydra_broodmaster_effect_spec",
    "killer_service_end_step_effect_spec",
    "killer_service_etb_effect_spec",
    "resolve_avenge",
    "resolve_hydra_broodmaster_monstrosity",
    "resolve_killer_service_end_step",
    "resolve_killer_service_etb",
    "resolve_urianger_draw_arcanum",
    "resolve_urianger_exile_play_trigger",
    "resolve_urianger_play_arcanum",
    "urianger_cast_cost_from_arcanum",
    "urianger_draw_arcanum_effect_spec",
    "urianger_play_arcanum_effect_spec",
    "validate_announced_x",
    "validate_geth_target",
]
