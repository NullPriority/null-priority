from __future__ import annotations

"""Closed staged Assist payments, stored without a provisional game snapshot."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import re

from ...artifact_hand_mana_model import ARTIFACT_HAND_MANA_STEP, ArtifactHandManaStep
from ...errors import GameRuleError
from ...mana import ManaStepInput
from ...replacement.immutable import FrozenMap, thaw_value
from ...triggered_mana_model import TRIGGERED_MANA_OPTION_FIELD, TriggeredManaOption
from ...util import normalize_mana_bundle
from .assist_costs import ASSIST_HELPER_FIELD


ASSIST_FRAME_FIELD = "_assist_frame"
ASSIST_PREVIEW_FIELD = "_assist_preview"
ASSIST_CASTER_PAYMENT_FIELD = "_assist_caster_payment"
ASSIST_DECISION_KIND = "cast.assist"
ASSIST_INTERNAL_FIELDS = frozenset({ASSIST_FRAME_FIELD, ASSIST_PREVIEW_FIELD, ASSIST_CASTER_PAYMENT_FIELD})

_MANA_STAGES = frozenset({"helper_mana", "caster_mana"})
_MANA_COLORS = frozenset("WUBRGC")
_FRAME_FIELDS = frozenset({
    "schema_version", "caster", "helper", "stage", "source_ref", "fingerprint",
    "priority_frame", "cast_response", "plans", "pending", "contribution",
})
_STEP_FIELDS = frozenset({"seat", "source", "bundle", "tap_source", "replacements"})


def _closed_mapping(value, fields, message):
    if not isinstance(value, Mapping) or set(value) != fields:
        raise GameRuleError(message)
    return value


def assist_mana_bundle(value, *, allow_zero=True):
    if not isinstance(value, Mapping) or any(
        type(color) is not str or color not in _MANA_COLORS or type(amount) is not int or amount < 0
        for color, amount in value.items()
    ):
        raise GameRuleError("Assist requires an exact mana bundle")
    bundle = {color: amount for color, amount in value.items() if amount}
    if not allow_zero and not bundle:
        raise GameRuleError("An Assist mana activation must produce mana")
    return FrozenMap(bundle)


@dataclass(frozen=True, slots=True)
class AssistManaStep:
    seat: str
    source: str
    bundle: FrozenMap
    tap_source: bool
    replacements: FrozenMap = FrozenMap({})
    input: ManaStepInput | None = None
    triggered_mana_option: str | None = None
    artifact_hand_reveal: ArtifactHandManaStep | None = None

    def __post_init__(self):
        if (type(self.seat) is not str or not self.seat or type(self.source) is not str or not self.source
                or type(self.tap_source) is not bool or not isinstance(self.replacements, Mapping)):
            raise GameRuleError("Assist mana activation is malformed")
        if self.input is not None and (not isinstance(self.input, ManaStepInput) or not self.tap_source):
            raise GameRuleError("Assist input requires a typed priced tap step")
        for event_id, selections in self.replacements.items():
            if (type(event_id) is not str or not event_id or not isinstance(selections, (list, tuple))
                    or not selections or any(not ((type(value) is str and value) or isinstance(value, Mapping))
                                            for value in selections)):
                raise GameRuleError("Assist mana replacement journal is malformed")
        artifact = self.artifact_hand_reveal
        bundle = assist_mana_bundle(self.bundle, allow_zero=artifact is not None)
        if artifact is not None and (
            not isinstance(artifact, ArtifactHandManaStep) or not self.tap_source or self.input is not None
            or bundle != FrozenMap({"C": artifact.colorless} if artifact.colorless else {})
        ):
            raise GameRuleError("Assist artifact mana requires the same selected cards and tap output")
        object.__setattr__(self, "bundle", bundle)
        object.__setattr__(self, "replacements", FrozenMap(self.replacements))
        if self.triggered_mana_option is not None:
            try:
                option = TriggeredManaOption.decode(self.triggered_mana_option)
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
            if not self.tap_source or option.base.bundle != normalize_mana_bundle(self.bundle):
                raise GameRuleError("Assist triggered mana requires the same base tap output")

    @classmethod
    def from_dict(cls, value):
        has_input = isinstance(value, Mapping) and "input" in value
        fields = _STEP_FIELDS | {"input"} if has_input else _STEP_FIELDS
        if isinstance(value, Mapping) and TRIGGERED_MANA_OPTION_FIELD in value:
            if value[TRIGGERED_MANA_OPTION_FIELD] is None:
                raise GameRuleError("Assist triggered mana option is missing")
            fields |= {TRIGGERED_MANA_OPTION_FIELD}
        if isinstance(value, Mapping) and ARTIFACT_HAND_MANA_STEP in value:
            fields |= {ARTIFACT_HAND_MANA_STEP}
        data = dict(_closed_mapping(value, fields, "Assist mana activation fields changed"))
        if ARTIFACT_HAND_MANA_STEP in data:
            try:
                data[ARTIFACT_HAND_MANA_STEP] = ArtifactHandManaStep.from_dict(data[ARTIFACT_HAND_MANA_STEP])
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
        if has_input:
            try:
                data["input"] = ManaStepInput.from_dict(data["input"])
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
        return cls(**data)

    def activation(self):
        result = {"source": self.source, "bundle": thaw_value(self.bundle), "tap_source": self.tap_source}
        if self.input is not None:
            result["input"] = self.input.to_dict()
        if self.triggered_mana_option is not None:
            result[TRIGGERED_MANA_OPTION_FIELD] = self.triggered_mana_option
        if self.artifact_hand_reveal is not None:
            result[ARTIFACT_HAND_MANA_STEP] = self.artifact_hand_reveal.to_dict()
        return result

    def to_dict(self):
        return {"seat": self.seat, **self.activation(), "replacements": thaw_value(self.replacements)}


@dataclass(frozen=True, slots=True)
class PendingAssistReplacement:
    step: AssistManaStep
    event_id: str

    def __post_init__(self):
        if not isinstance(self.step, AssistManaStep) or type(self.event_id) is not str or not self.event_id:
            raise GameRuleError("Assist mana replacement identity is malformed")

    @classmethod
    def from_dict(cls, value):
        raw = _closed_mapping(value, {"step", "event_id"}, "Assist replacement fields changed")
        return cls(AssistManaStep.from_dict(raw["step"]), raw["event_id"])

    def to_dict(self):
        return {"step": self.step.to_dict(), "event_id": self.event_id}


@dataclass(frozen=True, slots=True)
class AssistCastFrame:
    caster: str
    helper: str
    source_ref: str
    fingerprint: str
    priority_frame: FrozenMap
    cast_response: FrozenMap
    stage: str = "helper_mana"
    plans: tuple[AssistManaStep, ...] = ()
    pending: PendingAssistReplacement | None = None
    contribution: FrozenMap | None = None
    schema_version: int = 1
    resolving_choice: FrozenMap | None = None

    def __post_init__(self):
        if (
            type(self.schema_version) is not int or self.schema_version not in (1, 2)
            or self.schema_version == 1 and self.resolving_choice is not None
            or self.schema_version == 2 and not isinstance(self.resolving_choice, Mapping)
            or any(type(value) is not str or not value for value in (self.caster, self.helper, self.source_ref))
            or self.caster == self.helper
            or type(self.stage) is not str
            or self.stage not in {"helper_mana", "caster_mana", "helper_payment", "caster_payment"}
            or type(self.fingerprint) is not str or not re.fullmatch(r"[a-f0-9]{64}", self.fingerprint)
            or not isinstance(self.priority_frame, Mapping) or not isinstance(self.cast_response, Mapping)
        ):
            raise GameRuleError("Assist cast frame is malformed")
        if (
            self.cast_response.get("card") != self.source_ref
            or self.cast_response.get(ASSIST_HELPER_FIELD) != self.helper
            or not isinstance(self.cast_response.get("_mana_payment_id"), str)
            or not self.cast_response["_mana_payment_id"]
            or ASSIST_INTERNAL_FIELDS.intersection(self.cast_response)
            or self.schema_version == 1 and self.priority_frame.get("priority_player") != self.caster
            or self.schema_version == 2 and self.priority_frame.get("priority_player") is not None
        ):
            raise GameRuleError("Assist cast frame does not bind the original action")
        if not isinstance(self.plans, (tuple, list)) or any(not isinstance(step, AssistManaStep) for step in self.plans):
            raise GameRuleError("Assist mana plans are malformed")
        seats = [step.seat for step in self.plans]
        if seats != [self.helper] * seats.count(self.helper) + [self.caster] * seats.count(self.caster):
            raise GameRuleError("Assist mana windows changed order")
        if self.stage == "helper_mana" and self.caster in seats:
            raise GameRuleError("Caster mana cannot precede the helper's mana window")
        if self.pending is not None and (
            not isinstance(self.pending, PendingAssistReplacement)
            or self.stage not in _MANA_STAGES or self.pending.step.seat != self.actor
        ):
            raise GameRuleError("Assist replacement is outside its mana window")
        if (self.contribution is not None) != (self.stage == "caster_payment"):
            raise GameRuleError("Assist contribution does not match its payment stage")
        if self.contribution is not None:
            object.__setattr__(self, "contribution", assist_mana_bundle(self.contribution))
        object.__setattr__(self, "priority_frame", FrozenMap(self.priority_frame))
        object.__setattr__(self, "cast_response", FrozenMap(self.cast_response))
        object.__setattr__(self, "plans", tuple(self.plans))
        if self.resolving_choice is not None:
            from .resolving_assist import retained_resolving_assist_choice

            *_, intent = retained_resolving_assist_choice(self.resolving_choice, self.caster, self.source_ref)
            refs = self.priority_frame.get("stack_refs")
            if (not isinstance(refs, (list, tuple)) or not refs or refs[-1] != intent.stack_ref
                    or self.payment_id != f"{intent.stack_ref}:targeted-graveyard:{intent.logical_object_id}"):
                raise GameRuleError("Resolving Assist must retain its exact original payment and parent frame")
            object.__setattr__(self, "resolving_choice", FrozenMap(self.resolving_choice))

    @property
    def actor(self):
        return self.helper if self.stage in {"helper_mana", "helper_payment"} else self.caster

    @property
    def payment_id(self):
        return self.cast_response["_mana_payment_id"]

    def step_payment_id(self, index):
        return f"{self.payment_id}:assist:{index}"

    @classmethod
    def from_dict(cls, value):
        fields = _FRAME_FIELDS
        if isinstance(value, Mapping) and value.get("schema_version") == 2:
            fields |= {"resolving_choice"}
        raw = _closed_mapping(value, fields, "Assist cast frame fields changed")
        plans = raw["plans"]
        if not isinstance(plans, (tuple, list)):
            raise GameRuleError("Assist mana plans are malformed")
        return cls(**{**raw, "plans": tuple(AssistManaStep.from_dict(step) for step in plans),
            "pending": None if raw["pending"] is None else PendingAssistReplacement.from_dict(raw["pending"])})

    def to_dict(self):
        return {
            "schema_version": self.schema_version, "caster": self.caster, "helper": self.helper,
            "source_ref": self.source_ref, "fingerprint": self.fingerprint, "stage": self.stage,
            "priority_frame": thaw_value(self.priority_frame), "cast_response": thaw_value(self.cast_response),
            "plans": [step.to_dict() for step in self.plans],
            "pending": None if self.pending is None else self.pending.to_dict(),
            "contribution": None if self.contribution is None else thaw_value(self.contribution),
            **({"resolving_choice": thaw_value(self.resolving_choice)} if self.schema_version == 2 else {}),
        }
