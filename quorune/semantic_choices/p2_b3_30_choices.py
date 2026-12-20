"""Stage B semantic choice handlers for P2 Bundle ``p2-b3-30`` (``p2-sb-90``).

1. ``MuzzioLookXChoiceHandler`` — private actor choice for Muzzio, Visionary Architect:
   - Controller privately looks at the top X cards of their library (where X is the
     greatest mana value among artifacts they control on resolution).
   - May choose 0 or 1 artifact card from among them to put onto the battlefield.
   - Chooses the exact ordering of the remaining looked-at cards to put on the
     bottom of their library (index 0 = very bottom).
   - Auto-continues when X == 0 or the library is empty.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_30_runtime import (
    MUZZIO_DEPS,
    MUZZIO_HANDLER_ID,
    MUZZIO_NAME,
    MUZZIO_OP,
    MuzzioLookXIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class MuzzioLookXChoiceHandler:
    requires_round_responder: bool = False
    operation: str = MUZZIO_OP
    handler_id: str = MUZZIO_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("202.3", "602.2", "608.2c", "608.2g")
    capability_dependencies: tuple[str, ...] = MUZZIO_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_30_version",
        "controller",
        "player",
        "stack_ref",
        "x_value",
        "looked_at_refs",
        "artifact_refs",
    )
    private_data: tuple[str, ...] = ("looked_at_refs", "selected_artifact_ref", "bottom_order")
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.candidates")
    mutation_path: tuple[str, ...] = ("MuzzioLookXIntent",)
    replay_fixture: str = "muzzio-look-x-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_90",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError(f"Only {MUZZIO_NAME}'s controller may make this choice")

        x_value = int(effect.get("x_value", 0) or 0)
        looked_at_refs = tuple(str(r) for r in (effect.get("looked_at_refs") or ()))
        artifact_refs = tuple(str(r) for r in (effect.get("artifact_refs") or ()))

        cont = FrozenMap({
            "op": self.operation,
            "p2_b3_30_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": str(effect["stack_ref"]),
            "x_value": x_value,
            "looked_at_refs": looked_at_refs,
            "artifact_refs": artifact_refs,
        })

        if x_value <= 0 or not looked_at_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(
                    reason=f"{MUZZIO_NAME}: X={x_value}, no cards to look at."
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{MUZZIO_NAME}: Look at the top {len(looked_at_refs)} card(s) of your library. "
                    "You may put an artifact card from among them onto the battlefield, "
                    "then put the rest on the bottom of your library in any order."
                ),
                choice=ObjectChoice(
                    field_name="selected_artifact",
                    legal_refs=artifact_refs,
                    zones=("library",),
                    minimum=0,
                    maximum=1 if artifact_refs else 0,
                    optional=True,
                    visibility="actor_private",
                ),
            ),
            continuation_effect=cont,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError(f"Only {MUZZIO_NAME}'s controller may complete this choice")

        x_value = int(effect.get("x_value", 0) or 0)
        looked_at_refs = tuple(str(r) for r in (effect.get("looked_at_refs") or ()))
        artifact_set = {str(r) for r in (effect.get("artifact_refs") or ())}
        looked_set = set(looked_at_refs)

        raw_sel = response.get("selected_artifact")
        if raw_sel is None:
            raw_sel = response.get("selected_artifact_ref")
        selected: str | None = None
        if raw_sel is None or raw_sel == "" or raw_sel == [] or raw_sel == ():
            selected = None
        elif isinstance(raw_sel, (list, tuple)):
            if len(raw_sel) > 1:
                raise SemanticChoiceError(f"{MUZZIO_NAME}: may choose at most 1 artifact card")
            if len(raw_sel) == 1:
                selected = str(raw_sel[0])
        else:
            selected = str(raw_sel)

        if selected is not None:
            if selected not in looked_set:
                raise SemanticChoiceError(
                    f"{MUZZIO_NAME}: chosen card {selected!r} is not among the looked-at cards"
                )
            if selected not in artifact_set:
                raise SemanticChoiceError(
                    f"{MUZZIO_NAME}: chosen card {selected!r} is not an artifact card"
                )

        expected_remaining = looked_set - ({selected} if selected is not None else set())
        raw_bottom = response.get("bottom_order")
        if raw_bottom is None:
            bottom_order = tuple(r for r in looked_at_refs if r in expected_remaining)
        else:
            if not isinstance(raw_bottom, (list, tuple)):
                raise SemanticChoiceError(f"{MUZZIO_NAME}: bottom_order must be a sequence of card refs")
            bottom_order = tuple(str(r) for r in raw_bottom)
            if len(bottom_order) != len(expected_remaining) or set(bottom_order) != expected_remaining:
                raise SemanticChoiceError(
                    f"{MUZZIO_NAME}: bottom_order must be an exact permutation of remaining looked-at cards"
                )

        return SemanticChoiceCompletion(
            intents=(
                MuzzioLookXIntent(
                    actor=controller,
                    stack_ref=str(effect["stack_ref"]),
                    x_value=x_value,
                    looked_at_refs=looked_at_refs,
                    selected_artifact_ref=selected,
                    bottom_order=bottom_order,
                    reason=MUZZIO_NAME,
                ),
            )
        )


P2_B3_30_CHOICE_HANDLERS: tuple[Any, ...] = (MuzzioLookXChoiceHandler(),)
