"""Settle a post-shuffle public reveal before offering its committed nonland."""

from dataclasses import dataclass

from ..discover_model import (
    ExileCastProgress, NONLAND_SCAN_CAST_OPERATION, SHUFFLED_NONLAND_REVEAL_DEPENDENCIES,
    discover_zone_counter,
)
from ..replacement.immutable import FrozenMap
from ..reveal_until_library_selection_model import read_reveal_until_prefix
from ..rules.library_selection import LibrarySelectionArrangement, LibrarySelectionObjectIdentity
from ..semantic_runtime.intents import RevealLibraryCardsIntent, ShuffleLibraryIntent
from ..semantic_runtime.library_selection_intent import LibrarySelectionIntent
from ..semantic_runtime.zone_move_intent import ZoneMoveIntent
from .model import AutoContinue, SemanticChoiceError, SemanticChoicePreparation
from .model import automatic_preparation


REVEAL = "shuffled_nonland_reveal"
OFFER = "shuffled_nonland_offer"


def _automatic(effect, message, intents=(), next_effect=None):
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        intents=tuple(intents),
        reason=message,
        prepend_effects=(FrozenMap(next_effect),) if next_effect else (),
    )


def _phase(operation, context, **facts):
    return {"op": operation, "player": context.actor, "stack_ref": context.stack_ref, **facts}


def prepare_shuffle(effect, context):
    intent = ShuffleLibraryIntent(context.actor, context.actor, context.stack_label)
    return _automatic(effect, "Reveal from the shuffled library.", (intent,), _phase(REVEAL, context))


def _identity(row):
    return LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref)


def _reveal(effect, context):
    actor = context.actor
    rows, matches = read_reveal_until_prefix(
        context.query, player=actor, stop_count=1, matches_row=lambda row: "land" not in row.types,
    )
    if not rows:
        return _automatic(effect, "The resolving controller's library is empty.")

    reason = context.stack_label
    intents = [RevealLibraryCardsIntent(
        actor, actor, actor, tuple(row.ref for row in rows), reason, public=True, announce_public_prefix=True,
    )]
    candidate = _identity(rows[-1]) if matches else None
    if candidate is not None:
        intents.append(ZoneMoveIntent(
            actor, candidate.ref, ("library",), "exile", reason, owned_only=True,
            expected_zone_change_counter=discover_zone_counter(candidate),
        ))
    remainder = tuple(_identity(row) for row in (rows[:-1] if candidate is not None else rows))
    if remainder:
        arrangement = LibrarySelectionArrangement(
            looked=remainder, selected_refs=(), remainder_refs=tuple(card.ref for card in remainder),
            remainder_destination="library_bottom", remainder_order="random",
        )
        intents.append(LibrarySelectionIntent(
            actor=actor, player=actor, arrangement=arrangement, reason=reason,
            source_stack_ref=context.stack_ref, looked_are_public=True, selected_are_public=True,
        ))
    following = _phase(OFFER, context, candidate=candidate.to_dict()) if candidate is not None else None
    return _automatic(effect, "Put the revealed lands on the bottom before the optional cast.", intents, following)


def _offer(effect, context):
    candidate = LibrarySelectionObjectIdentity.from_dict(effect["candidate"])
    row = context.query.object(candidate.ref, zones=("exile",))
    if (row is None or row.object_id != candidate.object_id or row.owner != context.actor
            or row.logical_object_id != f"{candidate.object_id}@{discover_zone_counter(candidate) + 1}"):
        return _automatic(effect, "The revealed nonland was not exiled.")
    progress = ExileCastProgress(None, (_identity(row),), row.ref)
    return _automatic(
        effect, "Offer the exact exiled nonland for a free cast.",
        next_effect={"op": NONLAND_SCAN_CAST_OPERATION, "player": context.actor, "progress": progress.to_dict()},
    )


@dataclass(frozen=True, slots=True)
class ShuffledNonlandHandler:
    operation: str
    handler_id: str
    continuation_fields: tuple[str, ...]
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7j", "608.2c", "608.2g", "701.13a", "701.20a", "701.24a")
    capability_dependencies: tuple[str, ...] = SHUFFLED_NONLAND_REVEAL_DEPENDENCIES
    private_data: tuple[str, ...] = ("the unrevealed library before the first nonland",)
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("ShuffleLibraryIntent", "RevealLibraryCardsIntent", "ZoneMoveIntent",
                                      "LibrarySelectionIntent", "DiscoverCastIntent")
    replay_fixture: str = "shuffled-public-first-nonland-and-free-cast"
    test_modules: tuple[str, ...] = ("tests.test_shuffled_nonland_reveal",)

    def prepare(self, effect, context):
        fields = {"op", *self.continuation_fields}
        if (set(effect) != fields or effect["op"] != self.operation or effect["stack_ref"] != context.stack_ref
                or (effect["player"], context.stack_controller) != (context.actor, context.actor)
                or context.actor not in context.query.active_seats):
            raise SemanticChoiceError("The shuffled reveal requires its original resolving controller and stack item")
        try:
            return _reveal(effect, context) if self.operation == REVEAL else _offer(effect, context)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("The reveal and random-bottom actions do not accept a player response")


def shuffled_nonland_handlers():
    return (
        ShuffledNonlandHandler(REVEAL, "choice.library.shuffled-nonland-reveal.v1", ("player", "stack_ref")),
        ShuffledNonlandHandler(OFFER, "choice.library.shuffled-nonland-offer.v1", ("player", "stack_ref", "candidate")),
    )
