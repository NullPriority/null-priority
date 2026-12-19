from __future__ import annotations

from collections.abc import KeysView
import hashlib
import json
import re
from typing import Any, Generic, Iterable, Mapping, Protocol, Self, TypeVar

from .context import SemanticNodeError


_STABLE_ID = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)+$")


class RuntimeComponentHandler(Protocol):
    handler_id: str
    schema_version: int
    family: str
    event: str
    rule_references: tuple[str, ...]
    capability_dependencies: tuple[str, ...]

    def validate(self, descriptor: Mapping[str, Any]) -> Any: ...

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: Any,
    ) -> tuple[Any, ...]: ...


def _describe_handler(handler: RuntimeComponentHandler) -> dict[str, Any]:
    return {
        "handler_id": handler.handler_id,
        "schema_version": handler.schema_version,
        "family": handler.family,
        "event": handler.event,
        "rule_references": list(handler.rule_references),
        "capability_dependencies": list(handler.capability_dependencies),
    }


ContextT = TypeVar("ContextT")
IntentT = TypeVar("IntentT")


class RuntimeComponentRegistry(Generic[ContextT, IntentT]):
    def __init__(
        self, handlers: Iterable[RuntimeComponentHandler] = ()
    ) -> None:
        self._handlers: dict[str, RuntimeComponentHandler] = {}
        self._frozen = False
        for handler in handlers:
            self.register(handler)

    def register(self, handler: RuntimeComponentHandler) -> None:
        if self._frozen:
            raise SemanticNodeError("The runtime handler registry is frozen")
        if _STABLE_ID.fullmatch(handler.handler_id) is None:
            raise SemanticNodeError(
                f"Invalid runtime handler ID {handler.handler_id!r}"
            )
        if handler.handler_id in self._handlers:
            raise SemanticNodeError(
                f"Duplicate runtime handler ID {handler.handler_id!r}"
            )
        if _STABLE_ID.fullmatch(str(handler.family)) is None:
            raise SemanticNodeError(
                f"Runtime handler {handler.handler_id} has an invalid family"
            )
        if type(handler.schema_version) is not int or handler.schema_version < 1:
            raise SemanticNodeError(
                f"Runtime handler {handler.handler_id} has an invalid schema version"
            )
        if not str(handler.event).strip():
            raise SemanticNodeError(
                f"Runtime handler {handler.handler_id} requires an event"
            )
        if not handler.rule_references or len(handler.rule_references) != len(
            set(handler.rule_references)
        ):
            raise SemanticNodeError(
                f"Runtime handler {handler.handler_id} has invalid rule references"
            )
        dependencies = tuple(handler.capability_dependencies)
        if len(dependencies) != len(set(dependencies)) or any(
            _STABLE_ID.fullmatch(value) is None for value in dependencies
        ):
            raise SemanticNodeError(
                f"Runtime handler {handler.handler_id} has invalid capability dependencies"
            )
        self._handlers[handler.handler_id] = handler

    def freeze(self) -> Self:
        self._frozen = True
        return self

    def require_registered_capabilities(self, capabilities: Any) -> None:
        missing = sorted(
            dependency
            for handler in self.inventory()
            for dependency in handler["capability_dependencies"]
            if capabilities.capability(dependency) is None
        )
        if missing:
            raise SemanticNodeError(
                "Runtime handlers reference unknown capabilities: "
                + ", ".join(missing)
            )

    def freeze_with_capabilities(self, capabilities: Any) -> Self:
        """Validate capability references before publishing the registry."""
        self.require_registered_capabilities(capabilities)
        return self.freeze()

    def _handler(
        self, descriptor: Mapping[str, Any]
    ) -> RuntimeComponentHandler:
        handler_id = str(descriptor.get("handler_id") or "")
        handler = self._handlers.get(handler_id)
        if handler is None:
            raise SemanticNodeError(
                f"Unknown runtime handler ID {handler_id!r}"
            )
        return handler

    def validate(self, descriptor: Mapping[str, Any]) -> None:
        self._handler(descriptor).validate(descriptor)

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: ContextT,
    ) -> tuple[IntentT, ...]:
        return self._handler(descriptor).lower(descriptor, context)

    def _compile_replacement_effect(
        self, descriptor: Mapping[str, Any], context: ContextT,
    ) -> IntentT:
        handler = self._handler(descriptor)
        compiler = getattr(handler, "replacement_effect", None)
        if compiler is None:
            raise SemanticNodeError(
                f"Runtime handler {handler.handler_id} cannot compile a replacement effect"
            )
        return compiler(descriptor, context)

    def lower_registered(
        self, descriptors: Iterable[Mapping[str, Any]], context: ContextT,
    ) -> tuple[IntentT, ...]:
        """Lower the descriptors owned by this registry in their original order."""
        values: list[IntentT] = []
        for descriptor in descriptors:
            handler = self._handlers.get(str(descriptor.get("handler_id") or ""))
            if handler is not None:
                values.extend(handler.lower(descriptor, context))
        return tuple(values)

    def inventory(self) -> list[dict[str, Any]]:
        return [
            _describe_handler(self._handlers[handler_id])
            for handler_id in sorted(self._handlers)
        ]

    @property
    def handler_ids(self) -> KeysView[str]:
        return self._handlers.keys()

    def describe(self, handler_id: str) -> dict[str, Any] | None:
        for registered_id in sorted(self._handlers):
            handler = self._handlers[registered_id]
            if handler.handler_id == handler_id:
                return _describe_handler(handler)
        return None

    @property
    def fingerprint(self) -> str:
        payload = json.dumps(
            {"schema_version": 1, "handlers": self.inventory()},
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def exact_fields(
    value: Mapping[str, Any],
    expected: set[str],
    *,
    field: str,
) -> None:
    if len(value) == len(expected):
        for key in expected:
            if key not in value:
                break
        else:
            return
    actual = set(value)
    missing = sorted(expected - actual)
    unknown = sorted(actual - expected)
    if missing:
        raise SemanticNodeError(
            f"{field} is missing required fields: {', '.join(missing)}"
        )
    if unknown:
        raise SemanticNodeError(
            f"{field} has unknown fields: {', '.join(unknown)}"
        )



def validate_handler_envelope(
    handler: RuntimeComponentHandler,
    descriptor: Mapping[str, Any],
    payload_fields: set[str],
    *,
    require_integer_version: bool = False,
) -> Any:
    """Validate the common fields before interpreting a handler's payload."""
    exact_fields(
        descriptor,
        payload_fields | {"handler_id", "schema_version", "event"},
        field="runtime handler",
    )
    if descriptor["handler_id"] != handler.handler_id:
        raise SemanticNodeError("Runtime handler ID does not match registry")
    version = descriptor["schema_version"]
    if (require_integer_version and type(version) is not int) or version != handler.schema_version:
        raise SemanticNodeError(f"Unsupported {handler.handler_id} schema version")
    if descriptor["event"] != handler.event:
        raise SemanticNodeError(f"{handler.handler_id} must handle {handler.event}")
    return version


def nonempty_strings(value: Any, *, field: str) -> tuple[str, ...]:
    if type(value) is not list:
        raise SemanticNodeError(f"{field} must be a list of nonempty strings")
    if len(value) == 1:
        item = value[0]
        if type(item) is not str or not item.strip():
            raise SemanticNodeError(f"{field} must be a list of nonempty strings")
        return (item,)
    if any(type(item) is not str or not item.strip() for item in value):
        raise SemanticNodeError(f"{field} must be a list of nonempty strings")
    result = tuple(value)
    if len(result) != len(set(result)):
        raise SemanticNodeError(f"{field} must contain unique values")
    return result
