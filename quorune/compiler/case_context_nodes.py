"""CR 720.3. Closed Case labels for discovery, never unconditional children."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .ir_model import SourceSpan
from .oracle_source_text import source_lines, CASE_LABELS
from ..permanent_designations import CaseTrigger, case_face_available, current_solved


class SolvedChild(Enum):
    STATIC = "Creatures you control get +1/+1."
    TRIGGERED = "At the beginning of your upkeep, draw a card."
    ACTIVATED = "{2}: Draw a card."


@dataclass(frozen=True, slots=True)
class CaseScope:
    condition_span: SourceSpan
    child_span: SourceSpan
    child: SolvedChild

    def __post_init__(self):
        if type(self.child) is not SolvedChild or any(
            type(span) is not SourceSpan or any(type(n) is not int for n in (span.start, span.end, span.line))
            or span.line < 1 or not 0 <= span.start < span.end
            for span in (self.condition_span, self.child_span)
        ) or self.condition_span.end >= self.child_span.start or self.condition_span.line >= self.child_span.line:
            raise ValueError("Case requires an ordered condition and a supported scoped child")

    def end_step(self, source, active_player: str, *, players) -> CaseTrigger | None:
        return CaseTrigger.discover(source, active_player, players=players)

    def available_child(self, source) -> SolvedChild | None:
        """Call during effective ability discovery, never for a pending child."""
        return self.child if case_face_available(source) and current_solved(source) else None


def case_scope(text: str) -> CaseScope | None:
    """Recognize only the entire supported pair. Preserve all other residuals."""
    lines = tuple(source_lines(text))
    if len(lines) != 2:
        return None
    (first, condition_span), (second, child_span) = lines
    if first != f"{CASE_LABELS[0]} — You have 20 or more life.":
        return None
    for child in SolvedChild:
        if second == f"{CASE_LABELS[1]} — {child.value}":
            return CaseScope(condition_span, child_span, child)
    return None
