"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-73`` (``p2-b3-13``).

Handlers registered:
1. ``ElvenFarsightResolveHandler`` — auto-continues and prepends:
   - ``{"op": "scry", "player": controller, "count": scry_count}``
   - ``{"op": "p2_b3_13_elven_farsight_reveal_draw", ...}``
2. ``ElvenFarsightRevealDrawHandler`` — optional top-card reveal decision
   (``reveal`` boolean). If library is empty, auto-continues.
   If controller declines, no card is revealed and no card is drawn.
   If controller accepts, emits ``ElvenFarsightRevealAndDrawIntent`` which
   reveals the top card to all active players and draws a card iff it is a
   creature card.
3. ``ErestorVotingFinishedHandler`` — auto-continues, emits
   ``ErestorCreateTreasuresIntent`` for matching opponents in APNAP order,
   and prepends:
   - ``{"op": "scry", "player": controller, "count": scry_count}`` (only when ``scry_count > 0``)
   - ``{"op": "p2_b3_13_erestor_draw", ...}``
4. ``ErestorDrawCardHandler`` — auto-continues and emits ``ErestorDrawCardIntent``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_13_runtime import (
    ELVEN_FARSIGHT_NAME,
    ELVEN_FARSIGHT_RESOLVE_HANDLER_ID,
    ELVEN_FARSIGHT_RESOLVE_OP,
    ELVEN_FARSIGHT_REVEAL_HANDLER_ID,
    ELVEN_FARSIGHT_REVEAL_OP,
    ERESTOR_DRAW_HANDLER_ID,
    ERESTOR_DRAW_OP,
    ERESTOR_HANDLER_ID,
    ERESTOR_NAME,
    ERESTOR_OP,
    ElvenFarsightRevealAndDrawIntent,
    ErestorCreateTreasuresIntent,
    ErestorDrawCardIntent,
)
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_boolean_answer(response: Mapping[str, Any], field_name: str) -> bool:
    if not isinstance(response, Mapping):
        raise SemanticChoiceError(f"Expected mapping response for {field_name!r}")
    allowed = {field_name, "action_id", "action", "choice_schema"}
    extra = set(response.keys()) - allowed
    if extra:
        raise SemanticChoiceError(f"Unexpected response fields: {sorted(extra)}")
    value = response.get(field_name)
    if type(value) is not bool:
        raise SemanticChoiceError(f"Field {field_name!r} must be a boolean, got {value!r}")
    return value


class ElvenFarsightResolveHandler:
    """Schedule Scry 3 followed by the optional top-card reveal & creature draw."""

    operation: str = ELVEN_FARSIGHT_RESOLVE_OP
    handler_id: str = ELVEN_FARSIGHT_RESOLVE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("cr-701-18", "cr-701-16", "cr-121-1")
    capability_dependencies: tuple[str, ...] = ()
    family: str = "library"
    required_fields: tuple[str, ...] = (
        "p2_b3_13_version",
        "player",
        "scry_count",
        "_bound_controller",
        "_stack_ref",
    )
    continuation_fields: tuple[str, ...] = ()
    actor_role: str = "controller"
    request_mode: str = "none"
    projected_fields: tuple[str, ...] = ()
    private_data: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "semantic-choice-p2-b3-13-elven-farsight-resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_73",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        if effect.get("op") != self.operation or effect.get("p2_b3_13_version") != 1:
            raise SemanticChoiceError("Invalid Elven Farsight resolve effect")
        controller = effect.get("_bound_controller")
        scry_count = effect.get("scry_count", 3)
        if type(controller) is not str or controller != context.actor:
            raise SemanticChoiceError("Elven Farsight controller mismatch")
        if type(scry_count) is not int or scry_count < 0:
            raise SemanticChoiceError("Elven Farsight scry_count must be a nonnegative integer")

        followup: list[FrozenMap] = []
        if scry_count > 0:
            followup.append(
                FrozenMap(
                    {
                        "op": "scry",
                        "player": controller,
                        "count": scry_count,
                    }
                )
            )
        followup.append(
            FrozenMap(
                {
                    "op": ELVEN_FARSIGHT_REVEAL_OP,
                    "p2_b3_13_version": 1,
                    "player": controller,
                    "_bound_controller": controller,
                    "_stack_ref": context.stack_ref,
                }
            )
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue(
                reason=f"{ELVEN_FARSIGHT_NAME}: schedule scry {scry_count} then optional top-card reveal.",
                prepend_effects=tuple(followup),
            ),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("ElvenFarsightResolveHandler never waits for a choice response")


class ElvenFarsightRevealDrawHandler:
    """Ask controller whether to reveal the top card of their library after Scry 3."""

    operation: str = ELVEN_FARSIGHT_REVEAL_OP
    handler_id: str = ELVEN_FARSIGHT_REVEAL_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("cr-701-16", "cr-121-1")
    capability_dependencies: tuple[str, ...] = ()
    family: str = "library"
    required_fields: tuple[str, ...] = (
        "p2_b3_13_version",
        "player",
        "_bound_controller",
        "_stack_ref",
    )
    continuation_fields: tuple[str, ...] = (
        "p2_b3_13_version",
        "player",
        "_bound_controller",
        "_stack_ref",
        "_top_ref",
        "_top_logical_id",
    )
    actor_role: str = "controller"
    request_mode: str = "optional_boolean"
    projected_fields: tuple[str, ...] = ("prompt",)
    private_data: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("ElvenFarsightRevealAndDrawIntent",)
    replay_fixture: str = "semantic-choice-p2-b3-13-elven-farsight-reveal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_73",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        if effect.get("op") != self.operation or effect.get("p2_b3_13_version") != 1:
            raise SemanticChoiceError("Invalid Elven Farsight reveal effect")
        controller = effect.get("_bound_controller")
        if type(controller) is not str or controller != context.actor:
            raise SemanticChoiceError("Elven Farsight reveal controller mismatch")
        if controller not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="Controller is no longer active."),
            )

        top_refs = context.query.library_refs(controller, top_first=True)[:1]
        if not top_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason=f"{ELVEN_FARSIGHT_NAME}: library is empty, nothing to reveal."
                ),
            )
        top_ref = top_refs[0]
        top_row = context.query.object(top_ref, zones=("library",))
        if top_row is None:
            raise SemanticChoiceError("Elven Farsight top library card is unavailable")

        continuation = FrozenMap(
            {
                "op": self.operation,
                "p2_b3_13_version": 1,
                "player": controller,
                "_bound_controller": controller,
                "_stack_ref": context.stack_ref,
                "_top_ref": top_ref,
                "_top_logical_id": top_row.logical_object_id,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{ELVEN_FARSIGHT_NAME}: Reveal the top card of your library? (If it's a creature card, draw a card.)",
                choice=ScalarChoice(
                    field_name="reveal",
                    legal_values=(False, True),
                    value_type="boolean",
                ),
                public_context=FrozenMap({"operation": self.operation}),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        if continuation.effect.get("op") != self.operation:
            raise SemanticChoiceError("Elven Farsight reveal continuation op mismatch")
        actor = continuation.effect.get("_bound_controller")
        stack_ref = continuation.effect.get("_stack_ref")
        if type(actor) is not str or actor not in query.active_seats:
            raise SemanticChoiceError("Elven Farsight reveal actor is no longer active")
        if type(stack_ref) is not str or stack_ref != continuation.stack_ref:
            raise SemanticChoiceError("Elven Farsight reveal stack ref mismatch")

        reveal = _extract_boolean_answer(response, "reveal")
        return SemanticChoiceCompletion(
            intents=(
                ElvenFarsightRevealAndDrawIntent(
                    actor=actor,
                    stack_ref=stack_ref,
                    reveal=reveal,
                    expected_top_ref=continuation.effect.get("_top_ref"),
                    expected_top_logical_id=continuation.effect.get("_top_logical_id"),
                    reason=ELVEN_FARSIGHT_NAME,
                ),
            )
        )


class ErestorVotingFinishedHandler:
    """Resolve Erestor of the Council's triggered ability: Treasures, Scry X, Draw 1."""

    operation: str = ERESTOR_OP
    handler_id: str = ERESTOR_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("cr-603-2", "cr-701-13", "cr-701-18", "cr-111-10a", "cr-121-1")
    capability_dependencies: tuple[str, ...] = ()
    family: str = "trigger"
    required_fields: tuple[str, ...] = (
        "p2_b3_13_version",
        "player",
        "_bound_controller",
        "_stack_ref",
        "_matching_opponents",
        "_scry_count",
    )
    continuation_fields: tuple[str, ...] = ()
    actor_role: str = "controller"
    request_mode: str = "none"
    projected_fields: tuple[str, ...] = ()
    private_data: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("ErestorCreateTreasuresIntent",)
    replay_fixture: str = "semantic-choice-p2-b3-13-erestor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_73",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        if effect.get("op") != self.operation or effect.get("p2_b3_13_version") != 1:
            raise SemanticChoiceError("Invalid Erestor voting finished effect")
        controller = effect.get("_bound_controller")
        matching = tuple(effect.get("_matching_opponents", ()))
        scry_count = effect.get("_scry_count", 0)
        if type(controller) is not str or controller != context.actor:
            raise SemanticChoiceError("Erestor controller mismatch")
        if type(scry_count) is not int or scry_count < 0:
            raise SemanticChoiceError("Erestor scry_count must be a nonnegative integer")

        followup: list[FrozenMap] = []
        if scry_count > 0:
            followup.append(
                FrozenMap(
                    {
                        "op": "scry",
                        "player": controller,
                        "count": scry_count,
                    }
                )
            )
        followup.append(
            FrozenMap(
                {
                    "op": ERESTOR_DRAW_OP,
                    "p2_b3_13_version": 1,
                    "player": controller,
                    "_bound_controller": controller,
                    "_stack_ref": context.stack_ref,
                }
            )
        )

        intents = (
            (
                ErestorCreateTreasuresIntent(
                    actor=controller,
                    stack_ref=context.stack_ref,
                    matching_opponents=matching,
                    scry_count=scry_count,
                    reason=ERESTOR_NAME,
                ),
            )
            if matching
            else ()
        )

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue(
                reason=f"{ERESTOR_NAME}: create {len(matching)} Treasure(s), scry {scry_count}, draw 1.",
                prepend_effects=tuple(followup),
            ),
            preparation_intents=intents,
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("ErestorVotingFinishedHandler never waits for a choice response")


class ErestorDrawCardHandler:
    """Draw a card at the end of Erestor of the Council's trigger."""

    operation: str = ERESTOR_DRAW_OP
    handler_id: str = ERESTOR_DRAW_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("cr-121-1",)
    capability_dependencies: tuple[str, ...] = ()
    family: str = "library"
    required_fields: tuple[str, ...] = (
        "p2_b3_13_version",
        "player",
        "_bound_controller",
        "_stack_ref",
    )
    continuation_fields: tuple[str, ...] = ()
    actor_role: str = "controller"
    request_mode: str = "none"
    projected_fields: tuple[str, ...] = ()
    private_data: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("ErestorDrawCardIntent",)
    replay_fixture: str = "semantic-choice-p2-b3-13-erestor-draw"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_73",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        if effect.get("op") != self.operation or effect.get("p2_b3_13_version") != 1:
            raise SemanticChoiceError("Invalid Erestor draw effect")
        controller = effect.get("_bound_controller")
        if type(controller) is not str or controller != context.actor:
            raise SemanticChoiceError("Erestor draw controller mismatch")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue(reason=f"{ERESTOR_NAME}: draw a card."),
            preparation_intents=(
                ErestorDrawCardIntent(
                    actor=controller,
                    stack_ref=context.stack_ref,
                    reason=ERESTOR_NAME,
                ),
            ),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("ErestorDrawCardHandler never waits for a choice response")


P2_B3_13_CHOICE_HANDLERS = (
    ElvenFarsightResolveHandler(),
    ElvenFarsightRevealDrawHandler(),
    ErestorVotingFinishedHandler(),
    ErestorDrawCardHandler(),
)

__all__ = [
    "ElvenFarsightResolveHandler",
    "ElvenFarsightRevealDrawHandler",
    "ErestorDrawCardHandler",
    "ErestorVotingFinishedHandler",
    "P2_B3_13_CHOICE_HANDLERS",
]
