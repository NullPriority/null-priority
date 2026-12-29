"""Reveal every opponent's hand before one public grouped choice."""

from dataclasses import dataclass

from ..continuous_effect_model import ContinuousObjectIdentity
from ..replacement.immutable import FrozenMap
from ..rules.hand_inspection import InspectHandIntent
from ..rules.opposing_hand_creature_exile import (
    DEPENDENCIES, OPERATION, opposing_hand_exile_effect, retained_hand_group,
)
from ..semantic_runtime.zone_move_intent import OpposingHandCreatureExileIntent
from .model import (
    ObjectChoice, ReferenceSetChoice, SemanticChoiceCompletion, SemanticChoiceError,
)
from .model import automatic_preparation, intent_completion, requested_preparation


def _opponent_hands(query, actor):
    order = tuple(seat for seat in query.apnap_order if seat != actor and seat in query.active_seats)
    if set(order) != (set(query.active_seats) - {actor}) or len(order) != len(set(order)):
        raise SemanticChoiceError("Hand reveal requires the current opponent order")
    return tuple((seat, tuple(sorted(query.objects(zones=("hand",), owner=seat), key=lambda row: row.ref)))
                 for seat in order)


def _creatures(hands):
    return tuple(row for _seat, hand in hands for row in hand
                 if row.physical_card and "creature" in row.types and not row.face_down)


def _public_selection(candidates):
    groups = {}
    for row in candidates:
        groups.setdefault(row.owner, []).append(row.ref)
    refs = tuple(row.ref for row in candidates)
    count = len(groups)
    if count == 1 or count == len(refs):
        # Cardinality and distinctness alone describe every legal selection.
        return ReferenceSetChoice("cards", refs, minimum=count, maximum=count)
    # Exact count + one per revealed group also forces the singleton groups.
    # Reuse the shared form constraint without exposing incarnation identities.
    limits = [{"refs": group, "maximum": 1} for group in groups.values()]
    return ObjectChoice("cards", refs, ("hand",), minimum=count, maximum=count,
                        schema_extras=FrozenMap({"subset_maxima": limits}))


def _source(query):
    context = query.resolution_source
    if context is None or context.object_id is None or context.logical_object_id is None:
        return None
    return ContinuousObjectIdentity(context.object_id, context.logical_object_id)


def _source_is_present(query, source):
    return source is not None and any(
        (row.object_id, row.logical_object_id) == (source.object_id, source.logical_object_id)
        for row in query.objects(zones=("battlefield",), include_phased_out=True)
    )


@dataclass(frozen=True, slots=True)
class OpposingHandCreatureExileHandler:
    operation: str = OPERATION
    handler_id: str = "choice.hand.opposing-creatures-linked-exile.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 607.2a", "CR 608.2d", "CR 610.3", "CR 701.20a")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = ("player", "source", "candidates", "stack_label")
    private_data: tuple[str, ...] = ("card incarnation identities",)
    projected_fields: tuple[str, ...] = ("prompt", "objects", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("InspectHandIntent", "OpposingHandCreatureExileIntent", "ZoneTransitionOwner")
    replay_fixture: str = "opposing-hand-creature-linked-exile"
    test_modules: tuple[str, ...] = ("tests.test_fixed_hand_inspection",)

    def prepare(self, effect, context):
        actor = context.actor
        if (actor != context.stack_controller or actor not in context.query.active_seats
                or FrozenMap(effect) != FrozenMap(opposing_hand_exile_effect(actor))):
            raise SemanticChoiceError("Hand exile belongs to the resolving ability controller")
        query = context.query
        source = _source(query)
        hands = _opponent_hands(query, actor)
        reveals = tuple(InspectHandIntent(
            actor=actor, player=seat, refs=tuple(row.ref for row in rows), reason=context.stack_label,
            public=True, keep_revealed=False, source_stack_ref=context.stack_ref,
        ) for seat, rows in hands)
        candidates = _creatures(hands)
        if not candidates or not _source_is_present(query, source):
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intents=reveals,
                reason="No revealed creatures can be exiled by the original source.",
            )
        return requested_preparation(
            prompt="Choose one revealed creature card per opponent who revealed one.",
            choice=_public_selection(candidates),
            public_context=FrozenMap({
                "stack": context.stack_ref,
                "objects": [{"id": row.ref, "name": row.printed_name, "owner": row.owner}
                            for row in candidates],
            }),
            continuation_effect=FrozenMap({
                **effect, "source": source.to_dict(), "candidates": retained_hand_group(candidates),
                "stack_label": context.stack_label,
            }),
            preparation_intents=reveals,
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = continuation.semantic_frame.controller
        try:
            source = ContinuousObjectIdentity.from_dict(effect["source"])
            valid = (set(effect) == {"op", "player", "source", "candidates", "stack_label"}
                     and effect["op"] == OPERATION and effect["player"] == actor
                     and type(effect["stack_label"]) is str and bool(effect["stack_label"]))
        except (TypeError, KeyError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if not valid:
            raise SemanticChoiceError("Hand exile changed its original controller or source")
        current_source = _source(query)
        if current_source is not None and current_source != source:
            raise SemanticChoiceError("The retained hand choice belongs to another source incarnation")
        if not _source_is_present(query, source):
            return SemanticChoiceCompletion()
        candidates = retained_hand_group(_creatures(_opponent_hands(query, actor)))
        if tuple(effect["candidates"]) != candidates:
            raise SemanticChoiceError("The original revealed hand cards changed")
        refs = response.get("cards")
        if (not isinstance(refs, (tuple, list)) or any(type(ref) is not str for ref in refs)
                or len(set(refs)) != len(refs)):
            raise SemanticChoiceError("Choose distinct cards from the publicly revealed groups")
        selected = tuple(row for row in candidates if row[1] in refs)
        eligible = {row[0] for row in candidates}
        if len(refs) != len(selected) or len(selected) != len(eligible) or {row[0] for row in selected} != eligible:
            raise SemanticChoiceError("Choose exactly one revealed creature per eligible opponent")
        return intent_completion(
            intent=OpposingHandCreatureExileIntent(
                actor=actor, object_refs=tuple(row[1] for row in selected), expected_zones=("hand",),
                destination="exile", reason=effect["stack_label"],
                receipt=FrozenMap({"stack": continuation.stack_ref, "source": source.to_dict(), "members": selected}),
            ),
        )
