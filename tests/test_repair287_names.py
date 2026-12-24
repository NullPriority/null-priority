import hashlib
import json
import unittest
from dataclasses import dataclass, replace
from types import SimpleNamespace

from quorune.carddb import ExpansionSymbolReview, PrintingReference
from quorune.characteristic_evaluation import type_parts
from quorune.model import CardInstance
from quorune.state_based_legend_choices import read_state_based_legend_inputs, coordinate_state_based_legend_choices
from quorune.state_based_legend_model import LegendChoicePlan, StateBasedLegendError
from quorune.state_based_replacement_coordination import state_based_replacement_frame
from tests import test_repair284_cards as fixture


@dataclass
class Batch:
    put_in_graveyard: tuple = ()
    destroy: tuple = ()
    detach: tuple = ()


class Names(unittest.TestCase):
    def test_compact_meld_references(self):
        from quorune.carddb import _stored_card_raw

        token = dict(name="Wolf", component="token", uri="token-uri")
        front = dict(id="one", name="First", component="meld_part")
        back = dict(id="two", name="Combined", component="meld_result")
        raw = dict(layout="meld", id="alternate", oracle_text="Flying",
                   all_parts=[dict(front, uri="unused"), back, token])
        self.assertEqual(dict(id="alternate", all_parts=[front, back, token]),
                         _stored_card_raw(raw, False))
        self.assertEqual(raw, _stored_card_raw(raw, True))
        self.assertEqual(dict(all_parts=[token]), _stored_card_raw(dict(raw, layout="normal"), False))

    def test_compact_meld_ambiguity(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from quorune.carddb import CardDatabase, build_card_database
        from quorune.continuous_effects import OracleNameIndex

        parts = [dict(name="First", component=role) for role in ("meld_part", "meld_result")]
        rows = [dict(name="First", oracle_id="1", layout="meld", type_line="Creature", all_parts=parts),
                dict(name="Other", oracle_id="2", type_line="Creature")]
        with TemporaryDirectory() as folder:
            src, rules, path = (Path(folder) / name for name in ("cards", "rules", "db"))
            src.write_bytes("".join(json.dumps(row) + "\n" for row in rows).encode())
            rules.write_bytes(b"")
            pin = hashlib.sha256(src.read_bytes()).hexdigest()
            build_card_database(src, rules, path, expected_oracle_sha256=pin)
            with CardDatabase(path, expected_oracle_sha256=pin) as db:
                with self.assertRaisesRegex(ValueError, "meld"):
                    OracleNameIndex.from_catalog(db)

    def test_repair287_names_Names_overlap(self):
        cards = {key: CardInstance(key, key, key, name, "A", "A", "battlefield")
                 for key, name in zip("abc", ("First", "Bridge", "Second"))}
        data = {key: dict(name=name, type_line="Legendary Artifact")
                for key, name in zip("abc", ("First", "Bridge", "Second"))}
        data["b"]["additional_rules_names"] = ["First", "Second"]
        state = SimpleNamespace(cards=cards, active_player="A", turn_order=["A"], stack=[],
                                phase="main", step="main", turn_sequence=1, legend_rule_choice_version=1,
                                players={"A": SimpleNamespace(zones={"battlefield": list(cards)})})
        host = SimpleNamespace(state=state, active_seats=["A"], apnap_order=lambda: ["A"],
                               _effective_card_data=lambda card: data[card.object_id], _type_parts=type_parts)
        _, groups = read_state_based_legend_inputs(host)
        self.assertEqual(["First", "Second"], [g.name for g in groups])
        plan = LegendChoicePlan(state_based_replacement_frame(host), ("A",), groups)
        self.assertEqual(["a", "b", "c"], [c.ref for c in plan.legal_candidates()])
        for winner, expected in (("a", ("b",)), ("b", ("a", "c")), ("c", ("b",))):
            chosen = LegendChoicePlan.from_dict(plan.choose("A", winner).to_dict())
            self.assertTrue(chosen.complete)
            result = coordinate_state_based_legend_choices(host, Batch(), pending=chosen, groups=groups)
            self.assertEqual(expected, result.put_in_graveyard)
            with self.assertRaises(StateBasedLegendError):
                replace(chosen, kept=(winner, expected[0]))
        raw = plan.to_dict()
        raw["frame"]["battlefield"][1]["rules_names"].remove("First")
        with self.assertRaises(StateBasedLegendError):
            LegendChoicePlan.from_dict(raw)
        cards["b"].face_down = True
        self.assertEqual((), read_state_based_legend_inputs(host)[1])


class Symbols(unittest.TestCase):
    setUp = fixture.Catalog.setUp

    def test_dated(self):
        for released, early, color in (("1997-01-01", True, "black"), ("2020-01-01", False, "gold")):
            raw = dict(id="p", oracle_id="1", set="test", lang="en", rarity="rare",
                       type_line="Artifact", released_at=released)
            data = json.dumps(raw).encode()
            card = replace(self.db.by_oracle_id("1"), raw=raw)
            ref = PrintingReference("p", "1", hashlib.sha256(data).hexdigest(),
                                    ExpansionSymbolReview(color, early, False))
            ref.verify(card, data)
            with self.assertRaises(ValueError):
                replace(ref, symbol=ExpansionSymbolReview("gold" if early else "black",
                                                          not early, False)).verify(card, data)
            with self.assertRaises(ValueError):
                ref.verify(replace(card, raw=dict(raw, released_at="1998-02-01")), data)
