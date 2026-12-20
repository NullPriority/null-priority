"""Stage B semantic choice handlers for P2 Bundles ``p2-b2-43`` & ``p2-b2-44`` (``p2-sb-55``).

1. ``BygoneMarvelsCopyTargetsChoiceHandler`` — sequential selection of optional new
   targets for each of the two spell copies created by Bygone Marvels' Descend 8
   cast trigger (CR 603.4, 707.10c).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..rules.p2_common import PERMANENT_TYPES, is_permanent_type_line
from ..semantic_runtime.p2_b2_43_runtime import (
    BYGONE_DESCEND_COPY_DEPS,
    BYGONE_DESCEND_COPY_HANDLER_ID,
    BYGONE_DESCEND_COPY_OP,
    BYGONE_DESCEND_THRESHOLD,
    BYGONE_NAME,
    BYGONE_ORACLE_ID,
    BygoneMarvelsDescendCopyIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _row_is_permanent_card(row: Any) -> bool:
    raw_types = getattr(row, "types", None)
    if raw_types:
        tokens = {str(t).strip().casefold() for t in raw_types if str(t).strip()}
        if tokens & PERMANENT_TYPES:
            return True
    type_line = getattr(row, "type_line", "") or ""
    if type_line and is_permanent_type_line(type_line):
        return True
    return False


def _legal_graveyard_permanent_refs(query: Any, controller: str) -> tuple[str, ...]:
    rows = query.objects(zones=("graveyard",), owner=controller)
    refs = sorted(r.ref for r in rows if _row_is_permanent_card(r))
    return tuple(refs)


def _build_copy_intent(effect: Mapping[str, Any], copy_targets: tuple[str, ...]) -> BygoneMarvelsDescendCopyIntent:
    orig_targets = tuple(str(t) for t in (effect.get("original_targets") or ()))
    return BygoneMarvelsDescendCopyIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_stack_ref=str(effect.get("source_stack_ref") or ""),
        original_targets=orig_targets,
        copy_targets=copy_targets,
        original_oracle_id=str(effect.get("original_oracle_id") or BYGONE_ORACLE_ID),
        original_card_name=str(effect.get("original_card_name") or BYGONE_NAME),
        reason=BYGONE_NAME,
    )


@dataclass(frozen=True, slots=True)
class BygoneMarvelsCopyTargetsChoiceHandler:
    requires_round_responder: bool = False
    operation: str = BYGONE_DESCEND_COPY_OP
    handler_id: str = BYGONE_DESCEND_COPY_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("207.2c", "603.4", "608.2b", "608.2n", "707.10", "707.10c")
    capability_dependencies: tuple[str, ...] = BYGONE_DESCEND_COPY_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_43_version",
        "controller",
        "stack_ref",
        "source_stack_ref",
        "original_targets",
        "original_oracle_id",
        "original_card_name",
        "copy_index",
        "chosen_copy_targets",
        "_candidate_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("BygoneMarvelsDescendCopyIntent",)
    replay_fixture: str = "bygone-marvels-descend-copy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_55",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller chooses Bygone Marvels copy targets")

        legal_refs = _legal_graveyard_permanent_refs(context.query, controller)
        base_effect = {
            **dict(effect),
            "controller": controller,
            "stack_ref": str(effect["stack_ref"]),
            "source_stack_ref": str(effect.get("source_stack_ref") or ""),
            "original_targets": tuple(str(t) for t in (effect.get("original_targets") or ())),
            "original_oracle_id": str(effect.get("original_oracle_id") or BYGONE_ORACLE_ID),
            "original_card_name": str(effect.get("original_card_name") or BYGONE_NAME),
        }

        # CR 603.4: intervening "if" clause checked again on resolution.
        if len(legal_refs) < BYGONE_DESCEND_THRESHOLD:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(base_effect),
                auto_continue=AutoContinue(reason="Descend 8 not met on resolution; no copies created."),
                preparation_intents=(_build_copy_intent(base_effect, ()),),
            )

        copy_index = int(effect.get("copy_index", 1))
        chosen = tuple(str(t) for t in (effect.get("chosen_copy_targets") or ()))
        if copy_index > 2:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(base_effect),
                auto_continue=AutoContinue(reason="Both Bygone Marvels copy targets selected."),
                preparation_intents=(_build_copy_intent(base_effect, chosen),),
            )

        cont = FrozenMap({
            "op": self.operation,
            "p2_b2_43_version": 1,
            "controller": controller,
            "stack_ref": base_effect["stack_ref"],
            "source_stack_ref": base_effect["source_stack_ref"],
            "original_targets": base_effect["original_targets"],
            "original_oracle_id": base_effect["original_oracle_id"],
            "original_card_name": base_effect["original_card_name"],
            "copy_index": copy_index,
            "chosen_copy_targets": chosen,
            "_candidate_refs": legal_refs,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{BYGONE_NAME}: Choose a new target permanent card in your graveyard for copy {copy_index} (optional; skip to keep original target).",
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("graveyard",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="public",
                    owner_relation="you",
                ),
            ),
            continuation_effect=cont,
        )

    def complete(
        self,
        continuation_effect: Mapping[str, Any],
        selected_value: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect["controller"])
        if context.actor != controller:
            raise SemanticChoiceError("Only the trigger controller may complete Bygone Marvels copy targets")

        legal = set(str(r) for r in (continuation_effect.get("_candidate_refs") or ()))
        orig_targets = tuple(str(t) for t in (continuation_effect.get("original_targets") or ()))
        fallback = orig_targets[0] if orig_targets else ""

        chosen_list = list(str(t) for t in (continuation_effect.get("chosen_copy_targets") or ()))
        picked = ""
        if isinstance(selected_value, (list, tuple)) and selected_value:
            candidate = str(selected_value[0])
            if candidate not in legal:
                raise SemanticChoiceError(f"Illegal Bygone Marvels copy target: {candidate!r}")
            picked = candidate
        elif isinstance(selected_value, str) and selected_value:
            if selected_value not in legal:
                raise SemanticChoiceError(f"Illegal Bygone Marvels copy target: {selected_value!r}")
            picked = selected_value
        chosen_list.append(picked or fallback)

        copy_index = int(continuation_effect.get("copy_index", 1))
        if copy_index < 2:
            next_effect = {
                **dict(continuation_effect),
                "copy_index": copy_index + 1,
                "chosen_copy_targets": tuple(chosen_list),
            }
            return SemanticChoiceCompletion(
                intents=(),
                next_effect=FrozenMap(next_effect),
            )

        intent = _build_copy_intent(continuation_effect, tuple(chosen_list))
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_43_CHOICE_HANDLERS = (
    BygoneMarvelsCopyTargetsChoiceHandler(),
)

__all__ = [
    "BygoneMarvelsCopyTargetsChoiceHandler",
    "P2_B2_43_CHOICE_HANDLERS",
]
