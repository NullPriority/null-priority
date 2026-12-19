from dataclasses import replace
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


class PaidSacrificeCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "paid-sacrifice-copy.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/paid-sacrifice-copy-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Paid sacrifice copy", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def game(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, "Plumb the Forbidden", zone="hand")
        self.assert_closed(game, spell)
        return game, spell

    def extus_entry(self, seed):
        name = "Extus, Oriq Overlord // Awaken the Blood Avatar"
        self.deck = DeckDefinition("Physical commander entry", [
            DeckEntry(name, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [name])
        game = self.session(seed)
        card = game.state.cards[game.state.players["B"].zones["command"][0]]
        self.assertTrue(card.commander_designation_id)
        return game, card

    def test_commander_default_front_and_prohibited_exile_back(self):
        from quorune.commander import current_commander_objects
        from quorune.linked_exile_return import owner_front_return_entries

        game, card = self.extus_entry(7121101)
        engine = game.engine
        physical = card.object_id, card.ref, card.commander_designation_id
        engine.move_card(card.object_id, "exile", log=False)
        previous = card.logical_object_id
        before = authoritative_state_hash(game.state)
        engine.move_card(card.object_id, "battlefield", controller="A", putting_player="A",
                         enter_face="Awaken the Blood Avatar", log=False, semantic_events=True)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(((card,), {card.object_id: "Extus, Oriq Overlord"}),
                         owner_front_return_entries(engine, (card,)))
        engine.move_card(card.object_id, "battlefield", controller="A", putting_player="A",
                         log=False, semantic_events=True)
        self.assertEqual(("battlefield", "Extus, Oriq Overlord", "A", "B"),
                         (card.zone, card.active_face, card.controller, card.owner))
        self.assertEqual(physical, (card.object_id, card.ref, card.commander_designation_id))
        self.assertNotEqual(previous, card.logical_object_id)
        self.assertEqual([card], list(current_commander_objects(game.state, "B")))

    def test_spell_back_redirects_before_resolving_entry_replacements(self):
        from quorune.commander import current_commander_objects
        from quorune.entry_counter_coordination import prepare_resolving_entry_replacement
        from quorune.errors import GameRuleError
        from quorune.model import StackItem
        from quorune.stack_resolution import complete_stack_resolution

        for kind in ("Sorcery", "Instant"):
            with self.subTest(kind=kind):
                game, card = self.extus_entry(7121102)
                engine = game.engine
                record = engine.card_record(card)
                front, back = record.faces
                self.assertEqual("Sorcery", back["type_line"])
                # Keep the physical front on the stack. The instruction specifically
                # requests the opposite face, as in CR 701.27j and 701.28h.
                engine._remove_from_zone(card)
                engine._reset_zone_change(card, "stack")
                card.zone, card.controller, card.active_face = "stack", "A", front["name"]
                item = StackItem("dfc-stack", "dfc-spell", "spell", "A", front["name"],
                                 card_object_id=card.object_id, chosen_face=back["name"],
                                 default_destination="battlefield", visibility=list(engine.seats))
                game.state.stack.append(item)
                identity = card.logical_object_id
                counter = card.zone_change_counter
                designation = card.commander_designation_id
                original = engine.card_record
                # Only the Instant control varies the printed destination type.
                def read(value):
                    result = original(value)
                    if kind == "Instant" and result is not None and result.oracle_id == record.oracle_id:
                        return replace(result, faces=(front, dict(back, type_line=kind)))
                    return result

                with patch.object(engine, "card_record", side_effect=read):
                    prepared = prepare_resolving_entry_replacement(
                        engine, item=item, destination="battlefield", note="face instruction",
                        instruction_pointer=0, selections=(), error_type=GameRuleError,
                    )
                    self.assertFalse(prepared.suspended)
                    self.assertEqual("graveyard", prepared.destination)
                    self.assertEqual("graveyard", prepared.replacement.destination)
                    self.assertEqual(("stack", identity), (card.zone, card.logical_object_id))
                    complete_stack_resolution(engine, item=item, destination=prepared.destination,
                                              prepared_replacement=prepared.replacement)
                self.assertFalse(game.state.stack)
                self.assertEqual(("graveyard", "B", None), (card.zone, card.owner, card.active_face))
                self.assertEqual(counter + 1, card.zone_change_counter)
                self.assertNotEqual(identity, card.logical_object_id)
                self.assertEqual(designation, card.commander_designation_id)
                self.assertEqual([card], list(current_commander_objects(game.state, "B")))
                for seat in engine.seats:
                    zones = game.state.players[seat].zones
                    self.assertEqual(int(seat == "B"), zones["graveyard"].count(card.object_id))
                    self.assertNotIn(card.object_id, zones["battlefield"])
