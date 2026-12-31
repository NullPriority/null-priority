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
    if intent.exile_at_end_of_combat:
        created_cards = [
            self._resolve_object(
                intent.actor,
                created_ref,
                zones={"battlefield"},
                controlled_only=True,
            )
            for created_ref in created_refs
        ]
        if created_cards:
            # CR 702.116a-b, 603.7e: one delayed trigger exiles the whole Myriad batch.
            resolving = (
                self.state.stack[-1]
                if getattr(self.state, "stack", None)
                and self.state.stack[-1].context.get("currently_resolving") is True
                else None
            )
            source_object_id = (
                resolving.source_object_id
                if resolving is not None and resolving.source_object_id
                else None
            )
            source_logical_object_id = (
                resolving.context.get("source_logical_object_id")
                if resolving is not None and resolving.source_object_id
                else None
            )
            if source_object_id is None:
                source_object_id = created_cards[0].object_id
                source_logical_object_id = created_cards[0].logical_object_id
            elif not isinstance(source_logical_object_id, str) or not source_logical_object_id:
                source_logical_object_id = None
            single = len(created_cards) == 1
            schedule_delayed_trigger(
                self,
                controller=intent.controller,
                label=(
                    f"Exile {created_cards[0].ref}"
                    if single
                    else f"Exile Myriad tokens ({len(created_cards)})"
                ),
                event_kind="step.begin",
                condition={"phase": "combat", "step": "end_combat"},
                stack_template={
                    "label": (
                        f"Myriad — exile {created_cards[0].ref}"
                        if single
                        else "Myriad — exile tokens"
                    ),
                    "context": {
                        "dynamic_effects": [
                            {
                                "op": "move_if_in_zone",
                                "cards": [
                                    {
                                        "card": created.ref,
                                        "expected_zone_change_counter": (
                                            created.zone_change_counter
                                        ),
                                        "expected_object_identity": (
                                            created.logical_object_id
                                        ),
                                    }
                                    for created in created_cards
                                ],
                                "from": "battlefield",
                                "destination": "exile",
                            }
                        ]
                    },
                },
                source_object_id=source_object_id,
                source_logical_object_id=source_logical_object_id,
                referred_object_ids=tuple(created.object_id for created in created_cards),
                once=True,
            )
        return created_refs
    for created_ref in created_refs:
        created = self._resolve_object(
            intent.actor,
            created_ref,
            zones={"battlefield"},
            controlled_only=True,
        )
        condition: dict[str, Any] = {"phase": "ending", "step": "end_step"}
        if intent.sacrifice_on_controller_end_step:
            condition["player"] = "controller"
        schedule_delayed_trigger(
            self,
            controller=intent.controller,
            label=f"Sacrifice {created.ref}",
            event_kind="step.begin",
            condition=condition,
            stack_template={
                "label": f"Sacrifice {created.ref}",
                "semantic_key": "builtin:sacrifice-source",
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


def _empower_jace_placements(actor, ref, source, action):
    from ..semantic_runtime.intents import PlaceCountersIntent

    if not action.amount:
        return ()
    return (PlaceCountersIntent(actor, (ref,), "loyalty", action.amount, "Empower Jace", source_ref=source),)


def _empower_jace_candidates(rows):
    from ..continuous_effect_model import ContinuousObjectIdentity
    from .model import SemanticChoiceError

    candidates = {row.ref: ContinuousObjectIdentity(row.object_id, row.logical_object_id).to_dict() for row in rows}
    if len(candidates) != len(rows) or len({row.object_id for row in rows}) != len(rows):
        raise SemanticChoiceError("Empower Jace requires distinct token identities")
    return candidates


def _validate_empower_source(query, stack_ref, actor, program_id):
    from .context import round_binding
    from .model import SemanticChoiceError

    stack, _ = round_binding(query, stack_ref, actor, program_id)
    if stack is not None and stack.kind in {"spell", "spell_copy"} and (
            stack.modes != ("mode_1",) or stack.targets):
        raise SemanticChoiceError("Empower Jace requires the original untargeted draw mode")


def prepare_empower_jace(effect, context):
    from ..fixed_token_production import fixed_ordinary_token_name
    from ..replacement.immutable import FrozenMap
    from ..rules.token_creation_reflexive import (
        EMPOWER_JACE_CANDIDATES_FIELD, empower_jace_instruction,
    )
    from .model import AutoContinue, ObjectChoice, SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest

    actor = context.actor
    source = effect.get("source")
    if (actor != context.stack_controller or actor not in context.query.active_seats
            or type(source) is not str or not source or source.startswith("$")):
        raise SemanticChoiceError("Empower Jace belongs to the resolving controller")
    try:
        action = empower_jace_instruction(effect, player=actor, source=source, runtime=True)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    _validate_empower_source(context.query, context.stack_ref, actor, context.semantic_program_id)
    rows = _empower_jace_rows(context.query, actor)
    if not rows:
        if action.after_creation:
            return SemanticChoicePreparation(None, FrozenMap(effect),
                auto_continue=AutoContinue(reason="No qualifying Jace token after creation."))
        return SemanticChoicePreparation(None, FrozenMap(effect),
            preparation_intents=(CreateTokenIntent(actor, actor, fixed_ordinary_token_name("Jace"),
                                                   1, "Empower Jace", action.token),),
            auto_continue=AutoContinue(reason="Create the Jace token before choosing a recipient.",
                prepend_effects=(FrozenMap(action.continuation()),)))
    if len(rows) == 1:
        return SemanticChoicePreparation(None, FrozenMap(effect),
            preparation_intents=_empower_jace_placements(actor, rows[0].ref, source, action),
            auto_continue=AutoContinue(reason="Put loyalty counters on the only qualifying Jace token."))
    candidates = _empower_jace_candidates(rows)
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
    from ..rules.token_creation_reflexive import EMPOWER_JACE_CANDIDATES_FIELD, empower_jace_instruction
    from .model import SemanticChoiceCompletion, SemanticChoiceError

    from .public_selection import PublicObjectChoiceHandler

    handler = PublicObjectChoiceHandler()
    if (continuation.handler_id != handler.handler_id or continuation.handler_version != handler.schema_version
            or continuation.semantic_frame.stack_object != continuation.stack_ref):
        raise SemanticChoiceError("Empower Jace requires its original resolving spell or trigger")
    actor = continuation.semantic_frame.controller
    _validate_empower_source(query, continuation.stack_ref, actor, continuation.semantic_frame.semantic_program_id)
    effect = continuation.effect
    source = effect.get("source")
    saved = effect.get(EMPOWER_JACE_CANDIDATES_FIELD)
    try:
        action = empower_jace_instruction(
            {key: value for key, value in effect.items() if key != EMPOWER_JACE_CANDIDATES_FIELD},
            player=actor, source=source, runtime=True,
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    refs = response.get("objects")
    if (actor not in query.active_seats or type(source) is not str or not source or source.startswith("$")
            or not isinstance(saved, Mapping) or not isinstance(refs, (list, tuple))
            or len(refs) != 1 or type(refs[0]) is not str or refs[0] not in saved):
        raise SemanticChoiceError("Choose one offered Jace planeswalker token you control")
    ref, = refs
    rows = _empower_jace_rows(query, actor)
    try:
        candidates = _empower_jace_candidates(rows)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if len(rows) < 2 or saved != candidates:
        raise SemanticChoiceError("The chosen Jace token changed eligibility or incarnation")
    return SemanticChoiceCompletion(intents=_empower_jace_placements(actor, ref, source, action))


def execute_controlled_token_copy_intent(host, intent):
    from ..errors import GameRuleError
    from copy import deepcopy

    original = host._resolve_object(
        intent.actor,
        intent.chosen_token_ref,
        zones={"battlefield"},
        controlled_only=True,
    )
    from ..entry_results import record_persistent_copy

    current_copy = intent.schema_version == 2
    if not original.is_token:
        raise GameRuleError("Token-copy choice requires a token")
    if current_copy and (
        original.phased_out or original.controller != intent.controller or intent.controller != intent.actor
    ):
        raise GameRuleError("Token-copy choice requires a present controlled token")
    characteristics = host._copyable_characteristics(original)
    changed: list[str] = []
    for object_id in tuple(
        host.state.players[intent.controller].zones["battlefield"]
    ):
        token = host.state.cards[object_id]
        if (
            token.controller != intent.controller
            or not token.is_token
            or token.object_id == original.object_id
            or (current_copy and token.phased_out)
        ):
            continue
        if current_copy:
            record_persistent_copy(token, characteristics, host=host)
        else:
            # Archived mandatory-copy payloads retain their original state transition.
            token.annotations["copy_overrides"] = deepcopy(characteristics)
        changed.append(token.object_id)
    changed_refs = tuple(
        host.state.cards[object_id].ref for object_id in changed
    )
    host._log(
        intent.actor,
        "token.copy_all",
        (
            f"{len(changed)} other token(s) became copies of "
            f"{original.ref}."
        ),
        {
            "source": intent.source_stack_ref,
            "chosen_token": original.ref,
            "objects": list(changed_refs),
        },
        importance=2,
        changed_objects=changed,
    )
    return changed_refs
