from __future__ import annotations

"""One public creature selection through the existing counter placement transaction."""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from ..replacement.immutable import FrozenMap
from ..rules.blight_model import BLIGHT_CAPABILITY, BLIGHT_COUNTER, BLIGHT_FIELDS, BLIGHT_OPERATION, fixed_blight_amount
from ..rules.opponent_blight import OpponentBlightSelection
from ..semantic_runtime.intents import PlaceCountersIntent
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)


def blight_creature_can_receive(row, actor, amount, query):
    return (
        type(amount) is int and amount > 0
        and actor in query.active_seats
        and row is not None
        and row.zone == "battlefield"
        and not row.phased_out
        and row.controller == actor
        and "creature" in row.types
        and query.counter_placement_allowed(row.ref, BLIGHT_COUNTER, amount)
    )


def blight_placement_intent(actor, ref, amount, reason, *, effect_generated):
    return PlaceCountersIntent(
        actor=actor, object_refs=(ref,), counter_name=BLIGHT_COUNTER, amount=amount,
        reason=reason, effect_generated=effect_generated,
    )


def _battlefield_aliases(query):
    from collections import Counter

    rows = tuple(query.objects(zones=("battlefield",)))
    return rows, Counter(row.ref for row in rows), Counter(row.logical_object_id for row in rows)


def blight_candidates(query, actor, amount):
    candidates = {}
    rows, refs, incarnations = _battlefield_aliases(query)
    for row in rows:
        if not blight_creature_can_receive(row, actor, amount, query):
            continue
        choice = _sealed_selection(actor, row.ref, row.logical_object_id)
        if refs[choice.ref] != 1 or incarnations[choice.logical_object_id] != 1:
            raise SemanticChoiceError("Ambiguous Blight creature identity")
        candidates[choice.ref] = choice.logical_object_id
    return dict(sorted(candidates.items()))


def _chosen_incarnation(query, selection: OpponentBlightSelection):
    """Identity remains fixed even if control, type or counter permissions change."""
    row = query.object(selection.ref, zones=("battlefield",))
    if (row is None or row.phased_out or row.ref != selection.ref
            or row.logical_object_id != selection.logical_object_id):
        return None
    rows, refs, incarnations = _battlefield_aliases(query)
    if refs[row.ref] != 1 or incarnations[row.logical_object_id] != 1:
        # The same view repeated by an adapter is still one lookup result.
        if any(other is not row and (other.ref == row.ref
               or other.logical_object_id == row.logical_object_id) for other in rows):
            return None
    return row


def _eligible_selection(query, selection: OpponentBlightSelection, amount: int):
    row = _chosen_incarnation(query, selection)
    if not blight_creature_can_receive(row, selection.placing_player, amount, query):
        return None
    return row


@dataclass(frozen=True, slots=True)
class BlightCompleted:
    """CR 701.68c-d. The chosen incarnation survives replacement of placement."""

    selection: OpponentBlightSelection
    amount: int

    def current_creature(self, query):
        # Control and counter permissions mattered at choice time only.
        return _chosen_incarnation(query, self.selection)

    def context(self):
        return {
            "player": self.selection.placing_player,
            "card": self.selection.ref,
            "card_object_identity": self.selection.logical_object_id,
            "amount": self.amount,
        }


def dispatch_blight_completions(host, completions):
    from ..trigger_processing import enqueue_trigger_batch

    batch = []
    for completion in completions:
        host._dispatch_semantic_event("player.blight", completion.context(), trigger_batch=batch)
    enqueue_trigger_batch(host, batch)


def complete_cast_blight(host, payment, actor, amount):
    """Called once after committing the version-two counter price."""
    from ..errors import GameRuleError
    from ..rules.casting.blight_costs import BlightCastPayment

    if not isinstance(payment, BlightCastPayment) or payment.amount != amount:
        raise GameRuleError("The committed Blight price changed")
    choice = _sealed_selection(actor, payment.payer_ref, payment.payer_incarnation)
    dispatch_blight_completions(host, (BlightCompleted(choice, payment.amount),))


def commit_opponent_blight_batch(host, intent):
    from ..counter_placement import CounterPlacementError, CounterPlacementRequest, place_counters
    from ..errors import GameRuleError
    from ..rules.opponent_blight import OPPONENT_BLIGHT_REASON

    order = [seat for seat in host.apnap_order() if seat != intent.actor]
    selected = [row.placing_player for row in intent.selections]
    if intent.actor not in host.active_seats or selected != [seat for seat in order if seat in selected]:
        raise GameRuleError("Opposing-player Blight lost its APNAP authority")
    if (len({choice.ref for choice in intent.selections}) != len(selected)
            or len({choice.logical_object_id for choice in intent.selections}) != len(selected)):
        raise GameRuleError("Opponents cannot blight the same creature")
    requests = []
    choices = {choice.placing_player: choice for choice in intent.selections}
    for seat in order:
        query = host._semantic_choice_query(seat)
        choice = choices.get(seat)
        if choice is None:
            if blight_candidates(query, seat, 1):
                raise GameRuleError("An eligible opponent was omitted from Blight")
            continue
        row = _eligible_selection(query, choice, 1)
        if row is None:
            raise GameRuleError("A chosen creature is no longer eligible to receive Blight counters")
        requests.append(CounterPlacementRequest(
            subject_kind="permanent", subject_id=row.object_id, counter_name=BLIGHT_COUNTER,
            amount=1, placing_player=choice.placing_player, source_ref=intent.source_ref,
        ))
    try:
        place_counters(host, tuple(requests), selections=intent.replacement_selections,
                       reason=OPPONENT_BLIGHT_REASON)
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc
    completions = tuple(BlightCompleted(choice, 1) for choice in intent.selections)
    dispatch_blight_completions(host, completions)
    return tuple(completion.selection.ref for completion in completions)


@dataclass(frozen=True, slots=True)
class FixedBlightChoiceHandler:
    operation: str = BLIGHT_OPERATION
    handler_id: str = "choice.permanent.fixed-blight.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2d", "609.3", "701.68a", "701.68b")
    capability_dependencies: tuple[str, ...] = (BLIGHT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "amount", "_candidates", "_stack_label")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("PlaceCountersIntent",)
    replay_fixture: str = "fixed-blight-creature-selection"
    test_modules: tuple[str, ...] = ("tests.test_blight",)

    def prepare(self, effect, context):
        actor = context.actor
        try:
            amount = fixed_blight_amount(effect, actor=actor)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if actor not in context.query.active_seats:
            raise SemanticChoiceError("Blight requires an active instructed player")
        candidates = blight_candidates(context.query, actor, amount)
        if not candidates:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="The instructed player has no creature that can receive the counters."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Choose a creature you control to receive {amount} -1/-1 counters.",
                choice=ObjectChoice(field_name="cards", legal_refs=tuple(candidates),
                    zones=("battlefield",), minimum=1, maximum=1, controller_relation="actor"),
                public_context=FrozenMap({"stack": context.stack_ref, "operation": self.operation}),
            ),
            continuation_effect=FrozenMap({**effect, "_candidates": candidates, "_stack_label": context.stack_label}),
        )

    def complete(self, continuation, response, query):
        _, intent = self.selected_placement(continuation, response, query)
        return SemanticChoiceCompletion(intents=(intent,))

    def selected_placement(self, continuation, response, query):
        """Bind the ordered instruction to its original selection before replacement."""
        effect = continuation.effect
        if set(effect) != BLIGHT_FIELDS | {"_candidates", "_stack_label"}:
            raise SemanticChoiceError("Blight continuation fields changed")
        actor = effect["player"]
        try:
            amount = fixed_blight_amount({key: effect[key] for key in BLIGHT_FIELDS}, actor=actor)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        candidates = effect["_candidates"]
        label = effect["_stack_label"]
        chosen = response.get("cards")
        if (
            type(actor) is not str or actor not in query.active_seats
            or not isinstance(candidates, Mapping)
            or any(type(ref) is not str or not ref or type(identity) is not str or not identity
                   for ref, identity in candidates.items())
            or type(label) is not str or not label
            or not isinstance(chosen, (list, tuple)) or len(chosen) != 1 or type(chosen[0]) is not str
            or set(response) - {"cards", "action", "action_id", "choice_schema"}
        ):
            raise SemanticChoiceError("Blight requires exactly one offered creature")
        ref = chosen[0]
        if ref not in candidates:
            raise SemanticChoiceError("Blight requires an offered creature")
        selection = _sealed_selection(actor, ref, candidates[ref])
        if _eligible_selection(query, selection, amount) is None:
            raise SemanticChoiceError("The chosen Blight creature is no longer eligible")
        return selection, blight_placement_intent(actor, ref, amount, label, effect_generated=True)


_FIXED_BLIGHT_HANDLER = FixedBlightChoiceHandler()


def _sealed_selection(actor, ref, identity) -> OpponentBlightSelection:
    try:
        return OpponentBlightSelection(actor, ref, identity)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _pending_blight_payment(query_for, continuation, actor, response, intents):
    """Honor the native fixed-payment owner's choice, including Ward and reflexive costs."""
    if not intents or not isinstance(intents[0], PlaceCountersIntent) or intents[0].effect_generated:
        return None
    from .payments import PAYMENT_CHOICE_HANDLERS, FixedEffectOptionalPaymentHandler, WardPaymentChoiceHandler

    effect = continuation.effect
    handler = next((owner for owner in PAYMENT_CHOICE_HANDLERS
                    if owner.handler_id == continuation.handler_id and owner.operation == effect.get("op")), None)
    if isinstance(handler, WardPaymentChoiceHandler):
        if handler._spec(effect).blight_amount is None:
            return None
    elif isinstance(handler, FixedEffectOptionalPaymentHandler):
        price = effect.get("payment")
        if not isinstance(price, Mapping) or price.get("kind") != "blight":
            return None
    else:
        return None
    if (actor != effect.get("_choice_actor") or type(continuation.handler_version) is not int
            or continuation.handler_version != handler.schema_version):
        raise SemanticChoiceError("Blight payment lost its instructed player or version")
    query = query_for()
    # Preserve the registered handler's native validation, including its sealed
    # _legal_objects identities and the reflexive child (if present).
    expected = handler.complete(continuation, response, query).intents
    if (not expected or tuple(intents) != expected or type(intents[0].amount) is not int
            or len(intents[0].object_refs) != 1 or intents[0].counter_name != BLIGHT_COUNTER):
        raise SemanticChoiceError("Blight payment differs from its sealed selection")
    ref, = intents[0].object_refs
    row = query.object(ref, zones=("battlefield",))
    if row is None:
        raise SemanticChoiceError("The selected Blight permanent has left the battlefield")
    return _sealed_selection(actor, ref, row.logical_object_id)


def pending_blight_selection(query_for, continuation, actor, response, intents):
    """Recover the selected incarnation from the sealed choice, including on resume."""
    effect = continuation.effect
    handler = _FIXED_BLIGHT_HANDLER
    if effect.get("op") != BLIGHT_OPERATION and continuation.handler_id != handler.handler_id:
        return _pending_blight_payment(query_for, continuation, actor, response, intents)
    if (
        continuation.handler_id != handler.handler_id or actor != effect.get("player")
        or type(continuation.handler_version) is not int
        or continuation.handler_version != handler.schema_version
        or len(intents) != 1 or not isinstance(intents[0], PlaceCountersIntent)
    ):
        raise SemanticChoiceError("Blight requires one placement from the instructed player")
    selection, expected = handler.selected_placement(continuation, response, query_for())
    # Replacement decisions are supplied by the coordinator after this comparison.
    # Do not infer the selected creature or the amount from resulting counter leaves.
    if type(intents[0].amount) is not int or intents[0] != expected:
        raise SemanticChoiceError("Blight placement differs from the selected creature or amount")
    return selection


def _ward_blight_cost(payer, amount):
    from ..fixed_effect_payment import FixedEffectPaymentSpec
    from ..rules.blight_model import BLIGHT_PAYMENT_VERSION, blight_creature_predicate

    return FixedEffectPaymentSpec(
        "blight", amount=amount, predicate=blight_creature_predicate(payer),
        schema_version=BLIGHT_PAYMENT_VERSION,
    )


def prepare_ward_blight(effect, context, amount):
    from .fixed_effect_payment import prepare_fixed_payment_cost

    prepared = prepare_fixed_payment_cost(_ward_blight_cost(context.actor, amount), effect, context)
    request = prepared.request
    return replace(prepared, request=replace(
        request,
        prompt=f"Choose a creature you control to receive {amount} -1/-1 counters, or decline Ward.",
        public_context=FrozenMap({**dict(request.public_context), "target_stack": effect["stack"]}),
    ))


def complete_ward_blight(effect, response, query, amount, *, payer):
    from .fixed_effect_payment import complete_fixed_payment_cost

    return complete_fixed_payment_cost(_ward_blight_cost(payer, amount), effect, response, query)
