"""Linked choices define current source statistics through the existing 7a owner."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from inherited_composition_fixture import SelectedCatalogFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.characteristic_fragments import (
    CharacteristicQuantitySpec, CharacteristicQuantityScope, LINKED_OPPONENT_TAPPED_LANDS_QUERY,
    QueryPowerToughnessDefinitionSpec,
)
from quorune.oracle_ir import compile_oracle_card
from test_controller_creature_keyword_absence import register_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


PALLIMUD = "Pallimud"
ORDER = "Lost Order of Jarkeld"
SPECTER = "Entropic Specter"
BEAST = "Skyshroud War Beast"
APPARITION = "Haunting Apparition"


class LinkedOpponentCharacteristicDefinitionTests(SelectedCatalogFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="linked-parameter-definition.sqlite3",
        sources=("linked-opponent-characteristic-definitions-cards.json",),
        deck_name="Original opponent definitions",
    )

    def setUp(self):
        self.use_selected_catalog()

    def test_complete_originals_preserve_all_zone_definitions_and_independent_specter_discard(self):
        for name in (PALLIMUD, ORDER, SPECTER, BEAST, APPARITION):
            with self.subTest(card=name):
                card = self.db.lookup(name, fuzzy=False)
                binding, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                programs = semantics.programs_for_oracle(card.oracle_id)
                definition, = [item for item in programs if item.active_zone == "all" and item.event == "continuous"]
                self.assertIsNone(definition.target_schema)
                typed, = definition.handlers
                self.assertEqual("query_power_toughness_definition", typed["fragment"]["kind"])
                if name == SPECTER:
                    discard, = [item for item in programs if item.event == "damage.dealt.self"]
                    effect, = discard.effects
                    self.assertEqual((["$context.target"], "discard", True),
                                     (effect["players"], effect["then"], effect["hidden"]))
                altered = replace(card, oracle_text=card.oracle_text.replace("choose an opponent", "choose a player"))
                self.assertNotEqual("exact", compile_oracle_card(altered, capability_registry=self.registry).status)

    def test_selected_public_count_requires_same_source_statistic_and_offset(self):
        for name, oracle_id, both, offset in (
            (BEAST, "c6ad434b-6e34-439b-8046-f0047c06e371", True, 0),
            (APPARITION, "ced9130c-2865-49df-abdd-84069aa1b180", False, 1),
        ):
            with self.subTest(card=name):
                card = self.db.lookup(name, fuzzy=False)
                self.assertEqual(oracle_id, card.oracle_id)
                ir = compile_oracle_card(card, capability_registry=self.registry)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                wrong = replace(card, oracle_text=card.oracle_text.replace(name, "Another creature"))
                self.assertNotEqual("exact", compile_oracle_card(wrong, capability_registry=self.registry).status)
                _, semantics = register_card(self.db, self.registry, name)
                definition, = [p for p in semantics.programs_for_oracle(oracle_id) if p.event == "continuous"
                               and p.active_zone == "all"]
                handler, = definition.handlers
                value = handler["fragment"]["value"]
                self.assertEqual((True, both, offset),
                                 (value["define_power"], value["define_toughness"], value["quantity"]["offset"]))
                with self.assertRaises(ValueError):
                    QueryPowerToughnessDefinitionSpec.from_dict({**value, "define_toughness": not both})
                with self.assertRaises(ValueError):
                    CharacteristicQuantitySpec.from_dict({**value["quantity"], "offset": 1 - offset})

    def test_raw_defined_count_rejects_battlefield_only_scope_and_unowned_fields(self):
        card = self.db.lookup(PALLIMUD, fuzzy=False)
        _, semantics = register_card(self.db, self.registry, PALLIMUD)
        definition, = [item for item in semantics.programs_for_oracle(card.oracle_id) if item.event == "continuous"]
        handler, = definition.handlers
        value = handler["fragment"]["value"]
        self.assertEqual(
            CharacteristicQuantitySpec(CharacteristicQuantityScope.LINKED_OPPONENT_DEFINITION,
                                       query=LINKED_OPPONENT_TAPPED_LANDS_QUERY, schema_version=10),
            CharacteristicQuantitySpec.from_dict(value["quantity"]),
        )
        denied = bind_semantic_program_runtime(
            replace(definition, active_zone="battlefield"), capability_registry=self.registry,
            profile="commander_review",
        )
        self.assertFalse(denied["strict"], denied)
        with self.assertRaises(ValueError):
            QueryPowerToughnessDefinitionSpec.from_dict({**value, "define_toughness": True})
        with self.assertRaises(ValueError):
            CharacteristicQuantitySpec.from_dict({**value["quantity"], "offset": 1})

    def stats(self, game, source):
        return tuple(game.engine._numeric_stat(source.object_id, aspect) for aspect in ("power", "toughness"))

    def enter(self, game, source, seat):
        self.cast_for(game, "A", source)
        decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
        self.assertNotEqual("battlefield", game.state.cards[source.object_id].zone)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choices = {row["id"].rsplit(":", 1)[-1]: row["id"] for row in rows}
        self.assertEqual({"B", "C", "D"}, set(choices))
        command = {"action_id": "choose", "choices": {"replacement": choices[seat]}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        own = choices[seat].rsplit(":", 1)[0] + ":A"
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "choose", "choices": {"replacement": own}},
        )
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)

    def test_control_preserves_the_chosen_player_but_reentry_requires_a_fresh_choice(self):
        for seed, name, mana, unbound, first, second in (
            (61340736, BEAST, {"C": 2, "G": 2}, (0, 0), (2, 2), (1, 1)),
            (61340737, APPARITION, {"C": 2, "U": 2, "B": 2}, (1, 2), (3, 2), (2, 2)),
        ):
            with self.subTest(card=name):
                game = self.session(seed)
                source = self.add(game.engine, name, zone="hand")
                theft = self.add(game.engine, "Turn Against", seat="B", zone="hand")
                bounce = self.add(game.engine, "Unsummon", seat="D", zone="hand")
                for seat, ref in (("B", "first"), ("B", "other"), ("C", "second")):
                    if name == BEAST:
                        self.add(game.engine, "Command Tower", seat=seat, ref=ref)
                    else:
                        self.add(game.engine, "Grizzly Bears", seat=seat, zone="graveyard", ref=ref)
                for card in (source, theft, bounce):
                    self.assert_closed(game, card)
                self.prepare(game, mana=mana)
                game.state.players["B"].mana_pool.update({"C": 4, "R": 1})
                game.state.players["D"].mana_pool.update({"U": 1})
                self.checkpoint(game)
                self.enter(game, source, "B")
                original = game.state.cards[source.object_id]
                incarnation = original.logical_object_id
                self.assertEqual(first, self.stats(game, source))
                self.cast_for(game, "B", theft, [original.ref])
                self.resolve_top(game)
                # Even the chosen player becoming controller does not reopen the choice.
                controlled = game.state.cards[source.object_id]
                self.assertEqual(("B", incarnation, first),
                                 (controlled.controller, controlled.logical_object_id, self.stats(game, source)))
                game = self.replay(game, load=True)
                self.assertEqual(first, self.stats(game, source))
                self.cast_for(game, "D", bounce, [game.state.cards[source.object_id].ref])
                self.resolve_top(game)
                returned = game.state.cards[source.object_id]
                self.assertIn(returned.object_id, game.state.players["A"].zones["hand"])
                self.assertEqual(unbound, self.stats(game, source))
                self.enter(game, returned, "C")
                current = game.state.cards[source.object_id]
                self.assertNotEqual(incarnation, current.logical_object_id)
                self.assertEqual(("A", second), (current.controller, self.stats(game, source)))
                restored = self.replay(game, load=True)
                self.assertEqual(second, self.stats(restored, source))

    def test_nonbasic_lands_define_both_stats_trample_and_zero_on_departure(self):
        game = self.session(61340734)
        engine = game.engine
        source = self.add(engine, BEAST, zone="hand")
        haste = self.add(engine, "Fervor")
        rain = self.add(engine, "Stone Rain", zone="hand")
        land = self.add(engine, "Command Tower", seat="B", ref="destroyed-tower")
        self.add(engine, "Taiga", seat="B")
        for ref in ("first-tower", "second-tower"):
            self.add(engine, "Command Tower", seat="B", ref=ref)
        self.add(engine, "Island", seat="B")
        self.add(engine, "Sol Ring", seat="B")
        self.add(engine, "Command Tower", seat="C", ref="wrong-tower")
        blocker = self.add(engine, "Ornithopter", seat="C")
        secret = self.add(engine, "Counterspell", seat="D", zone="hand", ref="beast-hidden")
        scenario.prepare_checkpoint(self, game, source, haste, rain, mana={"C": 3, "G": 1, "R": 1})
        self.assertEqual((0, 0), self.stats(game, source))
        self.enter(game, source, "B")
        self.assertEqual((4, 4), self.stats(game, source))
        self.cast_for(game, "A", rain, [land.ref])
        self.assertEqual((4, 4), self.stats(game, source))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        self.assertEqual((3, 3), self.stats(game, source))
        self.assertIn("trample", engine._combat_keywords(game.state.cards[source.object_id]))
        self.attack(game, [(source, "C")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:C", {"action_id": "block", "blocks": {blocker.ref: source.ref}})
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.damage")
        command = {"action_id": "assign_damage", "assignments": [
            {"source": source.ref, "target": blocker.ref, "amount": 2},
            {"source": source.ref, "target": "C", "amount": 1},
        ]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.until(game, lambda s: s.state.players["C"].life == 39 and s.state.pending_decision.kind == "priority")
        self.assertEqual("graveyard", game.state.cards[blocker.object_id].zone)
        self.priority(game, "B")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual((0, 0), self.stats(game, source))
        for viewer in ("pilot:A", "pilot:C", "spectator"):
            self.assertNotIn(secret.ref, json.dumps(game.packet(viewer, full=True)))
        self.replay(game, load=True)

    def test_green_graveyard_power_updates_on_death_and_flying_excludes_ground_blocker(self):
        game = self.session(61340735)
        engine = game.engine
        source = self.add(engine, APPARITION, zone="hand")
        haste = self.add(engine, "Fervor")
        bolt = self.add(engine, "Lightning Bolt", zone="hand")
        victim = self.add(engine, "Grizzly Bears", seat="B", ref="living-bear")
        self.add(engine, "Grizzly Bears", seat="B", zone="graveyard", ref="dead-bear")
        self.add(engine, "Giant Growth", seat="B", zone="graveyard")
        self.add(engine, "Ornithopter", seat="B", zone="graveyard", ref="dead-thopter")
        self.add(engine, "Grizzly Bears", seat="C", zone="graveyard", ref="wrong-graveyard")
        ground = self.add(engine, "Grizzly Bears", seat="C", ref="ground-blocker")
        flier = self.add(engine, "Ornithopter", seat="C", ref="flying-blocker")
        secret = self.add(engine, "Counterspell", seat="D", zone="hand", ref="apparition-hidden")
        scenario.prepare_checkpoint(self, game, source, haste, bolt, mana={"C": 1, "U": 1, "B": 1, "R": 1})
        self.assertEqual((1, 2), self.stats(game, source))
        self.enter(game, source, "B")
        self.assertEqual((2, 2), self.stats(game, source))
        self.cast_for(game, "A", bolt, [victim.ref])
        self.assertEqual((2, 2), self.stats(game, source))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.assertEqual((3, 2), self.stats(game, source))
        self.priority(game, "B")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertEqual(("battlefield", (1, 2)), (game.state.cards[source.object_id].zone, self.stats(game, source)))
        self.assertIn("flying", engine._combat_keywords(game.state.cards[source.object_id]))
        self.attack(game, [(source, "C")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:C", {"action_id": "block", "blocks": {ground.ref: source.ref}},
        )
        scenario.accepted_action(self, game.act, "pilot:C", {"action_id": "block", "blocks": {flier.ref: source.ref}})
        self.assertEqual([flier.object_id], game.state.combat.blockers[source.object_id])
        for viewer in ("pilot:A", "pilot:C", "spectator"):
            self.assertNotIn(secret.ref, json.dumps(game.packet(viewer, full=True)))
        self.replay(game, load=True)

    def test_actual_pallimud_counts_only_the_chosen_players_current_tapped_lands(self):
        game = self.session(61340731)
        engine = game.engine
        source = self.add(engine, PALLIMUD, zone="hand")
        creature = self.add(engine, "Grizzly Bears")
        first = self.add(engine, "Island", seat="B", ref="pallimud-selected-land")
        other = self.add(engine, "Island", seat="C", ref="pallimud-unselected-land")
        other.tapped = True
        bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
        for card in (source, bounce):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "R": 1})
        self.assertEqual((0, 3), self.stats(game, source))
        self.enter(game, source, "B")
        self.assertEqual((0, 3), self.stats(game, source))
        self.cast_for(game, "B", bounce, [creature.ref])
        self.assertTrue(game.state.cards[first.object_id].tapped)
        self.assertEqual((1, 3), self.stats(game, source), "The original opponent's tapped land defines source power")
        self.resolve_top(game)
        self.assertEqual((1, 3), self.stats(game, source))
        self.replay(game, load=True)

    def test_actual_pallimud_witness_kills_defining_power_with_the_current_controllers_lands(self):
        with patch("quorune.rules.linked_entry_opponent.current_linked_entry_opponent",
                   side_effect=lambda host, source: source.controller):
            with self.assertRaisesRegex(AssertionError, "original opponent's tapped land defines"):
                self.test_actual_pallimud_counts_only_the_chosen_players_current_tapped_lands()

    def test_actual_lost_order_counts_one_plus_the_chosen_creatures_and_leaves_a_live_one_one(self):
        game = self.session(61340732)
        engine = game.engine
        source = self.add(engine, ORDER, zone="hand")
        body = self.add(engine, "Grizzly Bears", seat="C", ref="order-removed-creature")
        self.add(engine, "Grizzly Bears", seat="C", ref="order-other-creature")
        self.add(engine, "Ornithopter", seat="C")
        self.add(engine, "Sol Ring", seat="C")
        self.add(engine, "Grizzly Bears", seat="B", ref="order-wrong-seat")
        self.add(engine, "Island", seat="B")
        bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
        for card in (source, bounce):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "W": 2})
        self.assertEqual((1, 1), self.stats(game, source))
        self.enter(game, source, "C")
        self.assertEqual((4, 4), self.stats(game, source))
        self.cast_for(game, "B", bounce, [body.ref])
        self.resolve_top(game)
        self.assertEqual((3, 3), self.stats(game, source))
        self.priority(game, "C")
        result = game.act("pilot:C", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(("battlefield", (1, 1)), (game.state.cards[source.object_id].zone, self.stats(game, source)))
        self.replay(game, load=True)

    def test_actual_entropic_specter_uses_chosen_hand_and_keeps_flying_and_private_damage_discard(self):
        game = self.session(61340733)
        engine = game.engine
        source = self.add(engine, SPECTER, zone="hand")
        haste = self.add(engine, "Fervor")
        b_player = game.state.players["B"]
        for identity in tuple(b_player.zones["hand"])[3:]:
            engine.move_card(identity, "library", log=False)
        secret = self.add(engine, "Counterspell", seat="D", zone="hand", ref="specter-unrelated-secret")
        for card in (source, haste):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "B": 2})
        self.assertEqual((0, 0), self.stats(game, source))
        self.enter(game, source, "B")
        self.assertEqual((3, 3), self.stats(game, source))
        self.assertIn("flying", engine._combat_keywords(game.state.cards[source.object_id]))

        self.attack(game, [(source, "C")])
        self.until(game, lambda current: current.state.pending_decision.kind == "choice.apnap")
        self.assertEqual(["C"], game.state.pending_decision.actors)
        self.assertEqual(37, game.state.players["C"].life)
        self.assertEqual(3, len(game.state.players["B"].zones["hand"]))
        for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            self.assertIsNone(game.packet(viewer, full=True)["decision"])
        choice = game.packet("pilot:C", full=True)["decision"]["ctx"]
        self.assertEqual(1, choice["count"])
        ref = choice["options"][0]
        old_count = len(game.state.players["C"].zones["hand"])
        command = {"action_id": "choose", "cards": [ref]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        result = scenario.accepted_action(self, game.act, "pilot:C", command)
        self.assertEqual(old_count - 1, len(game.state.players["C"].zones["hand"]))
        self.assertEqual((3, 3), self.stats(game, source))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(secret.ref, json.dumps(game.packet(viewer, full=True)))
        self.replay(game, load=True)
