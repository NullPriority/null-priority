"""Issue the optional play after the shared-type reveal is committed."""

from collections.abc import Mapping

from ..discover_model import discover_options_fingerprint, discover_zone_counter
from ..replacement.immutable import FrozenMap
from ..rules.library_selection import LibrarySelectionArrangement
from ..rules.shared_type_library_model import uses_land_count_reveal
from ..semantic_runtime.intents import DrawCardsIntent, ZoneMoveIntent
from ..semantic_runtime.library_selection_intent import LibrarySelectionIntent
from .fixed_library_selection import _current_library_top, _identity
from ..rules.shared_type_library_play_model import (
    DRAW_STAGE, PUT_LAND_STAGE, revealed_top_followup_identity,
    ResolvingSharedTypeLibraryPlayIntent, revealed_shared_type_card, unissued_shared_type_play,
)
from .model import (
    CastOrDeclineChoice, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
)
from .model import automatic_preparation, intent_completion, requested_preparation


def _bottom_revealed_card(query, *, actor, stack_ref, reason, identity):
    top = _current_library_top(query, actor)
    if top is None or _identity(top) != identity:
        raise ValueError("The public revealed-card incarnation changed before its bottom result")
    return LibrarySelectionIntent(
        actor=actor, player=actor, arrangement=LibrarySelectionArrangement(
            looked=(identity,), selected_refs=(), remainder_refs=(identity.ref,),
            remainder_destination="library_bottom", remainder_order="chosen",
        ), reason=reason, source_stack_ref=stack_ref, looked_are_public=True, selected_are_public=False,
    )


def _same_revealed_top(query, actor, identity):
    current = _current_library_top(query, actor)
    if current is None or _identity(current) != identity:
        return None
    if not current.physical_card or current.face_down or current.phased_out:
        raise ValueError("The original revealed card is not an available library card")
    return current


def prepare_revealed_top_followup(effect, context):
    actor = context.actor
    identity = revealed_top_followup_identity(effect, actor=actor, stack_ref=context.stack_ref)
    if actor != context.stack_controller or actor not in context.query.active_seats:
        raise ValueError("The revealed card belongs to the original resolving controller")
    top = _same_revealed_top(context.query, actor, identity)
    if top is not None and effect["_shared_type_stage"] == DRAW_STAGE:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect), reason="The same revealed card is still on top",
            intent=DrawCardsIntent(actor, 1, context.stack_label),
        )
    if top is not None and "land" in top.types:
        return requested_preparation(
            prompt=f"Put {top.printed_name} onto the battlefield tapped?",
            choice=ScalarChoice("choice", ("put", "decline")),
            public_context=FrozenMap({"stack": context.stack_ref, "objects": [{"id": top.ref, "name": top.printed_name}]}),
            continuation_effect=FrozenMap(effect),
        )
    return automatic_preparation(
        continuation_effect=FrozenMap(effect), reason="No original revealed card qualifies for this instruction",
    )


def complete_revealed_land(continuation, response, query):
    actor = continuation.semantic_frame.controller
    effect = continuation.effect
    identity = revealed_top_followup_identity(effect, actor=actor, stack_ref=continuation.stack_ref)
    top = _same_revealed_top(query, actor, identity)
    if (actor not in query.active_seats or top is None or "land" not in top.types
            or effect["_shared_type_stage"] != PUT_LAND_STAGE
            or set(response) - {"action", "action_id", "choice", "choice_schema"}
            or response.get("choice") not in ("put", "decline")):
        raise ValueError("Choose the original revealed land or decline")
    if response["choice"] == "decline":
        return SemanticChoiceCompletion()
    return intent_completion(ZoneMoveIntent(
        actor, top.ref, ("library",), "battlefield", effect["_stack_label"],
        owned_only=True, new_controller=actor, tapped_policy="tapped",
        expected_zone_change_counter=discover_zone_counter(identity),
    ))


def prepare_shared_type_play(effect, context):
    try:
        identity, comparison = revealed_shared_type_card(effect, actor=context.actor)
    except (ValueError, TypeError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if context.actor != context.stack_controller:
        raise SemanticChoiceError("The revealed card play belongs to the resolving controller")
    options = tuple(context.query.authorized_cast_options())
    mandatory = comparison is None
    selection = "cast" if mandatory else "play"
    if not options:
        try:
            intents = (_bottom_revealed_card(
                context.query, actor=context.actor, stack_ref=context.stack_ref, reason=context.stack_label,
                identity=identity,
            ),) if mandatory and not uses_land_count_reveal(effect) else ()
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=intents,
            reason="The revealed card cannot be " + ("cast" if mandatory else "played"),
        )
    return requested_preparation(
        prompt=f"{selection.title()} the revealed card without paying its mana cost?",
        choice=CastOrDeclineChoice(options, selection=selection),
        public_context=FrozenMap({"stack": context.stack_ref, "cast_options": list(options)}),
        continuation_effect=FrozenMap({**effect, "_stack_ref": context.stack_ref,
            "_options_fingerprint": discover_options_fingerprint(options)}),
    )


def complete_shared_type_play(continuation, response, query):
    effect = continuation.effect
    actor = continuation.semantic_frame.controller
    try:
        identity, comparison = revealed_shared_type_card(effect, actor=actor, issued_stack=continuation.stack_ref)
        if actor not in query.active_seats:
            raise ValueError("The controller can no longer play the revealed card")
        action = response.get("choice")
        fields = {key: value for key, value in response.items()
                  if key not in {"action", "action_id", "choice", "choice_schema", "cast"}}
        submitted = response.get("cast")
        if submitted is not None and (not isinstance(submitted, Mapping) or fields.keys() & submitted.keys()):
            raise ValueError("The play response must supply each field once")
        selected = {**(submitted or {}), **fields}
        if uses_land_count_reveal(effect):
            if (_same_revealed_top(query, actor, identity) is None
                    or discover_options_fingerprint(tuple(query.authorized_cast_options())) != effect["_options_fingerprint"]):
                raise ValueError("The revealed library card or its legal spell choices changed")
            if action == "decline" and not selected and submitted is None:
                return SemanticChoiceCompletion()
            if action != "cast" or selected.get("cast_method") is not None:
                raise ValueError("Choose one ordinary spell face or decline")
        if action == "decline" and not selected:
            intents = (_bottom_revealed_card(
                query, actor=actor, stack_ref=continuation.stack_ref, reason=effect["_stack_label"], identity=identity,
            ),) if comparison is None else ()
            return SemanticChoiceCompletion(intents=intents)
        selection = "cast" if comparison is None else "play"
        options = tuple(query.authorized_cast_options())
        if action != selection or discover_options_fingerprint(options) != effect["_options_fingerprint"]:
            raise ValueError("Choose one current revealed-card play")
        requested = selected.get("cost_option")
        legal = [option for option in options if requested is None or option["id"] == requested]
        if len(legal) != 1:
            raise ValueError("Choose one issued face and price")
        return intent_completion(
            intent=ResolvingSharedTypeLibraryPlayIntent(
                actor, continuation.stack_ref, unissued_shared_type_play(effect),
                effect["_options_fingerprint"], FrozenMap({**selected, "cost_option": legal[0]["id"]}),
            ),
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
