"""Public reveal of six, optional destinations and owner-ordered graveyard."""
from quorune.rules.capabilities import read_capability_registry_document
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_library_selection_templates import fixed_library_selection_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_selection_capability_shapes import REVEALED_PERMANENT_COUNTER_CAPABILITY
from scripts.build_test_database import build_fixture_database


ENTRY = "b8add484-8ed1-4a1c-aff9-dec65d60e4b1"
HAND = "fadfbceb-4392-4e7e-be29-cbf372135d16"


class TopSixGraveyardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        control = root / "control.json"
        control.write_text(json.dumps({
            "schema_version": 1, "fixture_kind": "public_exact-list_card_data",
            "source": "Reveal selection control", "rulings": [], "cards": [{
                "name": "Generic Revealed Enchantment", "type_line": "Enchantment", "oracle_text": "",
                "oracle_id": "00000000-0000-4000-8000-000000006748", "mana_cost": "{G}", "cmc": 1,
                "colors": ["G"], "color_identity": ["G"], "keywords": [], "layout": "normal",
                "legalities": {"commander": "legal"}, "released_at": "2024-11-15",
            }],
        }), encoding="utf-8")
        database = root / "top-six.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/precons-wave2-cards.json", control], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Reveal six", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _start(self, oracle, *, short=False):
        game = self.session(674801)
        spell = self.add(game.engine, self.db.by_oracle_id(oracle).name, zone="hand")
        names = ["Generic Bound Body", "Generic Bound Growth"] + ["Generic Revealed Enchantment"] * 5
        if short:
            for object_id in tuple(game.state.players["A"].zones["library"]):
                game.engine.move_card(object_id, "exile", log=False)
            names = names[:3]
        cards = [self.add(game.engine, name, zone="library", ref=f"top-six:{i}") for i, name in enumerate(names)]
        for card in reversed(cards):
            game.engine.move_card(card.object_id, "library", position="top", log=False)
        self.assert_closed(game, spell)
        self.prepare(game, mana={"G": 6 if oracle == ENTRY else 3})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        for card in cards[:6]:
            self.assertTrue(set("ABCD") <= set(game.state.cards[card.object_id].known_to))
        if not short:
            self.assertNotIn("B", game.state.cards[cards[6].object_id].known_to)
        return game, cards

    def _choose(self, game, cards):
        result = game.act("pilot:A", {"action_id": "choose", "cards": cards})
        self.assertTrue(result.ok, result.summary)

    def _finish(self, game, cards, chosen):
        rest = list(reversed([card for card in cards if card not in chosen]))
        self._choose(game, {"hand": [card.ref for card in chosen], "graveyard": [card.ref for card in rest]})
        for card in chosen:
            self.assertEqual("hand", game.state.cards[card.object_id].zone)
        ids = {card.object_id for card in rest}
        arrived = [key for key in reversed(game.state.players["A"].zones["graveyard"]) if key in ids]
        self.assertEqual([card.object_id for card in rest], arrived)

    def test_topsix_normal_action(self):
        for oracle in (ENTRY, HAND):
            game, cards = self._start(oracle)
            if oracle == ENTRY:
                self._choose(game, [cards[0].ref])
                entered = game.state.cards[cards[0].object_id]
                self.assertEqual("battlefield", entered.zone)
                self.assertEqual(1, entered.counters.get("indestructible"))
                self.assertFalse(entered.tapped)
                self._finish(game, cards[1:6], [cards[2]])
            else:
                self._finish(game, cards[:6], cards[2:5])
            self.assertEqual("library", game.state.cards[cards[6].object_id].zone)
            self.replay(game, load=True)

    def _reject(self, game, seat, cards):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, {"action_id": "choose", "cards": cards}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_topsix_rejection(self):
        for oracle in (ENTRY, HAND):
            game, cards = self._start(oracle)
            refs = [card.ref for card in cards]
            if oracle == ENTRY:
                self._reject(game, "B", [refs[0]])
                self._reject(game, "A", [refs[1]])
                self._reject(game, "A", [refs[6]])
                self._choose(game, [refs[0]])
                self._reject(game, "A", {"hand": [refs[0]], "graveyard": refs[1:6]})
                self._reject(game, "A", {"hand": [refs[1]], "graveyard": refs[2:6]})
            else:
                self._reject(game, "B", {"hand": [], "graveyard": refs[:6]})
                self._reject(game, "A", {"hand": refs[2:6], "graveyard": refs[:2]})
                self._reject(game, "A", {"hand": refs[:1], "graveyard": refs[1:6]})
                self._reject(game, "A", {"hand": [refs[2]], "graveyard": refs[:5]})

    def test_topsix_reordered_window_rejected(self):
        game, cards = self._start(ENTRY)
        library = game.state.players["A"].zones["library"]
        i, j = (library.index(card.object_id) for card in cards[2:4])
        library[i], library[j] = library[j], library[i]
        self._reject(game, "A", [cards[0].ref])

    def test_topsix_rollback_replay(self):
        for oracle in (ENTRY, HAND):
            game, cards = self._start(oracle, short=True)
            if oracle == ENTRY:
                self._choose(game, [])
            self._reject(game, "A", {"hand": [], "graveyard": [cards[1].ref]})
            game = self.replay(game, load=True)
            self._finish(game, cards, [])
            self.replay(game, load=True)

    def test_topsix_withdrawal(self):
        self.assert_requires_top_six_capability(ENTRY, REVEALED_PERMANENT_COUNTER_CAPABILITY)
        self.assert_requires_top_six_capability(ENTRY, "counter.producer.effect_entry")
        self.assert_requires_top_six_capability(HAND, "library.select.fixed_controller")

    def test_topsix_native_parity(self):
        for oracle, role in ((ENTRY, "permanent_entry_then_hand"), (HAND, "enchantment_hand")):
            text = self.db.by_oracle_id(oracle).oracle_text
            self.assertIsNotNone(fixed_library_selection_effect_template(text))
            self.assertEqual(role, native.native_top_six_graveyard(text))
            near = text.replace("Reveal", "Look at")
            self.assertIsNone(native.native_top_six_graveyard(near))
            self.assertIsNone(fixed_library_selection_effect_template(near))
        self.assertEqual([(0, 0), (0, 1)], native.native_revealed_land_hand_pairs([(True, True, True)]))

    def test_topsix_mutation(self):
        with patch.object(native, "native_top_six_graveyard", return_value=None):
            self.assert_mutation_detected(type(self)("test_topsix_native_parity"))

    def assert_requires_top_six_capability(self, oracle_id, capability):
        """Check exact compilation, then block just the named capability and recompile."""
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry

        record = self.db.by_oracle_id(oracle_id)
        exact = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertIn(capability, {key for face in exact.faces for node in face.nodes
                                   for key in node.capability_closure})
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        entry = next(row for row in raw["capabilities"] if row["id"] == capability)
        entry.update(status="blocked", blockers=["Test withdraws reviewed authority"])
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record, capability_registry=withheld, capability_profile="commander_review")
        self.assertNotEqual("exact", denied.status, (record.name, capability))
        self.assertTrue(any("status:" + capability + ":blocked" in b for r in denied.material_residuals for b in r.blockers))
        return exact
