"""Neutral runtime and capability owners for equipped-creature combat-damage triggers.

CR 113.7a, 120.1, 121.1, 122.1a, 301.5a, 400.7, 510.2, 601.2, 603.2, 603.3,
608.2c, 608.2h, 609.4, 701.9, 701.50a-c:

1. ``Whenever equipped creature deals combat damage to a player, it connives X,
   where X is the amount of damage it dealt to that player.``
   - Triggers on ``damage.dealt`` with ``equipped_player_combat_damage_condition``.
   - Uses ``ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT)`` for ``X``.
   - Resolves by binding the equipped creature's current or retained last-known
     identity and controller into a native ``connive`` instruction
     (``FixedConniveSpec(count=X)``). If the equipped creature has already left
     the battlefield or phased out, it still connives: its controller draws X
     cards and discards X cards, no +1/+1 counters are placed, and connive
     triggers still observe the retained creature identity.

2. ``Whenever equipped creature deals combat damage to a player, you may cast a
   creature spell from that player's graveyard this turn, and you may spend mana
   as though it were mana of any color to cast that spell.``
   - Triggers on ``damage.dealt`` with ``equipped_player_combat_damage_condition``.
   - Resolves without choosing a card on resolution; records a turn-scoped,
     single-use graveyard cast permission for ``controller`` over
     ``damaged_player``'s graveyard limited to creature spells, with
     ``spend_mana_as_any_color = True``.
   - Honors normal timing permissions, all costs (including additional costs),
     alternative costs, and multiplayer leave-game cleanup.

Zero new capability IDs required: both shapes reuse trusted capabilities across
``traditional``, ``commander_duel``, and ``commander_review``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..connive import (
    CONNIVE_CAPABILITY,
    CONNIVE_MECHANIC,
    CONNIVE_OPERATION,
    ConnivingObject,
    FixedConniveSpec,
    connive_effect,
)
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..scalar_effect_amount_model import (
    SCALAR_AMOUNT_CAPABILITY,
    SCALAR_AMOUNT_MECHANIC,
    ScalarAmountOrigin,
    ScalarEffectAmountSpec,
)
from .effect_shape_walkers import contains_nested_key
from .equipped_combat_subtype_deathtouch import (
    ACTIVE_ZONE,
    COMBAT_DAMAGE_EVENT,
    COMBAT_DAMAGE_VARIANT,
)


def equipped_player_combat_damage_condition() -> dict[str, Any]:
    """Return the exact 3-leaf condition emitted by ``fixed_public_event_binding_spec``."""
    return {
        "all": [
            {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
        ]
    }


# ---------------------------------------------------------------------------
# Owner 1: Equipped creature deals combat damage -> it connives X
# ---------------------------------------------------------------------------

CONNIVE_X_TEMPLATE = "equipped-combat-damage-connive-x-v1"
CONNIVE_X_OPERATION = "equipped_combat_damage_connive_x"
CONNIVE_X_FIELD = "equipped_combat_damage_connive_x_version"
CONNIVE_X_VERSION = 1
CONNIVE_X_MECHANIC = "equipped-combat-damage-connive-x"

CONNIVE_X_CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    CONNIVE_MECHANIC,
    SCALAR_AMOUNT_MECHANIC,
    CONNIVE_X_MECHANIC,
)

CONNIVE_X_DEPENDENCIES: tuple[str, ...] = (
    "attachment.reference.current_or_lki",
    CONNIVE_CAPABILITY,
    SCALAR_AMOUNT_CAPABILITY,
    "trigger.effect.fixed_event",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)

_ALLOWED_CONNIVE_X_KEYS = frozenset(
    {"op", "card", "controller", "amount", CONNIVE_X_FIELD}
)
_DISALLOWED_COVERAGE = frozenset({"one_or_more_event_batch", "intervening_condition"})


# ---------------------------------------------------------------------------
# Owner 2: Equipped creature deals combat damage -> cast creature from graveyard
# ---------------------------------------------------------------------------

GY_CAST_TEMPLATE = "equipped-combat-damage-damaged-player-gy-cast-v1"
GY_CAST_OPERATION = "grant_damaged_player_graveyard_creature_cast"
GY_CAST_FIELD = "equipped_combat_damage_gy_cast_version"
GY_CAST_VERSION = 1
GY_CAST_MECHANIC = "equipped-combat-damage-graveyard-creature-cast"
GY_CAST_STATE_ANNOTATION = "equipped_combat_damage_gy_cast_grants"
ANY_COLOR_SPENDING_CAPABILITY = "mana.spending.any_color_all_players"

GY_CAST_CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    GY_CAST_MECHANIC,
)

GY_CAST_DEPENDENCIES: tuple[str, ...] = (
    "attachment.reference.current_or_lki",
    ANY_COLOR_SPENDING_CAPABILITY,
    "trigger.effect.fixed_event",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)

_ALLOWED_GY_CAST_KEYS = frozenset(
    {
        "op",
        "player",
        "target_player",
        "card_types_any",
        "duration",
        "spend_mana_as_any_color",
        GY_CAST_FIELD,
    }
)


@dataclass(frozen=True, slots=True)
class DamagedPlayerGraveyardCastGrant:
    """Closed turn-scoped single-use graveyard cast permission record."""

    permission_id: str
    controller: str
    graveyard_owner: str
    turn_sequence: int
    source_ref: str
    spend_mana_as_any_color: bool = True
    card_types_any: tuple[str, ...] = ("creature",)
    used: bool = False
    schema_version: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "permission_id": self.permission_id,
            "controller": self.controller,
            "graveyard_owner": self.graveyard_owner,
            "card_types_any": list(self.card_types_any),
            "duration": "this_turn",
            "spend_mana_as_any_color": self.spend_mana_as_any_color,
            "turn_sequence": self.turn_sequence,
            "source_ref": self.source_ref,
            "used": self.used,
        }


# ---------------------------------------------------------------------------
# Owner 1 builders, validators, and resolution helper
# ---------------------------------------------------------------------------


def equipped_connive_x_effect() -> dict[str, Any]:
    """Build the closed equipped-creature combat-damage connive X instruction."""
    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict()
    return {
        "op": CONNIVE_X_OPERATION,
        "card": "$event.source_object",
        "controller": "$controller",
        "amount": amount,
        CONNIVE_X_FIELD: CONNIVE_X_VERSION,
    }


def _matches_connive_x_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_CONNIVE_X_KEYS:
        return False
    version = raw.get(CONNIVE_X_FIELD)
    if type(version) is not int or version != CONNIVE_X_VERSION:
        return False
    return dict(raw) == equipped_connive_x_effect()


def equipped_connive_x_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused capability dependencies iff the connive-X node shape matches."""
    if (
        target_schema is not None
        or cost_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    if not _matches_connive_x_effect(effects[0]):
        return ()
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if not set(CONNIVE_X_CORE_MECHANICS).issubset(mechanics):
        return ()
    return CONNIVE_X_DEPENDENCIES


def equipped_connive_x_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled program and return its reused connive-X dependencies."""
    coverage = tuple(getattr(program, "coverage", ()))
    effects = getattr(program, "effects", ())
    if CONNIVE_X_MECHANIC not in coverage and not contains_nested_key(effects, CONNIVE_X_FIELD):
        return ()
    if set(coverage) & _DISALLOWED_COVERAGE:
        raise ValueError("Equipped combat-damage connive X rejects batch or intervening conditions.")
    if (
        getattr(program, "active_zone", None) != ACTIVE_ZONE
        or getattr(program, "event", None) != COMBAT_DAMAGE_EVENT
        or getattr(program, "provenance", {}).get("template_id") != CONNIVE_X_TEMPLATE
        or getattr(program, "provenance", {}).get("granted_only")
        or thaw_value(getattr(program, "event_condition", None))
        != equipped_player_combat_damage_condition()
    ):
        raise ValueError("Equipped combat-damage connive X requires its exact event condition.")
    required = equipped_connive_x_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=coverage,
        cost_schema=getattr(program, "cost_schema", None),
    )
    if not required or not set(required) <= set(getattr(program, "capability_dependencies", ())):
        raise ValueError("Equipped combat-damage connive X is missing required capabilities.")
    return required


def _resolve_event_damage_amount(item: Any) -> int:
    context = getattr(item, "context", None)
    if not isinstance(context, Mapping):
        raise GameRuleError("Equipped combat-damage connive X requires trigger event context.")
    raw_amount = context.get("amount", context.get("event_amount"))
    if isinstance(raw_amount, bool) or type(raw_amount) is not int or raw_amount < 0:
        raise GameRuleError("Equipped combat-damage connive X requires a non-negative integer amount.")
    return raw_amount


def _resolve_conniving_creature(host: Any, item: Any) -> ConnivingObject:
    """Resolve current incarnation of the equipped creature, or retained LKI after departure."""
    context = getattr(item, "context", None) or {}
    cards = host.state.cards
    source_ref = context.get("event_source_object") or context.get("source_object")
    if type(source_ref) is not str or not source_ref:
        source_ref = context.get("attached_to_ref") or context.get("source")
    expected_incarnation = context.get("event_source_logical_object_id") or context.get(
        "source_event_logical_object_id"
    )
    if expected_incarnation is None and type(context.get("source_identity_key")) is str:
        expected_incarnation = context["source_identity_key"].split("|", 1)[0]
    card = next((c for c in cards.values() if c.ref == source_ref), None) if source_ref else None
    if (
        card is not None
        and card.zone == "battlefield"
        and not getattr(card, "phased_out", False)
        and (expected_incarnation is None or card.logical_object_id == expected_incarnation)
    ):
        return ConnivingObject(
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            ref=card.ref,
            controller=card.controller,
        )
    retained = context.get("connive_source_lki")
    if retained is not None:
        return ConnivingObject.from_dict(retained)
    if card is not None and type(expected_incarnation) is str and expected_incarnation:
        fallback_controller = context.get("event_source_controller") or context.get("source_controller") or card.controller
        return ConnivingObject(
            object_id=card.object_id,
            logical_object_id=expected_incarnation,
            ref=card.ref,
            controller=fallback_controller,
        )
    raise GameRuleError("Equipped combat-damage connive X lacks creature identity or LKI.")


def prepare_equipped_connive_x_instruction(
    host: Any,
    item: Any,
    effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Expand an equipped combat-damage connive X effect into a native connive instruction.

    Returns ``None`` when committed combat damage is 0 (no draw, discard,
    counter placement, or connive event occurs).
    """
    if not _matches_connive_x_effect(effect):
        raise GameRuleError("Invalid equipped combat-damage connive X effect payload.")
    amount = _resolve_event_damage_amount(item)
    if amount == 0:
        return None
    if amount > 20:
        raise GameRuleError("Connive X exceeds fixed connive bound of 20 cards.")
    conniver = _resolve_conniving_creature(host, item)
    card = host.state.cards.get(conniver.object_id)
    if card is not None and isinstance(getattr(item, "context", None), dict):
        from .connive_type_facts import begin as begin_connive_type_snapshot

        begin_connive_type_snapshot(host, item, conniver, card)
    instruction = connive_effect(
        FixedConniveSpec(count=amount),
        card=conniver.ref,
        player=conniver.controller,
    )
    return {
        **instruction,
        "_connive_stage": "draw",
        "_conniver": conniver.to_dict(),
    }


def apply_equipped_connive_x_departure(host: Any, card: Any) -> None:
    """Preserve LKI for stacked equipped-creature connive X triggers before departure."""
    for item in host.state.stack:
        context = getattr(item, "context", None)
        if not isinstance(context, dict):
            continue
        program = host.semantics.get(getattr(item, "semantic_key", None))
        if program is None or CONNIVE_X_MECHANIC not in getattr(program, "coverage", ()):
            continue
        source_ref = context.get("event_source_object") or context.get("source_object") or context.get("source")
        if source_ref == card.ref:
            context.setdefault(
                "connive_source_lki",
                ConnivingObject(
                    object_id=card.object_id,
                    logical_object_id=card.logical_object_id,
                    ref=card.ref,
                    controller=card.controller,
                ).to_dict(),
            )


# ---------------------------------------------------------------------------
# Owner 2 builders, validators, and turn-scoped graveyard cast helpers
# ---------------------------------------------------------------------------


def equipped_gy_cast_effect() -> dict[str, Any]:
    """Build the closed damaged-player graveyard creature cast permission effect."""
    return {
        "op": GY_CAST_OPERATION,
        "player": "$controller",
        "target_player": "$event.target_player",
        "card_types_any": ["creature"],
        "duration": "this_turn",
        "spend_mana_as_any_color": True,
        GY_CAST_FIELD: GY_CAST_VERSION,
    }


def _matches_gy_cast_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_GY_CAST_KEYS:
        return False
    version = raw.get(GY_CAST_FIELD)
    if type(version) is not int or version != GY_CAST_VERSION:
        return False
    return dict(raw) == equipped_gy_cast_effect()


def equipped_gy_cast_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused capability dependencies iff the graveyard cast node shape matches."""
    if (
        target_schema is not None
        or cost_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    if not _matches_gy_cast_effect(effects[0]):
        return ()
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if not set(GY_CAST_CORE_MECHANICS).issubset(mechanics):
        return ()
    return GY_CAST_DEPENDENCIES


def equipped_gy_cast_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled program and return its reused graveyard cast dependencies."""
    coverage = tuple(getattr(program, "coverage", ()))
    effects = getattr(program, "effects", ())
    if GY_CAST_MECHANIC not in coverage and not contains_nested_key(effects, GY_CAST_FIELD):
        return ()
    if set(coverage) & _DISALLOWED_COVERAGE:
        raise ValueError("Equipped combat-damage graveyard cast rejects batch or intervening conditions.")
    if (
        getattr(program, "active_zone", None) != ACTIVE_ZONE
        or getattr(program, "event", None) != COMBAT_DAMAGE_EVENT
        or getattr(program, "provenance", {}).get("template_id") != GY_CAST_TEMPLATE
        or getattr(program, "provenance", {}).get("granted_only")
        or thaw_value(getattr(program, "event_condition", None))
        != equipped_player_combat_damage_condition()
    ):
        raise ValueError("Equipped combat-damage graveyard cast requires its exact event condition.")
    required = equipped_gy_cast_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=coverage,
        cost_schema=getattr(program, "cost_schema", None),
    )
    if not required or not set(required) <= set(getattr(program, "capability_dependencies", ())):
        raise ValueError("Equipped combat-damage graveyard cast is missing required capabilities.")
    return required


def _grants_list(state: Any) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if annotations is None:
        raise GameRuleError("Game state lacks annotations storage for graveyard cast grants.")
    existing = annotations.get(GY_CAST_STATE_ANNOTATION)
    if existing is None:
        return []
    return list(existing)


def grant_damaged_player_graveyard_creature_cast(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    damaged_player: str,
    source_ref: str,
) -> DamagedPlayerGraveyardCastGrant:
    """Record a turn-scoped single-use creature graveyard cast permission.

    No card is chosen during resolution (Ruling 2020-09-25).
    """
    if not _matches_gy_cast_effect(effect):
        raise GameRuleError("Invalid equipped combat-damage graveyard cast effect payload.")
    players = host.state.players
    if actor not in players or not players[actor].in_game:
        raise GameRuleError("Graveyard cast permission requires an in-game controller.")
    if damaged_player not in players or not players[damaged_player].in_game:
        raise GameRuleError("Graveyard cast permission requires an in-game damaged player.")
    grants = _grants_list(host.state)
    turn_sequence = host.state.turn_sequence
    permission_id = f"eq-gy-cast-{turn_sequence}-{len(grants) + 1}"
    grant = DamagedPlayerGraveyardCastGrant(
        permission_id=permission_id,
        controller=actor,
        graveyard_owner=damaged_player,
        turn_sequence=turn_sequence,
        source_ref=source_ref,
    )
    grants.append(grant.to_dict())
    host.state.annotations[GY_CAST_STATE_ANNOTATION] = grants
    return grant


def active_damaged_player_graveyard_cast_grant(
    state: Any,
    *,
    actor: str,
    card: Any,
    card_types: Iterable[str] | None = None,
) -> dict[str, Any] | None:
    """Return the first live, unused grant permitting ``actor`` to cast ``card``."""
    if (
        getattr(card, "zone", None) != "graveyard"
        or getattr(card, "face_down", False)
        or not getattr(card, "is_card_object", True)
    ):
        return None
    players = getattr(state, "players", {})
    owner = getattr(card, "owner", None)
    if (
        actor not in players
        or not players[actor].in_game
        or owner not in players
        or not players[owner].in_game
    ):
        return None
    raw_types = card_types if card_types is not None else getattr(card, "types", ())
    normalized_types = {str(t).casefold() for t in raw_types}
    if "creature" not in normalized_types:
        return None
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, Mapping):
        return None
    turn_sequence = getattr(state, "turn_sequence", None)
    for entry in annotations.get(GY_CAST_STATE_ANNOTATION, ()):
        if (
            isinstance(entry, Mapping)
            and entry.get("schema_version") == 1
            and entry.get("controller") == actor
            and entry.get("graveyard_owner") == owner
            and entry.get("turn_sequence") == turn_sequence
            and entry.get("used") is False
            and entry.get("duration") == "this_turn"
        ):
            return dict(entry)
    return None


def consume_damaged_player_graveyard_cast_grant(
    state: Any,
    permission_id: str,
    *,
    actor: str,
) -> dict[str, Any]:
    """Mark one matching turn-scoped graveyard cast permission as consumed."""
    grants = _grants_list(state)
    turn_sequence = getattr(state, "turn_sequence", None)
    for idx, entry in enumerate(grants):
        if (
            entry.get("permission_id") == permission_id
            and entry.get("controller") == actor
            and entry.get("turn_sequence") == turn_sequence
            and entry.get("used") is False
        ):
            updated = {**dict(entry), "used": True}
            grants[idx] = updated
            state.annotations[GY_CAST_STATE_ANNOTATION] = grants
            return updated
    raise GameRuleError(f"Graveyard cast permission {permission_id!r} is unavailable or already used.")


def damaged_player_gy_cast_allows_any_color(
    state: Any,
    *,
    actor: str,
    permission_id: str | None,
) -> bool:
    """Return True if ``permission_id`` grants spending mana as any color for ``actor``."""
    if not permission_id:
        return False
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, Mapping):
        return False
    turn_sequence = getattr(state, "turn_sequence", None)
    for entry in annotations.get(GY_CAST_STATE_ANNOTATION, ()):
        if (
            isinstance(entry, Mapping)
            and entry.get("permission_id") == permission_id
            and entry.get("controller") == actor
            and entry.get("turn_sequence") == turn_sequence
            and entry.get("spend_mana_as_any_color") is True
        ):
            return True
    return False


__all__ = [
    "ACTIVE_ZONE",
    "ANY_COLOR_SPENDING_CAPABILITY",
    "COMBAT_DAMAGE_EVENT",
    "COMBAT_DAMAGE_VARIANT",
    "CONNIVE_OPERATION",
    "CONNIVE_X_CORE_MECHANICS",
    "CONNIVE_X_DEPENDENCIES",
    "CONNIVE_X_FIELD",
    "CONNIVE_X_MECHANIC",
    "CONNIVE_X_OPERATION",
    "CONNIVE_X_TEMPLATE",
    "CONNIVE_X_VERSION",
    "DamagedPlayerGraveyardCastGrant",
    "GY_CAST_CORE_MECHANICS",
    "GY_CAST_DEPENDENCIES",
    "GY_CAST_FIELD",
    "GY_CAST_MECHANIC",
    "GY_CAST_OPERATION",
    "GY_CAST_STATE_ANNOTATION",
    "GY_CAST_TEMPLATE",
    "GY_CAST_VERSION",
    "active_damaged_player_graveyard_cast_grant",
    "apply_equipped_connive_x_departure",
    "consume_damaged_player_graveyard_cast_grant",
    "damaged_player_gy_cast_allows_any_color",
    "equipped_connive_x_effect",
    "equipped_connive_x_node_capabilities",
    "equipped_connive_x_program_dependencies",
    "equipped_gy_cast_effect",
    "equipped_gy_cast_node_capabilities",
    "equipped_gy_cast_program_dependencies",
    "grant_damaged_player_graveyard_creature_cast",
    "prepare_equipped_connive_x_instruction",
]
