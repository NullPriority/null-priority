from __future__ import annotations

"""Closed continuation identities for replacement-aware destruction intents."""

from typing import Any, Mapping

from ..affected_permanents import AffectedPermanentSetSpec
from ..continuous_effect_model import ContinuousObjectIdentity
from ..rules.nonbasic_land_source_untap import decode_single_destruction_followup
from ..rules.controlled_destruction_source_counters import decode_announced_destruction_followup
from ..semantic_runtime.intents import DestroyPermanentIntent, DestroyPermanentSetIntent, DestroyPermanentTargetsIntent
from .model import SemanticChoiceError


DESTRUCTION_INTENT_TYPES = (DestroyPermanentIntent, DestroyPermanentSetIntent, DestroyPermanentTargetsIntent)


def destruction_intent_identity(intent: Any) -> tuple[str, dict[str, Any]]:
    common = {"actor": intent.actor, "reason": intent.reason,
              "regeneration_prohibited": intent.regeneration_prohibited}
    if isinstance(intent, (DestroyPermanentIntent, DestroyPermanentTargetsIntent)) and intent.followup is not None:
        common["followup"] = intent.followup.to_dict()
    if isinstance(intent, DestroyPermanentIntent):
        return "destroy_permanent", {**common, "object_ref": intent.object_ref}
    if isinstance(intent, DestroyPermanentTargetsIntent):
        return "destroy_permanent_targets", {**common, "object_refs": list(intent.object_refs)}
    if isinstance(intent, DestroyPermanentSetIntent):
        fields = {**common, "spec": intent.spec.to_dict(), "source_ref": intent.source_ref}
        if intent.ordered_exclusion is not None:
            fields["ordered_exclusion"] = intent.ordered_exclusion.to_dict()
        if intent.excluded_created_tokens:
            fields['excluded_created_tokens'] = [identity.to_dict() for identity in intent.excluded_created_tokens]
        return "destroy_permanent_set", fields
    raise SemanticChoiceError("Destruction continuation intent is not typed")


def validate_destruction_intent_identity(kind: str, value: Mapping[str, Any]) -> dict[str, Any]:
    common = {"actor", "reason", "regeneration_prohibited"}
    fields = {"destroy_permanent": common | {"object_ref"},
              "destroy_permanent_targets": common | {"object_refs"},
              "destroy_permanent_set": common | {"spec", "source_ref"}}
    if kind not in fields or not isinstance(value, Mapping):
        raise SemanticChoiceError("Destruction continuation fields are malformed")
    followup = "followup" in value
    ordered = kind == "destroy_permanent_set" and "ordered_exclusion" in value
    expected = fields[kind] | ({"followup"} if followup else set()) | ({"ordered_exclusion"} if ordered else set())
    if kind == 'destroy_permanent_set' and 'excluded_created_tokens' in value:
        expected |= {'excluded_created_tokens'}
    if set(value) != expected:
        raise SemanticChoiceError("Destruction continuation fields are malformed")
    if any(type(value[field]) is not str or not value[field] for field in ("actor", "reason")):
        raise SemanticChoiceError("Destruction continuation actor or reason is malformed")
    try:
        if kind == "destroy_permanent":
            if type(value["object_ref"]) is not str or not value["object_ref"]:
                raise ValueError("Destruction object reference is malformed")
            data = dict(value)
            if "followup" in data:
                data["followup"] = decode_single_destruction_followup(data["followup"])
            intent = DestroyPermanentIntent(**data)
        elif kind == "destroy_permanent_targets":
            data = dict(value)
            if "followup" in data:
                data["followup"] = decode_announced_destruction_followup(data["followup"], resolved=True)
            intent = DestroyPermanentTargetsIntent(**data)
        else:
            from ..rules.qualified_destruction import (
                RelativePowerDestructionSetSpec, SameNameAnchoredDestructionSetSpec,
                is_relative_power_destruction_set, is_same_name_anchored_destruction_set,
            )

            raw = value["spec"]
            if is_same_name_anchored_destruction_set(raw):
                spec = SameNameAnchoredDestructionSetSpec.from_dict(raw)
                if any(ref.startswith("$") for ref in (spec.stack_ref, spec.target_ref)):
                    raise ValueError("Same-name destruction continuation requires its resolved stack and target")
            else:
                spec = (RelativePowerDestructionSetSpec.from_dict(raw) if is_relative_power_destruction_set(raw)
                        else AffectedPermanentSetSpec.from_dict(raw))
            if isinstance(spec, RelativePowerDestructionSetSpec) and spec.target_ref.startswith("$"):
                raise ValueError("Relative-power destruction continuation requires its resolved target")
            from ..ordered_incarnation_exclusion import OrderedIncarnationExclusion

            data = {**value, 'spec': spec}
            if 'excluded_created_tokens' in data:
                fields = data['excluded_created_tokens']
                if not isinstance(fields, (tuple, list)) or not fields:
                    raise ValueError('Destruction exemption payload must contain committed token incarnations')
                data['excluded_created_tokens'] = tuple(ContinuousObjectIdentity.from_dict(row) for row in fields)
            if ordered:
                data["ordered_exclusion"] = OrderedIncarnationExclusion.from_dict(data["ordered_exclusion"])
            intent = DestroyPermanentSetIntent(**data)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return destruction_intent_identity(intent)[1]
