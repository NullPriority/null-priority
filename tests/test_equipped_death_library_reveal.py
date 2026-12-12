import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.equipped_death_reveal import CAPABILITY
from scripts.build_test_database import build_fixture_database


class EquippedDeathLibraryRevealTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "equipped-death-library-reveal.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/equipped-death-library-reveal-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Equipped death creature types", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_pinned_death_trigger_depends_on_the_native_optional_reveal(self):
        record = self.db.lookup("Heirloom Blade", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = (node for node in ir.faces[0].nodes if node.event == "creature.dies")
                self.assertEqual({"field": "attachments", "op": "contains_any", "value": ["$source.ref"]},
                                 node.event_condition)
                self.assertIn(CAPABILITY, node.capability_dependencies)
                with patch("quorune.native_rules.native.is_equipped_death_shared_type_reveal_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_equipped_death_pins_types_until_the_first_match_and_leaves_hidden_cards_private(self):
        for accept in (False, True):
            with self.subTest(accept=accept):
                game = self.session(33280010 + int(accept))
                blade = self.add(game.engine, "Heirloom Blade")
                former = self.add(game.engine, "Goblin Motivator", ref="heirloom-equipped")
                kill = self.add(game.engine, "Murder", zone="hand")
                remove = self.add(game.engine, "Disenchant", seat="C", zone="hand")
                self.add(game.engine, "Plains", seat="C")
                self.add(game.engine, "Wastes", seat="C")
                cards = [self.add(game.engine, name, zone="library", ref=f"heirloom-library-{index}")
                         for index, name in enumerate(("Grizzly Bears", "Goblin Arsonist", "Goblin Motivator"))]
                original_ids = {card.object_id for card in cards}
                library = game.state.players["A"].zones["library"]
                library[:] = [identity for identity in library if identity not in original_ids]
                library.extend(card.object_id for card in reversed(cards))
                self.assert_closed(game, blade)
                self.prepare(game, mana={"C": 2, "B": 2})
                self.checkpoint(game)

                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                equip, = (row for row in rows if row["id"].startswith(f"activate:{blade.ref}:"))
                attached = game.act("pilot:A", {"action_id": equip["id"], "targets": [former.ref], "pay": "auto"})
                self.assertTrue(attached.ok, attached.summary)
                self.resolve_top(game)
                self.assertEqual(former.object_id, game.state.cards[blade.object_id].attached_to)
                self.cast(game, "A", kill, [former.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[former.object_id].zone)
                trigger, = (item for item in game.state.stack if item.source_object_id == blade.object_id)
                self.assertIn("goblin", trigger.context["subtypes"])
                self.cast_for(game, "C", remove, [blade.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[blade.object_id].zone)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                for side in "BCD":
                    packet = json.dumps(game.packet(f"pilot:{side}", full=True))
                    self.assertTrue(all(card.ref not in packet for card in cards))
                choice = {"action_id": "choose", "choice": "apply" if accept else "decline"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", choice).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", choice)
                self.assertTrue(result.ok, result.summary)
                first, match, later = (game.state.cards[card.object_id] for card in cards)
                self.assertEqual("hand" if accept else "library", match.zone)
                result_library = game.state.players["A"].zones["library"]
                if accept:
                    self.assertEqual(first.object_id, result_library[0])
                    self.assertEqual(later.object_id, result_library[-1])
                else:
                    self.assertEqual(tuple(card.object_id for card in reversed(cards)), tuple(result_library[-3:]))
                self.assertNotIn(later.ref, json.dumps(game.packet("pilot:B", full=True)))
                self.replay(game, load=True)
