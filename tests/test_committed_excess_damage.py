"""Committed noncombat damage excess and its locked resolution follow-up."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.excess_damage import EXCESS_TRAMPLE_CAPABILITY, committed_recipient_excess
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Overwhelming Victory"
FIXTURE = ROOT / "tests/fixtures/committed-excess-damage-cards.json"


class CommittedExcessDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        db = Path(cls.temp.name) / "committed-excess.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", FIXTURE], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        command = "Generic Bound Commander"
        cls.deck = DeckDefinition("Committed excess", [
            DeckEntry(command, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [command])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def test_exact_excess_instruction_rejects_wrong_target_or_result(self):
        card = self.db.lookup(CARD, fuzzy=False)

        def compile(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(EXCESS_TRAMPLE_CAPABILITY, node.capability_dependencies)
        for old, new in (("to target creature", "to any target"),
                         ("+X/+0", "+X/+X"), ("excess damage", "prevented damage")):
            with self.subTest(new=new):
                self.assertNotEqual("exact", compile(
                    replace(card, oracle_text=card.oracle_text.replace(old, new)),
                ).status)

    def test_local_excess_reads_pre_damage_threshold_and_actual_multitype_recipient(self):
        card = SimpleNamespace(object_id="recipient", logical_object_id="recipient@1", zone="battlefield",
                               marked_damage=1, deathtouch_damage=False, counters={"loyalty": 2})
        host = SimpleNamespace(state=SimpleNamespace(cards={"recipient": card}),
                               _effective_card_data=lambda _c: {"type_line": "Creature Planeswalker"},
                               _type_parts=lambda _: ({"creature", "planeswalker"}, set(), set()),
                               _numeric_stat=lambda _id, _stat: 4)
        event = SimpleNamespace(target_kind="permanent", target_object_id="recipient", target_logical_object_id="recipient@1",
                                dealt_amount=5, source_keywords=())
        self.assertEqual([3], [row.amount for row in committed_recipient_excess(host, (event,))])
        event.source_keywords = ("deathtouch",)
        self.assertEqual([4], [row.amount for row in committed_recipient_excess(host, (event,))])
        event.dealt_amount = 0
        self.assertEqual((), committed_recipient_excess(host, (event,)))
        event.dealt_amount = 5
        event.target_logical_object_id = "recipient@0"
        with self.assertRaises(ValueError):
            committed_recipient_excess(host, (event,))

    def test_actual_victory_uses_marked_damage_and_keeps_trample_when_damage_is_prevented(self):
        for seed, shield, delta in ((12010091, False, 4), (12010092, True, 0)):
            with self.subTest(shield=shield):
                game = self.session(seed)
                game.state.config.semantic_policy = "trusted_only"
                spell = self.add(game.engine, CARD, zone="hand")
                team = self.add(game.engine, "Grizzly Bears", ref="victory-team")
                target = self.add(game.engine, "Grizzly Bears", seat="B", ref="victory-original-target")
                other = self.add(game.engine, "Grizzly Bears", seat="B", ref="victory-opposing-nontarget")
                target.marked_damage = 1
                if shield:
                    target.counters["shield"] = 1
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 4, "R": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", spell, [target.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((2 + delta, 2), tuple(
                    game.engine._numeric_stat(team.object_id, key) for key in ("power", "toughness")
                ))
                self.assertIn("trample", game.engine._combat_keywords(game.state.cards[team.object_id]))
                self.assertNotIn("trample", game.engine._combat_keywords(game.state.cards[other.object_id]))
                self.assertEqual("battlefield" if shield else "graveyard", game.state.cards[target.object_id].zone)
                self.replay(game, load=True)


class FixedAnyTargetExcessTreasureTests(unittest.TestCase):
    def test_fixed_commit_uses_any_target_and_retains_announced_x_shape(self):
        from dataclasses import replace

        from quorune.card_programs import bind_card_program_runtime, compile_card_program
        from quorune.compiler.damage_templates import excess_damage_tapped_treasure_template
        from quorune.oracle_ir import compile_oracle_card
        from quorune.query_effect_amount_model import CastXAmountSpec
        from quorune.rules.excess_damage_treasure import EXCESS_TREASURE_FIELD, excess_treasure_target_schema
        from test_fixed_query_keyword_grants import _NoRulingsDatabase
        from test_granted_skulk import record

        body = ('Bronze Flare deals 4 damage to any target. Create a tapped Treasure token for each point of '
                'excess damage dealt to a permanent this way.')
        card = replace(record(body, 'Instant'), name='Bronze Flare')
        registry = load_default_capability_registry()
        options = {'capability_registry': registry, 'capability_profile': 'commander_review'}
        ir = compile_oracle_card(card, **options)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        effect, = node.effects
        self.assertEqual(4, effect['amount'])
        self.assertEqual(2, effect[EXCESS_TREASURE_FIELD]['schema_version'])
        self.assertEqual(excess_treasure_target_schema(fixed_amount=True), node.target_schema)
        program = compile_card_program(_NoRulingsDatabase(), card, trust_level='trusted', **options)
        binding = bind_card_program_runtime(program, capability_registry=registry, profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'], binding['blockers'])

        old = ('Iron Bolt deals X damage to target creature. Create a number of tapped Treasure tokens '
               'equal to the amount of excess damage dealt to that creature this way.')
        original = excess_damage_tapped_treasure_template(old, source_name='Iron Bolt')
        self.assertEqual('announced-damage-excess-tapped-treasure-v1', original[0])
        self.assertEqual(CastXAmountSpec().to_dict(), original[1][0]['amount'])
        self.assertEqual(1, original[1][0][EXCESS_TREASURE_FIELD]['schema_version'])
        self.assertEqual(excess_treasure_target_schema(), original[2])
        self.assertIsNone(excess_damage_tapped_treasure_template(old, source_name='Iron Bolt', cast_x_available=False))

    def test_fixed_marker_denies_false_excess_owners_and_malformed_recipe(self):
        from quorune.compiler.damage_templates import excess_damage_tapped_treasure_template
        from quorune.rules.excess_damage_treasure import (
            EXCESS_TREASURE_FIELD, excess_treasure_base_damage, excess_treasure_recipe, excess_treasure_target_schema,
        )

        body = ('Bronze Flare deals 4 damage to any target. Create a tapped Treasure token for each point of '
                'excess damage dealt to a permanent this way.')
        _template, (effect,), scope, mechanics = excess_damage_tapped_treasure_template(body, source_name='Bronze Flare')
        original = effect[EXCESS_TREASURE_FIELD]
        self.assertIsNotNone(excess_treasure_base_damage(effect, scope, mechanics))
        self.assertIsNone(excess_treasure_base_damage(effect, excess_treasure_target_schema(), mechanics))
        for malformed in ({**original, 'schema_version': True}, {**original, 'schema_version': 3},
                          {**original, 'token': {**original['token'], 'tapped': False}}):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                excess_treasure_recipe(malformed)
