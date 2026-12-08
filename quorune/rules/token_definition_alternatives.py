from __future__ import annotations

"""Choose one of two fixed token definitions or leave the original event unchanged."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..native_rules import native
from ..replacement.immutable import thaw_value


CAPABILITY = "token.creation.choose_creature_definition_replacement"
HANDLER = "replacement.token.choose_creature_definition.v1"
OPERATION = "choose_replacement_token_definition"
EVENT = "token.create"
TEMPLATE = "optional-two-creature-definitions-token-replacement-v1"
_PROFILES = {"cat": ("Cat", 2, 2, "Haste"), "dog": ("Dog", 3, 1, "Vigilance")}
_LABELS = {"cat": "Create Cat tokens with haste instead", "dog": "Create Dog tokens with vigilance instead",
           "unchanged": "Keep the original token creation"}


@dataclass(frozen=True, slots=True)
class ChooseReplacementTokenDefinition:
    outcome: str
    source_ref: str
    schema_version: int = 1

    def __post_init__(self):
        if (not native.selected_token_definition_outcome(self.outcome)
                or type(self.source_ref) is not str or not self.source_ref
                or type(self.schema_version) is not int or self.schema_version != 1):
            raise ValueError("Token definition choice requires its exact source, outcome and schema")

    def to_dict(self):
        return {"op": OPERATION, "outcome": self.outcome, "source_ref": self.source_ref}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"op", "outcome", "source_ref"}
                or value["op"] != OPERATION):
            raise ValueError("Token replacement definition choice has a closed operation")
        return cls(value["outcome"], value["source_ref"])


def matches_token_definition_replacement_scope(effect, operations, decline_operations):
    if len(operations) != 1 or not isinstance(operations[0], ChooseReplacementTokenDefinition):
        return False
    operation, = operations
    conditions = thaw_value(effect.conditions)
    controller = conditions.get("event_controller", {})
    if (
        effect.event_kind != EVENT or effect.replacement_class.name != "OTHER" or effect.optional or decline_operations
        or effect.application_group_id is not None or operation.source_ref != effect.source_id
        or not isinstance(controller, dict) or type(controller.get("eq")) is not str or not controller["eq"]
        or conditions != {"event_controller": {"eq": controller["eq"]}}
        or type(effect.occurrence_id) is not str or not effect.occurrence_id.startswith(f"{HANDLER}:{effect.source_id}:")
        or effect.effect_id != f"{effect.occurrence_id}:{operation.outcome}"
    ):
        raise ValueError("Token definition alternatives need one original source and controller choice scope")
    return True


def apply_selected_token_definition(event, payload, operation):
    if event.kind != EVENT:
        raise ValueError("A token replacement requires the original nonempty token creation")
    if operation.outcome == "unchanged":
        return
    from ..fixed_token_production import predefined_token_identity
    from ..standard_token_abilities import standard_token_characteristics

    subtype, power, toughness, keyword = _PROFILES[operation.outcome]
    name, data = predefined_token_identity(subtype, {
        "type_line": f"Token Creature — {subtype}", "colors": ["G"], "keywords": [keyword],
        "power": power, "toughness": toughness,
    })
    definition = standard_token_characteristics(data)
    rows = native.native_substitute_all_token_definitions(
        payload.get("tokens"), name, definition, HANDLER, operation.source_ref,
    )
    payload.update(tokens=rows, created_types=["creature"], created_subtypes=[subtype.casefold()])


def descriptor():
    return {"handler_id": HANDLER, "schema_version": 1, "event": EVENT, "event_controller": "source_controller"}


def token_definition_alternatives_template(text):
    if not native.matches_token_definition_alternatives(text):
        return None
    return TEMPLATE, descriptor(), CAPABILITY


@dataclass(frozen=True, slots=True)
class OptionalTokenDefinitionAlternativesHandler:
    handler_id: str = HANDLER
    schema_version: int = 1
    family: str = CAPABILITY
    event: str = EVENT
    rule_references: tuple[str, ...] = ("111.3", "614.5", "614.6", "616.1", "616.2")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)

    def validate(self, value):
        from ..semantic_runtime.context import SemanticNodeError

        if not isinstance(value, Mapping) or type(value.get("schema_version")) is not int or thaw_value(value) != descriptor():
            raise SemanticNodeError("Only the original fixed token replacement menu is authorized")

    def lower(self, value, context):
        self.validate(value)
        return ()

    def replacement_effect(self, value, context):
        self.validate(value)
        from ..replacement.model import ReplacementClass, ReplacementEffect

        original = f"{HANDLER}:{context.source_ref}:{context.component_id}"
        return tuple(ReplacementEffect(
            effect_id=f"{original}:{outcome}", source_id=context.source_ref, event_kind=EVENT,
            replacement_class=ReplacementClass.OTHER, conditions={"event_controller": {"eq": context.source_controller}},
            occurrence_id=original, operations=(ChooseReplacementTokenDefinition(outcome, context.source_ref),),
            label=_LABELS[outcome],
        ) for outcome in _LABELS)
