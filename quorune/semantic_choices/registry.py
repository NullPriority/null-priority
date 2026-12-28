from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Iterable, Mapping, Protocol

from .context import SemanticChoiceContext, SemanticChoiceQuery
from .model import (
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


_STABLE_ID = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)+$")
_OPERATION = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")


class SemanticChoiceHandler(Protocol):
    operation: str
    handler_id: str
    schema_version: int
    rule_references: tuple[str, ...]
    capability_dependencies: tuple[str, ...]
    continuation_fields: tuple[str, ...]
    private_data: tuple[str, ...]
    projected_fields: tuple[str, ...]
    mutation_path: tuple[str, ...]
    replay_fixture: str
    test_modules: tuple[str, ...]

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation: ...

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion: ...


def trigger_choice_factory(effect, *, instructions=()):
    """Select only closed original instructions, never arbitrary optional choices."""
    op = effect.get("op")
    if op == "offer_optional_counter_placement":
        from ..counter_placement_event_model import placement_copy_subtype

        if placement_copy_subtype(effect):
            from .optional_counter_placement import OptionalCounterPlacementHandler

            return OptionalCounterPlacementHandler
    elif op == "connive" and effect.get("card") == "$target.0":
        from ..connive import FixedConniveSpec, connive_effect

        expected = connive_effect(FixedConniveSpec(), card="$target.0", player="$target.current_controller.0")
        grant = {"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Menace"}
        if (len(instructions) == 2 and instructions[0] == grant and instructions[1] == effect
                and effect == expected and type(effect["spec"]["schema_version"]) is int
                and type(effect["spec"]["count"]) is int):
            from .connive import FixedConniveChoiceHandler

            return FixedConniveChoiceHandler
    elif op == "offer_optional_effect" and effect.get("player") == "$controller":
        children = effect.get("effects")
        if (not isinstance(children, (list, tuple)) or len(children) != 1
                or not isinstance(children[0], Mapping) or children[0].get("op") != "attach"):
            return None
        from ..rules.defended_attack_draw import ATTACKER_AURA_TEMPLATE, attack_aura_result
        from ..replacement.immutable import FrozenMap

        if FrozenMap(effect) == FrozenMap(attack_aura_result(ATTACKER_AURA_TEMPLATE)[1][0]):
            from .optional_effect import OptionalEffectHandler

            return OptionalEffectHandler
    return None


def linked_choice_handler_type(effect):
    """Identify the two linked zone-change choices before or after seat binding."""
    if effect.get("op") == "offer_optional_effect":
        from ..rules.controller_top_exile_activation import CAST_LATEST_FIELD

        if CAST_LATEST_FIELD in effect:
            from .optional_effect import OptionalEffectHandler

            return OptionalEffectHandler
    if effect.get("op") == "offer_creature_sacrifice_return_monarch":
        from .sacrifice_return_monarch import SacrificeReturnMonarchHandler

        return SacrificeReturnMonarchHandler
    return None


def require_linked_choice_owner(registry, effect, handler, *, expected=None):
    """Resolve both indexes against the typed owner, including restored requests."""
    expected = expected or linked_choice_handler_type(effect)
    if expected is None:
        return
    if type(registry) is not SemanticChoiceRegistry or not registry._frozen:
        raise SemanticChoiceError("Expected a frozen semantic choice registry")
    registry.describe_exact_choice(expected())
    if registry.handler_for_operation(effect["op"]) is not handler:
        raise SemanticChoiceError("Semantic choice dispatch owner changed")


class SemanticChoiceRegistry:
    """Frozen one-operation/one-handler semantic-choice registry."""

    def __init__(self, handlers: Iterable[SemanticChoiceHandler] = ()):
        self._by_operation: dict[str, SemanticChoiceHandler] = {}
        self._by_id: dict[str, SemanticChoiceHandler] = {}
        self._frozen = False
        for handler in handlers:
            self.register(handler)

    def register(self, handler: SemanticChoiceHandler) -> None:
        if self._frozen:
            raise SemanticChoiceError("The semantic choice registry is frozen")
        operation = str(handler.operation)
        handler_id = str(handler.handler_id)
        if _OPERATION.fullmatch(operation) is None:
            raise SemanticChoiceError(
                f"Invalid semantic choice operation {operation!r}"
            )
        if _STABLE_ID.fullmatch(handler_id) is None:
            raise SemanticChoiceError(
                f"Invalid semantic choice handler id {handler_id!r}"
            )
        if type(handler.schema_version) is not int or handler.schema_version < 1:
            raise SemanticChoiceError(
                f"Handler {handler_id} has an invalid schema version"
            )
        if not callable(getattr(handler, "prepare", None)) or not callable(
            getattr(handler, "complete", None)
        ):
            raise SemanticChoiceError(
                f"Handler {handler_id} must own prepare and complete"
            )
        if not handler.rule_references or len(handler.rule_references) != len(
            set(handler.rule_references)
        ):
            raise SemanticChoiceError(
                f"Handler {handler_id} has invalid rule references"
            )
        dependencies = tuple(handler.capability_dependencies)
        if len(dependencies) != len(set(dependencies)) or any(
            _STABLE_ID.fullmatch(value) is None for value in dependencies
        ):
            raise SemanticChoiceError(
                f"Handler {handler_id} has invalid capability dependencies"
            )
        if operation in self._by_operation:
            raise SemanticChoiceError(
                f"Duplicate semantic choice operation {operation!r}"
            )
        if handler_id in self._by_id:
            raise SemanticChoiceError(
                f"Duplicate semantic choice handler id {handler_id!r}"
            )
        self._by_operation[operation] = handler
        self._by_id[handler_id] = handler

    def freeze(self) -> "SemanticChoiceRegistry":
        self._frozen = True
        return self

    def handler_for_operation(self, operation: str) -> SemanticChoiceHandler:
        try:
            return self._by_operation[str(operation).casefold()]
        except KeyError as exc:
            raise SemanticChoiceError(
                f"Unknown semantic choice operation {operation!r}"
            ) from exc

    def describe_exact_choice(self, expected: SemanticChoiceHandler) -> dict[str, Any]:
        """Require matching dispatch and continuation owners before binding a choice."""
        handler = self.handler_for_operation(expected.operation)
        if (type(handler) is not type(expected) or handler != expected
                or type(handler.schema_version) is not int
                or self._by_id.get(expected.handler_id) is not handler
                or not callable(handler.prepare) or not callable(handler.complete)):
            raise SemanticChoiceError("Choice owner differs from its registered contract")
        return describe_choice_passthrough(handler)

    def requires_object_rows(self, effect: Mapping[str, Any]) -> bool:
        """Use complete object facts unless the typed choice owner opts out."""

        handler = self._by_operation.get(str(effect.get("op") or "").casefold())
        requirement = getattr(handler, "requires_object_rows", None)
        return not callable(requirement) or requirement(effect)

    def decode_continuation(
        self,
        value: Mapping[str, Any],
    ) -> tuple[SemanticChoiceHandler, SemanticChoiceContinuation]:
        if value.get("schema_version") == 2:
            handler_id = value.get("handler_id")
            if not isinstance(handler_id, str):
                raise SemanticChoiceError(
                    "Semantic continuation requires a handler_id"
                )
            handler = self._by_id.get(handler_id)
            if handler is None:
                raise SemanticChoiceError(
                    f"Unknown semantic choice handler {handler_id!r}"
                )
            continuation = SemanticChoiceContinuation.from_dict(value)
        else:
            effect = value.get("effect")
            if not isinstance(effect, Mapping):
                raise SemanticChoiceError(
                    "Legacy semantic continuation requires an effect mapping"
                )
            operation = effect.get("op")
            if not isinstance(operation, str):
                raise SemanticChoiceError(
                    "Legacy semantic continuation requires an operation"
                )
            handler = self.handler_for_operation(operation)
            continuation = SemanticChoiceContinuation.from_dict(
                value,
                legacy_handler_id=handler.handler_id,
                legacy_handler_version=handler.schema_version,
            )
        if continuation.handler_id != handler.handler_id:
            raise SemanticChoiceError("Semantic choice handler identity changed")
        if continuation.handler_version != handler.schema_version:
            raise SemanticChoiceError("Semantic choice handler version changed")
        effect_operation = continuation.effect.get("op")
        if effect_operation != handler.operation:
            raise SemanticChoiceError("Semantic choice operation changed")
        require_linked_choice_owner(self, continuation.effect, handler)
        return handler, continuation

    def describe(self, operation: str) -> dict[str, Any]:
        handler = self.handler_for_operation(operation)
        return {
            "operation": handler.operation,
            "handler_id": handler.handler_id,
            "schema_version": handler.schema_version,
            "rule_references": list(handler.rule_references),
            "capability_dependencies": list(handler.capability_dependencies),
            "continuation_fields": list(handler.continuation_fields),
            "private_data": list(handler.private_data),
            "projected_fields": list(handler.projected_fields),
            "mutation_path": list(handler.mutation_path),
            "replay_fixture": handler.replay_fixture,
            "test_modules": list(handler.test_modules),
        }

    def inventory(self) -> list[dict[str, Any]]:
        return [
            self.describe(operation)
            for operation in sorted(self._by_operation)
        ]

    @property
    def operations(self) -> tuple[str, ...]:
        return tuple(sorted(self._by_operation))

    @property
    def fingerprint(self) -> str:
        serialized = json.dumps(
            {"schema_version": 1, "handlers": self.inventory()},
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def describe_choice_passthrough(handler: Any) -> dict[str, Any]:
    return {
        "handler_id": handler.handler_id,
        "operation": handler.operation,
        "schema_version": handler.schema_version,
        "capability_dependencies": list(handler.capability_dependencies),
    }
