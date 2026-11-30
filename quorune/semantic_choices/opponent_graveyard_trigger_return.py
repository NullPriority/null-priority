"""Choose among revalidated graveyard targets and enter the selected cards together."""

from collections.abc import Mapping

from ..public_zone_moves import PublicZoneMoveObject
from ..replacement.immutable import FrozenMap
from ..rules.graveyard_return_choices import each_graveyard_return_move
from ..rules.opponent_graveyard_trigger_return import FIELD, opponent_graveyard_return_effect
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)


SNAPSHOT_FIELD = "_opponent_graveyard_return_candidates"


def _rows(effect, query, *, actor, stack_ref):
    refs = effect.get("cards")
    expected = {**opponent_graveyard_return_effect(), "player": actor, "cards": refs}
    stack = query.stack_object(stack_ref)
    if (not isinstance(refs, (tuple, list)) or any(type(ref) is not str or not ref for ref in refs)
            or len(set(refs)) != len(refs) or effect != expected or type(effect.get(FIELD)) is not int
            or actor not in query.active_seats or stack is None or stack.controller != actor
            or stack.kind not in {"triggered_ability", "triggered_ability_copy"}
            or tuple(refs) != tuple(ref for ref in stack.targets if ref is not None)):
        raise SemanticChoiceError("Opponent graveyard return requires its resolving trigger and current targets")
    rows = tuple(query.object(ref, zones=("graveyard",)) for ref in refs)
    for ref, row in zip(refs, rows, strict=True):
        snapshot = stack.target_snapshots.get(ref)
        if (row is None or not row.physical_card or row.owner == actor or row.owner not in query.active_seats
                or "creature" not in row.types or not isinstance(snapshot, Mapping)
                or row.object_id != snapshot.get("object_id") or type(snapshot.get("zone_change_counter")) is not int
                or row.logical_object_id != f"{row.object_id}@{snapshot['zone_change_counter']}"):
            raise SemanticChoiceError("A surviving target no longer matches its original opponent graveyard card")
    if len({row.owner for row in rows}) != len(rows):
        raise SemanticChoiceError("Opponent graveyard return allows one card per opponent")
    return rows


def prepare_opponent_graveyard_return(effect, context):
    if context.actor != context.stack_controller:
        raise SemanticChoiceError("Only the entry trigger controller can choose which targets to return")
    rows = _rows(effect, context.query, actor=context.actor, stack_ref=context.stack_ref)
    if not rows:
        return SemanticChoicePreparation(None, FrozenMap(effect),
            auto_continue=AutoContinue("No creature cards were targeted."))
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Choose which targeted creature cards to put onto the battlefield under your control.",
            choice=ObjectChoice("cards", tuple(row.ref for row in rows), ("graveyard",),
                                minimum=0, maximum=len(rows), optional=True),
            public_context=FrozenMap({
                "stack": context.stack_ref, "operation": effect["op"],
                "objects": [{"id": row.ref, "owner": row.owner, "name": row.printed_name} for row in rows],
            }),
        ),
        continuation_effect=FrozenMap({
            **effect, SNAPSHOT_FIELD: [PublicZoneMoveObject.from_row(row).to_dict() for row in rows],
        }),
    )


def complete_opponent_graveyard_return(continuation, response, query):
    actor = continuation.semantic_frame.controller
    effect = dict(continuation.effect)
    saved = effect.pop(SNAPSHOT_FIELD, None)
    rows = _rows(effect, query, actor=actor, stack_ref=continuation.stack_ref)
    current = tuple(PublicZoneMoveObject.from_row(row) for row in rows)
    if not isinstance(saved, (tuple, list)) or FrozenMap({"objects": saved}) != FrozenMap({
        "objects": [card.to_dict() for card in current],
    }):
        raise SemanticChoiceError("Opponent graveyard return changed its original targets during the choice")
    refs = response.get("cards", ())
    by_ref = {card.ref: card for card in current}
    if (set(response) - {"cards", "action_id", "action", "choice_schema", "label"}
            or not isinstance(refs, (tuple, list)) or any(type(ref) is not str or ref not in by_ref for ref in refs)
            or len(set(refs)) != len(refs)):
        raise SemanticChoiceError("Choose a unique subset of the surviving creature-card targets")
    include = set(refs)
    cards = tuple(card for card in current if card.ref in include)
    return SemanticChoiceCompletion(prepend_effects=(
        FrozenMap(each_graveyard_return_move(cards, stack_ref=continuation.stack_ref)),
    ) if cards else ())
