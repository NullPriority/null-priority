"""Focused B12-w2 live-executed closure tests for CR 700.8a-c and CR 903.9c."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.self_cast_reductions import PartyRoles
from scripts.build_test_database import build_fixture_database


SOURCE = "Hanweir Battlements"
PARTNER = "Hanweir Garrison"
RESULT = "Hanweir, the Writhing Township"


class B12w2MeldCommanderReplacementTests(InheritedNativeFixture, unittest.TestCase):
    """CR 903.9c: designated meld component accepting/declining hand or library replacement."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "b12w2-meld-commander.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [
                fixtures / "bound-effect-program-cards.json",
                fixtures / "hanweir-meld-cards.json",
                fixtures / "composition-commander-cards.json",
                fixtures / "composition-commander-replacement-cards.json",
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Hanweir commander meld",
            [
                DeckEntry(PARTNER, 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            [PARTNER],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _melded_commander_fixture(self, spell_name: str, seed: int):
        game = self.session(seed)
        engine = game.engine
        game.state.config.semantic_policy = "trusted_only"

        commander = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.is_commander
        )
        self.assertEqual(PARTNER, commander.printed_name)
        designation = commander.commander_designation_id
        self.assertIsNotNone(designation)
        self.assert_closed(game, commander)

        # Cast the commander from the command zone onto the battlefield.
        self.prepare(game, mana={"C": 2, "R": 1})
        self.checkpoint(game)
        self.cast(game, "A", commander)
        self.assertIsNone(self.resolve(game))
        commander = game.state.cards[commander.object_id]
        self.assertEqual("battlefield", commander.zone)
        self.assertEqual(1, engine.state.players["A"].commander_casts[commander.oracle_id])

        # Put Hanweir Battlements onto the battlefield and activate its meld ability.
        source = self.add(engine, SOURCE, seat="A")
        spell = self.add(engine, spell_name, seat="C", zone="hand", ref="B12W2_MELD_RETURN")
        self.assert_closed(game, source)
        self.assert_closed(game, spell)

        self.prepare(game, mana={"C": 3, "R": 3})
        self.priority(game, "A")
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        meld_action = next(
            (row for row in legal if row["id"].startswith(f"activate:{source.ref}:") and row["id"].endswith(":ab3")),
            None,
        )
        self.assertIsNotNone(meld_action, f"Missing meld action in {[r['id'] for r in legal]}")
        accepted = game.act("pilot:A", {"action_id": meld_action["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))

        combined = game.state.cards[source.object_id]
        self.assertEqual("battlefield", combined.zone)
        self.assertEqual(RESULT, engine._effective_card_data(combined)["name"])
        self.assertTrue(combined.is_commander)
        self.assertIsNone(combined.commander_designation_id)
        self.assertNotIn(commander.object_id, game.state.cards)

        # Cast Unsummon/Griptide from opponent seat C targeting the melded permanent.
        game.state.players["C"].mana_pool.update({"U": 1, "C": 3})
        self.priority(game, "C")
        self.checkpoint(game)
        self.cast(game, "C", spell, targets=[combined.ref])
        decision = self.resolve(game)
        self.assertEqual("replacement.order", decision.kind)
        self.assertEqual(["pilot:A"], list(game.pending_principals()))

        projected = game.packet("pilot:A", full=True)["decision"]
        offered = next(action for action in projected["legal_actions"] if action["id"] == "choose")
        replacement = next(field for field in offered["form"]["fields"] if field["name"] == "replacement")
        original = "Return to hand" if spell_name == "Unsummon" else "Put into library"
        self.assertEqual(
            {"Move to command zone", original},
            {option["label"] for option in replacement["options"]},
        )
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        return game, source, commander, designation

    def _select_replacement(self, game, *, decline: bool):
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        selected = next(row for row in options if bool(row.get("decline")) is decline)
        before = authoritative_state_hash(game.state)
        for principal in ("pilot:B", "pilot:C"):
            self.assertFalse(game.act(principal, {"action_id": "choose", "replacement": selected["id"]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", {"action_id": "choose", "replacement": selected["id"]})
        self.assertTrue(accepted.ok, accepted.summary)
        return game

    def test_b12w2_903_9c_meld_component_unsummon_accepts_command_zone(self):
        game, source, commander, designation = self._melded_commander_fixture("Unsummon", 903901)
        game = self._select_replacement(game, decline=False)
        self.assertIsNone(self.resolve(game))
        engine = game.engine
        self.assertEqual("command", engine.state.cards[commander.object_id].zone)
        self.assertEqual("hand", engine.state.cards[source.object_id].zone)
        self.assertEqual(designation, engine.state.cards[commander.object_id].commander_designation_id)
        self.assertTrue(engine.state.cards[commander.object_id].is_commander)
        self.assertFalse(engine.state.cards[source.object_id].is_commander)
        self.assertEqual(1, engine.state.players["A"].commander_casts[commander.oracle_id])
        self.replay(game, load=True)

    def test_b12w2_903_9c_meld_component_griptide_accept_and_decline(self):
        # Accept: designated meld commander goes to command zone; other half goes to library.
        game, source, commander, designation = self._melded_commander_fixture("Griptide", 903902)
        game = self._select_replacement(game, decline=False)
        self.assertIsNone(self.resolve(game))
        engine = game.engine
        self.assertEqual("command", engine.state.cards[commander.object_id].zone)
        self.assertEqual(source.object_id, engine.state.players["A"].zones["library"][-1])
        self.assertEqual(designation, engine.state.cards[commander.object_id].commander_designation_id)
        self.assertFalse(engine.state.cards[source.object_id].is_commander)
        self.replay(game, load=True)

        # Decline: owner orders both physical meld cards into library.
        game2, source2, commander2, designation2 = self._melded_commander_fixture("Griptide", 903903)
        game2 = self._select_replacement(game2, decline=True)
        decision = self.resolve(game2)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertEqual(["pilot:A"], list(game2.pending_principals()))
        for seat in "BCD":
            self.assertNotIn(source2.ref, str(game2.packet("pilot:" + seat, full=True).get("decision")))
        game2 = self.replay(game2, load=True)
        accepted = game2.act("pilot:A", {"action_id": "choose", "cards": [source2.ref, commander2.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game2))
        engine2 = game2.engine
        self.assertEqual(
            [source2.object_id, commander2.object_id],
            engine2.state.players["A"].zones["library"][-2:],
        )
        self.assertEqual(designation2, engine2.state.cards[commander2.object_id].commander_designation_id)
        self.assertTrue(engine2.state.cards[commander2.object_id].is_commander)
        self.assertFalse(engine2.state.cards[source2.object_id].is_commander)
        self.replay(game2, load=True)


class B12w2PartyMatchingTests(unittest.TestCase):
    """CR 700.8a-c: automatic party size (0..4), optimal matching, and full party predicate."""

    def test_b12w2_700_8abc_party_count_matching_and_full_party(self):
        # Empty battlefield -> size 0, not full.
        empty = PartyRoles(())
        self.assertEqual(0, empty.size)
        self.assertFalse(empty.full)

        # Greedy pitfall: a Cleric/Rogue paired with a pure Rogue must assign the
        # Cleric/Rogue to Cleric so both creatures count (size 2, not 1).
        greedy_trap = (
            ("flex@1", frozenset(("cleric", "rogue"))),
            ("pure@1", frozenset(("rogue",))),
        )
        self.assertEqual(2, PartyRoles(greedy_trap).size)
        self.assertEqual(2, PartyRoles(greedy_trap[::-1]).size)
        self.assertFalse(PartyRoles(greedy_trap).full)

        # Four distinct compatible creatures including multi-typed -> full party (4).
        full_roster = (
            ("c1@1", frozenset(("cleric", "warrior"))),
            ("c2@1", frozenset(("warrior",))),
            ("c3@1", frozenset(("rogue", "wizard"))),
            ("c4@1", frozenset(("wizard",))),
        )
        party = PartyRoles(full_roster)
        self.assertEqual(4, party.size)
        self.assertTrue(party.full)
        self.assertEqual(4, PartyRoles(full_roster[::-1]).size)

        # Five creatures still cap at 4 (CR 700.8a).
        five_roster = (*full_roster, ("c5@1", frozenset(("cleric", "rogue", "warrior", "wizard"))))
        self.assertEqual(4, PartyRoles(five_roster).size)
        self.assertTrue(PartyRoles(five_roster).full)
