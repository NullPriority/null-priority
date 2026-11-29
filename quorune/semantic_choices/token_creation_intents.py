"""Canonical token-creation intent bridge with retained legacy aftercare."""
from __future__ import annotations
from typing import Any
from ..replacement.immutable import thaw_value
from ..semantic_runtime.intents import CreateTokenIntent
from ..trigger_processing import schedule_delayed_trigger


def execute_token_creation_intent(
    self,
    intent: CreateTokenIntent,
) -> tuple[str, ...]:
    creator = self.create_token
    temporary_keywords = intent.temporary_keywords
    if intent.token_cleanup is not None:
        from functools import partial
        from ..token_creation import create_tokens
        creator = partial(create_tokens, self, token_cleanup=intent.token_cleanup)
        if intent.source_bound_haste_copy:
            from ..continuous_effect_state import ResolutionEffectSource

            source = ResolutionEffectSource(**intent.token_cleanup.source.to_dict())
            creator = partial(creator, post_entry_haste_source=source, post_entry_haste_zone_object=True)
            temporary_keywords = ()
    created_refs = tuple(
        creator(
            intent.controller,
            name=intent.name,
            quantity=intent.quantity,
            copy_of=intent.copy_of,
            copy_snapshot=(
                thaw_value(intent.copy_snapshot)
                if intent.copy_snapshot is not None
                else None
            ),
            characteristics=thaw_value(intent.characteristics),
            temporary_keywords=temporary_keywords,
            tapped=intent.tapped,
            attacking=(
                intent.attacking_assignments
                if intent.attacking_assignments
                else None
            ),
            attacking_groups=intent.attacking_groups,
            reason=intent.reason,
            replacement_selections=intent.replacement_selections,
        )
    )
    if not (
        intent.sacrifice_at_end_step
        or intent.sacrifice_on_controller_end_step
        or intent.exile_at_end_of_combat
    ):
        return created_refs
    for created_ref in created_refs:
        created = self._resolve_object(
            intent.actor,
            created_ref,
            zones={"battlefield"},
            controlled_only=True,
        )
        condition: dict[str, Any] = (
            {"phase": "combat", "step": "end_combat"}
            if intent.exile_at_end_of_combat
            else {"phase": "ending", "step": "end_step"}
        )
        if intent.sacrifice_on_controller_end_step:
            condition["player"] = "controller"
        schedule_delayed_trigger(
            self,
            controller=intent.controller,
            label=(
                f"Exile {created.ref}"
                if intent.exile_at_end_of_combat
                else f"Sacrifice {created.ref}"
            ),
            event_kind="step.begin",
            condition=condition,
            stack_template={
                "label": (
                    f"Myriad — exile {created.ref}"
                    if intent.exile_at_end_of_combat
                    else f"Sacrifice {created.ref}"
                ),
                **(
                    {
                        "context": {
                            "dynamic_effects": [
                                {
                                    "op": "move_if_in_zone",
                                    "card": created.ref,
                                    "from": "battlefield",
                                    "destination": "exile",
                                    "expected_zone_change_counter": (
                                        created.zone_change_counter
                                    ),
                                    "expected_object_identity": (
                                        created.logical_object_id
                                    ),
                                }
                            ]
                        }
                    }
                    if intent.exile_at_end_of_combat
                    else {"semantic_key": "builtin:sacrifice-source"}
                ),
            },
            source_object_id=created.object_id,
            referred_object_ids=(created.object_id,),
            once=True,
        )
    return created_refs


def _empower_jace_rows(query, actor):
    return tuple(sorted(
        (row for row in query.objects(zones=("battlefield",), controller=actor)
         if row.token and "planeswalker" in row.types and "jace" in row.subtypes and not row.phased_out),
        key=lambda row: row.ref,
    ))


def _empower_jace_place(actor, ref, source):
    from ..semantic_runtime.intents import PlaceCountersIntent

    return PlaceCountersIntent(actor, (ref,), "loyalty", 2, "Empower Jace", source_ref=source)


def prepare_empower_jace(effect, context):
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..fixed_token_production import fixed_ordinary_token_name
    from ..replacement.immutable import FrozenMap
    from ..rules.token_creation_reflexive import (
        EMPOWER_JACE_CANDIDATES_FIELD, empower_jace_effect, empower_jace_instruction,
    )
    from .model import AutoContinue, ObjectChoice, SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest

    actor = context.actor
    source = effect.get("source")
    if (actor != context.stack_controller or actor not in context.query.active_seats
            or type(source) is not str or not source or source.startswith("$")):
        raise SemanticChoiceError("Empower Jace belongs to the resolving controller")
    try:
        token, after, _ = empower_jace_instruction(effect, player=actor, source=source, runtime=True)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    rows = _empower_jace_rows(context.query, actor)
    if not rows:
        if after:
            return SemanticChoicePreparation(None, FrozenMap(effect),
                auto_continue=AutoContinue(reason="No qualifying Jace token after creation."))
        return SemanticChoicePreparation(None, FrozenMap(effect),
            preparation_intents=(CreateTokenIntent(actor, actor, fixed_ordinary_token_name("Jace"),
                                                   1, "Empower Jace", FrozenMap(token)),),
            auto_continue=AutoContinue(reason="Create the Jace token before choosing a recipient.",
                prepend_effects=(FrozenMap(empower_jace_effect(token["ability_fragments"], after_creation=True)),)))
    if len(rows) == 1:
        return SemanticChoicePreparation(None, FrozenMap(effect),
            preparation_intents=(_empower_jace_place(actor, rows[0].ref, source),),
            auto_continue=AutoContinue(reason="Put loyalty counters on the only qualifying Jace token."))
    candidates = {row.ref: ContinuousObjectIdentity(row.object_id, row.logical_object_id).to_dict() for row in rows}
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Choose a Jace planeswalker token you control.",
            choice=ObjectChoice(field_name="objects", legal_refs=tuple(candidates), zones=("battlefield",),
                                controller_relation="actor"),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"],
                "objects": [{"id": row.ref, "name": row.printed_name} for row in rows]}),
        ),
        continuation_effect=FrozenMap({**effect, EMPOWER_JACE_CANDIDATES_FIELD: candidates}),
    )


def complete_empower_jace(continuation, response, query):
    from collections.abc import Mapping
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..rules.token_creation_reflexive import EMPOWER_JACE_CANDIDATES_FIELD, empower_jace_instruction
    from .model import SemanticChoiceCompletion, SemanticChoiceError

    actor = continuation.semantic_frame.controller
    effect = continuation.effect
    source = effect.get("source")
    saved = effect.get(EMPOWER_JACE_CANDIDATES_FIELD)
    try:
        empower_jace_instruction({key: value for key, value in effect.items() if key != EMPOWER_JACE_CANDIDATES_FIELD},
                                 player=actor, source=source, runtime=True)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    refs = response.get("objects")
    if (actor not in query.active_seats or type(source) is not str or not source or source.startswith("$")
            or not isinstance(saved, Mapping) or not isinstance(refs, (list, tuple))
            or len(refs) != 1 or type(refs[0]) is not str or refs[0] not in saved):
        raise SemanticChoiceError("Choose one offered Jace planeswalker token you control")
    ref, = refs
    row = next((row for row in _empower_jace_rows(query, actor) if row.ref == ref), None)
    try:
        identity = ContinuousObjectIdentity.from_dict(saved[ref])
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if row is None or identity != ContinuousObjectIdentity(row.object_id, row.logical_object_id):
        raise SemanticChoiceError("The chosen Jace token changed eligibility or incarnation")
    return SemanticChoiceCompletion(intents=(_empower_jace_place(actor, ref, source),))
