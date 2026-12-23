import scenario_protocol_fixture as scenario
import json
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.return_to_hand_templates import targeted_own_graveyard_return_to_hand_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.graveyard_target_unions import CAPABILITY, mixed_graveyard_target_from_schema
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.targets import target_plan
from scripts.build_test_database import build_fixture_database


class HavenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        rows = json.loads((fixtures / "precons-wave3-cards.json").read_bytes())
        haven, = (c for c in rows["cards"] if c["name"] == "Haven of the Spirit Dragon")
        path = folder / "haven.json"
        path.write_text(json.dumps({"schema_version": 1, "cards": [haven],
            "rulings": [r for r in rows.get("rulings", []) if r["oracle_id"] == haven["oracle_id"]]}))
        db = folder / "haven.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "graveyard-mixed-target-cards.json", path], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Haven", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_pairs_and_withdrawal(self):
        template = targeted_own_graveyard_return_to_hand_effect_template(
            "Return target Dragon creature card or Ugin planeswalker card from your graveyard to your hand.")
        schema = template.target_schema
        group = target_plan(schema).groups[0]
        for kind, subtype, expected in (("creature", "dragon", True), ("planeswalker", "ugin", True),
                ("creature", "ugin", False), ("planeswalker", "dragon", False), ("kindred", "dragon", False)):
            self.assertEqual(expected, group.matches_type_characteristics(
                types={kind}, subtypes={subtype}, supertypes=set()))
        schema["characteristic_forms_any"][0]["subtypes_any"] = ["ugin"]
        with self.assertRaises(ValueError):
            mixed_graveyard_target_from_schema(schema)
        self.assert_requires_capability("acc9c16a-5e72-43bd-87e1-56a16aa892f5", CAPABILITY)

    def test_paid_return(self):
        game = self.session(864510)
        source = self.add(game.engine, "Haven of the Spirit Dragon")
        dragon = "Crystal Dragon // Rob the Hoard"
        own = self.add(game.engine, dragon, zone="graveyard")
        other = self.add(game.engine, dragon, zone="graveyard", seat="B", ref="other-dragon")
        bear = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 2})
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (r for r in rows if r["id"].startswith(f"activate:{source.ref}:")
                  and r.get("target_schema"))
        self.assertEqual({own.ref}, set(offer["target_schema"]["legal_refs"]))
        command = {"action_id": offer["id"], "pay": "auto"}
        for bad in (other, bear):
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", {**command, "targets": [bad.ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {**command, "targets": [own.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[own.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.replay(game, load=True)
