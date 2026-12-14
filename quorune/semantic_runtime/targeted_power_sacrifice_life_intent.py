"""One selected logical creature with a committed departure-stat life result."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..power_sacrifice_model import GreatestPowerSacrificeLifeResult
from ..zone_trigger_events import ZoneTransitionKind
from .intents import MoveObjectsSimultaneouslyIntent


@dataclass(frozen=True, slots=True)
class TargetedPowerSacrificeLifeIntent(MoveObjectsSimultaneouslyIntent):
    result: GreatestPowerSacrificeLifeResult | None = None

    def __post_init__(self) -> None:
        MoveObjectsSimultaneouslyIntent.__post_init__(self)
        if (
            self.expected_zones != ("battlefield",)
            or self.destination != "graveyard" or self.owned_only or self.controlled_only
            or self.transition_kind is not ZoneTransitionKind.SACRIFICE
            or self.battlefield_controller is not None or self.battlefield_tapped or self.library_order is not None
            or not isinstance(self.result, GreatestPowerSacrificeLifeResult)
            or not self.result.has_valid_actor(self.actor)
            or len(self.object_refs) != (len(self.result.opposing_incarnations) or 1)
        ):
            raise ValueError("Sacrifice life requires one exact affected player's selected creature")

    def identity(self) -> dict:
        if self.result.opposing_incarnations:
            return {"actor": self.actor, "card_refs": list(self.object_refs),
                    "result": self.result.to_dict(), "reason": self.reason}
        return {
            "actor": self.actor, "card_ref": self.object_refs[0],
            "result": self.result.to_dict(), "reason": self.reason,
        }


def validate_targeted_power_sacrifice_life_identity(value: Mapping) -> dict:
    if isinstance(value, Mapping) and "card_refs" in value:
        result = GreatestPowerSacrificeLifeResult.from_dict(value.get("result"))
        refs = value["card_refs"]
        if (set(value) != {"actor", "card_refs", "reason", "result"} or not result.opposing_incarnations
                or not isinstance(refs, (list, tuple)) or len(refs) != len(result.opposing_incarnations)
                or any(type(v) is not str or not v for v in (*refs, value["reason"], value["actor"]))
                or len(set(refs)) != len(refs) or not result.has_valid_actor(value["actor"])):
            raise ValueError("Invalid multiplayer sacrifice receipt")
        return {**dict(value), "card_refs": list(refs), "result": result.to_dict()}
    strings = {"actor", "card_ref", "reason"}
    if (not isinstance(value, Mapping) or set(value) != strings | {"result"}
            or any(type(value[key]) is not str or not value[key] for key in strings)):
        raise ValueError("Sacrifice life continuation requires its exact movement identity")
    result = GreatestPowerSacrificeLifeResult.from_dict(value["result"])
    if not result.has_valid_actor(value["actor"]):
        if result.sacrificing_player is None:
            raise ValueError("Controller sacrifice life requires the original actor")
        raise ValueError("Targeted sacrifice life requires its resolving or sacrificing player")
    return {**dict(value), "result": result.to_dict()}
