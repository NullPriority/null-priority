"""Self-entry or graveyard departure may redraw the controller's whole hand."""
from dataclasses import dataclass

from ..discard_result_model import DISCARD_RESULT_OPERATION, EVENT_PLAYER_DISCARD_RESULT_VERSION
from ..replacement.immutable import FrozenMap
from ..rules.optional_whole_hand_redraw import ACCEPT, DECLINE, DEPENDENCIES
from .model import (
    ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import requested_preparation


@dataclass(frozen=True, slots=True)
class OptionalHandRedraw:
    operation: str = "optional_discard_hand_draw_equal"
    handler_id: str = "choice.hand.optional-discard-draw-equal.v1"
    schema_version: int = 1
    rule_references: tuple = ("121.2", "400.7", "603.10a", "608.2c", "701.9")
    capability_dependencies: tuple = (
        *DEPENDENCIES, "trigger.etb_or_dies.optional_discard_hand_draw_equal",
        "zone.discard.event_player_whole_hand_result",
    )
    continuation_fields: tuple = ("player",)
    private_data: tuple = ("discarded hand members",)
    projected_fields: tuple = ("operation", "prompt")
    mutation_path: tuple = (DISCARD_RESULT_OPERATION,)
    replay_fixture: str = "optional-discard-hand-draw-equal"
    test_modules: tuple = ("tests.test_station_trigger_results",)

    def _validate(self, effect, actor, query, stack_ref):
        item = query.stack_object(stack_ref)
        if (dict(effect) != {"op": self.operation, "player": actor} or actor not in query.active_seats
                or item is None or item.controller != actor
                or item.kind not in ("triggered_ability", "triggered_ability_copy")):
            raise SemanticChoiceError("Expected the resolving trigger controller's redraw")

    def prepare(self, effect, context):
        self._validate(effect, context.stack_controller, context.query, context.stack_ref)
        if context.actor != context.stack_controller:
            raise SemanticChoiceError("Only the trigger controller may choose to discard")
        # Even an empty hand can be discarded. Do not gate the offer on size.
        return requested_preparation(
            prompt="Discard your hand and draw a card for each card discarded this way?",
            choice=ScalarChoice("choice", (ACCEPT, DECLINE)),
            public_context=FrozenMap({"operation": self.operation}),
            continuation_effect=FrozenMap(effect),
        )

    def complete(self, continuation, response, query):
        actor = continuation.semantic_frame.controller
        self._validate(continuation.effect, actor, query, continuation.stack_ref)
        if (set(response) - {"action", "action_id", "choice", "choice_schema"}
                or response.get("choice") not in (ACCEPT, DECLINE)):
            raise SemanticChoiceError("Choose whether to discard your whole hand")
        if response["choice"] == DECLINE:
            return SemanticChoiceCompletion()
        # Let the discard owner collect graveyard order and compute the actual
        # post-replacement discard count before issuing replacement-aware draws.
        discard = FrozenMap({
            "op": DISCARD_RESULT_OPERATION, "schema_version": EVENT_PLAYER_DISCARD_RESULT_VERSION,
            "actor": actor, "players": [actor], "reduction": "own", "offset": 0,
        })
        return SemanticChoiceCompletion(prepend_effects=(discard,))


OPTIONAL_HAND_REDRAW_HANDLERS = (OptionalHandRedraw(),)
