from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from ..action_proposals import freeze_json, thaw_json
from .model import CastProposalRequest


@dataclass(frozen=True, slots=True)
class AnnouncementRole:
    """Server-owned steps for CR 601.7 and 602.3. Never deserialize from a pilot.

    The scheduler retains only the current immutable cursor and supplies the
    authenticated seat separately. Steps are (field, delegated) in rules order.
    A joint step collects the controller's portion first, then the opponent's.
    """

    request: Any
    incarnation: str
    checkpoint: str
    eligible: tuple[str, ...]
    steps: tuple[tuple[str, bool], ...]
    opponent: str | None = None
    answers: tuple[Any, ...] = ()

    @classmethod
    def begin(cls, request, source, checkpoint, eligible, steps):
        from ..activation.model import ActivationProposalRequest

        if not isinstance(request, (CastProposalRequest, ActivationProposalRequest)):
            raise ValueError("Expected an announcement request")
        seats = cls._active_snapshot(eligible)
        if not seats or request.actor in seats:
            raise ValueError("Expected distinct eligible opponents")
        if not isinstance(checkpoint, str) or not checkpoint:
            raise ValueError("Missing announcement checkpoint")
        if isinstance(steps, (Mapping, set, frozenset, str, bytes)):
            raise ValueError("Expected ordered announcement steps")
        try:
            plan = tuple((key, delegated) for key, delegated in steps)
        except TypeError as exc:
            raise ValueError("Malformed announcement steps") from exc
        if (not any(delegated for _, delegated in plan)
                or any(type(key) is not str or key not in ("modes", "targets") or type(d) is not bool for key, d in plan)
                or len(set(plan)) != len(plan)
                or plan != tuple(sorted(plan, key=lambda step: (step[0], step[1])))):
            raise ValueError("Invalid announcement order")
        ref = request.card_ref if isinstance(request, CastProposalRequest) else request.source_ref
        if not source.logical_object_id or source.ref != ref:
            raise ValueError("Missing or mismatched source incarnation")
        response = request.response()
        for key, _ in plan:
            if key in response or (request.modes if key == "modes" else thaw_json(request.targets)):
                raise ValueError("Cannot precommit a pending choice")
        if any(key == "modes" for key, _ in plan) and (
            response.get("targets") or thaw_json(request.targets)
        ):
            raise ValueError("Targets must follow mode selection")
        return cls(request, source.logical_object_id, checkpoint, seats, plan,
                   seats[0] if len(seats) == 1 else None)

    @staticmethod
    def _active_snapshot(active):
        if active is None or isinstance(active, (str, bytes, Mapping, set, frozenset)):
            raise ValueError("Missing active seats")
        try:
            seats = tuple(active)
        except TypeError as exc:
            raise ValueError("Invalid active seats") from exc
        if any(type(s) is not str or not s or s != s.strip() for s in seats) or len(set(seats)) != len(seats):
            raise ValueError("Invalid active seats")
        return seats

    def prompt(self, viewer, *, active=None):
        if active is not None:
            active = self._active_snapshot(active)
        from types import SimpleNamespace
        source = SimpleNamespace(logical_object_id=self.incarnation,
                                 ref=getattr(self.request, "card_ref", getattr(self.request, "source_ref", None)))
        self._replay(self.request, source, self.checkpoint, active)
        return self._prompt(viewer, active=active)

    def _prompt(self, viewer, *, active=None):
        if active is not None:
            self._check(self.checkpoint, active)
        if self.opponent is not None and self.opponent not in self.eligible:
            raise ValueError("Ineligible announcing opponent")
        if self.opponent is None:
            if viewer != self.request.actor:
                return None
            seats = self.eligible if active is None else tuple(s for s in self.eligible if s in active)
            if not seats:
                raise ValueError("No remaining eligible opponent")
            return ("opponent", seats)
        if len(self.answers) == len(self.steps):
            return None
        field, delegated = self.steps[len(self.answers)]
        if viewer != (self.opponent if delegated else self.request.actor):
            return None
        return (field, ())

    def _check(self, checkpoint, active):
        if (checkpoint != self.checkpoint or self.request.actor not in active
                or (self.opponent is not None and self.opponent not in active)):
            raise ValueError("Stale announcement")

    @property
    def cursor(self):
        return (self.checkpoint, len(self.answers), self.opponent)

    def answer(self, seat, cursor, active, field, value):
        active = self._active_snapshot(active)
        self.prompt(seat, active=active)
        return self._answer(seat, cursor, active, field, value)

    def _answer(self, seat, cursor, active, field, value):
        if (type(seat) is not str or type(cursor) is not tuple or len(cursor) != 3
                or type(cursor[1]) is not int or cursor != self.cursor):
            raise ValueError("Stale announcement cursor")
        prompt = self._prompt(seat, active=active)
        if prompt is None or prompt[0] != field:
            raise ValueError("Not this seat's announcement")
        if field == "opponent":
            if type(value) is not str or value not in prompt[1]:
                raise ValueError("Ineligible opponent")
            return replace(self, opponent=value)
        if field == "modes":
            if not isinstance(value, list) or not all(type(v) is str and v for v in value):
                raise ValueError("Expected mode identifiers")
        else:
            # Do not coerce numbers to refs or accept nested pilot instructions.
            # The normal proposal target owner validates legality after binding.
            def refs(values):
                return type(values) is list and all(type(v) is str and v for v in values)

            if not refs(value) and not (
                type(value) is dict and all(
                    type(group) is str and group and refs(values)
                    for group, values in value.items()
                )
            ):
                raise ValueError("Expected explicit target references")
        if any(key == field for key, _ in self.steps[:len(self.answers)]):
            prior = thaw_json(self.answers[-1])
            if type(prior) is not type(value) or (isinstance(value, dict) and prior.keys() & value.keys()):
                raise ValueError("Ambiguous joint choice")
        return replace(self, answers=(*self.answers, freeze_json(value)))

    def _replay(self, request, source, checkpoint, active):
        from ..action_proposals import FrozenObject, FrozenArray

        if (type(self.steps) is not tuple or type(self.eligible) is not tuple
                or type(self.answers) is not tuple or len(self.answers) > len(self.steps)
                or any(type(step) is not tuple or len(step) != 2 for step in self.steps)):
            raise ValueError("Malformed announcement cursor")
        if active is None:
            active = (request.actor, *self.eligible)
        replay = type(self).begin(request, source, checkpoint, self.eligible, self.steps)
        if self.opponent is None:
            if replay.opponent is not None or self.answers:
                raise ValueError("Missing announcing opponent")
            return
        if replay.opponent is None:
            replay = replay._answer(request.actor, replay.cursor, active, "opponent", self.opponent)
        if type(self.opponent) is not str or replay.opponent != self.opponent:
            raise ValueError("Mismatched announcing opponent")
        for (key, delegated), answer in zip(self.steps[:len(self.answers)], self.answers, strict=True):
            seat = self.opponent if delegated else request.actor
            if type(answer) not in (FrozenObject, FrozenArray):
                raise ValueError("Expected frozen announcement answer")
            # Rebuild before thawing so duplicate restored group names cannot
            # silently overwrite the controller's portion of a joint choice.
            try:
                canonical = freeze_json(answer)
            except (TypeError, ValueError) as exc:
                raise ValueError("Malformed announcement answer") from exc
            if canonical != answer:
                raise ValueError("Noncanonical announcement answer")
            replay = replay._answer(seat, replay.cursor, active, key, thaw_json(answer))

    def bind(self, request, source, checkpoint, active):
        from ...util import stable_json

        active = self._active_snapshot(active)
        self._check(checkpoint, active)
        # Frozen dataclass equality alone treats 1, True and 1.0 as equivalent.
        from dataclasses import fields

        if (request != self.request
                or any(type(getattr(request, field.name)) is not type(getattr(self.request, field.name))
                       for field in fields(self.request))
                or source.logical_object_id != self.incarnation
                or source.ref != getattr(request, "card_ref", getattr(request, "source_ref", None))
                or any(stable_json(thaw_json(getattr(request, field.name))) !=
                       stable_json(thaw_json(getattr(self.request, field.name)))
                       for field in fields(self.request)
                       if field.name in {"submission", "targets", "authorized_cost_option"})
                or len(self.steps) != len(self.answers) or self.opponent is None):
            raise ValueError("Incomplete or mismatched announcement")
        # A restored checkpoint must satisfy the same order, shape and joint
        # choice constraints as live answers before either proposal consumes it.
        self._replay(request, source, checkpoint, active)
        submission = request.response()
        for (key, _), answer in zip(self.steps, self.answers, strict=True):
            part = thaw_json(answer)
            if key not in submission:
                submission[key] = part
            elif isinstance(part, list):
                submission[key].extend(part)
            else:
                submission[key].update(part)
        return replace(request, submission=freeze_json(submission),
                       modes=tuple(submission.get("modes") or ()),
                       targets=freeze_json(submission.get("targets") or {}))


def bind_announcement(host, request, source, error):
    return _bound_announcement(host, request, source, error)[0]


def _bound_announcement(host, request, source, error):
    """Resolve trusted scheduler state before either proposal reads its choices."""
    lookup = getattr(host, "pending_announcement", None)
    pending = lookup(request, source) if lookup is not None else None
    if pending is None:
        return request, None
    try:
        if (type(pending) is not tuple or len(pending) != 2
                or type(pending[0]) is not AnnouncementRole):
            raise ValueError("Malformed pending announcement")
        role, checkpoint = pending
        return role.bind(request, source, checkpoint, host.active_seats), role
    except ValueError as exc:
        raise error(str(exc), reason="invalid_announcement") from exc


__all__ = [
    "AnnouncementRole",
    "_bound_announcement",
    "bind_announcement",
]
