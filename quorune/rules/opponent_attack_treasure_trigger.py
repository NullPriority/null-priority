"""Neutral owner for direct player-attacks-opponent Treasure triggers.

CR 102.2, 102.3, 111.1, 111.10a, 508.3d, 508.4, 603.2, 603.3a, 608.2c, 614.1:
"Whenever a player attacks one or more of your opponents, that attacking
player creates a Treasure token."

Semantic contract:
- Triggers on ``combat.player_attacked`` (``DIRECT_PLAYER_ATTACK_EVENT``) when
  the defending player is an opponent of the trigger source's controller
  (``TeamLedger.are_opponents``; handles FFA and team games, excludes self and
  teammates, and excludes planeswalker/battle recipients because
  ``direct_player_attack_facts`` emits only for ``AttackRecipientKind.PLAYER``).
- Coalesced per ``(source, ability, attacking_player)`` within one declare
  attackers step via ``one_or_more_event_batch`` so attacking two or more
  opponents simultaneously still creates exactly one Treasure token for that
  attacking player, while distinct attacking players in a shared combat step
  each receive their own trigger.
- Applies when the trigger's own controller attacks one or more opponents too.
- On resolution, binds to the canonical ``treasure_token_effect(1)`` with
  ``controller`` set to the attacking player and NO custom runtime field, so
  token creation flows through ``host.create_token`` with all active token
  replacements preserved (including additional-Treasure replacements for the
  controller).
- No intervening condition and no "still attacking" recheck at resolution:
  if the attacking player is still in the game, they create the Treasure token
  even if the source permanent or defending player has left. If the attacking
  player has left the game, resolution returns ``None``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import (
    DIRECT_PLAYER_ATTACK_CAPABILITY,
    DIRECT_PLAYER_ATTACK_EVENT,
    direct_player_attack_condition,
)
from ..attack_recipient_model import AttackRecipientKind
from ..errors import GameRuleError
from ..fixed_token_production import (
    FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
    treasure_token_effect,
)
from ..replacement.immutable import thaw_value
from ..team import TeamLedger
from .effect_shape_walkers import contains_nested_key
from .rdup_5_common import is_closed_native_program


EVENT = DIRECT_PLAYER_ATTACK_EVENT
ACTIVE_ZONE = "battlefield"
VARIANT = "any_player_attacks_opponent"
TEMPLATE = "opponent-attack-treasure-trigger-v1"
MECHANIC = "opponent-attack-treasure-trigger"
FIELD = "opponent_attack_treasure_token_version"
CAPABILITY = "token.creation.opponent_attack_treasure"
ONE_OR_MORE_COVERAGE = "one_or_more_event_batch"
TOKEN_DEFINITION_CAPABILITY = "token.creation.fixed_definition"
MANA_ACTIVATED_CAPABILITY = "mana.activated.fixed_output"
FIXED_EVENT_CAPABILITY = "trigger.effect.fixed_event"
APNAP_CAPABILITY = "trigger.placement.apnap"

CORE_MECHANICS: tuple[str, ...] = (
    "cr-111-tokens",
    FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
    "fixed-named-token",
    MECHANIC,
)

REQUIRED_COVERAGE: frozenset[str] = frozenset(
    {
        CURRENT_ABILITY_FRAGMENT_COVERAGE,
        ONE_OR_MORE_COVERAGE,
    }
)

_DISALLOWED_COVERAGE: frozenset[str] = frozenset({"intervening_condition"})

# New capability ``token.creation.opponent_attack_treasure`` owns the
# attacking-player Treasure creation binding and one-or-more player coalescing;
# all other dependencies reuse existing trusted capabilities.
DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY,
    TOKEN_DEFINITION_CAPABILITY,
    MANA_ACTIVATED_CAPABILITY,
    FIXED_EVENT_CAPABILITY,
    DIRECT_PLAYER_ATTACK_CAPABILITY,
    APNAP_CAPABILITY,
)

_EXPECTED_EFFECT_KEYS = frozenset(
    {"op", "controller", "name", "quantity", "characteristics", FIELD}
)


@dataclass(frozen=True, slots=True)
class OpponentAttackTreasureResult:
    """Outcome of committing one resolved attacking-player Treasure creation."""

    trigger_controller: str
    attacking_player: str
    defender: str
    created: tuple[Any, ...]


def opponent_attack_treasure_condition() -> dict[str, Any]:
    """Return the closed ``defender_is_source_opponent`` event condition."""
    return direct_player_attack_condition(VARIANT)


def opponent_attack_treasure_effect() -> dict[str, Any]:
    """Return the canonical attacking-player Treasure creation effect dict."""
    base = treasure_token_effect(1)
    return {
        "op": base["op"],
        "controller": "$context.player",
        "name": base["name"],
        "quantity": base["quantity"],
        "characteristics": thaw_value(base["characteristics"]),
        FIELD: 1,
    }


def _matches_exact_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _EXPECTED_EFFECT_KEYS
        or type(raw.get("quantity")) is not int
        or raw.get("quantity") != 1
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != 1
        or raw.get("controller") != "$context.player"
    ):
        return False
    return raw == opponent_attack_treasure_effect()


def _matches_condition(condition: Any) -> bool:
    if not isinstance(condition, Mapping):
        return False
    try:
        return thaw_value(condition) == opponent_attack_treasure_condition()
    except (TypeError, ValueError):
        return False


def opponent_attack_treasure_closure(effect: Any) -> tuple[tuple[str, ...], frozenset[str]]:
    """Independently verify the Treasure effect closure and return deps + mechanics."""
    from .token_creation_capability_shapes import _fixed_token_effect_closure

    if not _matches_exact_effect(effect):
        raise ValueError(
            "Opponent-attack Treasure trigger requires one exact attacking-player "
            "Treasure token creation effect"
        )
    thawed = thaw_value(effect)
    fixed = {
        "op": "create_token",
        "controller": "$controller",
        "name": thawed["name"],
        "quantity": thawed["quantity"],
        "characteristics": thawed["characteristics"],
    }
    closed = _fixed_token_effect_closure(fixed)
    if closed is None:
        raise ValueError(
            "Opponent-attack Treasure trigger requires an independently closed "
            "Treasure token definition"
        )
    required = tuple(sorted({*DEPENDENCIES, *closed[0]}))
    mechanics = frozenset({*closed[1], MECHANIC})
    return required, mechanics


def opponent_attack_treasure_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return capability dependencies iff node shape and mechanics match exactly."""
    if (
        target_schema is not None
        or cost_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
    ):
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or FIELD not in effect:
        return ()
    mechanics = set(mechanic_ids)
    if MECHANIC not in mechanics:
        return ()
    try:
        required, needed_mechanics = opponent_attack_treasure_closure(effect)
    except (TypeError, ValueError, KeyError):
        return ()
    return required if needed_mechanics.issubset(mechanics) else ()


def opponent_attack_treasure_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for this grouped attack trigger."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ())
    secondary = (
        getattr(program, "target_schema", None),
        getattr(program, "handlers", ()),
        getattr(program, "cost_schema", None),
        getattr(program, "event_condition", None),
    )
    deps = set(getattr(program, "capability_dependencies", ()) or ())
    provenance = getattr(program, "provenance", None) or {}
    claims_owner = (
        CAPABILITY in deps
        or provenance.get("template_id") == TEMPLATE
        or contains_nested_key((effects, *secondary), FIELD)
    )
    if not claims_owner:
        return ()

    ability_id = str(getattr(program, "ability_id", "") or "")
    coverage = set(getattr(program, "coverage", ()) or ())
    valid = (
        getattr(program, "event", None) == EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
        and ability_id.startswith("trigger:")
        and _matches_condition(getattr(program, "event_condition", None))
        and getattr(program, "target_schema", None) is None
        and getattr(program, "cost_schema", None) is None
        and not getattr(program, "handlers", ())
        and getattr(program, "trigger_limit", None) is None
        and getattr(program, "destination", None) is None
        and not contains_nested_key(secondary, FIELD)
        and REQUIRED_COVERAGE.issubset(coverage)
        and not _DISALLOWED_COVERAGE.intersection(coverage)
        and isinstance(effects, (list, tuple))
        and len(effects) == 1
        and _matches_exact_effect(effects[0])
    )
    if not valid:
        raise ValueError(
            "Opponent-attack Treasure trigger requires its exact untargeted "
            "batched player-attacks-opponent battlefield program"
        )
    required, _ = opponent_attack_treasure_closure(effects[0])
    return required


def is_opponent_attack_treasure_program(program: Any) -> bool:
    """True iff ``program`` is a valid opponent-attack Treasure trigger."""
    try:
        return bool(opponent_attack_treasure_program_dependencies(program))
    except ValueError:
        return False


def is_closed_opponent_attack_treasure_program(program: Any) -> bool:
    """True iff ``program`` carries every required capability dependency."""
    return is_closed_native_program(
        opponent_attack_treasure_program_dependencies,
        program,
    )


def opponent_attack_treasure_aggregation_scope(
    program: Any,
    context: Mapping[str, Any],
) -> dict[str, Any]:
    """Return the per-attacking-player coalescing scope for ``combat.player_attacked``.

    Coalesces multiple attacked opponents declared by the same attacking player
    in the same combat declaration into one trigger while keeping distinct
    attacking players separate (e.g., shared-combat team turns).
    Returns ``{}`` for unrelated direct-player-attack programs.
    """
    if not opponent_attack_treasure_program_dependencies(program):
        return {}
    if not isinstance(context, Mapping):
        raise ValueError("Opponent-attack Treasure aggregation requires mapping context")
    attacker = context.get("player")
    if type(attacker) is not str or not attacker:
        raise ValueError(
            "Opponent-attack Treasure aggregation requires a nonempty attacking player seat"
        )
    return {"player": attacker}


def qualifying_attacking_players(
    groups: Any,
    *,
    controller: str,
    team_ledger: TeamLedger,
) -> tuple[str, ...]:
    """Return distinct attacking players who declared attacks on >= 1 opponent of ``controller``.

    Expects a ``DeclaredAttackGroups`` (or ``AttackTransitionEvent`` via
    ``declared_attack_groups``). Only direct player recipients count; attacking
    self, a teammate, a planeswalker, or a battle does not qualify.
    """
    from .attack_batches import declared_attack_groups

    if type(controller) is not str or not controller:
        raise ValueError("Trigger controller must be a nonempty seat identifier")
    attack_groups = declared_attack_groups(groups)
    if not attack_groups.attacking_players:
        return ()
    qualifying: list[str] = []
    for player in attack_groups.attacking_players:
        if any(
            recipient.kind is AttackRecipientKind.PLAYER
            and team_ledger.are_opponents(controller, recipient.reference)
            and bool(attack_groups.attacks_with(player, recipient))
            for recipient, _ in attack_groups.by_recipient
        ):
            qualifying.append(player)
    return tuple(qualifying)


def bind_opponent_attack_treasure_token(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind a resolving trigger (or stack copy) to one ordinary Treasure for the attacker.

    Returns ``None`` if the attacking player is no longer in the game.
    Raises ``ValueError`` if provenance, roles, trust, opponent relation, or
    effect shape fail validation.
    """
    context = item.context
    attacker = context.get("player")
    defender = context.get("defender")
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    copied_from = context.get("copied_from_stack")
    is_copy = item.kind == "triggered_ability_copy" or "copied_from_stack" in context

    if (
        item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or context.get("currently_resolving") is not True
        or context.get("event") != EVENT
        or type(attacker) is not str
        or attacker not in host.seats
        or type(defender) is not str
        or defender not in host.seats
        or attacker == defender
        or type(context.get("attacker_count")) is not int
        or context["attacker_count"] < 1
        or item.controller not in host.active_seats
        or item.targets
        or (
            is_copy
            and (
                type(copied_from) is not str
                or not copied_from
                or copied_from == item.ref
            )
        )
        or not TeamLedger.read(host.state).are_opponents(item.controller, defender)
        or program is None
        or not host.semantic_program_is_current_trusted(program)
        or not (required := opponent_attack_treasure_program_dependencies(program))
        or not set(required).issubset(set(program.capability_dependencies))
        or not _matches_exact_effect(raw_effect)
        or thaw_value(raw_effect) != thaw_value(program.effects[0])
    ):
        raise ValueError(
            "Opponent-attack Treasure token lost its original resolving attack trigger"
        )
    if attacker not in host.active_seats:
        return None
    base = treasure_token_effect(1)
    return {**base, "controller": attacker}


def apply_opponent_attack_treasure_token(
    host: Any,
    *,
    trigger_controller: str,
    attacking_player: str,
    defender: str,
    reason: str = "opponent_attack_treasure_trigger",
    replacement_selections: Sequence[Any] = (),
) -> OpponentAttackTreasureResult:
    """Create one Treasure token for ``attacking_player`` through canonical replacements.

    Validates that ``defender`` is an opponent of ``trigger_controller`` and
    distinct from ``attacking_player``. Routes through ``host.create_token`` so
    all active token replacements (including additional-Treasure replacements
    when ``attacking_player == trigger_controller``) apply unchanged.
    """
    if trigger_controller not in host.active_seats:
        raise GameRuleError("Opponent-attack Treasure trigger requires an active controller")
    if (
        type(attacking_player) is not str
        or attacking_player not in host.seats
        or type(defender) is not str
        or defender not in host.seats
        or attacking_player == defender
    ):
        raise GameRuleError("Opponent-attack Treasure trigger requires valid attacker and defender seats")
    if not TeamLedger.read(host.state).are_opponents(trigger_controller, defender):
        raise GameRuleError("Defending player must be an opponent of the trigger controller")
    if attacking_player not in host.active_seats:
        return OpponentAttackTreasureResult(
            trigger_controller=trigger_controller,
            attacking_player=attacking_player,
            defender=defender,
            created=(),
        )
    spec = treasure_token_effect(1)
    created = host.create_token(
        attacking_player,
        name=str(spec["name"]),
        quantity=int(spec["quantity"]),
        tapped=False,
        characteristics=dict(spec["characteristics"]),
        reason=reason,
        replacement_selections=tuple(replacement_selections),
    )
    return OpponentAttackTreasureResult(
        trigger_controller=trigger_controller,
        attacking_player=attacking_player,
        defender=defender,
        created=tuple(created) if created is not None else (),
    )


__all__ = [
    "ACTIVE_ZONE",
    "APNAP_CAPABILITY",
    "CAPABILITY",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "FIXED_EVENT_CAPABILITY",
    "MECHANIC",
    "ONE_OR_MORE_COVERAGE",
    "OpponentAttackTreasureResult",
    "REQUIRED_COVERAGE",
    "TEMPLATE",
    "TOKEN_DEFINITION_CAPABILITY",
    "VARIANT",
    "apply_opponent_attack_treasure_token",
    "bind_opponent_attack_treasure_token",
    "is_closed_opponent_attack_treasure_program",
    "is_opponent_attack_treasure_program",
    "opponent_attack_treasure_aggregation_scope",
    "opponent_attack_treasure_closure",
    "opponent_attack_treasure_condition",
    "opponent_attack_treasure_effect",
    "opponent_attack_treasure_node_capabilities",
    "opponent_attack_treasure_program_dependencies",
    "qualifying_attacking_players",
]
