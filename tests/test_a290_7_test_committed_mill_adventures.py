from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_committed_mill_adventures as fixture
from test_committed_mill_adventures import BOOK, MANUAL, STUDY


class RequiredCreatureMillAdventureTests(InheritedNativeFixture, unittest.TestCase):
    cast_named_face = fixture.CommittedMillAdventuresTests.cast_named_face

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "monster-manual.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/monster-manual-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Monster Manual Adventure", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def send(self, game, seat, command, *, valid=True):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", command)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def top_cards(self, game, names, *, seat="A"):
        cards = tuple(self.add(game.engine, name, seat=seat, zone="library", ref=f"manual-{seat}-library-{index}")
                      for index, name in enumerate(names))
        library = game.state.players[seat].zones["library"]
        for card in cards:
            library.remove(card.object_id)
            card.known_to = []
            card.revealed_to = []
        library.extend(card.object_id for card in reversed(cards))
        return cards

    def start(self, game, source, *, mana, other_mana=None):
        self.assert_closed(game, source)
        self.prepare(game, active="A", actor="A", mana=mana)
        game.state.config.semantic_policy = "trusted_only"
        for seat, colors in (other_mana or {}).items():
            game.state.players[seat].mana_pool.update(colors)
        self.checkpoint(game)

    def zone(self, game, card):
        return game.state.cards[card.object_id].zone

    def test_adventurer_draw_is_one_private_card_with_two_name_choices(self):
        from quorune.entry_designations import resolve_entry_card_name

        game = self.session(7160201)
        source, next_card = self.top_cards(game, (MANUAL, "Plains"))
        zones = game.state.players["A"].zones
        before = len(game.state.events)
        hand = list(zones["hand"])
        self.assertEqual([source.object_id], game.engine.draw("A", 1, private=True))
        self.assertEqual(hand + [source.object_id], list(zones["hand"]))
        self.assertEqual(next_card.object_id, zones["library"][-1])
        public, = [e for e in game.state.events[before:] if e.code == "card.draw"]
        private, = [e for e in game.state.events[before:] if e.code == "card.draw.private"]
        self.assertEqual(1, public.details["count"])
        self.assertNotIn("cards", public.details)
        self.assertNotIn("objects", public.details)
        self.assertEqual([source.ref], list(private.details["objects"]))
        self.assertEqual({"A", "analyst"}, set(private.visibility))
        for name in (BOOK, STUDY):
            self.assertEqual(name, resolve_entry_card_name(self.db, name, nonland=True))
            response = {"card_name": name.swapcase()}
            self.assertEqual({name.casefold(): name}, game.engine._semantic_choice_canonical_names(
                response, effect={"op": "choose_card_name"},
            ))
        self.assertEqual({}, game.engine._semantic_choice_canonical_names(
            {"card_name": MANUAL}, effect={"op": "choose_card_name"},
        ))
        with self.assertRaises(ValueError):
            resolve_entry_card_name(self.db, MANUAL, nonland=True)

    def test_card_copy_preserves_inset_provenance_without_exile_permission(self):
        from quorune.adventure import ADVENTURE_PERMISSION, has_adventure_card_face
        from quorune.entry_copy import copiable_oracle_id

        game = self.session(7160202)
        source = self.add(game.engine, MANUAL, zone="hand")
        self.top_cards(game, ("Plains",) * 5)
        self.start(game, source, mana={"C": 2, "G": 1})
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        affordable = [row for row in rows if row.get("card") == source.ref]
        self.assertEqual([(STUDY, "{2}{G}")], [(row["face"], row["cost"]) for row in affordable])
        self.cast_named_face(game, source, STUDY)
        self.assertIsNone(self.resolve(game))
        original = game.state.cards[source.object_id]
        self.assertIn(ADVENTURE_PERMISSION, original.annotations)
        copied = game.engine.create_card_copy("A", original.ref, zone="exile")
        self.assertNotEqual(original.logical_object_id, copied.logical_object_id)
        self.assertEqual("card_copy", copied.object_kind)
        self.assertNotIn(ADVENTURE_PERMISSION, copied.annotations)
        self.assertNotIn(ADVENTURE_PERMISSION, copied.annotations["copy_overrides"])
        record = self.db.by_oracle_id(copiable_oracle_id(copied))
        self.assertTrue(has_adventure_card_face(record))
        normal, alternative = record.faces
        self.assertIn('adventure', alternative['type_line'].casefold())
        self.assertEqual((BOOK, STUDY, "{2}{G}"),
                         (normal["name"], alternative["name"], alternative["mana_cost"]))
        self.assertEqual(BOOK, game.engine._effective_card_data(copied)["name"])

    def test_recast_commit_rechecks_incarnation_and_current_grant_before_payment(self):
        from quorune.adventure import ADVENTURE_PERMISSION
        from quorune.rules.casting import CastProposalError, CastProposalRequest, build_cast_proposal, commit_cast

        game = self.session(7160305)
        source = self.add(game.engine, MANUAL, zone="hand")
        self.top_cards(game, ("Plains",) * 5)
        self.start(game, source, mana={"C": 5, "G": 2})
        self.cast_named_face(game, source, STUDY)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        current = game.state.cards[source.object_id]
        request = CastProposalRequest.from_submission("A", {
            "card": current.ref, "from": "exile", "face": BOOK, "pay": "auto",
        })
        proposal = build_cast_proposal(game.engine, request)
        saved = current.annotations.pop(ADVENTURE_PERMISSION)
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(CastProposalError, "lost its exile permission"):
            commit_cast(game.engine, proposal, request.response())
        self.assertEqual(before, authoritative_state_hash(game.state))
        current.zone_change_counter += 2
        current.annotations[ADVENTURE_PERMISSION] = {**saved, "logical_object_id": current.logical_object_id}
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(CastProposalError, "changed incarnation"):
            commit_cast(game.engine, proposal, request.response())
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_normal_only_recast_rejects_paid_inset_and_stale_view_after_replay(self):
        from quorune.adventure import adventure_cast_permission
        from quorune.rules.casting.face_queries import prospective_cast_card

        game = self.session(7160304)
        source = self.add(game.engine, MANUAL, zone="hand")
        self.top_cards(game, ("Plains",) * 5)
        self.start(game, source, mana={"C": 5, "G": 2})
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        actions = {row["face"]: row["id"] for row in rows if row.get("card") == source.ref}
        self.assertEqual({BOOK, STUDY}, set(actions))
        from quorune.rules.casting import commit

        with patch.object(commit, "collect_trigger_items", wraps=commit.collect_trigger_items) as collected:
            self.cast_named_face(game, source, STUDY)
        cast, = [call.args[2] for call in collected.call_args_list if call.args[1] == "spell.cast"]
        self.assertIs(cast["has_adventure"], True)
        active = game.state.cards[source.object_id]
        spell = game.engine._effective_card_data(active)
        self.assertEqual((STUDY, "{2}{G}", 3), (spell["name"], spell["mana_cost"], spell["mana_value"]))
        self.assertNotIn("artifact", spell["type_line"].casefold())
        self.assertIn("adventure", spell["type_line"].casefold())
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.priority(game, "A")
        physical = game.state.cards[source.object_id]
        self.assertEqual("exile", physical.zone)
        self.assertEqual(BOOK, game.engine._effective_card_data(physical)["name"])
        stale = prospective_cast_card(game.engine, physical, BOOK)
        self.assertTrue(adventure_cast_permission(game.engine, "A", stale))
        for seat in "BCD":
            self.assertFalse(adventure_cast_permission(game.engine, seat, stale))
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        recast, = [row for row in rows if row.get("card") == physical.ref and row.get("action") == "cast"]
        self.assertEqual((BOOK, "exile", "adventure"), (recast["face"], recast["from"], recast["offer_area"]))
        self.send(game, "A", {"action_id": actions[STUDY], "face": STUDY, "pay": "auto"}, valid=False)
        with patch.object(commit, "collect_trigger_items", wraps=commit.collect_trigger_items) as collected:
            self.cast_named_face(game, physical, BOOK)
        cast, = [call.args[2] for call in collected.call_args_list if call.args[1] == "spell.cast"]
        self.assertIs(cast["has_adventure"], True)
        self.assertFalse(adventure_cast_permission(game.engine, "A", stale))
        current = game.engine._effective_card_data(game.state.cards[source.object_id])
        self.assertEqual((BOOK, "{3}{G}", 4), (current["name"], current["mana_cost"], current["mana_value"]))
        self.resolve_top(game)
        self.assertEqual("battlefield", self.zone(game, source))
        self.replay(game, load=True)
