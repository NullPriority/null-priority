"""Read-only public activity summaries, target indexing, and source attribution."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence

from .event_log_projection_cards import (
    ActivitySource,
    ActivitySourceKind,
    CardEventPresentation,
    _MANA_COLOR_NAMES,
    _REVEAL_EVENTS,
    _activity_source,
    _journal_activity_source,
    _strings,
    combat_activity_detail,
    committed_damage_hits,
    journaled_move_name,
    life_payment_summary,
    public_activity_identity,
    public_attack_assignments,
    public_attack_summary,
    public_block_assignments,
    public_block_summary,
    public_damage_summary,
    public_mana_summary,
)
from .event_motion_projection import _public_damage_permanent
from .model import CardInstance, Event, GameState, StackItem

_COPY_BATCHES = {"stack.storm.copy": "a storm copy", "stack.gravestorm.copy": "a gravestorm copy"}
_STACK_SOURCE_KINDS: dict[str, ActivitySourceKind] = {
    **{code: "copy" for code in _COPY_BATCHES},
    "stack.cast": "spell", "stack.activate": "ability", "stack.copy": "copy", "stack.trigger": "ability",
}
_STACK_END_CODES = {"stack.resolve", "stack.counter", "stack.retarget"}
_EFFECT_REASON_FIELDS = {
    "card.draw": "reason", "counter.add": "placement_reason", "effect.life": "cause",
    "effect.public_zone_move_set": "reason", "effect.permanent.destroy_set": "reason",
    "permanent.destroyed": "reason", "permanent.exile": "reason", "stack.counter": "reason", "token.create": "reason",
}
_PUBLIC_MOVE_ZONES = {"battlefield", "command", "exile", "graveyard", "stack"}


class TargetActivity:
    """Index public names and accepted target choices without changing the game journals."""

    def __init__(self) -> None:
        self._events: Sequence[Event] = ()
        self._decisions: Sequence[Mapping] = ()
        self._last_event: Event | None = None
        self._last_decision: Mapping | None = None
        self._event_count = self._decision_count = 0
        self._stacks: dict[str, tuple[Event, str]] = {}
        self._names: dict[str, list[tuple[int, str]]] = {}
        self._choices: dict[str, tuple[str, str, tuple[str, ...]]] = {}

    def refresh(self, events: Sequence[Event], decisions: Sequence[Mapping], cards: Mapping[str, CardInstance],
                *, is_public: Callable[[Event], bool]) -> None:
        if (events is not self._events or len(events) < self._event_count
                or self._event_count and events[self._event_count - 1] is not self._last_event):
            self._event_count = 0
            self._stacks.clear()
            self._names.clear()
        for event in events[self._event_count:]:
            if (event.code in _STACK_SOURCE_KINDS or event.code in {"zone.move", "token.create"}) and is_public(event):
                self._index_event(event, cards)
        self._events, self._event_count = events, len(events)
        self._last_event = events[-1] if events else None
        if (decisions is not self._decisions or len(decisions) < self._decision_count
                or self._decision_count and decisions[self._decision_count - 1] is not self._last_decision):
            self._decision_count = 0
            self._choices.clear()
        for decision in decisions[self._decision_count:]:
            self._index_choice(decision)
        self._decisions, self._decision_count = decisions, len(decisions)
        self._last_decision = decisions[-1] if decisions else None

    def _index_event(self, event: Event, cards: Mapping[str, CardInstance]) -> None:
        details = event.details
        if event.code in _COPY_BATCHES:
            # One public commit creates the whole batch. Index its distinct
            # references so a later resolution can identify the exact copy.
            # Never derive its target or damage from the original spell.
            copies = details.get("copies")
            trigger = details.get("source_trigger")
            if not isinstance(copies, (list, tuple)) or not isinstance(trigger, str):
                return
            seen = set()
            for ref in copies:
                if (not isinstance(ref, str) or not 2 <= len(ref) <= 24 or ref[0] != "S"
                        or not ref[1:].isascii() or not ref[1:].isdecimal()
                        or ref == trigger or ref in seen or ref in self._stacks):
                    return
                seen.add(ref)
            for ref in copies:
                self._stacks[ref] = event, _COPY_BATCHES[event.code]
            return
        if event.code == "token.create":
            refs = _strings(details.get("objects"))
            name = details.get("base_name")
            for object_id in event.changed_objects:
                card = cards.get(object_id)
                if (card and card.is_token and not card.face_down and card.ref in refs
                        and isinstance(name, str) and card.printed_name == name):
                    self._names.setdefault(card.ref, []).append((event.event_id, name))
            return
        if event.code == "zone.move":
            ref = details.get("object")
            if isinstance(ref, str) and (name := journaled_move_name(event, ref)):
                self._names.setdefault(ref, []).append((event.event_id, name))
            return
        ref = details.get("stack")
        if event.code == "stack.copy":
            ref = details.get("copy_stack")
            origin_ref = details.get("source_stack")
            original = self._stacks.get(origin_ref) if isinstance(origin_ref, str) else None
            label = f"a copy of {original[1]}" if original and original[1] else "a spell or ability copy"
        elif event.code == "stack.cast":
            label = event.summary.partition(f" cast {ref} ")[2].rstrip(".")
        else:
            label = event.summary.partition(f"{ref}: ")[2].rstrip(".")
        if isinstance(ref, str) and ref:
            self._stacks[ref] = event, label

    def stack_commit(self, event: Event, ref: object) -> Event | None:
        # The commit is indexed by its typed reference even if the old record's
        # human-readable summary was omitted.
        row = self._stacks.get(ref) if isinstance(ref, str) else None
        return row[0] if row is not None and row[0].event_id <= event.event_id else None

    def stack_source(self, event: Event, ref: object) -> ActivitySource | None:
        if not isinstance(ref, str) or (commit := self.stack_commit(event, ref)) is None:
            return None
        _, label = self._stacks[ref]
        return _activity_source(_STACK_SOURCE_KINDS[commit.code], label)

    def recorded_effect_source(
        self, event: Event, following_public: Callable[[Event], Iterable[Event]],
    ) -> ActivitySource | None:
        field = _EFFECT_REASON_FIELDS.get(event.code)
        if field is None:
            return None
        if event.code in {"counter.add", "effect.life"}:
            if source := self.stack_source(event, event.details.get("source")):
                return source
        reason = event.details.get(field)
        if not isinstance(reason, str) or not reason:
            return None
        # A recorded effect can name its resolving instruction as the reason.
        # Corroborate it against the first resolution within the same public
        # turn/step/revision and its earlier public stack commit. Never promote
        # a free-form reason, proposed instruction, or hidden card to a label.
        resolution = next((row for row in following_public(event) if row.code == "stack.resolve"), None)
        if (resolution is None or resolution.turn_sequence != event.turn_sequence
                or resolution.step != event.step):
            return None
        ref = resolution.details.get("stack")
        commit = self.stack_commit(event, ref)
        if (commit is None or commit.event_id >= event.event_id or commit.actor != resolution.actor
                or event.code in {"stack.counter", "effect.public_zone_move_set", "effect.permanent.destroy_set"}
                and event.actor != resolution.actor
                or resolution.summary != f"Resolved {ref} {reason}."):
            return None
        source = self.stack_source(resolution, ref)
        return source if source and source.get("label") == reason else None

    def _index_choice(self, decision: Mapping) -> None:
        if decision.get("accepted") is not True or (decision.get("kind"), decision.get("action")) != ("semantic.target", "choose"):
            return
        context, payload = decision.get("decision_context"), decision.get("payload")
        if not isinstance(context, Mapping) or not isinstance(payload, Mapping):
            return
        selected = payload.get("targets")
        groups = selected.values() if isinstance(selected, Mapping) else (selected,)
        refs = tuple(ref for group in groups if isinstance(group, (list, tuple))
                     for ref in group if isinstance(ref, str) and ref)
        fields = (decision.get("decision_id"), decision.get("actor"), context.get("stack"))
        if refs and all(isinstance(field, str) and field for field in fields):
            identity, actor, stack = fields
            self._choices[identity] = actor, stack, refs

    def _selection(self, event: Event) -> tuple[str, str, tuple[str, ...]] | None:
        decision_id = event.details.get("decision")
        if event.code != "decision.response" or event.details.get("action") != "choose" or not isinstance(decision_id, str):
            return None
        choice = self._choices.get(decision_id)
        if not choice:
            return None
        actor, stack, refs = choice
        source = self._stacks.get(stack)
        if (actor != event.actor or source is None or not source[1] or source[0].code != "stack.trigger"
                or source[0].actor != actor or source[0].event_id >= event.event_id):
            return None
        return actor, source[1], refs

    def has_selection(self, event: Event) -> bool:
        return self._selection(event) is not None

    def selection(self, event: Event, label_for: Callable[[str], str]) -> CardEventPresentation | None:
        if not (selection := self._selection(event)):
            return None
        actor, source, refs = selection
        names = self.labels(event, refs, label_for)
        target = "the target" if len(refs) == 1 else "targets"
        return CardEventPresentation("stack.targets", actor, f"{actor} chose {names} as {target} for {source}.")

    def targeted_summary(self, event: Event, summary: str, label_for: Callable[[str], str]) -> str:
        refs = event.details.get("targets")
        if isinstance(refs, (list, tuple)):
            names = self.labels(event, [ref for ref in refs if isinstance(ref, str)], label_for)
            if names:
                if event.code == "stack.retarget" and isinstance(stack := event.details.get("stack"), str):
                    subject = self.labels(event, (stack,), label_for)
                    return f"{event.actor} changed the targets of {subject} to {names}."
                summary += f" targeting {names}"
        return summary + "."

    def label(self, event: Event, ref: str, label_for: Callable[[str], str]) -> str:
        current = label_for(ref)
        if current != "an object":
            return current
        stack = self._stacks.get(ref)
        if stack and stack[1] and stack[0].event_id <= event.event_id:
            return stack[1]
        return next((name for number, name in reversed(self._names.get(ref, ()))
                     if number <= event.event_id), current)

    def labels(self, event: Event, refs: Sequence[str], label_for: Callable[[str], str]) -> str:
        return ", ".join(self.label(event, ref, label_for) for ref in refs)

    def ceased_summary(self, event: Event, label_for: Callable[[str], str]) -> str:
        names = []
        for row in event.details.get("objects") or ():
            ref = row.get("object") if isinstance(row, Mapping) else None
            if isinstance(ref, str):
                name = self.label(event, ref, label_for)
                names.append(name if name != "an object" else "a token" if row.get("kind") == "token" else "a copy")
        if not names:
            return event.summary
        text = " and ".join(names) if len(names) == 2 else ", ".join(names)
        return text[0].upper() + text[1:] + " ceased to exist."


def public_activity_target_label(state: GameState, ref: str, public_source: Callable[[str], CardInstance | None]) -> str:
    if ref in state.players:
        return f"Seat {ref}"
    item = next((item for item in state.stack if ref == item.ref), None)
    if item is not None:
        card = state.cards.get(item.card_object_id)
        return "a face-down spell" if card is not None and card.face_down else item.label
    source = public_source(ref)
    return source.printed_name if source is not None else "an object"


def public_activity_cards(
    state: GameState, event: Event, *,
    public_card: Callable[[CardInstance], bool],
    combat_hits_before: Callable[[Event, object], list[tuple[str, int]]],
) -> list[dict]:
    details = event.details
    if event.code in {"combat.damage", "effect.damage"}:
        hits = committed_damage_hits(event)
        refs = [ref for source, target, _ in (hits if event.code == "combat.damage" else hits[:3]) for ref in (source, target)]
    elif event.code in {"combat.attack", "combat.block"}:
        assignments = public_attack_assignments(event) if event.code == "combat.attack" else public_block_assignments(event)
        refs = [ref for pair in assignments for ref in pair]
    elif event.code == "permanent.exile" and details.get("destination") == "exile":
        refs = [details.get("object")]
    elif event.code == "permanent.destroyed":
        refs = [details.get("object"), *(ref for ref, _ in combat_hits_before(event, details.get("object"))[:4])]
    elif event.code in {"state.creatures_died", "choice.sacrifice"}:
        refs = (details.get("objects") or ())[:4]
    elif event.code in {"stack.cast", "stack.activate", "stack.trigger", "zone.move", "land.play", "mana.ability",
                        "counter.add",
                        "mana.produce", "mana.undo",
                        "card.suspend", "state.commander_zone", "cost.sacrifice", "cascade.resolve",
                        "suspend.cast.resolve"}:
        refs = [details.get(key) for key in ("object", "source", "commander", "card", "spell", "candidate")]
        if event.code == "stack.cast":
            from .morph import FACE_DOWN_CAST_METHODS
            cost_option = details.get("cost_option")
            base_option = cost_option.split("+", 1)[0] if isinstance(cost_option, str) else None
            if (details.get("face_down") is True
                    or base_option in FACE_DOWN_CAST_METHODS
                    or event.summary.endswith("Face-down spell.")):
                target_refs = {
                    details.get(key) for key in ("object", "card", "spell", "candidate")
                    if isinstance(details.get(key), str)
                }
                if target_refs:
                    refs = [None if ref in target_refs else ref for ref in refs]
                else:
                    refs = [None] * len(refs)
        refs += list((details.get("targets") or ())[:4])
    else:
        return []
    ordered = dict.fromkeys(ref for ref in refs if isinstance(ref, str) and ref not in state.players)
    if not ordered:
        return []
    rows = {}
    for card in state.cards.values():
        if card.ref not in ordered:
            continue
        visible = public_activity_identity(state, card, public_card(card))
        named = journaled_move_name(event, card.ref) == card.printed_name
        if visible or named:
            rows[card.ref] = {
                "id": card.ref, "n": card.printed_name, "cid": card.oracle_id[:8],
                **({"printing": card.printing.to_dict()} if visible and card.printing else {}),
                **({"tok": 1} if card.is_token else {}),
            }
    return [rows[ref] for ref in ordered if ref in rows]


def legacy_resolution_label(following_public: Iterable[Event], expected: str | None = None) -> str:
    """Use the first public spell resolution for older movement rows."""
    for row in following_public:
        if row.code != "stack.resolve":
            if expected is None:
                break
            continue
        words = row.summary.rstrip(".").split(" ", 2)
        if len(words) == 3 and row.details.get("destination") is not None and (expected is None or words[2] == expected):
            return words[2]
        break
    return ""


def public_outcome_summary(
    state: GameState, event: Event, label_for: Callable[[str], str],
) -> str:
    details = event.details
    if event.code == "replacement.apply" and details.get("destination") == "battlefield":
        ref = details.get("object")
        changes = details.get("counters")
        if (isinstance(ref, str) and isinstance(changes, (list, tuple)) and len(changes) == 1
                and isinstance(changes[0], Mapping)
                and str(details.get("effect_id", "")).startswith((
                    "replacement.intrinsic-entry-counter:", "replacement.effect-entry-counter:",
                ))):
            counter, count = changes[0].get("name"), changes[0].get("amount")
            if isinstance(counter, str) and counter and type(count) is int and count > 0:
                label = label_for(ref)
                subject = "A permanent" if label == "an object" else label
                unit = "counter" if count == 1 else "counters"
                return f"{subject} entered with {count} {counter} {unit}."
    if event.code == "counter.add":
        ref = details.get("object") or details.get("player")
        counter, count = details.get("counter"), details.get("placed")
        if isinstance(ref, str) and isinstance(counter, str) and counter and type(count) is int and count >= 0:
            subject = label_for(ref)
            if count == 0:
                return f"No {counter} counters were put on {subject}."
            return f"Put {count} {counter} {'counter' if count == 1 else 'counters'} on {subject}."
    if event.code == "effect.life":
        players = details.get("life_players")
        if not isinstance(players, (list, tuple)) or not players:
            return ""
        results = []
        for row in players:
            if not isinstance(row, Mapping):
                return ""
            seat = row.get("player")
            gain, loss = row.get("resolved_gain"), row.get("resolved_loss")
            if (not isinstance(seat, str) or seat not in state.players
                    or any(type(value) is not int or value < 0 for value in (gain, loss))):
                return ""
            changes = " and ".join(f"{verb} {amount} life" for verb, amount in (("gained", gain), ("lost", loss)) if amount)
            if changes:
                results.append(f"Seat {seat} {changes}.")
        return " ".join(results) or "No life changed."
    return ""


def _live_cast_label(
    state: GameState, commit: Event, *,
    public_card: Callable[[CardInstance], bool], public_stack: Callable[[StackItem], bool],
) -> str | None:
    ref = commit.details.get("stack")
    item = next((row for row in state.stack if row.ref == ref), None)
    if item is None or item.kind != "spell" or item.controller != commit.actor or not public_stack(item):
        return None
    card = state.cards.get(item.card_object_id)
    if (card is not None and card.object_id in commit.changed_objects and card.ref == commit.details.get("object")
            and card.zone == "stack" and not card.face_down and public_card(card)):
        return item.label
    return None


def _committed_damage_source(
    state: GameState, event: Event, activity: TargetActivity, *,
    following_public: Callable[[Event], Iterable[Event]], public_card: Callable[[CardInstance], bool],
) -> ActivitySource | None:
    details = event.details
    rows = details.get("damage_events", (details.get("damage_event"),))
    if not isinstance(rows, (list, tuple)) or any(not isinstance(row, Mapping) for row in rows):
        return None
    if any(type(row.get("amount")) is not int or row["amount"] < 0 for row in rows):
        return None
    hits = [row for row in rows if row["amount"] > 0]
    if any(not isinstance(row.get("source"), str) or not row["source"]
           or not isinstance(row.get("source_zone"), str) for row in hits):
        return None
    sources = {(row["source"], row["source_zone"]) for row in hits}
    if len(sources) != 1:
        return None
    (ref, zone), = sources
    first = hits[0]
    # A single ref can outlive its battlefield incarnation. Verify the whole
    # batch before naming a dealer, even for damage split across recipients.
    identity = first.get("source_object_id")
    incarnation = first.get("source_logical_object_id")
    consistent = all(isinstance(value, str) and value for value in (identity, incarnation)) and all(
        row.get("source_object_id") == identity and row.get("source_logical_object_id") == incarnation
        for row in hits
    )
    if zone == "battlefield":
        card = _public_damage_permanent(state, first, "source", public_card) if consistent else None
        return _activity_source("permanent", card.printed_name if card is not None else None)
    if zone != "stack":
        return None
    fallback = _activity_source("spell")
    if not consistent or event.code not in {"effect.damage", "effect.damage.fixed_set"}:
        return fallback
    # The damage dealer can differ from the resolving spell. Require the
    # same public cast, card and object identity before using its label.
    resolution = next((row for row in following_public(event) if row.code == "stack.resolve"), None)
    if resolution is None or resolution.turn_sequence != event.turn_sequence or resolution.step != event.step:
        return fallback
    stack = resolution.details.get("stack")
    commit = activity.stack_commit(event, stack)
    if (commit is None or commit.code != "stack.cast" or commit.details.get("object") != ref
            or identity not in commit.changed_objects or commit.actor != resolution.actor):
        return fallback
    source = activity.stack_source(event, stack)
    if source and "label" in source:
        return source
    card = _activity_commit_card(state, commit, ref, public_card)
    return _activity_source("spell", card.printed_name) if card is not None else fallback


def _activity_commit_card(
    state: GameState, event: Event, ref: object, public_card: Callable[[CardInstance], bool],
) -> CardInstance | None:
    if not isinstance(ref, str) or not ref:
        return None
    for object_id in event.changed_objects:
        card = state.cards.get(object_id)
        if card is not None and card.ref == ref and not card.face_down and public_card(card):
            return card
    return None


def compact_activity_summary(
    state: GameState, event: Event, activity: TargetActivity, *,
    public_card: Callable[[CardInstance], bool], label_for: Callable[[str], str],
) -> str | None:
    """Read older records whose trace omitted the presentation summary."""
    code, details = event.code, event.details
    stack_actions = {
        "stack.cast": ("Cast", "a spell"), "stack.activate": ("Activated", "an ability"),
        "stack.trigger": ("Triggered", "an ability"), "stack.copy": ("Created", "a copy"),
        "stack.resolve": ("Resolved", "a spell or ability"), "stack.counter": ("Countered", "a spell or ability"),
    }
    if code in stack_actions:
        ref = details.get("copy_stack" if code == "stack.copy" else "stack")
        verb, fallback = stack_actions[code]
        source = activity.stack_source(event, ref) or {}
        commit = activity.stack_commit(event, ref)
        label = source.get("label")
        if label is None and commit is not None:
            key = "object" if commit.code == "stack.cast" else "source"
            card = _activity_commit_card(state, commit, commit.details.get(key), public_card)
            label = card.printed_name if card is not None else None
        name = label or fallback
        if code == "stack.counter" and details.get("reason") == "all targets illegal on resolution":
            return f"{name[:1].upper()}{name[1:]} did not resolve because all of its targets became illegal."
        return activity.targeted_summary(event, f"{verb} {name}", label_for)
    if code == "land.play":
        card = _activity_commit_card(state, event, details.get("object"), public_card)
        name = (details.get("face") or card.printed_name) if card is not None else "a land"
        tapped = " tapped" if details.get("tapped") is True else ""
        return f"Played {name}{tapped}."
    count = details.get("count")
    if code in {"library.search", "library.shuffle"}:
        seat = event.actor
        if isinstance(seat, str) and seat in state.players:
            if code == "library.shuffle":
                return f"Seat {seat} shuffled."
            if type(count) is int and count >= 0:
                return f"Seat {seat} searched the library and found {count} {'card' if count == 1 else 'cards'}."
    if code in {"card.draw", "card.mill"} and type(count) is int and count > 0:
        seat = details.get("player", event.actor)
        if isinstance(seat, str) and seat in state.players:
            verb = "drew" if code == "card.draw" else "milled"
            return f"Seat {seat} {verb} {count} {'card' if count == 1 else 'cards'}."
    return None


def public_event_source(
    state: GameState, event: Event, activity: TargetActivity, *,
    following_public: Callable[[Event], Iterable[Event]],
    public_card: Callable[[CardInstance], bool], public_stack: Callable[[StackItem], bool],
) -> ActivitySource | None:
    """Project a public attribution without turning a display name into evidence."""
    code, details = event.code, event.details
    discard = details.get("discard") if code in {"zone.move", "card.discard"} else None
    if isinstance(discard, Mapping) and (source := _journal_activity_source(state, discard.get("source"))):
        return source
    if code in _REVEAL_EVENTS and (source := _journal_activity_source(state, details.get("source_event"))):
        return source

    if source := activity.recorded_effect_source(event, following_public):
        return source

    searches = {"library.search", "library.search.prohibited", "library.search.reveal"}
    if code in searches or code in _STACK_SOURCE_KINDS or code in _STACK_END_CODES:
        key = "source" if code in searches else "copy_stack" if code == "stack.copy" else "stack"
        ref = details.get(key)
        source = activity.stack_source(event, ref)
        if source and source["kind"] == "ability" and (commit := activity.stack_commit(event, ref)):
            card = _activity_commit_card(state, commit, commit.details.get("source"), public_card)
            if card is not None:
                return _activity_source("ability", card.printed_name)
        if source and "label" not in source and code == "stack.cast":
            label = _live_cast_label(state, event, public_card=public_card, public_stack=public_stack)
            if label:
                return _activity_source("spell", label)
        return source

    if code in {"combat.damage", "effect.damage", "effect.damage.fixed_set"}:
        return _committed_damage_source(state, event, activity, following_public=following_public, public_card=public_card)
    if code in {"mana.ability", "mana.produce"} and isinstance(details.get("source"), str):
        return _activity_source("ability")
    if not isinstance(ref := details.get("object"), str) or not ref:
        return None
    if code == "permanent.destroyed":
        return _activity_source("permanent")
    zones = (details.get("from"), details.get("to"))
    if code == "land.play" or code == "zone.move" and any(
        isinstance(zone, str) and zone in _PUBLIC_MOVE_ZONES for zone in zones
    ):
        kind = "permanent" if code == "land.play" or "battlefield" in zones else "card"
        for object_id in event.changed_objects:
            card = state.cards.get(object_id)
            if card is not None and card.ref == ref and not card.face_down and public_card(card):
                label = details.get("face") if code == "land.play" else None
                return _activity_source(kind, label or card.printed_name)
        return _activity_source(kind)
    return None
