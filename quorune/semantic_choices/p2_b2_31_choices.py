"""Stage B semantic choice handler for Etchings of the Chosen (``p2-b2-31``)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..creature_subtypes import canonical_creature_subtype
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_31_runtime import (
    ETCHINGS_CHOICE_HANDLER_ID,
    ETCHINGS_NAME,
    ETCHINGS_OP,
    ETCHINGS_RUNTIME_DEPS,
    EtchingsSacrificeAndGrantIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_chosen_type_creatures(
    query: Any,
    actor: str,
    chosen_subtype: str,
) -> FrozenMap:
    target_subtype = chosen_subtype.casefold()
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or row.controller != actor:
            continue
        types = {str(t).casefold() for t in row.types}
        subtypes = {str(s).casefold() for s in row.subtypes}
        if "creature" in types and target_subtype in subtypes:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class EtchingsSacrificeChoiceHandler:
    operation: str = ETCHINGS_OP
    handler_id: str = ETCHINGS_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("602.2", "608.2b", "611.2", "613.1f", "701.17a", "702.12a")
    capability_dependencies: tuple[str, ...] = ETCHINGS_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_31_version",
        "actor",
        "target",
        "keyword",
        "_source_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_chosen_creature_type",
        "_target_ref",
        "_target_logical_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "ZoneTransitionOwner.move_card(SACRIFICE)",
        "target.temporary_keywords.append(Indestructible)",
    )
    replay_fixture: str = "etchings-of-the-chosen"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_46",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = effect.get("actor") or context.actor
        if type(actor) is not str or actor != context.actor or actor not in context.query.active_seats:
            raise SemanticChoiceError("Etchings of the Chosen effect actor is malformed")

        raw_chosen = effect.get("_chosen_creature_type")
        chosen_subtype = canonical_creature_subtype(raw_chosen) if isinstance(raw_chosen, str) else None
        if chosen_subtype is None:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "_candidates": FrozenMap({})}),
                auto_continue=AutoContinue(
                    reason="No creature type was chosen for Etchings of the Chosen.",
                ),
            )

        candidates = _eligible_chosen_type_creatures(context.query, actor, chosen_subtype)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_chosen_creature_type": chosen_subtype,
                        "_candidates": candidates,
                    }
                ),
                auto_continue=AutoContinue(
                    reason=f"No {chosen_subtype} creature you control to sacrifice.",
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Sacrifice a {chosen_subtype} creature you control.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"chosen_creature_type": chosen_subtype}),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_chosen_creature_type": chosen_subtype,
                    "_candidates": candidates,
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("actor")
        if type(actor) is not str or actor not in query.active_seats:
            raise SemanticChoiceError("Etchings of the Chosen continuation actor is invalid")

        raw_chosen = effect.get("_chosen_creature_type")
        chosen_subtype = canonical_creature_subtype(raw_chosen) if isinstance(raw_chosen, str) else None
        candidates = effect.get("_candidates")
        if chosen_subtype is None or not isinstance(candidates, Mapping) or not candidates:
            intent = EtchingsSacrificeAndGrantIntent(
                actor=actor,
                stack_ref=continuation.stack_ref,
                source_ref=str(effect.get("_source_ref") or ETCHINGS_NAME),
                source_object_id=str(effect.get("_source_object_id") or ""),
                source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
                chosen_creature_type=chosen_subtype or "",
                sacrifice_ref="",
                sacrifice_logical_object_id="",
                target_ref=str(effect.get("_target_ref") or ""),
                target_logical_object_id=str(effect.get("_target_logical_object_id") or ""),
                keyword=str(effect.get("keyword") or "Indestructible"),
                reason=ETCHINGS_NAME,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError(f"Choose exactly one {chosen_subtype} creature to sacrifice")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(
                f"Card {ref!r} is not a legal {chosen_subtype} creature sacrifice choice"
            )
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.controller != actor
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
            or chosen_subtype.casefold() not in {str(s).casefold() for s in row.subtypes}
        ):
            return SemanticChoiceCompletion()

        intent = EtchingsSacrificeAndGrantIntent(
            actor=actor,
            stack_ref=continuation.stack_ref,
            source_ref=str(effect.get("_source_ref") or ETCHINGS_NAME),
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            chosen_creature_type=chosen_subtype,
            sacrifice_ref=ref,
            sacrifice_logical_object_id=expected_logical,
            target_ref=str(effect.get("_target_ref") or ""),
            target_logical_object_id=str(effect.get("_target_logical_object_id") or ""),
            keyword=str(effect.get("keyword") or "Indestructible"),
            reason=ETCHINGS_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_31_CHOICE_HANDLERS = (EtchingsSacrificeChoiceHandler(),)

__all__ = [
    "EtchingsSacrificeChoiceHandler",
    "P2_B2_31_CHOICE_HANDLERS",
]
