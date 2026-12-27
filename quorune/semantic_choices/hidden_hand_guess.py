"""Three serial, single-principal rounds of a hidden hand guess."""

from dataclasses import dataclass, replace

from ..bounded_hand_cast_model import (
    BOUNDED_HAND_CAST_FIELD, HAND_GUESSES, HIDDEN_HAND_GUESS_DEPENDENCIES,
    HIDDEN_HAND_GUESS_OPERATION, HIDDEN_HAND_GUESS_VERSION, BoundedHandCastSpec,
    HandGuessReceipt, ResolveBoundedHandCastIntent,
)
from ..discover_model import discover_options_fingerprint
from ..replacement.immutable import FrozenMap
from ..rules.hidden_hand_guess import commitment
from .bounded_hand_cast import _submitted_cast
from .model import (
    CastOrDeclineChoice, ObjectChoice, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
    automatic_preparation, intent_completion, requested_preparation,
)

_SPEC = BoundedHandCastSpec(None, HIDDEN_HAND_GUESS_VERSION)
_BASE = {"op", "player", BOUNDED_HAND_CAST_FIELD}
_INVALID = "Use the current private choice"


def _hand(query, controller):
    return tuple(sorted((row.ref, row.logical_object_id)
                        for row in query.objects(zones=("hand",), owner=controller)))


def _single(response, field):
    if (response.get("action") != "choose" or field not in response
            or set(response) - {"action", "action_id", "choice_schema", field}):
        raise SemanticChoiceError(_INVALID)
    return response[field]


def _advance(effect, receipt, player):
    intent = ResolveBoundedHandCastIntent(
        receipt.controller, receipt.stack, _SPEC, commitment(receipt), None, hand_guess=receipt,
    )
    following = FrozenMap({
        "op": HIDDEN_HAND_GUESS_OPERATION, "player": player,
        BOUNDED_HAND_CAST_FIELD: effect[BOUNDED_HAND_CAST_FIELD], "_receipt": receipt.to_dict(),
    })
    return intent_completion(intent, repeat_effect=following)


def _receipt(effect):
    try:
        return HandGuessReceipt.from_dict(effect["_receipt"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(_INVALID) from exc


@dataclass(frozen=True, slots=True)
class HiddenHandGuessHandler:
    operation: str = HIDDEN_HAND_GUESS_OPERATION
    handler_id: str = "choice.hidden-hand-guess.v1"
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("202.3", "400.7", "402.3", "601.2", "608.2d", "608.2g", "709.4")
    capability_dependencies: tuple[str, ...] = HIDDEN_HAND_GUESS_DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "player", BOUNDED_HAND_CAST_FIELD, "_source", "_hand", "_receipt", "_options_fingerprint",
    )
    private_data: tuple[str, ...] = ("_hand", "_receipt", "_options_fingerprint")
    projected_fields: tuple[str, ...] = ("prompt", "stack", "operation", "legal_actions", "cast_options")
    mutation_path: tuple[str, ...] = ("ResolveBoundedHandCastIntent",)
    replay_fixture: str = "hidden-hand-guess"
    test_modules: tuple[str, ...] = ("tests.test_bounded_hand_casts",)

    def requires_object_rows(self, effect):
        return "_receipt" not in effect

    def prepare(self, effect, context):
        actor = context.actor
        controller = context.stack_controller
        guesser = effect[BOUNDED_HAND_CAST_FIELD]["guesser"]
        public = {"stack": context.stack_ref, "operation": self.operation}
        if actor != effect["player"] or actor not in context.query.active_seats:
            raise SemanticChoiceError(_INVALID)
        if "_receipt" not in effect:
            if actor != controller or set(effect) != _BASE:
                raise SemanticChoiceError(_INVALID)
            hand = _hand(context.query, controller)
            if not hand or guesser not in context.query.active_seats:
                return automatic_preparation(reason="No private choice", continuation_effect=FrozenMap(effect))
            return requested_preparation(
                prompt="Choose a card in your hand without revealing it.",
                choice=ObjectChoice("objects", tuple(ref for ref, _ in hand), ("hand",), visibility="actor_private"),
                public_context=FrozenMap(public),
                continuation_effect=FrozenMap({**effect, "_hand": hand, "_source": context.source_logical_object_id}),
            )
        receipt = _receipt(effect)
        if (set(effect) != _BASE | {"_receipt"} or receipt.stack != context.stack_ref
                or receipt.controller != controller or receipt.guesser != guesser):
            raise SemanticChoiceError(_INVALID)
        if receipt.answer is None:
            if actor != guesser:
                raise SemanticChoiceError(_INVALID)
            return requested_preparation(
                prompt="Is the chosen card’s mana value greater than 4?",
                choice=ScalarChoice("guess", legal_values=HAND_GUESSES),
                public_context=FrozenMap(public), continuation_effect=FrozenMap(effect),
            )
        if actor != controller:
            raise SemanticChoiceError(_INVALID)
        # A correct answer, an unavailable spell and an optional decline must
        # all take the same number of decisions, with the same waiting seat.
        options = tuple(context.query.authorized_cast_options())
        return requested_preparation(
            prompt="Finish resolving the hand choice.",
            choice=CastOrDeclineChoice(options),
            public_context=FrozenMap({**public, "cast_options": options}),
            continuation_effect=FrozenMap({**effect, "_options_fingerprint": discover_options_fingerprint(options)}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = effect["player"]
        controller = continuation.semantic_frame.controller
        if (continuation.remaining or actor not in query.active_seats or controller not in query.active_seats
                or response.get("action") != "choose"):
            raise SemanticChoiceError(_INVALID)
        if "_receipt" not in effect:
            hand = _hand(query, controller)
            selected = _single(response, "objects")
            if type(selected) is str:
                selected = (selected,)
            if (actor != controller or set(effect) != _BASE | {"_source", "_hand"} or hand != effect["_hand"]
                    or not isinstance(selected, (list, tuple)) or len(selected) != 1
                    or type(selected[0]) is not str or selected[0] not in dict(hand)):
                raise SemanticChoiceError(_INVALID)
            if ("choice_schema" in response and response["choice_schema"] != ObjectChoice(
                    "objects", tuple(ref for ref, _ in hand), ("hand",), visibility="actor_private").choice_schema()):
                raise SemanticChoiceError(_INVALID)
            receipt = HandGuessReceipt(
                continuation.stack_ref, controller, effect["_source"], effect[BOUNDED_HAND_CAST_FIELD]["guesser"],
                selected[0], dict(hand)[selected[0]],
            )
            return _advance(effect, receipt, receipt.guesser)
        receipt = _receipt(effect)
        if receipt.controller != controller or receipt.stack != continuation.stack_ref:
            raise SemanticChoiceError(_INVALID)
        if receipt.answer is None:
            answer = _single(response, "guess")
            if (actor != receipt.guesser or set(effect) != _BASE | {"_receipt"}
                    or type(answer) is not str or answer not in HAND_GUESSES):
                raise SemanticChoiceError(_INVALID)
            if ("choice_schema" in response and response["choice_schema"] != ScalarChoice(
                    "guess", legal_values=HAND_GUESSES).choice_schema()):
                raise SemanticChoiceError(_INVALID)
            return _advance(effect, replace(receipt, answer=answer), controller)
        options = tuple(query.authorized_cast_options())
        if (actor != controller or set(effect) != _BASE | {"_receipt", "_options_fingerprint"}
                or discover_options_fingerprint(options) != effect["_options_fingerprint"]
                or "choice_schema" in response and response["choice_schema"] != CastOrDeclineChoice(options).choice_schema()):
            raise SemanticChoiceError(_INVALID)
        try:
            intent = ResolveBoundedHandCastIntent(
                controller, receipt.stack, _SPEC, effect["_options_fingerprint"],
                _submitted_cast(response), hand_guess=receipt,
            )
        except (ValueError, TypeError) as exc:
            raise SemanticChoiceError(_INVALID) from exc
        return intent_completion(intent)


def hidden_hand_guess_concession_offer(host, continuation, actor):
    if continuation.handler_id != HiddenHandGuessHandler().handler_id:
        return None
    from ..permissions import current_turn_controller
    from ..rules.action_catalog import _concede_offer

    effect = continuation.effect
    if ("_receipt" in effect and actor == effect["player"] == _receipt(effect).guesser
            and actor != continuation.semantic_frame.controller and actor in host.active_seats
            and current_turn_controller(host.state, actor) is None):
        return _concede_offer(host, actor)
    return None


def concede_during_hand_guess(host, *, item, continuation, actor, response):
    from ..turn_priority_owner import commit_confirmed_concession
    from .counter_coordination import continue_semantic_completion
    from ..rules.hidden_hand_guess import hand_guess_options

    if response.get("action") != "concede" or not hidden_hand_guess_concession_offer(host, continuation, actor):
        raise SemanticChoiceError(_INVALID)
    hand_guess_options(host, item, actor, continuation.effect)
    commit_confirmed_concession(host, actor, response)
    if not host.state.game_over:
        continue_semantic_completion(host, item=item, continuation=continuation, actor=actor, response=response,
                                     completion=SemanticChoiceCompletion())
