"""Revision checks for a seat's negotiated priority-hold configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from .turn_priority_model import PriorityWindowHolds


class PriorityPolicyConflict(ValueError):
    """The authorized client must compare the current policy before editing."""


@dataclass(frozen=True, slots=True)
class PriorityPolicyEdit:
    expected_revision: str
    request_id: str


@dataclass(frozen=True, slots=True)
class PriorityPolicyBoundary:
    state_revision: int
    turn_sequence: int
    decision_id: str | None

    def to_dict(self) -> dict[str, Any]:
        boundary: dict[str, Any] = {
            "state_revision": self.state_revision, "turn_sequence": self.turn_sequence,
        }
        if self.decision_id is not None:
            boundary["decision_id"] = self.decision_id
        return boundary


@dataclass(frozen=True, slots=True)
class PriorityPolicySnapshot:
    seat: str
    revision: str
    holds: PriorityWindowHolds | None
    boundary: PriorityPolicyBoundary
    request_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        policy = {
            "version": 1, "seat": self.seat, "revision": self.revision,
            "enforced_by": "match", "scopes": ["empty_windows"],
            "applies_after": self.boundary.to_dict(),
        }
        if self.request_id is not None:
            policy["request_id"] = self.request_id
        return {"holds": self.holds.to_dict() if self.holds is not None else None, "policy": policy}


@dataclass(slots=True)
class SeatPriorityPolicy:
    owner: str
    seat: str
    restored: PriorityWindowHolds | None = None
    revision: str = field(default_factory=lambda: uuid4().hex)
    last_edit: PriorityPolicyEdit | None = None
    last_receipt: PriorityPolicySnapshot | None = None

    def compare(self, edit: PriorityPolicyEdit, holds: PriorityWindowHolds) -> PriorityPolicySnapshot | None:
        if self.last_edit is not None and edit.request_id == self.last_edit.request_id:
            if edit == self.last_edit and self.last_receipt is not None and self.last_receipt.holds == holds:
                return self.last_receipt
            raise PriorityPolicyConflict("This priority settings request was already used.")
        if edit.expected_revision != self.revision:
            raise PriorityPolicyConflict("Priority settings changed. Review the current match settings and retry.")
        return None

    def snapshot(self, boundary: PriorityPolicyBoundary) -> PriorityPolicySnapshot:
        return self.last_receipt or PriorityPolicySnapshot(self.seat, self.revision, self.restored, boundary)

    def applied(self, edit: PriorityPolicyEdit, holds: PriorityWindowHolds,
                boundary: PriorityPolicyBoundary) -> PriorityPolicySnapshot:
        self.revision = uuid4().hex
        self.last_edit = edit
        self.last_receipt = PriorityPolicySnapshot(self.seat, self.revision, holds, boundary, edit.request_id)
        return self.last_receipt
