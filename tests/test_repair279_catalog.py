import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from quorune.ability_fragment_host import AbilityFragmentHostMixin
from quorune.carddb import CardDatabase, build_card_database, file_sha256, supplementary_card
from quorune.carddb_characteristics import (
    base_card_characteristics, choose_rules_name, library_card_rules_names, same_rules_name,
)
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.distinct_public_names import distinct_public_name_count
from quorune.rules.different_name_graveyard_return import (
    chosen_permanents_have_different_names, different_name_limits,
)


class Catalog(unittest.TestCase):
    def catalog(self, *rows):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        source, rulings, path = (Path(directory.name) / part for part in ("cards", "rulings", "db"))
        source.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")
        rulings.write_text("", encoding="utf8")
        pin = file_sha256(source)
        build_card_database(source, rulings, path, expected_oracle_sha256=pin, include_raw=True)
        return self.enterContext(CardDatabase(path, expected_oracle_sha256=pin))

    def test_repair279_catalog_Catalog_wording(self):
        row = dict(layout="normal", name="Wing", type_line="Creature", oracle_text="Flying", keywords=["Flying"])
        db = self.catalog(dict(row, oracle_id="fr", printed_name="Aile", printed_text="Haste"),
                          dict(row, oracle_id="en", printed_name="Wing", printed_text="Flying"))
        a, b = (db.by_oracle_id(key) for key in ("fr", "en"))
        self.assertTrue(same_rules_name(library_card_rules_names(a), library_card_rules_names(b)))
        self.assertIsNone(choose_rules_name(a, "Aile"))
        for record in (a, b):
            face, = compile_oracle_card(record).faces
            self.assertEqual("Flying", face.oracle_text)
            self.assertTrue(face.nodes)
            self.assertNotIn("Haste", repr(face.nodes))

    def test_repair279_catalog_Catalog_roles(self):
        from quorune.deck import _construction_issue

        dungeon = SimpleNamespace(layout="dungeon", type_line="Dungeon", faces=[])
        self.assertTrue(supplementary_card(dungeon))
        self.assertFalse(supplementary_card(dungeon, allow_dungeon=True))
        for line, special in (("Plane — Arkhos", True), ("Artifact — Attraction", True),
                              ("Creature — Wizard", False)):
            card = SimpleNamespace(name="Form", layout="normal", type_line=line, faces=[])
            self.assertEqual(special, supplementary_card(card))
            self.assertIsNone(_construction_issue(card, supplemental=special))
            self.assertIsNotNone(_construction_issue(card, supplemental=not special))

    def test_repair279_catalog_Catalog_spell_copy(self):
        core = dict(name="Wing", mana_cost="{W}", type_line="Creature", color_indicator=["W"],
                    oracle_text="Flying", power="1", toughness="1", hand_modifier=1,
                    life_modifier=2, loyalty="3", defense="4")
        physical = dict(illustration="x", expansion_symbol="x", illustration_credit="x",
                        legal_text="x", collector_number="x", security_stamp="x",
                        printed_text="Haste", foil=True, copyright_notice="x")

        class Host(AbilityFragmentHostMixin):
            def _copyable_characteristics(self, card):
                return card.annotations["copy_overrides"]

        card = SimpleNamespace(annotations={"copy_overrides": dict(core, **physical)})
        copy = Host()._spell_copy_characteristics(card)
        self.assertEqual(core, copy)
        copy["color_indicator"].clear()
        self.assertEqual(["W"], Host()._spell_copy_characteristics(card)["color_indicator"])

    def test_conflicts(self):
        names = (("A", ("Wing", "Sky")), ("B", ("wing",)), ("C", (" ",)), ("D", ("Sea",)))
        self.assertEqual(2, distinct_public_name_count(values for _, values in names))
        self.assertFalse(chosen_permanents_have_different_names(names[:2]))
        self.assertTrue(chosen_permanents_have_different_names(names[1::2]))
        self.assertFalse(chosen_permanents_have_different_names(names[2:]))
        limits = different_name_limits(names)
        self.assertIn({"refs": ["A", "B"], "maximum": 1}, limits)
        self.assertIn({"refs": ["C", "D"], "maximum": 1}, limits)

    def test_halves(self):
        row = dict(name="Wing // Sky", oracle_id="split", layout="split", type_line="Instant",
                   card_faces=[dict(name="Wing", type_line="Instant", oracle_text="Draw a card."),
                               dict(name="Sky", type_line="Sorcery", oracle_text="Gain 2 life.")])
        record = self.catalog(row).by_oracle_id("split")
        self.assertEqual("Instant // Sorcery", record.type_line)
        for label in ("Wing", "Sky"):
            self.assertEqual(label, choose_rules_name(record, label.lower()))
            self.assertTrue(same_rules_name((label,), library_card_rules_names(record)))
        self.assertIsNone(choose_rules_name(record, record.name))
        from dataclasses import replace

        stale = replace(record, type_line="Instant", oracle_text="Draw a card.")
        card = CardInstance(object_id="o", ref="o", oracle_id="split", printed_name=row["name"],
                            owner="A", controller="A", zone="graveyard")
        view = base_card_characteristics(card, stale)
        self.assertEqual("Instant // Sorcery", view["type_line"])
        self.assertEqual("Draw a card.\nGain 2 life.", view["executable_oracle_text"])
