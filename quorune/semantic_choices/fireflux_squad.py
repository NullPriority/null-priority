"""Semantic choice handler for Fireflux Squad's attack trigger."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.fireflux_squad import (
    FIREFLUX_SQUAD_CAPABILITY,
    FIREFLUX_SQUAD_HANDLER_ID,
    FIREFLUX_SQUAD_NAME,
    FIREFLUX_SQUAD_OP,
    FirefluxSquadAttackIntent,
    legal_fireflux_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True)
class FirefluxSquadChoiceHandler:
    """Optional target choice for Fireflux Squad's attack trigger.

    Allows the controller to choose another attacking creature they control to
    exile, or decline (empty selection / ``accept=False``). When no legal
    targets exist, auto-continues with a declined intent.
    """

    handler_id: str = FIREFLUX_SQUAD_HANDLER_ID
    operation: str = FIREFLUX_SQUAD_OP
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.7",
        "CR 400.7",
        "CR 508.1",
        "CR 508.4",
        "CR 603.2",
        "CR 603.5",
        "CR 701.10a",
        "CR 701.20a",
    )
    capability_dependencies: tuple[str, ...] = (FIREFLUX_SQUAD_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source") or getattr(item, "source_ref", "") or "")
        stack_ref = str(effect.get("_stack_ref") or getattr(item, "ref", "") or "")
        raw_targets = effect.get("legal_target_refs")
        if raw_targets is None:
            legal_targets = legal_fireflux_targets(host_or_query, source_ref, controller)
        else:
            legal_targets = tuple(str(r) for r in raw_targets if r)

        continuation = FrozenMap(
            {
                "handler_id": self.handler_id,
                "controller": controller,
                "source_ref": source_ref,
                "stack_ref": stack_ref,
                "legal_target_refs": legal_targets,
                "optional": True,
            }
        )

        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(),
                auto_continue=AutoContinue(reason="fireflux_squad_no_legal_targets"),
            )

        request = SemanticChoiceRequest(
            prompt=f"{FIREFLUX_SQUAD_NAME}: you may exile another target attacking creature you control.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_targets,
                zones=("battlefield",),
                minimum=0,
                maximum=1,
                optional=True,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "stack_ref": stack_ref,
                    "legal_target_refs": legal_targets,
                }
            ),
            simultaneous_actors=(controller,) if controller else (),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation: Mapping[str, Any],
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(continuation.get("source_ref") or getattr(item, "source_ref", "") or "")
        stack_ref = str(continuation.get("stack_ref") or getattr(item, "ref", "") or "")
        raw_targets = continuation.get("legal_target_refs")
        if raw_targets is None:
            legal_targets = set(legal_fireflux_targets(host_or_query, source_ref, controller))
        else:
            legal_targets = {str(r) for r in raw_targets if r}

        if response is None:
            return SemanticChoiceCompletion(
                intents=(
                    FirefluxSquadAttackIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        accept_optional=False,
                        stack_ref=stack_ref,
                    ),
                )
            )

        selected = ""
        if isinstance(response, str):
            selected = response
        elif isinstance(response, (list, tuple)):
            if len(response) > 1:
                raise SemanticChoiceError(f"{FIREFLUX_SQUAD_NAME}: at most one attacking creature may be chosen")
            if len(response) == 1:
                selected = str(response[0] or "")
        elif isinstance(response, Mapping):
            if response.get("accept") is False:
                return SemanticChoiceCompletion(
                    intents=(
                        FirefluxSquadAttackIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref="",
                            accept_optional=False,
                            stack_ref=stack_ref,
                        ),
                    )
                )
            raw = response.get("target_ref") or response.get("selected") or ""
            if isinstance(raw, (list, tuple)):
                if len(raw) > 1:
                    raise SemanticChoiceError(f"{FIREFLUX_SQUAD_NAME}: at most one attacking creature may be chosen")
                selected = str(raw[0] or "") if raw else ""
            else:
                selected = str(raw or "")
        else:
            raise SemanticChoiceError(f"{FIREFLUX_SQUAD_NAME}: unsupported choice response type {type(response).__name__}")

        if not selected:
            return SemanticChoiceCompletion(
                intents=(
                    FirefluxSquadAttackIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        accept_optional=False,
                        stack_ref=stack_ref,
                    ),
                )
            )

        if selected == source_ref:
            raise SemanticChoiceError(f"{FIREFLUX_SQUAD_NAME}: cannot exile itself")
        if selected not in legal_targets:
            raise SemanticChoiceError(f"{FIREFLUX_SQUAD_NAME}: {selected!r} is not a legal attacking creature you control")

        return SemanticChoiceCompletion(
            intents=(
                FirefluxSquadAttackIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=selected,
                    accept_optional=True,
                    stack_ref=stack_ref,
                ),
            )
        )


FIREFLUX_SQUAD_CHOICE_HANDLERS: tuple[FirefluxSquadChoiceHandler, ...] = (
    FirefluxSquadChoiceHandler(),
)

__all__ = [
    "FIREFLUX_SQUAD_CHOICE_HANDLERS",
    "FirefluxSquadChoiceHandler",
]
