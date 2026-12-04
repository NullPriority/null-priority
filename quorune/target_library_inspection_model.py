"""Fixed private inspection over one independently declared target library."""
from collections.abc import Mapping
from dataclasses import dataclass

TARGET_LIBRARY_INSPECTION_OPERATION = "inspect_target_library"
TARGET_LIBRARY_INSPECTION_MECHANIC = "fixed-target-library-inspection"
TARGET_LIBRARY_INSPECTION_CAPABILITY = "library.inspect.fixed_target_player"
TARGET_LIBRARY_INSPECTION_FIELDS = ("op", "player", "target", "inspection")


@dataclass(frozen=True, slots=True)
class TargetLibraryInspectionSpec:
    count: int
    mode: str
    opponent_only: bool = False

    def __post_init__(self):
        if (type(self.count) is not int or not 1 <= self.count <= 3
                or type(self.mode) is not str or self.mode not in {"look", "may_graveyard", "one_graveyard", "one_exile"}
                or self.mode == "may_graveyard" and self.count != 1 or type(self.opponent_only) is not bool):
            raise ValueError("Target library inspection requires a closed fixed look or single-card move")

    def to_dict(self):
        return {"schema_version": 1, "count": self.count, "mode": self.mode, "opponent_only": self.opponent_only}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "count", "mode", "opponent_only"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("Target library inspection has an explicit closed codec")
        return cls(value["count"], value["mode"], value["opponent_only"])

    def target_schema(self):
        value = {"zones": ["player"], "categories": ["player"], "count": 1}
        if self.opponent_only:value["player_relation"] = "opponent"
        return value

    def effect(self, *, player="$controller", target="$target.0"):
        return {"op": TARGET_LIBRARY_INSPECTION_OPERATION, "player": player, "target": target, "inspection": self.to_dict()}


def decode_target_library_inspection(effect, *, actor=None):
    if (not isinstance(effect, Mapping) or set(effect) != set(TARGET_LIBRARY_INSPECTION_FIELDS)
            or effect["op"] != TARGET_LIBRARY_INSPECTION_OPERATION
            or effect["player"] != (actor if actor is not None else "$controller")):
        raise ValueError("Inspection requires the original resolving actor")
    target = effect["target"]
    if actor is None:
        if target != "$target.0":raise ValueError("Inspection retains the original player target")
    elif target is not None and (type(target) is not str or not target or target.startswith("$")):
        raise ValueError("Inspection requires a bound player target")
    return TargetLibraryInspectionSpec.from_dict(effect["inspection"])


TARGET_LIBRARY_ORDER_OPERATION = "order_target_library_then_offer_shuffle"
TARGET_LIBRARY_ORDER_MECHANIC = "fixed-target-library-order-optional-shuffle"
TARGET_LIBRARY_ORDER_CAPABILITY = "library.order.fixed_target_then_optional_shuffle"
TARGET_LIBRARY_ORDER_TEMPLATE = "fixed-target-library-order-optional-shuffle-v2"
TARGET_LIBRARY_ORDER_COUNT = 3
TARGET_LIBRARY_ORDER_STAGE = "_shuffle_after_order"
_TARGET_LIBRARY_ORDER_FIELDS = {"op", "player", "target", "schema_version"}


def target_library_order_schema():
    return TargetLibraryInspectionSpec(TARGET_LIBRARY_ORDER_COUNT, "look").target_schema()


def target_library_order_effect(*, player="$controller", target="$target.0"):
    return {"op": TARGET_LIBRARY_ORDER_OPERATION, "player": player, "target": target, "schema_version": 2}


def validate_target_library_order_effect(effect, *, actor=None):
    if (
        not isinstance(effect, Mapping)
        or set(effect) != _TARGET_LIBRARY_ORDER_FIELDS
        or effect["op"] != TARGET_LIBRARY_ORDER_OPERATION
        or type(effect["schema_version"]) is not int
        or effect["schema_version"] != 2
        or effect["player"] != ("$controller" if actor is None else actor)
    ):
        raise ValueError("Library order requires a closed version-two resolving actor")
    target = effect["target"]
    if actor is None and target == "$target.0":
        return target
    if actor is not None and type(target) is str and target and not target.startswith("$"):
        return target
    raise ValueError("Library order requires its original player target")
