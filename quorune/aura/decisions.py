from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from ..replacement.immutable import FrozenMap, freeze_value, thaw_value
from .model import (
    AuraEnchantSubject,
    AuraEntryChoiceRequired,
    AuraRuleError,
    SimpleEnchantSpec,
    TypedEnchantSpec,
    enchant_spec_from_dict,
    enchant_spec_to_dict,
)
from .runtime import aura_choice_refs, aura_target_identities, legal_aura_target_refs


_FIELDS = {
    "schema_version",
    "stack_ref",
    "source_object_id",
    "source_logical_object_id",
    "controller",
    "effect",
    "remaining",
    "destination",
    "note",
    "instruction_pointer",
    "semantic_frame",
    "spec",
    "advertised_targets",
}
_PILOT_ROLE = "pilot"


class AuraDecisionHost(Protocol):
    state: Any
    permissions: Any

    def _semantic_frame(
        self,
        item: Any,
        *,
        instruction_pointer: int,
        locals: Mapping[str, Any] | None = None,
        pending_choice_id: str | None = None,
    ) -> dict[str, Any]: ...

    def _validate_semantic_frame(
        self, frame: Mapping[str, Any], item: Any
    ) -> None: ...

    def _continue_resolution(
        self,
        *,
        stack_ref: str,
        effects: list[dict[str, Any]],
        destination: str | None,
        note: str,
        instruction_pointer: int = 0,
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class AuraEntryContinuation:
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    controller: str
    effect: Mapping[str, Any]
    remaining: tuple[Mapping[str, Any], ...]
    destination: str | None
    note: str
    instruction_pointer: int
    semantic_frame: Mapping[str, Any]
    spec: Mapping[str, Any]
    advertised_targets: tuple[str, ...]
    schema_version: int = 1

    def __post_init__(self) -> None:
        for field_name in ("effect", "semantic_frame", "spec"):
            frozen = freeze_value(getattr(self, field_name))
            if not isinstance(frozen, FrozenMap):
                raise AuraRuleError(
                    f"Aura entry continuation {field_name} must be an object"
                )
            object.__setattr__(self, field_name, frozen)
        frozen_remaining = tuple(freeze_value(value) for value in self.remaining)
        if any(not isinstance(value, FrozenMap) for value in frozen_remaining):
            raise AuraRuleError(
                "Aura entry continuation remaining must contain objects"
            )
        object.__setattr__(self, "remaining", frozen_remaining)
        if self.effect.get("op") == "move_public_zone_set" and "_aura_target_refs" in self.effect:
            from ..public_zone_moves import PUBLIC_AURA_ENTRY_VERSIONS

            selections = self.effect["_aura_target_refs"]
            if (not isinstance(self.effect.get("set"), Mapping)
                    or self.effect["set"].get("schema_version") not in PUBLIC_AURA_ENTRY_VERSIONS
                    or self.effect["set"].get("destination") != "battlefield"
                    or not isinstance(selections, Mapping)
                    or any(type(key) is not str or not key or type(value) is not str or not value
                           for key, value in selections.items())):
                raise AuraRuleError("Saved public Aura entry selections are malformed")
        from ..rules.death_battlefield_return import is_death_battlefield_return, validate_death_battlefield_return
        from ..rules.granted_death_role_return import (
            is_granted_death_role_return, validate_granted_death_role_return,
            is_granted_self_death_return, validate_granted_self_death_return,
        )
        from ..rules.enchanted_departure_return import is_enchanted_departure_return, validate_enchanted_departure_return

        if is_enchanted_departure_return(self.effect):
            try:
                validate_enchanted_departure_return(self.effect, materialized=True)
            except ValueError as exc:
                raise AuraRuleError(str(exc)) from exc
        if is_death_battlefield_return(self.effect):
            try:
                validate_death_battlefield_return(self.effect)
            except ValueError as exc:
                raise AuraRuleError(str(exc)) from exc
        from ..rules.sacrifice_battlefield_return import uses_sacrifice_return, validate_resolved as validate_sacrifice_return

        if uses_sacrifice_return(self.effect):
            try:
                validate_sacrifice_return(self.effect)
            except (TypeError, ValueError, KeyError) as exc:
                raise AuraRuleError(str(exc)) from exc
        try:
            if is_granted_death_role_return(self.effect):
                validate_granted_death_role_return(self.effect)
            if is_granted_self_death_return(self.effect):
                validate_granted_self_death_return(self.effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise AuraRuleError(str(exc)) from exc
        from ..rules.opposing_death_delayed_return import (
            is_opposing_death_delayed_return, validate_opposing_death_delayed_return,
        )
        if is_opposing_death_delayed_return(self.effect):
            try:
                validate_opposing_death_delayed_return(self.effect, required_phase="return")
            except ValueError as exc:
                raise AuraRuleError(str(exc)) from exc
        from ..rules.revival_return import is_revival_return, validate_resolved_revival_return
        if is_revival_return(self.effect):
            try:
                validate_resolved_revival_return(self.effect, required_phase="return")
            except (KeyError, TypeError, ValueError) as exc:
                raise AuraRuleError(str(exc)) from exc
        from ..delayed_object_model import is_accepted_source_bound_creature_return, validate_source_bound_creature_return
        if is_accepted_source_bound_creature_return(self.effect):
            try:
                validate_source_bound_creature_return(self.effect)
            except ValueError as exc:
                raise AuraRuleError(str(exc)) from exc
        from ..delayed_object_model import (
            RESOLVE_OBJECT_ACTION, is_artifact_graveyard_return, uses_controlled_death_delayed_return,
            validate_delayed_object_instruction,
        )
        if self.effect.get("op") == RESOLVE_OBJECT_ACTION and (
            is_artifact_graveyard_return(self.effect) or uses_controlled_death_delayed_return(self.effect)
        ):
            from ..rules.death_battlefield_return import decode_death_battlefield_arrivals

            try:
                validate_delayed_object_instruction(self.effect)
                decode_death_battlefield_arrivals(self.effect["object"])
            except ValueError as exc:
                raise AuraRuleError(str(exc)) from exc
        from ..linked_exile_return_model import ExiledObjectIdentity, is_public_linked_return

        if is_public_linked_return(self.effect) and "_aura_target_refs" in self.effect:
            try:
                eligible = {ExiledObjectIdentity.from_dict(value).object_id for value in self.effect["objects"]}
                selections = self.effect["_aura_target_refs"]
                if not isinstance(selections, Mapping) or not set(selections) <= eligible or any(
                    type(ref) is not str or not ref for ref in selections.values()
                ):
                    raise ValueError("Saved choices must refer to the original exiled objects")
            except (TypeError, ValueError, KeyError) as exc:
                raise AuraRuleError("Saved delayed Aura entry selections are malformed") from exc

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "AuraEntryContinuation":
        if set(value) != _FIELDS:
            raise AuraRuleError(
                "Aura entry continuation has missing or unknown fields"
            )
        if (
            type(value.get("schema_version")) is not int
            or value["schema_version"] != 1
        ):
            raise AuraRuleError(
                "Unsupported Aura entry continuation version"
            )
        for name in ("effect", "semantic_frame", "spec"):
            if not isinstance(value.get(name), Mapping):
                raise AuraRuleError(
                    f"Aura entry continuation {name} must be an object"
                )
        raw_remaining = value.get("remaining")
        if not isinstance(raw_remaining, list) or any(
            not isinstance(entry, Mapping) for entry in raw_remaining
        ):
            raise AuraRuleError(
                "Aura entry continuation remaining must contain objects"
            )
        raw_targets = value.get("advertised_targets")
        if not isinstance(raw_targets, list) or any(
            not isinstance(entry, str) or not entry
            for entry in raw_targets
        ):
            raise AuraRuleError(
                "Aura entry continuation targets must be nonempty refs"
            )
        if len(raw_targets) != len(set(raw_targets)):
            raise AuraRuleError(
                "Aura entry continuation targets must be unique"
            )
        instruction_pointer = value.get("instruction_pointer")
        if type(instruction_pointer) is not int or instruction_pointer < 0:
            raise AuraRuleError(
                "Aura entry instruction pointer must be nonnegative"
            )
        for name in (
            "stack_ref",
            "source_object_id",
            "source_logical_object_id",
            "controller",
        ):
            if not isinstance(value.get(name), str) or not value[name]:
                raise AuraRuleError(
                    f"Aura entry continuation {name} must be nonempty"
                )
        destination = value.get("destination")
        if destination is not None and (
            not isinstance(destination, str) or not destination
        ):
            raise AuraRuleError(
                "Aura entry continuation destination must be nonempty or null"
            )
        if not isinstance(value.get("note"), str):
            raise AuraRuleError("Aura entry continuation note must be a string")
        return cls(
            schema_version=1,
            stack_ref=str(value.get("stack_ref") or ""),
            source_object_id=str(value.get("source_object_id") or ""),
            source_logical_object_id=str(
                value.get("source_logical_object_id") or ""
            ),
            controller=str(value.get("controller") or ""),
            effect=copy.deepcopy(dict(value["effect"])),
            remaining=tuple(
                copy.deepcopy(dict(entry)) for entry in raw_remaining
            ),
            destination=destination,
            note=value["note"],
            instruction_pointer=instruction_pointer,
            semantic_frame=copy.deepcopy(
                dict(value["semantic_frame"])
            ),
            spec=copy.deepcopy(dict(value["spec"])),
            advertised_targets=tuple(raw_targets),
        )


def aura_entry_choice_payload(plan, *, stack_ref: str, aura_ref: str) -> dict[str, Any]:
    player_subject = bool(
        isinstance(plan.spec, TypedEnchantSpec)
        and plan.spec.subject is AuraEnchantSubject.PLAYER
    )
    return {
        "stack": stack_ref,
        "aura": aura_ref,
        "prompt": "Choose a legal subject for this Aura to enchant.",
        "target_schema": {
            **plan.spec.target_schema(),
            "legal_refs": list(plan.legal_target_refs),
        },
        "legal_actions": [
            {
                "id": "choose",
                "action": "choose",
                "choice_schema": {
                    "aura_target": {
                        "type": "seat" if player_subject else "object_ref",
                        "required": True,
                        **(
                            {
                                "legal_seats": list(
                                    plan.legal_target_refs
                                )
                            }
                            if player_subject
                            else {
                                "legal_refs": list(
                                    plan.legal_target_refs
                                )
                            }
                        ),
                    }
                },
            }
        ],
    }


def _prior_attachment_pins(host, effect: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """Keep earlier simultaneous choices bound to both incarnations on resume."""
    choices = effect.get("_aura_target_refs", {})
    if not isinstance(choices, Mapping) or any(
        type(key) is not str or key not in host.state.cards or type(ref) is not str or not ref
        for key, ref in choices.items()
    ):
        raise AuraRuleError("Invalid prior Aura entry choices")
    identities = aura_target_identities(host, tuple(choices.values())) if choices else {}
    return {
        key: {"source": host.state.cards[key].logical_object_id, "ref": ref, "target": identities[ref]}
        for key, ref in sorted(choices.items())
    }


def issue_aura_entry_choice(
    host: AuraDecisionHost,
    *,
    item: Any,
    effect: Mapping[str, Any],
    remaining: Sequence[Mapping[str, Any]],
    destination: str | None,
    note: str,
    instruction_pointer: int,
    required: AuraEntryChoiceRequired,
) -> None:
    plan = required.plan
    pins = _prior_attachment_pins(host, effect)
    frame = host._semantic_frame(
        item,
        instruction_pointer=instruction_pointer,
        locals={
            "aura_source": plan.source_object_id,
            **({"prior_attachments": pins} if pins else {}),
            "aura_target_identities": aura_target_identities(host, plan.legal_target_refs),
        },
    )
    payload = aura_entry_choice_payload(plan, stack_ref=item.ref, aura_ref=host.state.cards[plan.source_object_id].ref)
    chosen = effect.get("_aura_target_refs")
    if chosen:
        payload["chosen_attachments"] = [
            {"aura": host.state.cards[object_id].ref, "aura_target": ref}
            for object_id, ref in sorted(chosen.items())
        ]
    decision = host.permissions.issue(
        kind="aura.entry",
        role=_PILOT_ROLE,
        actors=[plan.controller],
        allowed_actions=["choose"],
        payload_by_actor={plan.controller: payload},
        continuation={
            "schema_version": 1,
            "stack_ref": item.ref,
            "source_object_id": plan.source_object_id,
            "source_logical_object_id": (
                plan.source_logical_object_id
            ),
            "controller": plan.controller,
            "effect": copy.deepcopy(dict(effect)),
            "remaining": copy.deepcopy(list(remaining)),
            "destination": destination,
            "note": note,
            "instruction_pointer": instruction_pointer,
            "semantic_frame": frame,
            "spec": (
                plan.spec.to_dict()
                if isinstance(plan.spec, SimpleEnchantSpec)
                else enchant_spec_to_dict(plan.spec)
            ),
            "advertised_targets": list(plan.legal_target_refs),
        },
    )
    decision.continuation["semantic_frame"]["pending_choice_id"] = (
        decision.decision_id
    )


def complete_aura_entry_choice(
    host: AuraDecisionHost,
    decision: Any,
    *,
    error_type: type[Exception],
) -> None:
    from ..copied_token_aura_entry import COPIED_AURA_TOKEN_CHOICE, complete_copied_aura_token_choice

    if COPIED_AURA_TOKEN_CHOICE in decision.continuation:
        complete_copied_aura_token_choice(host, decision, error_type=error_type)
        return
    if 'opening_hand_entry' in decision.continuation:
        from ..opening_hand import resume_opening_hand_aura
        resume_opening_hand_aura(host,decision)
        return
    if decision.continuation.get('conditional_aura_return') is True:
        from ..conditional_exile_return import resume_conditional_aura_choice
        resume_conditional_aura_choice(host,decision,error_type=error_type)
        return
    try:
        restored = AuraEntryContinuation.from_dict(
            decision.continuation
        )
        raw_spec = thaw_value(restored.spec)
        spec = (
            enchant_spec_from_dict(raw_spec)
            if set(raw_spec) == {"kind", "value"}
            else SimpleEnchantSpec.from_dict(raw_spec)
        )
    except AuraRuleError as exc:
        raise error_type(str(exc)) from exc
    item = next(
        (
            candidate
            for candidate in host.state.stack
            if candidate.ref == restored.stack_ref
        ),
        None,
    )
    if item is None:
        raise error_type(
            "Aura entry continuation stack object no longer exists"
        )
    host._validate_semantic_frame(
        thaw_value(restored.semantic_frame), item
    )
    source = host.state.cards.get(restored.source_object_id)
    if (
        source is None
        or source.logical_object_id
        != restored.source_logical_object_id
    ):
        raise error_type("Aura entry source identity changed")
    seat = decision.actors[0]
    if seat != restored.controller:
        raise error_type("Aura entry choice actor changed")
    current = legal_aura_target_refs(
        host,
        source,
        spec,
        controller=restored.controller,
        as_target=False,
    )
    response = decision.responses[seat]
    selected = response.get("aura_target", response.get("target"))
    frame_locals = restored.semantic_frame.get("locals")
    identities = frame_locals.get("aura_target_identities") if isinstance(frame_locals, Mapping) else None
    if (not isinstance(selected, str) or selected not in restored.advertised_targets
            or not isinstance(identities, Mapping)
            or set(identities) != set(restored.advertised_targets)):
        raise error_type("Selected Aura entry target is no longer legal")
    try:
        pins = _prior_attachment_pins(host, restored.effect)
        if thaw_value(frame_locals).get("prior_attachments", {}) != pins:
            raise AuraRuleError("Prior Aura entry choice changed")
        current_identity = aura_target_identities(host, (selected,))[selected]
    except AuraRuleError as exc:
        raise error_type(str(exc)) from exc
    if (identities[selected] != current_identity
            or not aura_choice_refs(host, restored.controller, (selected,))):
        raise error_type("Selected Aura entry target is no longer legal")
    from ..copied_aura_entry import complete_copied_aura_entry_choice
    if complete_copied_aura_entry_choice(host, item=item, restored=restored, source=source,
            spec=spec, selected=selected, error_type=error_type):
        return
    if selected not in current:
        raise error_type(
            "Selected Aura entry target is no longer legal"
        )
    effect = thaw_value(restored.effect)
    from ..rules.death_battlefield_return import is_death_battlefield_return
    from ..rules.attached_death_reattachment import FIELD as ATTACHED_DEATH_FIELD
    from ..rules.sacrifice_battlefield_return import uses_sacrifice_return
    from ..rules.granted_death_role_return import is_granted_death_role_return, is_granted_self_death_return
    from ..rules.enchanted_departure_return import is_enchanted_departure_return
    from ..rules.opposing_death_delayed_return import is_opposing_death_delayed_return
    from ..rules.revival_return import is_revival_return
    from ..delayed_object_model import is_accepted_source_bound_creature_return
    from ..delayed_object_model import RESOLVE_OBJECT_ACTION, is_artifact_graveyard_return, uses_controlled_death_delayed_return
    from ..private_hand_entry_model import SELECTED_HAND_ENTRY_OPERATION
    from ..linked_exile_return_model import (
        LINKED_ABILITY_TIMING, LINKED_EXILE_RETURN_OPERATION, is_public_linked_return, is_exiled_target_search_return,
    )
    from ..public_zone_moves import PUBLIC_AURA_ENTRY_VERSIONS
    from ..rules.laezels_acrobatics import MARKER_FIELD as ACROBATICS_MARKER
    if (effect.get("op") == SELECTED_HAND_ENTRY_OPERATION
            or ACROBATICS_MARKER in effect
            or is_public_linked_return(effect)
            or is_exiled_target_search_return(effect)
            or is_death_battlefield_return(effect)
            or uses_sacrifice_return(effect)
            or is_granted_death_role_return(effect) or is_granted_self_death_return(effect)
            or is_enchanted_departure_return(effect)
            or (ATTACHED_DEATH_FIELD in effect and effect.get("stage") == "creature")
            or is_opposing_death_delayed_return(effect)
            or is_revival_return(effect)
            or is_accepted_source_bound_creature_return(effect)
            or (effect.get("op") == RESOLVE_OBJECT_ACTION and (
                is_artifact_graveyard_return(effect) or uses_controlled_death_delayed_return(effect)))
            or (effect.get("op") == LINKED_EXILE_RETURN_OPERATION and effect.get("phase") == "return"
            and effect.get("spec", {}).get("timing") in {"immediate", LINKED_ABILITY_TIMING})
            or (effect.get("op") == "move_public_zone_set"
                and isinstance(effect.get("set"), Mapping)
                and effect["set"].get("schema_version") in PUBLIC_AURA_ENTRY_VERSIONS
                and effect["set"].get("destination") == "battlefield")):
        effect.setdefault("_aura_target_refs", {})[restored.source_object_id] = selected
    else:
        effect["_aura_target_ref"] = selected
    host._continue_resolution(
        stack_ref=restored.stack_ref,
        effects=[
            effect,
            *(thaw_value(value) for value in restored.remaining),
        ],
        destination=restored.destination,
        note=restored.note,
        instruction_pointer=restored.instruction_pointer,
    )


__all__ = [
    "AuraDecisionHost",
    "AuraEntryContinuation",
    "complete_aura_entry_choice",
    "issue_aura_entry_choice",
]
