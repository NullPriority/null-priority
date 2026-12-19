"""Independent CR 303–308 boundaries using the existing rule and engine fixtures."""
import unittest

import test_aura_targeting_entry as auras
import test_ordered_turn_land_allowance as scale
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from common import make_session, keep_all
from damage_replacement_support import DamageReplacementPipelineBase
from quorune.characteristic_evaluation import type_parts
from quorune.damage import apply_damage_results_to_permanent
from quorune.entry_counter_model import intrinsic_entry_counters
from quorune.intrinsic_basic_land_mana import intrinsic_basic_land_mana_specs
from quorune.type_subtype_vocabulary import correlated_subtypes, CARD_TYPE_SUBTYPES


class PrintedTypes(unittest.TestCase):
    def test_distinct_enchantment_subtypes(self):
        for suffix, expected in (
            ("", set()), (" — Saga", {"saga"}), (" — Class", {"class"}),
            (" — Aura", {"aura"}), (" — Aura Role", {"aura", "role"}),
        ):
            with self.subTest(suffix=suffix):
                types, terms, supers = type_parts("Enchantment" + suffix)
                self.assertEqual(({"enchantment"}, expected, set()), (types, terms, supers))
                self.assertEqual(expected, correlated_subtypes(terms, types))

    def test_land_types_and_intrinsic_mana(self):
        line = "Snow Land — Forest Island Gate"
        self.assertEqual(({"land"}, {"forest", "island", "gate"}, {"snow"}), type_parts(line))
        def mana(line):
            return sorted((s.basic_land_type, s.mana_symbol)
                          for s in intrinsic_basic_land_mana_specs(line))
        self.assertEqual([("forest", "G"), ("island", "U")], mana(line))
        self.assertEqual([("mountain", "R"), ("plains", "W"), ("swamp", "B")],
                         mana("Land — Plains Mountain Swamp"))
        self.assertEqual([], mana("Creature — Forest"))
        self.assertEqual([], mana("Basic Land"))

    def test_kindred_sorcery_separates_two_vocabularies(self):
        types, terms, _ = type_parts("Kindred Sorcery — Merfolk Wizard Arcane Lesson")
        self.assertEqual({"kindred", "sorcery"}, types)
        self.assertEqual({"merfolk", "wizard", "arcane", "lesson"}, terms)
        for left, right, expected in (
            ("sorcery", "instant", {"arcane", "lesson"}),
            ("kindred", "creature", {"merfolk", "wizard"}),
        ):
            self.assertEqual(CARD_TYPE_SUBTYPES[left], CARD_TYPE_SUBTYPES[right])
            for kind in (left, right):
                self.assertEqual(expected, correlated_subtypes(terms, [kind]))

    def test_loyalty_field_is_type_gated(self):
        data = {"loyalty": "6"}
        self.assertEqual((), intrinsic_entry_counters(data, card_types=["creature"]))
        counter, = intrinsic_entry_counters(data, card_types=["planeswalker"])
        self.assertEqual(("loyalty", 6), (counter.counter_name, counter.amount))


class WalkerBoundaries(DamageReplacementPipelineBase):
    def walker(self, engine, name):
        ref, = engine.create_token("B", name=name, characteristics={
            "type_line": "Token Legendary Planeswalker — Jace", "loyalty": "5",
        })
        return next(card for card in engine.state.cards.values() if card.ref == ref)

    def test_same_subtype_survives_until_name_conflict(self):
        engine = self.session(2680201, players=4).engine
        first = self.walker(engine, "Jace Beleren")
        other = self.walker(engine, "Jace, the Mind Sculptor")
        self.assertEqual([], engine._legend_groups())
        self.assertEqual(("battlefield", "battlefield"), (first.zone, other.zone))
        duplicate = self.walker(engine, "Jace Beleren")
        (seat, name, ids), = engine._legend_groups()
        self.assertEqual(("B", "Jace Beleren"), (seat, name))
        self.assertEqual({first.object_id, duplicate.object_id}, set(ids))

    def test_player_damage_does_not_redirect_to_walker(self):
        engine = self.session(2680202, players=4).engine
        source = self.add_permanent(engine, seat="A", name="Mishra, Eminent One", ref="dealer")
        walker = self.walker(engine, "Jace Beleren")
        self.assertEqual(9, engine.apply_effect({
            "op": "damage_each_opponent", "source": source.ref, "amount": 3,
            "reason": "noncombat player damage",
        }, actor="A"))
        self.assertEqual([40, 37, 37, 37], [engine.state.players[s].life for s in "ABCD"])
        self.assertEqual(5, walker.counters["loyalty"])
        self.assertIsNone(engine.state.pending_decision)
        apply_damage_results_to_permanent(engine, walker, 3)
        self.assertEqual((37, 2), (engine.state.players["B"].life, walker.counters["loyalty"]))


class ZoneBoundaries(unittest.TestCase):
    def fixture(self, base):
        class Local(base):
            pass
        Local.setUpClass()
        self.addCleanup(Local.tearDownClass)
        return Local()

    def test_departing_seat_detaches_borrowed_aura_to_owner(self):
        fixture = self.fixture(auras.AuraTargetingEntryEngineTests)
        game = make_session(fixture.db, fixture.mishra, fixture.zimone, players=4,
                            seed=2680203, auto_pass_empty=False)
        keep_all(game)
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        fixture.make_session = lambda: game
        _, aura, _, records = fixture.fixture(restriction="player")
        engine = game.engine
        with records:
            engine.move_card(aura.object_id, "battlefield", controller="B",
                             aura_target_ref="C", log=False)
            engine._stabilize()
            self.assertEqual(("A", "B", "player:C"), (aura.owner, aura.controller, aura.attached_to))
            self.assertIn(aura.object_id, game.state.players["C"].attachments)
            game.state.players["C"].in_game = False
            engine._stabilize()
            self.assertEqual("graveyard", aura.zone)
            self.assertIn(aura.object_id, game.state.players["A"].zones["graveyard"])
            self.assertNotIn(aura.object_id, game.state.players["B"].zones["graveyard"])
            self.assertNotIn(aura.object_id, game.state.players["C"].attachments)

    def test_sorcery_waits_on_stack_and_resolves_to_graveyard(self):
        f = self.fixture(scale.OrderedTurnLandAllowanceTests)
        game, spell, _, draw, _, _ = f.scene(2680204)
        state = game.state
        self.assertEqual("hand", spell.zone)
        self.assertFalse(state.stack)
        state.active_player = "B"
        before = authoritative_state_hash(state)
        with self.assertRaisesRegex(GameRuleError, "requires the active player"):
            game.engine._cast("A", {"card": spell.ref, "pay": "auto"})
        self.assertEqual(before, authoritative_state_hash(state))
        state.active_player = "A"
        f.cast_for(game, "A", spell)
        self.assertEqual([spell.object_id], [item.card_object_id for item in state.stack])
        self.assertEqual(("stack", "library"), (spell.zone, draw.zone))
        f.resolve_top(game)
        self.assertIn(draw.object_id, state.players["A"].zones["hand"])
        self.assertIn(spell.object_id, state.players["A"].zones["graveyard"])
        self.assertFalse(state.stack)
        f.replay(game, load=True)
