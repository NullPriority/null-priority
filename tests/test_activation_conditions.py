from __future__ import annotations

from types import SimpleNamespace
import unittest

from quorune.abilities import (
    ActivatedAbility,
    ActivationCondition,
    ActivationConditionKind,
)
from fake_query_host_support import RecordingCardHost
from quorune.rules.activation import activation_condition_status


class _Host(RecordingCardHost):
    def __init__(self, type_lines: dict[str, object]) -> None:
        cards = {
            object_id: SimpleNamespace(
                object_id=object_id,
                controller="A",
                phased_out=False,
            )
            for object_id in type_lines
        }
        self._type_lines = type_lines
        state = SimpleNamespace(
            active_player="A",
            turn_sequence=1,
            cards=cards,
            players={
                "A": SimpleNamespace(
                    zones={
                        "battlefield": list(cards),
                        "graveyard": [],
                    },
                    stats={},
                )
            },
        )
        super().__init__(state)

    def _effective_card_data(self, card, *, maximum_layer=None):
        del maximum_layer
        object_id = card if isinstance(card, str) else card.object_id
        return {"type_line": self._type_lines[object_id]}


def _ability(kind: str) -> ActivatedAbility:
    line = f"Activate only if you control two or more {kind}s."
    return ActivatedAbility(
        ability_id="ab1",
        line_index=0,
        oracle_line=f"{{T}}: Add {{C}}. {line}",
        cost_text="{T}",
        effect_text=f"Add {{C}}. {line}",
        zones=("battlefield",),
        mana={},
        activation_conditions=(
            ActivationCondition(
                ActivationConditionKind.CONTROLS_TYPE,
                minimum=2,
                card_type=kind,
            ),
        ),
    )


class ActivationConditionTypeCountTests(unittest.TestCase):
    def test_count_uses_exact_parsed_card_types_not_subtype_substrings(self):
        artifact_host = _Host(
            {
                "real": "Artifact Creature — Construct",
                "false-subtype": "Creature — Artifact",
            }
        )
        self.assertEqual(
            ("unavailable", "requires_2_artifacts"),
            activation_condition_status(
                artifact_host,
                "A",
                _ability("artifact"),
            ),
        )
        artifact_host._type_lines["second-real"] = "Artifact"
        artifact_host.state.cards["second-real"] = SimpleNamespace(
            object_id="second-real",
            controller="A",
            phased_out=False,
        )
        artifact_host.state.players["A"].zones["battlefield"].append(
            "second-real"
        )
        self.assertEqual(
            ("payable", None),
            activation_condition_status(
                artifact_host,
                "A",
                _ability("artifact"),
            ),
        )

        land_host = _Host(
            {"false-subtype": "Creature — Island", "real": "Land"}
        )
        self.assertEqual(
            ("unavailable", "requires_2_lands"),
            activation_condition_status(land_host, "A", _ability("land")),
        )

    def test_malformed_effective_type_line_fails_closed(self):
        host = _Host({"malformed": ["Artifact"], "real": "Artifact"})

        self.assertEqual(
            ("unresolved", "malformed_effective_type_line"),
            activation_condition_status(host, "A", _ability("artifact")),
        )


if __name__ == "__main__":
    unittest.main()
