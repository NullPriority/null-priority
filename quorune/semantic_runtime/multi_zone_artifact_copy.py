"""Closed multi-zone artifact triple token-copy handler (Daretti, Ingenious Iconoclast)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from .context import SemanticNodeError

MULTI_ZONE_ARTIFACT_COPY_OPERATION = "create_multi_zone_artifact_token_copies"
MULTI_ZONE_ARTIFACT_COPY_MECHANIC = "multi-zone-artifact-triple-token-copy"
MULTI_ZONE_ARTIFACT_COPY_CAPABILITY = "token.creation.multi_zone_artifact_copies"
MULTI_ZONE_ARTIFACT_COPY_TEMPLATE = "multi-zone-artifact-triple-token-copy-v1"
_MULTI_ZONE_ARTIFACT_TARGET_SCHEMA = {
    "zones": ["graveyard", "battlefield"],
    "categories": ["card", "permanent"],
    "types_any": ["artifact"],
    "count": 1,
}


def multi_zone_artifact_copy_effect() -> dict[str, Any]:
    return {
        "op": MULTI_ZONE_ARTIFACT_COPY_OPERATION,
        "copy_of": "$target.0",
        "quantity": 3,
    }


def multi_zone_artifact_copy_target_schema() -> dict[str, Any]:
    return dict(_MULTI_ZONE_ARTIFACT_TARGET_SCHEMA)


def multi_zone_artifact_copy_template(text: str):
    import re

    normalized = " ".join(text.strip().split())
    if re.fullmatch(
        r"Choose target artifact card in a graveyard or artifact on the battlefield\. "
        r"Create three tokens that are copies of it\.?",
        normalized,
        re.IGNORECASE,
    ) is None:
        return None
    return (
        MULTI_ZONE_ARTIFACT_COPY_TEMPLATE,
        (multi_zone_artifact_copy_effect(),),
        multi_zone_artifact_copy_target_schema(),
        (
            MULTI_ZONE_ARTIFACT_COPY_MECHANIC,
            "cr-111-tokens",
            "cr-115-targets",
            "cr-707-copying-objects",
        ),
    )


def multi_zone_artifact_copy_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value) for value in mechanic_ids}
    if (
        MULTI_ZONE_ARTIFACT_COPY_MECHANIC not in mechanics
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == MULTI_ZONE_ARTIFACT_COPY_OPERATION
            for effect in effects
        )
    ):
        return ()
    if (
        MULTI_ZONE_ARTIFACT_COPY_MECHANIC not in mechanics
        or len(effects) != 1
        or thaw_value(effects[0]) != multi_zone_artifact_copy_effect()
        or thaw_value(target_schema) != _MULTI_ZONE_ARTIFACT_TARGET_SCHEMA
        or type(target_schema["count"]) is not int
    ):
        return ()
    return (
        MULTI_ZONE_ARTIFACT_COPY_CAPABILITY,
        "target.revalidate_resolution",
        "token.creation.fixed_copy",
    )


def multi_zone_artifact_copy_runtime_dependencies(program) -> tuple[str, ...]:
    if (
        MULTI_ZONE_ARTIFACT_COPY_MECHANIC not in program.coverage
        and MULTI_ZONE_ARTIFACT_COPY_CAPABILITY not in program.capability_dependencies
        and not any(
            isinstance(effect, Mapping) and effect.get("op") == MULTI_ZONE_ARTIFACT_COPY_OPERATION
            for effect in program.effects
        )
    ):
        return ()
    required = multi_zone_artifact_copy_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Multi-zone artifact triple token copy requires its exact target and effect")
    return required


def is_closed_multi_zone_artifact_copy_program(program) -> bool:
    owners = multi_zone_artifact_copy_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(owners) and set(owners) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class MultiZoneArtifactCopyIntent:
    actor: str
    target_ref: str
    quantity: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.target_ref, self.reason)):
            raise ValueError("Multi-zone artifact copy intent requires actor, target_ref, and reason")
        if type(self.quantity) is not int or self.quantity <= 0:
            raise ValueError("Multi-zone artifact copy intent requires positive integer quantity")


@dataclass(frozen=True, slots=True)
class MultiZoneArtifactCopyHandler:
    operation: str = MULTI_ZONE_ARTIFACT_COPY_OPERATION
    handler_id: str = "generic.multi-zone-artifact-triple-token-copy.v1"
    schema_version: int = 1
    family: str = MULTI_ZONE_ARTIFACT_COPY_CAPABILITY
    rule_references: tuple[str, ...] = ("111.1", "608.2b", "707.2")
    capability_dependencies: tuple[str, ...] = (
        "target.revalidate_resolution",
        "token.creation.fixed_copy",
    )

    def lower(self, effect, context):
        from .intents import IntentPlan

        if (
            not isinstance(effect, Mapping)
            or set(effect) - {"op", "copy_of", "quantity", "reason", "_runtime_source"}
            or effect.get("op") != self.operation
            or type(effect.get("copy_of")) is not str
            or not effect["copy_of"]
            or type(effect.get("quantity")) is not int
            or effect["quantity"] != 3
        ):
            raise SemanticNodeError("Multi-zone artifact copy fields are incomplete or unknown")
        try:
            context.query.require_active_seat(context.actor)
            intent = MultiZoneArtifactCopyIntent(
                actor=context.actor,
                target_ref=effect["copy_of"],
                quantity=effect["quantity"],
                reason=str(effect.get("reason") or context.default_reason),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def execute_multi_zone_artifact_copy(host: Any, intent: MultiZoneArtifactCopyIntent) -> tuple[str, ...]:
    from ..token_creation import create_tokens
    from ..token_creation_identity import token_copy_snapshot

    target = host._resolve_object(intent.actor, intent.target_ref, zones={"graveyard", "battlefield"})
    if target.phased_out:
        return ()
    data = host._effective_card_data(target)
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    if "artifact" not in types:
        raise GameRuleError("Multi-zone artifact copy target must be an artifact")
    display_name = host.display_name(target.object_id)
    if target.zone == "graveyard":
        snapshot = token_copy_snapshot(host, target)
        created = create_tokens(
            host,
            intent.actor,
            name=display_name,
            quantity=intent.quantity,
            copy_of=target.ref,
            copy_source_zone="graveyard",
            copy_snapshot=snapshot,
            reason=intent.reason,
        )
    else:
        created = create_tokens(
            host,
            intent.actor,
            name=display_name,
            quantity=intent.quantity,
            copy_of=target.ref,
            copy_source_zone="battlefield",
            reason=intent.reason,
        )
    return tuple(created)
