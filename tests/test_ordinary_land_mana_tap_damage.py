"""Original land mana damage waits for ordinary priority even during payment."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from optional_result_followup_fixture import OptionalResultFollowupFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.mana_source_counter_payment_model import LAND_MANA_TAP_VERSION_FIELD
from quorune.model import GameState
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.record_state_provenance import format_state_versions
from quorune.triggered_mana_model import (
    LAND_MANA_TAP_EVENT, land_mana_tap_condition, land_mana_tap_damage_effect,
    SOURCE_MANA_TAP_CAPABILITY, SOURCE_MANA_TAP_EVENT, source_mana_tap_condition,
    source_mana_tap_damage_effect,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
from tests.engine_card_fixture_support import bind_witness_methods


MANABARBS = "Manabarbs"
BURNING = "Burning Earth"


class OrdinaryLandManaTapDamageTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="ordinary-land-mana-tap-damage.sqlite3",
        sources=("ordinary-land-mana-tap-damage-cards.json",),
        deck_name="Mana before the trigger",
    )

    def test_complete_originals_own_the_same_ordinary_occurrence_and_exact_filter(self):
        for name, nonbasic in ((MANABARBS, False), (BURNING, True)):
            with self.subTest(card=name):
                binding, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                card = self.db.lookup(name, fuzzy=False)
                trigger, = semantics.programs_for_oracle(card.oracle_id)
                self.assertEqual(LAND_MANA_TAP_EVENT, trigger.event)
                self.assertEqual(land_mana_tap_condition(nonbasic=nonbasic), trigger.event_condition)
                self.assertEqual([land_mana_tap_damage_effect()], trigger.effects)
                self.assertIsNone(trigger.target_schema)
                invalid = replace(trigger, event_condition={"field": "land_basic", "op": "eq", "value": True})
                self.assertFalse(bind_semantic_program_runtime(
                    invalid, capability_registry=self.registry, profile="commander_review",
                )["strict"])
                for changed in (
                    card.oracle_text.replace("for mana", "during their turn"),
                    card.oracle_text.replace("1 damage", "2 damage"),
                    card.oracle_text.replace("to that player", "to each opponent"),
                ):
                    ir = compile_oracle_card(
                        replace(card, oracle_text=changed), capability_registry=self.registry,
                        capability_profile="commander_review",
                    )
                    self.assertNotEqual("exact", ir.status)

    def sources(self, game, *, manabarbs_zone="battlefield"):
        manabarbs = self.add(game.engine, MANABARBS, zone=manabarbs_zone)
        burning = self.add(game.engine, BURNING, seat="B")
        for source in (manabarbs, burning):
            self.assert_closed(game, source)
        return manabarbs, burning

    def actions(self, game, seat):
        self.priority(game, seat)
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]

    def activate(self, game, seat, source, *, ability=None, **fields):
        action, = (
            row["id"] for row in self.actions(game, seat)
            if row["id"].startswith(f"activate:{source.ref}:") and (ability is None or row.get("ability") == ability)
        )
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": action, **fields})

    def land_triggers(self, game):
        return [item for item in game.state.stack if item.context.get("event") == LAND_MANA_TAP_EVENT]

    def test_actual_manual_nonbasic_dual_produces_mana_before_either_ordinary_trigger(self):
        game = self.session(10612001)
        manabarbs, burning = self.sources(game, manabarbs_zone="hand")
        dual = self.add(game.engine, "Tropical Island", seat="B")
        creature = self.add(game.engine, "Runeclaw Bear", seat="B")
        response = self.add(game.engine, "Giant Growth", zone="hand", seat="B")
        scenario.prepare_checkpoint(self, game, response, mana={"C": 3, "R": 1})
        self.cast_for(game, "A", manabarbs)
        self.resolve_top(game)
        life = game.state.players["B"].life
        self.activate(game, "B", dual, ability="intrinsic_forest")
        self.assertEqual(1, game.state.players["B"].mana_pool["G"])
        self.assertEqual(life, game.state.players["B"].life)
        self.assertEqual([manabarbs.object_id, burning.object_id], [item.source_object_id for item in self.land_triggers(game)])
        self.assertEqual([(False, "B", dual.logical_object_id)] * 2,
                         [(item.context["land_basic"], item.context["player"], item.context["card_object_identity"])
                          for item in self.land_triggers(game)])
        rows = self.actions(game, "B")
        self.assertFalse(any(row.get("action") == "undo_mana" and row.get("source") == dual.ref for row in rows))
        before = authoritative_state_hash(game.state)
        rejected = scenario.rejected_action(self, game.act, "pilot:B", {"a": "undo_mana", "source": dual.ref})
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.cast_for(game, "B", response, [creature.ref])
        self.resolve_top(game)
        self.assertEqual(5, int(game.engine._effective_card_data(game.state.cards[creature.object_id])["power"]))
        self.assertEqual((life, 0), (game.state.players["B"].life, game.state.players["B"].mana_pool["G"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 2, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_actual_automatic_payment_places_all_triggers_over_the_paid_spell_in_apnap_order(self):
        game = self.session(10612002)
        manabarbs, burning = self.sources(game)
        basic = self.add(game.engine, "Mountain")
        dual = self.add(game.engine, "Tropical Island")
        spell = self.add(game.engine, "Lightning Strike", zone="hand")
        scenario.prepare_checkpoint(self, game, spell)
        life_a, life_b = (game.state.players[seat].life for seat in "AB")
        self.cast_for(game, "A", spell, ["B"])
        self.until(game, lambda current: len(self.land_triggers(current)) == 3)
        self.assertEqual(spell.object_id, game.state.stack[0].card_object_id)
        self.assertEqual([manabarbs.object_id, manabarbs.object_id, burning.object_id],
                         [item.source_object_id for item in self.land_triggers(game)])
        self.assertEqual({"A"}, {item.context["player"] for item in self.land_triggers(game)})
        self.assertTrue(all(game.state.cards[card.object_id].tapped for card in (basic, dual)))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        game = self.replay(game, load=True)
        for _ in range(3):
            self.resolve_top(game)
        self.assertEqual((life_a - 3, life_b), (game.state.players["A"].life, game.state.players["B"].life))
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.resolve_top(game)
        self.assertEqual(life_b - 3, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_actual_automatic_payment_finishes_the_activation_before_placing_its_trigger(self):
        game = self.session(10612006)
        manabarbs, _ = self.sources(game)
        forest = self.add(game.engine, "Forest")
        dual = self.add(game.engine, "Tropical Island", seat="B")
        tapper = self.add(game.engine, "Icy Manipulator")
        scenario.prepare_checkpoint(self, game, tapper)
        life = game.state.players["A"].life
        self.activate(game, "A", tapper, targets=[dual.ref], pay="auto")
        self.until(game, lambda current: len(self.land_triggers(current)) == 1)
        self.assertEqual([tapper.object_id, manabarbs.object_id],
                         [item.source_object_id for item in game.state.stack])
        self.assertTrue(game.state.cards[forest.object_id].tapped)
        self.assertTrue(game.state.cards[tapper.object_id].tapped)
        self.assertFalse(game.state.cards[dual.object_id].tapped)
        self.resolve_top(game)
        self.assertEqual(life - 1, game.state.players["A"].life)
        self.assertFalse(game.state.cards[dual.object_id].tapped)
        self.resolve_top(game)
        self.assertTrue(game.state.cards[dual.object_id].tapped)
        self.assertFalse(self.land_triggers(game))
        self.replay(game, load=True)

    def test_actual_zero_land_mana_nonland_mana_and_ordinary_tap_do_not_trigger(self):
        game = self.session(10612003)
        self.sources(game)
        zero = self.add(game.engine, "Gaea's Cradle")
        artifact = self.add(game.engine, "Sol Ring")
        tapper = self.add(game.engine, "Icy Manipulator")
        forest = self.add(game.engine, "Forest")
        for card in (zero, artifact, tapper):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 1})
        life = game.state.players["A"].life
        self.activate(game, "A", zero)
        self.assertTrue(game.state.cards[zero.object_id].tapped)
        self.assertEqual(0, game.state.players["A"].mana_pool["G"])
        self.assertFalse(self.land_triggers(game))
        self.activate(game, "A", artifact)
        self.assertEqual(3, game.state.players["A"].mana_pool["C"])
        self.assertFalse(self.land_triggers(game))
        self.activate(game, "A", tapper, targets=[forest.ref], pay="auto")
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[forest.object_id].tapped)
        self.assertFalse(self.land_triggers(game))
        self.assertEqual(life, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_actual_multiple_mana_units_create_only_one_occurrence_per_observer(self):
        game = self.session(10612004)
        self.sources(game)
        tomb = self.add(game.engine, "Ancient Tomb")
        scenario.prepare_checkpoint(self, game, tomb)
        life = game.state.players["A"].life
        self.activate(game, "A", tomb)
        self.assertEqual(2, game.state.players["A"].mana_pool["C"])
        self.assertEqual(2, len(self.land_triggers(game)))
        self.assertEqual(life - 2, game.state.players["A"].life)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 4, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_versionless_checkpoint_keeps_the_historical_reversible_mana_action(self):
        game = self.session(10612005)
        self.sources(game)
        land = self.add(game.engine, "Forest")
        self.prepare(game)
        game.state.land_mana_tap_event_version = None
        self.checkpoint(game)
        self.activate(game, "A", land)
        self.assertFalse(self.land_triggers(game))
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        game = self.replay(game, load=True)
        self.assertNotIn(LAND_MANA_TAP_VERSION_FIELD, game.state.to_dict())
        self.assertNotIn(LAND_MANA_TAP_VERSION_FIELD, format_state_versions(game.state))
        for malformed in (None, False, 2):
            with self.assertRaises(ValueError):
                GameState.from_dict({**game.state.to_dict(), LAND_MANA_TAP_VERSION_FIELD: malformed})
        undo, = (row["id"] for row in self.actions(game, "A")
                 if row.get("action") == "undo_mana" and row.get("source") == land.ref)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": undo})
        self.assertEqual(0, game.state.players["A"].mana_pool["G"])
        self.assertFalse(game.state.cards[land.object_id].tapped)
        self.replay(game, load=True)


@bind_witness_methods(OrdinaryLandManaTapDamageTests, "actions", "activate", "land_triggers")
@bind_witness_methods(OptionalResultFollowupFixture, "finish_turn")
class QualifiedLandManaTapTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import DB_PATH
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.db = CardDatabase(DB_PATH)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Land mana triggers",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    tearDownClass = native_fixture.native_database_teardown(temporary_attribute=None)

    def session(self, seed):
        from common import DB_PATH

        game = super().session(seed)
        self.assertTrue(self.db.path.samefile(DB_PATH))
        self.assertIs(game.engine.card_db, self.db)
        return game

    def replay(self, session, *, load=False):
        self.assertIs(session.engine.card_db, self.db)
        resumed = super().replay(session, load=load)
        if load:
            self.assertIs(resumed.engine.card_db, self.db)
        return resumed

    def test_willow_hexproof_rejects_opponent_but_allows_controller_target(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game = self.session(10612814)
        willow = self.add(game.engine, "Autumn Willow, Harmony")
        bear = self.add(game.engine, "Runeclaw Bear", seat="B")
        own = self.add(game.engine, "Giant Growth", zone="hand")
        other = self.add(game.engine, "Giant Growth", seat="B", zone="hand", ref="other-growth")
        self.assert_closed(game, willow)
        self.assert_closed(game, own)
        self.prepare(game, mana={"G": 1})
        game.state.players["B"].mana_pool.update({"G": 1})
        self.checkpoint(game)
        self.priority(game, "B")
        offered = self.action(game, "B", other)
        legal = offered["target_schema"]["legal_refs"]
        self.assertIn(bear.ref, legal)
        self.assertNotIn(willow.ref, legal)
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:B", {"action_id": offered["id"], "targets": [willow.ref], "pay": "auto"},
        )
        self.cast_for(game, "B", other, [bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, int(game.engine._effective_card_data(game.state.cards[bear.object_id])["power"]))
        self.cast_for(game, "A", own, [willow.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(6, int(game.engine._effective_card_data(game.state.cards[willow.object_id])["power"]))
        self.replay(game, load=True)

    def test_firecat_blocked_attack_assigns_lethal_and_tramples_over(self):
        game = self.session(10612815)
        cat = self.add(game.engine, "Savage Firecat", zone="hand")
        bear = self.add(game.engine, "Runeclaw Bear", seat="B")
        scenario.prepare_checkpoint(self, game, cat, mana={"R": 2, "C": 3})
        self.cast_for(game, "A", cat)
        self.assertIsNone(self.resolve(game))
        for next_player in "BCDA":
            self.finish_turn(game)
            self.assertEqual(next_player, game.state.active_player)
        current = game.state.cards[cat.object_id]
        self.assertEqual({"+1/+1": 7}, current.counters)
        life = game.state.players["B"].life
        self.attack(game, [(current, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {bear.ref: current.ref}})
        self.assertEqual([bear.object_id], game.state.combat.blockers[cat.object_id])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.damage")
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "a": "dmg", "assignments": [
                {"source": current.ref, "target": bear.ref, "amount": 2},
                {"source": current.ref, "target": "B", "amount": 5},
            ],
        })
        self.assertEqual(life - 5, game.state.players["B"].life)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        survivor = game.state.cards[cat.object_id]
        self.assertEqual(("battlefield", 2), (survivor.zone, survivor.marked_damage))
        self.replay(game, load=True)

    def test_firecat_entry_and_one_counter_per_own_tap_only(self):
        game = self.session(10612801)
        cat = self.add(game.engine, "Savage Firecat", zone="hand")
        tomb = self.add(game.engine, "Ancient Tomb")
        foreign = self.add(game.engine, "Mountain", seat="B")
        ring = self.add(game.engine, "Sol Ring")
        scenario.prepare_checkpoint(self, game, cat, mana={"R": 2, "C": 3})
        self.cast_for(game, "A", cat)
        self.resolve_top(game)
        current = game.state.cards[cat.object_id]
        self.assertEqual({"+1/+1": 7}, current.counters)
        self.assertIn("trample", game.engine._combat_keywords(current))
        self.activate(game, "A", ring)
        self.activate(game, "B", foreign)
        self.assertFalse(self.land_triggers(game))
        self.activate(game, "A", tomb)
        self.assertEqual(4, game.state.players["A"].mana_pool["C"])
        pending, = self.land_triggers(game)
        self.assertEqual((cat.object_id, "A"), (pending.source_object_id, pending.context["player"]))
        self.assertEqual({"+1/+1": 7}, game.state.cards[cat.object_id].counters)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 6}, game.state.cards[cat.object_id].counters)
        self.replay(game, load=True)

    def test_firecat_new_incarnation_does_not_pay_the_old_trigger(self):
        game = self.session(10612802)
        source = self.add(game.engine, "Savage Firecat")
        source.counters["+1/+1"] = 3
        forest = self.add(game.engine, "Forest")
        blink = self.add(game.engine, "Planar Incision", zone="hand")
        scenario.prepare_checkpoint(self, game, source, blink, mana={"U": 1, "C": 1})
        original = source.logical_object_id
        self.activate(game, "A", forest)
        self.assertEqual(1, len(self.land_triggers(game)))
        self.cast_for(game, "A", blink, [source.ref])
        self.resolve_top(game)
        current = game.state.cards[source.object_id]
        self.assertNotEqual(original, current.logical_object_id)
        self.assertEqual({"+1/+1": 8}, current.counters)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 8}, game.state.cards[source.object_id].counters)
        self.replay(game, load=True)

    def test_sanctimony_opposing_mountain_optional_private_choice(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        for choice in ("decline", "apply"):
            with self.subTest(choice=choice):
                game = self.session(10612803)
                source = self.add(game.engine, "Sanctimony")
                own = self.add(game.engine, "Mountain")
                forest = self.add(game.engine, "Forest", seat="B")
                mountain = self.add(game.engine, "Stomping Ground", seat="B")
                private = self.add(game.engine, "Lightning Strike", seat="C", zone="hand", ref="hidden-strike")
                response = self.add(game.engine, "Disenchant", zone="hand")
                scenario.prepare_checkpoint(self, game, source, response, mana={"C": 1, "W": 1})
                life = game.state.players["A"].life
                self.activate(game, "A", own)
                self.activate(game, "B", forest)
                self.assertFalse(self.land_triggers(game))
                self.activate(game, "B", mountain, ability="intrinsic_forest")
                pending, = self.land_triggers(game)
                self.assertTrue(pending.context["land_mountain"])
                self.assertEqual("B", pending.context["player"])
                self.assertEqual(life, game.state.players["A"].life)
                self.cast_for(game, "A", response, [source.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, list(decision.actors)))
                game = self.replay(game, load=True)
                for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                    self.assertNotIn(private.ref, json.dumps(game.packet(principal, full=True)))
                command = {"action_id": "choose", "choice": choice}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(life + int(choice == "apply"), game.state.players["A"].life)
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_scald_basic_and_dual_islands_lock_player_even_after_source_departure(self):
        game = self.session(10612804)
        source = self.add(game.engine, "Scald")
        basic = self.add(game.engine, "Island")
        forest = self.add(game.engine, "Forest")
        dual = self.add(game.engine, "Tropical Island", seat="B")
        response = self.add(game.engine, "Disenchant", zone="hand")
        scenario.prepare_checkpoint(self, game, source, response, mana={"W": 1, "C": 1})
        self.activate(game, "A", forest)
        self.assertFalse(self.land_triggers(game))
        self.activate(game, "A", basic)
        first, = self.land_triggers(game)
        self.assertTrue(first.context["land_island"])
        self.assertEqual(40, game.state.players["A"].life)
        self.resolve_top(game)
        self.assertEqual(39, game.state.players["A"].life)
        self.activate(game, "B", dual, ability="intrinsic_forest")
        second, = self.land_triggers(game)
        self.assertEqual((True, False, "B"), (second.context["land_island"], second.context["land_basic"],
                                             second.context["player"]))
        self.assertEqual(1, game.state.players["B"].mana_pool["G"])
        self.cast_for(game, "A", response, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((39, 39), tuple(game.state.players[p].life for p in "AB"))
        self.replay(game, load=True)

    def test_price_of_glory_off_turn_automatic_payment_and_source_departure(self):
        game = self.session(10612805)
        price = self.add(game.engine, "Price of Glory")
        own = self.add(game.engine, "Forest")
        red = self.add(game.engine, "Mountain", seat="B")
        blue = self.add(game.engine, "Island", seat="B")
        bolt = self.add(game.engine, "Lightning Strike", seat="B", zone="hand")
        answer = self.add(game.engine, "Disenchant", zone="hand")
        scenario.prepare_checkpoint(self, game, price, bolt, answer, mana={"C": 1, "W": 1})
        self.activate(game, "A", own)
        self.assertFalse(self.land_triggers(game))
        self.cast_for(game, "B", bolt, ["C"])
        self.until(game, lambda current: len(self.land_triggers(current)) == 2)
        self.assertEqual(bolt.object_id, game.state.stack[0].card_object_id)
        self.assertFalse(any(game.state.players["B"].mana_pool.values()))
        self.assertEqual({red.logical_object_id, blue.logical_object_id},
                         {i.context["event_counter_recipient"]["logical_object_id"] for i in self.land_triggers(game)})
        self.assertTrue(all(not i.targets and i.context["player"] == "B" for i in self.land_triggers(game)))
        self.cast_for(game, "A", answer, [price.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[price.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in (red, blue)))
        self.assertEqual("battlefield", game.state.cards[own.object_id].zone)
        self.assertEqual(40, game.state.players["C"].life)
        self.resolve_top(game)
        self.assertEqual(37, game.state.players["C"].life)
        self.replay(game, load=True)

    def test_price_of_glory_rechecks_turn_and_never_destroys_a_new_incarnation(self):
        from types import SimpleNamespace
        from quorune.rules.event_subscriptions import source_event_intervening_recheck

        game = self.session(10612806)
        source = self.add(game.engine, "Price of Glory")
        land = self.add(game.engine, "Dryad Arbor", seat="B")
        land.acquired_control_turn_count = -1
        blink = self.add(game.engine, "Planar Incision", zone="hand")
        scenario.prepare_checkpoint(self, game, source, blink, mana={"C": 1, "U": 1})
        self.activate(game, "B", land, ability="intrinsic_forest")
        item, = self.land_triggers(game)
        program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if p.event == LAND_MANA_TAP_EVENT)
        for active in ("A", "B"):
            state = SimpleNamespace(players=game.state.players, active_player=active,
                                    config=game.state.config, turn_order=game.state.turn_order)
            self.assertIs(active != "B", source_event_intervening_recheck(
                SimpleNamespace(state=state), program, context=item.context, controller="A", source_object_id=source.object_id))
        original = item.context["card_object_identity"]
        self.cast_for(game, "A", blink, [land.ref])
        self.resolve_top(game)
        self.assertNotEqual(original, game.state.cards[land.object_id].logical_object_id)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.replay(game, load=True)

    def test_price_of_glory_shared_turn_members_at_occurrence_and_recheck(self):
        from types import SimpleNamespace
        from quorune.event_counter_reference import event_counter_recipient_context
        from quorune.rules.event_subscriptions import source_event_intervening_recheck
        from quorune.trigger_discovery import semantic_event_condition_matches
        from quorune.triggered_mana import TapManaSource, queue_mana_tap_triggers

        game = self.session(10612810)
        observer = self.add(game.engine, "Price of Glory")
        self.assert_closed(game, observer)
        program, = (p for p in game.engine.semantics.programs_for_oracle(observer.oracle_id)
                    if p.event == LAND_MANA_TAP_EVENT)
        land = TapManaSource("land", "land:1", "forest", frozenset({"land"}), frozenset({"forest"}), frozenset())
        # Exercise the publisher with the original land snapshot, even if the
        # mana producer is no longer present when its ability finishes.
        for config, own_turn, other_turn in (
            (SimpleNamespace(format_name="two_headed_giant", giant_teams=dict(A="x", B="y", C="x", D="y")),
             "AC", "BD"),
            (SimpleNamespace(format_name="archenemy", archenemy_seat="D"), "ABC", "D"),
        ):
            with self.subTest(profile=config.format_name):
                state = SimpleNamespace(config=config, players=game.state.players, turn_order=tuple("ABCD"),
                                        cards={}, active_player="A",
                                        land_mana_tap_event_version=game.state.land_mana_tap_event_version)
                events = []
                host = SimpleNamespace(state=state, semantics=game.engine.semantics,
                                       _dispatch_semantic_event=lambda event, facts: events.append((event, facts)))
                for actor in own_turn + other_turn:
                    state.active_player = "A"
                    events.clear()
                    queue_mana_tap_triggers(host, actor, land, {"G": 1})
                    facts, = (row for event, row in events if event == LAND_MANA_TAP_EVENT)
                    self.assertIs(actor in other_turn, facts["land_tap_off_turn"])
                    self.assertIs(actor in other_turn, semantic_event_condition_matches(
                        host, program.event_condition, source=observer, context=facts))
                    if actor in own_turn:
                        continue
                    context = {"event": LAND_MANA_TAP_EVENT, **facts,
                               **event_counter_recipient_context(program, LAND_MANA_TAP_EVENT, facts)}
                    # Start with an off-turn event, then move to that player's
                    # team's turn. The sealed fact cannot replace the recheck.
                    for anchor, expected in (("A", True), (other_turn[0], False)):
                        state.active_player = anchor
                        self.assertIs(expected, source_event_intervening_recheck(
                            host, program, context=context, controller=observer.controller,
                            source_object_id=observer.object_id))

    def test_willow_actual_entry_token_and_summoning_sickness(self):
        game = self.session(10612807)
        willow = self.add(game.engine, "Autumn Willow, Harmony", zone="hand")
        scenario.prepare_checkpoint(self, game, willow, mana={"G": 2, "C": 3})
        self.cast_for(game, "A", willow)
        self.resolve_top(game)
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(willow.object_id, game.state.stack[-1].source_object_id)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[willow.object_id]
        self.assertIn("hexproof", game.engine._combat_keywords(current))
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        data = game.engine._effective_card_data(token)
        types, subtypes, _ = game.engine._type_parts(data["type_line"])
        self.assertTrue({"land", "creature"} <= set(types))
        self.assertTrue({"forest", "dryad"} <= set(subtypes))
        self.assertEqual((1, 1), (int(data["power"]), int(data["toughness"])))
        self.assertEqual({"G"}, set(data["colors"]))
        self.assertFalse(any(row["id"].startswith(f"activate:{token.ref}:") for row in self.actions(game, "A")))
        for next_player in "BCDA":
            self.finish_turn(game)
            self.assertEqual(next_player, game.state.active_player)
        self.activate(game, "A", game.state.cards[token.object_id], ability="intrinsic_forest")
        self.assertEqual(2, game.state.players["A"].mana_pool["G"])
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_willow_intersection_and_controller_manual_and_automatic(self):
        for automatic in (False, True):
            with self.subTest(automatic=automatic):
                game = self.session(10612808)
                willow = self.add(game.engine, "Autumn Willow, Harmony")
                land = self.add(game.engine, "Dryad Arbor")
                land.acquired_control_turn_count = -1
                foreign = self.add(game.engine, "Dryad Arbor", seat="B", ref="foreign-arbor")
                foreign.acquired_control_turn_count = -1
                if automatic:
                    spell = self.add(game.engine, "Runeclaw Bear", zone="hand")
                else:
                    plain = self.add(game.engine, "Forest")
                scenario.prepare_checkpoint(self, game, willow)
                self.activate(game, "B", foreign, ability="intrinsic_forest")
                self.assertEqual(1, game.state.players["B"].mana_pool["G"])
                if automatic:
                    self.cast_for(game, "A", spell)
                    self.assertEqual(["spell"], [item.kind for item in game.state.stack])
                    self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                else:
                    self.activate(game, "A", plain)
                    self.assertEqual(1, game.state.players["A"].mana_pool["G"])
                    self.activate(game, "A", land, ability="intrinsic_forest")
                    self.assertFalse(game.state.stack)
                    self.assertEqual(3, game.state.players["A"].mana_pool["G"])
                self.assertTrue(game.state.cards[land.object_id].tapped)
                self.assertEqual([{"source": willow.ref, "producer": land.ref, "bundle": {"G": 1}}],
                                 [event.details for event in game.state.events if event.code == "mana.triggered"])
                self.replay(game, load=True)

    def test_zero_nonmana_and_unpaid_taps_do_not_trigger(self):
        from quorune.triggered_mana import (
            TapManaSource, _subject_matches, fixed_triggered_mana_spec, queue_mana_tap_triggers,
        )

        game = self.session(10612809)
        source = self.add(game.engine, "Price of Glory")
        zero = self.add(game.engine, "Gaea's Cradle", seat="B")
        island = self.add(game.engine, "Island", seat="B")
        tapper = self.add(game.engine, "Icy Manipulator")
        scenario.prepare_checkpoint(self, game, source, zero, tapper, mana={"C": 1})
        self.activate(game, "B", zero)
        self.assertTrue(game.state.cards[zero.object_id].tapped)
        self.assertFalse(any(game.state.players["B"].mana_pool.values()))
        self.assertFalse(self.land_triggers(game))
        self.activate(game, "A", tapper, targets=[island.ref], pay="auto")
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[island.object_id].tapped)
        self.assertEqual("battlefield", game.state.cards[island.object_id].zone)
        self.replay(game, load=True)

        admission, registry = register_card(self.db, self.registry, "Autumn Willow, Harmony")
        self.assertTrue(admission["strict_capability_ready"], admission["blockers"])
        willow = self.db.lookup("Autumn Willow, Harmony", fuzzy=False)
        spec, = (fixed_triggered_mana_spec(p) for p in registry.programs_for_oracle(willow.oracle_id)
                 if p.event == "mana.tap.production")
        snapshot = TapManaSource(island.object_id, island.logical_object_id, island.ref,
                                 frozenset({"land", "creature"}), frozenset({"island"}), frozenset())
        self.assertTrue(_subject_matches(spec, snapshot))
        self.assertFalse(_subject_matches(spec, replace(snapshot, types=frozenset({"creature"}))))
        self.assertFalse(_subject_matches(spec, replace(snapshot, types=frozenset({"land"}))))
        unpaid = replace(snapshot, paid_tap=False)
        self.assertFalse(_subject_matches(spec, unpaid))
        with patch.object(game.engine, "_dispatch_semantic_event") as dispatch:
            queue_mana_tap_triggers(game.engine, "B", unpaid, {"U": 1})
            dispatch.assert_not_called()

    def _assert_land_tap_declaration_withdrawn(self, program, authority, profile):
        # Recompute the remaining direct set even when the removed supplier is
        # still reachable through another owner. Willow has no remaining IDs.
        deps = [d for d in program.capability_dependencies if d != authority]
        closure = self.registry.closure(deps, profile=profile).to_dict() if deps else None
        if closure is not None:
            self.assertTrue(closure["trusted"], closure)
        stripped = replace(program, capability_dependencies=deps, capability_closure=closure)
        result = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile=profile)
        self.assertFalse(result["strict"])
        self.assertEqual(closure, result["capability_closure"])
        self.assertIn("capability:undeclared_runtime_dependency:" + authority, result["blockers"])
        self.assertNotIn("capability:closure_binding_mismatch", result["blockers"])
        self.assertNotIn("capability:closure_untrusted", result["blockers"])

    def _assert_land_tap_compiler_withdrawal(self, card, live, withdrawn, authority, profile):
        denied = compile_oracle_card(card, capability_registry=withdrawn, capability_profile=profile)
        before = live.faces[0].nodes
        after = denied.faces[0].nodes
        self.assertEqual([(n.node_id, n.event, n.template_id, n.text) for n in before],
                         [(n.node_id, n.event, n.template_id, n.text) for n in after])
        self.assertTrue(all(n.exact for n in after[:-1]))
        node = after[-1]
        self.assertFalse(node.exact)
        self.assertIsNone(node.target_schema)
        self.assertCountEqual(before[-1].capability_dependencies, node.capability_dependencies)
        issues = [issue for issue in denied.material_residuals if issue.residual_id in node.residual_ids]
        self.assertTrue(issues)
        self.assertTrue(all(issue.span == node.span for issue in issues))
        blockers = {b for issue in issues for b in issue.blockers}
        self.assertEqual({f"capability:status:{authority}:blocked"},
                         {b for b in blockers if b.startswith("capability:status:")})
        self.assertFalse(any("evidence_index:unverified" in b for b in blockers))

    def test_land_mana_triggers_require_verified_owners_and_direct_declarations(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.triggered_mana import is_triggered_mana_ability
        from quorune.triggered_mana_model import FIXED_TRIGGERED_MANA_EVENT
        from scripts.update_capability_evidence import discover_tests

        profile = "commander_review"
        ordinary = ("Savage Firecat", "Sanctimony", "Scald", "Price of Glory")
        willow = "Autumn Willow, Harmony"
        # Independent expectations for the printed clauses. Each single-row
        # withdrawal is shared across all the cards that directly require it.
        suppliers = {
            "trigger.event.normalized_public_action": ordinary,
            "trigger.effect.fixed_event": ordinary,
            "trigger.placement.apnap": ordinary,
            "counter.removal.fixed_effect": ("Savage Firecat",),
            "counter.removal.fixed_source_effect": ("Savage Firecat",),
            "effect.choice.optional_fixed": ("Sanctimony",),
            "life.change.effect": ("Sanctimony",),
            "resolution.event_player.fixed_result": ("Scald",),
            "resolution.event_player.fixed_damage": ("Scald",),
            "damage.amount.positive": ("Scald",),
            "damage.result.player_life": ("Scald",),
            "damage.source.stack_current_or_lki": ("Scald",),
            "permanent.destroy.effect": ("Price of Glory",),
            "resolution.event_object.fixed_result": ("Price of Glory",),
            "mana.triggered.fixed_output": (willow,),
        }
        original_ids = {
            willow: "01f9cfd9-47da-4dbe-a21e-53eccad3864a",
            "Savage Firecat": "084e11d9-dd1d-4e8e-afc1-9be4ee04a510",
            "Scald": "1de0b522-f12a-4597-9d5f-9a246443487e",
            "Sanctimony": "2fc7740a-dfa4-4279-8822-3f7c93e6b685",
            "Price of Glory": "35064a72-c052-496f-8f1a-6dbc5e617d3f",
        }
        fixtures = ROOT / "tests/fixtures"
        originals = [json.loads((fixtures / filename).read_text(encoding="utf-8")) for filename in (
            "land-mana-tap-triggers-cards.json", "event-player-fixed-damage-cards.json",
        )]
        controls = {}
        for name in (*ordinary, willow):
            card = self.db.lookup(name, fuzzy=False)
            self.assertEqual(original_ids[name], card.oracle_id)
            self.assertFalse(card.faces)
            row, = (item for data in originals for item in data["cards"] if item.get("oracle_id") == card.oracle_id)
            for field in ("name", "layout", "type_line", "mana_cost", "power", "toughness", "oracle_text"):
                self.assertEqual(row[field], getattr(card, field), (name, field))
            self.assertCountEqual(
                [(r["published_at"], r["source"], r["comment"]) for data in originals
                 for r in data.get("rulings", ()) if r["oracle_id"] == card.oracle_id],
                [(str(r.published_at), r.source, r.comment) for r in self.db.rulings(card)],
            )
            live = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
            self.assertEqual("exact", live.status, live.material_residuals)
            node = live.faces[0].nodes[-1]
            expected = {key for key, names in suppliers.items() if name in names}
            self.assertEqual("front:n3" if name in ("Savage Firecat", willow) else "front:n1", node.node_id)
            self.assertEqual(FIXED_TRIGGERED_MANA_EVENT if name == willow else LAND_MANA_TAP_EVENT, node.event)
            self.assertCountEqual(expected, node.capability_dependencies)
            self.assertIsNone(node.target_schema)
            admission, semantics = register_card(self.db, self.registry, name)
            self.assertTrue(admission["strict_capability_ready"], admission["blockers"])
            program, = (p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == node.event)
            self.assertIs(name == willow, is_triggered_mana_ability(program))
            self.assertIsNone(program.target_schema)
            bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=profile)
            self.assertTrue(bound["strict"], bound["blockers"])
            self.assertTrue(expected.issubset(bound["declared_capabilities"]))
            self.assertTrue(expected.issubset(bound["required_registered_capabilities"]))
            controls[name] = card, live, program

        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        data = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for authority, names in suppliers.items():
            rows = [{**row, "status": "blocked", "blockers": ["Withdraw one tap trigger authority"]}
                    if row["id"] == authority else row for row in data["capabilities"]]
            withdrawn = build_verified_capability_registry(
                {**data, "capabilities": rows}, declaration_source=declarations, discovered_test_ids=discovered)
            self.assertTrue(withdrawn.evidence_fingerprint)
            independent = ordinary[0] if willow in names else willow
            sibling = controls[independent][1].faces[0].nodes[-1]
            self.assertTrue(withdrawn.closure(sibling.capability_dependencies, profile=profile).trusted)
            for name in names:
                with self.subTest(name=name, authority=authority):
                    card, live, program = controls[name]
                    self._assert_land_tap_compiler_withdrawal(card, live, withdrawn, authority, profile)
                    self._assert_land_tap_declaration_withdrawn(program, authority, profile)

    def test_sanctimony_registered_choice_survives_control_changes(self):
        from quorune.semantic_choices.defaults import default_semantic_choice_registry
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.semantic_choices.optional_effect import OptionalEffectHandler
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game = self.session(10612811)
        source = self.add(game.engine, "Sanctimony")
        mountain = self.add(game.engine, "Mountain")
        game.engine.change_control(source.object_id, "C", reason="Before the opposing tap")
        scenario.prepare_checkpoint(self, game, source)
        self.assertEqual(("A", "C"), (source.owner, source.controller))
        self.activate(game, "A", mountain)
        trigger, = self.land_triggers(game)
        self.assertEqual(("C", "A"), (trigger.controller, trigger.context["player"]))
        game = self.replay(game, load=True)
        game.engine.change_control(source.object_id, "B", reason="After the opposing tap")
        self.checkpoint(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        decision = game.state.pending_decision
        self.assertEqual(["pilot:C"], game.pending_principals())
        registry = default_semantic_choice_registry()
        owner, frame = registry.decode_continuation(decision.continuation)
        self.assertIs(owner, registry.handler_for_operation("offer_optional_effect"))
        self.assertEqual(OptionalEffectHandler(), owner)
        self.assertEqual((trigger.ref, "C", "C"),
                         (frame.stack_ref, frame.semantic_frame.controller, frame.effect["player"]))
        with self.assertRaises(SemanticChoiceError):
            registry.decode_continuation({**decision.continuation, "handler_version": owner.schema_version + 1})
        command = {"action_id": "choose", "choice": "apply"}
        for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            self.assertIsNone(game.packet(viewer, full=True)["decision"])
            assert_rejected_action_preserves_state_hash(self, game, viewer, command)
        before = {s: game.state.players[s].life for s in "ABCD"}
        scenario.accepted_action(self, game.act, "pilot:C", {"action_id": "choose", "choice": "decline"})
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        self.assertEqual(before, {s: game.state.players[s].life for s in "ABCD"})
        self.replay(game, load=True)

    def test_land_tap_team_roles_reject_seat_only_mutants(self):
        from types import SimpleNamespace
        from quorune.rules.land_mana_tap_triggers import land_tap_off_turn
        from quorune.rules.team_combat import TeamCombat
        from quorune.team import TeamLedger
        from quorune.trigger_discovery import semantic_event_condition_matches

        game = self.session(10612812)
        observer = self.add(game.engine, "Sanctimony")
        self.assert_closed(game, observer)
        program, = game.engine.semantics.programs_for_oracle(observer.oracle_id)
        config = SimpleNamespace(format_name="two_headed_giant", giant_teams=dict(A="x", B="y", C="x", D="y"))
        state = SimpleNamespace(config=config, players=game.state.players, turn_order=tuple("ABCD"), active_player="A")

        def qualifies(actor):
            return semantic_event_condition_matches(SimpleNamespace(state=state), program.event_condition,
                source=observer, context={"player": actor, "land_mountain": True})

        self.assertTrue(qualifies("B"))
        self.assertTrue(land_tap_off_turn(state, "B"))
        self.assertFalse(qualifies("C"))
        self.assertFalse(land_tap_off_turn(state, "C"))
        with patch.object(TeamLedger, "are_opponents", lambda ledger, a, b: a != b):
            with self.assertRaisesRegex(AssertionError, "teammate is not an opponent"):
                self.assertFalse(qualifies("C"), "teammate is not an opponent")
        with patch.object(TeamCombat, "turn_members", return_value=("A",)):
            with self.assertRaisesRegex(AssertionError, "active teammate shares the turn"):
                self.assertFalse(land_tap_off_turn(state, "C"), "active teammate shares the turn")

    def test_land_tap_activator_and_type_mutants(self):
        from quorune import triggered_mana

        game = self.session(10612813)
        cat = self.add(game.engine, "Savage Firecat")
        cat.counters["+1/+1"] = 3
        scald = self.add(game.engine, "Scald")
        willow = self.add(game.engine, "Autumn Willow, Harmony", seat="B")
        island = self.add(game.engine, "Island", seat="B")
        game.engine.change_control(cat.object_id, "B", reason="Observe the new controller's tap")
        scenario.prepare_checkpoint(self, game, cat, scald, willow)

        def activate_and_check(session):
            self.activate(session, "B", session.state.cards[island.object_id])
            items = self.land_triggers(session)
            self.assertIn(cat.object_id, [i.source_object_id for i in items], "current Firecat controller")
            self.assertIn(scald.object_id, [i.source_object_id for i in items], "Island event")
            self.assertEqual(["A", "B"], [i.controller for i in items])
            self.assertFalse(session.state.players["B"].mana_pool.get("G", 0), "noncreature Island")
            self.assertEqual(1, session.state.players["B"].mana_pool["U"])

        # Each mutation must fail on its intended assertion in a fresh copy of the same position.
        for change, marker in (({"player": "A"}, "current Firecat controller"),
                               ({"land_island": False}, "Island event")):
            branch = self.replay(game, load=True)
            dispatch = branch.engine._dispatch_semantic_event

            def alter(event, context, **kwargs):
                if event == LAND_MANA_TAP_EVENT:
                    context = {**context, **change}
                return dispatch(event, context, **kwargs)

            with patch.object(branch.engine, "_dispatch_semantic_event", side_effect=alter):
                with self.assertRaisesRegex(AssertionError, marker):
                    activate_and_check(branch)
        branch = self.replay(game, load=True)
        with patch.object(triggered_mana, "_subject_matches", return_value=True):
            with self.assertRaisesRegex(AssertionError, "noncreature Island"):
                activate_and_check(branch)
        activate_and_check(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[cat.object_id].counters["+1/+1"])
        hit, = [e.details["damage_event"] for e in game.state.events if e.code == "effect.damage"]
        self.assertEqual((scald.logical_object_id, "B", 1, False),
                         (hit["source_logical_object_id"], hit["target"], hit["amount"], hit["combat"]))
        self.replay(game, load=True)


@bind_witness_methods(OrdinaryLandManaTapDamageTests, "actions", "activate")
class OrdinarySourceManaTapDamageTests(InheritedNativeFixture, unittest.TestCase):

    setUpClass = native_database_setup(
        filename="ordinary-source-mana-tap.sqlite3",
        sources=(
            "ordinary-land-mana-tap-damage-cards.json",
            "ordinary-source-mana-tap-damage-cards.json",
            "activation-result-views-cards.json",
            "activation-paid-result-slot-cards.json",
            "temporary-cast-restriction-cards.json",
        ),
        deck_name="Source taps for mana",
    )

    def druid(self, game, **source_kwargs):
        source = self.add(game.engine, "Zhur-Taa Druid", **source_kwargs)
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        return source

    def source_triggers(self, game):
        return [item for item in game.state.stack if item.context.get("event") == SOURCE_MANA_TAP_EVENT]


    def orchard(self, game, *, seat="A"):
        source = self.add(game.engine, "Forbidden Orchard", seat=seat)
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        return source

    def orchard_recipient(self, game, target):
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        previous = authoritative_state_hash(game.state)
        decisions = (("D", [target]), ("A", ["A"]), ("A", ["B", "C"]))
        for actor, targets in decisions:
            result = game.act("pilot:" + actor, {"action_id": "choose", "targets": targets})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(previous, authoritative_state_hash(game.state))
        self.target(game, "A", [target])
        trigger, = self.source_triggers(game)
        self.assertEqual([target], trigger.targets)
        return trigger

    def test_orchard_paid_mana_precedes_its_separate_target_and_selected_token(self):
        import json

        game = self.session(106_121_021)
        source = self.orchard(game)
        other = self.add(game.engine, "Forest")
        hidden = self.add(game.engine, "Stifle", seat="D", zone="hand", ref="orchard-hidden")
        scenario.prepare_checkpoint(self, game)
        self.activate(game, "A", other, ability="intrinsic_forest")
        self.assertFalse(self.source_triggers(game))
        self.activate(game, "A", source, ability="ab1", mana_output={"U": 1})
        self.assertEqual((1, 1), tuple(game.state.players["A"].mana_pool[color] for color in "GU"))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(any(permanent.is_token for permanent in game.state.cards.values()))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        game = self.replay(game, load=True)
        trigger = self.orchard_recipient(game, "C")
        self.assertEqual((source.object_id, "A", source.logical_object_id),
                         (trigger.source_object_id, trigger.controller, trigger.context["card_object_identity"]))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        token, = (permanent for permanent in game.state.cards.values() if permanent.is_token)
        self.assertEqual(("C", "C", "battlefield", "Spirit Token"),
                         (token.owner, token.controller, token.zone, token.printed_name))
        characteristics = game.engine._effective_card_data(token)
        self.assertEqual(([], "1", "1"),
                         (characteristics["colors"], str(characteristics["power"]), str(characteristics["toughness"])))
        self.assertTrue(characteristics["type_line"].endswith("Spirit"))
        self.assertEqual(1, game.state.players["A"].mana_pool["U"])
        self.replay(game, load=True)

    def test_orchard_automatic_payment_queues_the_counterable_trigger_above_the_paid_spell(self):
        game = self.session(106_121_023)
        source = self.orchard(game)
        paid = self.add(game.engine, "Silence", zone="hand")
        answer = self.add(game.engine, "Stifle", seat="B", zone="hand")
        for card in (paid, answer):
            self.assert_closed(game, card)
        self.prepare(game)
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", paid)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual(paid.object_id, game.state.stack[0].card_object_id)
        trigger = self.orchard_recipient(game, "B")
        self.assertEqual(trigger.ref, game.state.stack[-1].ref)
        game = self.replay(game, load=True)
        self.cast_for(game, "B", answer, [trigger.ref])
        self.resolve_top(game)
        self.assertEqual([paid.object_id], [item.card_object_id for item in game.state.stack])
        self.assertFalse(any(permanent.is_token for permanent in game.state.cards.values()))
        self.resolve_top(game)
        self.replay(game, load=True)

    def test_orchard_ordinary_tap_does_not_produce_the_token_trigger(self):
        game = self.session(106_121_024)
        source = self.orchard(game)
        self.add(game.engine, "Forest")
        tapper = self.add(game.engine, "Icy Manipulator")
        scenario.prepare_checkpoint(self, game, tapper)
        self.activate(game, "A", tapper, targets=[source.ref], pay="auto")
        self.resolve_top(game)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(self.source_triggers(game))
        self.assertFalse(any(permanent.is_token for permanent in game.state.cards.values()))
        self.replay(game, load=True)

    def test_orchard_compiler_and_runtime_require_the_exact_source_and_opponent_target(self):
        from unittest.mock import patch
        from quorune.triggered_mana_model import SOURCE_MANA_TAP_TOKEN_CAPABILITY

        card = self.db.lookup("Forbidden Orchard", fuzzy=False)
        profile = "commander_review"
        binding, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        trigger, = (program for program in semantics.programs_for_oracle(card.oracle_id)
                    if program.event == SOURCE_MANA_TAP_EVENT)
        self.assertEqual(source_mana_tap_condition(), trigger.event_condition)
        self.assertEqual("opponent", trigger.target_schema["player_relation"])
        self.assertIn(SOURCE_MANA_TAP_TOKEN_CAPABILITY, trigger.capability_dependencies)
        stripped = tuple(dependency for dependency in trigger.capability_dependencies
                         if dependency != SOURCE_MANA_TAP_TOKEN_CAPABILITY)
        for changed in (
            replace(trigger, event_condition={"field": "player", "op": "eq", "value": "$source.controller"}),
            replace(trigger, target_schema={**trigger.target_schema, "player_relation": "any"}),
            replace(trigger, effects=[{**trigger.effects[0], "quantity": True}]),
            replace(trigger, capability_dependencies=stripped,
                    capability_closure=self.registry.closure(stripped, profile=profile).to_dict()),
        ):
            with self.subTest(changed=changed):
                self.assertFalse(bind_semantic_program_runtime(
                    changed, capability_registry=self.registry, profile=profile,
                )["strict"])
        for changed in (
            card.oracle_text.replace("target opponent", "target player"),
            card.oracle_text.replace("1/1", "2/2"),
            card.oracle_text.replace("for mana", "during your turn"),
        ):
            with self.subTest(changed=changed):
                self.assertNotEqual("exact", compile_oracle_card(
                    replace(card, oracle_text=changed), capability_registry=self.registry,
                ).status)
        with patch("quorune.compiler.fixed_public_action_event_bindings._source_mana_tap_token_spec",
                   return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry).status)

    def test_orchard_requires_original_mana_tap_and_exact_target_token_result(self):
        from quorune.compiler.fixed_public_action_event_bindings import _source_mana_tap_target_token_spec
        from quorune.fixed_token_production import fixed_token_player_target_schema
        from quorune.rules import event_player_result_shapes
        from quorune.triggered_mana_model import (
            SOURCE_MANA_TAP_TARGET_TOKEN_CAPABILITY, SOURCE_MANA_TAP_TARGET_TOKEN_TEMPLATE,
            SOURCE_MANA_TAP_TOKEN_CAPABILITY, source_mana_tap_spirit_effect,
        )

        name = "Forbidden Orchard"
        card = self.db.lookup(name, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        with patch("quorune.compiler.fixed_public_action_event_bindings._source_mana_tap_token_spec",
                   side_effect=_source_mana_tap_target_token_spec):
            ir = compile_oracle_card(card, **options)
            admitted, semantics = register_card(self.db, self.registry, name)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        mana, trigger = ir.faces[0].nodes
        self.assertEqual(("mana_ability", "activate"), (mana.kind, mana.event))
        self.assertEqual(SOURCE_MANA_TAP_EVENT, trigger.event)
        self.assertIn(SOURCE_MANA_TAP_TARGET_TOKEN_CAPABILITY, trigger.capability_dependencies)
        self.assertEqual(source_mana_tap_condition(), trigger.event_condition)
        self.assertEqual(fixed_token_player_target_schema("opponent"), trigger.target_schema)
        self.assertEqual((source_mana_tap_spirit_effect(),), tuple(trigger.effects))
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        runtime, = semantics.programs_for_oracle(card.oracle_id, event=SOURCE_MANA_TAP_EVENT)
        self.assertEqual(SOURCE_MANA_TAP_TARGET_TOKEN_TEMPLATE, runtime.provenance["template_id"])
        self.assertNotIn(SOURCE_MANA_TAP_TOKEN_CAPABILITY, runtime.capability_dependencies)
        invalid = replace(runtime, target_schema=fixed_token_player_target_schema("any"))
        self.assertFalse(bind_semantic_program_runtime(
            invalid, capability_registry=self.registry, profile="commander_review",
        )["strict"])
        for text in (
            card.oracle_text.replace("for mana", "during your turn"),
            card.oracle_text.replace("target opponent", "target player"),
            card.oracle_text.replace("a 1/1 colorless Spirit", "a 2/2 white Spirit"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(replace(card, oracle_text=text), **options).status)
        with patch.object(event_player_result_shapes, "_source_mana_tap_target_token_dependencies",
                          side_effect=event_player_result_shapes._source_mana_tap_token_dependencies):
            mismatched = bind_semantic_program_runtime(
                runtime, capability_registry=self.registry, profile="commander_review",
            )
        self.assertFalse(mismatched["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{SOURCE_MANA_TAP_TOKEN_CAPABILITY}",
                      mismatched["blockers"])

    def choose_orchard_opponent(self, game, opponent):
        decision = game.state.pending_decision
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        before = authoritative_state_hash(game.state)
        action = {"action_id": "choose", "targets": [opponent]}
        self.assertFalse(game.act("pilot:B", action).ok)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": ["A"]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", action)

    def assert_spirit(self, game, opponent):
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertEqual((opponent, opponent), (token.owner, token.controller))
        data = game.engine._effective_card_data(token)
        self.assertEqual("Creature — Spirit", data["type_line"])
        self.assertEqual([], list(data["colors"]))
        self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, stat)
                                       for stat in ("power", "toughness")))

    def test_orchard_explicit_mana_leaves_one_ordinary_opponent_target_and_replays(self):
        game = self.session(106_121_006)
        land = self.orchard(game)
        scenario.prepare_checkpoint(self, game, mana={})
        self.activate(game, "A", land, ability="ab1", mana_output={"U": 1})
        self.assertEqual(1, game.state.players["A"].mana_pool["U"])
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        game = self.replay(game, load=True)
        self.choose_orchard_opponent(game, "C")
        trigger, = self.source_triggers(game)
        self.assertEqual((land.object_id, ["C"]), (trigger.source_object_id, trigger.targets))
        self.resolve_top(game)
        self.assert_spirit(game, "C")
        self.replay(game, load=True)

    def test_orchard_payment_finishes_spell_then_places_target_and_other_trigger_apnap(self):
        game = self.session(106_121_007)
        land = self.orchard(game)
        manabarbs = self.add(game.engine, MANABARBS, seat="B")
        spell = self.add(game.engine, "Silence", zone="hand")
        for card in (manabarbs, spell):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={})
        self.cast_for(game, "A", spell)
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.assertEqual(spell.object_id, game.state.stack[0].card_object_id)
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.choose_orchard_opponent(game, "D")
        paid, orchard, other = game.state.stack
        self.assertEqual((spell.object_id, land.object_id, manabarbs.object_id),
                         (paid.card_object_id, orchard.source_object_id, other.source_object_id))
        self.assertEqual((SOURCE_MANA_TAP_EVENT, LAND_MANA_TAP_EVENT),
                         (orchard.context["event"], other.context["event"]))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(39, game.state.players["A"].life)
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.resolve_top(game)
        self.assert_spirit(game, "D")
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_orchard_an_ordinary_tap_creates_no_trigger_and_replays(self):
        game = self.session(106_121_008)
        land = self.orchard(game)
        tapper = self.add(game.engine, "Icy Manipulator")
        scenario.prepare_checkpoint(self, game, tapper, mana={"C": 1})
        self.activate(game, "A", tapper, targets=[land.ref], pay="auto")
        self.resolve_top(game)
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertFalse(self.source_triggers(game))
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.replay(game, load=True)

    def test_actual_druid_printed_mana_stays_after_responding_to_its_separate_trigger(self):
        import json

        game = self.session(106_121_001)
        source = self.druid(game, ref="druid-paid")
        decoy = self.druid(game, ref="same-name-druid")
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.assert_closed(game, stifle)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)

        action_id = f"activate:{source.ref}:ab1"
        before = authoritative_state_hash(game.state)
        for actor, fields in (("B", {}), ("A", {"mana_output": {"R": 1}})):
            denied = scenario.rejected_action(self, game.act, "pilot:" + actor, {"action_id": action_id, **fields})
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertFalse(self.source_triggers(game))

        self.activate(game, "A", source, ability="ab1")
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertEqual([40, 40, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        trigger, = self.source_triggers(game)
        self.assertEqual((source.object_id, "A", source.logical_object_id),
                         (trigger.source_object_id, trigger.controller, trigger.context["card_object_identity"]))
        self.assertIsNone(trigger.card_object_id)
        self.assertFalse(game.state.cards[decoy.object_id].tapped)
        self.assertNotIn(stifle.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertFalse(any(row.get("action") == "undo_mana" for row in self.actions(game, "A")))
        game = self.replay(game, load=True)

        self.cast_for(game, "B", stifle, [trigger.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertEqual([40, 40, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_actual_druid_gained_mana_pays_a_spell_before_its_trigger_is_placed(self):
        game = self.session(106_121_002)
        source = self.druid(game)
        grant = self.add(game.engine, "Cryptolith Rite")
        spell = self.add(game.engine, "Silence", zone="hand")
        for card in (grant, spell):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game)

        self.cast_for(game, "A", spell)
        paid, trigger = game.state.stack
        self.assertEqual(spell.object_id, paid.card_object_id)
        self.assertEqual((SOURCE_MANA_TAP_EVENT, source.object_id, "A"),
                         (trigger.context["event"], trigger.source_object_id, trigger.controller))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual([40, 40, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([40, 39, 39, 39], [game.state.players[seat].life for seat in "ABCD"])
        self.assertEqual(spell.object_id, game.state.stack[0].card_object_id)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_actual_ordinary_tap_and_another_creatures_mana_leave_the_druid_idle(self):
        game = self.session(106_121_003)
        source = self.druid(game)
        unrelated = self.add(game.engine, "Llanowar Elves")
        unrelated.acquired_control_turn_count = -1
        tapper = self.add(game.engine, "Icy Manipulator")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game)

        self.activate(game, "A", unrelated, ability="ab1")
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertFalse(game.state.stack)
        self.activate(game, "A", tapper, targets=[source.ref], pay="auto")
        self.resolve_top(game)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(self.source_triggers(game))
        self.assertEqual([40, 40, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_actual_druid_as_a_forest_shares_ordinary_placement_with_manabarbs(self):
        game = self.session(106_121_004)
        source = self.druid(game)
        ashaya = self.add(game.engine, "Ashaya, Soul of the Wild")
        manabarbs = self.add(game.engine, MANABARBS, seat="B")
        for card in (ashaya, manabarbs):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game)

        self.activate(game, "A", source, ability="intrinsic_forest")
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertEqual(
            [(source.object_id, SOURCE_MANA_TAP_EVENT), (manabarbs.object_id, LAND_MANA_TAP_EVENT)],
            [(item.source_object_id, item.context["event"]) for item in game.state.stack],
        )
        self.assertEqual([40, 40, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.resolve_top(game)
        self.assertEqual([39, 40, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
        self.resolve_top(game)
        self.assertEqual([39, 39, 39, 39], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_druid_compiler_and_runtime_require_the_exact_actor_and_source_incarnation(self):
        import json

        from quorune.rules.capabilities import CapabilityRegistry

        card = self.db.lookup("Zhur-Taa Druid", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        mana, trigger = ir.faces[0].nodes
        self.assertEqual(("mana_ability", "activate"), (mana.kind, mana.event))
        self.assertEqual(SOURCE_MANA_TAP_EVENT, trigger.event)
        self.assertIn(SOURCE_MANA_TAP_CAPABILITY, trigger.capability_dependencies)
        self.assertEqual(source_mana_tap_condition(), trigger.event_condition)
        self.assertEqual((source_mana_tap_damage_effect(),), tuple(trigger.effects))

        for changed in (
            card.oracle_text.replace("this creature", "a creature"),
            card.oracle_text.replace(" for mana", ""),
            card.oracle_text.replace("each opponent", "each player"),
            card.oracle_text.replace("1 damage", "2 damage"),
        ):
            with self.subTest(oracle=changed):
                mutated = compile_oracle_card(replace(card, oracle_text=changed), **options)
                self.assertFalse(any(SOURCE_MANA_TAP_CAPABILITY in node.capability_dependencies
                                     for face in mutated.faces for node in face.nodes))
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in raw["capabilities"] if row["id"] == SOURCE_MANA_TAP_CAPABILITY)
        capability.update(status="blocked", blockers=["source tap observer withdrawn"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified("0" * 64)
        blocked = compile_oracle_card(card, capability_registry=withdrawn, capability_profile="commander_review")
        self.assertEqual([True, False], [node.exact for node in blocked.faces[0].nodes])
        self.assertTrue(any(SOURCE_MANA_TAP_CAPABILITY in blocker
                            for residual in blocked.material_residuals for blocker in residual.blockers))

        result, semantics = register_card(self.db, self.registry, "Zhur-Taa Druid")
        self.assertTrue(result["strict_capability_ready"], result)
        program, = [value for value in semantics.programs_for_oracle(card.oracle_id)
                    if value.event == SOURCE_MANA_TAP_EVENT]
        self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry,
                                                      profile="commander_review")["strict"])
        for change in (
            {"event": "permanent.tap"},
            {"event_condition": {"all": [source_mana_tap_condition()["all"][1]]}},
            {"effects": [{**source_mana_tap_damage_effect(), "amount": True}]},
        ):
            with self.subTest(runtime=change):
                mutated = bind_semantic_program_runtime(replace(program, **change),
                    capability_registry=self.registry, profile="commander_review")
                self.assertFalse(mutated["strict"], mutated)

    def test_omitting_the_successful_mana_tap_dispatch_breaks_the_original_witness(self):
        from unittest.mock import patch

        with patch("quorune.mana_activation.queue_mana_tap_triggers", return_value=None) as omitted:
            with self.assertRaises(AssertionError):
                self.test_actual_druid_as_a_forest_shares_ordinary_placement_with_manabarbs()
        omitted.assert_called_once()


NABBER = "Treasure Nabber"


@bind_witness_methods(OrdinaryLandManaTapDamageTests, "actions", "activate")
@bind_witness_methods(OptionalResultFollowupFixture, "finish_turn")
class ArtifactManaTapControlNativeTests(InheritedNativeFixture, unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture_root = ROOT / "tests" / "fixtures"
        support = {
            "ordinary-source-mana-tap-damage-cards.json": {NABBER},
            "ordinary-land-mana-tap-damage-cards.json": {"Plains", "Sol Ring", "Icy Manipulator", "Isamaru, Hound of Konda"},
            "destroy-original-controller-tokens-cards.json": {"Leaden Myr"},
            "activation-restriction-material-cards.json": {"Cloudshift"},
        }
        files = []
        for filename, names in support.items():
            doc = json.loads((fixture_root / filename).read_bytes())
            doc["cards"] = [row for row in doc["cards"] if row["name"] in names]
            assert names == {row["name"] for row in doc["cards"]}, filename
            ids = {row["oracle_id"] for row in doc["cards"]}
            doc["rulings"] = [row for row in doc.get("rulings", ()) if row["oracle_id"] in ids]
            part = folder / filename
            part.write_text(json.dumps(doc), encoding="utf-8")
            files.append(part)
        path = folder / "artifact-mana-tap-control.sqlite3"
        build_fixture_database(files, path)
        native_fixture.finish_native_database(cls, path, deck_name='Opposing artifact mana control')

    def nabber(self, game, seat):
        card = self.add(game.engine, NABBER, seat=seat, ref=f"nabber-{seat}")
        self.assert_closed(game, card)
        return card

    @staticmethod
    def triggers(game):
        from quorune.rules.artifact_mana_tap_control import ARTIFACT_TAP_FACT

        return [item for item in game.state.stack if item.context.get(ARTIFACT_TAP_FACT) is True]

    @staticmethod
    def grants(game):
        from quorune.rules.artifact_mana_tap_control import DURATION

        return [effect for effect in game.state.continuous_effects or () if effect.duration is DURATION]

    def test_overlapping_turns_restore_older_control_at_each_acquiring_controllers_cleanup(self):
        game = self.session(10612961)
        self.nabber(game, "B")
        self.nabber(game, "C")
        ring = self.add(game.engine, "Sol Ring", ref="overlapping-original-ring")
        private = self.add(game.engine, "Plains", seat="D", zone="hand", ref="nabber-d-private")
        scenario.prepare_checkpoint(self, game, ring)
        self.activate(game, "A", ring)
        self.assertEqual(2, game.state.players["A"].mana_pool["C"])
        triggers = self.triggers(game)
        self.assertEqual(["B", "C"], [item.controller for item in triggers])
        self.assertTrue(all(not item.targets and item.context["player"] == "A" for item in triggers))
        self.resolve_top(game)
        self.assertEqual("C", game.state.cards[ring.object_id].controller)
        self.assertTrue(game.state.cards[ring.object_id].tapped)
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[ring.object_id].controller)
        self.assertTrue(game.state.cards[ring.object_id].tapped)
        self.assertEqual({"B", "C"}, {effect.operations[0].value for effect in self.grants(game)})
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))
        game = self.replay(game, load=True)
        self.finish_turn(game)
        self.assertEqual(("B", "B"), (game.state.active_player, game.state.cards[ring.object_id].controller))
        self.until(game, lambda g: g.state.step == "end_step")
        self.assertEqual("B", game.state.cards[ring.object_id].controller)
        self.finish_turn(game)
        self.assertEqual(("C", "C"), (game.state.active_player, game.state.cards[ring.object_id].controller))
        self.assertEqual(["C"], [effect.operations[0].value for effect in self.grants(game)])
        self.finish_turn(game)
        self.assertEqual(("D", "A"), (game.state.active_player, game.state.cards[ring.object_id].controller))
        self.assertFalse(self.grants(game))
        self.replay(game, load=True)

    def test_current_turn_control_survives_cleanup_and_nonmana_taps_stay_unobserved(self):
        from quorune.continuous_effect_model import ContinuousEffect

        game = self.session(10612962)
        self.nabber(game, "A")
        ring = self.add(game.engine, "Sol Ring", seat="B", ref="nabber-opponent-ring")
        tapper = self.add(game.engine, "Icy Manipulator", seat="B", ref="nabber-nonmana-tapper")
        land = self.add(game.engine, "Plains", ref="nabber-nonmana-target")
        game.state.players["B"].mana_pool["C"] = 1
        scenario.prepare_checkpoint(self, game, tapper)
        self.activate(game, "B", tapper, targets=[land.ref], pay="manual", payment={"C": 1})
        self.assertFalse(self.triggers(game))
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[tapper.object_id].tapped)
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertFalse(self.triggers(game))
        self.activate(game, "B", ring)
        self.assertEqual(2, game.state.players["B"].mana_pool["C"])
        trigger, = self.triggers(game)
        self.assertEqual(("A", "B", []), (trigger.controller, trigger.context["player"], trigger.targets))
        self.assertIsNone(self.resolve(game))
        effect, = self.grants(game)
        self.assertEqual(game.state.players["A"].turns_begun + 1, effect.controller_cleanup_turn)
        self.assertEqual(effect, ContinuousEffect.from_dict(effect.to_dict()))
        for payload in ({**effect.to_dict(), "controller_cleanup_turn": True},
                        {**effect.to_dict(), "duration": "until_end_of_turn"}):
            with self.assertRaises(ValueError):
                ContinuousEffect.from_dict(payload)
        self.finish_turn(game)
        self.assertEqual(("B", "A"), (game.state.active_player, game.state.cards[ring.object_id].controller))
        self.assertEqual([effect], self.grants(game))
        self.replay(game, load=True)

    def test_blinked_artifact_does_not_receive_the_old_mana_tap_control(self):
        game = self.session(10612963)
        self.nabber(game, "A")
        source = self.add(game.engine, "Leaden Myr", seat="B", ref="nabber-blink-artifact")
        source.acquired_control_turn_count = -1
        blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
        game.state.players["B"].mana_pool["W"] = 1
        for card in (source, blink):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game)
        self.activate(game, "B", source)
        trigger, = self.triggers(game)
        original = game.state.cards[source.object_id].logical_object_id
        self.assertEqual(original, trigger.context["card_object_identity"])
        self.cast_for(game, "B", blink, [source.ref])
        self.resolve_top(game)
        self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.assertFalse(self.grants(game))
        self.replay(game, load=True)

    def test_sacrificed_treasure_still_has_the_mana_tap_occurrence_without_a_control_result(self):
        from quorune.compiler.token_templates import fixed_token_creation_effect_template

        game = self.session(10612964)
        self.nabber(game, "A")
        definition = fixed_token_creation_effect_template("Create a Treasure token.").effect
        ref, = game.engine.create_token("B", name=definition["name"], quantity=1, characteristics=definition["characteristics"])
        token = next(card for card in game.state.cards.values() if card.ref == ref)
        scenario.prepare_checkpoint(self, game)
        self.activate(game, "B", token, mana_output={"G": 1}, pay="auto")
        self.assertEqual(1, game.state.players["B"].mana_pool["G"])
        self.assertFalse(any(card.ref == ref and card.zone == "battlefield" for card in game.state.cards.values()))
        trigger, = self.triggers(game)
        self.assertEqual(("A", ref, token.object_id), (trigger.controller, trigger.context["card"], trigger.context["mana_source_object_id"]))
        self.assertTrue(trigger.context["artifact_mana_tap_only"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self.grants(game))
        self.replay(game, load=True)

    def test_exact_artifact_activation_scope_and_cleanup_receipt_require_independent_authority(self):
        from quorune.rules.artifact_mana_tap_control import CLEANUP_CONTROL_CAPABILITY, EVENT_CAPABILITY, FIELD

        card = self.db.lookup(NABBER, fuzzy=False)
        oracle = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", oracle.status, oracle.material_residuals)
        node, = oracle.faces[0].nodes
        self.assertIsNone(node.target_schema)
        self.assertEqual((0, len(card.oracle_text)), (node.span.start, node.span.end))
        for old, new in (("an opponent", "a player"), ("an artifact", "a spell"), ("for mana", "during combat"),
                         ("the end of your next turn", "your next turn")):
            altered = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(old, new)), capability_registry=self.registry)
            self.assertNotEqual("exact", altered.status)
        game = self.session(10612965)
        source = self.nabber(game, "A")
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        for cap in (EVENT_CAPABILITY, CLEANUP_CONTROL_CAPABILITY):
            deps = tuple(value for value in program.capability_dependencies if value != cap)
            mutated = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            binding = bind_semantic_program_runtime(mutated, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"])
            self.assertIn(f"capability:undeclared_runtime_dependency:{cap}", binding["blockers"])
        effect, = program.effects
        malformed = replace(program, effects=({**effect, FIELD: True},))
        self.assertFalse(bind_semantic_program_runtime(malformed, capability_registry=self.registry, profile="commander_review")["strict"])

    def test_arbiter_cannot_supply_reserved_artifact_tap_control(self):
        from quorune.errors import GameRuleError
        from quorune.rules.artifact_mana_tap_control import DURATION, FIELD
        from quorune.stack_resolution import arbiter_resolution_effects

        reserved = {"op": "gain_control", "controller": "A", "card": "P0001", "duration": DURATION.value,
                    FIELD: {"object_id": "original", "logical_object_id": "original@1"}}
        nested = {"op": "offer_optional_effect", "player": "A", "effects": [reserved]}
        for effect in (reserved, nested):
            with self.subTest(op=effect["op"]):
                with self.assertRaisesRegex(GameRuleError, "requires a bound card program"):
                    arbiter_resolution_effects([effect])
        ordinary = {"op": "gain_control", "controller": "A", "card": "P0001", "duration": "until_end_of_turn"}
        self.assertEqual([ordinary], arbiter_resolution_effects([ordinary]))
