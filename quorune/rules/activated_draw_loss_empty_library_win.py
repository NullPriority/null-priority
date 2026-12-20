"""Closed activated draw + life loss, then win if controller's library is empty (CR 104.2b / 704.3)."""
from __future__ import annotations

from collections.abc import Mapping

from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec, FixedPublicStateFact
from ..public_zone_condition_model import PUBLIC_ZONE_CONDITION_CAPABILITY
from ..replacement.immutable import FrozenMap, thaw_value
from ..resolution_conditions import (
    RESOLUTION_CONDITION_CAPABILITY,
    RESOLUTION_CONDITION_MECHANIC,
    RESOLUTION_CONDITION_OPERATION,
)
from .upkeep_game_win import PLAYER_WIN_CAPABILITY


MECHANIC = "activated-draw-loss-empty-library-win"
TEMPLATE = "activated-draw-loss-empty-library-win-v1"
DEPENDENCIES = (
    "zone.draw.library_to_hand",
    "life.change.effect",
    RESOLUTION_CONDITION_CAPABILITY,
    PUBLIC_ZONE_CONDITION_CAPABILITY,
    PLAYER_WIN_CAPABILITY,
)
MECHANICS = (MECHANIC, "cr-121-drawing-a-card", "cr-119-life", RESOLUTION_CONDITION_MECHANIC)


def empty_library_condition() -> dict[str, object]:
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
        schema_version=4,
        amount=1,
        fact=FixedPublicStateFact.CONTROLLER_LIBRARY_EMPTY,
    ).to_dict()


def draw_loss_empty_library_win_effects(*, draw_count: int = 1, life_loss: int = 1) -> tuple[dict[str, object], ...]:
    if type(draw_count) is not int or not 1 <= draw_count <= 7:
        raise ValueError("Activated draw-loss empty-library win requires a bounded positive draw count")
    if type(life_loss) is not int or not 1 <= life_loss <= 10:
        raise ValueError("Activated draw-loss empty-library win requires a bounded positive life loss")
    return (
        {"op": "draw", "player": "$controller", "count": draw_count, "private": True},
        {"op": "lose_life", "player": "$controller", "amount": life_loss},
        {
            "op": RESOLUTION_CONDITION_OPERATION,
            "player": "$controller",
            "condition": empty_library_condition(),
            "effects": [{"op": "win_game", "player": "$controller"}],
            "mechanic_ids": ["cr-104-ending-the-game"],
            "prefix_mechanic_ids": ["cr-121-drawing-a-card", "cr-119-life"],
        },
    )


def _matches_effects(effects) -> bool:
    if not isinstance(effects, (list, tuple)) or len(effects) != 3:
        return False
    draw_eff, life_eff, win_eff = (thaw_value(e) if isinstance(e, Mapping) else e for e in effects)
    if not (isinstance(draw_eff, Mapping) and isinstance(life_eff, Mapping) and isinstance(win_eff, Mapping)):
        return False
    draw_count = draw_eff.get("count")
    life_loss = life_eff.get("amount")
    try:
        expected = draw_loss_empty_library_win_effects(draw_count=draw_count, life_loss=life_loss)
    except ValueError:
        return False
    return (FrozenMap(draw_eff), FrozenMap(life_eff), FrozenMap(win_eff)) == tuple(FrozenMap(e) for e in expected)


def node_capabilities(effects, target_schema, mechanics) -> tuple[str, ...]:
    if MECHANIC not in mechanics or target_schema is not None:
        return ()
    return DEPENDENCIES if _matches_effects(effects) else ()


def program_dependencies(program) -> tuple[str, ...]:
    marked = MECHANIC in getattr(program, "coverage", ()) or getattr(program, "provenance", {}).get("template_id") == TEMPLATE
    if not marked:
        return ()
    required = node_capabilities(program.effects, program.target_schema, program.coverage)
    if (
        not required
        or program.event != "activate"
        or program.active_zone != "battlefield"
        or program.event_condition is not None
        or program.trigger_limit is not None
    ):
        raise ValueError("Activated draw-loss empty-library win requires an exact untargeted battlefield activation")
    return required
