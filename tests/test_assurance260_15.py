"""CR 713.8d and 903.3b. Physical designations survive meld, not copying."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_composition_commander_departure as departure
from quorune.carddb import CardDatabase
from quorune.commander import current_commander_objects
from quorune.commander_zones import commander_hand_library_replacement_effects
from quorune.deck import DeckDefinition, DeckEntry
from quorune.meld_entry import prepare_meld_entry, commit_meld_entry
from quorune.meld_model import MeldPairSpec
from quorune.record import authoritative_state_hash
from quorune.replacement import ReplacementEffect, ReplacementClass
from quorune.replacement.operations import SetField
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.zone_replacements import (
    capture_zone_change_replacement_snapshot, prepare_zone_change_replacement_snapshot,
)
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database
from scripts.compact_ci_dependencies import read_card_fixture


BRUNA = "Bruna, the Fading Light"
GISELA = "Gisela, the Broken Blade"
BRISELA = "Brisela, Voice of Nightmares"


class MeldCommanderTests(InheritedNativeFixture, unittest.TestCase):
    priority = departure.CompositionCommanderDepartureTests.priority
    cast = departure.CompositionCommanderDepartureTests.cast

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        records = read_card_fixture(fixtures / "fixed-target-reanimation-cards.json")
        bruna, = (row for row in records["cards"] if row["name"] == BRUNA)
        # Minimal identity fixtures only. Neither the meld trigger nor the
        # combined face's static abilities are under test here.
        def angel(name, cost, value, power, toughness):
            return dict(bruna, name=name, oracle_id=f"fixture:meld:{value}",
                        mana_cost=cost, cmc=value, power=str(power), toughness=str(toughness),
                        type_line="Legendary Creature — Eldrazi Angel" if name == BRISELA
                        else "Legendary Creature — Angel Horror", oracle_text="", keywords=[])

        support = folder / "angels.json"
        support.write_text(json.dumps({"schema_version": 1, "cards": [
            bruna, angel(GISELA, "{2}{W}{W}", 4, 4, 3), angel(BRISELA, "", 11, 9, 10),
        ], "rulings": []}), encoding="utf8")
        path = folder / "angels.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "composition-commander-replacement-cards.json", support], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()

    def meld(self, designated):
        self.assertIsNotNone(MeldPairSpec.from_names(BRUNA, GISELA, BRISELA))
        self.deck = DeckDefinition("Physical angel", [
            DeckEntry(designated, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [designated])
        game = self.session(713804)
        engine = game.engine
        leader, = current_commander_objects(game.state, "A")
        designation = leader.commander_designation_id
        self.assertTrue(designation)
        sibling = self.add(engine, GISELA if designated == BRUNA else BRUNA,
                           ref="OTHER_ANGEL", zone="exile")
        engine.move_card(leader.object_id, "exile", reason="Meld exile")
        fronts = {c.printed_name: c for c in (game.state.cards[leader.object_id], sibling)}
        anchor = fronts[BRUNA]
        entry = prepare_meld_entry(engine, anchor, fronts[GISELA],
                                   self.db.lookup(BRISELA, fuzzy=False), actor="A")
        self.assertEqual((anchor.ref,), commit_meld_entry(ZoneTransitionOwner(engine), entry,
                                                         reason="Meld both exiled angels"))
        return game, anchor.object_id, leader.object_id, sibling.object_id, designation

    def assert_leader(self, game, oid):
        self.assertEqual([oid], [card.object_id for card in current_commander_objects(game.state, "A")])
        self.assertNotIn(oid, [card.object_id for card in current_commander_objects(game.state, "B")])

    def test_meld_identity_copy_and_owner_only_library_exception_replay(self):
        for designated in (BRUNA, GISELA):
            with self.subTest(designated=designated):
                game, root, leader, other, designation = self.meld(designated)
                combined = game.state.cards[root]
                self.assert_leader(game, root)
                self.assertTrue(combined.permanent_composition.topology.is_commander)
                self.assertEqual((designation,), combined.permanent_composition.topology.commander_designation_ids)
                copy_ref, = game.engine.create_token("B", name="", copy_of=combined.ref)
                spell = self.add(game.engine, "Griptide", seat="C", zone="hand")
                self.priority(game, "C", {"U": 1, "C": 3})
                self.checkpoint(game)
                self.cast(game, "C", spell, targets=[combined.ref])
                self.assertEqual("replacement.order", self.resolve(game).kind)
                game = self.replay(game, load=True)
                self.assert_leader(game, root)
                self.assertEqual(["pilot:A"], list(game.pending_principals()))
                self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                self.assertEqual(2, len(options))
                choice, = (row for row in options if not row.get("decline"))
                action = {"action_id": "choose", "replacement": choice["id"]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:C", action).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", action)
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                for session in (game, self.replay(game, load=True)):
                    self.assert_leader(session, leader)
                    self.assertEqual("command", session.state.cards[leader].zone)
                    self.assertEqual(designation, session.state.cards[leader].commander_designation_id)
                    self.assertEqual(other, session.state.players["A"].zones["library"][-1])
                    self.assertFalse(session.state.cards[other].is_commander)
                    token, = (c for c in session.state.cards.values() if c.ref == copy_ref)
                    self.assertEqual("battlefield", token.zone)
                    self.assertEqual(BRISELA, session.engine._effective_card_data(token)["name"])
                    self.assertFalse(token.is_commander)
                    self.assertIsNone(token.commander_designation_id)
                    self.assertIsNone(token.permanent_composition)

    def test_competing_redirect_to_hand_then_individual_exception_or_decline(self):
        for designated in (BRUNA, GISELA):
            for decline in (True, False):
                with self.subTest(designated=designated, decline=decline):
                    game, root, leader, other, designation = self.meld(designated)
                    snapshot = capture_zone_change_replacement_snapshot(game.engine, ((root, "graveyard"),))
                    subject, = snapshot.subjects
                    # Supply competing typed rules at the captured-event boundary.
                    # Choosing hand also invalidates exile for the other half.
                    redirects = tuple(ReplacementEffect(
                        "send-" + zone, "fixture:" + zone, "zone.change", ReplacementClass.OTHER,
                        {"destination": "graveyard"}, (SetField("destination", zone),),
                    ) for zone in ("hand", "exile"))
                    commands = commander_hand_library_replacement_effects(subject, maximum_destination_changes=1)
                    snapshot = replace(snapshot, effects=(*redirects, *commands))
                    command, = (e.effect_id for e in commands if e.effect_id.endswith(":epoch:1"))
                    selections = ("send-hand", ("decline:" if decline else "") + command)
                    prepared = prepare_zone_change_replacement_snapshot(
                        snapshot, selections=selections, host=game.engine,
                    )[root]
                    self.assertEqual("hand", prepared.destination)
                    self.assert_leader(game, root)
                    ZoneTransitionOwner(game.engine).depart_composition(
                        root, "graveyard", physical_order=(other, leader), chooser="A", actor="C",
                        reason="Competing replacements", prepared_replacement=prepared,
                    )
                    self.assert_leader(game, leader)
                    self.assertEqual("hand", game.state.cards[other].zone)
                    self.assertIsNone(game.state.cards[other].commander_designation_id)
                    self.assertEqual("hand" if decline else "command", game.state.cards[leader].zone)
                    self.assertEqual(designation, game.state.cards[leader].commander_designation_id)
