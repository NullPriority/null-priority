"""Phyrexian Tyranny — any-player card-draw optional fixed mana tax or life loss.

Whenever a player draws a card, that player loses N life unless they pay {M}.
Unlike opponent-only draw taxes (CR 603.2 / Rhystic-style), this trigger fires
when ANY player draws — including the enchantment's controller.
"""

from __future__ import annotations

from collections.abc import Mapping
import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


OPERATION = "player_draw_mana_tax"
EFFECT_OP = "choose_objects"
APPLY_FIELD = "player_draw_mana_tax_version"
TEMPLATE = "any-player-draw-mana-tax-life-loss-v1"
EVENT = "card.drawn"
CAPABILITY = "effect.choice.any_player_draw_mana_tax"
DEPENDENCIES = (
    CAPABILITY,
    "trigger.event.normalized_card_draw",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "life.change.effect",
)
_MANA_KEYS = ("GENERIC", "W", "U", "B", "R", "G", "C")
_CLAUSE = re.compile(
    r"whenever a player draws a card, "
    r"that player loses (?P<life>[1-9][0-9]*) life unless they pay \{(?P<cost>[1-9][0-9]*)\}\.",
    re.IGNORECASE,
)


def parse_clause(text: str) -> tuple[int, int] | None:
    """Return ``(cost_generic, life_loss)`` for an exact match, else ``None``."""
    if not isinstance(text, str):
        return None
    normalized = " ".join(text.replace("’", "'").split())
    normalized = re.sub(r"^[A-Z][A-Za-z' ]{0,40} [—-] ", "", normalized)
    match = _CLAUSE.fullmatch(normalized)
    if match is None:
        return None
    cost_generic = int(match.group("cost"))
    life_loss = int(match.group("life"))
    if cost_generic < 1 or life_loss < 1:
        return None
    return cost_generic, life_loss


def matches_clause(text: str) -> bool:
    return parse_clause(text) is not None


def tax_cost_vector(cost_generic: int) -> FrozenMap:
    if type(cost_generic) is not int or cost_generic < 1:
        raise ValueError("Draw mana tax cost must be a positive integer")
    return FrozenMap({key: (cost_generic if key == "GENERIC" else 0) for key in _MANA_KEYS})


def instruction(cost_generic: int = 2, life_loss: int = 2) -> dict:
    if type(cost_generic) is not int or cost_generic < 1:
        raise ValueError("Draw mana tax cost_generic must be a positive integer")
    if type(life_loss) is not int or life_loss < 1:
        raise ValueError("Draw mana tax life_loss must be a positive integer")
    return {
        "op": EFFECT_OP,
        APPLY_FIELD: 1,
        "player": "$context.player",
        "cost": dict(tax_cost_vector(cost_generic)),
        "life_loss": life_loss,
    }


def validate_instruction(effect: Mapping) -> tuple[int, int]:
    """Validate instruction shape and return ``(cost_generic, life_loss)``."""
    if not isinstance(effect, Mapping):
        raise ValueError("Draw mana tax instruction must be a mapping")
    expected_keys = {"op", APPLY_FIELD, "player", "cost", "life_loss"}
    if set(effect) != expected_keys:
        raise ValueError("Draw mana tax instruction fields are closed")
    if effect.get("op") != EFFECT_OP:
        raise ValueError("Draw mana tax operation mismatch")
    if type(effect.get(APPLY_FIELD)) is not int or effect[APPLY_FIELD] != 1:
        raise ValueError("Draw mana tax version must be integer 1")
    if effect.get("player") != "$context.player":
        raise ValueError("Draw mana tax player must reference $context.player")
    life_loss = effect.get("life_loss")
    if type(life_loss) is not int or life_loss < 1:
        raise ValueError("Draw mana tax life_loss must be a positive integer")
    cost = effect.get("cost")
    if not isinstance(cost, Mapping) or set(cost) != set(_MANA_KEYS):
        raise ValueError("Draw mana tax cost vector must contain exactly the 7 mana keys")
    if any(type(v) is not int or v < 0 for v in cost.values()):
        raise ValueError("Draw mana tax cost amounts must be nonnegative integers")
    if any(cost[k] != 0 for k in _MANA_KEYS if k != "GENERIC"):
        raise ValueError("Draw mana tax only supports generic mana costs")
    cost_generic = cost["GENERIC"]
    if cost_generic < 1:
        raise ValueError("Draw mana tax generic cost must be positive")
    return cost_generic, life_loss


def program_dependencies(program) -> tuple[str, ...]:
    if not any(
        APPLY_FIELD in effect
        for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or bool(program.event_condition)
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or len(program.effects) != 1
    ):
        raise ValueError("Any-player draw mana tax requires an untargeted, unconditional card.drawn trigger")
    cost_generic, life_loss = validate_instruction(program.effects[0])
    if thaw_value(FrozenMap(program.effects[0])) != instruction(cost_generic, life_loss):
        raise ValueError("Any-player draw mana tax instruction does not match canonical shape")
    return DEPENDENCIES


def resolve_drawing_player(host, item) -> str:
    player = item.context.get("player")
    if type(player) is not str or player not in host.state.players:
        raise ValueError("Draw mana tax lost its drawing player identity")
    return player


def _validate_resolving_trigger(host, effect: Mapping, *, actor: str):
    from ..continuous_effect_state import ResolutionEffectSource

    source_meta = ResolutionEffectSource.from_effect(effect)
    item = next((entry for entry in host.state.stack if entry.ref == source_meta.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (
        item is None
        or item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or item.targets
        or item.context.get("currently_resolving") is not True
        or item.context.get("event") != EVENT
        or program is None
        or not host.semantic_program_is_current_trusted(program)
        or not program_dependencies(program)
        or not set(DEPENDENCIES).issubset(program.capability_dependencies)
    ):
        raise ValueError("Draw mana tax lost its trusted resolving trigger")
    drawing_player = resolve_drawing_player(host, item)
    if actor != drawing_player:
        raise ValueError("Only the drawing player may answer the draw mana tax")
    cost_generic, life_loss = validate_instruction(program.effects[0])
    return item, drawing_player, cost_generic, life_loss


def apply_draw_mana_tax(
    host,
    effect: Mapping,
    *,
    actor: str,
    operation: str = OPERATION,
    reason: str = "Phyrexian Tyranny draw tax",
) -> str:
    """Resolve one drawing player's payment or life loss.

    Returns ``"departed"``, ``"paid"``, or ``"life_lost"``.
    Life loss is applied as direct life loss (not damage), so damage prevention
    effects do not intercept it (CR 119.3).
    """
    from ..semantic_runtime.intents import PayManaCostIntent
    from ..semantic_runtime.life_batch_intent import LifeLossBatchIntent

    del operation
    clean = {k: v for k, v in effect.items() if k not in ("_runtime_source", "reason", "_replacement_selections")}
    if set(clean) != {"op", APPLY_FIELD, "pay"} or clean.get("op") != EFFECT_OP:
        raise GameRuleError("Draw mana tax resolution payload is malformed")
    if type(clean.get(APPLY_FIELD)) is not int or clean[APPLY_FIELD] != 1:
        raise GameRuleError("Draw mana tax resolution version must be integer 1")
    pay = clean.get("pay")
    if type(pay) is not bool:
        raise GameRuleError("Draw mana tax pay decision must be boolean")

    try:
        item, drawing_player, cost_generic, life_loss = _validate_resolving_trigger(host, effect, actor=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    if drawing_player not in host.active_seats:
        return "departed"

    cost = tax_cost_vector(cost_generic)
    if pay:
        if not host._cost_is_affordable(drawing_player, dict(cost)):
            raise GameRuleError("Drawing player cannot afford the draw mana tax")
        host.pay_mana_cost_intent(
            PayManaCostIntent(
                actor=drawing_player,
                player=drawing_player,
                requirements=cost,
                reason=reason,
                event_code="effect.player_draw_mana_tax.paid",
                message=f"{drawing_player} paid {{{cost_generic}}} for {item.label}.",
                details=FrozenMap({"cost_generic": cost_generic, "stack": item.ref}),
            )
        )
        return "paid"

    host.apply_life_loss_batch_intent(
        LifeLossBatchIntent(
            actor=item.controller,
            players=(drawing_player,),
            amount=life_loss,
            reason=reason or item.label,
            source_ref=item.ref,
            replacement_selections=effect.get("_replacement_selections", ()),
        )
    )
    return "life_lost"
