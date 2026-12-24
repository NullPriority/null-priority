"""Current public commander candidates for a single resolving effect."""
from __future__ import annotations

from dataclasses import dataclass

from ..object_query import ObjectQueryResult
from ..replacement.immutable import FrozenMap, thaw_value
from .model import ObjectChoice, SemanticChoiceError, SemanticChoiceRequest


@dataclass(frozen=True, slots=True)
class CommanderOffer:
    """The effect supplies eligible objects. Only one current incarnation can be selected."""

    rows: tuple[ObjectQueryResult, ...]
    zones: tuple[str, ...]
    include_amount: bool = False
    optional: bool = False

    def __post_init__(self) -> None:
        if (len(self.rows) > 2
                or any(not row.commander or not row.known_to_actor or row.zone not in self.zones
                       or type(row.ref) is not str or not row.ref
                       or type(row.logical_object_id) is not str or not row.logical_object_id
                       for row in self.rows)
                or len({row.ref for row in self.rows}) != len(self.rows)
                or len({row.logical_object_id for row in self.rows}) != len(self.rows)):
            raise SemanticChoiceError("Invalid or ambiguous commander identities")

    def snapshot(self) -> tuple:
        # Preserve both existing continuation shapes and compare the entire offer.
        if self.include_amount:
            return tuple((row.ref, row.logical_object_id, int(row.mana_value)) for row in self.rows)
        return tuple((row.ref, row.logical_object_id) for row in self.rows)

    def request(self, context, operation: str, prompt: str, *, owner_relation: str) -> SemanticChoiceRequest:
        return SemanticChoiceRequest(
            prompt=prompt,
            choice=ObjectChoice(
                field_name="objects",
                legal_refs=tuple(row.ref for row in self.rows),
                zones=self.zones,
                minimum=0 if self.optional else 1,
                optional=self.optional,
                owner_relation=owner_relation,
            ),
            public_context=FrozenMap({
                "stack": context.stack_ref, "operation": operation,
                "objects": [{"id": row.ref, "name": row.printed_name} for row in self.rows],
            }),
        )

    def select(self, offered, response) -> ObjectQueryResult | None:
        current = thaw_value(self.snapshot())
        prior = thaw_value(offered)
        if (len(self.rows) < (1 if self.optional else 2) or prior != current
                or self.include_amount and any(type(row[2]) is not int for row in prior)):
            raise SemanticChoiceError("The offered commanders changed before selection")
        refs = response.get("objects", () if self.optional else None)
        if isinstance(refs, (list, tuple)):
            if self.optional and not refs:
                return None
            if len(refs) == 1 and type(refs[0]) is str:
                for row in self.rows:
                    if row.ref == refs[0]:
                        return row
        raise SemanticChoiceError("Choose exactly one of your offered commanders")
