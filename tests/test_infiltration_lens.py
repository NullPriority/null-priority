"""An equipped attacker yields a separate optional draw for each assigned blocker."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


LENS = "Infiltration Lens"
COMMANDER = "Isamaru, Hound of Konda"


class InfiltrationLensTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {COMMANDER, "Grizzly Bears"},
        }
        files = [ROOT / "tests/fixtures/infiltration-lens-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row["name"] in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "infiltration-lens.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(LENS, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_lens_offers_two_separate_choices_for_two_actual_blockers_of_its_attachment(self):
        game = self.session(8193401)
        lens = self.add(game.engine, LENS, zone="hand", ref="lens-equipment")
        wearer = self.add(game.engine, "Grizzly Bears", ref="lens-equipped-attacker")
        other = self.add(game.engine, "Grizzly Bears", ref="lens-other-attacker")
        blockers = [
            self.add(game.engine, "Grizzly Bears", seat="B", ref=f"lens-blocker-{index}")
            for index in range(3)
        ]
        wearer.acquired_control_turn_count = other.acquired_control_turn_count = -1
        self.assert_closed(game, lens)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", lens, reserve={"C": 1})
        self.settle(game)
        self.priority(game, "A")
        equip = next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                     if row["id"].startswith("activate:" + lens.ref + ":"))
        result = game.act("pilot:A", {"action_id": equip["id"], "targets": [wearer.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        self.attack(game, [(wearer, "B"), (other, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        blocks = {blockers[0].ref: wearer.ref, blockers[1].ref: wearer.ref, blockers[2].ref: other.ref}
        result = game.act("pilot:B", {"action_id": "block", "blocks": blocks})
        self.assertTrue(result.ok, result.summary)
        while game.state.pending_decision.kind == "trigger.order":
            refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
            result = game.act(game.pending_principals()[0], {"action_id": "order", "triggers": refs})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, self.trigger_count(game, lens))
        hand = len(game.state.players["A"].zones["hand"])
        for choice, expected in (("decline", hand), ("apply", hand + 2)):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            game = self.replay(game, load=True)
            command = {"action_id": "choose", "choice": choice}
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:B", command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            for seat in "BCD":
                self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
            result = game.act("pilot:A", command)
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(expected, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(0, self.trigger_count(game, lens))
        self.replay(game, load=True)

    def test_lens_requires_equipped_qualifier_and_per_creature_blocking_occurrences(self):
        from quorune.compiler.fixed_public_event_trigger_bindings import _attachment_attack_or_damage_spec

        card = self.db.lookup(LENS, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.kind == "triggered_ability")
        self.assertEqual("creature.becomes_blocked_by", trigger.event)
        for before, after in (("equipped creature", "a creature"), ("blocked by a creature", "blocked")):
            changed = replace(card, oracle_text=card.oracle_text.replace(before, after))
            result = compile_oracle_card(changed, **options)
            self.assertFalse(any(node.template_id == trigger.template_id for face in result.faces for node in face.nodes))
        with patch("quorune.compiler.fixed_public_event_trigger_bindings._attachment_attack_or_damage_spec",
                   side_effect=lambda text: None if "blocked by" in text else _attachment_attack_or_damage_spec(text)):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
