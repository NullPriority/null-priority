"""One sealed public reveal with independent optional entry and hand roles."""
from ..rules.revealed_land_hand import valid
from ..native_rules import native
from ..object_predicate import ObjectQuerySpec
from ..object_query import object_matches_query
from ..replacement.immutable import FrozenMap
from ..rules.library_selection import LibrarySelectionArrangement
from ..semantic_runtime.intents import LibrarySelectionIntent, RevealLibraryCardsIntent
from .model import (
    AutoContinue, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion


def _window(effect, actor, query):
    from .fixed_library_selection import _identity, _looked_library_rows

    if not valid(effect, actor):
        raise SemanticChoiceError("The revealed land and hand descriptor changed")
    rows = _looked_library_rows(query, actor, effect["look_count"], require_owner=True)
    land = ObjectQuerySpec(zones=("library",), types_all=("land",))
    hand = ObjectQuerySpec(zones=("library",), subtypes_any=(effect["hand_subtype"],))
    pairs = native.native_revealed_land_hand_pairs([
        (object_matches_query(row, land), object_matches_query(row, hand),
         row.ref in query.prohibited_library_entry_refs) for row in rows
    ])
    return rows, tuple(_identity(row) for row in rows), {
        f"Battlefield {entry}, hand {take}": (entry, take) for entry, take in pairs
    }


def _intent(actor, stack, reason, looked, pair):
    _, take = pair
    selected = tuple(looked[i - 1].ref for i in pair if i)
    arrangement = LibrarySelectionArrangement(
        looked=looked, selected_refs=selected,
        remainder_refs=tuple(row.ref for row in looked if row.ref not in selected),
        remainder_destination="library_bottom", remainder_order="random",
        selected_destination="battlefield", entry_tapped=True,
        split_hand_ref=looked[take - 1].ref if take else None,
    )
    return LibrarySelectionIntent(actor, actor, arrangement, reason, stack,
                                  looked_are_public=True, selected_are_public=False)


def prepare(effect, context):
    actor = context.actor
    if context.stack_controller != actor:
        raise SemanticChoiceError("Only the resolving controller chooses")
    rows, looked, options = _window(effect, actor, context.query)
    intents = ()
    if rows:
        intents = (RevealLibraryCardsIntent(actor, actor, actor, tuple(row.ref for row in rows),
                                            context.stack_label, public=True),)
    if len(options) == 1:
        if rows:
            intents += (_intent(actor, context.stack_ref, context.stack_label, looked, (0, 0)),)
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=intents,
            reason="No eligible cards",
        )
    request = SemanticChoiceRequest(
        prompt=("Choose a tapped land and a card for your hand (0 skips either). " +
                ", ".join(f"{i}. {row.printed_name}" for i, row in enumerate(rows, 1))),
        choice=ScalarChoice("choice", legal_values=tuple(options)),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"],
                                  "objects": [{"id": row.ref, "name": row.printed_name} for row in rows]}),
    )
    saved = FrozenMap({**effect, "_window": [row.to_dict() for row in looked],
                       "_choices": tuple(options), "_stack": context.stack_ref})
    return SemanticChoicePreparation(request, saved, preparation_intents=intents)


def complete(continuation, response, query):
    actor = continuation.semantic_frame.controller
    saved = continuation.effect
    effect = {k: v for k, v in saved.items() if k not in {"_window", "_choices", "_stack"}}
    _, looked, options = _window(effect, actor, query)
    choice = response.get("choice")
    if (set(response) - {"action", "action_id", "choice", "choice_schema"}
            or response.get("action", "choose") != "choose"
            or saved.get("_stack") != continuation.stack_ref
            or saved.get("_window") != tuple(FrozenMap(row.to_dict()) for row in looked)
            or type(choice) is not str or choice not in options or choice not in saved.get("_choices", ())):
        raise SemanticChoiceError("Choose two distinct eligible cards from the original reveal")
    return intent_completion(
        intent=_intent(
            actor, continuation.stack_ref, continuation.note or "Revealed library selection", looked, options[choice],
        ),
    )
