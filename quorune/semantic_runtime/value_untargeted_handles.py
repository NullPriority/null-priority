"""CR 608.2k typed untargeted logical-object handles."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Mapping

from .context import SemanticNodeError
from .value_game_info import _require_nonempty_str

if TYPE_CHECKING:
    from .values import SemanticValueHost


class UntargetedObjectOrigin(str, Enum):
    """Where an untargeted object reference was originally established (CR 608.2k)."""

    COST = "cost"
    TRIGGER_CONDITION = "trigger_condition"


@dataclass(frozen=True, slots=True)
class UntargetedLogicalObjectHandle:
    """CR 608.2k: typed untargeted handle keyed on logical incarnation, not characteristics."""

    binding_id: str
    object_id: str
    logical_object_id: str
    zone_change_counter: int
    expected_zone: str
    origin: UntargetedObjectOrigin
    original_ref: str | None = None

    def __post_init__(self) -> None:
        _require_nonempty_str(self.binding_id, "Untargeted handle binding_id")
        _require_nonempty_str(self.object_id, "Untargeted handle object_id")
        _require_nonempty_str(self.logical_object_id, "Untargeted handle logical_object_id")
        if type(self.zone_change_counter) is not int or self.zone_change_counter < 0:
            raise SemanticNodeError("Untargeted handle zone_change_counter must be a nonnegative integer")
        _require_nonempty_str(self.expected_zone, "Untargeted handle expected_zone")
        if not isinstance(self.origin, UntargetedObjectOrigin):
            raise SemanticNodeError("Untargeted handle origin must be an UntargetedObjectOrigin")
        if self.original_ref is not None:
            _require_nonempty_str(self.original_ref, "Untargeted handle original_ref")

    def matches_card(self, card: Any, *, require_current_zone: bool = True) -> bool:
        """True iff ``card`` is the same logical object (ignores all characteristic changes)."""
        if card is None:
            return False
        if (
            getattr(card, "object_id", None) != self.object_id
            or getattr(card, "logical_object_id", None) != self.logical_object_id
            or getattr(card, "zone_change_counter", None) != self.zone_change_counter
            or getattr(card, "phased_out", False) is True
        ):
            return False
        if require_current_zone and getattr(card, "zone", None) != self.expected_zone:
            return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "untargeted_logical_object",
            "schema_version": 1,
            "binding_id": self.binding_id,
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "zone_change_counter": self.zone_change_counter,
            "expected_zone": self.expected_zone,
            "origin": self.origin.value,
            "original_ref": self.original_ref,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> UntargetedLogicalObjectHandle:
        expected_keys = {
            "kind",
            "schema_version",
            "binding_id",
            "object_id",
            "logical_object_id",
            "zone_change_counter",
            "expected_zone",
            "origin",
            "original_ref",
        }
        if not isinstance(value, Mapping) or set(value) != expected_keys:
            raise SemanticNodeError("Malformed untargeted_logical_object handle")
        if (
            value["kind"] != "untargeted_logical_object"
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise SemanticNodeError("Unsupported untargeted_logical_object schema version")
        try:
            origin = UntargetedObjectOrigin(value["origin"])
        except ValueError as exc:
            raise SemanticNodeError(f"Unknown untargeted handle origin: {value['origin']!r}") from exc
        return cls(
            binding_id=value["binding_id"],
            object_id=value["object_id"],
            logical_object_id=value["logical_object_id"],
            zone_change_counter=value["zone_change_counter"],
            expected_zone=value["expected_zone"],
            origin=origin,
            original_ref=value["original_ref"],
        )


def bind_untargeted_logical_object(
    card: Any,
    *,
    binding_id: str,
    origin: UntargetedObjectOrigin | str,
    expected_zone: str | None = None,
) -> UntargetedLogicalObjectHandle:
    """CR 608.2k: create a typed untargeted logical-object handle from a live card."""
    if card is None:
        raise SemanticNodeError("Cannot bind untargeted handle for missing card")
    resolved_origin = (
        origin if isinstance(origin, UntargetedObjectOrigin) else UntargetedObjectOrigin(origin)
        if type(origin) is str and origin in {o.value for o in UntargetedObjectOrigin}
        else None
    )
    if resolved_origin is None:
        raise SemanticNodeError(f"Invalid untargeted handle origin: {origin!r}")
    zone = expected_zone if expected_zone is not None else getattr(card, "zone", None)
    return UntargetedLogicalObjectHandle(
        binding_id=binding_id,
        object_id=getattr(card, "object_id", None),
        logical_object_id=getattr(card, "logical_object_id", None),
        zone_change_counter=getattr(card, "zone_change_counter", None),
        expected_zone=zone,
        origin=resolved_origin,
        original_ref=getattr(card, "ref", None),
    )


def store_untargeted_handle_in_context(
    context: dict[str, Any],
    handle: UntargetedLogicalObjectHandle,
) -> dict[str, Any]:
    """Store a serialized CR 608.2k handle into a stack/trigger context without clobbering."""
    if not isinstance(context, dict) or not isinstance(handle, UntargetedLogicalObjectHandle):
        raise SemanticNodeError("Expected context dict and UntargetedLogicalObjectHandle")
    bucket = context.setdefault("untargeted_object_handles", {})
    if not isinstance(bucket, dict):
        raise SemanticNodeError("context['untargeted_object_handles'] must be a dict")
    payload = handle.to_dict()
    existing = bucket.get(handle.binding_id)
    if existing is not None and existing != payload:
        raise SemanticNodeError(
            f"Untargeted logical-object binding {handle.binding_id!r} is already bound to a different object"
        )
    bucket[handle.binding_id] = payload
    return payload


def resolve_untargeted_logical_object(
    host: SemanticValueHost,
    handle: UntargetedLogicalObjectHandle | Mapping[str, Any],
    *,
    require_current_zone: bool = True,
) -> Any | None:
    """CR 608.2k: resolve an untargeted object by logical identity, ignoring characteristic changes."""
    parsed = (
        handle
        if isinstance(handle, UntargetedLogicalObjectHandle)
        else UntargetedLogicalObjectHandle.from_dict(handle)
    )
    card = host.state.cards.get(parsed.object_id)
    if not parsed.matches_card(card, require_current_zone=require_current_zone):
        return None
    return card


def resolve_untargeted_handle_from_item(
    host: SemanticValueHost,
    item: Any,
    binding_id: str,
    *,
    require_current_zone: bool = True,
) -> Any | None:
    """CR 608.2k: look up and resolve a stored untargeted handle from a stack item's context."""
    _require_nonempty_str(binding_id, "Untargeted handle binding_id")
    context = getattr(item, "context", None)
    if not isinstance(context, Mapping):
        raise SemanticNodeError("Stack item context is missing")
    bucket = context.get("untargeted_object_handles")
    if not isinstance(bucket, Mapping) or binding_id not in bucket:
        raise SemanticNodeError(f"Untargeted logical-object binding {binding_id!r} is missing")
    return resolve_untargeted_logical_object(
        host,
        bucket[binding_id],
        require_current_zone=require_current_zone,
    )


__all__ = [
    "UntargetedLogicalObjectHandle",
    "UntargetedObjectOrigin",
    "bind_untargeted_logical_object",
    "resolve_untargeted_handle_from_item",
    "resolve_untargeted_logical_object",
    "store_untargeted_handle_in_context",
]
