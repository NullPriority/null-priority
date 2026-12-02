"""Printed Pilot tokens share an exact typed Crew or Crew-and-Saddle contribution."""

from ..ability_fragment_primitives import CrewPowerBonusSpec
from ..ability_fragments import ability_fragment_to_dict


def pilot_token_effect(quantity, *, saddle_mounts, controller="$controller"):
    bonus = CrewPowerBonusSpec(2, schema_version=2 if saddle_mounts else 1, saddle_mounts=saddle_mounts)
    return {
        "op": "create_token", "controller": controller, "quantity": quantity, "name": "Pilot Token",
        "characteristics": {
            "type_line": "Token Creature — Pilot", "literal_token_name_version": 1,
            "power": "1", "toughness": "1", "colors": [],
            "ability_fragments": [ability_fragment_to_dict(bonus)],
        },
    }
