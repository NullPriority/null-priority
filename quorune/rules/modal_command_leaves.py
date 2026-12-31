"""Neutral rule owners for nonrepeating command modal mode leaves.

Covers six reusable command mode shapes without card-specific wiring:
1. Target player mills N cards, then you return a matching card from your graveyard to your hand
   (CR 701.17a, 701.17b, 608.2c, 608.2d, 609.3 — freshly milled own cards are eligible).
2. Destroy target noncreature, nonland permanent with mana value N or less
   (CR 202.3e, 205.2b, 701.7a, 702.12b).
3. Target creature you control deals damage equal to its power to any other target, then sacrifice it
   (CR 115.3, 120.1, 608.2b, 701.17a — illegal recipient still sacrifices a legal fighter;
   illegal fighter prevents both damage and sacrifice).
4. Target player loses X life (CR 107.3a, 119.3).
5. Return target creature card with mana value X or less from your graveyard to the battlefield
   (CR 107.3a, 202.3, 400.7, 608.2b).
6. Up to X target creatures gain fear until end of turn
   (CR 107.3a, 509.1b, 611.2, 702.36a — delegates blocking checks to ``quorune.combat_evasion``).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..combat_evasion import (
    CombatantEvasionCharacteristics,
    CombatEvasionVerdict,
    combat_evasion_verdict,
)
from ..damage import damage_proposal, resolve_damage_batch
from ..errors import GameRuleError
from ..milling import MillRequest, mill_cards
from ..object_query import exact_numeric_characteristic
from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap, thaw_value
from ..target_cardinality import (
    ANNOUNCED_TARGET_SET_CAPABILITY,
    AnnouncedTargetCardinality,
    bind_announced_target_schema,
)
from ..zone_transition_model import ZoneTransitionKind
from ..zone_transitions import ZoneTransitionOwner
from .announced_mana_value_target import (
    ANNOUNCED_MANA_VALUE_LIMIT,
    OWN_GRAVEYARD_MANA_VALUE_CAPABILITY,
    bind_announced_mana_value_limit,
    declare_own_graveyard_mana_value_limit,
)
from .graveyard_return_choices import OPERATION as GRAVEYARD_RETURN_CHOICE_OP


MILL_THEN_RETURN_TEMPLATE = "mill-target-player-then-return-own-graveyard-card-v1"
POWER_DAMAGE_THEN_SACRIFICE_TEMPLATE = "target-creature-power-damage-other-then-sacrifice-v1"
SHARED_X_COMMAND_MODAL_TEMPLATE = "shared-x-command-choose-two-modal-v1"
SHARED_X_COMMAND_MODAL_MECHANIC = "shared-x-command-choose-two-modal"
SHARED_X_LOSE_LIFE_MODE = "mode_1"
SHARED_X_REANIMATE_MODE = "mode_2"
SHARED_X_SHRINK_MODE = "mode_3"
SHARED_X_FEAR_MODE = "mode_4"
MODE_TARGET = "target"
MODE_SCALAR_REF = "$target_group.target.0"
MODE_SET_REF = "$target_group.target"

MILL_THEN_RETURN_MECHANICS = (
    "mill",
    "own-graveyard-return-choice",
    "fixed-effect-clause-sequence",
    "cr-115-targets",
)
MILL_THEN_RETURN_DEPENDENCIES = (
    "zone.mill.fixed",
    "zone.return.own_graveyard_choice",
    "resolution.effect_sequence.fixed_clauses",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
)

NONCREATURE_NONLAND_DESTROY_DEPENDENCIES = (
    "permanent.destroy.effect",
    "target.permanent.characteristic_predicate",
    "target.revalidate_resolution",
)

POWER_DAMAGE_THEN_SACRIFICE_MECHANICS = (
    "fixed-creature-power-damage",
    "fixed-effect-clause-sequence",
    "cr-115-targets",
    "cr-120-damage",
)
POWER_DAMAGE_THEN_SACRIFICE_DEPENDENCIES = (
    "damage.amount.positive",
    "damage.creature_power.fixed_interaction",
    "damage.result.multitype_permanent",
    "damage.result.player_life",
    "resolution.effect_sequence.fixed_clauses",
    "target.revalidate_resolution",
)

SHARED_X_COMMAND_DEPENDENCIES = (
    "choice.modal.fixed_nonrepeating",
    DECLARED_AMOUNT_CAPABILITY,
    "life.change.effect",
    OWN_GRAVEYARD_MANA_VALUE_CAPABILITY,
    "zone.reanimate.fixed_target",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "continuous.resolution.fixed_target_characteristic_set",
    ANNOUNCED_TARGET_SET_CAPABILITY,
    "combat.block.fear",
    "target.revalidate_resolution",
)

SUPPORTED_GRAVEYARD_RETURN_TYPES = frozenset(
    {"artifact", "creature", "enchantment", "land", "planeswalker"}
)
_SUPPORTED_TYPES_MAP: dict[str, tuple[str, ...]] = {
    name: (name,) for name in SUPPORTED_GRAVEYARD_RETURN_TYPES
}
_VALID_CARD_TYPES = frozenset(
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
    }
)
_VALID_COLORS = frozenset({"W", "U", "B", "R", "G"})


@dataclass(frozen=True, slots=True)
class MillThenReturnResult:
    """Committed outcome of milling a target player then returning an own graveyard card."""

    milled_refs: tuple[str, ...]
    candidate_refs: tuple[str, ...]
    returned_ref: str | None
    fizzled: bool
    fizzle_reason: str | None = None


@dataclass(frozen=True, slots=True)
class DestroyTargetResult:
    """Committed outcome of destroying a qualified noncreature, nonland permanent."""

    target_ref: str | None
    destroyed: bool
    fizzled: bool
    fizzle_reason: str | None = None


@dataclass(frozen=True, slots=True)
class PowerDamageThenSacrificeResult:
    """Committed outcome of bite damage followed by sacrificing the source creature."""

    fighter_ref: str | None
    recipient_ref: str | None
    damage_dealt: int
    sacrificed: bool
    fizzled: bool
    fizzle_reason: str | None = None


def _canonical_card_types(card_types: Iterable[str]) -> tuple[str, ...]:
    if isinstance(card_types, (str, bytes)) or not isinstance(card_types, Iterable):
        raise ValueError("card_types must be a nonempty iterable of permanent card types")
    normalized = tuple(sorted({str(value).strip().casefold() for value in card_types}))
    if not normalized or not set(normalized).issubset(SUPPORTED_GRAVEYARD_RETURN_TYPES):
        raise ValueError(f"Unsupported graveyard return card types: {card_types!r}")
    return normalized


def _live_battlefield_card(host: Any, ref: str) -> Any | None:
    if type(ref) is not str or not ref:
        return None
    return next(
        (
            card
            for card in host.state.cards.values()
            if card.ref == ref and card.zone == "battlefield" and not card.phased_out
        ),
        None,
    )


def _card_in_zone(host: Any, ref: str, *, zone: str, owner: str | None = None) -> Any | None:
    if type(ref) is not str or not ref:
        return None
    return next(
        (
            card
            for card in host.state.cards.values()
            if card.ref == ref
            and card.zone == zone
            and (owner is None or card.owner == owner)
        ),
        None,
    )


def _has_protection_from_targeting(host: Any, card: Any, *, actor: str) -> bool:
    keywords = _normalized_keywords(host._effective_card_data(card))
    if "shroud" in keywords:
        return True
    if "hexproof" in keywords and card.controller != actor:
        return True
    return False


def _player_has_targeting_protection(host: Any, seat: str, *, actor: str) -> bool:
    player = host.state.players.get(seat)
    if player is None:
        return True
    keywords = {
        str(value).strip().casefold()
        for value in getattr(player, "keywords", ()) or ()
        if str(value).strip()
    }
    if "shroud" in keywords:
        return True
    if "hexproof" in keywords and seat != actor:
        return True
    return False


def _normalized_keywords(data: Mapping[str, Any]) -> frozenset[str]:
    return frozenset(
        str(value).strip().casefold()
        for value in (data.get("keywords") or ())
        if str(value).strip()
    )


def _card_mana_value(host: Any, card: Any, data: Mapping[str, Any] | None = None) -> int | None:
    effective = data if data is not None else host._effective_card_data(card)
    value = effective.get("mana_value")
    if value is None:
        value = exact_numeric_characteristic(card, effective, "mana_value")
    if isinstance(value, bool):
        return None
    if type(value) is int and value >= 0:
        return value
    if type(value) is float and value.is_integer() and value >= 0:
        return int(value)
    return None


# ---------------------------------------------------------------------------
# Leaf 1: Target player mills N cards, then return a matching card from own GY
# ---------------------------------------------------------------------------


def mill_then_return_graveyard_card_target_schema() -> dict[str, Any]:
    return {"zones": ["player"], "categories": ["player"], "count": 1}


def mill_then_return_graveyard_card_effects(
    *,
    count: int = 3,
    card_types: Iterable[str] = ("land",),
) -> tuple[dict[str, Any], dict[str, Any]]:
    if type(count) is not int or not 1 <= count <= 20:
        raise ValueError("Mill count must be an exact integer from 1 through 20")
    canonical = _canonical_card_types(card_types)
    return (
        {"op": "mill", "player": "$target.0", "count": count},
        {
            "op": GRAVEYARD_RETURN_CHOICE_OP,
            "player": "$controller",
            "selection": {
                "schema_version": 1,
                "types_any": list(canonical),
            },
        },
    )


def mill_then_return_graveyard_card_capabilities(
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        not set(MILL_THEN_RETURN_MECHANICS).issubset(mechanics)
        or thaw_value(target_schema) != mill_then_return_graveyard_card_target_schema()
        or not isinstance(effects, (list, tuple))
        or len(effects) != 2
    ):
        return ()
    first, second = thaw_value(effects[0]), thaw_value(effects[1])
    if (
        not isinstance(first, Mapping)
        or set(first) != {"op", "player", "count"}
        or first.get("op") != "mill"
        or first.get("player") != "$target.0"
        or type(first.get("count")) is not int
        or not 1 <= first["count"] <= 20
    ):
        return ()
    if (
        not isinstance(second, Mapping)
        or set(second) != {"op", "player", "selection"}
        or second.get("op") != GRAVEYARD_RETURN_CHOICE_OP
        or second.get("player") != "$controller"
    ):
        return ()
    selection = second.get("selection")
    if (
        not isinstance(selection, Mapping)
        or set(selection) != {"schema_version", "types_any"}
        or type(selection.get("schema_version")) is not int
        or selection["schema_version"] != 1
    ):
        return ()
    try:
        canonical = _canonical_card_types(selection["types_any"])
    except ValueError:
        return ()
    if list(selection["types_any"]) != list(canonical):
        return ()
    return MILL_THEN_RETURN_DEPENDENCIES


def own_graveyard_return_candidates(
    host: Any,
    *,
    owner: str,
    card_types: Iterable[str] = ("land",),
) -> tuple[str, ...]:
    """Return refs of matching cards currently in ``owner``'s graveyard."""
    canonical = set(_canonical_card_types(card_types))
    matches: list[str] = []
    for card in host.state.cards.values():
        if card.zone != "graveyard" or card.owner != owner:
            continue
        data = host._effective_card_data(card)
        types, _, _ = host._type_parts(str(data.get("type_line") or ""))
        if canonical.intersection(types):
            matches.append(card.ref)
    return tuple(matches)


def resolve_mill_then_return_graveyard_card(
    host: Any,
    *,
    actor: str,
    target_player: str,
    count: int = 3,
    card_types: Iterable[str] = ("land",),
    chosen_card_ref: str | None = None,
    reason: str = "mill then return graveyard card",
    ignore_target_protection: bool = False,
) -> MillThenReturnResult:
    """Resolve mill-target-player followed by returning a matching card from own graveyard.

    CR 608.2c / 608.2d / 701.17a: because the graveyard return is untargeted and
    happens after the mill resolves, targeting yourself allows returning a card
    that was just milled into your graveyard (or one already there).
    """
    if type(count) is not int or not 1 <= count <= 20:
        raise ValueError("Mill count must be an exact integer from 1 through 20")
    canonical = _canonical_card_types(card_types)
    if actor not in host.active_seats:
        return MillThenReturnResult((), (), None, True, "inactive_actor")
    if target_player not in host.active_seats:
        return MillThenReturnResult((), (), None, True, "illegal_target_player")
    if not ignore_target_protection and _player_has_targeting_protection(
        host, target_player, actor=actor
    ):
        return MillThenReturnResult((), (), None, True, "target_player_protected")

    mill_result = mill_cards(
        host,
        MillRequest(
            actor=actor,
            player=target_player,
            count=count,
            reason=reason,
        ),
    )
    milled_refs = tuple(mill_result.refs)

    candidates = own_graveyard_return_candidates(
        host, owner=actor, card_types=canonical
    )
    if not candidates:
        return MillThenReturnResult(milled_refs, (), None, False)

    if chosen_card_ref is None:
        selected_ref = candidates[0]
    else:
        if chosen_card_ref not in candidates:
            raise GameRuleError(
                f"Chosen card {chosen_card_ref!r} is not an eligible {canonical} card in {actor}'s graveyard"
            )
        selected_ref = chosen_card_ref

    card = _card_in_zone(host, selected_ref, zone="graveyard", owner=actor)
    if card is None:
        raise GameRuleError(f"Chosen graveyard card {selected_ref!r} is no longer present")
    ZoneTransitionOwner(host).move_card(
        card.object_id,
        "hand",
        reason=reason,
        semantic_events=True,
    )
    return MillThenReturnResult(milled_refs, candidates, selected_ref, False)


# ---------------------------------------------------------------------------
# Leaf 2: Destroy target noncreature, nonland permanent with mana value N or less
# ---------------------------------------------------------------------------


def noncreature_nonland_destroy_target_schema(mana_value_max: int = 2) -> dict[str, Any]:
    if type(mana_value_max) is not int or mana_value_max < 0:
        raise ValueError("mana_value_max must be a nonnegative exact integer")
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "count": 1,
        "types_none": ["creature", "land"],
        "mana_value_max": mana_value_max,
    }


def validate_noncreature_nonland_destroy_target(
    host: Any,
    target_ref: str,
    *,
    mana_value_max: int = 2,
    actor: str | None = None,
) -> bool:
    """True iff ``target_ref`` is a legal noncreature, nonland permanent with MV <= max."""
    if type(mana_value_max) is not int or mana_value_max < 0:
        raise ValueError("mana_value_max must be a nonnegative exact integer")
    card = _live_battlefield_card(host, target_ref)
    if card is None:
        return False
    if actor is not None and _has_protection_from_targeting(host, card, actor=actor):
        return False
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    if "creature" in types or "land" in types:
        return False
    mv = _card_mana_value(host, card, data)
    return mv is not None and mv <= mana_value_max


def resolve_noncreature_nonland_destroy(
    host: Any,
    *,
    actor: str,
    target_ref: str,
    mana_value_max: int = 2,
    reason: str = "destroy noncreature nonland permanent",
) -> DestroyTargetResult:
    """Destroy ``target_ref`` if it remains a legal noncreature, nonland permanent with MV <= max."""
    if not validate_noncreature_nonland_destroy_target(
        host, target_ref, mana_value_max=mana_value_max, actor=actor
    ):
        return DestroyTargetResult(target_ref, False, True, "illegal_target")
    card = _live_battlefield_card(host, target_ref)
    assert card is not None
    data = host._effective_card_data(card)
    if "indestructible" in _normalized_keywords(data):
        return DestroyTargetResult(target_ref, False, False, "indestructible")
    ZoneTransitionOwner(host).move_card(
        card.object_id,
        "graveyard",
        reason=reason,
        semantic_events=True,
        transition_kind=ZoneTransitionKind.ORDINARY,
    )
    return DestroyTargetResult(target_ref, True, False)


# ---------------------------------------------------------------------------
# Leaf 3: Target creature you control deals damage equal to its power to any
#         other target. Then sacrifice it.
# ---------------------------------------------------------------------------


def power_damage_then_sacrifice_target_schema() -> dict[str, Any]:
    return {
        "groups": [
            {
                "id": "fighter",
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "controller_relation": "you",
                "types_any": ["creature"],
                "count": 1,
            },
            {
                "id": "recipient",
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "damageable",
                "count": 1,
                "different_from_groups": ["fighter"],
            },
        ]
    }


def power_damage_then_sacrifice_effects() -> tuple[dict[str, Any], dict[str, Any]]:
    return (
        {
            "op": "creature_power_damage",
            "kind": "bite",
            "source": "$target.0",
            "target": "$target.1",
            "target_must_be_creature": False,
            "source_lki": None,
        },
        {
            "op": "sacrifice_if_present",
            "card": "$target.0",
        },
    )


def power_damage_then_sacrifice_capabilities(
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        not set(POWER_DAMAGE_THEN_SACRIFICE_MECHANICS).issubset(mechanics)
        or thaw_value(target_schema) != power_damage_then_sacrifice_target_schema()
        or not isinstance(effects, (list, tuple))
        or len(effects) != 2
    ):
        return ()
    expected = power_damage_then_sacrifice_effects()
    if thaw_value(effects[0]) != expected[0] or thaw_value(effects[1]) != expected[1]:
        return ()
    return POWER_DAMAGE_THEN_SACRIFICE_DEPENDENCIES


def _is_legal_fighter(host: Any, actor: str, fighter_ref: str) -> Any | None:
    card = _live_battlefield_card(host, fighter_ref)
    if card is None or card.controller != actor:
        return None
    if _has_protection_from_targeting(host, card, actor=actor):
        return None
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    return card if "creature" in types else None


def _is_legal_damageable_recipient(
    host: Any, actor: str, recipient_ref: str, *, fighter_ref: str
) -> tuple[str, Any] | None:
    if not recipient_ref or recipient_ref == fighter_ref:
        return None
    if recipient_ref in host.active_seats:
        if _player_has_targeting_protection(host, recipient_ref, actor=actor):
            return None
        return ("player", recipient_ref)
    card = _live_battlefield_card(host, recipient_ref)
    if card is None or _has_protection_from_targeting(host, card, actor=actor):
        return None
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    if types.intersection({"creature", "planeswalker", "battle"}):
        return ("permanent", card)
    return None


def resolve_power_damage_then_sacrifice(
    host: Any,
    *,
    actor: str,
    fighter_ref: str,
    recipient_ref: str,
    reason: str = "creature power damage then sacrifice",
) -> PowerDamageThenSacrificeResult:
    """Resolve bite damage from ``fighter_ref`` to ``recipient_ref``, then sacrifice fighter.

    CR 115.3: ``recipient_ref`` must be distinct from ``fighter_ref``.
    CR 608.2b:
    - If both targets are illegal, nothing happens (fizzles).
    - If the fighter becomes illegal while the recipient is legal, the fighter
      neither deals damage nor is sacrificed.
    - If the recipient becomes illegal while the fighter is still legal, no
      damage is dealt, then the fighter IS still sacrificed.
    """
    if fighter_ref == recipient_ref:
        raise GameRuleError("Bite-then-sacrifice requires two distinct targets")
    fighter = _is_legal_fighter(host, actor, fighter_ref)
    recipient = _is_legal_damageable_recipient(
        host, actor, recipient_ref, fighter_ref=fighter_ref
    )
    if fighter is None and recipient is None:
        return PowerDamageThenSacrificeResult(
            fighter_ref, recipient_ref, 0, False, True, "all_targets_illegal"
        )
    if fighter is None:
        return PowerDamageThenSacrificeResult(
            fighter_ref, recipient_ref, 0, False, True, "fighter_illegal"
        )

    damage_dealt = 0
    if recipient is not None:
        data = host._effective_card_data(fighter)
        power = exact_numeric_characteristic(fighter, data, "power")
        amount = power if type(power) is int and power > 0 else 0
        if amount > 0:
            proposal = damage_proposal(
                host,
                proposal_id=f"bite-then-sac:{host.state.revision}:{fighter.object_id}",
                actor=actor,
                source_ref=fighter.ref,
                target=recipient_ref,
                amount=amount,
                combat=False,
                reason=reason,
            )
            resolve_damage_batch(host, (proposal,))
            damage_dealt = amount

    live_fighter = _live_battlefield_card(host, fighter.ref)
    sacrificed = False
    if live_fighter is not None:
        ZoneTransitionOwner(host).move_card(
            live_fighter.object_id,
            "graveyard",
            reason=reason,
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        sacrificed = True
    return PowerDamageThenSacrificeResult(
        fighter_ref, recipient_ref, damage_dealt, sacrificed, False
    )


# ---------------------------------------------------------------------------
# Leaves 4, 5, 6 (+ shrink -X/-X): Shared-X Choose-Two Command Modal
# ---------------------------------------------------------------------------


def _mode_entry(target: Mapping[str, Any], effects: Sequence[Mapping[str, Any]], mechanics: Sequence[str]) -> dict[str, Any]:
    return {
        "group_scope": "mode",
        "groups": [{"id": MODE_TARGET, **deepcopy_plain(target)}],
        "effects": [deepcopy_plain(effect) for effect in effects],
        "mechanics": list(mechanics),
    }


def deepcopy_plain(value: Any) -> Any:
    return thaw_value(FrozenMap(value)) if isinstance(value, Mapping) else value


def shared_x_command_modal_schema() -> dict[str, Any]:
    """Return the closed 4-mode choose-two shared-X command modal schema."""
    amount = CastXAmountSpec().to_dict()
    neg_amount = CastXAmountSpec(coefficient=-1, schema_version=1).to_dict()
    own_gy_creature = declare_own_graveyard_mana_value_limit(
        {
            "zones": ["graveyard"],
            "categories": ["card"],
            "owner_relation": "you",
            "types_any": ["creature"],
            "count": 1,
            "mana_value_max": 0,
        }
    )
    fear_creatures = {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "count_parameter": AnnouncedTargetCardinality(selection="up_to").to_dict(),
    }
    return {
        "mode_count": 2,
        "min_modes": 2,
        "max_modes": 2,
        "modes": {
            SHARED_X_LOSE_LIFE_MODE: _mode_entry(
                {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1},
                [{"op": "lose_life", "player": MODE_SCALAR_REF, "amount": amount}],
                ["declared-effect-amount", "cr-119-life", "cr-115-targets"],
            ),
            SHARED_X_REANIMATE_MODE: _mode_entry(
                own_gy_creature,
                [{"op": "reanimate", "card": MODE_SCALAR_REF, "controller": "$controller", "tapped": False}],
                ["fixed-target-reanimation", "cr-115-targets"],
            ),
            SHARED_X_SHRINK_MODE: _mode_entry(
                {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1},
                [
                    {
                        "op": "modify_stats_until_end_of_turn",
                        "card": MODE_SCALAR_REF,
                        "power": neg_amount,
                        "toughness": neg_amount,
                    }
                ],
                ["declared-effect-amount", "cr-611-continuous-effects", "cr-115-targets"],
            ),
            SHARED_X_FEAR_MODE: _mode_entry(
                fear_creatures,
                [
                    {
                        "op": "apply_source_characteristics_until_end_of_turn",
                        "schema_version": 6,
                        "cards": MODE_SET_REF,
                        "maximum_targets": amount,
                        "power": 0,
                        "toughness": 0,
                        "keywords": ["Fear"],
                        "announced_target_count": True,
                    }
                ],
                [
                    "cr-611-continuous-effects",
                    "cr-115-targets",
                    "fear",
                    "mana-announced-target-set",
                    SHARED_X_COMMAND_MODAL_MECHANIC,
                ],
            ),
        },
    }


def uses_shared_x_command_modal(schema: Any) -> bool:
    modes = schema.get("modes") if isinstance(schema, Mapping) else None
    if not isinstance(modes, Mapping):
        return False
    return any(
        isinstance(mode, Mapping)
        and isinstance(mode.get("mechanics"), (list, tuple))
        and SHARED_X_COMMAND_MODAL_MECHANIC in mode["mechanics"]
        for mode in modes.values()
    )


def validate_shared_x_command_modal_schema(schema: Mapping[str, Any]) -> None:
    expected = shared_x_command_modal_schema()
    if (
        not isinstance(schema, Mapping)
        or tuple(schema.get("modes", ())) != tuple(expected["modes"])
        or FrozenMap(schema) != FrozenMap(expected)
    ):
        raise ValueError(
            "Shared-X choose-two command modal requires its exact closed four-mode schema"
        )
    for field in ("mode_count", "min_modes", "max_modes"):
        if type(schema[field]) is not int:
            raise ValueError("Shared-X command modal requires exact integer mode bounds")
    reanimate_group = dict(schema["modes"][SHARED_X_REANIMATE_MODE]["groups"][0])
    reanimate_group.pop("id", None)
    if ANNOUNCED_MANA_VALUE_LIMIT not in reanimate_group:
        raise ValueError("Reanimate mode requires an announced own-graveyard mana-value limit")
    bind_announced_mana_value_limit(reanimate_group, 0)
    fear_mode = schema["modes"][SHARED_X_FEAR_MODE]
    AnnouncedTargetCardinality.from_dict(fear_mode["groups"][0]["count_parameter"])
    CastXAmountSpec.from_dict(fear_mode["effects"][0]["maximum_targets"])
    if fear_mode["effects"][0]["announced_target_count"] is not True:
        raise ValueError("Fear mode requires announced_target_count=True")


def bind_shared_x_command_modal_targets(
    schema: Mapping[str, Any],
    declared_x: int | None,
) -> dict[str, Any]:
    """Bind announced X into the reanimate MV limit and up-to-X fear target cap."""
    validate_shared_x_command_modal_schema(schema)
    x = 0 if declared_x is None else declared_x
    if type(x) is not int or x < 0:
        raise ValueError("Announced X must be a nonnegative exact integer")
    bound = thaw_value(FrozenMap(schema))
    modes = bound["modes"]
    reanimate_group = dict(modes[SHARED_X_REANIMATE_MODE]["groups"][0])
    group_id = reanimate_group.pop("id")
    modes[SHARED_X_REANIMATE_MODE]["groups"][0] = {
        "id": group_id,
        **bind_announced_mana_value_limit(reanimate_group, x),
    }
    modes[SHARED_X_FEAR_MODE]["groups"][0] = bind_announced_target_schema(
        modes[SHARED_X_FEAR_MODE]["groups"][0], x
    )
    return bound


def shared_x_command_modal_capabilities(schema: Mapping[str, Any]) -> tuple[str, ...]:
    validate_shared_x_command_modal_schema(schema)
    return SHARED_X_COMMAND_DEPENDENCIES


def validate_own_graveyard_reanimate_target(
    host: Any,
    *,
    actor: str,
    target_ref: str,
    announced_x: int,
) -> bool:
    """True iff ``target_ref`` is a creature card in ``actor``'s graveyard with MV <= X."""
    if type(announced_x) is not int or announced_x < 0:
        raise ValueError("announced_x must be a nonnegative exact integer")
    card = _card_in_zone(host, target_ref, zone="graveyard", owner=actor)
    if card is None:
        return False
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    if "creature" not in types:
        return False
    mv = _card_mana_value(host, card, data)
    return mv is not None and mv <= announced_x


def combatant_evasion_snapshot(host: Any, card: Any) -> CombatantEvasionCharacteristics:
    """Build a canonical evasion snapshot from a live permanent's effective data."""
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    card_types = frozenset(t.casefold() for t in types if t.casefold() in _VALID_CARD_TYPES)
    colors = frozenset(
        str(c).upper() for c in (data.get("colors") or ()) if str(c).upper() in _VALID_COLORS
    )
    keywords = _normalized_keywords(data)
    power = exact_numeric_characteristic(card, data, "power")
    return CombatantEvasionCharacteristics(
        keywords=keywords,
        colors=colors,
        card_types=card_types,
        power=power if type(power) is int else None,
    )


def can_block_fear_attacker(
    host: Any,
    attacker: Any,
    blocker: Any,
    defending_land_types: frozenset[str] = frozenset(),
) -> CombatEvasionVerdict:
    """Evaluate blocking legality using canonical ``quorune.combat_evasion``.

    CR 702.36a: A creature with fear can't be blocked except by artifact
    creatures and/or black creatures.
    """
    return combat_evasion_verdict(
        combatant_evasion_snapshot(host, attacker),
        combatant_evasion_snapshot(host, blocker),
        defending_land_types,
    )


__all__ = [
    "DestroyTargetResult",
    "MILL_THEN_RETURN_DEPENDENCIES",
    "MILL_THEN_RETURN_MECHANICS",
    "MILL_THEN_RETURN_TEMPLATE",
    "MillThenReturnResult",
    "NONCREATURE_NONLAND_DESTROY_DEPENDENCIES",
    "POWER_DAMAGE_THEN_SACRIFICE_DEPENDENCIES",
    "POWER_DAMAGE_THEN_SACRIFICE_MECHANICS",
    "POWER_DAMAGE_THEN_SACRIFICE_TEMPLATE",
    "PowerDamageThenSacrificeResult",
    "SHARED_X_COMMAND_DEPENDENCIES",
    "SHARED_X_COMMAND_MODAL_MECHANIC",
    "SHARED_X_COMMAND_MODAL_TEMPLATE",
    "SHARED_X_FEAR_MODE",
    "SHARED_X_LOSE_LIFE_MODE",
    "SHARED_X_REANIMATE_MODE",
    "SHARED_X_SHRINK_MODE",
    "bind_shared_x_command_modal_targets",
    "can_block_fear_attacker",
    "combatant_evasion_snapshot",
    "mill_then_return_graveyard_card_capabilities",
    "mill_then_return_graveyard_card_effects",
    "mill_then_return_graveyard_card_target_schema",
    "noncreature_nonland_destroy_target_schema",
    "own_graveyard_return_candidates",
    "power_damage_then_sacrifice_capabilities",
    "power_damage_then_sacrifice_effects",
    "power_damage_then_sacrifice_target_schema",
    "resolve_mill_then_return_graveyard_card",
    "resolve_noncreature_nonland_destroy",
    "resolve_power_damage_then_sacrifice",
    "shared_x_command_modal_capabilities",
    "shared_x_command_modal_schema",
    "uses_shared_x_command_modal",
    "validate_noncreature_nonland_destroy_target",
    "validate_own_graveyard_reanimate_target",
    "validate_shared_x_command_modal_schema",
]
