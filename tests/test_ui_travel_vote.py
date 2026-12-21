"""Travel Through Caradhras cannot issue a vote until its whole spell lowers."""

import json
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardRecord
from quorune.compiler.program_generation import generated_programs
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.draw_library_travel_azor_runtime import (
    TRAVEL_THROUGH_CARADHRAS_EXILE_OP,
    TRAVEL_THROUGH_CARADHRAS_NAME,
    TRAVEL_THROUGH_CARADHRAS_ORACLE_ID,
    TRAVEL_THROUGH_CARADHRAS_VOTE_OP,
)


class TravelVoteTests(InheritedNativeFixture, unittest.TestCase):
    def test_registered_vote_is_blocked_before_issuance_by_exile_sibling(self):
        spec = ROOT / "quorune/compiler/p2_wire_specs/p2_b3_19.json"
        handlers = json.loads(spec.read_text(encoding="utf8"))["handlers"]
        handler, = [row for row in handlers if row["card_name"] == TRAVEL_THROUGH_CARADHRAS_NAME]
        record = CardRecord(
            oracle_id=TRAVEL_THROUGH_CARADHRAS_ORACLE_ID, name=TRAVEL_THROUGH_CARADHRAS_NAME,
            oracle_text="\n".join(node["match"]["exact_material"] for node in handler["nodes"]),
            mana_cost="{5}{G}", mana_value=6, type_line="Sorcery", colors=("G",),
            color_identity=("G",), layout="normal", released_at="2023-06-23",
            keywords=("Council's dilemma",), legalities={"commander": "legal"},
            power=None, toughness=None, loyalty=None, defense=None, produced_mana=(), faces=(), raw={},
        )
        self.assertIn(TRAVEL_THROUGH_CARADHRAS_VOTE_OP, default_semantic_choice_registry().operations)
        nodes = compile_oracle_card(record, capability_registry=self.registry).faces[0].nodes
        self.assertEqual(2, len(nodes))
        self.assertEqual([True, False], [node.lowerable for node in nodes])
        self.assertEqual(TRAVEL_THROUGH_CARADHRAS_EXILE_OP, nodes[1].effects[0]["op"])
        self.assertIn("requires_effect_lowering", nodes[1].runtime_coverage)
        # A missing instruction blocks the whole spell, including its otherwise valid vote.
        self.assertFalse(generated_programs(self.db, record, capability_registry=self.registry))
