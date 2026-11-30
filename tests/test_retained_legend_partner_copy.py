from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import canonical_ability_fragments
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.entry_copy import RETAINED_LEGEND_PARTNER_COPY_QUERY, EntryCopySpec
from quorune.legend_rule_model import LEGEND_RULE_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.token_copy_recipes import RETAINED_LEGEND_PARTNER_VERSION, retained_legend_rule_fragment
from scripts.build_test_database import build_fixture_database


SOURCE = "Sakashima of a Thousand Faces"
PARTNER = "Rograkh, Son of Rohgahh"


class RetainedLegendPartnerCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "retained-legend-partner.sqlite3"
        fixtures = (
            "bound-effect-program-cards", "copiable-entry-ability-grant-cards",
            "legend-rule-exemption-cards", "granted-static-characteristic-cards", "activation-public-state-cards",
        )
        build_fixture_database([ROOT / f"tests/fixtures/{name}.json" for name in fixtures], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Partner copy", [
            DeckEntry(SOURCE, 1, "commander"), DeckEntry(PARTNER, 1, "commander"), DeckEntry("Island", 30),
        ], [SOURCE, PARTNER])

    def copy_choice(self, game, model, *, excluded=()):
        decision = self.resolve(game)
        self.assertEqual("replacement.order", decision.kind)
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choices = [row["id"] for row in options if not row["decline"]]
        for row in excluded:
            self.assertFalse(any(row.ref in choice for choice in choices))
        choice, = (row for row in choices if model.ref in row)
        command = {"action_id": "choose", "replacement": choice}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))
        return game

    def assert_retained(self, game, card):
        current = game.state.cards[card.object_id]
        self.assertEqual(card.oracle_id, current.oracle_id)
        self.assertEqual("Isamaru, Hound of Konda", game.engine.display_name(current.object_id))
        values = game.engine._effective_card_data(current)
        self.assertIn("Partner", values["keywords"])
        self.assertIn(retained_legend_rule_fragment(), canonical_ability_fragments(values["ability_fragments"]))

    def test_actual_controlled_copy_retains_partner_and_legend_from_command_zone_and_replays(self):
        game = self.session(70470524)
        source = next(card for card in game.state.cards.values()
                      if card.owner == "A" and card.is_commander and card.printed_name == SOURCE)
        designation = source.commander_designation_id
        model = self.add(game.engine, "Isamaru, Hound of Konda", ref="retained-copy-own-legend")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="excluded-foreign-copy")
        private = self.add(game.engine, "Unsummon", seat="C", zone="hand", ref="retained-copy-hidden-card")
        clone = self.add(game.engine, "Clone", zone="hand")
        humble = self.add(game.engine, "Humble", zone="hand")
        remove = self.add(game.engine, "Murder", zone="hand")
        for card in (source, model, clone, humble, remove):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 8, "U": 2, "W": 1, "B": 2})
        self.checkpoint(game)
        self.cast(game, "A", source)
        game = self.copy_choice(game, model, excluded=(foreign,))
        self.assert_retained(game, source)
        member = game.state.cards[source.object_id]
        self.assertTrue(member.is_commander)
        self.assertEqual(designation, member.commander_designation_id)
        self.assertEqual({self.db.lookup(name).oracle_id for name in (SOURCE, PARTNER)},
                         set(game.state.commander_oracle_ids["A"]))
        self.assertEqual("priority", game.state.pending_decision.kind)

        self.cast(game, "A", clone)
        game = self.copy_choice(game, source)
        self.assert_retained(game, clone)
        self.assertFalse(game.state.cards[clone.object_id].is_commander)
        self.cast(game, "A", humble, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assert_retained(game, clone)
        self.assertEqual(0, game.engine._numeric_stat(source.object_id, "power"))
        self.cast(game, "A", remove, [clone.ref])
        decision = self.resolve(game)
        self.assertEqual(("state.legend", ["A"]), (decision.kind, decision.actors))
        self.assertEqual({model.ref, source.ref}, set(decision.payload_by_actor["A"]["keep_one"]))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "card": source.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[model.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(designation, game.state.cards[source.object_id].commander_designation_id)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)

    def test_retention_requires_the_exact_printed_siblings_and_controlled_other_copy_query(self):
        record = self.db.lookup(SOURCE, fuzzy=False)
        current = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", current.status, current.material_residuals)
        node, = (node for face in current.faces for node in face.nodes if node.kind == "replacement_effect")
        spec = EntryCopySpec.from_dict(node.handlers[0]["copy"])
        self.assertEqual(RETAINED_LEGEND_PARTNER_COPY_QUERY, spec.selection)
        self.assertEqual(RETAINED_LEGEND_PARTNER_VERSION, spec.exception.schema_version)
        self.assertIn(LEGEND_RULE_CAPABILITY, node.capability_dependencies)
        with self.assertRaises(ValueError):
            replace(spec,selection=replace(spec.selection,controller=None))
        for before, after in (("permanents you control", "creatures you control"),
                              ("another creature you control", "another creature an opponent controls"),
                              ("Sakashima's other abilities", "another creature's abilities"),
                              ("Partner (", "Flying (")):
            with self.subTest(change=before):
                variant = replace(record, oracle_text=record.oracle_text.replace(before, after))
                result = compile_oracle_card(variant, capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotEqual("exact", result.status, result.material_residuals)

    def test_omitting_retained_source_abilities_from_the_compiler_is_killed(self):
        with patch("quorune.compiler.entry_copy_ability_nodes._retained_legend_partner_copy", return_value=None):
            with self.assertRaises(AssertionError):
                self.test_retention_requires_the_exact_printed_siblings_and_controlled_other_copy_query()


class NamedLegendaryReturnCopyTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Sakashima the Impostor"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "named-legendary-entry-copy.sqlite3"
        fixture_dir = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixture_dir / "bound-effect-program-cards.json",
            fixture_dir / "named-legendary-entry-copy-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Named legendary copy", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def copy_choice(self, game, seat, target=None, *, excluded=()):
        decision = self.resolve(game)
        self.assertEqual("replacement.order", decision.kind)
        self.assertEqual([seat], decision.actors)
        game = self.replay(game, load=True)
        options = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["options"]
        candidates = [row["id"] for row in options if not row["decline"]]
        self.assertFalse(any(candidate.endswith(":" + ref) for ref in excluded for candidate in candidates))
        choice, = (row["id"] for row in options
                   if (row["decline"] if target is None else not row["decline"] and target.ref in row["id"]))
        command = {"action_id": "choose", "replacement": choice}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)
        return game

    def activate_return(self, game, source, seat):
        self.priority(game, seat)
        source = game.state.cards[source.object_id]
        legal = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in legal if row["id"].startswith(f"activate:{source.ref}:"))
        command = {"action_id": offer["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)
        item = game.state.stack[-1]
        self.assertEqual(("activated_ability", seat, source.object_id), (item.kind, item.controller, item.source_object_id))

    def expect_delayed_return(self, game, source, actor):
        self.until(game, lambda session: any(
            item.source_object_id == source.object_id and item.context.get("delayed_trigger_ref")
            for item in session.state.stack
        ))
        delayed, = (item for item in game.state.stack if item.source_object_id == source.object_id)
        self.assertEqual(actor, delayed.controller)
        self.assertEqual("end_step", game.state.step)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        return game

    def test_actual_name_legend_and_paid_return_survive_copy_of_copy(self):
        game = self.session(707_951_01)
        source = self.add(game.engine, self.source_name, zone="hand")
        clone = self.add(game.engine, "Clone", zone="hand")
        model = self.add(game.engine, "Slippery Bogle", seat="B")
        model.counters["+1/+1"] = 2
        model.tapped = True
        hidden = self.add(game.engine, "Grizzly Bears", seat="C", zone="hand", ref="named-copy-hidden-card")
        noncreature = self.add(game.engine, "Island", seat="B", ref="named-copy-noncreature")
        self.prepare(game, mana={"C": 7, "U": 5})
        self.checkpoint(game)
        for card in (source, clone, model):
            self.assert_closed(game, card)
        self.cast(game, "A", source)
        game = self.copy_choice(game, "A", model, excluded=(source.ref, hidden.ref, noncreature.ref))
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertEqual(self.source_name, game.engine.display_name(current.object_id))
        values = game.engine._effective_card_data(current)
        self.assertIn("legendary", game.engine._type_parts(values["type_line"])[2])
        self.assertIn("hexproof", {text.casefold() for text in values["keywords"]})
        self.assertEqual((1, 1), tuple(game.engine._numeric_stat(current.object_id, key) for key in ("power", "toughness")))
        self.assertEqual(({}, False), (current.counters, current.tapped))
        self.cast(game, "A", clone)
        game = self.copy_choice(game, "A", current)
        decision = self.resolve(game)
        self.assertEqual("state.legend", decision.kind)
        self.assertEqual({source.ref, clone.ref}, set(decision.payload_by_actor["A"]["keep_one"]))
        kept = game.act("pilot:A", {"action_id": "choose", "card": clone.ref})
        self.assertTrue(kept.ok, kept.summary)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(self.source_name, game.engine.display_name(clone.object_id))
        self.activate_return(game, clone, "A")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[clone.object_id].zone)
        game = self.expect_delayed_return(game, clone, "A")
        self.assertEqual("hand", game.state.cards[clone.object_id].zone)
        self.assertEqual("Clone", game.engine.display_name(clone.object_id))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)

    def test_actual_borrowed_copy_returns_to_owner_hand(self):
        game = self.session(707_951_02)
        source = self.add(game.engine, self.source_name, seat="B")
        model = self.add(game.engine, "Grizzly Bears", seat="B")
        flicker = self.add(game.engine, "Flicker of Fate", zone="hand")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        self.prepare(game, mana={"C": 5, "W": 1, "R": 1, "U": 2})
        self.checkpoint(game)
        for card in (source, flicker, theft):
            self.assert_closed(game, card)
        self.cast(game, "A", flicker, [source.ref])
        game = self.copy_choice(game, "B", model)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", theft, [source.ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertEqual(("B", "A"), (current.owner, current.controller))
        self.activate_return(game, current, "A")
        self.assertIsNone(self.resolve(game))
        game = self.expect_delayed_return(game, current, "A")
        arrived = game.state.cards[source.object_id]
        self.assertEqual(("hand", "B"), (arrived.zone, arrived.owner))
        self.assertIn(arrived.object_id, game.state.players["B"].zones["hand"])
        self.assertNotEqual(current.logical_object_id, arrived.logical_object_id)
        self.replay(game, load=True)

    def test_actual_old_paid_return_cannot_move_a_declined_new_incarnation(self):
        game = self.session(707_951_03)
        source = self.add(game.engine, self.source_name, zone="hand")
        model = self.add(game.engine, "Grizzly Bears", seat="B")
        flicker = self.add(game.engine, "Flicker of Fate", zone="hand")
        self.prepare(game, mana={"C": 5, "W": 1, "U": 4})
        self.checkpoint(game)
        self.cast(game, "A", source)
        game = self.copy_choice(game, "A", model)
        self.assertIsNone(self.resolve(game))
        original = game.state.cards[source.object_id].logical_object_id
        self.activate_return(game, source, "A")
        self.cast(game, "A", flicker, [source.ref])
        game = self.copy_choice(game, "A")
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertNotEqual(original, current.logical_object_id)
        current_identity = current.logical_object_id
        self.assertEqual((), game.engine._activated_abilities(current))
        self.assertEqual((3, 1), tuple(game.engine._numeric_stat(current.object_id, key) for key in ("power", "toughness")))
        game = self.expect_delayed_return(game, current, "A")
        arrived = game.state.cards[current.object_id]
        self.assertEqual(("battlefield", current_identity), (arrived.zone, arrived.logical_object_id))
        self.replay(game, load=True)

    def test_actual_delayed_commander_hand_replacement_resumes_after_load(self):
        self.deck = DeckDefinition("Named legendary commander", [
            DeckEntry(self.source_name, 1, "commander"), DeckEntry("Island", 30),
        ], [self.source_name])
        game = self.session(707_951_04)
        source = next(card for card in game.state.cards.values()
                      if card.owner == "A" and card.is_commander and card.printed_name == self.source_name)
        model = self.add(game.engine, "Grizzly Bears", seat="B")
        self.prepare(game, mana={"C": 4, "U": 4})
        self.checkpoint(game)
        self.assert_closed(game, source)
        self.cast(game, "A", source)
        game = self.copy_choice(game, "A", model)
        self.assertIsNone(self.resolve(game))
        self.activate_return(game, source, "A")
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda session: any(
            item.source_object_id == source.object_id and item.context.get("delayed_trigger_ref")
            for item in session.state.stack
        ))
        decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        move, = (row["id"] for row in options if not row["decline"] and "commander-zone" in row["id"])
        result = game.act("pilot:A", {"action_id": "choose", "replacement": move})
        self.assertTrue(result.ok, result.summary)
        current = game.state.cards[source.object_id]
        self.assertEqual(("command", "A", True), (current.zone, current.owner, current.is_commander))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_exact_closed_named_legendary_scope_and_removed_compiler_mutation(self):
        from quorune.delayed_object_model import delayed_source_owner_hand_effect
        from quorune.entry_copy import (
            NAMED_LEGENDARY_ENTRY_COPY_CAPABILITY, NAMED_LEGENDARY_ENTRY_COPY_QUERY,
            NAMED_LEGENDARY_ENTRY_COPY_VERSION,
        )

        original = self.db.lookup(self.source_name, fuzzy=False)

        def witness():
            result = compile_oracle_card(original, capability_registry=self.registry, capability_profile="commander_review")
            self.assertEqual("exact", result.status, result.material_residuals)
            entry, granted = result.faces[0].nodes
            shape = EntryCopySpec.from_dict(entry.handlers[0]["copy"])
            self.assertEqual(NAMED_LEGENDARY_ENTRY_COPY_QUERY, shape.selection)
            self.assertEqual(NAMED_LEGENDARY_ENTRY_COPY_VERSION, shape.schema_version)
            self.assertEqual(self.source_name, shape.exception.name)
            self.assertEqual(("legendary",), shape.exception.add_supertypes)
            self.assertIn(NAMED_LEGENDARY_ENTRY_COPY_CAPABILITY, entry.capability_dependencies)
            self.assertEqual((delayed_source_owner_hand_effect(),), granted.effects)
            self.assertEqual("granted_activated_ability", granted.kind)
            with self.assertRaises(ValueError):
                replace(shape, exception=replace(shape.exception, add_ability_fragments=()))

        witness()
        with patch("quorune.compiler.entry_copy_ability_nodes._named_legendary_return_copy_nodes", return_value=None):
            with self.assertRaises(AssertionError):
                witness()
        for start, finish in (('legendary in addition', 'snow in addition'),
                              ('its name is Sakashima the Impostor', 'its name is Another Name'),
                              ('its owner', 'your'),
                              ('the next end step', 'the next upkeep'),
                              ('{2}{U}{U}', '{2}{U}')):
            variant = replace(original, oracle_text=original.oracle_text.replace(start, finish))
            with self.subTest(replaced=start):
                self.assertNotEqual("exact", compile_oracle_card(
                    variant, capability_registry=self.registry, capability_profile="commander_review",
                ).status)
