"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-142`` (``p2-b4-22``).

1. ``RevivalExperimentChoiceHandler`` — For each permanent type in canonical
   order (``artifact``, ``battle``, ``creature``, ``enchantment``, ``land``,
   ``planeswalker``), if the controller has any unchosen card of that type in
   their graveyard, prompts the controller via ``ObjectChoice`` (``minimum=0``,
   ``maximum=1``) to choose up to one card of that type. When no remaining
   types have unchosen candidates, emits ``RevivalExperimentIntent`` to move
   all chosen cards to the battlefield simultaneously, lose 3 life per card
   returned, and exile Revival Experiment.

2. ``RuxaReturnChoiceHandler`` — Prompts the controller via ``ObjectChoice``
   to choose a target creature card with no abilities from their graveyard to
   return to their hand (or confirms a pre-bound target ref from the stack
   item), emitting ``RuxaReturnIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_22_runtime import (
    PERMANENT_TYPE_ORDER,
    REVIVAL_EXPERIMENT_HANDLER_ID,
    REVIVAL_EXPERIMENT_NAME,
    REVIVAL_EXPERIMENT_OP,
    RUXA_NAME,
    RUXA_RETURN_HANDLER_ID,
    RUXA_RETURN_OP,
    RevivalExperimentIntent,
    RuxaReturnIntent,
    graveyard_cards_of_permanent_type,
    graveyard_vanilla_creature_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# ---------------------------------------------------------------------------
# 1. Revival Experiment
# ---------------------------------------------------------------------------

def _revival_state(
    effect: Mapping[str, Any],
) -> tuple[str, str, tuple[str, ...], tuple[str, ...]]:
    actor = effect.get("_actor") or effect.get("player")
    if type(actor) is not str or not actor:
        raise SemanticChoiceError("Revival Experiment requires a valid controller")
    source_ref = effect.get("_source_ref") or effect.get("_stack_ref") or "revival-experiment"
    raw_processed = effect.get("_processed_types", ())
    raw_chosen = effect.get("_chosen_refs", ())
    if not isinstance(raw_processed, (list, tuple)) or not isinstance(raw_chosen, (list, tuple)):
        raise SemanticChoiceError("Revival Experiment continuation state is malformed")
    return (
        actor,
        str(source_ref),
        tuple(str(t) for t in raw_processed),
        tuple(str(r) for r in raw_chosen),
    )


def _has_future_type_candidates(
    query: Any,
    actor: str,
    processed: set[str],
    chosen: tuple[str, ...],
) -> bool:
    for ptype in PERMANENT_TYPE_ORDER:
        if ptype in processed:
            continue
        if graveyard_cards_of_permanent_type(query, actor, ptype, exclude_refs=chosen):
            return True
    return False


def _extract_selected_refs(response: Mapping[str, Any], field_name: str) -> tuple[str, ...]:
    raw = response.get(field_name)
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(r) for r in raw if isinstance(r, str) and r)
    raise SemanticChoiceError(f"Invalid selection payload for {field_name}")


@dataclass(frozen=True, slots=True)
class RevivalExperimentChoiceHandler:
    operation: str = REVIVAL_EXPERIMENT_OP
    handler_id: str = REVIVAL_EXPERIMENT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("110.4a", "119.3", "608.2", "701.10")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_22_version",
        "player",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_processed_types",
        "_chosen_refs",
        "_current_type",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "current_type",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("RevivalExperimentIntent",)
    replay_fixture: str = "revival-experiment"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_22_version") != 1:
            raise SemanticChoiceError("Revival Experiment requires p2_b4_22_version == 1")
        actor, source_ref, processed, chosen = _revival_state(effect)
        processed_set = set(processed)
        new_processed = list(processed)

        for ptype in PERMANENT_TYPE_ORDER:
            if ptype in processed_set:
                continue
            candidates = graveyard_cards_of_permanent_type(
                context.query,
                actor,
                ptype,
                exclude_refs=chosen,
            )
            if not candidates:
                new_processed.append(ptype)
                processed_set.add(ptype)
                continue
            cont = dict(effect)
            cont["_actor"] = actor
            cont["_source_ref"] = source_ref
            cont["_processed_types"] = tuple(new_processed)
            cont["_chosen_refs"] = chosen
            cont["_current_type"] = ptype
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{REVIVAL_EXPERIMENT_NAME}: Choose up to one {ptype} card in "
                        f"your graveyard to return to the battlefield."
                    ),
                    choice=ObjectChoice(
                        field_name="card_refs",
                        legal_refs=candidates,
                        zones=("graveyard",),
                        minimum=0,
                        maximum=1,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": REVIVAL_EXPERIMENT_NAME,
                            "current_type": ptype,
                            "source_ref": source_ref,
                            "chosen_count": len(chosen),
                        }
                    ),
                ),
                continuation_effect=FrozenMap(cont),
            )

        # Even if no cards are in the graveyard (or all types processed),
        # execute the intent so Revival Experiment still exiles itself.
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                reason=f"{REVIVAL_EXPERIMENT_NAME}: no matching permanent cards remaining; executing exile.",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor, source_ref, processed, chosen = _revival_state(effect)
        current_type = effect.get("_current_type")
        if type(current_type) is not str or current_type not in PERMANENT_TYPE_ORDER:
            raise SemanticChoiceError("Revival Experiment continuation missing valid _current_type")

        legal = graveyard_cards_of_permanent_type(
            query,
            actor,
            current_type,
            exclude_refs=chosen,
        )
        selected = _extract_selected_refs(response, "card_refs")
        if len(selected) > 1:
            raise SemanticChoiceError(
                f"{REVIVAL_EXPERIMENT_NAME}: choose at most one {current_type} card"
            )
        if selected and selected[0] not in legal:
            raise SemanticChoiceError(
                f"{REVIVAL_EXPERIMENT_NAME}: selected ref {selected[0]} is not a legal {current_type} card"
            )

        updated_chosen = chosen + selected
        updated_processed = processed + (current_type,)
        if _has_future_type_candidates(query, actor, set(updated_processed), updated_chosen):
            next_effect = dict(effect)
            next_effect["_actor"] = actor
            next_effect["_source_ref"] = source_ref
            next_effect["_processed_types"] = updated_processed
            next_effect["_chosen_refs"] = updated_chosen
            next_effect.pop("_current_type", None)
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_effect),),
            )

        intent = RevivalExperimentIntent(
            actor=actor,
            source_ref=source_ref,
            chosen_refs=updated_chosen,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Ruxa, Patient Professor
# ---------------------------------------------------------------------------

def _ruxa_state(effect: Mapping[str, Any]) -> tuple[str, str, str]:
    actor = effect.get("_actor") or effect.get("player")
    if type(actor) is not str or not actor:
        raise SemanticChoiceError("Ruxa, Patient Professor requires a valid controller")
    source_ref = effect.get("_source_ref") or effect.get("_stack_ref") or "ruxa-patient-professor"
    target_ref = str(effect.get("_target_ref") or "")
    return actor, str(source_ref), target_ref


@dataclass(frozen=True, slots=True)
class RuxaReturnChoiceHandler:
    operation: str = RUXA_RETURN_OP
    handler_id: str = RUXA_RETURN_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("113.1", "603.2")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_22_version",
        "player",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("RuxaReturnIntent",)
    replay_fixture: str = "ruxa-patient-professor"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_22_version") != 1:
            raise SemanticChoiceError("Ruxa, Patient Professor requires p2_b4_22_version == 1")
        actor, source_ref, target_ref = _ruxa_state(effect)
        candidates = graveyard_vanilla_creature_refs(context.query, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason=f"{RUXA_NAME}: no creature cards with no abilities in {actor}'s graveyard.",
                    prepend_effects=(),
                ),
            )
        if target_ref and target_ref in candidates:
            legal = (target_ref,)
        else:
            legal = candidates
        cont = dict(effect)
        cont["_actor"] = actor
        cont["_source_ref"] = source_ref
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{RUXA_NAME}: Choose target creature card with no abilities "
                    f"in your graveyard to return to your hand."
                ),
                choice=ObjectChoice(
                    field_name="card_ref",
                    legal_refs=legal,
                    zones=("graveyard",),
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": RUXA_NAME,
                        "source_ref": source_ref,
                    }
                ),
            ),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor, source_ref, _target_ref = _ruxa_state(effect)
        legal = graveyard_vanilla_creature_refs(query, actor)
        selected = _extract_selected_refs(response, "card_ref")
        if len(selected) != 1:
            raise SemanticChoiceError(
                f"{RUXA_NAME}: must choose exactly one creature card with no abilities"
            )
        if selected[0] not in legal:
            raise SemanticChoiceError(
                f"{RUXA_NAME}: selected ref {selected[0]} is not a legal vanilla creature card in graveyard"
            )
        return SemanticChoiceCompletion(
            intents=(
                RuxaReturnIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=selected[0],
                ),
            ),
            prepend_effects=(),
        )


P2_B4_22_CHOICE_HANDLERS: tuple[Any, ...] = (
    RevivalExperimentChoiceHandler(),
    RuxaReturnChoiceHandler(),
)
