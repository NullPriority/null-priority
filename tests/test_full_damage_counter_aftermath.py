"""Actual targeted shields count even unpreventable damage at their application."""

from dataclasses import replace
import unittest
from unittest.mock import PropertyMock, patch

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup, native_database_teardown
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.damage_modifier_state import DamagePreventionShield
from quorune.rules.prevention_component_shapes import TARGET_FULL_COUNTER_CAPABILITY, TARGET_FULL_COUNTER_TEMPLATE
from test_controller_creature_keyword_absence import register_card


class FullDamageCounterAftermathTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="full-damage-counter-aftermath.sqlite3",
        sources=(
            "actual-card-play-and-fixed-cleanup-limit-cards.json",
            "unpreventable-damage-cards.json",
            "full-damage-counter-aftermath-cards.json",
        ),
        deck_name="Instant-speed counter aftermath",
    )

    def _exercise_damage(self, *, unpreventable, replay=True):
        game = self.session(61512010 + unpreventable)
        source = self.add(game.engine, "Gatta and Luzzu", zone="hand")
        creature = self.add(game.engine, "Grizzly Bears", ref="shielded-object")
        other = self.add(game.engine, "Grizzly Bears", seat="C", ref="other-seat-object")
        shocks = [self.add(game.engine, "Shock", seat="B", zone="hand", ref=f"aftermath-shock-{index}")
                  for index in range(3)]
        if unpreventable:
            leyline = self.add(game.engine, "Leyline of Punishment", seat="D")
            self.assert_closed(game, leyline)
        for card in (source, creature, *shocks):
            self.assert_closed(game, card)
        self.prepare(game, mana={"W": 1, "C": 2})
        game.state.players["B"].mana_pool.update({"R": 3})
        self.checkpoint(game)
        self.cast_for(game, "B", shocks[0], [creature.ref])
        self.cast_for(game, "A", source)
        self.target(game, "A", [creature.ref])
        self.resolve_top(game)
        shield, = game.state.damage_prevention_shields
        self.assertEqual(shield, DamagePreventionShield.from_dict(shield.to_dict()))
        if replay:
            game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[creature.object_id].zone)
        self.cast_for(game, "B", shocks[1], [creature.ref])
        self.resolve_top(game)
        self.cast_for(game, "B", shocks[2], [other.ref])
        self.resolve_top(game)
        live = game.state.cards[creature.object_id]
        self.assertEqual("battlefield", live.zone)
        self.assertEqual(4, live.counters.get("+1/+1", 0))
        self.assertEqual(4 if unpreventable else 0, live.marked_damage)
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        if replay:
            self.replay(game, load=True)

    def test_actual_flash_and_repeated_prevention_place_counters_for_one_creature_and_replay(self):
        self._exercise_damage(unpreventable=False)

    def test_actual_unpreventable_damage_still_places_counters_before_state_actions_and_replays(self):
        self._exercise_damage(unpreventable=True)

    def test_unpreventable_amount_omission_mutant_loses_the_original_creature(self):
        with patch.object(DamagePreventionShield, "tracks_unpreventable_amount", new_callable=PropertyMock, return_value=False):
            with self.assertRaisesRegex(AssertionError, "battlefield"):
                self._exercise_damage(unpreventable=True, replay=False)

    def test_exact_trigger_rejects_crossed_recipient_and_undeclared_aftermath(self):
        report, semantics = register_card(self.db, self.registry, "Gatta and Luzzu")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = [item for item in semantics.programs_for_oracle(report["oracle_id"])
                    if item.provenance.get("template_id") == TARGET_FULL_COUNTER_TEMPLATE]
        dependencies = tuple(cap for cap in program.capability_dependencies if cap != TARGET_FULL_COUNTER_CAPABILITY)
        omitted = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        effect = dict(program.effects[0])
        counter = dict(effect["aftermath"][0])
        crossed = replace(program, effects=({**effect, "aftermath": [{**counter, "subject": "$source"}]},))
        for candidate in (omitted, crossed):
            bound = bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(bound["strict"], bound)


class ReceivedDamageCounterResolutionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import DB_PATH
        from fixture_db_support import attach_fixture_db_deck

        attach_fixture_db_deck(
            cls, DB_PATH, "Damage receipt", commander="Isamaru, Hound of Konda", land="Plains",
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_firstdamage_positive_resolution(self):
        game = self.session(832151)
        hero = self.add(game.engine, "Hercules, Olympian Hero", zone="hand")
        shocks = [self.add(game.engine, "Shock", seat="B", zone="hand", ref=f"hit-{index}")
                  for index in range(2)]
        self.assert_closed(game, hero)
        self.prepare(game, mana={"C": 3, "W": 2})
        game.state.players["B"].mana_pool.update({"R": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", hero)
        self.resolve_top(game)
        self.assertEqual("battlefield", hero.zone)
        self.assertFalse(hero.counters)
        self.cast_for(game, "B", shocks[0], [hero.ref])
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, hero))
        self.assertEqual(2, hero.marked_damage)
        self.assertFalse(hero.counters)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        current = game.state.cards[hero.object_id]
        self.assertEqual(2, current.counters["+1/+1"])
        self.cast_for(game, "B", game.state.cards[shocks[1].object_id], [current.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.assertEqual((4, 2), (current.marked_damage, current.counters["+1/+1"]))
        self.replay(game, load=True)

    def test_firstdamage_paid_attack_counter_order_resume_and_grant(self):
        from quorune.projection import StateProjector
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game = self.session(832156)
        hero = self.add(game.engine, "Hercules, Olympian Hero", zone="hand")
        for name in ("Fervor", "Doubling Season", "Doc Samson, Super Psychiatrist"):
            self.add(game.engine, name)
        self.assert_closed(game, hero)
        self.prepare(game, mana={"C": 3, "W": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", hero)
        self.resolve_top(game)
        self.attack(game, [(hero, "B")])
        self.assertEqual(1, self.trigger_count(game, hero))
        self.until(game, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "replacement.order")
        self.assertFalse(hero.counters)
        self.assertNotIn("indestructible", game.engine._combat_keywords(hero))
        for seat in "BCD":
            self.assertIsNone(StateProjector(self.db, game.state)._decision("pilot:" + seat))
        options = StateProjector(self.db, game.state)._decision("pilot:A")["ctx"]["options"]
        self.assertEqual(2, len(options))
        self.assertNotIn(hero.object_id, str(options))
        totals = set()
        for option in options:
            with self.subTest(replacement=option["id"]):
                resumed = self.replay(game, load=True)
                command = {"action_id": "choose", "choices": {"replacement": option["id"]}}
                assert_rejected_action_preserves_state_hash(self, resumed, "pilot:B", command)
                accepted = resumed.act("pilot:A", command)
                self.assertTrue(accepted.ok, accepted.summary)
                assert_rejected_action_preserves_state_hash(self, resumed, "pilot:A", command)
                current = resumed.state.cards[hero.object_id]
                self.assertIn("indestructible", resumed.engine._combat_keywords(current))
                totals.add(current.counters["+1/+1"])
                self.replay(resumed, load=True)
        # Doubling before adding one gives three. Applying the additive effect first gives four.
        self.assertEqual({3, 4}, totals)
