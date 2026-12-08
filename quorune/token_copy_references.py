from __future__ import annotations

"""Copy-reference models and callbacks for the native occurrence owner."""

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from _quorune_rules_native import TokenCopyReferences

from .attachment_references import AttachmentObjectIdentity
from .token_copy_recipes import TokenCopyRecipeError, TokenCopyRecipeSpec, copy_recipes


COPY_REFERENCE_CONTEXT = "token_copy_references_v1"
ATTACHED_COPY_PAYMENT_CONTEXT = "attached_copy_payment_v1"


@dataclass(frozen=True, slots=True)
class _DepartedAttachmentModel:
    identity: AttachmentObjectIdentity
    controller: str
    creature: bool

    def __post_init__(self):
        TokenCopyReferences.validate_departure(self.identity, self.controller, self.creature)

    def to_dict(self):
        return {"identity": self.identity.to_dict(), "controller": self.controller, "creature": self.creature}

    @classmethod
    def from_dict(cls, raw):
        return cls(*TokenCopyReferences.unpack_departure(raw))


@dataclass(frozen=True, slots=True)
class _AttachedCopySeal:
    qualified: AttachmentObjectIdentity | None = None
    departure: _DepartedAttachmentModel | None = None

    def to_dict(self):
        return {"schema_version": 1,
                "qualified": self.qualified.to_dict() if self.qualified is not None else None,
                "departure": self.departure.to_dict() if self.departure is not None else None}

    @classmethod
    def from_item(cls, item):
        return cls(*TokenCopyReferences.unpack_seal(item))


def _snapshot(host: Any, card: Any) -> dict[str, Any]:
    return TokenCopyReferences.capture_snapshot(host, card)


def copy_source_context(host: Any, source: Any, effects: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return TokenCopyReferences.source_context(host, source, effects)


def triggered_copy_reference_context(host, program, event, context):
    return TokenCopyReferences.trigger_context(host, program, event, context)


def source_attachment_copy_identity(host: Any, item: Any, attachment_kind: str, *, attachment_type="creature"):
    return TokenCopyReferences.attachment_identity(host, item, attachment_kind, attachment_type)


def bind_attached_copy_payment(host, item, raw):
    return TokenCopyReferences.bind_payment(host, item, raw)


def copy_reference_snapshot(host: Any, item: Any, recipe: TokenCopyRecipeSpec, *, target_index=None,
                            use_phased_lki=False, paid_attachment=False) -> Mapping[str, Any] | None:
    return TokenCopyReferences.reference(host, item, recipe, target_index, use_phased_lki, paid_attachment)


def pin_copy_characteristic_departures(host: Any, cards: Sequence[Any], *, error_type=TokenCopyRecipeError,
                                       phase_out=False) -> None:
    TokenCopyReferences.pin(host, cards, error_type, phase_out)


def grouped_graveyard_copy_reference_context(host, program, source, context):
    return TokenCopyReferences.group_context(host, program, source, context)


def named_occurrence_copy_reference(host, item, key):
    return TokenCopyReferences.named_reference(host, item, key)


def _pin_grouped_graveyard_copy_departures(host, departing):
    from .trigger_processing import pin_trigger_context_entry

    snapshots = {}

    def capture(context):
        return TokenCopyReferences.grouped_departure(host, departing, context, snapshots)

    pin_trigger_context_entry(host, COPY_REFERENCE_CONTEXT, capture)
