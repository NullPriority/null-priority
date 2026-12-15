"""A current power floor on positive noncombat damage to opposing players."""
from dataclasses import dataclass

from ..replacement.operations import SetField
from ..replacement_effects import ReplacementClass, ReplacementEffect

HANDLER = "replacement.damage.red_noncombat_power_floor.v1"
DEPENDENCIES = ("damage.replacement.static_quantity", "damage.source.stack_current_or_lki")


def descriptor():
    return {"handler_id": HANDLER, "schema_version": 1, "event": "damage"}


def current_power(host, source):
    from ..object_query import exact_numeric_characteristic
    return exact_numeric_characteristic(source, host._effective_card_data(source), "power")


@dataclass(frozen=True, slots=True)
class PowerFloorHandler:
    handler_id: str = HANDLER
    schema_version: int = 1
    family: str = "replacement.damage.quantity"
    event: str = "damage"
    rule_references: tuple[str, ...] = ("120.4b", "614.1", "614.5", "616.1")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES

    def validate(self, value):
        from ..semantic_runtime.damage_replacements import SemanticNodeError
        if value != descriptor() or type(value["schema_version"]) is not int:
            raise SemanticNodeError("Damage floor needs the exact color, source and player scope")
        return self

    def lower(self, descriptor, context):
        self.validate(descriptor)
        floor = context.source_power
        if floor is None or floor <= 1:
            return ()
        return (ReplacementEffect(
            effect_id=f"{HANDLER}:{context.source_ref}:{context.component_id}",
            source_id=context.source_ref, event_kind=self.event, replacement_class=ReplacementClass.OTHER,
            conditions={"source_controller": {"eq": context.source_controller},
                        "target_kind": {"eq": "player"}, "target_controller": {"not_in": [context.source_controller]},
                        "source_colors": {"contains_all": ["R"]}, "combat": {"eq": False},
                        "amount": {"gt": 0, "lt": floor}},
            operations=(SetField("amount", floor),), label=f"{context.source_ref}: deal {floor} damage",
        ),)
