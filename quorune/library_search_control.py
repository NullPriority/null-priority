"""Authority retained solely for an opponent's current search decision."""

from collections.abc import Mapping
from dataclasses import dataclass


CONTROL_FIELD = "controlled_library_search"
FIND_FIELD = "found_search_election"
RESULT_CHOICE = "search.exile_replacement"
CONTROL_KINDS = frozenset({"semantic.search", "search.fetch", "semantic.choice", RESULT_CHOICE})


@dataclass(frozen=True, slots=True)
class SearchControlSource:
    ref: str
    identity: str
    controller: str
    timestamp: int

    def __post_init__(self):
        if (any(type(value) is not str or not value for value in (self.ref, self.identity, self.controller))
                or type(self.timestamp) is not int or self.timestamp < 0):
            raise ValueError("Search authority requires a current source incarnation")

    def to_dict(self):
        return {"ref": self.ref, "identity": self.identity, "controller": self.controller,
                "timestamp": self.timestamp}

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw, Mapping) or set(raw) != {"ref", "identity", "controller", "timestamp"}:
            raise ValueError("Search-control source fields changed")
        return cls(**raw)

    def live_in(self, state):
        player = state.players.get(self.controller)
        if player is None or not player.in_game:
            return False
        return any(
            (card.ref, card.logical_object_id, card.controller, card.zone_timestamp)
            == (self.ref, self.identity, self.controller, self.timestamp)
            for oid in player.zones["battlefield"] if (card := state.cards.get(oid)) is not None
            and card.zone == "battlefield" and not card.phased_out
        )


@dataclass(frozen=True, slots=True)
class LibrarySearchControl:
    stack: str
    searcher: str
    controller: SearchControlSource | None
    replacements: tuple[SearchControlSource, ...]

    def __post_init__(self):
        if (type(self.stack) is not str or not self.stack or type(self.searcher) is not str or not self.searcher
                or not isinstance(self.replacements, tuple)
                or any(not isinstance(value, SearchControlSource) or value.controller == self.searcher
                       for value in self.replacements)
                or self.controller is not None and (
                    not isinstance(self.controller, SearchControlSource) or self.controller.controller == self.searcher
                ) or not (self.controller is not None or self.replacements)
                or len({value.ref for value in self.replacements}) != len(self.replacements)):
            raise ValueError("Search control requires the original searcher and distinct opposing sources")

    def to_dict(self):
        return {"schema_version": 1, "stack": self.stack, "searcher": self.searcher,
                "controller": self.controller.to_dict() if self.controller is not None else None,
                "replacements": [source.to_dict() for source in self.replacements]}

    @classmethod
    def from_dict(cls, raw):
        if (not isinstance(raw, Mapping) or set(raw) != {"schema_version", "stack", "searcher", "controller", "replacements"}
                or type(raw["schema_version"]) is not int or raw["schema_version"] != 1
                or not isinstance(raw["replacements"], (list, tuple))):
            raise ValueError("Search control requires its exact pending decision data")
        controller = SearchControlSource.from_dict(raw["controller"]) if raw["controller"] is not None else None
        return cls(raw["stack"], raw["searcher"], controller,
                   tuple(SearchControlSource.from_dict(source) for source in raw["replacements"]))

    def election_payload(self, ref):
        offered_refs = [source.ref for source in self.replacements]
        return {
            "prompt": "Choose which effect exiles this card and grants permission to play it.",
            "found_card": ref,
            "options": [{"id": ref, "label": f"Exile with {ref}"} for ref in offered_refs],
        }

    def live_in(self, state, actor):
        player = state.players.get(actor)
        return (actor == self.searcher and player is not None and player.in_game
                and bool(state.stack and state.stack[-1].ref == self.stack)
                and (self.controller is None or self.controller.live_in(state))
                and all(source.live_in(state) for source in self.replacements))


def _selection(kind, continuation):
    from .selection.model import SelectionContract, decode_selection_continuation
    from .selection.searching import FETCH_OPERATION_ID, SEARCH_OPERATION_ID

    return decode_selection_continuation(
        continuation, expected_contract=SelectionContract.SEARCH,
        expected_operation_id=FETCH_OPERATION_ID if kind == "search.fetch" else SEARCH_OPERATION_ID,
    )


def _matches_instruction(control, kind, continuation, revision, decision_id):
    """Recheck the underlying search, including when an election suspends it."""
    from .selection.controlled_search import is_registered_library_search
    from .selection.searching import _search_zones
    from .semantic_choices.model import SemanticChoiceContinuation

    # Decode the retained search independently. Python equality alone accepts
    # bools in place of timestamps and schema versions in nested records.
    if (not isinstance(continuation, Mapping)
            or LibrarySearchControl.from_dict(continuation.get(CONTROL_FIELD)) != control
            or type(decision_id) is not str or not decision_id
            or type(revision) is not int or revision < 0):
        return False
    if kind == "semantic.choice":
        choice = SemanticChoiceContinuation.from_dict(
            {key: value for key, value in continuation.items() if key != CONTROL_FIELD}
        )
        return (choice.stack_ref == choice.semantic_frame.stack_object == control.stack
                and choice.semantic_frame.pending_choice_id in (None, decision_id)
                and is_registered_library_search(choice.effect))
    if kind not in ("semantic.search", "search.fetch"):
        return False
    selection = _selection(kind, continuation)
    if (selection.stack_ref != control.stack or selection.actor != control.searcher
            or selection.visibility != "actor_private" or selection.state_revision != revision):
        return False
    if kind == "search.fetch":
        return True
    effect = selection.payload.get("effect")
    frame = selection.payload.get("semantic_frame")
    # Issuance precedes attachment of the new decision ID to the frame.
    return (isinstance(frame, Mapping) and frame.get("stack_object") == control.stack
            and frame.get("pending_choice_id") in (None, decision_id)
            and isinstance(frame.get("locals"), Mapping)
            and frame["locals"].get("searching_player") == control.searcher
            and isinstance(effect, Mapping) and effect.get("library_player") in (None, control.searcher)
            and "library" in _search_zones(effect.get("zone") or "library"))


def has_search_scope(decision):
    return (decision.kind == RESULT_CHOICE or CONTROL_FIELD in decision.continuation
            or FIND_FIELD in decision.continuation)


def matches_search_seat(response, actor):
    return isinstance(response, Mapping) and all(
        response.get(key, actor) == actor for key in ("actor", "payer")
    )


def _search_answer(response, actor):
    return matches_search_seat(response, actor) and response.get("action") == "choose"


def _matches_decision(control, decision):
    if decision.kind != RESULT_CHOICE:
        if FIND_FIELD in decision.continuation:
            return False
        return _matches_instruction(control, decision.kind, decision.continuation,
                                    decision.created_revision, decision.decision_id)
    election = decision.continuation.get(FIND_FIELD)
    allowed = {"kind", "decision_id", "revision", "search", "response", "find_refs", "choices", "payload_by_actor"}
    if (not isinstance(election, dict)
            or set(election) != allowed
            or not isinstance(election["response"], dict)
            or not isinstance(election["payload_by_actor"], dict)
            or set(election["payload_by_actor"]) != {control.searcher}):
        return False
    # Resumption bypasses authorize(). Never revive a different actor or
    # payer through the stored command when a find election is replayed.
    if not _search_answer(election["response"], control.searcher):
        return False
    refs, choices = election["find_refs"], election["choices"]
    selected = election["response"].get("search_cards")
    if selected is not None and selected != refs:
        return False
    sources = {source.ref for source in control.replacements}
    payload = decision.payload_by_actor[control.searcher]
    return (len({source.controller for source in control.replacements}) > 1
            and isinstance(refs, list) and isinstance(choices, list) and len(choices) < len(refs)
            and all(type(ref) is str and ref for ref in refs)
            and len(set(refs)) == len(refs)
            and all(type(choice) is str and choice in sources for choice in choices)
            and payload == control.election_payload(refs[len(choices)])
            and _matches_instruction(control, election["kind"], election["search"], election["revision"],
                                     election["decision_id"]))


def _decision_control(state, decision, actor):
    if (not isinstance(decision.payload_by_actor, Mapping) or set(decision.payload_by_actor) != {actor}
            or decision.kind not in CONTROL_KINDS or decision.role != "pilot"
            or decision.actors != [actor] or decision.simultaneous
            or decision.allowed_actions != ["choose"] or not isinstance(decision.continuation, Mapping)):
        return None
    raw = decision.continuation.get(CONTROL_FIELD)
    if raw is None:
        return None
    try:
        control = LibrarySearchControl.from_dict(raw)
        if not control.live_in(state, actor) or not _matches_decision(control, decision):
            return None
        if decision.kind == RESULT_CHOICE:
            # Election occurs before any found card moves. A retained payload
            # and the matching prompt alone cannot authorize a foreign card.
            refs = decision.continuation[FIND_FIELD]["find_refs"]
            # Only cards still present in the retained search zones may
            # sustain a private grant, including multizone instructions.
            from .selection.searching import _search_zones

            election = decision.continuation[FIND_FIELD]
            zones = ("library",)
            if election["kind"] == "semantic.search":
                selection = _selection(election["kind"], election["search"])
                zones = _search_zones(selection.payload["effect"].get("zone") or "library")
            owned = {
                card.ref for zone in zones if zone in {"library", "hand", "graveyard"}
                for oid in state.players[actor].zones.get(zone, ())
                if (card := state.cards.get(oid)) is not None and card.owner == actor and card.zone == zone
            }
            if not owned.issuperset(refs):
                return None
        return control
    except (TypeError, ValueError, KeyError):
        return None
    return None


def pending_library_search_control(state, decision, actor):
    """Only the unanswered decision can delegate a pilot or expose private data."""
    if decision is None or decision is not state.pending_decision or decision.responses:
        return None
    return _decision_control(state, decision, actor)


def offered_search_choice(decision, actor, response):
    """Check the response against the validated election prompt, live or restored."""
    choice = response.get("choice")
    return type(choice) is str and any(
        option["id"] == choice for option in decision.payload_by_actor[actor]["options"]
    )


def completed_search_election_control(state, decision, actor):
    """Validate a just-closed election without reviving its pilot grant."""
    if (state.pending_decision is not None or decision.kind != RESULT_CHOICE
            or set(decision.responses) != {actor}
            or not _search_answer(decision.responses[actor], actor)):
        return None
    control = _decision_control(state, decision, actor)
    if control is None or not offered_search_choice(decision, actor, decision.responses[actor]):
        return None
    return control
