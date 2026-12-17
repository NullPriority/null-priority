"""CR 205–213, 709 and 710 at characteristic and announcement boundaries."""

from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_activated_self_transform as transforms
import test_fuse_rules as fuse
import test_layer_boundaries as layers
from quorune.abilities import parse_activated_abilities
from quorune.carddb_characteristics import base_card_characteristics
from quorune.characteristic_evaluation import (
    _base_characteristic_state, render_layered_type_line, type_parts,
)
from quorune.compiler import oracle_source_text as source
from quorune.rules.casting.public_conditions import legendary_spell_cast_is_legal
from quorune.rules.copied_flip_faces import FLIPPED_STATUS
from quorune.type_subtype_vocabulary import (
    CARD_SUPERTYPES, CARD_TYPE_SUBTYPES, correlated_subtypes,
)


class CharacteristicBoundaryTests(unittest.TestCase):
    def fixture(self, case):
        class LocalCase(case):
            pass

        LocalCase.setUpClass()
        self.addCleanup(LocalCase.tearDownClass)
        return LocalCase()

    def test_siege_is_the_only_battle_subtype(self):
        self.assertEqual({"siege"}, CARD_TYPE_SUBTYPES["battle"])
        terms = {"siege", "undercity", "room", "wizard"}
        self.assertEqual({"siege"}, correlated_subtypes(terms, {"battle"}))
        self.assertEqual({"undercity"}, correlated_subtypes(terms, {"dungeon"}))
        self.assertEqual({"wizard", "siege"}, correlated_subtypes(terms, {"battle", "creature"}))

    def test_supertypes_before_the_card_type_survive_rendering(self):
        self.assertEqual({"basic", "legendary", "ongoing", "snow", "world"}, CARD_SUPERTYPES)
        for line, kind, expected in (
            ("Basic Snow Land — Island", "land", {"basic", "snow"}),
            ("Ongoing Scheme", "scheme", {"ongoing"}),
            ("Legendary World Enchantment", "enchantment", {"legendary", "world"}),
            ("Creature — Snow", "creature", set()),
        ):
            with self.subTest(line=line):
                types, subs, supers = type_parts(line)
                self.assertEqual(({kind}, expected), (types, supers))
                rendered = render_layered_type_line(dict(card_types=types, subtypes=subs, supertypes=supers))
                self.assertEqual((types, subs, supers), type_parts(rendered))
                self.assertEqual(kind, rendered.partition(" — ")[0].split()[-1].casefold())

    def test_legendary_instant_requires_one_present_controlled_enabler(self):
        fixture = self.fixture(transforms.TriggeredTransformRuntimeTests)
        engine = fixture.session(2680601).engine
        body = fixture.add(engine, "Generic Bound Body")
        other = fixture.add(engine, "Faithful Squire // Kaiso, Memory of Loyalty")

        def eligible(line="Legendary Instant"):
            return legendary_spell_cast_is_legal(engine, "A", line)

        self.assertFalse(eligible())
        self.assertTrue(eligible("Instant"))
        self.assertTrue(eligible("Legendary Enchantment"))
        other.active_face = "Kaiso, Memory of Loyalty"
        self.assertTrue(eligible())
        other.phased_out = True
        self.assertFalse(eligible())
        other.phased_out = False
        other.controller = "C"
        self.assertFalse(eligible())
        other.controller = "A"
        # Isolate the predicate's remaining type combinations from card availability.
        def data(card, *, maximum_layer):
            return {"type_line": "Creature" if card is body else enabler}

        with patch.object(type(engine), "_effective_card_data", side_effect=data):
            enabler = "Legendary Land"
            self.assertFalse(eligible())
            enabler = "Legendary Planeswalker"
            self.assertTrue(eligible())
            self.assertTrue(eligible("Legendary Sorcery"))

    def test_material_rule_and_reminder_have_distinct_compiler_roles(self):
        ability = "{T}: Add {G}."
        reminder = "(This produces green mana. (Only once.))"
        for line, standalone, remaining in (
            (ability, False, ability),
            (ability + " " + reminder, False, ability),
            (reminder, True, ""),
            ("(" + ability + ")", True, ""),
            ("(First.) Draw a card. (Last.)", False, "Draw a card."),
        ):
            with self.subTest(line=line):
                self.assertEqual(standalone, source.is_standalone_parenthetical_reminder(line))
                self.assertEqual(remaining, source.without_parenthetical_reminder(line))
                with patch.object(source, "_quorune_rules_native", None):
                    self.assertEqual(standalone, source.is_standalone_parenthetical_reminder(line))
                    self.assertEqual(remaining, source.without_parenthetical_reminder(line))
        for text, expected in ((ability, 1), ("(" + ability + ")", 0), ("", 0)):
            parsed = parse_activated_abilities(card_name="Mana Stone", oracle_text=text, keywords=())
            self.assertEqual(expected, len(parsed))

    def test_star_position_is_independent_of_fixed_stat(self):
        card = SimpleNamespace(controller="A", shared_type_doors=None, printed_name="Body")
        for power, toughness, unresolved, resolved in (
            ("2", "5", (2, 5), (2, 5)),
            ("*", "5", (None, 5), (0, 5)),
            ("2", "1+*", (2, None), (2, 1)),
            ("*+3", "*", (None, None), (3, 0)),
        ):
            row = dict(type_line="Creature", power=power, toughness=toughness)
            for mode, expected in ((False, unresolved), (True, resolved)):
                with self.subTest(row=row, resolve=mode):
                    state = _base_characteristic_state(card, row, resolve_undefined_stats=mode)
                    self.assertEqual(expected, (state.power, state.toughness))
                    self.assertEqual((power, toughness), (row["power"], row["toughness"]))

    def test_modifier_removal_reveals_both_set_values(self):
        setter = layers.effect("set", "7b", 10, "set_power_toughness", [3, 7])
        modifier = layers.effect("adjust", "7c", 4, "modify_power_toughness", [2, -1])
        for effects, expected in (((modifier, setter), (5, 6)), ((setter,), (3, 7))):
            result = layers.LayerBoundaryTests().evaluate(effects)
            self.assertEqual(3, result.base_power)
            self.assertEqual(expected, (result.characteristics["power"], result.characteristics["toughness"]))

    def test_faithful_squire_alternate_tuple_is_battlefield_only(self):
        fixture = self.fixture(transforms.TriggeredTransformRuntimeTests)
        game = fixture.session(2680602)
        card = fixture.add(game.engine, "Faithful Squire // Kaiso, Memory of Loyalty")
        record = fixture.db.by_oracle_id(card.oracle_id)
        front, back = record.faces
        fields = ("name", "oracle_text", "type_line", "power", "toughness")
        for key in fields:
            self.assertNotEqual(front[key], back[key], key)
        for zone in ("battlefield", "hand", "library", "graveyard", "exile", "command", "stack", "outside_game"):
            for status, face in ((False, None), (True, None), (False, back["name"])):
                with self.subTest(zone=zone, status=status, active=face):
                    probe = replace(card, zone=zone, active_face=face,
                                    annotations={FLIPPED_STATUS: True} if status else {})
                    values = base_card_characteristics(probe, record)
                    expected = back if zone == "battlefield" and (status or face) else front
                    self.assertEqual(tuple(expected[k] for k in fields), tuple(values[k] for k in fields))
                    self.assertEqual(expected["oracle_text"], values["executable_oracle_text"])

    def test_split_half_cannot_be_reselected_by_payment(self):
        fixture = self.fixture(fuse.FuseTests)
        game = fixture.session(2680603)
        source_card = fixture.add(game.engine, "Alive // Well", zone="hand")
        fixture.prepare(game, mana={"C": 3, "G": 1, "W": 1})
        fixture.checkpoint(game)
        left = fixture.cast_row(game, source_card, fused=False, face="Alive")
        right = fixture.cast_row(game, source_card, fused=False, face="Well")
        both = fixture.cast_row(game, source_card)
        self.assertEqual(3, len({left["id"], right["id"], both["id"]}))
        self.assertFalse(game.state.stack)
        for row in (left, both):
            fixture.reject(game, {"action_id": row["id"], "pay": "manual",
                                  "payment": {"W": 1}, "targets": []})
            self.assertFalse(game.state.stack)
            self.assertEqual("hand", game.state.cards[source_card.object_id].zone)
        fixture.cast(game, source_card, {"W": 1}, fused=False, face="Well")
        restored = fixture.replay(game, load=True)
        data = restored.engine._effective_card_data(restored.state.cards[source_card.object_id])
        self.assertEqual(("Well", 1, ["W"]), (data["name"], data["mana_value"], data["colors"]))
