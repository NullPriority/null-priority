from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.optional_target_results import optional_target_result_payload_dependencies
from scripts.build_test_database import build_fixture_database


CARD = "Cityscape Leveler"
FIXTURE = "source-cast-attack-optional-removal-cards.json"
EVENTS = ("spell.cast", "creature.attacks")


class SourceCastAttackOptionalRemovalTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "optional-removal.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", fixtures / FIXTURE], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Source cast and attack", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def powerstones(self, game):
        return [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token
                and "powerstone" in game.engine._effective_type_parts(card)[1]]

    def test_exact_source_result_has_two_distinct_public_subscriptions(self):
        card = self.db.lookup(CARD, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        cast, attack = [node for node in ir.faces[0].nodes if node.event in EVENTS]
        self.assertEqual((("spell.cast", "stack"), ("creature.attacks", "battlefield")),
                         ((cast.event, cast.active_zone), (attack.event, attack.active_zone)))
        self.assertNotEqual(cast.node_id, attack.node_id)
        self.assertEqual(cast.span, attack.span)
        self.assertEqual(card.oracle_text[cast.span.start:cast.span.end], cast.text)
        self.assertEqual(cast.effects, attack.effects)
        self.assertEqual(cast.target_schema, attack.target_schema)
        self.assertEqual({"zones": ["battlefield"], "categories": ["permanent"],
                          "types_none": ["land"], "up_to": 1}, cast.target_schema)
        creation = cast.effects[1]
        for changed in (
            {**creation, "tapped": 1},
            {**creation, "quantity": True},
            {**creation, "controller": "$controller"},
            {**creation, "characteristics": {**creation["characteristics"], "literal_token_name_version": True}},
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                optional_target_result_payload_dependencies(changed)
        for old, new in (("attacks,", "blocks,"), ("one target", "two targets"),
                         ("a tapped Powerstone", "a Powerstone")):
            with self.subTest(changed=new):
                text = card.oracle_text.replace(old, new)
                self.assertNotEqual(card.oracle_text, text)
                self.assertTrue(compile_oracle_card(replace(card, oracle_text=text), **options).material_residuals)

    def test_original_cast_uses_current_target_controller_even_when_destruction_fails(self):
        game = self.session(65123901)
        add = self.add
        source = add(game.engine, CARD, zone="hand")
        protected = add(game.engine, "Darksteel Myr", seat="B")
        land = add(game.engine, "Wastes", seat="B")
        second = add(game.engine, "Grizzly Bears", seat="C")
        theft = add(game.engine, "Act of Treason", seat="C", zone="hand")
        add(game.engine, "Vedalken Orrery", seat="C")
        add(game.engine, "Mountain", seat="C")
        add(game.engine, "Mountain", seat="C", ref="second-theft-mana")
        add(game.engine, "Mountain", seat="C", ref="third-theft-mana")
        answer = add(game.engine, "Counterspell", seat="D", zone="hand")
        add(game.engine, "Island", seat="D", ref="first-counter-mana")
        add(game.engine, "Island", seat="D", ref="second-counter-mana")
        hidden = add(game.engine, "Unsummon", seat="D", zone="hand", ref="private-cast-result")
        self.assert_closed(game, source)
        generated = [program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                     if program.event in EVENTS]
        self.assertEqual(set(EVENTS), {program.event for program in generated})
        self.assertEqual(2, len({program.key for program in generated}))
        self.prepare(game, mana={"C": 8})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        for invalid in ([land.ref], [protected.ref, second.ref]):
            before = authoritative_state_hash(game.state)
            result = game.act("pilot:A", {"action_id": "choose", "targets": invalid})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [protected.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.cast(game, "C", theft, (protected.ref,))
        self.resolve_top(game)
        self.assertEqual("C", game.state.cards[protected.object_id].controller)
        spell, = (item for item in game.state.stack if item.kind == "spell")
        self.cast(game, "D", answer, (spell.ref,))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        for seat in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[protected.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        token, = self.powerstones(game)
        self.assertEqual("C", token.controller)
        self.assertTrue(token.tapped)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_cast_may_announce_no_target_and_stale_target_gives_no_powerstone(self):
        for stale in (False, True):
            with self.subTest(stale=stale):
                game = self.session(65123902 + stale)
                source = self.add(game.engine, CARD, zone="hand")
                target = self.add(game.engine, "Grizzly Bears", seat="B")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                self.prepare(game, mana={"C": 8})
                self.checkpoint(game)
                self.cast(game, "A", source)
                self.target(game, "A", [target.ref] if stale else [])
                if stale:
                    self.cast(game, "B", bounce, (target.ref,))
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[target.object_id].zone)
                else:
                    self.assertEqual([], game.state.stack[-1].targets)
                self.assertIsNone(self.resolve(game))
                self.assertEqual([], self.powerstones(game))
                self.assertEqual("hand" if stale else "battlefield", game.state.cards[target.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                self.replay(game, load=True)

    def test_unearth_does_not_cast_but_the_actual_attack_triggers_one_result(self):
        game = self.session(65123904)
        source = self.add(game.engine, CARD, zone="graveyard")
        other = self.add(game.engine, "Grizzly Bears", ref="callback-other-attacker")
        other.acquired_control_turn_count = -1
        target = self.add(game.engine, "Darksteel Citadel", seat="C")
        eligible = self.add(game.engine, "Grizzly Bears", seat="C", ref="attack-removal-target")
        self.prepare(game, mana={"C": 8})
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith("activate:" + source.ref + ":"))
        command = {"action_id": offer["id"], "pay": "auto"}
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[source.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertTrue(returned.unearthed)
        self.assertIn("trample", game.engine._combat_keywords(returned))
        self.assertEqual([], self.powerstones(game))
        self.attack(game, [(returned, "B"), (other, "D")])
        before = authoritative_state_hash(game.state)
        refused = game.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
        self.assertFalse(refused.ok, refused.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [eligible.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[eligible.object_id].zone)
        token, = self.powerstones(game)
        self.assertEqual("C", token.controller)
        self.assertTrue(token.tapped)
        self.replay(game, load=True)
