from __future__ import annotations

from ..target_source import spell_copy_targeting_source

"""Typed target-choice owner for represented Storm copy creation."""

import copy
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from ..errors import GameRuleError
from ..model import StackItem
from ..replacement.immutable import FrozenMap, thaw_value
from ..spell_copy_engine_adapter import CopyTargetAnnouncement, dispatch_normalized_spell_copy_event
from ..declared_cast_cost_model import declared_cost_copy_fields
from ..rules.casting.spell_text import CAST_TEXT_COPY_CHARACTERISTICS, cast_text_copy_fields
from ..storm import STORM_SEMANTIC_KEY, SPELL_COPY_TRIGGER_KEYS, validated_spell_copy_trigger
from .copy_targets import copy_target_public_schema, prepare_copy_targets
from .model import (
    SelectionContinuation,
    SelectionContract,
    SelectionModelError,
    decode_selection_continuation,
)


STORM_OPERATION_ID = "selection.target.storm.v1"


@dataclass(frozen=True, slots=True)
class StormCompletionContext:
    seat: str
    response: Mapping[str, Any]
    trigger: StackItem
    count: int
    template: dict[str, Any]


class StormTargetChoiceHost(Protocol):
    state: Any
    seats: list[str]
    semantics: Any
    permissions: Any


class StormTargetChoiceOwnerMixin:
    """Own Storm target projection, validation, and copy commitment."""

    def _storm_selection_continuation(
        self,
        *,
        item: StackItem,
        count: int,
        template: Mapping[str, Any],
    ) -> SelectionContinuation:
        return SelectionContinuation(
            contract=SelectionContract.TARGETING,
            operation_id=STORM_OPERATION_ID,
            actor=item.controller,
            state_revision=self.state.revision,
            stack_ref=item.ref,
            source_ref=self._stack_source_ref(item),
            visibility="public",
            payload=FrozenMap(
                {
                    "copy_count": count,
                    "copy_template": copy.deepcopy(dict(template)),
                }
            ),
        )

    def _prepare_storm_resolution(self, item: StackItem) -> None:
        count, template = validated_spell_copy_trigger(item, self)
        if count == 0:
            self.state.stack.remove(item)
            self._log(
                item.controller,
                "stack.resolve",
                f"Resolved {item.ref} {item.label} with no copies.",
                {"stack": item.ref, "copy_count": 0},
                importance=2,
            )
            self._grant_priority(self.state.active_player)
            return
        from .storm_copy_replacements import begin_replaced_storm_batch

        if begin_replaced_storm_batch(self, item, count, template):
            return
        target_schema = template.get("target_schema")
        if not isinstance(target_schema, Mapping) or template.get('commander_copy_new_targets') is False:
            context = StormCompletionContext(
                seat=item.controller,
                response={"copy_targets": [copy.deepcopy(template.get('targets') or []) for _ in range(count)]},
                trigger=item,
                count=count,
                template=template,
            )
            copies = self._build_storm_copies(context)
            self._commit_storm_copies(context, copies)
            return
        public_schema = copy_target_public_schema(
            self, item.controller, target_schema, list(template.get("modes") or []),
            list(template.get("targets") or []), dict(template.get("target_groups") or {}),
            item.ref, acting_source=spell_copy_targeting_source(self,template),
            original_snapshots=template.get("target_snapshots"),
        )
        copies = [
            {
                "copy_index": index,
                    "default_targets": copy.deepcopy(
                    template.get("targets") or []
                ),
                    "modes": copy.deepcopy(template.get("modes") or []),
                    "default_target_groups": copy.deepcopy(template.get("target_groups") or {}),
                "target_schema": copy.deepcopy(public_schema),
            }
            for index in range(count)
        ]
        self.permissions.issue(
            kind="semantic.storm",
            role="pilot",
            actors=[item.controller],
            allowed_actions=["choose"],
            payload_by_actor={
                item.controller: {
                    "stack": item.ref,
                    "prompt": (
                        f"Choose targets for each {str(item.semantic_key).removeprefix('builtin:')} copy, or keep the "
                        "copied targets."
                    ),
                    "copies": copies,
                    "legal_actions": [
                        {
                            "id": "choose",
                            "action": "choose",
                            "choice_schema": {
                                "field": "copy_targets",
                                "copy_count": count,
                                "may_keep_default": True,
                                "may_retain_each_default": True,
                            },
                        }
                    ],
                }
            },
            continuation={
                "selection": self._storm_selection_continuation(
                    item=item,
                    count=count,
                    template=template,
                ).to_dict()
            },
        )

    def _storm_completion_context(
        self,
        decision: Any,
    ) -> StormCompletionContext:
        from ..semantic_runtime.commander_cast_copies import COMMANDER_CAST_COPY_KEY

        seat = decision.actors[0]
        response = decision.responses[seat]
        raw_continuation = decision.continuation
        legacy: SelectionContinuation | None = None
        if "selection" not in raw_continuation:
            legacy_stack_ref = str(raw_continuation.get("stack_ref") or "")
            legacy_trigger = next(
                (
                    candidate
                    for candidate in self.state.stack
                    if candidate.ref == legacy_stack_ref
                    and candidate.semantic_key in SPELL_COPY_TRIGGER_KEYS
                ),
                None,
            )
            if legacy_trigger is not None:
                if legacy_trigger.semantic_key == COMMANDER_CAST_COPY_KEY:
                    raise GameRuleError('Commander-cast copy choices require their versioned selection')
                legacy_count, legacy_template = validated_spell_copy_trigger(
                    legacy_trigger
                )
                legacy = SelectionContinuation(
                    contract=SelectionContract.TARGETING,
                    operation_id=STORM_OPERATION_ID,
                    actor=seat,
                    state_revision=decision.created_revision,
                    stack_ref=legacy_stack_ref,
                    source_ref=self._stack_source_ref(legacy_trigger),
                    visibility="public",
                    payload=FrozenMap(
                        {
                            "copy_count": legacy_count,
                            "copy_template": legacy_template,
                        }
                    ),
                )
        try:
            selection = decode_selection_continuation(
                raw_continuation,
                expected_contract=SelectionContract.TARGETING,
                expected_operation_id=STORM_OPERATION_ID,
                legacy=legacy,
            )
        except SelectionModelError as exc:
            raise GameRuleError(str(exc)) from exc
        if selection.actor != seat:
            raise GameRuleError("Storm choice actor changed")
        if selection.state_revision != decision.created_revision:
            raise GameRuleError("Storm choice state revision changed")
        if selection.visibility != "public":
            raise GameRuleError("Storm choice visibility changed")
        trigger = next(
            (
                candidate
                for candidate in self.state.stack
                if candidate.ref == selection.stack_ref
                and candidate.semantic_key in SPELL_COPY_TRIGGER_KEYS
            ),
            None,
        )
        if trigger is None:
            raise GameRuleError("The storm trigger is no longer on the stack")
        if trigger.controller != seat:
            raise GameRuleError("Storm choice controller changed")
        if trigger.semantic_key == COMMANDER_CAST_COPY_KEY:
            from ..commander_cast_copies import completed_commander_cast_copy_spec
            count, template = completed_commander_cast_copy_spec(trigger, thaw_value(selection.payload))
        else:
            count, template = validated_spell_copy_trigger(trigger)
        if "selection" in raw_continuation:
            payload = thaw_value(selection.payload)
            if selection.source_ref != self._stack_source_ref(trigger):
                raise GameRuleError("Storm choice source identity changed")
            if payload.get("copy_count") != count or payload.get(
                "copy_template"
            ) != template:
                raise GameRuleError("Storm copy specification changed")
        return StormCompletionContext(
            seat=seat,
            response=response,
            trigger=trigger,
            count=count,
            template=template,
        )

    def _build_storm_copies(
        self,
        context: StormCompletionContext,
    ) -> list[StackItem]:
        seat = context.seat
        response = context.response
        trigger = context.trigger
        count = context.count
        template = context.template
        submitted = response.get("copy_targets")
        if submitted is None:
            submitted = [
                copy.deepcopy(template.get("targets") or [])
                for _ in range(count)
            ]
        if not isinstance(submitted, list) or len(submitted) != count:
            raise GameRuleError(
                "Storm target selection must contain one entry per copy"
            )
        program = self.semantics.get(template.get("semantic_key"))
        from ..bestow import bestow_copy_fields
        from ..errors import StateInvariantError

        target_schema = template.get("target_schema")
        # A grouped copy is cardless until commit. Use the announcement
        # snapshot, even if the original has left the stack in the meantime.
        bestowed = bestow_copy_fields(template)
        characteristics = template.get(CAST_TEXT_COPY_CHARACTERISTICS)
        if bestowed and (template.get("copy_permanent_spell") is not True
                         or not isinstance(characteristics, Mapping) or not characteristics
                         or target_schema != bestowed["target_schema_override"]
                         or len(template.get("targets") or ()) != 1):
            raise StateInvariantError("Bestowed copy requires the original Aura spell snapshot")
        copies: list[StackItem] = []
        for raw_targets in submitted:
            assignment = prepare_copy_targets(
                self, actor=seat, schema=target_schema,
                modes=list(template.get("modes") or []), source_ref=trigger.ref,
                original_targets=list(template.get("targets") or []),
                original_groups=dict(template.get("target_groups") or {}),
                original_snapshots=dict(template.get("target_snapshots") or {}),
                submitted=raw_targets, acting_source=spell_copy_targeting_source(self,template),
            )
            selected, grouped = list(assignment.targets), thaw_value(assignment.groups)
            copy_ref = self._next_ref("S")
            copies.append(
                StackItem(
                    stack_id=self._stable_runtime_id("stack", copy_ref),
                    ref=copy_ref,
                    kind="spell_copy",
                    controller=seat,
                    label=f"{template.get('label') or 'Spell'} copy",
                    semantic_key=template.get("semantic_key"),
                    targets=selected,
                    modes=list(template.get("modes") or []),
                    x_value=template.get("x_value"),
                    default_destination=template.get(
                        "default_destination"
                    ),
                    visibility=list(self.seats),
                    referred_object_ids=list(
                        template.get("referred_object_ids") or []
                    ),
                    context={
                        **declared_cost_copy_fields(template),
                        **cast_text_copy_fields(template),
                        **copy.deepcopy(bestowed),
                        **({"copy_permanent_characteristics": copy.deepcopy(characteristics),
                            "copy_permanent_name": characteristics.get("name") or template["label"]}
                           if bestowed or template.get("copy_permanent_spell") is True else {}),
                        **({"copy_permanent_spell": True} if template.get("copy_permanent_spell") is True else {}),
                        **({"aura_spell": True,
                            "aura_enchant_spec": copy.deepcopy(dict(template["aura_enchant_spec"])),
                            **({"target_schema_override": copy.deepcopy(dict(template["target_schema_override"]))}
                               if isinstance(template.get("target_schema_override"), Mapping) else {})}
                           if (not bestowed and template.get("aura_spell")
                               and isinstance(template.get("aura_enchant_spec"), Mapping)) else {}),
                        "target_groups": grouped,
                        "target_snapshots": thaw_value(assignment.snapshots),
                        "targets_revalidated": False,
                    },
                )
            )
        return copies

    def _commit_storm_copies(
        self,
        context: StormCompletionContext,
        copies: list[StackItem],
    ) -> None:
        seat = context.seat
        trigger = context.trigger
        template = context.template
        from ..stack_resolution import require_live_resolution_item

        require_live_resolution_item(self, trigger)
        # Every simultaneous copy in this family has one chooser. Preserve
        # their submitted bottom-to-top order even on another player's turn.
        if trigger.controller != seat or type(context.count) is not int or context.count != len(copies):
            raise GameRuleError("Storm batch changed controller or size")
        used = {key for row in self.state.stack for key in (row.ref, row.stack_id)}
        for row in copies:
            if (row.kind != "spell_copy" or row.controller != seat or row.card_object_id is not None
                    or not row.ref or not row.stack_id or row.ref in used or row.stack_id in used):
                raise GameRuleError("Invalid simultaneous spell copy")
            used.update((row.ref, row.stack_id))
        source_card = self.state.cards.get(
            str(template.get("card_object_id") or "")
        )
        source_data = template.get(CAST_TEXT_COPY_CHARACTERISTICS) or (
            self._copyable_characteristics(source_card)
            if source_card is not None
            else {
                "name": str(template.get("label") or "Spell"),
                "type_line": "Instant",
            }
        )
        for copy_item in copies:
            copy_object = self._create_copy_object(
                controller=seat,
                source=source_card,
                characteristics=source_data,
                object_kind="spell_copy",
                zone="stack",
            )
            copy_item.card_object_id = copy_object.object_id
        self.state.stack.remove(trigger)
        self.state.stack.extend(copies)
        source_spell_ref = str(template.get("source_spell_ref") or "")
        semantic_trigger_refs: list[str] = []
        if source_spell_ref:
            # Storm retains the cast's original targets even after its spell leaves the stack.
            announcement = CopyTargetAnnouncement.capture(
                source_spell_ref, template.get("targets") or (), template.get("target_snapshots"),
            )
            for copy_item in copies:
                semantic_trigger_refs.extend(
                    dispatch_normalized_spell_copy_event(
                        self,
                        copy_item,
                        announcement=announcement,
                        copied_from_stack_ref=source_spell_ref,
                    )
                )
        self._log(
            seat,
            "stack." + str(trigger.semantic_key).removeprefix("builtin:") + ".copy",
            f"{seat} created {len(copies)} {str(trigger.semantic_key).removeprefix('builtin:')} copy/copies.",
            {
                "source_trigger": trigger.ref,
                "copies": [copy_item.ref for copy_item in copies],
                "targets": [
                    copy.deepcopy(copy_item.targets)
                    for copy_item in copies
                ],
            },
            importance=2,
        )
        if not semantic_trigger_refs:
            self._grant_priority(self.state.active_player)

    def _complete_storm_choice(self, decision: Any) -> None:
        from .storm_copy_replacements import CONTINUATION, complete_replaced_storm_batch

        if CONTINUATION in decision.continuation:
            complete_replaced_storm_batch(self, decision)
            return
        context = self._storm_completion_context(decision)
        copies = self._build_storm_copies(context)
        self._commit_storm_copies(context, copies)


__all__ = ["StormTargetChoiceOwnerMixin"]
