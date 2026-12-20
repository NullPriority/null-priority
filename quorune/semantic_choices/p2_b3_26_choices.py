"""Stage B semantic choice handlers for P2 Bundle ``p2-b3-26`` (``p2-sb-86``).

Provides ``CruelRevivalZombieChoiceHandler`` for selecting up to one Zombie card
from the controller's graveyard when resolving Cruel Revival without a
pre-bound second target.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_damage_removal_07_runtime import (
    CRUEL_REVIVAL_DEPS,
    CRUEL_REVIVAL_NAME,
    CRUEL_REVIVAL_OP,
    CruelRevivalIntent,
    _extract_target_ref,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _legal_zombie_refs(context: Any, controller: str) -> tuple[str, ...]:
    refs: list[str] = []
    for obj in context.query.objects(zones=("graveyard",)):
        if getattr(obj, "owner", None) != controller:
            continue
        subtypes = getattr(obj, "subtypes", None)
        if subtypes is not None and any(str(s).casefold() == "zombie" for s in subtypes):
            refs.append(str(obj.ref))
            continue
        tl = str(getattr(obj, "type_line", "") or "")
        if "zombie" in tl.casefold():
            refs.append(str(obj.ref))
    return tuple(sorted(set(refs)))


@dataclass(frozen=True, slots=True)
class CruelRevivalZombieChoiceHandler:
    """Optional selection of up to one Zombie card from controller's graveyard."""

    operation: str = CRUEL_REVIVAL_OP
    handler_id: str = "p2-b3-26-cruel-revival-zombie-choice"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("404.1", "608.2b", "701.7", "701.15")
    capability_dependencies: tuple[str, ...] = CRUEL_REVIVAL_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_26_version",
        "controller",
        "stack_ref",
        "target_creature_ref",
        "target_zombie_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("CruelRevivalIntent",)
    replay_fixture: str = "cruel-revival-destroy-return-zombie"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_86",)

    def describe(self, effect: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "operation": self.operation,
            "schema_version": self.schema_version,
            "capability_dependencies": list(self.capability_dependencies),
        }

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(context.stack_controller)
        stack_ref = str(context.stack_ref or "")
        creature_ref = str(effect.get("target_creature_ref") or "").strip() or None
        zombie_ref = str(effect.get("target_zombie_ref") or "").strip() or None

        if zombie_ref is not None:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": self.operation,
                    "p2_b3_26_version": 1,
                    "controller": controller,
                    "stack_ref": stack_ref,
                    "target_creature_ref": creature_ref or "",
                    "target_zombie_ref": zombie_ref,
                }),
                preparation_intents=(
                    CruelRevivalIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        target_creature_ref=creature_ref,
                        target_zombie_ref=zombie_ref,
                        reason=CRUEL_REVIVAL_NAME,
                    ),
                ),
                auto_continue=AutoContinue(reason="Zombie target already selected"),
            )

        legal_zombies = _legal_zombie_refs(context, controller)
        if not legal_zombies:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": self.operation,
                    "p2_b3_26_version": 1,
                    "controller": controller,
                    "stack_ref": stack_ref,
                    "target_creature_ref": creature_ref or "",
                    "target_zombie_ref": "",
                }),
                preparation_intents=(
                    CruelRevivalIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        target_creature_ref=creature_ref,
                        target_zombie_ref=None,
                        reason=CRUEL_REVIVAL_NAME,
                    ),
                ),
                auto_continue=AutoContinue(reason="No Zombie cards in controller's graveyard"),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose up to one Zombie card in your graveyard to return to your hand.",
                choice=ObjectChoice(
                    field_name="objects",
                    legal_refs=legal_zombies,
                    zones=("graveyard",),
                    minimum=0,
                    maximum=1,
                    visibility="public",
                    owner_relation="actor",
                    controller_relation="any",
                ),
                public_context=FrozenMap({
                    "stack": stack_ref,
                    "operation": self.operation,
                }),
            ),
            continuation_effect=FrozenMap({
                "op": self.operation,
                "p2_b3_26_version": 1,
                "controller": controller,
                "stack_ref": stack_ref,
                "target_creature_ref": creature_ref or "",
            }),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(context.stack_controller)
        stack_ref = str(context.stack_ref or "")
        creature_ref = str(effect.get("target_creature_ref") or "").strip() or None

        if isinstance(response, Mapping):
            selected_raw = response.get("objects") or response.get("selected_refs") or ()
        else:
            selected_raw = getattr(response, "selected_refs", ()) or ()
        if isinstance(selected_raw, (str, bytes)):
            selected_tuple = (str(selected_raw),)
        else:
            selected_tuple = tuple(_extract_target_ref(x) for x in (selected_raw or ()))
        if len(selected_tuple) > 1:
            raise SemanticChoiceError(f"{CRUEL_REVIVAL_NAME} allows at most one Zombie card")
        zombie_ref = selected_tuple[0] if selected_tuple else None
        if zombie_ref:
            legal = _legal_zombie_refs(context, controller)
            if zombie_ref not in legal:
                raise SemanticChoiceError(
                    f"{CRUEL_REVIVAL_NAME}: {zombie_ref!r} is not a legal Zombie card in {controller}'s graveyard"
                )
        return SemanticChoiceCompletion(
            intents=(
                CruelRevivalIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    target_creature_ref=creature_ref,
                    target_zombie_ref=zombie_ref or None,
                    reason=CRUEL_REVIVAL_NAME,
                ),
            ),
        )


P2_B3_26_CHOICE_HANDLERS: tuple[Any, ...] = (
    CruelRevivalZombieChoiceHandler(),
)

__all__ = [
    "CruelRevivalZombieChoiceHandler",
    "P2_B3_26_CHOICE_HANDLERS",
]
