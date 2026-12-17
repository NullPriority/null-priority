"""Collect and commit the private finds from one APNAP search round."""

from dataclasses import replace

from ..errors import GameRuleError
from ..rules.library_partition import place_private_library_find_on_top
from ..rules.library_search_rules import controlled_own_library_search, library_search_constraint
from ..rules.library_selection import LibrarySelectionObjectIdentity
from ..rules.opponent_library_search import committed_own_library_search_batch
from ..rules.targeted_search_round import (
    ROUND_FIELD, PrivateFind, TargetedSearchRound, one_private_library_search, target_pair_search_effect,
    target_player_search_effect,
)
from ..zone_transitions import ZoneTransitionOwner
from .controlled_search import apply_controlled_finds, resolve_controlled_find_controllers


def _participants(host, item):
    targets = tuple(target for target in item.targets if target is not None)
    order = tuple(seat for seat in host.apnap_order() if seat in targets)
    program = host.semantics.get(item.semantic_key)
    originals = tuple(dict(effect) for effect in program.effects) if program else ()
    pair = target_pair_search_effect()
    single = target_player_search_effect()
    expected, target_count = (single, 1) if originals == (single,) else (pair, 2)
    if (item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or len(item.targets) != target_count or not 1 <= len(targets) <= target_count or len(order) != len(targets)
            or originals != (expected,)
            or target_count == 1 and item.kind not in {"activated_ability", "activated_ability_copy"}
            or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("The private search round lost its original resolving targets")
    return order, expected


_WINDOWS = "private_round_windows"


_AUTHORITY = "private_round_authority"


def _capture_authority(host, item, windows):
    from ..permissions import current_turn_controller

    result = {}
    for seat in windows:
        control = controlled_own_library_search(host, item, seat, ("library",))
        result[seat] = {
            "search": control.to_dict() if control else None,
            "turn": current_turn_controller(host.state, seat),
        }
    return result


def inspection_payload(host, item, windows):
    """Bind parallel looks to the original stack item and live controllers."""
    if len(windows) < 2:
        return {}
    return {_WINDOWS: windows, _AUTHORITY: _capture_authority(host, item, windows)}


def _viewer(state, item, seat, authority):
    from ..library_search_control import LibrarySearchControl
    from ..permissions import current_turn_controller

    if authority["turn"] != current_turn_controller(state, seat):
        return None
    if authority["search"] is not None:
        control = LibrarySearchControl.from_dict(authority["search"])
        if control.stack != item.ref or not control.live_in(state, seat):
            return None
        if control.controller is not None:
            return control.controller.controller
    return authority["turn"] or seat


def pending_search_views(state, principal):
    """Read-only inspection metadata. Never issue another choice or reveal a prior find."""
    decision = state.pending_decision
    if (decision is None or decision.kind != "semantic.search" or decision.role != "pilot"
            or decision.responses or len(decision.actors) != 1 or not state.stack
            or _AUTHORITY not in decision.continuation or not principal.startswith("pilot:")):
        return {}
    from ..permissions import CapabilityManager
    from ..replacement.immutable import thaw_value
    from .fixed_opponent_land_search import opponent_inspection_seats
    from .model import SelectionContract, decode_selection_continuation
    from .searching import SEARCH_OPERATION_ID, SearchWindow

    try:
        item = state.stack[-1]
        actor, = decision.actors
        data = decision.continuation
        selection = decode_selection_continuation(
            data, expected_contract=SelectionContract.SEARCH, expected_operation_id=SEARCH_OPERATION_ID,
        )
        if (selection.actor != actor or selection.stack_ref != item.ref
                or selection.visibility != "actor_private" or selection.state_revision != decision.created_revision
                or item.context.get("currently_resolving") is not True):
            return {}
        if ROUND_FIELD in data:
            current = TargetedSearchRound.from_dict(data[ROUND_FIELD])
            if (current.next_seat != actor or set(current.seats) != set(item.targets)
                    or thaw_value(selection.payload["effect"]) != one_private_library_search()):
                return {}
            seats = current.seats
            _validate_prior_windows(current, data[_WINDOWS])
        else:
            seats = opponent_inspection_seats(item, actor, selection.payload["effect"])
        windows, authority = data[_WINDOWS], data[_AUTHORITY]
        if len(seats) < 2 or set(windows) != set(seats) or set(authority) != set(seats):
            return {}
        chooser = _viewer(state, item, actor, authority[actor])
        if chooser is None:
            return {}
        capability = CapabilityManager(state).capability_for(CapabilityManager.pilot_principal(chooser))
        if capability is None or capability.actor != actor:
            return {}
        result = {}
        for seat in seats:
            player = state.players[seat]
            viewer = _viewer(state, item, seat, authority[seat])
            if not player.in_game or viewer is None:
                return {}
            window = SearchWindow(tuple(tuple(row) for row in windows[seat]))
            if seat == actor and decision.payload_by_actor[actor].get("search_window") != window.rows():
                return {}
            ids = player.zones["library"]
            if len(window.cards) > len(ids) or [row[0] for row in window.cards] != ids[len(ids) - len(window.cards):]:
                return {}
            for oid, logical, ref, name in window.cards:
                card = state.cards[oid]
                if (card.owner != seat or card.zone != "library"
                        or (card.logical_object_id, card.ref, card.printed_name) != (logical, ref, name)):
                    return {}
            # Validate the entire simultaneous snapshot, including other
            # players' windows, before projecting only authorized rows.
            if CapabilityManager.pilot_principal(viewer) == principal:
                result[seat] = window.rows()
        return result
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, GameRuleError):
        return {}


def validate_inspection(decision, expected):
    # Older decisions do not expose a parallel view.
    if (_AUTHORITY not in decision.continuation and _WINDOWS in decision.continuation
            and ROUND_FIELD not in decision.continuation):
        raise GameRuleError("The opponent inspection lost its authority")
    if _AUTHORITY in decision.continuation and (
            not expected or any(decision.continuation.get(key) != value for key, value in expected.items())):
        raise GameRuleError("The simultaneous inspection or its authority changed")


def capture_search_windows(host, participants):
    from .searching import SearchWindow

    return {
        seat: SearchWindow.capture(host, seat, seat).snapshot()
        for seat in participants if not library_search_constraint(host, seat).prohibited
    }


def begin_round(host, item, effect, *, remaining, destination, note, instruction_pointer):
    participants, original = _participants(host, item)
    targets = [target for target in item.targets if target is not None]
    if type(effect.get(ROUND_FIELD)) is not int or effect != {**original, "targeted_players": targets}:
        raise GameRuleError("The private search round requires its revalidated player targets")
    _advance_round(host, item, TargetedSearchRound(participants), remaining, destination, note,
                   instruction_pointer, capture_search_windows(host, participants))


def _advance_round(host, item, round_state, remaining, destination, note, instruction_pointer, windows):
    from .searching import SearchWindow

    while (seat := round_state.next_seat) is not None:
        if seat in windows:
            host._issue_semantic_search(
                item=item, seat=seat, effect=one_private_library_search(), remaining=remaining,
                destination=destination, note=note, instruction_pointer=instruction_pointer,
                extra_continuation={ROUND_FIELD: round_state.to_dict(), _WINDOWS: windows,
                                    **inspection_payload(host, item, windows)},
                round_window=SearchWindow(tuple(tuple(row) for row in windows[seat])),
            )
            return
        round_state = replace(round_state, findings=(*round_state.findings, PrivateFind(seat, None, None)))
    _commit_round(host, item, round_state)
    host._continue_resolution(
        stack_ref=item.ref, effects=list(remaining), destination=destination, note=note,
        instruction_pointer=instruction_pointer + 1,
    )


def _validate_prior_windows(state, windows):
    """Reject impossible earlier choices before projecting or resuming a round."""
    for find in state.findings:
        rows = windows.get(find.seat, ())
        if ((find.choice_id is not None) != (find.seat in windows)
                or bool(rows) != (find.card is not None)
                or (find.card is not None and not any(
                    tuple(row[:3]) == (find.card.object_id, find.card.logical_object_id, find.card.ref)
                    for row in rows
                ))):
            raise GameRuleError("An earlier private find changed its inspection")


def validate_round_choice(host, item, decision, seat, effect):
    if ROUND_FIELD not in decision.continuation:
        return None
    state = TargetedSearchRound.from_dict(decision.continuation[ROUND_FIELD])
    participants, _ = _participants(host, item)
    if (state.seats != participants or state.next_seat != seat
            or library_search_constraint(host, seat).prohibited or effect != one_private_library_search()):
        raise GameRuleError("The private search decision changed its original actor or instruction")
    # Old pending checkpoints predate the snapshot. No library mutations
    # are committed between the decisions in this closed instruction.
    current_windows = capture_search_windows(host, participants)
    _validate_prior_windows(state, current_windows)
    if _WINDOWS in decision.continuation and decision.continuation[_WINDOWS] != current_windows:
        raise GameRuleError("The simultaneous private library views changed")
    if _WINDOWS in decision.continuation:
        from .searching import SearchWindow

        current = SearchWindow(tuple(tuple(row) for row in current_windows[seat]))
        if decision.payload_by_actor[seat].get("search_window") != current.rows():
            raise GameRuleError("The issued private search view changed")
    expected = inspection_payload(host, item, current_windows)
    # Older checkpoints can resume ordinary self-searches. Never reconstruct
    # delegated viewing rights from a later turn or search controller.
    if _AUTHORITY not in decision.continuation and any(
        row["search"] is not None or row["turn"] is not None
        for row in expected.get(_AUTHORITY, {}).values()
    ):
        raise GameRuleError("Missing delegated simultaneous search authority")
    validate_inspection(decision, expected)
    return state


def complete_round_choice(host, decision, context, values, zones):
    if (set(context.response) - {"action", "choice_schema", "search_cards"}
            or context.response.get("search_cards") is None):
        raise GameRuleError("Choose the exact offered private search card or the empty selection")
    round_state = validate_round_choice(host, context.item, decision, context.seat, context.effect)
    winners = resolve_controlled_find_controllers(
        host, decision, item=context.item, actor=context.seat, zones=zones, refs=values,
    )
    if winners is None:
        return
    identity = None
    if values:
        card = host._resolve_object(context.seat, values[0], zones={"library"}, owned_only=True)
        identity = LibrarySelectionObjectIdentity(card.object_id, card.logical_object_id, card.ref)
    find = PrivateFind(context.seat, decision.decision_id, identity, winners[0] if winners else None)
    _advance_round(
        host, context.item, replace(round_state, findings=(*round_state.findings, find)),
        context.continuation["remaining"], context.continuation["destination"],
        context.continuation["note"], context.frame["instruction_pointer"],
        (decision.continuation[_WINDOWS] if _WINDOWS in decision.continuation
         else capture_search_windows(host, round_state.seats)),
    )


def _current_finds(host, item, results):
    found = {}
    for result in results:
        seat = result.seat
        prohibited = library_search_constraint(host, seat).prohibited
        if prohibited != (result.choice_id is None):
            raise GameRuleError("The private search round changed a player's opportunity to search")
        if prohibited:
            continue
        refs = {entry["id"] for entry in host._semantic_search_options(seat, one_private_library_search())}
        if (result.card is None) != (not refs):
            raise GameRuleError("The private search round lost its mandatory find")
        if result.card is None:
            continue
        original = result.card
        card = host.state.cards.get(original.object_id)
        if (card is None or card.owner != seat or card.zone != "library"
                or (card.logical_object_id, card.ref) != (original.logical_object_id, original.ref)
                or card.ref not in refs):
            raise GameRuleError("An original private library find no longer matches")
        control = controlled_own_library_search(host, item, seat, ("library",))
        controllers = {source.controller for source in control.replacements} if control else set()
        if ((result.destination_controller is None) != (not controllers)
                or (controllers and result.destination_controller not in controllers)):
            raise GameRuleError("The private search round lost its exact find replacement")
        found[seat] = card
    return found


def _commit_round(host, item, round_state):
    results = round_state.findings
    found = _current_finds(host, item, results)
    searchers = (result.seat for result in results if result.choice_id is not None)
    with committed_own_library_search_batch(host, searchers=searchers):
        _commit_finds(host, item, round_state, found)


def _commit_finds(host, item, round_state, found):
    ordinary = dict(found)
    owner = ZoneTransitionOwner(host)
    reason = f"{item.label} resolved"
    for result in round_state.findings:
        seat = result.seat
        if result.choice_id is None:
            host._log(seat, "library.search.prohibited", f"{seat} could not search their library.",
                      {"source": item.ref}, importance=1)
            continue
        if result.destination_controller is not None:
            apply_controlled_finds(host, actor=seat, zones=("library",),
                                   refs=(found[seat].ref,), controllers=(result.destination_controller,))
            ordinary.pop(seat)
        host._log_semantic_search_result(
            seat, item, one_private_library_search(), destination_spec="library_top", destination="library",
            moved=(() if seat not in ordinary else (ordinary[seat],)),
        )
    for seat in round_state.seats:
        card = ordinary.get(seat)
        owner.shuffle_library(seat, reason=reason, excluded_object_ids=(card.object_id,) if card else ())
    for seat, card in ordinary.items():
        place_private_library_find_on_top(host.state, seat, card.object_id)
