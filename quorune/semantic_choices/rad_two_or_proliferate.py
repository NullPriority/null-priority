"""Conditional resolution-time rad-two-or-proliferate choice handler (CR 701.27, 725)."""

from __future__ import annotations

from dataclasses import dataclass

from ..counter_placement_event_model import PROLIFERATE_ORDER_VERSION_FIELD
from ..rad_counter_model import (
    RAD_COUNTER,
    RAD_PRODUCER_FIELD,
    RAD_TRIGGER_VERSION,
    RAD_TWO_OR_PROLIFERATE_CAPABILITY,
    RAD_TWO_OR_PROLIFERATE_FIELD,
    RAD_TWO_OR_PROLIFERATE_OP,
    validate_rad_two_or_proliferate_effect,
)
from ..replacement.immutable import FrozenMap
from .model import AutoContinue, SemanticChoiceError, SemanticChoicePreparation


_PROLIFERATE_ONCE = FrozenMap({"op": "proliferate", PROLIFERATE_ORDER_VERSION_FIELD: 1})


@dataclass(frozen=True, slots=True)
class RadTwoOrProliferateHandler:
    """Give the damaged player rad counters if they have none; otherwise proliferate."""

    operation: str = RAD_TWO_OR_PROLIFERATE_OP
    handler_id: str = "choice.counter.rad-two-or-proliferate.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 510", "CR 608.2h", "CR 701.27", "CR 725")
    capability_dependencies: tuple[str, ...] = (
        RAD_TWO_OR_PROLIFERATE_CAPABILITY,
        "counter.producer.fixed_player_effect",
        "counter.producer.proliferate",
        "variant.rad.inherent_resolution",
    )
    continuation_fields: tuple[str, ...] = ("player", "amount", RAD_TWO_OR_PROLIFERATE_FIELD)
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("ProliferateChoiceHandler", "ProliferateIntent", "PlayerCounterIntent")
    replay_fixture: str = "vexing-radgull-rad-or-proliferate"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_04",)

    def prepare(self, effect, context):
        try:
            player, amount = validate_rad_two_or_proliferate_effect(effect)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if player not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="Damaged player is no longer in the game.",
                    prepend_effects=(),
                ),
            )
        current_rad = int(context.query.player_counters(player).get(RAD_COUNTER, 0))
        if current_rad <= 0:
            add_rad = FrozenMap(
                {
                    "op": "place_player_counters",
                    "subjects": "target",
                    "counter": RAD_COUNTER,
                    "amount": amount,
                    "source": "$source",
                    "target": player,
                    RAD_PRODUCER_FIELD: RAD_TRIGGER_VERSION,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason=f"Player {player} has no rad counters; give {amount} rad counters.",
                    prepend_effects=(add_rad,),
                ),
            )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue(
                reason=f"Player {player} already has {current_rad} rad counter(s); proliferate.",
                prepend_effects=(_PROLIFERATE_ONCE,),
            ),
        )

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("Rad-or-proliferate branch selection has no player choice")
