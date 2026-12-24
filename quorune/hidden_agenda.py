"""Private Limited setup and stackless conspiracy actions (CR 702.106).

Like VariantSetup this consumes trusted physical identities and catalog facts.
Only view() may cross the viewer boundary. Never serialize the private plan,
commitments or action inputs to a public replay.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .card_printing import normalized_printing_name
from .entry_designations import OracleNameChoice
from .variant_setup import Card, Kind, Profile, VariantSetup


def _key(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


@dataclass(frozen=True, slots=True, repr=False)
class SecretNameCommitment:
    """One source's private note, with its authorized linked ability key.

    The host supplies canonical names, incarnation, ability and printed
    variant. For raw name submissions use choose() at the owner boundary.
    """

    uid: str
    incarnation: str
    ability: str
    owner: str
    names: tuple[str, ...]
    double: bool = False
    _source: Card | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if not all(_key(item) for item in (self.uid, self.incarnation, self.ability, self.owner)):
            raise ValueError("Invalid agenda source")
        if self._source is not None and (
            type(self._source) is not Card or self._source.uid != self.uid
            or not self._source.hidden_agenda
        ):
            raise ValueError("Invalid catalog binding")
        if (
            type(self.double) is not bool or type(self.names) is not tuple
            or len(self.names) != (2 if self.double else 1)
            or any(not _key(name) or "//" in name for name in self.names)
            or len({normalized_printing_name(name) for name in self.names}) != len(self.names)
        ):
            raise ValueError("Invalid secret choice")

    @classmethod
    def choose(
        cls, database, *, card: Card, incarnation: str, ability: str,
        owner: str, actor: str, submitted: tuple[str, ...],
    ) -> SecretNameCommitment:
        """Bind an authenticated submission using the printed keyword and Oracle faces."""
        if (
            not _key(actor) or not _key(owner) or actor != owner
            or type(card) is not Card or card.kind is not Kind.CONSPIRACY
            or not card.hidden_agenda or type(submitted) is not tuple
            or len(submitted) not in (1, 2)
        ):
            raise ValueError("Invalid agenda submission")
        try:
            source = database.lookup(card.english_name, fuzzy=False)
            keywords = {word.casefold() for word in source.keywords} & {
                "hidden agenda", "double agenda",
            }
            if (
                source.name != card.english_name or source.type_line != "Conspiracy"
                or len(keywords) != 1
            ):
                raise ValueError("Invalid source")
            names = tuple(OracleNameChoice.lookup(database, item).name for item in submitted)
            return cls(
                card.uid, incarnation, ability, owner, names, "double agenda" in keywords,
                _source=card,
            )
        except (KeyError, ValueError):
            raise ValueError("Invalid agenda submission") from None


@dataclass(frozen=True, slots=True, repr=False)
class _Placement:
    slot: int
    card: Card
    note: SecretNameCommitment

    def publication(self) -> dict:
        return {
            "owner": self.note.owner, "slot": self.slot,
            "card": self.card.english_name, "names": self.note.names,
        }


@dataclass(frozen=True, slots=True, repr=False)
class _Action:
    kind: str
    actor: str | None
    publications: tuple[_Placement, ...]


@dataclass(frozen=True, slots=True)
class ConspiracyAgenda:
    """Immutable private transaction over the resolved command-zone placements.

    A voluntary flip enables linked reads. A mandatory disclosure only
    publishes the note and card, without turning it face up for play.
    """

    setup: VariantSetup = field(repr=False)
    _placements: tuple[_Placement, ...] = field(repr=False)
    _history: tuple[_Action, ...] = field(default=(), repr=False)

    @classmethod
    def seal(
        cls, setup: VariantSetup, choices: tuple[SecretNameCommitment, ...],
    ) -> ConspiracyAgenda:
        if (
            not isinstance(setup, VariantSetup)
            or setup.profile not in (Profile.LIMITED, Profile.CONSPIRACY_DRAFT)
            or type(choices) is not tuple
            or any(type(choice) is not SecretNameCommitment for choice in choices)
        ):
            raise ValueError("Expected a Limited plan and private commitments")
        pending = {choice.uid: choice for choice in choices}
        if len(pending) != len(choices) or len({c.incarnation for c in choices}) != len(choices):
            raise ValueError("Reused agenda identity")
        placements = []
        for zone in setup.command:
            for slot, card in enumerate(zone.placed):
                if not card.hidden_agenda:
                    continue
                note = pending.pop(card.uid, None)
                if card.kind is not Kind.CONSPIRACY or note is None or note.owner != zone.owner:
                    raise ValueError("Missing or mismatched secret commitment")
                if note._source is not None and note._source != card:
                    raise ValueError("Agenda catalog source does not match placement")
                placements.append(_Placement(slot, card, note))
        if pending:
            raise ValueError("Commitment outside the placed hidden conspiracies")
        return cls(setup, tuple(placements))

    @property
    def ended(self) -> bool:
        return bool(self._history and self._history[-1].kind == "end")

    @property
    def departed(self) -> frozenset[str]:
        return frozenset(
            event.actor for event in self._history
            if event.kind == "departure" and event.actor is not None
        )

    def _require_active(self, actor: str) -> None:
        if (
            self.ended or not _key(actor) or actor not in self.setup.turn_order
            or actor in self.departed
        ):
            raise ValueError("Inactive agenda actor")

    def _remaining(self) -> tuple[_Placement, ...]:
        published = {p.card.uid for event in self._history for p in event.publications}
        return tuple(p for p in self._placements if p.card.uid not in published)

    def _face_up(self) -> dict[str, SecretNameCommitment]:
        # A disclosure on exit is distinct from the special action.
        return {
            placed.card.uid: placed.note
            for event in self._history if event.kind == "reveal"
            for placed in event.publications
        }

    def _append(
        self, kind: str, actor: str | None, publications: tuple[_Placement, ...],
    ) -> ConspiracyAgenda:
        return replace(self, _history=self._history + (_Action(kind, actor, publications),))

    def reveal(
        self, actor: str, priority: str | None, uid: str, incarnation: str,
    ) -> ConspiracyAgenda:
        """The host supplies the actual priority holder. No stack or turn mutation."""
        self._require_active(actor)
        if not _key(priority) or priority != actor or not _key(uid) or not _key(incarnation):
            raise ValueError("Unavailable agenda action")
        for placed in self._remaining():
            note = placed.note
            if (note.owner, note.uid, note.incarnation) == (actor, uid, incarnation):
                return self._append("reveal", actor, (placed,))
        raise ValueError("Unavailable agenda action")

    def reveal_slot(self, actor: str, priority: str | None, slot: int) -> ConspiracyAgenda:
        """Resolve an owner-relative command index without exposing private source IDs."""
        if type(slot) is int and _key(actor):
            for placed in self._placements:
                if placed.slot == slot and placed.note.owner == actor:
                    return self.reveal(actor, priority, placed.note.uid, placed.note.incarnation)
        raise ValueError("Unavailable agenda action")

    def linked_names(self, uid: str, incarnation: str, ability: str) -> tuple[str, ...]:
        """No choice is readable by an ability until its own source is face up."""
        if self.ended or not all(_key(key) for key in (uid, incarnation, ability)):
            return ()
        note = self._face_up().get(uid)
        if note is None or note.owner in self.departed:
            return ()
        return note.names if (note.incarnation, note.ability) == (incarnation, ability) else ()

    def depart(self, actor: str) -> ConspiracyAgenda:
        self._require_active(actor)
        remaining = tuple(p for p in self._remaining() if p.note.owner == actor)
        return self._append("departure", actor, remaining)

    def finish(self) -> ConspiracyAgenda:
        if self.ended:
            raise ValueError("Game already ended")
        return self._append("end", None, self._remaining())

    def view(self, viewer: str | None = None) -> dict:
        """Project a fresh setup and public replay prefix, never the private notes."""
        projected = self.setup.view(viewer)
        concealed = {p.card.uid for p in self._remaining()}
        face_up = self._face_up()
        commands = {zone["owner"]: zone for zone in projected["command"]}
        agendas = []
        for placed in self._placements:
            note = placed.note
            disclosed = note.uid not in concealed
            if disclosed:
                zone = commands[note.owner]
                cards = list(zone["placed"])
                cards[placed.slot] = placed.card.english_name
                zone["placed"] = tuple(cards)
            agendas.append({
                "owner": note.owner, "slot": placed.slot,
                "face_down": note.uid not in face_up,
                "names": note.names if disclosed or viewer == note.owner else None,
            })
        projected["agendas"] = tuple(agendas)
        projected["agenda_history"] = tuple({
            "kind": event.kind, "actor": event.actor,
            "publications": tuple(p.publication() for p in event.publications),
        } for event in self._history)
        return projected
