from dataclasses import replace
import unittest

from quorune.oracle_ir import compile_oracle_card
from quorune.entry_designations import ENTRY_DESIGNATION_HANDLER_ID, resolve_entry_card_name
from quorune.carddb_characteristics import same_rules_name


class Names(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_entry_card_name_static_restrictions import EntryCardNameStaticRestrictionsTests
        from test_faction_entry_trigger import FactionEntryTriggerTests

        class Catalog(EntryCardNameStaticRestrictionsTests):
            pass

        class Factions(FactionEntryTriggerTests):
            pass

        for fixture in (Catalog, Factions):
            fixture.setUpClass()
            cls.addClassCleanup(fixture.tearDownClass)
        cls.catalog = Catalog()
        cls.factions = Factions()

    def test_anchor_groups(self):
        fixture = self.factions
        for name in ("Struggle for Project Purity", "Outpost Siege", "Frostcliff Siege"):
            card = fixture.db.lookup(name, fuzzy=False)
            lines = card.oracle_text.splitlines()
            for material in (lines, lines[:1], lines[:2], [lines[0], lines[1], lines[1]]):
                with self.subTest(name=name, lines=material):
                    ir = compile_oracle_card(
                        replace(card, oracle_text="\n".join(material)),
                        capability_registry=fixture.registry, capability_profile="commander_review",
                    )
                    writers = [h for n in ir.faces[0].nodes for h in n.handlers
                               if h.get("handler_id") == ENTRY_DESIGNATION_HANDLER_ID]
                    self.assertEqual(int(material == lines), len(writers))
                    if material != lines:
                        self.assertNotEqual("exact", ir.status)

    def test_restricted_faces(self):
        for name, trait in (("Stabwhisker the Odious", "legendary"),
                            ("Zoological Study", "sorcery"), ("Charring Bite", "sorcery"),
                            ("Pest Friend", "sorcery")):
            record = self.catalog.db.lookup(name, fuzzy=False, nameable_only=True)
            self.assertEqual(name, resolve_entry_card_name(
                self.catalog.db, name, nonland=True, required_types=(trait,)))
            for malformed in (trait if trait == "legendary" else "Unknown " + trait, "Unknown"):
                faces = tuple(dict(face, type_line=malformed) if face["name"] == name else face
                              for face in record.faces)
                from unittest.mock import patch
                with patch.object(type(self.catalog.db), "lookup", return_value=replace(record, faces=faces)):
                    with self.assertRaises(ValueError):
                        resolve_entry_card_name(self.catalog.db, name, nonland=True, required_types=(trait,))

    def test_reviewed_name(self):
        self.catalog.programs("Meddling Mage")
        alias = "Rick, Steadfast Leader"
        name = resolve_entry_card_name(self.catalog.db, alias, nonland=True)
        self.assertEqual("Greymond, Avacyn's Stalwart", name)
        self.assertTrue(same_rules_name((name,), (alias,)))
        self.assertFalse(same_rules_name((name,), (alias + "s",)))

    def test_ambiguous_entry_identity(self):
        from quorune.replacement_decisions import ReplacementContinuation, _bind_entry_card_name_choice
        from quorune.record import authoritative_state_hash

        f = self.catalog
        game = f.session(2816072)
        source = f.add(game.engine, "Meddling Mage", zone="hand")
        f.assert_closed(game, source)
        f.prepare(game, mana={"W": 1, "U": 1})
        f.checkpoint(game)
        f.cast_for(game, "A", source)
        pending = f.resolve(game)
        effects = ReplacementContinuation.from_dict(pending.continuation).effects
        selected, = game.packet("pilot:A", full=True)["decision"]["ctx"]["card_name_choices"]
        before = authoritative_state_hash(game.state)
        response = {"card_name": "Rick, Steadfast Leader"}
        bound = _bind_entry_card_name_choice(game.engine, effects, response, selected, error_type=ValueError)
        self.assertEqual("Greymond, Avacyn's Stalwart", bound["card_name"])
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            _bind_entry_card_name_choice(game.engine, effects + effects, response, selected, error_type=ValueError)
        self.assertEqual(before, authoritative_state_hash(game.state))
