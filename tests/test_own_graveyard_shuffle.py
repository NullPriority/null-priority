"""Native self-exile activation and the selected-target shuffle boundary."""
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.library_order_model import OWN_GRAVEYARD_SHUFFLE_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


NAME = "Perpetual Timepiece"
FIXTURE = ROOT / "tests/fixtures/own-graveyard-shuffle-cards.json"


class OwnGraveyardShuffleTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "own-graveyard-shuffle.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", FIXTURE,
                                ROOT / "tests/fixtures/spell-creature-graveyard-shuffle.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Own graveyard targets", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def world(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, NAME, ref="timepiece")
        self.assert_closed(game, source)
        return game, source

    def start(self, game):
        self.prepare(game, mana={"C": 2})
        game.state.players["B"].mana_pool.update({"B": 1, "G": 1, "U": 1})
        self.checkpoint(game)

    def act(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def offer(self, game, source, *, targeted):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        row, = [row for row in actions if row["id"].startswith("activate:" + source.ref + ":")
                and bool(row.get("target_schema")) == targeted]
        return row

    def announce_shuffle(self, game, source, targets, *, illegal_targets=()):
        row = self.offer(game, source, targeted=True)
        command = {"action_id": row["id"], "pay": "auto", "targets": list(targets)}
        for bad_set in illegal_targets:
            self.reject(game, "A", {**command, "targets": list(bad_set)})
            self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.reject(game, "D", command)
        self.act(game, "A", command)
        pending, = game.state.stack
        self.assertEqual(list(targets), pending.targets)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        return pending

    def shuffle_count(self, game):
        return game.state.players["A"].stats.get("shuffle_count", 0)

    def test_creature_shuffle_excludes_other_types_owners_and_edges(self):
        from quorune.compiler.fixed_top_order_templates import _graveyard_library_order_template

        text = "Shuffle any number of target creature cards from your graveyard into your library."
        _, effects, schema, _ = _graveyard_library_order_template(text)
        self.assertEqual("shuffle", effects[0]["position"])
        self.assertEqual("own", effects[0]["scope"])
        self.assertEqual("any_number", schema["count_parameter"]["parameter"])
        for invalid in (text.replace("creature", "artifact"), text.replace("your graveyard", "a graveyard"),
                        text.replace("any number of", "up to two"), text + " Draw a card."):
            self.assertIsNone(_graveyard_library_order_template(invalid))

    def test_actual_creature_shuffle_revalidates_only_owned_creature_cards(self):
        # CR 115.3 and 608.2b. A legal survivor still moves when a second target leaves.
        for name in ("Renewing Touch", "Piper's Melody"):
            with self.subTest(name=name):
                game = self.session(7012407)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, name, zone="hand")
                keeper = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="kept-bear")
                stale = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="exiled-bear")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="foreign-bear")
                land = self.add(game.engine, "Forest", zone="graveyard")
                exile = self.add(game.engine, "Cremate", seat="B", zone="hand")
                self.assert_closed(game, source)
                self.assert_closed(game, exile)
                self.prepare(game, mana={"G": 1})
                game.state.players["B"].mana_pool["B"] = 1
                self.checkpoint(game)
                command = {"action_id": self.action(game, "A", source)["id"], "pay": "auto"}
                for bad in ([foreign.ref], [land.ref], [keeper.ref, keeper.ref]):
                    self.reject(game, "A", {**command, "targets": bad})
                before = self.shuffle_count(game)
                self.cast_for(game, "A", source, [keeper.ref, stale.ref])
                self.cast_for(game, "B", exile, [stale.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before + 1, self.shuffle_count(game))
                self.assertIn(keeper.object_id, game.state.players["A"].zones["library"])
                self.assertEqual("exile", game.state.cards[stale.object_id].zone)
                for card in (land, foreign):
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                self.assertNotIn(keeper.ref, json.dumps(game.packet("pilot:C", full=True)["state"]))
                self.replay(game, load=True)

    def test_actual_creature_shuffle_accepts_an_empty_announcement(self):
        game = self.session(7012408)
        source = self.add(game.engine, "Renewing Touch", zone="hand")
        self.prepare(game, mana={"G": 1})
        self.checkpoint(game)
        before = self.shuffle_count(game)
        original = tuple(game.state.players["A"].zones["library"])
        self.cast_for(game, "A", source, [])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, self.shuffle_count(game))
        self.assertCountEqual(original, game.state.players["A"].zones["library"])
        self.replay(game, load=True)

    def test_native_mill_and_mixed_stale_and_live_targets_shuffle_once(self):
        game, source = self.world(7012401)
        keeper = self.add(game.engine, "Grizzly Bears", zone="library", ref="timepiece-milled-bear")
        stale = self.add(game.engine, "Forest", zone="library", ref="timepiece-milled-forest")
        other = self.add(game.engine, "Island", seat="C", zone="graveyard", ref="foreign-graveyard-island")
        revival = self.add(game.engine, "Noxious Revival", seat="B", zone="hand")
        rescour = self.add(game.engine, "Thought Scour", seat="B", zone="hand")
        secret = self.add(game.engine, "Wastes", seat="D", zone="hand", ref="timepiece-private-hand")
        for card in (revival, rescour):
            self.assert_closed(game, card)
        self.start(game)
        self.assertEqual({keeper.object_id, stale.object_id}, set(game.state.players["A"].zones["library"][-2:]))
        row = self.offer(game, source, targeted=False)
        self.act(game, "A", {"action_id": row["id"]})
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual("graveyard", game.state.cards[keeper.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[stale.object_id].zone)
        stale_identity = game.state.cards[stale.object_id].logical_object_id
        shuffle_before = self.shuffle_count(game)
        self.announce_shuffle(game, source, [keeper.ref, stale.ref], illegal_targets=(
            (keeper.ref, other.ref), (keeper.ref, keeper.ref),
        ))
        self.assertEqual(shuffle_before, self.shuffle_count(game))
        self.priority(game, "B")
        revival_offer = self.action(game, "B", revival)
        green, = (option for option in revival_offer["cost_options"] if option["requirements"]["G"] == 1)
        self.act(game, "B", {"action_id": revival_offer["id"], "cost_option": green["id"],
                             "targets": [stale.ref], "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual("library", game.state.cards[stale.object_id].zone)
        self.cast_for(game, "B", rescour, ["A"])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[stale.object_id].zone)
        self.assertNotEqual(stale_identity, game.state.cards[stale.object_id].logical_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(shuffle_before + 1, self.shuffle_count(game))
        self.assertEqual("library", game.state.cards[keeper.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[stale.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertTrue(any(e.code == "target.illegal" and e.details.get("target") == stale.ref
                            for e in game.state.events))
        for principal in ("pilot:B", "pilot:C", "spectator"):
            projected = game.packet(principal, full=True)
            self.assertNotIn(keeper.ref, json.dumps(projected["state"]))
            self.assertNotIn(secret.ref, json.dumps(projected))
        self.replay(game, load=True)

    def test_no_announced_targets_still_shuffles_the_library(self):
        for with_legal_target in (False, True):
            with self.subTest(with_legal_target=with_legal_target):
                self._assert_zero_target_shuffle(with_legal_target)

    def _assert_zero_target_shuffle(self, with_legal_target):
        game, source = self.world(7012402 + with_legal_target)
        decoy = self.add(game.engine, "Grizzly Bears", zone="graveyard") if with_legal_target else None
        self.start(game)
        original = tuple(game.state.players["A"].zones["library"])
        other = {seat: tuple(game.state.players[seat].zones["library"]) for seat in "BCD"}
        before = self.shuffle_count(game)
        self.announce_shuffle(game, source, [])
        self.assertEqual(before, self.shuffle_count(game))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, self.shuffle_count(game))
        result = game.state.players["A"].zones["library"]
        self.assertCountEqual(original, result)
        self.assertNotEqual(original, tuple(result))
        self.assertEqual(other, {seat: tuple(game.state.players[seat].zones["library"]) for seat in "BCD"})
        if decoy is not None:
            self.assertEqual("graveyard", game.state.cards[decoy.object_id].zone)
        self.replay(game, load=True)

    def test_all_announced_targets_illegal_stops_before_shuffle_but_cost_stays_paid(self):
        game, source = self.world(7012403)
        owned = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        cremation = self.add(game.engine, "Cremate", seat="B", zone="hand")
        self.assert_closed(game, cremation)
        self.start(game)
        original = tuple(game.state.players["A"].zones["library"])
        before = self.shuffle_count(game)
        self.announce_shuffle(game, source, [owned.ref])
        self.cast_for(game, "B", cremation, [owned.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual("exile", game.state.cards[owned.object_id].zone)
        self.assertEqual(before, self.shuffle_count(game))
        self.assertEqual(original, tuple(game.state.players["A"].zones["library"]))
        self.assertTrue(any(e.code == "target.illegal" and e.details.get("target") == owned.ref
                            for e in game.state.events))
        self.replay(game, load=True)

    def test_omitting_the_zero_target_shuffle_is_killed_by_the_native_command(self):
        from quorune.semantic_choices import fixed_top_order
        original = fixed_top_order._shuffle_graveyard_targets

        def omit_empty(effect, parent, refs):
            prepared = original(effect, parent, refs)
            return prepared if refs else replace(prepared, preparation_intents=())

        with patch.object(fixed_top_order, "_shuffle_graveyard_targets", side_effect=omit_empty):
            with self.assertRaisesRegex(AssertionError, "1 != 0"):
                self._assert_zero_target_shuffle(False)

    def test_withdrawing_the_exact_shuffle_result_preserves_printed_mill(self):
        card = self.db.lookup(NAME)
        original = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual([True, True], [node.exact for node in original.faces[0].nodes])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for row in raw["capabilities"]:
            if row["id"] == OWN_GRAVEYARD_SHUFFLE_CAPABILITY:
                row.update(status="blocked", blockers=["withheld own-graveyard shuffle authority"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        partial = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual([True, False], [node.exact for node in partial.faces[0].nodes])
