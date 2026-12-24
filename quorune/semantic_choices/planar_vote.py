"""Public, controller-first vote in games without planar decks."""

from dataclasses import dataclass
from _quorune_rules_native import native_planar_vote
from .model import AutoContinue, ObjectChoice

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RecordChoiceIntent
from .model import (ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
                    SemanticChoicePreparation, SemanticChoiceRequest)
from .model import automatic_preparation, intent_completion, requested_preparation

OPTIONS = ("planeswalk", "chaos")
OP = "public_planar_vote"


def _read(effect, caster, query):
    order = tuple(query.apnap_order)
    if (caster not in order or len(order) != len(set(order))
            or set(order) != set(query.active_seats)):
        raise SemanticChoiceError("Missing or duplicate voter")
    order = tuple(native_planar_vote(order, caster, [])[0])
    base = {"op", "schema_version", "player"}
    if (set(effect) not in (base, base | {"_order", "_votes"})
            or effect["op"] != OP or type(effect["schema_version"]) is not int
            or effect["schema_version"] != 1 or effect.get("_order", order) != order):
        raise SemanticChoiceError("Invalid vote continuation")
    votes = effect.get("_votes", ())
    if (not isinstance(votes, tuple) or len(votes) >= len(order)
            or any(v not in OPTIONS for v in votes) or order[len(votes)] != effect["player"]):
        raise SemanticChoiceError("Invalid ballot sequence")
    return order, votes


@dataclass(frozen=True, slots=True)
class PlanarVoteHandler:
    operation: str = OP
    handler_id: str = "choice.public.planar-vote.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2c",)
    capability_dependencies: tuple[str, ...] = ("choice.public.planar_vote",)
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "_order", "_votes")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "choices", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("RecordChoiceIntent",)
    replay_fixture: str = "public-planar-vote"
    test_modules: tuple[str, ...] = ("tests.test_planar_vote",)

    def prepare(self, effect, context):
        # The resolution queue thaws prepended and repeated effects to JSON lists.
        if not isinstance(effect, FrozenMap):
            effect = FrozenMap(effect)
        order, votes = _read(effect, context.stack_controller, context.query)
        if effect["player"] != context.actor:
            raise SemanticChoiceError("Wrong voter")
        public = FrozenMap({"stack": context.stack_ref, "operation": OP,
                            "choices": [{"player": p, "choice": v} for p, v in zip(order, votes)]})
        return requested_preparation(
            prompt="Vote for planeswalk or chaos.",
            choice=ScalarChoice("choice", OPTIONS),
            public_context=public,
            continuation_effect=FrozenMap({**effect, "_order": order, "_votes": votes}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        caster = continuation.semantic_frame.controller
        order, votes = _read(effect, caster, query)
        choice = response.get("choice")
        if "_votes" not in effect or choice not in OPTIONS or "objects" in response:
            raise SemanticChoiceError("Choose one legal ballot")
        votes = (*votes, choice)
        actor = effect["player"]
        ballot = RecordChoiceIntent(actor, "planar_vote.cast", f"{actor} voted for {choice}.",
                                    FrozenMap({"player": actor, "choice": choice}))
        if len(votes) < len(order):
            following = FrozenMap({**effect, "player": order[len(votes)], "_votes": votes})
            return intent_completion(intent=ballot, prepend_effects=(following,))
        _, winner = native_planar_vote(order, caster, votes)
        result = RecordChoiceIntent(caster, "planar_vote.result", f"Vote result is {winner}.",
                                    FrozenMap({"choice": winner, "votes": votes, "voters_v1": order}))
        return SemanticChoiceCompletion(intents=(ballot, result))


@dataclass(frozen=True, slots=True)
class RedDiscardHandler:
    operation: str = "committed_discard_red"
    handler_id: str = "choice.discard.red-result.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("106.3", "608.2c")
    capability_dependencies: tuple[str, ...] = ("choice.public.planar_vote", "zone.discard.whole_hand_result")
    continuation_fields: tuple[str, ...] = ("player", "amount")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("AddManaIntent",)
    replay_fixture: str = "discard-red-result"
    test_modules: tuple[str, ...] = ("tests.test_planar_vote",)

    def prepare(self, effect, context):
        from ..semantic_runtime.intents import AddManaIntent
        if (set(effect) != {"op", "player", "amount"} or effect["op"] != self.operation
                or effect["player"] != context.actor or context.actor != context.stack_controller
                or type(effect["amount"]) is not int or effect["amount"] < 1):
            raise SemanticChoiceError("Invalid committed discard result")
        mana = AddManaIntent(context.actor, "R", effect["amount"], context.actor, context.stack_label)
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intent=mana,
            reason="Apply committed discard mana before drawing.",
        )

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("Committed discard mana has no optional choice")


def _creatures(query):
    return tuple(row for row in query.objects(zones=("graveyard",)) if "creature" in row.types and not row.token)


@dataclass(frozen=True, slots=True)
class ArtifactReturnHandler:
    operation: str = "artifact_reanimate"
    handler_id: str = "choice.graveyard.artifact-return.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2d", "611.2e")
    capability_dependencies: tuple[str, ...] = ("choice.public.planar_vote",)
    continuation_fields: tuple[str, ...] = ("player", "_offers")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "objects", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("ArtifactReturnIntent",)
    replay_fixture: str = "artifact-return"
    test_modules: tuple[str, ...] = ("tests.test_planar_vote",)

    def prepare(self, effect, context):
        if (effect != {"op": self.operation, "player": context.actor} or context.actor != context.stack_controller):
            raise SemanticChoiceError("Invalid graveyard chooser")
        rows = _creatures(context.query)
        if not rows:
            return automatic_preparation(continuation_effect=FrozenMap(effect), reason="No creature cards.")
        choices = ObjectChoice("objects", tuple(row.ref for row in rows), zones=("graveyard",))
        public = FrozenMap({"stack": context.stack_ref, "objects": [
            {"id": row.ref, "name": row.printed_name} for row in rows]})
        return requested_preparation(
            prompt="Choose a creature card from a graveyard.",
            choice=choices,
            public_context=public,
            continuation_effect=FrozenMap({**effect, "_offers": {row.ref: row.logical_object_id for row in rows}}),
        )

    def complete(self, continuation, response, query):
        from ..rules.artifact_entry import ArtifactReturnIntent
        actor = continuation.semantic_frame.controller
        refs = response.get("objects", ())
        if (not isinstance(refs, (tuple, list)) or len(refs) != 1 or continuation.effect["player"] != actor
                or "choice" in response):
            raise SemanticChoiceError("Choose exactly one creature card")
        row = next((r for r in _creatures(query) if r.ref == refs[0]), None)
        if row is None or continuation.effect["_offers"].get(row.ref) != row.logical_object_id:
            raise SemanticChoiceError("Graveyard incarnation changed")
        move = ArtifactReturnIntent(actor=actor, object_ref=row.ref, expected_zones=("graveyard",),
            destination="battlefield", reason="Return as an artifact", required_types=("creature",),
            new_controller=actor, optional_if_missing=True, entry_source_ref=continuation.stack_ref,
            expected_zone_change_counter=int(row.logical_object_id.rpartition("@")[2]))
        return intent_completion(intent=move)



def concession_offer(host, continuation, actor):
    from ..permissions import current_turn_controller
    from ..rules.action_catalog import _concede_offer

    if (continuation.handler_id == PlanarVoteHandler().handler_id
            and actor == continuation.effect.get("player") and actor != continuation.semantic_frame.controller
            and actor in host.active_seats and current_turn_controller(host.state, actor) is None):
        return _concede_offer(host, actor)


def concede_during_vote(host, *, item, continuation, actor, response):
    from ..turn_priority_owner import commit_confirmed_concession
    from .counter_coordination import continue_semantic_completion

    if response.get("action") != "concede" or concession_offer(host, continuation, actor) is None:
        raise SemanticChoiceError("A pending voter must confirm their own departure")
    saved = continuation.effect
    order = tuple(seat for seat in saved["_order"] if seat != actor)
    votes = saved["_votes"]
    caster = continuation.semantic_frame.controller
    commit_confirmed_concession(host, actor, response)
    if host.state.game_over:
        return
    if len(votes) < len(order):
        completion = SemanticChoiceCompletion(repeat_effect=FrozenMap({
            **saved, "player": order[len(votes)], "_order": order}))
    else:
        _, winner = native_planar_vote(order, caster, votes)
        completion = intent_completion(
            intent=RecordChoiceIntent(caster, "planar_vote.result",
                f"Vote result is {winner}.", FrozenMap({"choice": winner, "votes": votes, "voters_v1": order})),
        )
    continue_semantic_completion(host, item=item, continuation=continuation, actor=actor,
                                 response=response, completion=completion)
