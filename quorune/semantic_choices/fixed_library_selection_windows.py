from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal

from ..library_battlefield_model import (
    BUDGETED_NONLAND_ENTRY_VERSION,
    LAND_COUNT_CREATURE_ENTRY_VERSION,
    PRIVATE_TOP_LAND_OPTIONAL_BOTTOM_VERSION,
    PRIVATE_TOP_LAND_OR_GOBLIN_VERSION,
    PRIVATE_TOP_LAND_OR_HAND_VERSION,
    PRIVATE_TOP_LAND_VERSIONS,
    RANDOM_REVEALED_CREATURE_ENTRY_VERSION,
    RevealedCreatureEntryFollowup,
    uses_revealed_creature_and_land_entry,
    validate_private_top_land_entry,
    validate_random_revealed_creature_entry,
)
from ..object_query import object_matches_query
from ..private_opponent_library_cast_model import uses_damage_library_cast_selection
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.blocked_damage_cast import represents_window
from ..rules.library_partition import LibraryPartitionError, partition_refs
from ..rules.library_selection import (
    LibrarySelectionArrangement,
    LibrarySelectionError,
    LibrarySelectionObjectIdentity,
)
from ..rules.library_selection_capability_shapes import (
    CHOSEN_TYPE_TOP_SELECTION_VERSION,
    DOUBLE_FACED_LIBRARY_CARD,
    FIXED_UP_TO_TWO_HAND_SELECTION_VERSION,
    PRIVATE_FIXED_TOP_TAKE_OR_GRAVEYARD_VERSION,
    REVEALED_PERMANENT_COUNTER_VERSION,
    REVEALED_PERMANENT_QUERY,
    REVEALED_TO_HAND_RANDOM_BOTTOM_VERSION,
    REVEALED_TOP_CREATURE_OR_GRAVEYARD_VERSION,
    REVEALED_TOP_HAND_LIFE_VERSION,
    REVEALED_TOP_HAND_OPPONENT_LIFE_VERSION,
    REVEALED_TOP_RANDOM_BOTTOM_VERSION,
    TOP_RANDOM_BOTTOM_VERSIONS,
    valid_revealed_permanent_counter,
    validate_chosen_type_top_selection,
    validate_private_fixed_top_take_or_graveyard,
    validate_revealed_top_creature_or_graveyard_effect,
    validate_revealed_top_hand_life,
    validate_revealed_top_hand_opponent_life,
)
from ..semantic_runtime.intents import (
    LibrarySelectionIntent,
    RevealLibraryCardsIntent,
)
from .context import ChoiceObjectView, SemanticChoiceQuery
from .model import (
    AutoContinue,
    LibraryPartitionChoice,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
    automatic_preparation,
    intent_completion,
    requested_preparation,
)
from .revealed_legendary_graveyard_treasure import TREASURE_SELECTED

_PRIVATE_SINGLETON_SELECTION_VERSIONS = (
    CHOSEN_TYPE_TOP_SELECTION_VERSION,
    PRIVATE_FIXED_TOP_TAKE_OR_GRAVEYARD_VERSION,
    *PRIVATE_TOP_LAND_VERSIONS,
)


def _eligible_groups(
    rows: Sequence[Any],
    groups: tuple[tuple[Any, ...], ...],
) -> tuple[tuple[str, ...], ...]:
    return tuple(
        tuple(
            row.ref
            for row in rows
            if any(
                row.double_faced_card if spec == DOUBLE_FACED_LIBRARY_CARD else object_matches_query(row, spec)
                for spec in group
            )
        )
        for group in groups
    )


def _slot_assignment_exists(
    selected: tuple[str, ...],
    eligible_groups: tuple[tuple[str, ...], ...],
) -> bool:
    def assign(index: int, remaining: tuple[int, ...]) -> bool:
        if index == len(selected):
            return True
        ref = selected[index]
        return any(
            ref in eligible_groups[group]
            and assign(
                index + 1,
                tuple(value for value in remaining if value != group),
            )
            for group in remaining
        )

    return assign(0, tuple(range(len(eligible_groups))))


def _looked_library_rows(
    query: SemanticChoiceQuery,
    player: str,
    count: int,
    *,
    require_owner: bool,
) -> tuple[ChoiceObjectView, ...]:
    rows = []
    for ref in query.library_refs(player, top_first=True)[:count]:
        row = query.object(ref, zones=("library",))
        if row is None or (require_owner and row.owner != player):
            raise SemanticChoiceError("A looked-at library card is absent from the actor query")
        rows.append(row)
    return tuple(rows)


def _identity(row: Any) -> LibrarySelectionObjectIdentity:
    try:
        return LibrarySelectionObjectIdentity(
            object_id=row.object_id,
            logical_object_id=row.logical_object_id,
            ref=row.ref,
        )
    except LibrarySelectionError as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _arrangement(effect, looked, selected, remainder):
    followup = effect.get("entry_followup")
    return LibrarySelectionArrangement(
        looked=looked, selected_refs=selected, remainder_refs=remainder,
        remainder_destination=effect["remainder_destination"], remainder_order=effect["remainder_order"],
        selected_destination=effect.get("selected_destination", "hand"), entry_tapped=effect.get("entry_tapped", False),
        entry_followup=RevealedCreatureEntryFollowup.from_dict(followup) if followup is not None else None,
    )


def _top_choice_options(effect, actor, row):
    try:
        if effect.get("schema_version") in PRIVATE_TOP_LAND_VERSIONS:
            predicate = validate_private_top_land_entry(effect, player=actor)
            choices = []
            if row is not None and object_matches_query(row, predicate):
                choices.append("put_onto_battlefield")
            if effect["schema_version"] == PRIVATE_TOP_LAND_OR_HAND_VERSION:
                return (*choices, "put_into_hand")
            if effect["schema_version"] == PRIVATE_TOP_LAND_OR_GOBLIN_VERSION:
                return (*choices, "keep_and_create_goblin")
            if row is not None and effect["schema_version"] == PRIVATE_TOP_LAND_OPTIONAL_BOTTOM_VERSION:
                choices.append("put_on_bottom")
            return (*choices, "keep")
        if effect.get("schema_version") == PRIVATE_FIXED_TOP_TAKE_OR_GRAVEYARD_VERSION:
            predicate = validate_private_fixed_top_take_or_graveyard(effect, player=actor)
        else:
            predicate = validate_chosen_type_top_selection(effect, actor=actor)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    options = []
    if row is not None and predicate is not None and object_matches_query(row, predicate):
        options.append("reveal_and_take")
    if effect["remainder_destination"] == "optional_graveyard":
        options.append("put_into_graveyard")
    return (*options, "keep")


def _current_library_top(query, actor):
    refs = query.library_refs(actor, top_first=True)
    if not refs:
        return None
    row = query.object(refs[0], zones=("library",))
    if row is None or row.owner != actor:
        raise SemanticChoiceError("The actor's private top card is unavailable")
    return row


def _public_top_destination_intent(actor, row, *, reason, stack_ref, take):
    arrangement = LibrarySelectionArrangement(
        looked=(_identity(row),), selected_refs=(row.ref,) if take else (),
        remainder_refs=() if take else (row.ref,), remainder_destination="graveyard",
        remainder_order="chosen", selected_destination="hand",
    )
    return LibrarySelectionIntent(actor, actor, arrangement, reason, stack_ref, True, True)


def _prepare_revealed_top_creature_or_graveyard(effect, context):
    actor = context.actor
    if actor != context.stack_controller:
        raise SemanticChoiceError("The public top procedure belongs to the resolving controller")
    try:
        validate_revealed_top_creature_or_graveyard_effect(effect, player=actor)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    top = _current_library_top(context.query, actor)
    if top is None:
        return automatic_preparation(continuation_effect=FrozenMap(effect), reason="The library is empty.")
    reveal = RevealLibraryCardsIntent(
        actor, actor, actor, (top.ref,), context.stack_label, public=True,
        announce_public_top=True, retain_public_top_visibility=True,
    )
    if "creature" in top.types:
        take = _public_top_destination_intent(actor, top, reason=context.stack_label, stack_ref=context.stack_ref, take=True)
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=(reveal, take),
            reason="Put the revealed creature card into your hand.",
        )
    return requested_preparation(
        prompt="Put the revealed card into your graveyard or leave it on top?",
        choice=ScalarChoice("choice", legal_values=("graveyard", "keep")),
        public_context=FrozenMap({"stack": context.stack_ref, "card": {"id": top.ref, "name": top.printed_name}}),
        continuation_effect=FrozenMap({**effect, "_original_top": _identity(top).to_dict(), "_reason": context.stack_label}),
        preparation_intents=(reveal,),
    )


def _complete_revealed_top_creature_or_graveyard(continuation, response, query):
    saved = thaw_value(continuation.effect)
    actor = continuation.semantic_frame.controller
    try:
        identity = LibrarySelectionObjectIdentity.from_dict(saved.pop("_original_top"))
        reason = saved.pop("_reason")
        validate_revealed_top_creature_or_graveyard_effect(saved, player=actor)
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    top = _current_library_top(query, actor)
    choice = response.get("choice")
    if (top is None or _identity(top) != identity or "creature" in top.types
            or choice not in ("graveyard", "keep") or type(reason) is not str or not reason):
        raise SemanticChoiceError("The optional graveyard destination requires the originally revealed noncreature")
    if choice == "keep":
        return SemanticChoiceCompletion()
    return intent_completion(
        intent=_public_top_destination_intent(
            actor, top, reason=reason, stack_ref=continuation.stack_ref, take=False,
        ),
    )


def _prepare_revealed_top_hand_life(effect, context, *, repeat_offer=None):
    from ..public_quantity_reductions import public_mana_value

    actor = context.actor
    if actor != context.stack_controller:
        raise SemanticChoiceError("The public top procedure belongs to the resolving controller")
    try:
        is_gain = False
        if effect.get("schema_version") == REVEALED_TOP_HAND_OPPONENT_LIFE_VERSION:
            life_result = {"op": validate_revealed_top_hand_opponent_life(effect, player=actor)}
        else:
            if repeat_offer is None:
                is_gain = validate_revealed_top_hand_life(effect, player=actor)
            life_result = {"op": "life", "player": actor} if is_gain else {"op": "lose_life", "player": actor}
        top = _current_library_top(context.query, actor)
        if top is None:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="There is no top card to reveal or move",
            )
        amount = public_mana_value({"mana_value": top.mana_value})
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    arrangement = LibrarySelectionArrangement(
        looked=(_identity(top),), selected_refs=(top.ref,), remainder_refs=(),
        remainder_destination="graveyard", remainder_order="chosen",
    )
    amount_key = "delta" if is_gain else "amount"
    effects = (FrozenMap({**life_result, amount_key: amount}),) if amount else ()
    following = (*effects, FrozenMap(repeat_offer)) if repeat_offer is not None else effects
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        intents=(
            RevealLibraryCardsIntent(actor, actor, actor, (top.ref,), context.stack_label, public=True),
            LibrarySelectionIntent(
                actor=actor, player=actor, arrangement=arrangement, reason=context.stack_label,
                source_stack_ref=context.stack_ref, looked_are_public=True, selected_are_public=True,
            ),
        ),
        reason="Apply the revealed mana value after the hand movement",
        prepend_effects=following,
    )


def _prepare_random_revealed_creature_entry(effect, context):
    actor = context.actor
    if actor != context.stack_controller:
        raise SemanticChoiceError("Random creature entry belongs to the resolving controller")
    try:
        count = validate_random_revealed_creature_entry(effect, player=actor)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    refs = context.query.library_refs(actor, top_first=True)[:count]
    selected = context.query.choice_candidate_refs()
    rows = tuple(context.query.object(ref, zones=("library",)) for ref in refs)
    if any(row is None or row.owner != actor or not row.physical_card for row in rows):
        raise SemanticChoiceError("Random creature entry requires the controller's exact revealed prefix")
    eligible = {row.ref for row in rows if "creature" in row.types}
    if len(selected) != min(1, len(eligible)) or not set(selected) <= eligible:
        raise SemanticChoiceError("Random creature entry lost its selected eligible card")
    auto_continue = AutoContinue("The random partition needs no decision")
    if not refs:
        return SemanticChoicePreparation(None, FrozenMap(effect), auto_continue=auto_continue)
    arrangement = _arrangement(effect, tuple(map(_identity, rows)), selected,
                               tuple(ref for ref in refs if ref not in selected))
    return SemanticChoicePreparation(
        None, FrozenMap(effect), auto_continue=auto_continue, preparation_intents=(
            RevealLibraryCardsIntent(actor, actor, actor, refs, context.stack_label,
                                     public=True, announce_public_prefix=True),
            LibrarySelectionIntent(actor, actor, arrangement, context.stack_label, context.stack_ref, True, False),
        ),
    )


def _private_top_after_entry(effect, context):
    raw = thaw_value(effect)
    attempted = raw.pop("_entry_attempt")
    if raw.get("schema_version") != PRIVATE_TOP_LAND_OR_GOBLIN_VERSION:
        raise SemanticChoiceError("A private land entry check requires its original Goblin result")
    try:
        validate_private_top_land_entry(raw, player=context.actor)
        identity = LibrarySelectionObjectIdentity.from_dict(attempted)
    except (LibrarySelectionError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    current = context.query.object(identity.ref, zones=("battlefield",))
    if current is not None and (current.object_id != identity.object_id
                                or current.logical_object_id == identity.logical_object_id):
        raise SemanticChoiceError("The committed land entry has an invalid incarnation")
    fallback = (FrozenMap(raw["otherwise_token"]),) if current is None else ()
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        reason="The land entry outcome is known",
        prepend_effects=fallback,
    )


def _prepare_private_library_top(effect, context):
    actor = context.actor
    if actor != context.stack_controller:
        raise SemanticChoiceError("The private top choice belongs to its resolving controller")
    if "_entry_attempt" in effect:
        return _private_top_after_entry(effect, context)
    row = _current_library_top(context.query, actor)
    choices = _top_choice_options(effect, actor, row)
    if row is None:
        fallback = (FrozenMap(effect["otherwise_token"]),) if effect.get("schema_version") == PRIVATE_TOP_LAND_OR_GOBLIN_VERSION else ()
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="The library is empty",
            prepend_effects=fallback,
        )
    continuation = FrozenMap({
        **dict(effect), "_choice_actor": actor, "_stack_label": context.stack_label,
        "_looked_objects": [_identity(row).to_dict()],
    })
    request = SemanticChoiceRequest(
        prompt="Choose what to do with the top card.",
        choice=ScalarChoice(field_name="choice", legal_values=choices),
        public_context=FrozenMap({
            "stack": context.stack_ref, "operation": "fixed_library_selection",
            "objects": [{"id": row.ref, "name": row.printed_name}],
        }),
    )
    return SemanticChoicePreparation(request, continuation, preparation_intents=(
        RevealLibraryCardsIntent(actor, actor, actor, (row.ref,), context.stack_label, public=False),
    ))


def _complete_private_library_top(continuation, response, query):
    effect = thaw_value(continuation.effect)
    actor = continuation.semantic_frame.controller
    if effect.pop("_choice_actor", None) != actor or actor not in query.active_seats:
        raise SemanticChoiceError("The private top choice is bound to its resolving controller")
    reason = effect.pop("_stack_label", None)
    looked = effect.pop("_looked_objects", ())
    row = _current_library_top(query, actor)
    if (type(reason) is not str or not reason or not isinstance(looked, list)
            or len(looked) != 1 or row is None):
        raise SemanticChoiceError("The private top choice requires a saved library incarnation")
    try:
        identity = LibrarySelectionObjectIdentity.from_dict(looked[0])
    except (LibrarySelectionError, TypeError, ValueError) as exc:
        raise SemanticChoiceError("The looked-at top identity is malformed") from exc
    if identity != _identity(row):
        raise SemanticChoiceError("The looked-at top card no longer matches its saved incarnation")
    choice = response.get("choice")
    if choice not in _top_choice_options(effect, actor, row):
        raise SemanticChoiceError("The chosen action is unavailable for the looked-at card")
    if choice == "keep":
        return SemanticChoiceCompletion()
    if choice == "keep_and_create_goblin":
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(effect["otherwise_token"]),))
    reveal = choice == "reveal_and_take"
    enter = choice == "put_onto_battlefield"
    bottom = choice == "put_on_bottom"
    take = reveal or enter or choice == "put_into_hand"
    arrangement = LibrarySelectionArrangement(
        looked=(identity,),
        selected_refs=(row.ref,) if take else (),
        remainder_refs=() if take else (row.ref,),
        remainder_destination="library_bottom" if take or bottom else "graveyard",
        remainder_order="chosen",
        selected_destination="battlefield" if enter else "hand",
        entry_tapped=enter,
    )
    intents = (LibrarySelectionIntent(
        actor=actor, player=actor, arrangement=arrangement, reason=reason,
        source_stack_ref=continuation.stack_ref, looked_are_public=False, selected_are_public=reveal,
    ),)
    if enter and effect.get("schema_version") == PRIVATE_TOP_LAND_OR_GOBLIN_VERSION:
        followup = FrozenMap({**effect, "_entry_attempt": identity.to_dict()})
        return SemanticChoiceCompletion(intents=intents, prepend_effects=(followup,))
    return SemanticChoiceCompletion(intents=intents)


def _selection_limits(
    effect: Mapping[str, Any],
    policy: str,
    refs: tuple[str, ...],
    eligible: Sequence[Sequence[str]],
) -> tuple[tuple[str, ...], int, int]:
    if policy == "up_to_any":
        effective_maximum = min(int(effect["maximum"]), len(refs))
        effective_minimum = min(int(effect["minimum"]), effective_maximum)
        legal_refs = refs
    elif policy == "fixed_any":
        effective_maximum = min(int(effect["maximum"]), len(refs))
        effective_minimum = effective_maximum
        legal_refs = refs
    else:
        legal_refs = tuple(
            dict.fromkeys(ref for group in eligible for ref in group)
        )
        effective_maximum = min(
            int(effect["maximum"]),
            len(legal_refs),
        )
        effective_minimum = (
            1
            if int(effect["minimum"]) > 0 and effective_maximum > 0
            else 0
        )
    if policy == "all_matching":
        effective_minimum = len(legal_refs)
        effective_maximum = len(legal_refs)
    return legal_refs, effective_minimum, effective_maximum


def _permanent_window(effect, actor, query, stack):
    from ..native_rules import native

    base = {key: value for key, value in effect.items() if key not in {"_remaining", "_stack", "_window"}}
    if not valid_revealed_permanent_counter(base, actor) or effect.get("_stack", stack) != stack:
        raise SemanticChoiceError("The revealed permanent selection lost its controller or instruction")
    remaining = effect.get("_remaining")
    for field in ("_remaining", "_window"):
        if field in effect and not isinstance(effect[field], (list, tuple)):
            raise SemanticChoiceError("The revealed identity sequence is malformed")
    count = 6 if remaining is None else len(remaining)
    if count > 6:
        raise SemanticChoiceError("Only the original reveal is available")
    rows = _looked_library_rows(query, actor, count, require_owner=True)
    looked = tuple(_identity(row) for row in rows)
    for field in ("_remaining", "_window"):
        if field not in effect:
            continue
        try:
            saved = tuple(LibrarySelectionObjectIdentity.from_dict(row) for row in effect[field])
        except LibrarySelectionError as exc:
            raise SemanticChoiceError("The revealed identity is malformed") from exc
        if saved != looked:
            raise SemanticChoiceError("The original revealed library identities changed")
    flags = [object_matches_query(row, REVEALED_PERMANENT_QUERY) for row in rows]
    pairs = native.native_revealed_land_hand_pairs([
        (eligible, eligible, row.ref in query.prohibited_library_entry_refs)
        for row, eligible in zip(rows, flags, strict=True)
    ])
    entries = tuple(rows[i - 1].ref for i, j in pairs if i and not j)
    hands = tuple(rows[j - 1].ref for i, j in pairs if j and not i)
    return rows, looked, entries, hands


def _prepare_permanent_window(effect, context):
    actor = context.actor
    if actor != context.stack_controller:
        raise SemanticChoiceError("Only the controller chooses revealed permanents")
    rows, looked, entries, hands = _permanent_window(effect, actor, context.query, context.stack_ref)
    refs = tuple(row.ref for row in rows)
    if not refs:
        return automatic_preparation(continuation_effect=FrozenMap(effect), reason="No cards remain")
    saved = dict(effect, _stack=context.stack_ref, _window=[row.to_dict() for row in looked])
    intents = ()
    if "_remaining" not in effect:
        intents = (RevealLibraryCardsIntent(actor, actor, actor, refs, context.stack_label, public=True),)
    if entries and "_remaining" not in effect:
        prompt = "Choose up to one permanent to enter with an indestructible counter."
        choice = ObjectChoice("cards", entries, ("library",), minimum=0, maximum=1, optional=True,
                              visibility="public", owner_relation="actor")
    else:
        saved["_remaining"] = saved["_window"]
        prompt = "Take up to one remaining permanent into hand and order the rest in your graveyard."
        choice = LibraryPartitionChoice(
            "cards", refs, visibility="public", legacy_destination=None,
            partitions=FrozenMap({
                "hand": {"order": "selection_order", "label": "Hand", "minimum": 0, "maximum": int(bool(hands))},
                "graveyard": {"order": "graveyard_top_to_bottom", "label": "Graveyard"},
            }),
        )
    request = SemanticChoiceRequest(prompt=prompt, choice=choice, public_context=FrozenMap({
        "stack": context.stack_ref, "operation": effect["op"],
        "objects": [{"id": row.ref, "name": row.printed_name} for row in rows],
    }))
    return SemanticChoicePreparation(request, FrozenMap(saved), preparation_intents=intents)


def _complete_permanent_window(continuation, response, query):
    effect = continuation.effect
    actor = continuation.semantic_frame.controller
    stack = continuation.stack_ref
    _, looked, entries, hands = _permanent_window(effect, actor, query, stack)
    raw = response.get("cards")
    entry = "_remaining" not in effect
    if (set(response) - {"action", "action_id", "choice_schema", "cards"}
            or response.get("action", "choose") != "choose" or "_window" not in effect
            or entry and not isinstance(raw, (tuple, list))
            or not entry and (not isinstance(raw, Mapping) or set(raw) != {"hand", "graveyard"})):
        raise SemanticChoiceError("Submit only the current revealed destination choices")
    try:
        selected = partition_refs(raw if entry else raw["hand"], field="cards")
        if len(selected) > 1 or any(ref not in (entries if entry else hands) for ref in selected):
            raise SemanticChoiceError("Choose at most one eligible remaining permanent")
        rest = tuple(row for row in looked if row.ref not in selected)
        remainder = (tuple(row.ref for row in rest) if entry
                     else partition_refs(raw["graveyard"], field="cards.graveyard"))
        arrangement = LibrarySelectionArrangement(
            looked, selected, remainder, "library_unchanged" if entry else "graveyard", "chosen",
            selected_destination="battlefield" if entry else "hand",
        ) if selected or not entry else None
    except (LibraryPartitionError, LibrarySelectionError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    intents = () if arrangement is None else (LibrarySelectionIntent(
        actor, actor, arrangement, continuation.note or "Revealed permanent selection", stack,
        looked_are_public=True, selected_are_public=entry,
    ),)
    repeat = None
    if entry and rest:
        repeat = FrozenMap({**{key: value for key, value in effect.items() if key != "_window"},
                            "_remaining": [row.to_dict() for row in rest]})
    return SemanticChoiceCompletion(intents=intents, repeat_effect=repeat)


def _prepare_library_window(effect, context):
    from ..rules.revealed_land_hand import VERSION

    if effect.get("schema_version") == REVEALED_PERMANENT_COUNTER_VERSION:
        return _prepare_permanent_window(effect, context)

    if effect.get("schema_version") == VERSION:
        from .revealed_land_hand import prepare

        return prepare(effect, context)
    from ..rules.defender_land_reveal import is_reveal, native

    if is_reveal(effect):
        player = effect.get("player")
        try:
            native.validate_defending_land(effect, player)
            row = _current_library_top(context.query, player) if player in context.query.active_seats else None
            intents = () if row is None else native.defending_land_intents(
                row, player, context.stack_label, context.stack_ref, globals(),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=intents,
            reason="Finish the defending player's library reveal.",
        )
    from .damage_library_cast_order import DAMAGE_SELECTED, prepare_damage_library_cast_commit

    if uses_damage_library_cast_selection(effect):
        if effect["player"] not in context.query.active_seats:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The original damaged player left the game.",
            )
        if DAMAGE_SELECTED in effect:
            return prepare_damage_library_cast_commit(effect, context)
    from ..rules.private_look_land_or_hand import PRIVATE_LOOK_LAND_OR_HAND_VERSION
    from .private_look_land_or_hand import prepare_private_land_hand

    if effect.get("schema_version") == PRIVATE_LOOK_LAND_OR_HAND_VERSION:
        return prepare_private_land_hand(effect, context)
    if TREASURE_SELECTED in effect:
        from .revealed_legendary_graveyard_treasure import prepare_legendary_treasure_commit

        return prepare_legendary_treasure_commit(effect, context)
    if effect.get("schema_version") == REVEALED_TOP_CREATURE_OR_GRAVEYARD_VERSION:
        return _prepare_revealed_top_creature_or_graveyard(effect, context)
    if effect.get("schema_version") == REVEALED_TOP_HAND_OPPONENT_LIFE_VERSION:
        return _prepare_revealed_top_hand_life(effect, context)
    if effect.get("schema_version") == REVEALED_TOP_HAND_LIFE_VERSION:
        from ..rules.repeat_top_hand_life import REPEAT_TOP_HAND_LIFE_FIELD
        from .repeat_top_hand_life import prepare_repeat_top_hand_life

        if REPEAT_TOP_HAND_LIFE_FIELD in effect:
            return prepare_repeat_top_hand_life(effect, context, _prepare_revealed_top_hand_life)
        return _prepare_revealed_top_hand_life(effect, context)
    if effect.get("schema_version") == RANDOM_REVEALED_CREATURE_ENTRY_VERSION:
        return _prepare_random_revealed_creature_entry(effect, context)
    if effect.get("schema_version") in _PRIVATE_SINGLETON_SELECTION_VERSIONS:
        return _prepare_private_library_top(effect, context)


def _library_selection_prompt(effect, choice, public_context, effective_maximum):
    if represents_window(effect):
        return SemanticChoiceRequest(
            prompt="Exile up to one nonland card. The rest go to the bottom in a random order.",
            choice=choice, public_context=public_context,
        )
    if effect.get("schema_version") == FIXED_UP_TO_TWO_HAND_SELECTION_VERSION:
        remainder = ("Order the rest into your graveyard." if effect["remainder_destination"] == "graveyard"
                     else "The rest go to the bottom of your library in a random order.")
        return SemanticChoiceRequest(
            prompt=f"Choose up to {effective_maximum} looked-at card(s) to put into your hand. {remainder}",
            choice=choice, public_context=public_context,
        )
    if effect.get("schema_version") == BUDGETED_NONLAND_ENTRY_VERSION:
        budget = effect["total_mana_value_max"]
        return SemanticChoiceRequest(
            prompt=f"Put any number of nonland permanent cards with total mana value {budget} or less onto the battlefield. The rest go to the bottom in a random order.",
            choice=choice, public_context=public_context,
        )
    if effect.get("schema_version") == LAND_COUNT_CREATURE_ENTRY_VERSION:
        return SemanticChoiceRequest(
            prompt="Reveal up to one eligible creature card and put it onto the battlefield. The rest go to the bottom in a random order.",
            choice=choice, public_context=public_context,
        )
    if uses_revealed_creature_and_land_entry(effect):
        return SemanticChoiceRequest(
            prompt="Choose up to one creature card and one land card to put onto the battlefield. "
                   "The rest go to the bottom in a random order.",
            choice=choice, public_context=public_context,
        )
    if effect.get("schema_version") == REVEALED_TOP_RANDOM_BOTTOM_VERSION:
        return SemanticChoiceRequest(
            prompt="Reveal up to one creature or land and keep it on top. "
                   "The rest go to the bottom in a random order.",
            choice=choice, public_context=public_context,
        )
    if effect.get("schema_version") == REVEALED_TO_HAND_RANDOM_BOTTOM_VERSION:
        return SemanticChoiceRequest(
            prompt="Reveal up to one eligible creature or planeswalker and put it into your hand. "
                   "The rest go to the bottom in a random order.",
            choice=choice, public_context=public_context,
        )
    return SemanticChoiceRequest(
        prompt=(
            "Choose up to one looked-at card to keep on top. The rest go to the bottom in a random order."
            if effect.get("schema_version") in TOP_RANDOM_BOTTOM_VERSIONS else
            f"Choose up to {effective_maximum} looked-at card(s) to keep on top; exile the rest."
            if effect.get('selected_destination')=='library_top' else
            "Choose the looked-at cards to put onto the battlefield and complete the remainder ordering."
            if effect.get('selected_destination')=='battlefield' else
            "Choose the looked-at cards to put into your hand and complete the remainder ordering."
        ),
        choice=choice,
        public_context=public_context,
    )
