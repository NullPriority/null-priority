from __future__ import annotations

import hashlib
import json
import re
from types import MethodType
from typing import Any, Iterable, Mapping

from ..native_rules import native as _native
from .context import ReadOnlyHandlerContext
from .handlers import SemanticNodeHandler
from .intents import IntentPlan


_STABLE_ID = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)+$")
_OPERATION = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
_HANDLER_FIELDS = ("operation", "handler_id", "schema_version", "family", "rule_references", "capability_dependencies")
_CANONICAL_HANDLER_COLUMNS = tuple(sorted((name, index) for index, name in enumerate(_HANDLER_FIELDS)))
_NATIVE_HANDLER_ROWS = getattr(_native, "canonical_semantic_handler_rows", None)
_JSON_DUMPS = json.dumps
_JSON_DUMPS_CODE = json.dumps.__code__
_JSON_ENCODER = json.encoder.JSONEncoder
_JSON_ENCODER_METHODS = tuple(
    (name, method, method.__code__) for name in ("__init__", "encode", "iterencode")
    for method in (getattr(_JSON_ENCODER, name),)
)


class SemanticHandlerRegistryError(ValueError):
    """The typed semantic handler registry is malformed."""


def _handler_values(handler, *, detach_sequences: bool):
    operation = handler.operation
    handler_id = handler.handler_id
    schema_version = handler.schema_version
    family = handler.family
    references = handler.rule_references
    if detach_sequences or type(references) is not tuple:
        references = list(references)
    dependencies = handler.capability_dependencies
    if detach_sequences or type(dependencies) is not tuple:
        dependencies = list(dependencies)
    return operation, handler_id, schema_version, family, references, dependencies


def _handler_description(handler):
    return dict(zip(_HANDLER_FIELDS, _handler_values(handler, detach_sequences=True)))


def _stock_method(method, receiver, standard, code):
    return (type(method) is MethodType and method.__self__ is receiver
            and method.__func__ is standard and standard.__code__ is code)


def _stock_json_encoder():
    return (json.dumps is _JSON_DUMPS and json.dumps.__code__ is _JSON_DUMPS_CODE
            and json.JSONEncoder is _JSON_ENCODER
            and all((current := getattr(_JSON_ENCODER, name)) is method and current.__code__ is code
                    for name, method, code in _JSON_ENCODER_METHODS))


class SemanticHandlerRegistry:
    def __init__(self, handlers: Iterable[SemanticNodeHandler] = ()):
        self._by_operation: dict[str, SemanticNodeHandler] = {}
        self._handler_ids: set[str] = set()
        self._frozen = False
        for handler in handlers:
            self.register(handler)

    def register(self, handler: SemanticNodeHandler) -> None:
        if self._frozen:
            raise SemanticHandlerRegistryError(
                "The semantic handler registry is frozen"
            )
        operation = str(handler.operation)
        handler_id = str(handler.handler_id)
        if _OPERATION.fullmatch(operation) is None:
            raise SemanticHandlerRegistryError(
                f"Invalid semantic operation {operation!r}"
            )
        if _STABLE_ID.fullmatch(handler_id) is None:
            raise SemanticHandlerRegistryError(
                f"Invalid semantic handler id {handler_id!r}"
            )
        if type(handler.schema_version) is not int or handler.schema_version < 1:
            raise SemanticHandlerRegistryError(
                f"Handler {handler_id} has an invalid schema version"
            )
        if _STABLE_ID.fullmatch(str(handler.family)) is None:
            raise SemanticHandlerRegistryError(
                f"Handler {handler_id} has an invalid family"
            )
        if not handler.rule_references or len(handler.rule_references) != len(
            set(handler.rule_references)
        ):
            raise SemanticHandlerRegistryError(
                f"Handler {handler_id} has invalid rule references"
            )
        dependencies = tuple(handler.capability_dependencies)
        if len(dependencies) != len(set(dependencies)) or any(
            _STABLE_ID.fullmatch(value) is None for value in dependencies
        ):
            raise SemanticHandlerRegistryError(
                f"Handler {handler_id} has invalid capability dependencies"
            )
        if operation in self._by_operation:
            raise SemanticHandlerRegistryError(
                f"Duplicate semantic operation {operation!r}"
            )
        if handler_id in self._handler_ids:
            raise SemanticHandlerRegistryError(
                f"Duplicate semantic handler id {handler_id!r}"
            )
        self._by_operation[operation] = handler
        self._handler_ids.add(handler_id)

    def freeze(self) -> "SemanticHandlerRegistry":
        self._frozen = True
        return self

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan | None:
        operation = str(effect.get("op") or "").casefold()
        handler = self._by_operation.get(operation)
        if handler is None:
            return None
        return handler.lower(effect, context)

    def describe(self, operation: str) -> dict[str, Any] | None:
        handler = self._by_operation.get(str(operation).casefold())
        if handler is None:
            return None
        return _handler_description(handler)

    def _stock_sorted_inventory(self) -> bool:
        return (type(self) is SemanticHandlerRegistry
                and SemanticHandlerRegistry.__getattribute__ is object.__getattribute__
                and self._frozen is True
                and type(self._by_operation) is dict
                and _stock_method(self.describe, self, _STANDARD_DESCRIBE, _STANDARD_DESCRIBE_CODE))

    def _inventory_handlers(self):
        for operation in sorted(self._by_operation):
            # Registered operation keys are already lowercase ASCII. Keep a
            # live lookup for each row so metadata can reflect registry updates.
            key = (operation if type(operation) is str and operation.isascii() and operation.islower()
                   else str(operation).casefold())
            handler = self._by_operation.get(key)
            if handler is None:
                raise SemanticHandlerRegistryError(f"Handler index lost operation {operation!r}")
            yield handler

    def inventory(self) -> list[dict[str, Any]]:
        if self._stock_sorted_inventory():
            return [_handler_description(handler) for handler in self._inventory_handlers()]
        result: list[dict[str, Any]] = []
        for operation in sorted(self._by_operation):
            descriptor = self.describe(operation)
            if descriptor is None:  # Defensive against internal index drift.
                raise SemanticHandlerRegistryError(
                    f"Handler index lost operation {operation!r}"
                )
            result.append(descriptor)
        return result

    @property
    def fingerprint(self) -> str:
        if (_NATIVE_HANDLER_ROWS is not None and self._stock_sorted_inventory() and _stock_json_encoder()
                and _stock_method(self.inventory, self, _STANDARD_INVENTORY, _STANDARD_INVENTORY_CODE)):
            rows = [_handler_values(handler, detach_sequences=False) for handler in self._inventory_handlers()]
            payload = _NATIVE_HANDLER_ROWS(rows, _CANONICAL_HANDLER_COLUMNS)
            if payload is not None:
                return hashlib.sha256(payload).hexdigest()
            # Use the values already captured. Extension getters must run once.
            inventory = [dict(zip(_HANDLER_FIELDS, (*row[:4], list(row[4]), list(row[5])))) for row in rows]
        else:
            inventory = self.inventory()
        payload = json.dumps(
            {"schema_version": 1, "handlers": inventory},
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_STANDARD_DESCRIBE = SemanticHandlerRegistry.describe
_STANDARD_DESCRIBE_CODE = _STANDARD_DESCRIBE.__code__
_STANDARD_INVENTORY = SemanticHandlerRegistry.inventory
_STANDARD_INVENTORY_CODE = _STANDARD_INVENTORY.__code__
