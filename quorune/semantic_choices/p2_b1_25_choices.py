"""Stage B semantic choice handler for Perception Bobblehead (``p2-b1-25``)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..discover_model import discover_options_fingerprint
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RevealLibraryCardsIntent
from ..semantic_runtime.p2_b1_25_runtime import (
    PERCEPTION_BOBBLEHEAD_HANDLER_ID,
    PERCEPTION_BOBBLEHEAD_MAX_MV,
    PERCEPTION_BOBBLEHEAD_OP,
    PERCEPTION_BOBBLEHEAD_RUNTIME_DEPS,
    PerceptionBobbleheadCastAndBottomIntent,
    PerceptionBobbleheadFinishIntent,
)
from .bounded_hand_cast import _submitted_cast
from .model import (
    AutoContinue,
    CastOrDeclineChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _looked_tuples(raw: Any) -> tuple[tuple[str, str, str], ...]:
    if not isinstance(raw, (list, tuple)):
        raise SemanticChoiceError("Perception Bobblehead looked entries are malformed")
    result: list[tuple[str, str, str]] = []
    for entry in raw:
        if not isinstance(entry, (list, tuple)) or len(entry) != 3:
            raise SemanticChoiceError("Perception Bobblehead looked entry must have 3 identities")
        oid, ref, logical_id = entry
        if any(type(v) is not str or not v for v in (oid, ref, logical_id)):
            raise SemanticChoiceError("Perception Bobblehead looked entry identities must be nonempty strings")
        result.append((oid, ref, logical_id))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class PerceptionBobbleheadChoiceHandler:
    operation: str = PERCEPTION_BOBBLEHEAD_OP
    handler_id: str = PERCEPTION_BOBBLEHEAD_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("118.9", "202.3e", "602.2", "608.2g", "608.2h", "701.20")
    capability_dependencies: tuple[str, ...] = PERCEPTION_BOBBLEHEAD_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_25_version",
        "player",
        "max_mana_value",
        "_looked_x",
        "_looked",
        "_choice_actor",
        "_stack_ref",
        "_options_fingerprint",
    )
    private_data: tuple[str, ...] = (
        "looked library cards",
        "eligible free-cast options from looked library cards",
    )
    projected_fields: tuple[str, ...] = (
        "prompt",
        "looked_cards",
        "cast_options",
        "legal_actions.choice_schema.legal_values",
        "legal_actions.choice_schema.cast_options",
        "legal_actions.choice_schema.cast_options_when",
    )
    mutation_path: tuple[str, ...] = (
        "RevealLibraryCardsIntent",
        "PerceptionBobbleheadCastAndBottomIntent",
        "PerceptionBobbleheadFinishIntent",
    )
    replay_fixture: str = "perception-bobblehead"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_15",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        max_mv = effect.get("max_mana_value", PERCEPTION_BOBBLEHEAD_MAX_MV)
        if (
            effect.get("op") != self.operation
            or effect.get("p2_b1_25_version") != 1
            or type(player) is not str
            or player != context.actor
            or player != context.stack_controller
            or player not in context.query.active_seats
            or type(max_mv) is not int
            or max_mv < 0
            or "_looked" not in effect
        ):
            raise SemanticChoiceError("Perception Bobblehead effect is malformed")

        looked = _looked_tuples(effect["_looked"])
        if not looked:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No cards to look at from Perception Bobblehead."),
            )

        top_refs = tuple(ref for _oid, ref, _logical in looked)
        private_reveal = (
            RevealLibraryCardsIntent(
                actor=context.stack_controller,
                player=player,
                viewer=player,
                refs_top_first=top_refs,
                reason=context.stack_label,
                public=False,
            ),
        )
        options = tuple(context.query.authorized_cast_options())
        if not options:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    *private_reveal,
                    PerceptionBobbleheadFinishIntent(
                        actor=player,
                        stack_ref=context.stack_ref,
                        looked_entries=looked,
                        reason=context.stack_label,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"No spell with mana value {max_mv} or less among the looked-at cards; putting them on the bottom in a random order.",
                ),
            )

        looked_rows = []
        for _oid, ref, _logical in looked:
            row = context.query.object(ref, zones=("library",))
            looked_rows.append({
                "id": ref,
                "name": row.printed_name if row is not None else ref,
            })

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"You may cast a spell with mana value {max_mv} or less from among "
                    f"the looked-at cards without paying its mana cost. The rest go to "
                    f"the bottom of your library in a random order."
                ),
                choice=CastOrDeclineChoice(options, allow_decline=True),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "max_mana_value": max_mv,
                    "looked_cards": looked_rows,
                    "cast_options": list(options),
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_choice_actor": player,
                "_stack_ref": context.stack_ref,
                "_options_fingerprint": discover_options_fingerprint(options),
            }),
            preparation_intents=private_reveal,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        max_mv = effect.get("max_mana_value", PERCEPTION_BOBBLEHEAD_MAX_MV)
        fingerprint = effect.get("_options_fingerprint")
        if (
            effect.get("op") != self.operation
            or effect.get("p2_b1_25_version") != 1
            or type(player) is not str
            or player != effect.get("_choice_actor")
            or player != continuation.semantic_frame.controller
            or player not in query.active_seats
            or effect.get("_stack_ref") != continuation.stack_ref
            or type(max_mv) is not int
            or max_mv < 0
            or type(fingerprint) is not str
            or not fingerprint
            or "_looked" not in effect
        ):
            raise SemanticChoiceError("Perception Bobblehead continuation is invalid")

        looked = _looked_tuples(effect["_looked"])
        options = tuple(query.authorized_cast_options())
        if discover_options_fingerprint(options) != fingerprint:
            raise SemanticChoiceError("Perception Bobblehead cast options changed")

        try:
            submitted = _submitted_cast(response)
        except SemanticChoiceError as exc:
            raise SemanticChoiceError("Choose one eligible spell to cast or decline") from exc

        reason = str(
            continuation.semantic_frame.label
            if hasattr(continuation.semantic_frame, "label")
            else "Perception Bobblehead"
        )
        if submitted is None:
            return SemanticChoiceCompletion(
                intents=(
                    PerceptionBobbleheadFinishIntent(
                        actor=player,
                        stack_ref=continuation.stack_ref,
                        looked_entries=looked,
                        reason=reason,
                    ),
                ),
            )

        return SemanticChoiceCompletion(
            intents=(
                PerceptionBobbleheadCastAndBottomIntent(
                    actor=player,
                    stack_ref=continuation.stack_ref,
                    looked_entries=looked,
                    max_mana_value=max_mv,
                    options_fingerprint=fingerprint,
                    response=submitted,
                    reason=reason,
                ),
            ),
        )


__all__ = ["PerceptionBobbleheadChoiceHandler"]
