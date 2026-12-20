"""Stage B semantic choice handlers for P2 Bundle ``p2-b3-31`` (``p2-sb-91``).

1. ``SanwellTapExileChoiceHandler`` — When Sanwell, Avenger Ace becomes tapped,
   exile the top six cards of your library, optionally cast a Vehicle or
   artifact creature spell from among them (``ObjectChoice`` with
   ``visibility="actor_private"``, ``minimum=0``, ``maximum=1``), and put the
   rest on the bottom of your library in a deterministic random order.
   Terisiare's Devastation requires no interactive choice during resolution.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_31_runtime import (
    SANWELL_EXILE_COUNT,
    SANWELL_NAME,
    SANWELL_TAP_EXILE_CAPABILITY,
    SANWELL_TAP_EXILE_HANDLER_ID,
    SANWELL_TAP_EXILE_OP,
    SanwellTapExileIntent,
    is_vehicle_or_artifact_creature_row,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _sanwell_candidates(query: Any, actor: str, exile_count: int) -> tuple[str, ...]:
    """Return eligible Vehicle or artifact creature refs from the top ``exile_count`` cards."""
    rows = list(query.objects(zones=("library",), owner=actor))
    if not rows:
        return ()
    top_rows = rows[-max(0, exile_count):] if exile_count > 0 else []
    candidates = [
        str(row.ref)
        for row in top_rows
        if is_vehicle_or_artifact_creature_row(row)
    ]
    return tuple(sorted(candidates))


@dataclass(frozen=True, slots=True)
class SanwellTapExileChoiceHandler:
    operation: str = SANWELL_TAP_EXILE_OP
    handler_id: str = SANWELL_TAP_EXILE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.exile_top_cast_optional"
    rule_references: tuple[str, ...] = ("406", "601.2", "603.2", "701.20")
    capability_dependencies: tuple[str, ...] = (SANWELL_TAP_EXILE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_31_version",
        "player",
        "_actor",
        "_exile_count",
        "_candidates",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ("_candidates",)
    projected_fields: tuple[str, ...] = ("card_name", "exile_count")
    mutation_path: tuple[str, ...] = ("move_card", "stack_spell")
    replay_fixture: str = "sanwell-avenger-ace"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_91",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_31_version") != 1:
            raise SemanticChoiceError("Sanwell tap exile effect version is invalid")
        actor = effect.get("_actor") or effect.get("player")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Sanwell tap exile requires an actor")
        exile_count = int(effect.get("exile_count", SANWELL_EXILE_COUNT))
        stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or "")

        query = context.query if hasattr(context, "query") else context
        candidates = _sanwell_candidates(query, actor, exile_count)
        continuation = FrozenMap({
            "op": SANWELL_TAP_EXILE_OP,
            "p2_b3_31_version": 1,
            "player": actor,
            "_actor": actor,
            "_exile_count": exile_count,
            "_candidates": candidates,
            "_stack_ref": stack_ref,
        })

        if candidates:
            request = SemanticChoiceRequest(
                actor=actor,
                prompt=f"{SANWELL_NAME}: You may cast a Vehicle or artifact creature spell from among the exiled cards.",
                fields=(
                    ObjectChoice(
                        name="spell",
                        candidates=candidates,
                        minimum=0,
                        maximum=1,
                        visibility="actor_private",
                    ),
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=continuation,
            )

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=continuation,
            preparation_intents=(
                SanwellTapExileIntent(
                    actor=actor,
                    stack_ref=stack_ref,
                    chosen_ref=None,
                    exile_count=exile_count,
                    reason=SANWELL_NAME,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{SANWELL_NAME}: no eligible Vehicle or artifact creature among top {exile_count} cards.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        candidates = effect.get("_candidates")
        exile_count = int(effect.get("_exile_count", SANWELL_EXILE_COUNT))
        stack_ref = str(effect.get("_stack_ref") or "")
        if (
            effect.get("p2_b3_31_version") != 1
            or type(actor) is not str
            or not actor
            or not isinstance(candidates, (list, tuple))
        ):
            raise SemanticChoiceError("Sanwell tap exile continuation is invalid")

        raw_selected = response.get("spell", ())
        if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) > 1:
            raise SemanticChoiceError("Choose at most one Vehicle or artifact creature spell to cast")

        chosen_ref: str | None = None
        if len(raw_selected) == 1:
            sel = raw_selected[0]
            if type(sel) is not str or sel not in candidates:
                raise SemanticChoiceError(f"Object {sel!r} is not an eligible Vehicle or artifact creature")
            chosen_ref = sel

        return SemanticChoiceCompletion(
            intents=(
                SanwellTapExileIntent(
                    actor=actor,
                    stack_ref=stack_ref,
                    chosen_ref=chosen_ref,
                    exile_count=exile_count,
                    reason=SANWELL_NAME,
                ),
            )
        )


P2_B3_31_CHOICE_HANDLERS: tuple[Any, ...] = (SanwellTapExileChoiceHandler(),)
