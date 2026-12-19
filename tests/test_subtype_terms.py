"""CR 205.3a–f. Exercise the shared parser and real type-layer operations."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from quorune import continuous_native

from quorune.carddb import CardRecord
from quorune.carddb_characteristics import base_card_characteristics
from quorune.characteristic_evaluation import evaluate_card_characteristics, type_parts
from quorune.continuous_effect_model import (
    ContinuousEffect, ContinuousEffectDuration, ContinuousEffectError, ContinuousOperation, Layer,
)
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
from quorune.model import CardInstance
from quorune.rules.borg_entry_setting import characteristics
from quorune.type_subtype_vocabulary import CARD_TYPE_SUBTYPES, correlated_subtypes


class SubtypeTermTests(unittest.TestCase):
    def test_empty_single_multiple_and_compound_terms(self):
        examples = (
            ("Creature", {"creature"}, set()),
            ("Instant — Arcane // Sorcery — Lesson", {"instant", "sorcery"}, {"arcane", "lesson"}),
            ("Creature — Elf", {"creature"}, {"elf"}),
            ("Creature — Elf Wizard", {"creature"}, {"elf", "wizard"}),
            ("Plane — The   Abyss", {"plane"}, {"the abyss"}),
            ("Plane — Bolas’s Meditation Realm", {"plane"}, {"bolas's meditation realm"}),
            ("Kindred Instant — Time    Lord", {"kindred", "instant"}, {"time lord"}),
            ("Creature – Time Lord Doctor", {"creature"}, {"time lord", "doctor"}),
            ("Artifact Creature — Assembly-Worker", {"artifact", "creature"}, {"assembly-worker"}),
        )
        for line, types, terms in examples:
            with self.subTest(line=line):
                self.assertEqual((types, terms, set()), type_parts(line))
                self.assertEqual(terms, correlated_subtypes(terms, types))

    def test_planar_terms_do_not_expand_card_program_admission(self):
        self.assertNotIn("plane", CARD_TYPE_SUBTYPES)
        self.assertEqual({"the abyss"}, correlated_subtypes({"the abyss", "not a plane"}, {"plane"}))
        self.assertEqual({"undercity"}, correlated_subtypes({"undercity", "the abyss"}, {"dungeon"}))

    def test_borg_replaces_creature_terms_only(self):
        base = {"type_line": "Artifact Creature — Communicator Time Lord Golem"}
        changed = characteristics(base)
        self.assertEqual({"communicator", "borg"}, type_parts(changed["type_line"])[1])
        self.assertEqual({"communicator", "time lord", "golem"}, type_parts(base["type_line"])[1])
        self.assertEqual({"heartwood"}, correlated_subtypes({"heartwood", "thomil"}, {"artifact"}))
        self.assertEqual({"thomil"}, correlated_subtypes({"heartwood", "thomil"}, {"planeswalker"}))

    def apply(self, types, subtypes, *operations):
        def state():
            stat = 2 if any(kind.casefold() == "creature" for kind in types) else None
            return CharacteristicState(
                name="Subject", controller="A", card_types=set(types), subtypes=set(subtypes),
                power=stat, toughness=stat,
            )

        effect = ContinuousEffect(
            effect_id="type-change", source_id="subject", layer=Layer.TYPE, sublayer="4", timestamp=1,
            operations=operations, duration=ContinuousEffectDuration.ZONE_OBJECT,
        )
        context = {
            "object_id": "subject", "logical_object_id": "subject@0", "owner": "A", "zone": "battlefield",
        }
        result = evaluate_continuous_effects(state(), (effect,), context=context)
        native = continuous_native.evaluate_static_layers(
            state(), (effect,), context, (), track_temporary_pt=False,
        )
        self.assertIsNotNone(native, "the represented type operations must reach the native evaluator")
        with patch.object(continuous_native, "evaluate_static_layers", return_value=None):
            reference = evaluate_continuous_effects(state(), (effect,), context=context)
        for field in ("card_types", "subtypes"):
            expected = set(reference.characteristics[field])
            self.assertEqual(expected, set(result.characteristics[field]))
            self.assertEqual(expected, set(native.characteristics[field]))
        return {value.casefold() for value in result.characteristics["subtypes"]}

    def test_type_loss_discards_only_unrelated_terms(self):
        for op, values in (("set_types", ["Creature"]), ("remove_types", ["artifact"])):
            with self.subTest(op=op):
                self.assertEqual({"golem"}, self.apply(
                    {"Artifact", "Creature"}, {"Equipment", "Golem"},
                    ContinuousOperation(op, values, field="card_types"),
                ))

    def test_new_november_terms_survive_only_their_correlated_types(self):
        for card_type, term in (("Artifact", "Communicator"), ("Planeswalker", "Thomil"),
                                ("Plane", "The Abyss"), ("Dungeon", "Undercity")):
            with self.subTest(card_type=card_type):
                self.assertEqual({term.casefold()}, self.apply(
                    {card_type, "Creature"}, {"Elf", term},
                    ContinuousOperation("remove_types", ["creature"], field="card_types"),
                ))

    def test_land_subtype_needs_current_land_type(self):
        for operation in ("set_types", "add_types"):
            with self.subTest(operation=operation):
                forest = ContinuousOperation(operation, ["Forest"], field="subtypes")
                self.assertEqual(set(), self.apply({"Creature"}, set(), forest))
                self.assertEqual({"forest"}, self.apply(
                    {"Creature"}, set(),
                    ContinuousOperation("add_types", ["Land"], field="card_types"), forest,
                ))

    def test_reloaded_creature_choice_is_single_and_correlated(self):
        card = CardInstance("test", "A1", "oracle", "Subject", "A", "A", "battlefield")
        card.annotations["chosen_creature_type_adds_subtype"] = True
        base = {"name": "Subject", "type_line": "Creature", "oracle_text": "", "colors": [], "keywords": []}
        for choice in ("Time Lord", "Forest", "Elf Goblin", "Timelord", ""):
            with self.subTest(choice=choice):
                card.annotations["chosen_creature_type"] = choice
                restored = CardInstance.from_dict(card.to_dict())
                before = restored.to_dict()
                if choice == "Time Lord":
                    data = evaluate_card_characteristics(restored, base)
                    self.assertEqual({"time lord"}, type_parts(data["type_line"])[1])
                else:
                    with self.assertRaises(ContinuousEffectError):
                        evaluate_card_characteristics(restored, base)
                self.assertEqual(before, restored.to_dict())

    def test_only_current_oracle_face_supplies_subtypes(self):
        record = CardRecord(
            oracle_id="oracle", name="Front // Back", mana_cost="", mana_value=0,
            type_line="Creature — Elf // Creature — Wolf", oracle_text="", power=None,
            toughness=None, loyalty=None, defense=None, colors=(), color_identity=(), keywords=(),
            produced_mana=(), layout="transform", released_at="2026-11-06", legalities={},
            faces=({"name": "Front", "type_line": "Creature — Elf"},
                   {"name": "Back", "type_line": "Creature — Wolf"}),
            raw={"printed_type_line": "Summon — Legend"},
        )
        card = CardInstance("test", "A1", "oracle", "Front", "A", "A", "battlefield", active_face="Back")
        for current, expected in ((card, "wolf"), (replace(card, zone="graveyard"), "elf")):
            data = base_card_characteristics(current, record, public_zone_front_faces=True)
            self.assertEqual({expected}, type_parts(data["type_line"])[1])
